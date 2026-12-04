-- HireSphere Feature 11 — Saved Jobs (Bookmarks) SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. List all saved jobs for a candidate ordered by most recently bookmarked
SELECT
    sj.candidate_id,
    sj.job_id,
    sj.saved_at,
    j.origin_type,
    j.status,
    j.title,
    j.location,
    COALESCE(c.company_name, ej.source_company_name, js.source_name) AS employer_name
FROM saved_jobs sj
INNER JOIN jobs j ON j.job_id = sj.job_id
LEFT JOIN internal_jobs ij ON ij.job_id = j.job_id
LEFT JOIN companies c ON c.company_id = ij.company_id
LEFT JOIN external_jobs ej ON ej.job_id = j.job_id
LEFT JOIN job_sources js ON js.source_id = ej.source_id
WHERE sj.candidate_id = 1
ORDER BY sj.saved_at DESC;

-- 2. Inspect saved jobs that have become EXPIRED, CLOSED, or INACTIVE (retention check)
SELECT
    sj.candidate_id,
    j.job_id,
    j.title,
    j.origin_type,
    j.status,
    sj.saved_at
FROM saved_jobs sj
INNER JOIN jobs j ON j.job_id = sj.job_id
WHERE j.status <> 'ACTIVE'
ORDER BY sj.saved_at DESC;
