# Using FeedGap

The step-by-step guide: install FeedGap, generate the catalog, and run each part from the command
line. For what FeedGap is and the AI engineering in it, see the [README](../README.md). Each stage's
design and measured results are in [stages/](stages/).

## Setup

You need [uv](https://docs.astral.sh/uv/). It installs the right Python version for you.

```bash
git clone https://github.com/Saneesh/FeedGap.git
cd FeedGap
uv sync
cp .env.example .env
```

Edit `.env`:

- `FEEDGAP_DEFAULT_MODEL`: a current model ID from [Groq's model list](https://console.groq.com/docs/models),
  written as `groq:<model-id>`.
- `GROQ_API_KEY`: your key from the [Groq console](https://console.groq.com/keys). The free tier is
  enough.

Then check the configuration. It contacts no provider and never prints your key:

```bash
uv run feedgap config check
```

Each pipeline role (`persona`, `fixer`, `vision`, `critic`, `guard`) uses the default model unless you
give it its own, for example `FEEDGAP_MODEL_CRITIC=anthropic:<model-id>` together with
`ANTHROPIC_API_KEY`. The comments in `.env.example` list every option.

## Try the data

Generate the synthetic catalog: 60 appliances, about two thirds of them with one planted problem.

```bash
uv run feedgap data generate
```

It writes three things to `data/generated/`, which git ignores:

- `feed.jsonl`: the feed, one product per line.
- `answer_key.json`: every planted problem, with the true value and where it is stated.
- `images/`: one spec-sheet PNG per product. Some facts appear only here.

Then scan the feed and compare what the scan finds with the answer key:

```bash
uv run feedgap scan data/generated/feed.jsonl --answer-key data/generated/answer_key.json
```

The scan lists each product's gaps (`missing`, `invalid_unit`, `implausible`) and conflicts, counts
them, and shows how many of the expected findings it found, missed and found in addition. Use
`--seed` and `--count` on `data generate` for a different catalog.

## Try the shopper

The shopper is an AI agent: it gets a customer's request, searches the feed with tools, reads
products, and submits a pick with the facts it could and couldn't confirm. It sees only the feed's
structured attributes and text, the way an AI shopping assistant would, so a fact that is missing from
the attributes can cost a product the sale.

Each mission is a customer's request with its requirements, in
[`src/feedgap/shop/data/missions.json`](../src/feedgap/shop/data/missions.json): 30 missions, 10 per
category. Six are marked `core`, the default set for a swarm: `slim-quiet-dishwasher`,
`family-dishwasher`, `narrow-fridge-freezer`, `compact-quiet-fridge`, `big-drum-washer` and
`shallow-washer`. See the options without calling a model:

```bash
uv run feedgap shop --help
```

Then run one mission on the catalog from "Try the data":

```bash
uv run feedgap shop shallow-washer
```

**This calls the model configured for the `persona` role**, using your Groq key: one call per step, at
most 8 calls per run (change with `--max-steps`), each reply capped at 1024 tokens. The free tier is
enough. The model must support tool use; Groq lists those models on its
[tool use page](https://console.groq.com/docs/tool-use) under "Supported Models".

It prints the model, prompt version, persona, step limit and text search method first, then each
step's tool calls and results, and finally the outcome (`picked`, `no_pick`, `step_limit`, `budget` or
`error`) with the pick and its reasons. Use `--feed` to run on another feed.

### Personas

A persona is a shopping style: a short text added to the shopper's prompt, under the heading "Your
shopping style". The tools and the step limit stay the same, so runs with different personas differ
only in how the shopper behaves. FeedGap ships three:

- `careful/v1` confirms every requirement from a stated value, and picks nothing rather than guess;
- `hurried/v1` searches once or twice and picks the first product that seems to fit;
- `text_first/v1` searches in the customer's own words first, then checks with filters.

Read them without calling a model:

```bash
ls src/feedgap/personas/
cat src/feedgap/personas/careful/v1.md
```

Then run a mission with one. **This calls the persona model**, as above:

```bash
uv run feedgap shop shallow-washer --persona careful/v1
```

**To add a persona, add a folder and nothing else:** `src/feedgap/personas/<name>/v1.md`, starting
with the line `prompt: <name>/v1`. FeedGap finds personas by listing that folder, so `--persona` takes
the new one straight away. To change a persona, add `v2.md` rather than editing `v1.md`, so a recorded
persona ID always means the same text.

### Agent or workflow

`--runner` chooses how the shopper is built. The default, `agent`, lets the model choose each tool
call, up to the step limit. `workflow` fixes the steps in code: one model call plans the search
(category, filters, words), code searches and reads up to 5 listings, and one more call picks, with
one retry if the pick isn't one of those listings. It makes at most 3 model calls and can't search
again with other words, so it is cheaper and more predictable, but can lose a product the agent
would find. Its prompt is `workflow/v1`. **This calls the persona model**, as above:

```bash
uv run feedgap shop shallow-washer --runner workflow
```

`feedgap swarm --runner both` runs every cell with each runner, so `feedgap runs --by runner` compares
them on the same feed.

### Reasoning effort

`--effort low`, `medium` or `high` sets how hard a reasoning model thinks before it answers. It
overrides `FEEDGAP_REASONING_EFFORT`; with neither, none is sent and the provider's default applies.
More effort spends more reasoning tokens, which are billed as output. Only models listed in
`src/feedgap/models/data/capabilities.json` accept it (on Groq, the GPT-OSS models); for any other
model the command stops before calling it. The header shows the effort, and the run record keeps it
with the step limit. **This calls the persona model**, as above:

```bash
uv run feedgap shop shallow-washer --effort low
```

## Run a swarm

A swarm runs many shoppers as one batch: every persona on every mission, as many times as you ask,
several at once. One run per mission can't tell a feed's effect from chance or from the shopper's
style; a batch can. See the plan and what it may cost first. **The dry run calls no model** and
saves nothing:

```bash
uv run feedgap swarm --dry-run
```

By default the plan is 18 cells: the 3 personas × the 6 `core` missions × 1 repeat, on the agent
runner. Change it with `--personas careful/v1,hurried/v1`, `--missions all` (or a list of mission
IDs), `--repeats 3` and `--workers` (runs at the same time, default 4). The plan keeps only missions whose
category has products in the feed: on a feed of dishwashers only, the default plan is 6 cells, and
the dry run lists the missions it skipped. A mission you name whose category the feed lacks is an
error. The dry run prints the most
calls the batch could make and an estimate: the mean cost of the runs already stored for the model,
or, with none stored, the run cap for each cell as an upper bound.

Then run it. **This calls the persona model once per step of every run**, with your Groq key:

```bash
uv run feedgap swarm
```

Each finished run is saved at once and printed as a progress line, and the batch ends with a summary
of its status, runs, outcomes and cost. Inspect it with `feedgap runs --batch <batch-id>`.

**Two caps keep the cost bounded**, both in US dollars and settable in `.env`:

- `FEEDGAP_RUN_BUDGET` (default 0.02): before each call, a run stops with outcome `budget` if the call
  could take it past the cap. `feedgap shop` uses it too.
- `FEEDGAP_BATCH_BUDGET` (default 0.50): a cell starts only while the batch's cost, plus a run cap
  for each running cell, plus one more, fits. When no cell fits, the batch ends `budget`.

A model with no price in the price file can't be capped, so a batch on one is refused unless you give
`--allow-unpriced`. Replies are cached in `data/cache/responses.sqlite`, by call and repeat number: the
same call in the same repeat is answered from the cache at no cost. Set `FEEDGAP_CACHE=off` to call
the model every time.

**On Groq's free tier**, `openai/gpt-oss-20b` allows about 8,000 tokens a minute, 200,000 tokens a
day and 100 requests a day (check [Groq's rate limits](https://console.groq.com/docs/rate-limits)
for today's values). The request limit binds first. An agent run makes about 5 requests and a
workflow run 2, so the default batch (18 agent runs, about 85 requests) fits one day, and a larger
batch takes several. The gateway waits for the per-minute limits by itself (`FEEDGAP_RATE_RPM`, `FEEDGAP_RATE_TPM`)
and retries rate limits and server errors. When the provider asks for a longer wait, as at the daily
limit, the batch ends `rate_limited`; Ctrl-C ends it `stopped`. Either way the finished runs are
saved, and the command prints how to finish the batch later:

```bash
uv run feedgap swarm resume <batch-id>
```

Resume runs only the cells that have no saved run, with the batch's own plan, and refuses another
model or feed. It uses the current caps, so a batch stopped at its cap can be finished by raising
`FEEDGAP_BATCH_BUDGET`. The command exits 0 for `done`, `budget` and `rate_limited`, 130 for
`stopped`, and 1 when a run ended `error`.

## Why products lose

A shopper that picks the wrong product, or none, may have been let down by the feed or by its own
search. `feedgap losses` tells the two apart with the answer key, which knows each product's true
values. **It calls no model**:

```bash
uv run feedgap losses --batch <batch-id> --by persona
```

Each run gets a verdict: `right_pick`, `wrong_pick`, `missed` (it picked nothing while a product
fitted), `right_no_pick`, or `not_judged` for a run that ended `error`. A run stopped at the step
limit or the budget cap picked nothing, and is judged as such. Each product in the mission's category
then gets one class in that run:

| Class | The product | Who can fix it |
| --- | --- | --- |
| `won` | fits, and was picked | nobody needs to |
| `conflict` | fits, but the feed states a required fact wrongly, against its own text | the merchant, who must say which value is right |
| `data_loss` | fits, but the feed hides a required fact (only in the text or the image, a wrong unit, or nowhere) | a feed fix |
| `fair_loss` | fits and is fully described; another product that fits was picked | nobody: a fair choice |
| `shopper_miss` | fits and is fully described; nothing that fits was picked | the shopper |
| `genuine_misfit` | doesn't fit | nobody: passing it over is right |

The report counts each, for every group given with `--by persona`, `runner` or `mission` (up to
two), then lists the products losing most to `conflict` and `data_loss`, with the fields the feed
hides and how. That list is the work for the Fixer in a later stage. Runs on another feed (such as
one generated with another seed) are left out and counted, since their true values could differ. The
swarm's batch summary ends with the same verdicts and classes, when it finds the answer key
(`--answer-key`, default `data/generated/answer_key.json`).

## Trace and compare runs

Every `feedgap shop` run is recorded three ways:

- **Trace:** each model call and tool call, with its messages, tokens and cost, sent to
  [Phoenix](https://github.com/Arize-ai/phoenix) to view in the browser.
- **Log:** one JSON line per event in `data/runs/feedgap.log.jsonl`.
- **Run store:** the whole run record in `data/runs/runs.sqlite`, for `feedgap runs` to count and
  compare. Both files sit in `data/runs/`, which git ignores.

The shop command also prints the run's cost, from FeedGap's own price file, and its trace ID.

**1. Start Phoenix** in a second terminal. It runs as a separate tool, not one of FeedGap's
dependencies; the first start downloads it:

```bash
uvx --from arize-phoenix phoenix serve
```

Phoenix's UI is then at <http://127.0.0.1:6006>.

**2. Give Phoenix FeedGap's prices**, so it shows the same cost as FeedGap. Print them:

```bash
uv run feedgap prices
```

For each model you use, add a custom model in Phoenix under Settings → Models, with the printed
name pattern (such as `^openai/gpt-oss-20b$`), provider and prices per million tokens.

**3. Run a mission.** It calls the persona model, as described in "Try the shopper":

```bash
uv run feedgap shop shallow-washer
```

**4. Open the trace.** In Phoenix, open the `feedgap` project and find the trace whose ID the command
printed. It shows one `shopper_run` span, a `model_call` span per step, and a span per tool call.

**5. Compare runs.** These read only the run store and call no model:

```bash
uv run feedgap runs                                   # totals over every stored run
uv run feedgap runs --by prompt                       # one block per prompt version
uv run feedgap runs --by prompt --by outcome          # two levels
uv run feedgap runs --outcome error --provider groq --by prompt
uv run feedgap runs --since 28d --min-reasoning-tokens 10000 --min-call-seconds 120
uv run feedgap runs --by persona --by outcome         # how each shopping style ended
uv run feedgap runs show <run-id>                     # one run again, with its trace ID
```

Each block shows the number of runs and how they ended, the mean steps, the tokens, the model calls
answered from the cache, the total cost, and the median, 95th-percentile and slowest model call.
`--by` takes `prompt`, `provider`, `model`, `mission`, `outcome`, `day`, `persona`, `runner`, `batch`,
`merchant`, `effort` or `max_steps`; runs with no persona or batch are grouped under `none`, runs that
sent no effort under `default`, and runs stored before stage 6 under `max_steps=unknown`. `--persona`,
`--runner`, `--batch`, `--merchant`, `--effort` and `--max-steps` filter by the same fields. `--since` takes a number of days, such as `28d`,
or a UTC date. See `uv run feedgap runs --help` for every filter.

A run store written before stage 5 (format version 1) is upgraded the first time it's opened, after
a copy is kept as `data/runs/runs.sqlite.v1.bak`. Its runs count as agent runs with no persona. A
store from stage 5 (format version 2) is upgraded the same way, after a copy is kept as
`runs.sqlite.v2.bak`; its runs have no effort or step limit on record.

**Without Phoenix:** if Phoenix isn't running, the run works as usual and prints one warning saying
how to start it. To skip tracing altogether, set `FEEDGAP_TRACING=off` in `.env` or the environment.
The run is still logged and stored. `FEEDGAP_TRACES_ENDPOINT` sends traces somewhere else, and
`FEEDGAP_LOG_LEVEL` (`debug`, `info`, `warning` or `error`) sets which events are logged.

Phoenix is under the [Elastic License 2.0](https://github.com/Arize-ai/phoenix/blob/main/LICENSE),
which is source-available rather than open source: running it on your own machine is allowed. FeedGap
sends plain OpenTelemetry (OTLP) traces, so another trace viewer works by changing the endpoint.

## Search by text

The shopper has two ways to search. `search_products` filters structured attributes (width at most
45 cm), and never matches a value the feed leaves empty. `search_text` ranks products by how well
their title, bullet points and description match the shopper's words ("quiet slim"), so it can find a
product whose attributes leave a fact out; the shopper still has to read the listing to confirm it.
A trace shows which search the shopper chose.

By default text search is **keyword** search: SQLite's full-text search (FTS5), ranked by BM25. It
needs no extra package and no model.

Two optional local models make it better. Both run on the CPU, cost nothing, and download once into
`data/models/` (git-ignored):

- **Embeddings** (`BAAI/bge-small-en-v1.5`, about 67 MB) rank listings by meaning, so "silent" can
  match "quiet". Keyword and embedding rankings are combined by reciprocal rank fusion: **hybrid**
  search.
- **A reranker** (`Xenova/ms-marco-MiniLM-L-6-v2`, about 80 MB) reads the query and each of the top
  20 listings together and reorders them.

They use the `fastembed` package. `uv sync` already installs it for development; without the dev
group, run `uv sync --extra embeddings`. Then turn either on in `.env` or the environment:

```bash
FEEDGAP_EMBEDDINGS=on
FEEDGAP_RERANKER=on
```

The run's header then names the models (`Search:   hybrid (keyword + BAAI/bge-small-en-v1.5),
reranker Xenova/ms-marco-MiniLM-L-6-v2`). `.env.example` lists the settings for another model or
cache folder.

The shopper's prompt is now `shopper/v2`, which describes `search_text`. To compare with the stage 2
prompt, run the same mission with `--prompt shopper/v1`, then `uv run feedgap runs --by prompt`:

```bash
uv run feedgap shop shallow-washer --prompt shopper/v1
```

## Measure retrieval

`feedgap retrieval` scores each search method on the 30 missions, with each request as the query.
The right answers come from the answer key, so a product whose feed hides its width still counts as
relevant if it truly fits. It calls no chat model:

```bash
uv run feedgap data generate
uv run feedgap retrieval
uv run feedgap retrieval --k 5
```

It prints recall@k, nDCG@k and MRR for `filters` and `keyword`, and the share of hidden facts each
method still finds, by planted problem kind. With `FEEDGAP_EMBEDDINGS=on` it adds `embeddings` and
`hybrid` rows, and with `FEEDGAP_RERANKER=on` a `+rerank` row for each text method. `--feed`,
`--answer-key` and `--missions` take other files. The results, and what they say, are in
[docs/stages/04-retrieval.md](stages/04-retrieval.md).

## Quality bar and the CI gate

The quality bar (`src/feedgap/evals/data/quality_bar.json`) is the pass rate a shopper setup must
reach on the clean feed. `feedgap evals sweep` measures the setups, `feedgap evals report --batch
ID` recommends the cheapest that clears the bar, and `feedgap evals choose --batch ID --setup ID`
records the choice in `chosen_setup.json`. `feedgap evals record` then copies that setup's model
replies from the response cache into `recordings.jsonl`, with no live call. Both files are
committed.

`feedgap evals gate` runs in CI after the tests. It replays the recordings, with no API key and no
network, and fails when:

- the pass rate falls below the bar, for example after a change to the pick rule or the judge;
- the cost per completed mission rises above the chosen setup's plus its tolerance (10% by
  default), for example after a price file change;
- the recordings are out of date: a change to a prompt, a tool or anything else the model reads
  means the recorded conversation no longer happens.

What it can't catch: the model itself answering differently today. Only a live eval sees that, and
none runs in CI.

To re-record after the model's input changes, measure the change with a live eval run first (it
needs approval, since it costs quota), then:

```bash
uv run feedgap evals report --batch <id>
uv run feedgap evals choose --batch <id> --setup <setup>
uv run feedgap evals record          # from the cache; --allow-live asks before any paid call
uv run feedgap evals gate
```

Until a setup is chosen, the gate prints "no setup chosen yet" and passes.

## Propose fixes

`feedgap fix` turns each gap the scan finds into a job, one (product, field) pair, and asks the
Fixer to find the value in the listing's text. The Fixer must quote the text; code checks that the
quote is in the listing and states the number, and a second model, the Critic, accepts or rejects
the claim. A refused claim gets one more round. Each job ends `proposed`, `not_found`, `rejected` or
`error`. See the plan and its ceiling first. **The dry run calls no model** and writes nothing:

```bash
uv run feedgap fix data/generated/feed.jsonl --dry-run
```

Then run it. **This calls the models for the `fixer` and `critic` roles**, and prints them and
the caps first:

```bash
uv run feedgap fix data/generated/feed.jsonl --limit 3 --answer-key data/generated/answer_key.json
uv run feedgap fix data/generated/feed.jsonl --answer-key data/generated/answer_key.json
```

Results go to `data/fixes/proposals.jsonl`, one line per job, with the evidence and every call's
role, prompt, model, tokens and cost. The second command skips the jobs already there, so it also
finishes a run a daily limit stopped. Then, with no model call:

```bash
uv run feedgap fix --report data/fixes/proposals.jsonl --answer-key data/generated/answer_key.json
```

The design and results are in [stages/07-fixer-critic.md](stages/07-fixer-critic.md).

## Read spec images

`feedgap fix --images` takes the jobs the text pass ended `not_found` and reads each product's spec
image. A vision model transcribes the image to text once; the Fixer then quotes the transcript, the
same check applies, and an image Critic on the vision model judges the claim against the image
itself. It needs a model that reads images for the `vision` role, and `config check` shows whether
yours does:

```bash
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap config check
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap fix data/generated/feed.jsonl --images --dry-run
```

The dry run needs the text pass's results in `data/fixes/proposals.jsonl`. **These call the vision
and fixer models**, and print them and the caps first:

```bash
FEEDGAP_MODEL_VISION=groq:qwen/qwen3.8-27b uv run feedgap fix data/generated/feed.jsonl --images --answer-key data/generated/answer_key.json
uv run feedgap fix --report data/fixes/image_proposals.jsonl --answer-key data/generated/answer_key.json
```

Results go to `data/fixes/image_proposals.jsonl`. The design and results are in
[stages/08-vision.md](stages/08-vision.md).

## Development

```bash
uv run ruff format      # format
uv run ruff check       # lint
uv run pyright          # type check (strict for src/)
uv run pytest           # tests; they never call a real model or read your .env
uv run feedgap evals gate   # the quality gate CI runs after the tests
```

Planning follows spec-driven development with [OpenSpec](https://github.com/Fission-AI/OpenSpec): each
stage is a change under `openspec/changes/`. Rules for coding assistants are in
[CLAUDE.md](../CLAUDE.md).

On Windows, enable symbolic links in Git before cloning (`git config --global core.symlinks true`), or
the OpenSpec skills under `.claude/skills/` arrive as plain text files.
