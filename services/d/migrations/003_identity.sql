-- D-01 is provisioned in the D schema by services.d.migrate.
-- Account and role data are initialized separately by services.d.seed.
CREATE TABLE departments (
    code text PRIMARY KEY CHECK (code ~ '^[A-Z]{2,10}$'),
    name text NOT NULL CHECK (btrim(name) <> '')
);

CREATE TABLE users (
    id text PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_-]{3,32}$'),
    display_name text NOT NULL CHECK (char_length(btrim(display_name)) BETWEEN 1 AND 40),
    user_type text NOT NULL CHECK (user_type IN ('STUDENT', 'STAFF')),
    department_id text NOT NULL REFERENCES departments(code),
    email text,
    status text NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISABLED')),
    password_salt bytea NOT NULL CHECK (octet_length(password_salt) = 32),
    password_hash bytea NOT NULL CHECK (octet_length(password_hash) = 32),
    password_iterations integer NOT NULL CHECK (password_iterations = 600000),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_unique_idx ON users(lower(email)) WHERE email IS NOT NULL;
CREATE INDEX users_department_status_idx ON users(department_id, status);

CREATE TABLE roles (
    code text PRIMARY KEY CHECK (code ~ '^[A-Z_]{2,32}$'),
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 20),
    description text NOT NULL DEFAULT '' CHECK (char_length(description) <= 100),
    builtin boolean NOT NULL DEFAULT false
);

CREATE TABLE role_permissions (
    role_code text NOT NULL REFERENCES roles(code) ON DELETE CASCADE,
    permission text NOT NULL,
    PRIMARY KEY (role_code, permission)
);
CREATE TABLE user_roles (
    user_id text NOT NULL REFERENCES users(id),
    role_code text NOT NULL REFERENCES roles(code),
    PRIMARY KEY (user_id, role_code)
);
CREATE INDEX user_roles_role_idx ON user_roles(role_code);

CREATE TABLE sessions (
    token_digest bytea PRIMARY KEY CHECK (octet_length(token_digest) = 32),
    user_id text NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL CHECK (expires_at > created_at),
    revoked_at timestamptz
);
CREATE INDEX sessions_user_idx ON sessions(user_id);
CREATE INDEX sessions_expiry_idx ON sessions(expires_at);

-- Sliding windows also cover unknown usernames, independently of the users table.
CREATE TABLE login_limits (
    bucket text PRIMARY KEY,
    attempts timestamptz[] NOT NULL DEFAULT '{}',
    locked_until timestamptz
);
