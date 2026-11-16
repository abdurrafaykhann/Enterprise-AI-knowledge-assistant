-- Least-privilege role the API connects as, so Postgres row-level security actually applies
-- (superusers and table owners bypass RLS). DEMO PASSWORD: change it for any real deployment.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'atlas_app') THEN
    CREATE ROLE atlas_app LOGIN PASSWORD 'atlas_app' NOSUPERUSER NOCREATEDB NOCREATEROLE;
  END IF;
END
$$;
GRANT CONNECT ON DATABASE atlas TO atlas_app;
