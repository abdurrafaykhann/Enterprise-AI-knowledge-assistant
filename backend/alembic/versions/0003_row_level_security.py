"""row level security: a second, database-enforced layer of organization isolation

Revision ID: 0003
Revises: 0002

Every tenant table gets a policy: a row is visible/writable only when its org_id equals the
`app.org_id` setting of the current session. If the setting is unset the policy matches nothing.
The API connects as the non-superuser `atlas_app` role (superusers and table owners bypass RLS);
the worker, migrations and seed run as the owner.
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "collections", "collection_acl", "documents", "document_acl", "document_versions", "chunks",
    "conversations", "messages", "message_sources", "feedback", "tool_calls", "pending_actions",
    "reports", "usage_counters", "org_settings",
]
POLICY = "org_id = nullif(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({POLICY}) WITH CHECK ({POLICY})"
        )
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'atlas_app') THEN
            GRANT USAGE ON SCHEMA public TO atlas_app;
            GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO atlas_app;
            GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO atlas_app;
            ALTER DEFAULT PRIVILEGES IN SCHEMA public
              GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO atlas_app;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
