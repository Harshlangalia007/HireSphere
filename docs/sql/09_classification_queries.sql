-- HireSphere Feature 09 — Rule-Based Keyword Classification SQL Reference
-- Database: MariaDB (hiresphere)

-- 1. Inspect seeded role categories and configured keyword rule counts
SELECT
    rc.category_id,
    rc.category_name,
    COUNT(ck.keyword_id) AS keyword_count,
    ROUND(AVG(ck.weight), 2) AS avg_weight
FROM role_categories rc
LEFT JOIN category_keywords ck ON ck.category_id = rc.category_id
GROUP BY rc.category_id, rc.category_name
ORDER BY rc.category_name ASC;

-- 2. Audit stored job_categories scores against exact SQL recalculation of (5T + 2K + C)
SELECT
    j.job_id,
    j.title,
    rc.category_name,
    SUM(jk.title_match_count) AS T,
    SUM(jk.description_match_count) AS K,
    SUM(ck.weight) AS C,
    (5 * SUM(jk.title_match_count) + 2 * SUM(jk.description_match_count) + SUM(ck.weight)) AS recomputed_score,
    jc.match_score AS stored_score,
    jc.classified_at
FROM job_categories jc
INNER JOIN jobs j ON j.job_id = jc.job_id
INNER JOIN role_categories rc ON rc.category_id = jc.category_id
INNER JOIN category_keywords ck ON ck.category_id = jc.category_id
INNER JOIN job_keywords jk ON jk.job_id = jc.job_id AND jk.keyword_id = ck.keyword_id
GROUP BY j.job_id, j.title, rc.category_name, jc.match_score, jc.classified_at
ORDER BY j.job_id ASC, jc.match_score DESC;

-- 3. Count active jobs per role category (feeds Feature 10 category filters & admin analytics)
SELECT
    rc.category_name,
    COUNT(jc.job_id) AS active_job_count,
    ROUND(AVG(jc.match_score), 2) AS avg_match_score
FROM role_categories rc
LEFT JOIN job_categories jc ON jc.category_id = rc.category_id
LEFT JOIN jobs j ON j.job_id = jc.job_id AND j.status = 'ACTIVE'
GROUP BY rc.category_id, rc.category_name
ORDER BY active_job_count DESC, rc.category_name ASC;

-- 4. Find jobs that currently have no assigned categories
SELECT
    j.job_id,
    j.origin_type,
    j.status,
    j.title
FROM jobs j
LEFT JOIN job_categories jc ON jc.job_id = j.job_id
WHERE jc.job_id IS NULL
ORDER BY j.job_id ASC;

-- 5. Inspect matched keywords per job for debugging false positives or rule weights
SELECT
    j.job_id,
    j.title,
    k.keyword_text,
    jk.title_match_count,
    jk.description_match_count
FROM job_keywords jk
INNER JOIN jobs j ON j.job_id = jk.job_id
INNER JOIN keywords k ON k.keyword_id = jk.keyword_id
ORDER BY j.job_id DESC, jk.title_match_count DESC, jk.description_match_count DESC;
