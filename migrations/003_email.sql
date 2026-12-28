-- Apply transactionally before enabling a sender. Never backfill Google identities.
CREATE TABLE email_credentials (
    principal text PRIMARY KEY CHECK (principal ~ '^[a-f0-9]{64}$'),
    email text NOT NULL UNIQUE CHECK (email = lower(email) AND length(email) <= 254),
    display_name text CHECK (length(display_name) <= 80),
    password_hash text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
    verified boolean NOT NULL DEFAULT false,
    token_hash text UNIQUE,
    deadline timestamptz,
    CHECK ((token_hash IS NULL) = (deadline IS NULL)),
    CHECK (verified OR token_hash IS NOT NULL)
);
CREATE INDEX email_expiry ON email_credentials (deadline) WHERE deadline IS NOT NULL;
REVOKE ALL ON email_credentials FROM PUBLIC;

CREATE FUNCTION purge_email_data() RETURNS void LANGUAGE sql AS $$
    DELETE FROM email_credentials WHERE NOT verified AND deadline <= now();
    UPDATE email_credentials SET token_hash = NULL, deadline = NULL
      WHERE verified AND deadline <= now();
$$;
REVOKE ALL ON FUNCTION purge_email_data() FROM PUBLIC;

-- Only verified identities participate. Membership controls word accounting
-- alone, never access to another principal's credentials, feedback or sessions.
CREATE TABLE word_pools (
    principal text PRIMARY KEY CHECK (principal ~ '^[a-f0-9]{64}$'),
    pool text NOT NULL CHECK (pool ~ '^[a-f0-9]{64}$')
);
CREATE INDEX word_pool_members ON word_pools (pool);
REVOKE ALL ON word_pools FROM PUBLIC;
