#!/usr/bin/env python3
"""
Traefik / lego exec provider for domain-reseller-api.de (DRAPI)

Called by lego with:
  present <fqdn> <unused> <txt-value>
  cleanup <fqdn> <unused> <txt-value>

Required environment variable:
  DRAPI_API_KEY  — your Bearer token (drapi_xxxx_xxxx)

Optional:
  DRAPI_API_URL  — override base URL (default: https://domain-reseller-api.de)
"""

import os
import sys
import json
import logging
import urllib.request
import urllib.error

# ── Config ────────────────────────────────────────────────────────────────────

API_BASE = os.environ.get("DRAPI_API_URL", "https://domain-reseller-api.de").rstrip("/")
API_KEY  = os.environ.get("DRAPI_API_KEY", "")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [dns-challenge] %(levelname)s %(message)s",
)
log = logging.getLogger()

# ── Helpers ───────────────────────────────────────────────────────────────────

def auth_headers():
    if not API_KEY:
        log.error("DRAPI_API_KEY is not set")
        sys.exit(1)
    return {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def api_request(method: str, path: str, body: dict | None = None) -> dict:
    url = f"{API_BASE}{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(url, data=data, headers=auth_headers(), method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        payload = e.read().decode(errors="replace")
        log.error("HTTP %s from %s %s: %s", e.code, method, url, payload)
        sys.exit(1)


def extract_root_domain(fqdn: str) -> str:
    """
    _acme-challenge.sub.example.com  →  example.com
    _acme-challenge.example.com      →  example.com
    """
    clean = fqdn.rstrip(".").lower()
    # Strip the _acme-challenge. prefix
    if clean.startswith("_acme-challenge."):
        clean = clean[len("_acme-challenge."):]
    # Return the last two labels (root domain)
    parts = clean.split(".")
    return ".".join(parts[-2:])


def extract_record_name(fqdn: str, root_domain: str) -> str:
    """
    The API expects 'name' relative to the zone root.
    _acme-challenge.sub.example.com  →  _acme-challenge.sub
    _acme-challenge.example.com      →  _acme-challenge
    """
    clean = fqdn.rstrip(".").lower()
    if clean.endswith("." + root_domain):
        return clean[: -(len(root_domain) + 1)]
    return "_acme-challenge"

# ── Actions ───────────────────────────────────────────────────────────────────

def present(fqdn: str, txt_value: str) -> None:
    root = extract_root_domain(fqdn)
    name = extract_record_name(fqdn, root)

    log.info("Creating TXT record: %s IN TXT %r  (zone: %s)", name, txt_value, root)

    result = api_request("POST", f"/api/v1/dns/{root}/records", {
        "type": "TXT",
        "name": name,
        "content": txt_value,
        "ttl": 60,          # low TTL so the challenge propagates fast
    })

    if not result.get("success"):
        log.error("API reported failure: %s", result.get("error", result))
        sys.exit(1)

    record_id = result.get("data", {}).get("id", "?")
    log.info("TXT record created (id=%s) — waiting for propagation", record_id)


def cleanup(fqdn: str, txt_value: str) -> None:
    root = extract_root_domain(fqdn)
    name = extract_record_name(fqdn, root)

    log.info("Looking up TXT record to delete: %s IN TXT %r  (zone: %s)", name, txt_value, root)

    result = api_request("GET", f"/api/v1/dns/{root}")
    if not result.get("success"):
        log.error("Could not list DNS records: %s", result.get("error", result))
        sys.exit(1)

    records = result.get("data", {}).get("records", [])
    target = None
    for rec in records:
        if (
            rec.get("type") == "TXT"
            and rec.get("name", "").lower() == name.lower()
            and rec.get("content") == txt_value
        ):
            target = rec
            break

    if target is None:
        log.warning("TXT record not found — nothing to delete (may have been cleaned up already)")
        return

    record_id = target["id"]
    log.info("Deleting TXT record id=%s", record_id)
    del_result = api_request("DELETE", f"/api/v1/dns/{root}/records/{record_id}")

    if not del_result.get("success"):
        log.error("Delete failed: %s", del_result.get("error", del_result))
        sys.exit(1)

    log.info("TXT record deleted successfully")

# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(f"Usage: {sys.argv[0]} present|cleanup <fqdn> <unused> <txt-value>", file=sys.stderr)
        sys.exit(2)

    action    = sys.argv[1]      # "present" or "cleanup"
    fqdn      = sys.argv[2]      # e.g. "_acme-challenge.example.com"
    # sys.argv[3] is unused (lego passes an empty string here)
    txt_value = sys.argv[4] if len(sys.argv) > 4 else sys.argv[3]

    if action == "present":
        present(fqdn, txt_value)
    elif action == "cleanup":
        cleanup(fqdn, txt_value)
    else:
        log.error("Unknown action: %s (expected 'present' or 'cleanup')", action)
        sys.exit(2)
