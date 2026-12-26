-- Run once as the private application schema owner, before exposing the gateway.
CREATE TABLE guest_sessions (
    browser text PRIMARY KEY,
    expires_at timestamptz NOT NULL
);
CREATE INDEX guest_expiry ON guest_sessions (expires_at);

CREATE TABLE account_sessions (
    token_hash text PRIMARY KEY,
    browser text NOT NULL UNIQUE REFERENCES guest_sessions ON DELETE CASCADE,
    principal text NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX account_owner ON account_sessions (principal);
CREATE INDEX account_expiry ON account_sessions (expires_at);

CREATE TABLE google_challenges (
    browser text PRIMARY KEY REFERENCES guest_sessions ON DELETE CASCADE,
    state_hash text NOT NULL,
    claimed boolean NOT NULL DEFAULT false,
    expires_at timestamptz NOT NULL
);
CREATE INDEX challenge_expiry ON google_challenges (expires_at);

CREATE TABLE identity_limits (
    bucket text PRIMARY KEY,
    hits integer NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX limit_expiry ON identity_limits (expires_at);

CREATE TABLE feedback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    principal text NOT NULL,
    category text NOT NULL CHECK (category IN ('idea', 'bug', 'other')),
    message text NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
    contact text CHECK (length(contact) <= 254)
);
CREATE INDEX feedback_age ON feedback (created_at);
CREATE INDEX feedback_owner ON feedback (principal);

REVOKE ALL ON guest_sessions, account_sessions, google_challenges, identity_limits, feedback FROM PUBLIC;

-- Call daily from the database scheduler too, including when the app is idle.
CREATE FUNCTION purge_identity_data() RETURNS void LANGUAGE sql AS $$
    DELETE FROM google_challenges WHERE expires_at <= now();
    DELETE FROM account_sessions WHERE expires_at <= now();
    DELETE FROM guest_sessions WHERE expires_at <= now();
    DELETE FROM identity_limits WHERE expires_at <= now();
    DELETE FROM feedback WHERE created_at <= now() - interval '30 days';
$$;
REVOKE ALL ON FUNCTION purge_identity_data() FROM PUBLIC;
