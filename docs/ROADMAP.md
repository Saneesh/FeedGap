# FeedGap roadmap

FeedGap finds the product facts AI shoppers can't see.

## The problem

AI assistants can now shop for customers. They read a merchant's **product feed**: structured product
data the merchant sends them. Many facts that a human reads on the website never reach the structured
fields of the feed:

- the width is printed only in a spec-sheet image
- the dimensions are in the description as "W600×D650mm", while the feed's width field is empty
- the title says 86 cm and the bullet points say 96 cm

An assistant can't confirm what it can't read, so a better product loses to a worse one. FeedGap shows
the merchant which products lose and why, proposes each missing or wrong value with its evidence, lets
the merchant decide, and measures the effect.

FeedGap is a simulation. It does not know how any real assistant ranks products, and it never claims to.

## How it works

1. **Import** the merchant's feed into a common internal format.
2. **Gap scan** (code only): find empty, implausible or conflicting values in each product's
   required fields, using a category pack that lists what each category needs.
3. **Run A**: shopper personas carry out customer requests (missions) against the feed as it is.
4. **Classify each loss** (code only):
   - **data loss**: the deciding fact is missing or wrong in the feed; fixable
   - **conflict**: the listing contradicts itself; the merchant must say which value is right
   - **genuine misfit**: the product really doesn't meet the request; never "fixed"
   - **fair loss**: another product is simply a better match
5. **Fix**: for each data loss, the Fixer finds the value in the description or images and quotes its
   evidence; a code check and an independent Critic verify it.
6. **Approve**: the merchant approves, rejects or edits each proposed change.
7. **Apply**: approved changes are written to the merchant's catalog, and a corrected feed is exported.
8. **Run B**: the same personas and missions run on the corrected feed. Unfixed control products show
   whether the improvement came from the fixes.

## Version 1 scope

In scope:

- Feed file upload, and a sample SQLite merchant database that approved changes are written back to.
- A synthetic appliance catalog with planted problems and generated spec images.
- Amazon Berkeley Objects (ABO) listings for realism tests on real text, conflicts and photos.
- One orchestrator: LangGraph.
- Models from hosted providers, Groq by default, with an optional model per role.

Out of scope for version 1: reading product web pages, real marketplace integration, login and multiple
merchants (the schema keeps a `merchant_id` column for later), a production deployment.

## Stages

Each stage is one OpenSpec change, one doc in `docs/stages/`, and one git tag.

| # | Stage | Concepts | Week |
|---|---|---|---|
| 0 | Setup | Spec-driven development, project tooling, CI skeleton, typed config with a default model | 1 |
| 1 | Data | Synthetic catalog with planted problems, feed export and import, gap scan, conflict check | 1 |
| 2 | First agent | Tool calling, structured output, an agent loop with a step limit | 1 |
| 3 | Tracing | OpenTelemetry, Phoenix, cost per call, prompt versions | 1 |
| 4 | Retrieval | SQL filters, keyword search (SQLite FTS5), optional embeddings, hybrid ranking, retrieval metrics | 1 |
| 5 | The swarm | Personas × missions × repeats in parallel, workflow vs agent, a model gateway module (retries, rate limits, caching, cost, a budget cap enforced per run and per batch, telemetry, an optional `merchant_id` in each call's context), resume, loss classifier | 2 |
| 6 | Evals I | Persona evals on a clean feed, baseline and quality bar, a sweep of runner × reasoning effort × max steps that picks the cheapest setup clearing the bar (cost per completed mission), CI gate with recorded responses that alerts when quality falls below the bar or cost rises above the chosen setup | 2 |
| 7 | Fixer and Critic | Evidence-based extraction from text, code checks, the Fixer–Critic loop | 2 |
| 8 | Vision and model per role | Reading spec images (transcribe, then quote), per-role models, capability checks | 2 |
| 9 | Evals II | Fixer traps and hallucination rate, Critic against human labels, model comparison, a realism check on Amazon Berkeley Objects listings (text and photos) | 2 |
| 10 | Guardrails | Least privilege, input validation, injection detection, PII masking, red-team exercise | 3 |
| 11 | Human approval | LangGraph pause and resume, API, approval screen, write-back, audit, container packaging | 3 |
| 12 | Proof | Run B, control group, confidence intervals, final report | 3 |
| 13 | Ship | README with real numbers, system card, production doc (including running FeedGap for many merchants), demo video, blog post | 3 |

Optional, only if time is left: an MCP server for FeedGap's tools, NeMo Guardrails as a second guard,
Playwright end-to-end tests, a cloud deployment.

If behind schedule, cut in this order: the optional items, embeddings in stage 4, the edit option on the
approval screen. Never cut image reading: facts hidden in images are the core of the problem.
