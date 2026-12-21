# Stage 2: First agent

Git tag: `stage-02`. OpenSpec change: `stage-02-first-agent`.

## What this stage adds

- **A model client per role:** `chat_model_for(role, settings)` turns a role's configured model into a
  chat model that can call tools. Groq is supported; other providers fail with a message naming the
  package they need.
- **Versioned prompt files:** the shopper's instructions are `src/feedgap/prompts/shopper/v1.md`,
  loaded by the ID `shopper/v1`, which every run records.
- **Missions:** six customer requests, two per category, each with its requirements in structured
  form (for example width at most 45 cm).
- **Four shopper tools** the model may call: `list_fields`, `search_products`, `get_product` and
  `submit_pick`.
- **A structured pick:** the product (or none), the requirements confirmed and not confirmed, and the
  reasons. A pick that fails its checks goes back to the model to correct.
- **The agent loop:** call the model, run the tools it asks for, send back the results, repeat, with a
  step limit and four named outcomes.
- **A run record:** every step's tool calls and results, timing, finish reason and tokens.
- **A command:** `feedgap shop <mission-id>`, the first command that calls a model.

## Why the problem needs it

FeedGap's claim is that a product loses when its feed hides a fact. Stage 1 found the hidden facts
with code. This stage shows what they cost: an AI shopper, working only from the feed, either finds a
product or doesn't. Every later stage measures something through shoppers: the swarm (stage 5),
evals (stage 6) and the proof that fixes help (stage 12). This stage builds the one shopper they all
repeat.

## The loop, step by step

The whole agent is `run_shopper` in `src/feedgap/shop/agent.py`, about one screen of code.

1. Build the tools over the feed and the mission, and bind them to the model (`bind_tools`), so every
   request carries the tools' descriptions.
2. Start the conversation with two messages: the prompt (the system message) and the customer's
   request. The mission's structured requirements are not sent; the shopper must work them out.
3. Call the model. One call is one **step**. Its start time and duration are recorded.
4. Run every tool call in the reply and send each result back as a tool message, with the call's ID so
   the model can match result to request. Results are JSON text, and errors are results too, so a bad
   call teaches the model rather than ending the run.
5. If the reply had no tool call, send a reminder to use the tools or submit a pick.
6. If `submit_pick` accepted a pick, stop. Otherwise go back to step 3, until `max_steps` (8 by
   default) model calls have been made.

The run ends with one of four outcomes:

| Outcome | Meaning |
|---|---|
| `picked` | a valid pick naming a product |
| `no_pick` | a valid pick saying no product meets the request |
| `step_limit` | the model never submitted a valid pick within the limit |
| `error` | a model call failed (after the client's own 2 retries) |

The final answer is a tool call, not text: `submit_pick`'s arguments are the pick, validated by
pydantic. A pick for a product that isn't in the feed, or isn't in the mission's category, is returned
to the model as an error, and the loop goes on.

## How a hidden attribute keeps a product out

`search_products` uses the same rule as stage 1's gap scan: an attribute the scan would flag (empty,
unusable unit, implausible) never matches a filter. The search result doesn't say that a product was
left out, because a real feed doesn't tell a shopper what it's missing.

In the default catalog, the `family-dishwasher` mission asks for a dishwasher at least 55 cm wide with
at least 12 place settings. `DW-010` meets both: its description says "It fits a W555×H835×D635mm
space" and its bullet points say "Place settings: 12". But its `width` attribute is empty. Run the
search the shopper would run, with no model:

```bash
uv run feedgap data generate
uv run python - <<'EOF'
from pathlib import Path
from feedgap.feed.jsonl import import_feed
from feedgap.packs.pack import load_packs
from feedgap.shop.tools import search_products
from feedgap.shop.view import FeedView

view = FeedView.of(import_feed(Path("data/generated/feed.jsonl")), load_packs())
filters = [
    {"field": "width", "operator": "min", "value": 55, "unit": "cm"},
    {"field": "place_settings", "operator": "min", "value": 12, "unit": "pcs"},
]
print(search_products(view, "dishwasher", filters))
EOF
```

It returns `DW-007`, `DW-019` and `DW-052`, and never `DW-010`. The shopper could read `DW-010` with
`get_product` and see the width in the text, but only if it already knew the product existed. That is
a data loss: the product had what the customer wanted, and the feed hid it.

## The run record

Every run returns a `RunRecord`, built from frozen dataclasses: the run ID (a random UUID), mission,
provider, model, prompt ID, start time, outcome, pick, error and steps. Each `Step` holds the reply's
ID, the start time and duration of the model call, the finish reason (`tool_calls`, `stop`, or
`length` when the reply hit the 1024-token cap), the tool calls and their results, and the input,
output, reasoning and cache-read tokens. A count the provider doesn't report is `None`, not 0.

These fields are recorded now so that stage 3 can turn them into traces, metrics and costs without
changing the loop.

## Concepts

| Concept | Where to look |
|---|---|
| A provider-neutral chat model, one client per role | `src/feedgap/models/clients.py` |
| Prompts as versioned files | `src/feedgap/prompts/loader.py`, `src/feedgap/prompts/shopper/v1.md` |
| Missions as validated data | `src/feedgap/shop/missions.py`, `src/feedgap/shop/data/missions.json` |
| Filters with units, checked against the pack | `src/feedgap/shop/filters.py` |
| Tools as plain functions | `src/feedgap/shop/tools.py` |
| Tools as the model sees them (`@tool`) | `src/feedgap/shop/agent_tools.py` |
| The final answer as a tool call | `src/feedgap/shop/pick.py` |
| The agent loop and run record | `src/feedgap/shop/agent.py` |
| A fake model for tests | `tests/shop/scripted_model.py` |
| The command | `src/feedgap/cli.py`, `src/feedgap/shop/report.py` |

## Try it

Without a live model, the tests run every part of the agent with a scripted fake model that returns
prepared replies:

```bash
git checkout stage-02
uv sync
uv run pytest tests/shop -v
uv run feedgap shop --help
uv run feedgap shop no-such-mission   # lists the missions; calls no model
```

With a live model, set `FEEDGAP_DEFAULT_MODEL` (or `FEEDGAP_MODEL_PERSONA`) to a Groq model that
supports tool use (see Groq's [tool use page](https://console.groq.com/docs/tool-use)) and set
`GROQ_API_KEY`. Then:

```bash
uv run feedgap config check
uv run feedgap shop family-dishwasher
```

This makes at most 8 model calls, each reply capped at 1024 tokens. The free tier is enough. The
command exits 1 if a model call fails, and 0 for any other outcome. Its output looks like this (from
the scripted model, with made-up token counts and shortened lines):

```text
Mission:  family-dishwasher (dishwasher)
Request:  We're a family of five. I want a full-size dishwasher, at least 55 cm wide, that holds at least 12 place settings.
Model:    groq:example-model
Prompt:   shopper/v1
Steps:    at most 8

Step 1  0.0 s, 1210 in, 58 out, tool_calls
  search_products {"category": "dishwasher", "filters": [...]}
    -> {"category": "dishwasher", "matched": 3, "products": [{"product_id": "DW-007", ...

Step 2  0.0 s, 1490 in, 31 out, tool_calls
  get_product {"product_id": "DW-019"}
    -> {"product_id": "DW-019", "category": "dishwasher", "title": "Halden Studio Dishwasher", ...

Step 3  0.0 s, 1720 in, 74 out, tool_calls
  submit_pick {"product_id": "DW-019", "confirmed": ["width 55.5 cm", "12 place settings"], ...}
    -> {"accepted": true}

Outcome:  picked
Pick:     DW-019
  confirmed:   width 55.5 cm
  confirmed:   12 place settings
  reasons:     Meets both requirements; the narrowest full-size option.
Run ID:   b5b3e4d2-de49-4fb0-b0e1-1b1528498d3e
```

A real model may take a different path, and the same mission can give a different run from one model
to the next.

## Left out on purpose

- **A good shopper.** This stage makes a correct, observable one; stage 6 measures quality.
- **Personas, many missions, repeats, parallel runs and rate limits:** stage 5.
- **Traces and cost in money:** stage 3. The run record already holds what they need.
- **Keyword and semantic search:** stage 4. Search filters on structured attributes only, because
  matching text would hide the problem FeedGap measures.
- **Reading images:** stage 8. `get_product` says "1 image (not viewable)".
- **LangGraph and `create_agent`.** The loop is written by hand so every step is visible; stage 5
  compares it with a LangGraph workflow.
- **Clients for OpenAI, Anthropic and Google:** added when a stage needs them.
- **Groq's own response ID.** langchain-groq doesn't pass it on, so a step's reply ID is LangChain's
  per-call ID.

## Exercise

Add a `compare_products(product_ids)` tool that returns the attributes of two to four products side by
side. Write it as a plain function in `tools.py` first, with tests for an unknown ID and for too many
IDs, then wrap it in `agent_tools.py` and mention it in a new prompt version, `shopper/v2` (don't edit
`v1`). Use the scripted model to test a run that compares before picking. Does the tool need the gap
scan's rule, as `search_products` does? What should it show for an attribute the scan would flag?
