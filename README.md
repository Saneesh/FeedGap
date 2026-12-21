# FeedGap

**Find the product facts AI shoppers can't see.**

AI assistants can now shop for customers, reading the product feeds that merchants send them. Facts a
person would read on the website, such as a width printed in a spec image, "W600×D650mm" in a
description, or a title that contradicts its bullet points, often never reach the feed's structured
fields. The assistant can't confirm them, so a better product loses to a worse one.

FeedGap simulates AI shoppers against a merchant's feed, shows which products lose and why, proposes
each missing or wrong value with its evidence, lets the merchant approve it, and re-runs the shoppers to
measure the difference. It is a simulation: it does not know how any real assistant ranks products.

The repository is also a learning path for agentic AI engineering, built in tagged stages, one concept
per stage. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Status

In progress: **stage 2, first agent**. FeedGap generates a synthetic appliance catalog with planted
feed problems, finds missing, implausible and conflicting values with code alone, and runs one AI
shopper on a customer's request against the feed.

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
[`src/feedgap/shop/data/missions.json`](src/feedgap/shop/data/missions.json):
`slim-quiet-dishwasher`, `family-dishwasher`, `narrow-fridge-freezer`, `compact-quiet-fridge`,
`big-drum-washer` and `shallow-washer`. See the options without calling a model:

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

It prints the model, prompt version and step limit first, then each step's tool calls and results,
and finally the outcome (`picked`, `no_pick`, `step_limit` or `error`) with the pick and its reasons.
Use `--feed` to run on another feed.

## Development

```bash
uv run ruff format      # format
uv run ruff check       # lint
uv run pyright          # type check (strict for src/)
uv run pytest           # tests; they never call a real model or read your .env
```

Planning follows spec-driven development with [OpenSpec](https://github.com/Fission-AI/OpenSpec): each
stage is a change under `openspec/changes/`. Rules for coding assistants are in
[CLAUDE.md](CLAUDE.md).

On Windows, enable symbolic links in Git before cloning (`git config --global core.symlinks true`), or
the OpenSpec skills under `.claude/skills/` arrive as plain text files.

## Licence

[MIT](LICENSE)
