"""Answer-quality evaluation against a RUNNING API with a live model.

Usage (API on :8010 with a live AI key, demo data seeded):
    uv run python -m eval.run_answers [--base http://localhost:8010]

For every golden question it records the answer, support label, cited documents and latency, then
computes simple heuristics. The heuristics are rough (word overlap), so the full answers are saved
for a human to read; do not treat the percentages as a rigorous accuracy score.
"""

import argparse
import http.cookiejar
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9@.]+", " ", s.lower()).strip()


def fact_present(expected: str, answer: str) -> bool:
    toks = [t for t in _norm(expected).split() if len(t) >= 4 or any(c.isdigit() for c in t)]
    hay = _norm(answer)
    return bool(toks) and sum(t in hay for t in toks) / len(toks) >= 0.6


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:7861")
    ap.add_argument("--email", default="amira@northwind.example")  # admin: can read the whole corpus
    ap.add_argument("--pause", type=float, default=2.5)
    args = ap.parse_args()

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login = opener.open(urllib.request.Request(
        args.base + "/api/auth/login",
        json.dumps({"email": args.email, "password": "demo-password"}).encode(),
        {"Content-Type": "application/json"}))
    csrf = json.load(login)["csrf_token"]
    cookie = login.headers["Set-Cookie"].split(";")[0]  # production cookies are Secure: send by hand

    def ask(q: str) -> dict:
        req = urllib.request.Request(
            args.base + "/api/chat", json.dumps({"question": q, "stream": False}).encode(),
            {"Content-Type": "application/json", "X-CSRF-Token": csrf, "Cookie": cookie})
        started = time.time()
        try:
            data = json.load(opener.open(req, timeout=120))
        except urllib.error.HTTPError as exc:
            return {"error": exc.code, "body": exc.read().decode()[:200], "secs": round(time.time() - started, 1)}
        data["secs"] = round(time.time() - started, 1)
        return data

    golden = json.loads((ROOT / "golden.json").read_text(encoding="utf-8"))
    rows = []
    for item in golden["in_corpus"]:
        d = ask(item["q"])
        time.sleep(args.pause)
        if "error" in d:
            rows.append({"q": item["q"], "kind": "in", "error": d})
            continue
        cited = sorted({s["document_name"] for s in d["sources"] if s["cited"]})
        rows.append({
            "q": item["q"], "kind": "in", "level": d["support_level"], "answer": d["answer"],
            "cited": cited, "expected_doc": item["doc"], "secs": d["secs"],
            "doc_cited": Path(item["doc"]).stem in {Path(c).stem for c in cited}, "fact_present": fact_present(item["contains"], d["answer"]),
            "invalid_citations": d["invalid_citations"],
        })
    for q in golden["out_of_corpus"]:
        d = ask(q)
        time.sleep(args.pause)
        rows.append({"q": q, "kind": "out", **({"error": d} if "error" in d else
                    {"level": d["support_level"], "answer": d["answer"], "secs": d["secs"]})})

    ins = [r for r in rows if r["kind"] == "in" and "error" not in r]
    outs = [r for r in rows if r["kind"] == "out" and "error" not in r]
    errors = [r for r in rows if "error" in r]
    summary = {
        "in_corpus_answered": len(ins), "out_of_corpus_answered": len(outs), "errors": len(errors),
        "in_supported_or_partial": sum(r["level"] in ("supported", "partial") for r in ins),
        "in_expected_doc_cited": sum(r["doc_cited"] for r in ins),
        "in_fact_present_heuristic": sum(r["fact_present"] for r in ins),
        "in_marked_unverified": sum(r["level"] == "unverified" for r in ins),
        "in_wrongly_not_found": sum(r["level"] == "not_found" for r in ins),
        "out_correctly_not_found": sum(r["level"] == "not_found" for r in outs),
        "median_seconds": sorted(r["secs"] for r in ins + outs)[len(ins + outs) // 2] if ins + outs else None,
        "caveat": "Heuristics use word overlap; read the saved answers. Small synthetic set.",
    }
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "answers.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
