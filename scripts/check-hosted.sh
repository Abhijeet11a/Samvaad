#!/usr/bin/env bash
# CI only. Disposable TLS Postgres and synthetic credentials on an isolated network.
set -euo pipefail
folder=$(mktemp -d)
docker network create --internal studio-test
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=database \
  -addext subjectAltName=DNS:database -keyout "$folder/server.key" -out "$folder/server.crt"
chmod 755 "$folder"
chmod 644 "$folder/server.crt"
docker run -d --network studio-test --name database -e POSTGRES_PASSWORD=fixture \
  -v "$folder:/certs:ro" -v "$PWD/migrations:/docker-entrypoint-initdb.d:ro" \
  postgres:17 bash -ec 'install -o postgres -m 600 /certs/server.key /tmp/server.key
    exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/certs/server.crt -c ssl_key_file=/tmp/server.key'
for i in {1..30}; do
  if docker exec database pg_isready -h 127.0.0.1 -U postgres; then break; fi
  sleep 1
done
docker exec database pg_isready -h 127.0.0.1 -U postgres
docker run -d --name studio-live --network studio-test --memory=512m --cpus=0.1 --pids-limit=64 \
  -v "$folder/server.crt:/tmp/root.crt:ro" -e SSL_CERT_FILE=/tmp/root.crt \
  -e PUBLIC_STUDIO=enabled -e PREPAID_ONLY=confirmed -e PUBLIC_ORIGIN=https://studio.example \
  -e GOOGLE_CLIENT_ID=fixture.apps.googleusercontent.com -e GOOGLE_CLIENT_SECRET=fixture \
  -e IDENTITY_SECRET="$(openssl rand -hex 32)" -e GLOBAL_REQUEST_LIMIT=10 \
  -e SARVAM_API_KEY=fixture -e SARVAM_TTS_MODEL=fixture \
  -e DATABASE_URL=postgresql://postgres:fixture@database/postgres hosted-check
# Execute the lightweight client in a separate container on the same internal network.
docker run --rm -i --network studio-test hosted-check python - <<'PY'
import time, httpx
headers = {"host": "studio.example", "origin": "https://studio.example",
           "x-forwarded-proto":"https", "x-forwarded-for":"192.0.2.8"}
with httpx.Client(base_url="http://studio-live:10000", headers=headers, trust_env=False) as c:
    for _ in range(90):
        try:
            health = c.get("/healthz").raise_for_status().json()
            break
        except httpx.TransportError:
            time.sleep(1)
    assert health["live"]
    assert 'content="public"' in c.get("/").text
    account = c.get("/api/account").raise_for_status()
    assert account.json()["remaining"] == 500
    c.headers["cookie"] = account.headers["set-cookie"].split(";")[0]
    session = c.post("/api/session").raise_for_status().json()
    c.headers["authorization"] = "Bearer " + session["token"]
    assert c.post("/api/analyze", json={"text":"Example", "mode":"local"}).raise_for_status().json()["blocks"]
    assert c.post("/api/feedback", json={"category":"idea", "message":"Fixture"}).is_success
    assert c.delete("/api/session").is_success
PY
docker stats --no-stream studio-live
