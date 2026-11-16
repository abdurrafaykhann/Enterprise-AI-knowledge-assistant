"""Seed a SYNTHETIC demo organization (fictional "Northwind Freight").

Run:  uv run python -m app.seed [--reset]
Everything here is invented demonstration content. No real company or customer data.
"""

import argparse
import io
import os
import sys
from pathlib import Path

from sqlalchemy import select

from app.ai.embedder import build_embedder
from app.db.models import (
    CollectionAcl,
    Document,
    DocumentAcl,
    Membership,
    Organization,
    Permission,
    PrincipalType,
    Role,
    User,
)
from app.db.session import SessionLocal
from app.ingest.pipeline import WorkerContext, ingest_handler
from app.jobs import run_until_empty
from app.security import hash_password
from app.services import documents as svc
from app.services.documents import Actor
from app.storage import build_storage

CORPUS = Path(__file__).resolve().parents[1] / "eval" / "corpus"
DEMO_PASSWORD = "demo-password"  # public, synthetic demo accounts only

EXEC_COMP = """# Executive Compensation Bands (Restricted)

## Bands
Director level base salary band: 140,000 to 175,000 dollars. VP level band: 180,000 to 230,000 dollars.

## Bonus
Executive annual bonus targets are 20 percent of base for directors and 30 percent for VPs.
"""


def md_to_pdf(markdown: str) -> bytes:
    """Render simple markdown (# / ## / paragraphs) to a multi-page PDF."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    styles = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=styles["BodyText"], fontSize=12, leading=18, spaceAfter=14)
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=22, spaceAfter=18)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=15, spaceBefore=16, spaceAfter=8)
    flow = []
    for line in markdown.strip().split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("## "):
            flow.append(Paragraph(line[3:], h2))
        elif line.startswith("# "):
            flow.append(Paragraph(line[2:], h1))
        else:
            flow.append(Paragraph(line.replace("&", "&amp;"), body))
            flow.append(Spacer(1, 22))

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build(flow)
    return buf.getvalue()


def md_to_docx(markdown: str) -> bytes:
    import docx

    d = docx.Document()
    for line in markdown.strip().split("\n"):
        line = line.strip()
        if line.startswith("## "):
            d.add_heading(line[3:], level=2)
        elif line.startswith("# "):
            d.add_heading(line[2:], level=1)
        elif line:
            d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _user(db, org, name, email, role):
    user = User(email=email, name=name, password_hash=hash_password(DEMO_PASSWORD))
    db.add(user)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role=role))
    return user


def seed(reset: bool = False) -> None:
    storage, embedder = build_storage(), build_embedder()
    with SessionLocal() as db:
        existing = db.execute(
            select(Organization).where(Organization.slug == "northwind-freight")
        ).scalar_one_or_none()
        if existing and not reset:
            print("Demo organization already exists (use --reset to rebuild).")
            return
        if existing:
            keys = [
                k
                for (k,) in db.execute(
                    select(svc.DocumentVersion.file_key).where(
                        svc.DocumentVersion.org_id == existing.id
                    )
                )
            ]
            emails = [
                e
                for (e,) in db.execute(
                    select(User.email)
                    .join(Membership, Membership.user_id == User.id)
                    .where(Membership.org_id == existing.id)
                )
            ]
            db.delete(existing)
            for u in db.execute(select(User).where(User.email.in_(emails))).scalars():
                db.delete(u)
            db.commit()
            for k in keys:
                storage.delete(k)

        org = Organization(name="Northwind Freight", slug="northwind-freight")
        db.add(org)
        db.flush()
        amira = _user(db, org, "Amira Hassan", "amira@northwind.example", Role.admin)
        _user(db, org, "Ben Carter", "ben@northwind.example", Role.employee)
        chloe = _user(db, org, "Chloe Diaz", "chloe@northwind.example", Role.employee)
        db.commit()

        admin = Actor(user_id=amira.id, org_id=org.id, role="admin")
        policies = svc.Collection(
            org_id=org.id,
            name="Company Policies",
            description="HR, IT security and finance policies",
        )
        contracts = svc.Collection(
            org_id=org.id, name="Contracts", description="Supplier and customer agreements (Legal)"
        )
        db.add_all([policies, contracts])
        db.flush()
        db.add(
            CollectionAcl(
                org_id=org.id,
                collection_id=policies.id,
                principal_type=PrincipalType.org,
                principal_id=org.id,
                permission=Permission.read,
            )
        )
        db.add(
            CollectionAcl(
                org_id=org.id,
                collection_id=contracts.id,
                principal_type=PrincipalType.user,
                principal_id=chloe.id,
                permission=Permission.read,
            )
        )
        db.commit()

        def add(col, name, data):
            res = svc.upload(db, storage, admin, col.id, name, data, tags=["demo"])
            return res.document

        for stem in ("leave_policy", "remote_work_policy", "expense_policy"):
            add(
                policies,
                f"{stem}.pdf",
                md_to_pdf((CORPUS / f"{stem}.md").read_text(encoding="utf-8")),
            )
        add(
            policies,
            "security_policy.docx",
            md_to_docx((CORPUS / "security_policy.md").read_text(encoding="utf-8")),
        )
        for stem in ("supplier_contract_2024", "supplier_contract_2025"):
            add(
                contracts,
                f"{stem}.pdf",
                md_to_pdf((CORPUS / f"{stem}.md").read_text(encoding="utf-8")),
            )
        comp = add(policies, "executive_compensation.md", EXEC_COMP.encode())
        db.get(Document, comp.id).restricted = True  # collection access does NOT apply
        db.add(
            DocumentAcl(
                org_id=org.id,
                document_id=comp.id,
                principal_type=PrincipalType.user,
                principal_id=amira.id,
                permission=Permission.manage,
            )
        )
        db.commit()

        if os.environ.get("SEED_ENABLE_AGENT") == "true":  # public demo: let visitors try the agent
            from app.db.models import OrgSettings

            db.add(
                OrgSettings(
                    org_id=org.id,
                    agent_enabled=True,
                    enabled_tools=[
                        "search_knowledge",
                        "summarize_documents",
                        "compare_documents",
                        "extract_structured",
                        "generate_report",
                        "send_external",
                    ],
                )
            )
            db.commit()

        ctx = WorkerContext(storage=storage, embedder=embedder)
        n = run_until_empty(SessionLocal, {"ingest_version": ingest_handler(ctx)})
        print(f"Seeded Northwind Freight: 3 users, 2 collections, {n} documents indexed.")
        print(
            f"Demo accounts (password '{DEMO_PASSWORD}'): amira@ (admin), ben@, chloe@northwind.example"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    seed(parser.parse_args().reset)
    sys.exit(0)
