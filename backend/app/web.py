"""Optional single-container mode: the API also serves the built frontend, and a public-demo guard.

Both are off by default. They exist so the whole product can run as ONE container on a free host.
"""

import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

# Pages need a real CSP (the API's `default-src 'none'` would blank the app). No inline scripts.
PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; "
    "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)
API_CSP = "default-src 'none'; frame-ancestors 'none'"


def csp_for(path: str) -> str:
    return API_CSP if path.startswith("/api") else PAGE_CSP


def install_frontend(app: FastAPI, directory: str | Path) -> bool:
    """Serve a built single-page app (index.html + assets) for every non-API path."""
    root = Path(directory).resolve()
    index = root / "index.html"
    if not index.is_file():
        return False

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        candidate = (root / path).resolve()
        if path and root in candidate.parents and candidate.is_file():  # never leaves the folder
            headers = (
                {"Cache-Control": "public, max-age=31536000, immutable"}
                if "/assets/" in f"/{path}"
                else {}
            )
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})  # client-side routes

    return True


# ---- public demo guard -------------------------------------------------------------------------

_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
# Things a visitor on the shared demo accounts must not change. Asking questions, feedback, deleting
# one's own conversations, and running agent tools stay allowed.
_BLOCKED = re.compile(
    r"^/api/(documents|collections|org|admin|auth/password)(/|$)",
)


def demo_blocked(method: str, path: str) -> bool:
    return method in _UNSAFE and bool(_BLOCKED.match(path))


def demo_guard_response() -> JSONResponse:
    return JSONResponse(
        {
            "detail": "The public demo is read-only: uploads, sharing, members and settings are disabled."
        },
        status_code=403,
    )


def block_if_demo(request: Request) -> JSONResponse | None:
    return demo_guard_response() if demo_blocked(request.method, request.url.path) else None
