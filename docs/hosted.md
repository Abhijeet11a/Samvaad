# Hosted Studio setup

The default Docker image serves the locked browser preview. All setup below is manual. Do not put credentials in Git, Vite variables, build arguments or logs.

## 1. Prepare a private PostgreSQL database

Use a dedicated managed PostgreSQL database with encrypted storage and backups, for example Neon Free. Check the provider's current terms, region and retention. Disable public data APIs. Use the unpooled TLS connection for this small single-instance app. Do not use an ephemeral volume or the local usage file.

In the owner's SQL console, create a non-owner login named `samvaad_app` with a generated password via the provider's role manager. Give it no database creation, role management, table ownership or inherited administrative roles. Run the following as owner in the dedicated database.

```sql
CREATE SCHEMA studio;
REVOKE ALL ON SCHEMA studio FROM PUBLIC;
GRANT USAGE ON SCHEMA studio TO samvaad_app;
ALTER ROLE samvaad_app SET search_path = studio, pg_catalog;
SET search_path = studio, pg_catalog;
```

In the same session run [001_identity.sql](../migrations/001_identity.sql) once, then [002_quota.sql](../migrations/002_quota.sql). Repeat the SET statement before each file if the console opens new connections. Then grant runtime access.

```sql
SET search_path = studio, pg_catalog;
GRANT SELECT, INSERT, UPDATE, DELETE ON guest_sessions, account_sessions,
  google_challenges, identity_limits TO samvaad_app;
GRANT INSERT, DELETE, SELECT ON feedback TO samvaad_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA studio TO samvaad_app;
GRANT EXECUTE ON FUNCTION purge_identity_data() TO samvaad_app;
GRANT SELECT, INSERT, UPDATE ON word_usage, word_requests TO samvaad_app;
GRANT SELECT, UPDATE ON provider_budget TO samvaad_app;
```

Use this login's connection URI for `DATABASE_URL`. The app verifies the server certificate and hostname using system CAs. Keep the owner connection separate.

## 2. Configure Google

In Google Cloud, open Google Auth Platform. Set Branding and Audience, add your own test users while testing and configure only OpenID and email. Under Clients create a **Web application**. Set the exact final HTTPS origin, for example `https://studio.example`, and register the exact redirect URI `https://studio.example/api/auth/callback`. No trailing slash. Use the same origin for the browser and server. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` as runtime secrets. Follow Google's review requirements before allowing other users.

The server validates Google's signed ID token, issuer, audience, expiry, nonce, subject and verified email. Sign-in uses single-use state and S256 PKCE. There are no passwords or stored Google tokens. The database stores an HMAC of Google's stable subject, hashed session tokens and pseudonymous usage records. A 24-hour account cookie rotates on login. Logout revokes it. The 30-day guest cookie survives logout. Both are Secure, HttpOnly and SameSite=Lax. A separate in-memory token binds each temporary studio to that browser. Keep the original tab open while signing in.

## 3. Configure Render manually

Use one Docker web service, repository root, default command, health path `/healthz`, manual deploy. Use the Render HTTPS edge only. Verify it overwrites or appends the client IP at the right end of X-Forwarded-For and sets X-Forwarded-Proto to https. Never expose the internal HTTP port directly. Avoid recording query strings or request bodies in proxy logs. Set the following in the server environment.

- `PUBLIC_ORIGIN` is the exact Google origin. Set the three database and Google values above.
- Generate `IDENTITY_SECRET` once with `python -c "import secrets; print(secrets.token_urlsafe(48))"` in a private terminal. Keep it stable and backed up. Replacing it changes pseudonyms and loses the link to lifetime usage. Rotate database and Google credentials through their consoles, update Render and revoke old credentials.
- Set a dedicated prepaid `SARVAM_API_KEY` and supported `SARVAM_TTS_MODEL`. Confirm no postpaid billing, auto-recharge or overage on that organization. Only then set `PREPAID_ONLY=confirmed`. This is an operator confirmation. The application cannot inspect Sarvam billing settings.
- Set `GLOBAL_REQUEST_LIMIT` to an approved positive lifetime attempt ceiling across all guests, accounts and tools. Leave it blank if undecided. Attempts include retries and speech segments. Price varies by input, so this is not a currency guarantee. Sarvam must enforce exhaustion. HTTP 402 stops subsequent reservations across restarts. After restoring prepaid credit, the owner may run `UPDATE studio.provider_budget SET stopped=false WHERE singleton;` without clearing attempts.
- Defaults are `GUEST_WORDS=500` per guest and `ACCOUNT_WORDS=3000` additional lifetime words per account. Neither refreshes on login, reload or restart. Cookie clearing or another device can create a new guest. Network throttles reduce abuse without fingerprinting.
- Optional server-only settings `UNLIMITED_EMAIL` and `UNLIMITED_DOMAIN` exempt a verified exact address or an exact email domain with matching Google hosted-domain claim from lifetime word limits. Leave unset for standard limits. Grants expire with the account session. Changes apply on fresh sign-in. Provider, rate and request limits still apply.
- Finally set `PUBLIC_STUDIO=enabled`. Missing controls or failed startup checks leave the preview locked. Restart after fixing configuration. Do not set workstation allowances on Render.

Check health for live=true, the guest allowance, a sign-in and sign-out, feedback and a second browser's isolation before directing traffic to the service. Health indicates initial configuration, not remaining provider funds. Live OAuth and billing checks require the owner's configured services. Set PUBLIC_STUDIO back to disabled and restart to lock APIs.

## Usage and privacy

New queued recordings count their spoken words once, including auditions and forced retakes. Cache hits are free. Submitted attempts can count after cancellation or failure. Drafts, OCR, dictation, verification and translated lines count output words. An oversized result can consume the reserved allowance and be withheld. A review costs one word. Direction requires words remaining and is separately rate limited to avoid charging the same script twice. Unsettled output reservations expire after 15 minutes on the next allowance check. Scripts and takes are temporary, scoped to two hours or earlier deletion, expiry or restart. Sarvam processing is subject to its own retention terms.

Only authorized owners should use the database console to read feedback. There is no public listing. Treat messages as untrusted text. Use `SELECT id, created_at, category, message, contact FROM studio.feedback ORDER BY created_at DESC LIMIT 50;` and delete a selected entry by its numeric id. Schedule `SET search_path = studio, pg_catalog; SELECT studio.purge_identity_data();` daily with the database scheduler. Startup and guest/feedback creation also run cleanup. Feedback expires after 30 days. Account deletion removes linked feedback and sessions. Lifetime pseudonymous allowance and replay records remain to prevent resets. Backup expiry follows the chosen provider.

Hosted resource limits are six temporary studios, two per browser, 24 MiB of recordings each and 60 MiB total. A shared FFmpeg slot limits concurrent decoding and mixing. Export up to 100 clips, 25 MB and ten minutes. The 512 MiB CI smoke test is not a sustained load guarantee.

## Offline verification

Use a disposable PostgreSQL database for `TEST_DATABASE_URL` and run `python -m pytest`. Tests create and drop isolated schemas. CI checks both preview and active containers with synthetic credentials, an isolated TLS database and no live Google or Sarvam calls. See [Google OIDC](https://developers.google.com/identity/openid-connect/openid-connect), [Neon security](https://neon.com/docs/security/security-overview), [Render HTTPS](https://render.com/docs/web-services) and [Sarvam credit exhaustion](https://docs.sarvam.ai/api/getting-started/pricing).
