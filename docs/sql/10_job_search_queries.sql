-- HireSphere Feature 10 — Unified Job Search & Filtering SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. Unified active job search across INTERNAL and EXTERNAL postings
SELECT
    j.job_id,
    j.origin_type,
    j.status,
    j.title,
    j.location,
    j.job_type,
    j.experience_level,
    j.posted_at,
    COALESCE(c.company_name, ej.source_company_name, js.source_name) AS employer_name
FROM jobs j
LEFT JOIN internal_jobs ij ON ij.job_id = j.job_id
LEFT JOIN companies c ON c.company_id = ij.company_id
LEFT JOIN external_jobs ej ON ej.job_id = j.job_id
LEFT JOIN job_sources js ON js.source_id = ej.source_id
WHERE j.status = 'ACTIVE'
ORDER BY j.posted_at DESC, j.job_id DESC
LIMIT 12 OFFSET 0;

-- 2. Unified search filtered by RoleCategory ordered by relevance score (5T + 2K + C)
SELECT
    j.job_id,
    j.origin_type,
    j.title,
    rc.category_name,
    jc.match_score,
    j.posted_at
FROM jobs j
INNER JOIN job_categories jc ON jc.job_id = j.job_id
INNER JOIN role_categories rc ON rc.category_id = jc.category_id
WHERE j.status = 'ACTIVE'
  AND rc.category_name = 'Backend Engineering'
ORDER BY jc.match_score DESC, j.posted_at DESC, j.job_id DESC
LIMIT 12 OFFSET 0;

-- 3. Multi-filter query including preserved EXPIRED external listings alongside ACTIVE jobs
SELECT DISTINCT
    j.job_id,
    j.origin_type,
    j.status,
    j.title,
    j.location,
    j.job_type,
    j.experience_level
FROM jobs j
LEFT JOIN internal_jobs ij ON ij.job_id = j.job_id
LEFT JOIN companies c ON c.company_id = ij.company_id
LEFT JOIN external_jobs ej ON ej.job_id = j.job_id
WHERE (j.status = 'ACTIVE' OR (j.origin_type = 'EXTERNAL' AND j.status = 'EXPIRED'))
  AND (
      j.title LIKE '%Python%'
      OR j.description LIKE '%Python%'
      OR c.company_name LIKE '%Python%'
      OR ej.source_company_name LIKE '%Python%'
  )
  AND j.location LIKE '%Remote%'
  AND j.job_type = 'REMOTE'
ORDER BY j.posted_at DESC, j.job_id DESC;
