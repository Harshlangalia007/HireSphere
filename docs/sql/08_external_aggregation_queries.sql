-- HireSphere Feature 08 — External Job Aggregation & Fetch Logging SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. List enabled external ATS sources and latest sync timestamp
SELECT
    source_id,
    source_name,
    source_type,
    base_url,
    is_enabled,
    last_fetch_at
FROM job_sources
WHERE is_enabled = 1
ORDER BY source_name ASC;

-- 2. Recent fetch run history and per-source ingestion counts
SELECT
    fl.fetch_log_id,
    js.source_name,
    fl.fetch_status,
    fl.jobs_fetched,
    fl.jobs_added,
    fl.jobs_updated,
    fl.started_at,
    fl.completed_at,
    fl.error_summary
FROM fetch_logs fl
INNER JOIN job_sources js ON js.source_id = fl.source_id
ORDER BY fl.started_at DESC, fl.fetch_log_id DESC
LIMIT 25;

-- 3. Active vs expired external jobs grouped by source
SELECT
    js.source_name,
    j.status,
    COUNT(*) AS job_count
FROM external_jobs ej
INNER JOIN jobs j ON j.job_id = ej.job_id
INNER JOIN job_sources js ON js.source_id = ej.source_id
GROUP BY js.source_name, j.status
ORDER BY js.source_name ASC, j.status ASC;

-- 4. Identify stale ACTIVE external jobs absent from recent consecutive clean fetches
-- (Parameterized N = 2 consecutive clean non-empty fetch logs per source)
SELECT
    ej.job_id,
    js.source_name,
    ej.external_reference,
    j.title,
    ej.last_seen_at
FROM external_jobs ej
INNER JOIN jobs j ON j.job_id = ej.job_id
INNER JOIN job_sources js ON js.source_id = ej.source_id
WHERE j.origin_type = 'EXTERNAL'
  AND j.status = 'ACTIVE'
  AND ej.source_id = 1
  AND COALESCE(ej.last_seen_at, ej.fetched_at) < (
      SELECT MIN(recent.started_at)
      FROM (
          SELECT started_at
          FROM fetch_logs
          WHERE source_id = 1
            AND fetch_status = 'SUCCESS'
            AND jobs_fetched > 0
            AND completed_at IS NOT NULL
          ORDER BY started_at DESC, fetch_log_id DESC
          LIMIT 2
      ) AS recent
  );

-- 5. Sample external job detail query joining parent jobs and job_sources
SELECT
    j.job_id,
    j.title,
    j.status,
    j.job_type,
    j.experience_level,
    j.location,
    ej.source_company_name,
    ej.external_reference,
    ej.original_url,
    ej.last_seen_at,
    js.source_name
FROM jobs j
INNER JOIN external_jobs ej ON ej.job_id = j.job_id
INNER JOIN job_sources js ON js.source_id = ej.source_id
WHERE j.origin_type = 'EXTERNAL'
ORDER BY j.posted_at DESC
LIMIT 20;

-- 6. Balanced active external jobs distribution across companies (Target = 10 active)
SELECT
    js.source_name,
    COUNT(CASE WHEN j.status = 'ACTIVE' THEN 1 END) AS active_jobs,
    COUNT(CASE WHEN j.status = 'EXPIRED' THEN 1 END) AS expired_jobs,
    COUNT(*) AS total_historical_jobs
FROM job_sources js
LEFT JOIN external_jobs ej ON ej.source_id = js.source_id
LEFT JOIN jobs j ON j.job_id = ej.job_id
GROUP BY js.source_id, js.source_name
ORDER BY active_jobs DESC, js.source_name ASC;
