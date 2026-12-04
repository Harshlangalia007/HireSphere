-- HireSphere Feature 13 — Application Withdrawal & Reapplication SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. Inspect full multi-attempt application history per candidate and job
SELECT
    a.application_id,
    a.candidate_id,
    a.job_id,
    j.title,
    a.attempt_number,
    a.application_status,
    a.applied_at
FROM applications a
INNER JOIN internal_jobs ij ON ij.job_id = a.job_id
INNER JOIN jobs j ON j.job_id = ij.job_id
ORDER BY a.candidate_id ASC, a.job_id ASC, a.attempt_number ASC;

-- 2. Verify no (candidate_id, job_id) pair has more than 1 non-withdrawn active attempt
SELECT
    candidate_id,
    job_id,
    COUNT(*) AS active_attempts
FROM applications
WHERE application_status <> 'WITHDRAWN'
GROUP BY candidate_id, job_id
HAVING COUNT(*) > 1;

-- 3. Summarize withdrawal and reapplication metrics per internal job
SELECT
    ij.job_id,
    j.title,
    COUNT(DISTINCT a.candidate_id) AS unique_applicants,
    COUNT(*) AS total_attempts,
    SUM(CASE WHEN a.application_status = 'WITHDRAWN' THEN 1 ELSE 0 END) AS withdrawn_attempts,
    SUM(CASE WHEN a.attempt_number > 1 THEN 1 ELSE 0 END) AS reapplications
FROM internal_jobs ij
INNER JOIN jobs j ON j.job_id = ij.job_id
LEFT JOIN applications a ON a.job_id = ij.job_id
GROUP BY ij.job_id, j.title
ORDER BY total_attempts DESC, ij.job_id DESC;
