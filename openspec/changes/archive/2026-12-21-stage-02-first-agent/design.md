# Design

## Context

Stage 0 resolves a model reference (`groq:<model-id>`) for each role, with its key, and stage 1 gives
us a JSON Lines feed, category packs and a gap scan. Nothing calls a model yet. See `proposal.md` for
why the shopper comes first and `specs/` for the required behaviour.

The current libraries, checked when this design was written: `langchain-core` 1.9.5 and
`langchain-groq` 1.2.1. In langchain-core, a chat model's `bind_tools(...)` attaches tools, a reply
(`AIMessage`) lists the calls in `tool_calls`, each result goes back as a `ToolMessage` with the call's
ID, and `usage_metadata` carries token counts. langchain-core's fake chat models don't support
`bind_tools`, so tests need a small fake of our own. `init_chat_model`, which picks a provider from a
string, lives in the separate `langchain` package, which this stage doesn't add.

## Goals / Non-Goals

**Goals:**

- One shopper run is easy to follow from start to end: what it was asked, which tools it called, what
  each returned, and why it stopped.
- The loop always stops, and every way it stops has a named outcome.
- No unit test calls a real model. The loop, tools and command are all tested with a scripted fake.
- The tools apply the same "can this attribute be relied on?" rule as the stage 1 gap scan, so the
  scan's findings predict what the shopper can't find.

**Non-Goals:**

- A good shopper. Quality is measured in stage 6. This stage makes a correct, observable one.
- Speed, parallel runs and rate limits (stage 5).

## Decisions

### Why the first agent is a shopper

FeedGap's evidence is whether simulated shoppers pick a product before and after its feed is fixed.
Every later stage measures something through shoppers: the swarm (stage 5), evals (6), the proof (12).
Building one shopper first gives those stages the agent they repeat.

- Alternative: the Fixer first. It needs evidence-quoting and a Critic to be trustworthy, which is
  stage 7's subject; and without shoppers there's nothing yet to show that fixes matter.

### Our own loop over LangChain chat models

The concept of this stage is the agent loop itself: call the model, run the tools it asks for, feed
the results back, and stop. Writing the loop by hand, in about one screen of code, makes each part
visible and testable: the step limit, the reminder after a text-only reply, the rejected pick.

- Chosen: a plain Python loop over langchain-core's `BaseChatModel`, `bind_tools`, `AIMessage` and
  `ToolMessage`.
- Alternatives: LangChain 1.x's `create_agent`, which is less code but hides the loop and adds the
  `langchain` package; a LangGraph `StateGraph` now, which stage 5 introduces when it compares a fixed
  workflow with an agent.

### langchain-core and langchain-groq, with our own client factory

- Chosen: `langchain-core` for the provider-neutral interface, and `langchain-groq` for `ChatGroq`, the
  default provider. A function `chat_model_for(role, settings)` builds the client from stage 0's
  resolved model and key. Groq is the only provider with a client in this stage; the others fail with
  a message naming the package to add (`langchain-openai`, `langchain-anthropic`,
  `langchain-google-genai`).
- Client settings: temperature 0 (the same request gives the same answer as far as the provider
  allows), a 60-second timeout, 2 client retries, and at most 1024 output tokens per call.
- Alternatives: `init_chat_model` from the `langchain` package, which isn't approved for this stage;
  all four provider packages now, which installs code nobody's configuration uses yet; the Groq SDK
  directly, which ties the loop to one provider's message format.

### The final answer is a tool call

- Chosen: a `submit_pick` tool whose arguments are the pick (product ID or none, confirmed and
  unconfirmed requirements, reasons), defined as a pydantic model. The loop ends when the model calls
  it with a valid pick. Arguments that fail validation, or name a product that isn't in the feed or the
  mission's category, go back to the model as an error result.
- Alternatives: `with_structured_output` after the loop, which needs a second kind of call and doesn't
  let the model correct a bad answer within the same loop; asking for JSON in the reply text, which
  models break more often than tool arguments.

### Tools and what they show

Each tool's docstring is what the model reads, so it says what the tool is for, what it returns and
what it leaves out.

- `list_fields(category)`: the pack's fields, units, kinds and ranges. The shopper needs it to write
  valid filters.
- `search_products(category, filters, limit=10)`: filters on attributes only, in the pack's unit.
- `get_product(product_id)`: title, bullet points, description and attributes, plus "1 image (not
  viewable)". Images become viewable in stage 8.
- `submit_pick(...)`: ends the run.

A search silently leaves out every product whose filtered attribute the gap scan would flag (empty,
unusable unit, implausible). This is the mechanism behind a data loss: the product never reaches the
shopper's results, even when its description states the right width. Telling the shopper "3 products
were left out" would be kinder than real feeds are, so the result doesn't say.

- Alternative: let search also match description text. That would hide exactly the problem FeedGap
  measures. Keyword search arrives in stage 4 as a deliberate, measured change.

The `search_products` description tells the model "It searches structured attributes only, not titles
or descriptions." It stays: it is true, it matches what the shopper sees (attributes for search, text
when reading a product), and it lets a pick list a fact found only in text as unconfirmed.
- Trade-off: the sentence may nudge a strong model to read every product and so work around a gap,
  which would make a gap cost less in the simulation than it does in the feed. Strong and small models
  may react to it differently.
- Alternative: leave the limit unstated, for a more naive shopper. Rejected for now: a tool
  description should not hide how the tool works.
- Stage 6 experiment: run the same missions with and without the sentence, and compare how often a
  product with a gap is still picked and how many runs reach the step limit. Changing a tool
  description is treated like a prompt change: a new version and an eval run.

Tool results are JSON text. Errors are results too (`{"error": "..."}`), so a bad call teaches the model
instead of ending the run.

### One step is one model call

- Chosen: `max_steps` defaults to 8. A step is one model call and the tool calls it asks for. A reply
  with no tool call gets a reminder ("Use the tools, or call submit_pick") and counts as a step.
- Outcomes: `picked`, `no_pick`, `step_limit`, `error`.
- Alternative: counting tool calls instead of model calls. Model calls are what cost time, tokens and
  rate limit, so they are what the limit should bound.

### Prompt files with a version ID

- Chosen: `src/feedgap/prompts/<name>/v<n>.md`, whose first line is `prompt: <name>/v<n>`. The loader
  checks the line against the path. A run records the prompt ID; stage 3 traces it.
- Alternatives: prompts as Python strings, which change without anyone noticing a version; a prompt
  registry service, which is far more than this needs.

### Missions as data

- Chosen: `src/feedgap/shop/data/missions.json`, two missions per category for now. Each requirement
  has the same shape as a search filter (field, operator, value, unit) and is validated against the
  pack. The model sees only the request text; the structured requirements are for checking the pick
  now and for the loss classifier in stage 5.
- Alternative: missions generated from the catalog. That's stage 5, where coverage matters.

### Run record

- Chosen: frozen dataclasses: `RunRecord` (run ID, mission, provider, model, prompt ID, start time,
  outcome, pick, error, steps) and `Step` (the reply's ID, the model call's start time and duration,
  its finish reason, the model's tool calls, each tool's result, and input, output, reasoning and
  cache-read tokens). Tokens come from the reply's
  `usage_metadata`; reasoning tokens from its `output_token_details`, which langchain-groq fills from
  Groq's `reasoning_tokens`. A count the provider doesn't report is `None`, not 0, so "not reported"
  and "none used" stay different.
- The run ID is a random UUID, so records from many runs can be joined and told apart; stage 3 uses
  it as the trace ID's anchor. The finish reason comes from the reply's `response_metadata`: `length`
  means the reply hit the 1024-token cap, which otherwise looks like a confused model. Cache-read
  tokens come from `usage_metadata`'s `input_token_details`.
- The reply ID is the ID on the reply message. langchain-groq 1.2.1 doesn't pass on Groq's own
  response ID (`chatcmpl-...`), so for Groq this is LangChain's per-call ID: unique, and enough to
  join a step to its trace, but not searchable in Groq's console. Getting Groq's ID would mean
  overriding ChatGroq's private methods, which break on upgrades.
- Start times are UTC wall-clock times, for slicing runs by date. Durations come from a monotonic
  timer, which never jumps when the system clock is adjusted. Both are passed into the loop, so tests
  use a fake clock and timer and get exact values.
- Time to first token is not recorded: the loop waits for whole replies rather than streaming them,
  and for a batch simulation the duration of the whole call is the number that matters.
- Why these fields now: the user wants to debug runs by slicing on prompt version, provider, outcome,
  date, tokens and latency (stage 3 adds cost, stage 5 personas). Recording them from the first run
  means stage 3's traces carry them without changing the loop.
  - Alternative: add timing in stage 3 with the tracing. Rejected: every run before then would lack
    it, and the loop would change twice.
- This is what stage 3 turns into traces, metrics and costs, and what stage 5 aggregates.

### Testing with a scripted fake model

- Chosen: `ScriptedChatModel`, a test helper built on langchain-core's `BaseChatModel`. It returns
  prepared replies in order, records every list of messages it receives, and returns itself from
  `bind_tools`. The command test swaps it in for the real client.
- Alternative: recorded provider responses. Useful for evals in stage 6, but unnecessary here, where
  every reply is written by the test.

### Comments for readers new to Python

- Code in this stage explains itself for a reader new to Python: what each module, class and function
  is for, and Python features a newcomer may not know (decorators, `@dataclass(frozen=True)`,
  `Protocol`, comprehensions, `with`). Each new library and each agent tool states its purpose where it
  is first used.
- Stages 0 and 1 have docstrings but few comments; adding comments there is a separate change.

## Risks / Trade-offs

- [Groq model IDs change often, and not every model calls tools well] → No model ID is hard-coded. The
  stage doc points to Groq's model list and says to choose one that supports tool use.
- [Free-tier rate limits (HTTP 429) during a live run] → The client retries twice; a run that still
  fails ends with outcome `error` and keeps its steps. Rate limiting is stage 5.
- [langchain types are loose in places, which strict pyright rejects] → All langchain use sits in three
  small modules (the client factory, the tool wrappers and the loop), with narrow typed functions
  around it. The tools' logic is plain functions that never import langchain.
- [A small model loops without picking] → The step limit ends it, and the outcome says so.
- [Live runs spend quota] → Tests never call a model. A live run is a separate, optional task, done
  only when the human asks, after the model and budget are stated: at most 8 model calls of at most
  1024 output tokens each.
