-- Run ONCE with psql as a PostgreSQL administrator (see docs/DOCUMENTACION_TECNICA.md).
-- \password asks for the new password, so it is never saved in this file.

CREATE ROLE quality_app LOGIN;
\password quality_app

CREATE DATABASE quality_reporting OWNER quality_app;

-- Automated tests delete their data, so they need a separate database.
CREATE DATABASE quality_reporting_test OWNER quality_app;
