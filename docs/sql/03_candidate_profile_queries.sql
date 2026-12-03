-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/03_candidate_profile_queries.sql
-- Purpose: Explicit MariaDB SQL queries for Feature 03 (Candidate Profile &
--          Resume Management), demonstrating joins, conditional aggregation,
--          and profile completeness reporting.
-- =============================================================================

-- 1. View candidate profile details joined with account status and email
SELECT
    c.candidate_id,
    u.user_id,
    u.email,
    u.account_status,
    c.full_name,
    c.phone,
    c.location,
    c.resume_url,
    CASE
        WHEN c.resume_url IS NULL OR c.resume_url = '' THEN 'NONE'
        WHEN c.resume_url LIKE 'http://%' OR c.resume_url LIKE 'https://%' THEN 'EXTERNAL_URL'
        WHEN c.resume_url LIKE 'resumes/%' THEN 'UPLOADED_FILE'
        ELSE 'OTHER'
    END AS resume_type
FROM candidates AS c
INNER JOIN users AS u
    ON c.user_id = u.user_id
ORDER BY c.candidate_id DESC;

-- 2. Aggregate summary of candidate profile & resume completeness
SELECT
    COUNT(*) AS total_candidates,
    SUM(CASE WHEN resume_url IS NOT NULL AND resume_url <> '' THEN 1 ELSE 0 END) AS with_resume,
    SUM(CASE WHEN resume_url LIKE 'resumes/%' THEN 1 ELSE 0 END) AS uploaded_resumes,
    SUM(CASE WHEN resume_url LIKE 'http://%' OR resume_url LIKE 'https://%' THEN 1 ELSE 0 END) AS external_resume_links,
    SUM(CASE WHEN phone IS NOT NULL AND phone <> ''
              AND location IS NOT NULL AND location <> ''
              AND profile_summary IS NOT NULL AND profile_summary <> ''
              AND resume_url IS NOT NULL AND resume_url <> ''
             THEN 1 ELSE 0 END) AS fully_completed_profiles
FROM candidates;
