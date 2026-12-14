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

In progress: **stage 0, setup**. FeedGap can load and validate its configuration; no model is called
yet.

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
