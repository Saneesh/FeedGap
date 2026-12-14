# Proposal

Learning-path stage: **Stage 0, Setup** (see `docs/ROADMAP.md`).

## Why

Every later stage depends on the same foundation: a reproducible Python project, fast checks that run on
every change, and one place that decides which model each part of the pipeline uses. Building that first,
with tests, means every later stage starts green and a learner who checks out `stage-00` gets a project
that installs and passes its checks with one command.

## What Changes

- A Python package `feedgap` in a `src/` layout, managed with uv, with a pinned Python version and a
  committed lock file.
- Tooling: ruff (format and lint), pyright (strict for `src/`), pytest.
- Typed configuration: one required default model, an optional model per pipeline role, and API keys per
  provider, loaded from environment variables or a local `.env` file.
- A startup check that fails fast, with a clear message, when the default model is missing, a model
  reference is malformed or names an unsupported provider, or a provider in use has no API key.
- A command-line entry point with one command, `feedgap config check`, that shows which model each
  role will use and whether each required key is present, without ever showing a key.
- GitHub Actions CI running the format check, lint, type check and tests on every push and pull request,
  with no secrets and no network calls to model providers.
- Repository basics: `.gitignore`, `.env.example` with placeholders only, a short `README.md`,
  `docs/decisions.md`, and the stage doc `docs/stages/00-setup.md`.

Out of scope for this stage:

- Any model call, prompt or agent (stage 2).
- Checking that a model can do its role's job, such as image input for the vision role (stage 8).
- Fallback models, budgets and rate-limit settings (stages 5 and 8).
- Database, data generation, API, UI and containers (later stages).

## Capabilities

### New Capabilities

- `configuration`: how FeedGap loads its settings, resolves the model for each pipeline role, validates
  model references and provider keys at startup, and keeps keys out of every output.

### Modified Capabilities

None.

## Impact

- New code: `src/feedgap/` (package, settings, CLI), `tests/`.
- New dependencies: pydantic, pydantic-settings, typer; development: ruff, pyright, pytest.
- New files: `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, `.env.example`,
  `.github/workflows/ci.yml`, `README.md`, `docs/decisions.md`, `docs/stages/00-setup.md`.
- No external services. CI needs no secrets.
