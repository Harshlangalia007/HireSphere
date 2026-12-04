-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/07_internal_job_queries.sql
-- Purpose: Explicit MariaDB SQL queries for Feature 07 (Internal Job
--          Management & Status History), demonstrating Class-Table Inheritance
--          joins (jobs <-> internal_jobs), company/recruiter joins, and
--          status transition history auditing.
-- =============================================================================

-- 1. List active internal jobs with company and posting recruiter details
SELECT
    j.job_id,
    j.title,
    j.job_type,
    j.experience_level,
    j.location,
    j.status,
    j.posted_at,
    j.expires_at,
    ij.closing_date,
    ij.salary_min,
    ij.salary_max,
    c.company_id,
    c.company_name,
    u.email AS posted_by_email
FROM jobs AS j
INNER JOIN internal_jobs AS ij
    ON j.job_id = ij.job_id
INNER JOIN companies AS c
    ON ij.company_id = c.company_id
INNER JOIN recruiters AS r
    ON ij.posted_by = r.recruiter_id
INNER JOIN users AS u
    ON r.user_id = u.user_id
WHERE j.origin_type = 'INTERNAL'
  AND j.status = 'ACTIVE'
ORDER BY j.posted_at DESC, j.job_id DESC;

-- 2. Inspect full lifecycle status history for an internal job
SELECT
    j.job_id,
    j.title,
    h.history_id,
    h.old_status,
    h.new_status,
    h.change_reason,
    h.changed_at
FROM jobs AS j
INNER JOIN job_status_history AS h
    ON j.job_id = h.job_id
WHERE j.job_id = 1
ORDER BY h.changed_at DESC, h.history_id DESC;
