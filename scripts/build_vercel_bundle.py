"""Assemble the read-only public demo as a Vercel project in .vercel-stage/.

    python scripts/build_vercel_bundle.py

Result (deploy it with `cd .vercel-stage && vercel`):
    public/            the built frontend (static)
    api/index.py       serverless entry point (the FastAPI app)
    backend/app/       backend code only (no tests, no ML, no worker)
    demo_storage/      the seeded demo documents (read-only; produced by seeding with STORAGE_PATH set here)
    requirements.txt   slim runtime dependencies, versions taken from backend/uv.lock
    vercel.json

The function needs only these secrets as Vercel environment variables: APP_DATABASE_URL (the restricted
role), GROQ_API_KEY and/or GOOGLE_API_KEY. The database OWNER credentials never go to Vercel.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / ".vercel-stage"

# Direct runtime dependencies of the serverless demo (no fastembed/onnxruntime, PDF/Word parsers, worker).
RUNTIME = ["fastapi", "pydantic", "pydantic-settings", "sqlalchemy", "psycopg", "pgvector", "structlog",
           "numpy", "httpx", "argon2-cffi", "python-multipart", "starlette"]

INDEX_PY = '''"""Vercel entry point: the read-only Atlas demo API as one serverless function."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

for key, value in {
    "APP_ENV": "production",
    "DEMO_READONLY": "true",
    "EMBEDDER": "gemini",
    "EMBEDDING_MODEL": "gemini-embedding-001",
    "EMBEDDED_WORKER": "false",
    "DB_NULL_POOL": "true",
    "STORAGE_PATH": str(ROOT / "demo_storage"),
    "LLM_PROVIDER": "auto",
}.items():
    os.environ.setdefault(key, value)

from app.main import app  # noqa: E402,F401
'''

VERCEL_JSON = {
    "$schema": "https://openapi.vercel.sh/vercel.json",
    "framework": None,
    "outputDirectory": "public",
    "regions": ["sin1"],  # next to the Supabase project (ap-southeast-1)
    "functions": {"api/index.py": {"maxDuration": 60, "includeFiles": "{backend/**,demo_storage/**}"}},
    "rewrites": [
        {"source": "/api/(.*)", "destination": "/api/index"},
        {"source": "/((?!api/).*)", "destination": "/index.html"},
    ],
    "headers": [{"source": "/(.*)", "headers": [
        {"key": "X-Content-Type-Options", "value": "nosniff"},
        {"key": "X-Frame-Options", "value": "DENY"},
        {"key": "Referrer-Policy", "value": "no-referrer"},
    ]}],
}


def locked_versions() -> dict[str, str]:
    out = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project"],
                         cwd=ROOT / "backend", capture_output=True, text=True, check=True).stdout
    versions = {}
    for line in out.splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?==([^\s;]+)", line)
        if m:
            versions[m.group(1).lower().replace("_", "-")] = m.group(2)
    return versions


def main() -> None:
    keep = STAGE / "demo_storage"
    if not keep.exists():
        sys.exit("Seed the demo first so .vercel-stage/demo_storage exists (see docs/DEPLOYMENT.md).")
    for name in ("public", "api", "backend", "requirements.txt", "vercel.json"):
        target = STAGE / name
        shutil.rmtree(target) if target.is_dir() else target.unlink(missing_ok=True)

    npm = "npm.cmd" if sys.platform == "win32" else "npm"
    subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    shutil.copytree(ROOT / "frontend" / "dist", STAGE / "public")
    shutil.copytree(ROOT / "backend" / "app", STAGE / "backend" / "app",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "seed.py", "worker.py"))
    (STAGE / "api").mkdir()
    (STAGE / "api" / "index.py").write_text(INDEX_PY, encoding="utf-8")
    (STAGE / "vercel.json").write_text(json.dumps(VERCEL_JSON, indent=2), encoding="utf-8")

    versions = locked_versions()
    lines = []
    for pkg in RUNTIME:
        extra = "[binary]" if pkg == "psycopg" else ""
        v = versions.get(pkg)
        lines.append(f"{pkg}{extra}=={v}" if v else f"{pkg}{extra}")
    (STAGE / "requirements.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    size = sum(f.stat().st_size for f in STAGE.rglob("*") if f.is_file())
    print(f"bundle ready in {STAGE} ({size / 1e6:.1f} MB); requirements:\n" + "\n".join(lines))


if __name__ == "__main__":
    main()
