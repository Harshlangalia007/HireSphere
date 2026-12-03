-- =============================================================================
-- HireSphere DBMS Academic Reference
-- File: docs/sql/01_schema_inspection.sql
-- Purpose: Read-only SQL queries used in Feature 01 to inspect the existing
--          hiresphere MariaDB schema, constraints, indexes, and row counts.
-- Safety: Strictly read-only (SELECT / SHOW). Does not modify any data or DDL.
-- =============================================================================

-- 1. Confirm MariaDB server version and active database
SELECT VERSION() AS mariadb_version, DATABASE() AS active_database;

-- 2. List all base tables and views in hiresphere
SHOW FULL TABLES;

-- 3. Inspect table metadata, storage engines, collations, and estimated rows
SELECT
    TABLE_NAME,
    TABLE_TYPE,
    ENGINE,
    TABLE_COLLATION,
    CREATE_TIME
FROM INFORMATION_SCHEMA.TABLES
WHERE TABLE_SCHEMA = 'hiresphere'
ORDER BY TABLE_NAME;

-- 4. Inspect all primary keys, unique constraints, foreign keys, and check constraints
SELECT
    tc.TABLE_NAME,
    tc.CONSTRAINT_NAME,
    tc.CONSTRAINT_TYPE,
    kcu.COLUMN_NAME,
    kcu.REFERENCED_TABLE_NAME,
    kcu.REFERENCED_COLUMN_NAME
FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS AS tc
LEFT JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE AS kcu
    ON tc.CONSTRAINT_SCHEMA = kcu.CONSTRAINT_SCHEMA
   AND tc.TABLE_NAME = kcu.TABLE_NAME
   AND tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
WHERE tc.TABLE_SCHEMA = 'hiresphere'
ORDER BY tc.TABLE_NAME, tc.CONSTRAINT_TYPE, tc.CONSTRAINT_NAME, kcu.ORDINAL_POSITION;

-- 5. Inspect all indexes across hiresphere tables
SELECT
    TABLE_NAME,
    INDEX_NAME,
    NON_UNIQUE,
    SEQ_IN_INDEX,
    COLUMN_NAME,
    INDEX_TYPE
FROM INFORMATION_SCHEMA.STATISTICS
WHERE TABLE_SCHEMA = 'hiresphere'
ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX;

-- 6. Inspect exact DDL for key domain tables (repeat for each table as needed)
SHOW CREATE TABLE users;
SHOW CREATE TABLE jobs;
SHOW CREATE TABLE internal_jobs;
SHOW CREATE TABLE external_jobs;
SHOW CREATE TABLE applications;
SHOW CREATE TABLE saved_jobs;
