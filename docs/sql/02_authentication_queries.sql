-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/02_authentication_queries.sql
-- Purpose: Schema migration (Option B: users.last_login) and explicit MariaDB
--          SQL queries demonstrating authentication, 1:1 user-candidate mapping,
--          role counts, and integrity constraints.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Controlled Schema Update (Option B — Applied by accounts.0002_add_users_last_login)
-- -----------------------------------------------------------------------------
-- Forward SQL:
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS last_login DATETIME NULL AFTER password_hash;

-- Rollback SQL (if ever needed):
-- ALTER TABLE users DROP COLUMN IF EXISTS last_login;

-- -----------------------------------------------------------------------------
-- 2. Verify updated `users` structure
-- -----------------------------------------------------------------------------
SHOW CREATE TABLE users;

-- -----------------------------------------------------------------------------
-- 3. Explicit SQL Queries for Authentication & Single-Role Auditing
-- -----------------------------------------------------------------------------

-- Count accounts grouped by role and status (aggregate query)
SELECT
    account_role,
    account_status,
    COUNT(*) AS total_accounts
FROM users
GROUP BY account_role, account_status
ORDER BY account_role, account_status;

-- Verify 1:1 relationship between CANDIDATE users and candidates profile rows (LEFT JOIN)
SELECT
    u.user_id,
    u.email,
    u.account_role,
    u.account_status,
    u.last_login,
    c.candidate_id,
    c.full_name
FROM users AS u
LEFT JOIN candidates AS c
    ON u.user_id = c.user_id
WHERE u.account_role = 'CANDIDATE'
ORDER BY u.created_at DESC;

-- Integrity check: detect any CANDIDATE account missing a candidates row
SELECT
    u.user_id,
    u.email
FROM users AS u
LEFT JOIN candidates AS c
    ON u.user_id = c.user_id
WHERE u.account_role = 'CANDIDATE'
  AND c.candidate_id IS NULL;
