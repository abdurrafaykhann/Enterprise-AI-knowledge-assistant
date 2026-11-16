# Case study: building a knowledge assistant you can trust

## The problem

Company knowledge lives in PDFs and Word files. A chatbot over them is easy to demo and easy to get wrong in ways that matter at work: it invents answers, it cites nothing, and it can quietly show one team another team's documents. I wanted to build the version where those three failures are designed out and **proven absent by tests**, not promised in a README.

## Principles

1. **Say "I don't know."** Abstain when retrieval finds nothing relevant, and never let the abstention reach the user as model text.
2. **Every claim has a source**, and the source is checked in code, not trusted from the model.
3. **Permissions belong in the query.** Unauthorized rows are never retrieved, ranked or sent to a model.
4. **Be honest about what ran.** Separate what is tested, what needs credentials, and what is only configured.

## What I built

A multi-tenant platform: ingestion pipeline, hybrid retrieval, grounded streaming chat, a Source Explorer with PDF highlighting, an approval-gated agent, sessions and sharing, row-level security, and an admin console with analytics. About 12,600 lines of Python, TypeScript and CSS (roughly 3,500 of them tests) across a FastAPI backend and a React frontend; see [ARCHITECTURE](ARCHITECTURE.md).

## Decisions that mattered

- **One database for everything.** Permission filters sit next to the vector search as plain `WHERE` clauses. A separate vector store would mean copying ACLs into a second system, which is exactly where leaks happen.
- **A single `AccessPolicy`.** Search, chat, previews and agent tools all go through one function. Adding a feature cannot accidentally skip it.
- **Row-level security as a second lock.** Application checks can have bugs; the database policy catches a forgotten filter. It only works if the API connects as a non-superuser, which I made the default and surfaced on the health page when it is not.
- **Abstain before generating.** A similarity gate, calibrated on a benchmark, stops unrelated questions from reaching the model at all.
- **Validate citations in code.** The prompt asks for `[n]` citations; the server drops any that don't map to a retrieved chunk and labels an answer with none as *not verified*.
- **Treat documents as hostile.** Retrieved text is delimited and declared untrusted, tags inside it are escaped, suspected injection passages are withheld, agent tools cannot be steered by document text, and approvals cannot be produced by model output.
- **An offline mode.** Without an API key the product still runs end to end by quoting passages. It is weaker, and the UI says so, but it made everything demonstrable and testable without credentials.

## Evidence

| Claim | Evidence |
|---|---|
| A user never retrieves what they can't read | Every id-taking endpoint probed across organizations; employee vs collection/document grants; restricted documents; the model's prompt inspected to prove forbidden text never reached it |
| Organizations are isolated even if the app has a bug | Raw SQL as the restricted role sees zero rows without context, only its own with it, cannot write across orgs; the whole API also runs as that role |
| Analytics are accurate | A known history is built and exact counts, rates and percentiles are asserted |
| Retrieval works | Real embedding model: 4 of 4 paraphrased questions with no shared keywords found the right page; on 17 benchmark questions recall@1 = 0.76 and recall@3 = 1.00 |
| It works with a live model | Groq and Gemini both answered live (and Gemini took over when Groq's key was broken); agent tasks ran through the allowed tools; a notification stopped at pending approval; a blatant injection was withheld and a subtle one was not obeyed |
| It works as a product | 9 end-to-end tests drive real Chrome against the real stack |

The benchmark is small and synthetic. It is a smoke test, not a research result, and I say so wherever I quote it.

## Bugs found by running the real thing

Tests written against my own assumptions passed while real use found defects. The ones worth remembering:

- **Row-level security silently broke the live app.** The organization context was cleared whenever a pooled connection was returned mid-request, so the first answer failed with a policy violation. My tests passed because the test engine skipped the pool hook that caused it. I only found it by running the server as the restricted role and asking a question in the browser. Fixed with a transaction-scoped setting re-applied at every transaction start, plus a regression test.
- **A "green" test run that tested nothing.** When Docker stopped, database tests were *skipped*, not failed, and the suite looked fine. They now fail loudly.
- **The relevance gate looked fine until measured.** Calibrating it showed unrelated questions scoring as high as relevant ones for some topics, so the model's own "not found" had to remain a second line of defence.
- **Overlap that wasn't.** Chunk overlap silently did nothing when paragraphs were longer than the overlap setting; header/footer stripping deleted real content on short pages; a failed ingest was recorded as a succeeded job. Each was caught by a test written to break it.
- **Rate limiting keyed on a cookie** could be dodged by rotating fake cookies; it now keys on the authenticated user.
- **Real models behave differently from scripted ones.** The first live run found four defects my fake model could never trigger: the model wrote citations as `【1】`, so correct answers were labeled "not verified"; one provider returned an empty reply about half the time for planner prompts (now retried, then handed to the fallback provider); a bolded `**UNVERIFIED:**` note slipped past my parser; and the extraction checker rejected correct values that were merely formatted differently. Each now has a regression test. A fifth, found while testing: some tests behaved differently once real keys were in `.env`, so tests now ignore local keys.
- **Clock skew can strand jobs** when the host and database clocks disagree; all job timing now uses the database clock.

## Limits I want to be upfront about

- Live-model evaluation is small: 17 answerable and 8 unanswerable synthetic questions, one provider doing nearly all the answering, results read by hand. It is encouraging (all 17 correct, all 8 declined), not a benchmark. The model occasionally embellishes beyond its source.
- A hostile or wrong *document* is still a source. Instructions inside documents were not obeyed in testing, but a document that states something false will be cited. The control is who may upload (administrators only).
- The keyless offline mode can return a false "not found" (documented with a real example) and cannot synthesize or compare.
- Not deployed; hosting needs the owner's accounts. Local Docker is verified.
- Object storage, OCR, password reset by email, SSO and external connectors are not built.
- Rate limits are per process; the audit log records metadata but is not tamper-evident.

## What I would do next

Grow the live-model benchmark into a larger, adversarial question set with a second reviewer; add object storage and a shared rate-limit store; add a re-ranker if the benchmark shows it earns its memory; token accounting per organization; and a streaming-safe deployment check through the hosted proxy.
