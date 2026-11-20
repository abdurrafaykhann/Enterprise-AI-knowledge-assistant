"""Retrieval evaluation and relevance-gate calibration against a RUNNING API (read-only calls).

Usage (API on :7861 with the demo seeded):
    uv run python -m eval.run_retrieval_api [--base http://localhost:7861] [--tag gemini]

It only calls GET /api/search as the demo admin, so it never modifies data. It records recall@k,
MRR, and how a range of gate thresholds would treat answerable vs unanswerable questions.
"""

import argparse
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_KEYWORD_RANK = 0.05  # keep in sync with app.services.chat.MIN_KEYWORD_RANK


def passes(hits: list[dict], threshold: float) -> bool:
    return any(
        (h["similarity"] is not None and h["similarity"] >= threshold)
        or (h["keyword_rank"] is not None and h["keyword_rank"] >= MIN_KEYWORD_RANK)
        for h in hits
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:7861")
    ap.add_argument("--tag", default="api")
    ap.add_argument("--email", default="amira@northwind.example")
    args = ap.parse_args()

    import http.cookiejar

    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    login = urllib.request.Request(
        args.base + "/api/auth/login",
        json.dumps({"email": args.email, "password": "demo-password"}).encode(),
        {"Content-Type": "application/json"},
    )
    resp = op.open(login)
    cookie = resp.headers["Set-Cookie"].split(";")[0]  # production cookies are Secure; send by hand

    def search(q: str) -> list[dict]:
        url = f"{args.base}/api/search?q={urllib.parse.quote(q)}&top_k=6"
        req = urllib.request.Request(url, headers={"Cookie": cookie})
        data = json.load(op.open(req, timeout=60))
        time.sleep(0.4)
        return data

    golden = json.loads((ROOT / "golden.json").read_text(encoding="utf-8"))
    ranks, ins, failures = [], [], []
    for item in golden["in_corpus"]:
        hits = search(item["q"])
        ins.append(hits)
        stem = Path(item["doc"]).stem
        rank = next(
            (
                i + 1
                for i, h in enumerate(hits)
                if Path(h["document_name"]).stem == stem
                and item["contains"].lower().replace("  ", " ") in " ".join(h["excerpt"].lower().split())
            ),
            None,
        )
        ranks.append(rank)
        if rank is None or rank > 3:
            failures.append({"q": item["q"], "rank": rank, "top": [(h["document_name"], h["excerpt"][:50]) for h in hits[:3]]})
    outs = [search(q) for q in golden["out_of_corpus"]]

    n = len(ranks)
    best = lambda hs: max((h["similarity"] or 0) for h in hs)  # noqa: E731
    result = {
        "tag": args.tag,
        "questions": n,
        "recall_at_1": sum(r == 1 for r in ranks) / n,
        "recall_at_3": sum(bool(r and r <= 3) for r in ranks) / n,
        "recall_at_6": sum(bool(r) for r in ranks) / n,
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
        "failures": failures,
        "in_corpus_best_similarity": sorted(round(best(h), 3) for h in ins),
        "out_of_corpus_best_similarity": sorted(round(best(h), 3) for h in outs),
        "gate_sweep": {
            str(t): {
                "in_corpus_passed": f"{sum(passes(h, t) for h in ins)}/{len(ins)}",
                "out_of_corpus_abstained": f"{sum(not passes(h, t) for h in outs)}/{len(outs)}",
            }
            for t in [x / 100 for x in range(30, 90, 5)]
        },
    }
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / f"retrieval_{args.tag}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "failures"}, indent=1))
    print("failures:", result["failures"])


if __name__ == "__main__":
    main()
