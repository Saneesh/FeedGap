# Proposal

Learning-path stage: **Stage 2, First agent** (see `docs/ROADMAP.md`).

## Why

FeedGap's central question is whether an AI shopper picks a product, and so whether a product loses
because its feed hides a fact. Answering it needs a shopper: a model that reads a customer's request,
uses tools to search and inspect the feed, and returns a pick it can justify. This stage builds one
such shopper and the parts every later agent reuses: a model client per role, tools the model can
call, a final answer in a fixed structure, and a loop that always stops. Stage 5 multiplies this one
shopper into a swarm of personas and missions.

## What Changes

- **A model client per role:** turn a role's configured model (from stage 0) into a chat model that
  can call tools. Groq is supported in this stage; other providers fail with a clear message naming the
  package they need.
- **Versioned prompt files:** the shopper's instructions live in a file with a version ID, such as
  `shopper/v1`, which every run records.
- **Missions:** a small file of shopper requests, each with a category, the request as a customer would
  say it, and the requirements behind it in structured form (for example width at most 45 cm).
- **Shopper tools:** functions the model may call over an imported feed:
  - list the fields a category can be filtered on;
  - search products by category and attribute filters;
  - read one product's listing (title, bullet points, description and attributes, but not images);
  - submit the final pick.
- **A structured pick:** the chosen product ID (or none), the requirements the shopper confirmed and
  could not confirm, and its reasons. An invalid pick is sent back to the model to correct.
- **An agent loop with a step limit:** call the model, run the tools it asks for, return the results,
  and repeat until it submits a pick or reaches the step limit. Every run returns its outcome, every
  step, and the tokens used.
- **A command:** `feedgap shop <mission-id>` runs one mission against a feed with the persona role's
  model and prints the steps and the pick. It is the first command that calls a model.

Out of scope for this stage:

- Personas, many missions, repeats, parallel runs, retries beyond the client's own, rate limits,
  caching and the loss classifier (stage 5).
- Tracing, cost in money, and prompt version reporting beyond recording the ID (stage 3).
- Keyword and semantic search; the search tool filters on structured attributes only (stage 4).
- Reading images (stage 8).
- Clients for OpenAI, Anthropic and Google (added when a stage needs them, at the latest stage 8).
- LangGraph. The loop is written by hand here so every step is visible; stage 5 compares it with a
  LangGraph workflow.
- Evals of shopper quality (stage 6).

## Capabilities

### New Capabilities

- `model-clients`: building a tool-calling chat model for a pipeline role from its configured model
  and key.
- `prompt-files`: storing prompts in versioned files and loading them by ID.
- `shopper-tools`: the tools a shopper may call over a feed, what each shows and what it hides.
- `shopper-agent`: missions, the structured pick, and the agent loop with its step limit and run
  record, plus the `feedgap shop` command.

### Modified Capabilities

None.

## Impact

- New code: `src/feedgap/models/` (clients), `src/feedgap/prompts/` (prompt files and loader),
  `src/feedgap/shop/` (missions, tools, pick, loop), a new CLI command, and tests for each.
- New dependencies, approved for this stage: `langchain-core` (the provider-neutral chat model
  interface, messages and tools) and `langchain-groq` (the Groq chat model).
- Unit tests use a scripted fake model and never call a real one. A live run happens only when the
  human asks, with the model and a budget stated first.
- Code in this stage carries explanatory comments for readers new to Python, and each new library and
  agent tool states its purpose.
