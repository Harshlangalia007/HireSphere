-- HireSphere Feature 12 — Job Applications (Internal & External Redirect) SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. Candidate application tracker across internal jobs and companies
SELECT
    a.application_id,
    a.attempt_number,
    a.application_status,
    a.applied_at,
    j.job_id,
    j.title,
    c.company_name
FROM applications a
INNER JOIN internal_jobs ij ON ij.job_id = a.job_id
INNER JOIN jobs j ON j.job_id = ij.job_id
INNER JOIN companies c ON c.company_id = ij.company_id
WHERE a.candidate_id = 1
ORDER BY a.applied_at DESC, a.application_id DESC;

-- 2. Recruiter applicant pipeline for a specific internal job
SELECT
    a.application_id,
    cand.full_name,
    u.email,
    cand.location,
    a.attempt_number,
    a.application_status,
    a.applied_at
FROM applications a
INNER JOIN candidates cand ON cand.candidate_id = a.candidate_id
INNER JOIN users u ON u.user_id = cand.user_id
WHERE a.job_id = 1
ORDER BY a.applied_at DESC, a.application_id DESC;

-- 3. Active vs historical application status distribution per company job
SELECT
    ij.job_id,
    j.title,
    a.application_status,
    COUNT(*) AS application_count
FROM internal_jobs ij
INNER JOIN jobs j ON j.job_id = ij.job_id
LEFT JOIN applications a ON a.job_id = ij.job_id
WHERE ij.company_id = 1
GROUP BY ij.job_id, j.title, a.application_status
ORDER BY ij.job_id DESC, application_count DESC;
