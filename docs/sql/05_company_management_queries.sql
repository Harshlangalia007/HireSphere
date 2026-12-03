-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/05_company_management_queries.sql
-- Purpose: Explicit MariaDB SQL queries for Feature 05 (Company Management &
--          Recruiter Associations), demonstrating Many-to-Many associations via
--          recruiter_employments, filtered conditional aggregation, and team
--          verification reporting.
-- =============================================================================

-- 1. List active companies with counts of total and verified recruiters
--    (LEFT JOIN + conditional SUM/COUNT aggregation)
SELECT
    c.company_id,
    c.company_name,
    c.industry,
    c.location,
    c.website,
    c.company_status,
    COUNT(re.employment_id) AS total_associated_recruiters,
    SUM(CASE WHEN re.verification_status = 'VERIFIED' THEN 1 ELSE 0 END) AS verified_recruiters,
    SUM(CASE WHEN re.verification_status = 'PENDING' THEN 1 ELSE 0 END) AS pending_recruiters
FROM companies AS c
LEFT JOIN recruiter_employments AS re
    ON c.company_id = re.company_id
WHERE c.company_status = 'ACTIVE'
GROUP BY
    c.company_id,
    c.company_name,
    c.industry,
    c.location,
    c.website,
    c.company_status
ORDER BY verified_recruiters DESC, c.company_name ASC;

-- 2. Inspect all recruiters associated with a given company (Many-to-Many join
--    across companies, recruiter_employments, recruiters, and users)
SELECT
    c.company_name,
    u.email AS recruiter_email,
    r.linkedin_status,
    r.approval_status,
    re.employer_name,
    re.verification_method,
    re.verification_status,
    re.verified_at
FROM companies AS c
INNER JOIN recruiter_employments AS re
    ON c.company_id = re.company_id
INNER JOIN recruiters AS r
    ON re.recruiter_id = r.recruiter_id
INNER JOIN users AS u
    ON r.user_id = u.user_id
WHERE c.company_id = 1
ORDER BY re.verification_status, u.email;
