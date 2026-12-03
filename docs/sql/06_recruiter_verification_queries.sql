-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/06_recruiter_verification_queries.sql
-- Purpose: Explicit MariaDB SQL queries for Feature 06 (Recruiter Verification
--          & LinkedIn OIDC Integration), auditing LinkedIn identity status,
--          employment review state, and approval readiness.
-- =============================================================================

-- 1. Pending verification queue joining users, recruiters, employments, and companies
SELECT
    re.employment_id,
    u.email AS recruiter_email,
    r.linkedin_status,
    r.linkedin_member_id,
    r.linkedin_connected_at,
    r.approval_status,
    c.company_id,
    c.company_name,
    c.website,
    re.employer_name,
    re.verification_status
FROM recruiter_employments AS re
INNER JOIN recruiters AS r
    ON re.recruiter_id = r.recruiter_id
INNER JOIN users AS u
    ON r.user_id = u.user_id
INNER JOIN companies AS c
    ON re.company_id = c.company_id
WHERE re.verification_status = 'PENDING'
ORDER BY r.linkedin_status = 'CONNECTED' DESC, u.created_at ASC;

-- 2. Summary of recruiters ready to post internal jobs (APPROVED + active VERIFIED employment)
SELECT
    r.recruiter_id,
    u.email,
    r.linkedin_status,
    r.approval_status,
    COUNT(re.employment_id) AS verified_active_companies
FROM recruiters AS r
INNER JOIN users AS u
    ON r.user_id = u.user_id
INNER JOIN recruiter_employments AS re
    ON r.recruiter_id = re.recruiter_id
INNER JOIN companies AS c
    ON re.company_id = c.company_id
WHERE u.account_status = 'ACTIVE'
  AND r.approval_status = 'APPROVED'
  AND re.verification_status = 'VERIFIED'
  AND c.company_status = 'ACTIVE'
GROUP BY r.recruiter_id, u.email, r.linkedin_status, r.approval_status;
