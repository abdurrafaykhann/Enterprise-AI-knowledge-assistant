-- Supabase setup for Atlas. ALREADY APPLIED to the project "ar6417402@gmail.com's Project" by the
-- assistant; kept here so it can be repeated on a new project (SQL editor -> New query).
-- Replace the two <...> passwords with long random letters+digits (they go inside connection URLs).
--
-- Why these choices:
--  * vector/pg_trgm go in the PUBLIC schema: Supabase defaults extensions to the "extensions" schema,
--    which new roles cannot see, so the vector type and <=> operator would not resolve.
--  * two roles: atlas_owner runs migrations and owns the tables; atlas_app is what the API uses.
--    atlas_app is neither superuser nor owner, so Postgres row-level security applies to it.
--  * tables owned by atlas_owner get no grants for Supabase's anon/authenticated roles, so the public
--    Data API cannot read them.

create extension if not exists vector schema public;
create extension if not exists pg_trgm schema public;

do $$
begin
  if not exists (select from pg_roles where rolname = 'atlas_owner') then
    create role atlas_owner login password '<OWNER-PASSWORD>' nosuperuser nocreatedb nocreaterole;
  end if;
  if not exists (select from pg_roles where rolname = 'atlas_app') then
    create role atlas_app login password '<APP-PASSWORD>' nosuperuser nocreatedb nocreaterole;
  end if;
end
$$;

grant connect on database postgres to atlas_owner, atlas_app;
grant usage, create on schema public to atlas_owner;
grant usage on schema public to atlas_app;
alter role atlas_owner set search_path = public;
alter role atlas_app set search_path = public;

-- Then run the migrations as atlas_owner (alembic upgrade head). Migration 0003 enables row-level
-- security and grants atlas_app its table privileges.
