-- Apply as the migration owner. Reapplying never refills allowances.
CREATE TABLE IF NOT EXISTS provider_budget (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    attempts bigint NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    stopped boolean NOT NULL DEFAULT false
);
INSERT INTO provider_budget (singleton) VALUES (true) ON CONFLICT DO NOTHING;

-- Lifetime pseudonymous allowance records. No scripts, outputs or session tokens.
CREATE TABLE IF NOT EXISTS word_usage (
    principal text PRIMARY KEY CHECK (principal ~ '^[a-f0-9]{64}$'),
    used bigint NOT NULL DEFAULT 0 CHECK (used >= 0)
);
CREATE TABLE IF NOT EXISTS word_requests (
    principal text NOT NULL REFERENCES word_usage(principal),
    request_hash bytea NOT NULL CHECK (octet_length(request_hash) = 32),
    created_at timestamptz NOT NULL DEFAULT now(),
    held bigint CHECK (held > 0),
    PRIMARY KEY (principal, request_hash)
);
REVOKE ALL ON provider_budget, word_usage, word_requests FROM PUBLIC;
