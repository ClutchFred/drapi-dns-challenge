# Traefik Let's Encrypt DNS Challenge via DRAPI

Enables wildcard certificates (`*.yourdomain.de`) using the [DRAPI Domain Reseller API](https://domain-reseller-api.de) as the DNS provider.

## Files

| File | Purpose |
|---|---|
| `drapi-dns.py` | Handles DNS TXT record create/delete via the DRAPI API |
| `drapi-dns.sh` | Thin shell wrapper so lego can execute the Python script |

## Setup

### 1. Place the scripts

```bash
mkdir -p /opt/traefik/dns
cp drapi-dns.py /opt/traefik/dns/
cp drapi-dns.sh /opt/traefik/dns/
chmod +x /opt/traefik/dns/drapi-dns.py
chmod +x /opt/traefik/dns/drapi-dns.sh
```

### 2. Create acme.json

```bash
touch /opt/traefik/data/acme.json
chmod 600 /opt/traefik/data/acme.json
```

### 3. traefik.yml

```yaml
entryPoints:
  web:
    address: ":80"
  websecure:
    address: ":443"

providers:
  docker:
    exposedByDefault: false

certificatesResolvers:
  le:
    acme:
      email: your@email.de
      storage: /data/acme.json
      dnsChallenge:
        provider: exec
        delayBeforeCheck: 30
        resolvers:
          - "1.1.1.1:53"
          - "8.8.8.8:53"
```

### 4. docker-compose.yml (Traefik service)

```yaml
services:
  traefik:
    image: traefik:v3
    restart: unless-stopped
    entrypoint: sh -c "apk add --no-cache python3 && traefik"
    ports:
      - "80:80"
      - "443:443"
    environment:
      - EXEC_PATH=/opt/traefik/dns/drapi-dns.sh
      - DRAPI_API_KEY=drapi_xxxx_xxxx
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - ./traefik.yml:/etc/traefik/traefik.yml:ro
      - ./data/acme.json:/data/acme.json
      - ./dns/drapi-dns.py:/opt/traefik/dns/drapi-dns.py:ro
      - ./dns/drapi-dns.sh:/opt/traefik/dns/drapi-dns.sh:ro
```

### 5. Labels on each service

```yaml
labels:
  - "traefik.enable=true"
  - "traefik.http.routers.myapp.rule=Host(`app.yourdomain.de`)"
  - "traefik.http.routers.myapp.entrypoints=websecure"
  - "traefik.http.routers.myapp.tls.certresolver=le"
  - "traefik.http.routers.myapp.tls.domains[0].main=yourdomain.de"
  - "traefik.http.routers.myapp.tls.domains[0].sans=*.yourdomain.de"
  - "traefik.http.services.myapp.loadbalancer.server.port=8080"
```

## Testing

```bash
# Create test record
docker exec -it traefik python3 /opt/traefik/dns/drapi-dns.py \
  present _acme-challenge.yourdomain.de "" testvalue123

# Verify propagation
dig TXT _acme-challenge.yourdomain.de @1.1.1.1

# Clean up
docker exec -it traefik python3 /opt/traefik/dns/drapi-dns.py \
  cleanup _acme-challenge.yourdomain.de "" testvalue123
```

## Resetting certificates

```bash
rm /opt/traefik/data/acme.json
touch /opt/traefik/data/acme.json
chmod 600 /opt/traefik/data/acme.json
docker compose restart traefik
```