-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/04_recruiter_registration_queries.sql
-- Purpose: Explicit MariaDB SQL queries for Feature 04 (Recruiter Registration
--          & Employment Submission), demonstrating multi-table joins across
--          users, recruiters, recruiter_employments, and companies, plus
--          aggregate verification counts.
-- =============================================================================

-- 1. List all recruiters with their LinkedIn status, approval status, and
--    submitted company employment claims
SELECT
    u.user_id,
    u.email,
    u.account_status,
    r.recruiter_id,
    r.linkedin_status,
    r.approval_status,
    c.company_id,
    c.company_name,
    re.employer_name,
    re.verification_method,
    re.verification_status,
    re.checked_at,
    re.verified_at
FROM users AS u
INNER JOIN recruiters AS r
    ON u.user_id = r.user_id
LEFT JOIN recruiter_employments AS re
    ON r.recruiter_id = re.recruiter_id
LEFT JOIN companies AS c
    ON re.company_id = c.company_id
WHERE u.account_role = 'RECRUITER'
ORDER BY u.created_at DESC, c.company_name ASC;

-- 2. Count recruiters and employment claims grouped by company
SELECT
    c.company_id,
    c.company_name,
    c.company_status,
    COUNT(re.employment_id) AS total_claims,
    SUM(CASE WHEN re.verification_status = 'VERIFIED' THEN 1 ELSE 0 END) AS verified_claims,
    SUM(CASE WHEN re.verification_status = 'PENDING' THEN 1 ELSE 0 END) AS pending_claims
FROM companies AS c
LEFT JOIN recruiter_employments AS re
    ON c.company_id = re.company_id
GROUP BY c.company_id, c.company_name, c.company_status
ORDER BY total_claims DESC, c.company_name ASC;
