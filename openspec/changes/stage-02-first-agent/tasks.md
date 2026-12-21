# Tasks

Stop for review after each `##` group. Every file written in this stage explains itself for a reader
new to Python, and each new library and agent tool states its purpose where it is first used.

## 1. Dependencies and model clients

- [x] 1.1 Add `langchain-core` and `langchain-groq` with `uv add` (approved for this stage), checking their current documentation for `bind_tools`, `AIMessage.tool_calls`, `ToolMessage` and `ChatGroq`'s options. Verify: `uv sync --locked` succeeds, and `uv run python -c "import langchain_core, langchain_groq"` runs.
- [x] 1.2 First failing tests: the persona role on `groq:some-model` gives a ChatGroq client using `some-model`, temperature 0, the timeout, 2 retries and 1024 maximum output tokens; a critic with its own model gives a different model; an `anthropic:` critic fails naming `anthropic`, `critic` and `langchain-anthropic`; building a client with every network connection blocked succeeds; the key doesn't appear in the client's text form. Implement `chat_model_for(role, settings)`. Verify: the tests pass.

## 2. Prompt files

- [x] 2.1 First failing tests, using prompt files in a temporary folder: `shopper/v1` loads with its ID and text; `shopper/v99` fails naming the versions that exist; a file whose first line declares another ID fails naming both. Implement the prompt loader. Verify: the tests pass.
- [x] 2.2 Write `src/feedgap/prompts/shopper/v1.md`: the shopper's role, that it only knows what the tools return, that it must check each requirement, and that it ends by calling `submit_pick`, with no product if nothing fits. First failing test: the shipped `shopper/v1` loads and names every shopper tool. Verify: the test passes, and the file is inside the built wheel.

## 3. Missions and the pick

- [x] 3.1 First failing tests: a filter or requirement on an unknown field, with an unknown operator, or with a unit of the wrong kind is rejected naming the problem; a mission whose requirement doesn't fit its pack fails naming the mission and the field. Implement the frozen `Filter` model and the missions loader. Verify: the tests pass.
- [x] 3.2 Write `src/feedgap/shop/data/missions.json` with two missions per category, each with a customer's request and its structured requirements. First failing test: the shipped missions load, cover every category and have unique IDs. Verify: the test passes, and the file is inside the built wheel.
- [x] 3.3 First failing tests: a pick for a product in the feed and the mission's category is accepted; a pick for `DW-999` or for a product in another category is rejected naming the ID; a pick with no product is accepted; a pick missing its reasons fails validation. Implement the `Pick` model and its check against the feed. Verify: the tests pass.

## 4. Shopper tools

- [x] 4.1 First failing tests: `list_fields("dishwasher")` gives each field with unit, kind and range; an unknown category gives an error naming the known ones. Implement the feed view (products by ID and category) and `list_fields`. Verify: the tests pass.
- [x] 4.2 First failing tests: width at most 45 cm returns exactly the dishwashers with a usable width at most 45 cm, sorted by ID and capped at the limit, with the match count; 450 mm gives the same results; a product with an empty or implausible width, or with the width only in its description, is never returned; the result never mentions left-out products; a filter on an unknown field, operator or wrong-kind unit gives an error result. Implement `search_products`. Verify: the tests pass.
- [x] 4.3 First failing tests: `get_product` returns the title, bullet points, description and attributes with units, says how many images there are and that they can't be viewed, and never includes an image path's contents; an unknown ID gives an error result. Implement `get_product`. Verify: the tests pass.
- [x] 4.4 First failing tests: the tools, as given to the model, have the names `list_fields`, `search_products`, `get_product` and `submit_pick`, each with a docstring saying what it is for; every result, including errors and invalid arguments, is JSON text. Implement the tool wrappers with langchain-core's `@tool`. Verify: the tests pass.

## 5. Agent loop

- [x] 5.1 Write the `ScriptedChatModel` test helper on `BaseChatModel`. First failing tests: it returns its prepared replies in order, records each list of messages it receives, returns itself from `bind_tools`, and fails clearly when it runs out of replies. Verify: the tests pass.
- [x] 5.2 First failing tests: a scripted run that searches, reads a product and picks it ends `picked` with 3 steps, the provider, the model name, the prompt ID, the run's start time, each step's tool calls and results, start time, model call duration (from a fake clock and timer), and input, output and reasoning tokens, with reasoning tokens empty when the reply doesn't report them; the first model call receives the prompt and the mission's request but not its structured requirements. Implement the loop and the run record. Verify: the tests pass.
- [x] 5.3 First failing tests: a model that only searches stops at `step_limit` after `max_steps` calls; two tool calls in one reply both run before the next call; a text-only reply is followed by the reminder and counts as a step; a pick with no product ends `no_pick`. Implement what the tests show is missing. Verify: the tests pass.
- [x] 5.4 First failing tests: a pick for an unknown product returns an error to the model and the run continues to a valid pick; invalid `submit_pick` arguments return a validation error; a model call that raises ends the run `error` with the steps so far and the error text. Implement what the tests show is missing. Verify: the tests pass.

- [x] 5.5 First failing tests: every run has a run ID, and two runs of the same mission have different ones; each step records its reply's ID, the finish reason and the cache-read input tokens from the reply, empty when not reported; a reply cut off at the token cap records finish reason `length`. Implement the fields. Verify: the tests pass.

## 6. Shop command

- [x] 6.1 First failing tests, with Typer's test runner and the scripted model swapped in for the real client: `feedgap shop <mission-id> --feed <tmp feed>` prints the model, prompt ID and step limit before the first call, then each step and the pick, and exits 0; an unknown mission exits non-zero listing the known IDs; a missing feed or invalid configuration exits non-zero; none of these makes a model call or network connection. Implement the command. Verify: the tests pass.
- [x] 6.2 Update `README.md`: the status line, and a "Try the shopper" section saying it calls the configured model, how many calls it may make, and which Groq models support tool use. Verify: the commands that need no model run as written.
- [ ] 6.3 First failing test: a run whose model call raises prints the outcome `error` and the error text, and exits 1; `no_pick` and `step_limit` runs exit 0. Implement the exit code. Verify: the tests pass.

## 7. Close the stage

- [ ] 7.1 Write `docs/stages/02-first-agent.md`: what this stage adds, why the problem needs it, the loop step by step, how a hidden attribute keeps a product out of the results, how to run it with and without a live model, what was left out, and one exercise (for example, a `compare_products` tool). Verify: the steps that need no model run as written.
- [ ] 7.2 Add draft entries to `docs/decisions.md` for this stage's decisions (shopper first, own loop, langchain-core and langchain-groq with our own client factory, final answer as a tool, what the tools show and hide, step definition and outcomes, prompt files, missions as data, run record, scripted fake model, comments for newcomers), each with the alternatives considered. Verify: every decision in design.md has an entry.
- [ ] 7.3 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-02-first-agent --strict`; summarise the stage and suggest the tag `stage-02`. Verify: all checks pass.

## Workflow follow-up

- A live run against Groq happens only when the human asks: state the model and the budget (at most 8
  model calls of at most 1024 output tokens) first, then run one mission and report the record.
- The human reviews and pushes after each group, and checks that CI is green.
- Archive the change once stage 2 is reviewed, before the `stage-02` tag is created.
