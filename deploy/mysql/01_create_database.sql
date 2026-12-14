-- PoRR production database (MySQL 8.x). Run as a MySQL administrator.
-- Replace every CHANGE-ME value. Keep the passwords out of Git (put them in .env on the server only).

CREATE DATABASE IF NOT EXISTS porr_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- 1) Migration account: used only to run `manage.py migrate` during deployments.
--    TRIGGER is needed because the audit table is protected by triggers.
CREATE USER IF NOT EXISTS 'porr_migrate'@'localhost' IDENTIFIED BY 'CHANGE-ME-migrate-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, DROP, INDEX, REFERENCES, TRIGGER
  ON porr_db.* TO 'porr_migrate'@'localhost';

-- 2) Runtime account: what the web application uses day to day (least privilege, no DDL).
CREATE USER IF NOT EXISTS 'porr_app'@'localhost' IDENTIFIED BY 'CHANGE-ME-app-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON porr_db.* TO 'porr_app'@'localhost';

FLUSH PRIVILEGES;

-- Notes
-- * If binary logging is enabled, creating triggers may require
--   SET GLOBAL log_bin_trust_function_creators = 1;  (ask the DBA)
-- * The audit table (audit_auditevent) rejects UPDATE and DELETE through database
--   triggers created by migration audit/0003, for every account.
-- * Use the migration account in .env only while running migrations, then switch
--   DB_USER/DB_PASSWORD back to porr_app.
