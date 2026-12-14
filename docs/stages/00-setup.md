# Stage 0: Setup

Git tag: `stage-00`. OpenSpec change: `stage-00-project-setup`.

## What this stage adds

- A Python package, `feedgap`, managed with uv: Python 3.13, a lock file, a `src/` layout.
- Checks that run on every change: ruff (format and lint), pyright (strict for `src/`), pytest, and
  GitHub Actions running all four.
- Typed configuration: one default model, an optional model for each pipeline role, and one API key per
  provider in use.
- `feedgap config check`, a command that shows which model each role will use.

## Why the problem needs it

FeedGap's pipeline has jobs with very different needs:

- **Personas** make many calls, so they want a small, fast, cheap model.
- **The Fixer** must read units and quote evidence carefully.
- **The vision role** needs a model that accepts images.
- **The Critic** checks the Fixer's work, so it should be a different model that doesn't share the
  Fixer's blind spots.

So every later stage asks the same question: which model does this role use? Answering it in one place
keeps model names out of the rest of the code, and lets a learner run everything on one free Groq model
while someone else upgrades just the Critic.

The configuration fails fast, before any model call, and lists every problem at once. A mistyped
setting name such as `FEEDGAP_MODEL_CRITC` is an error, not silently ignored. And no output ever shows a
key, even one pasted into the wrong setting.

## Concepts

| Concept | Where to look |
|---|---|
| Model reference `<provider>:<model-id>` | `src/feedgap/config/model_ref.py` |
| A model per role, falling back to the default | `src/feedgap/config/roles.py` |
| Settings from the environment and `.env`; the environment wins | `src/feedgap/config/settings.py` |
| A key for each provider in use, and only those | `src/feedgap/config/keys.py` |
| Errors that collect every problem | `src/feedgap/config/errors.py` |
| Tests that can never see your real `.env` or keys | `tests/conftest.py` |

## Try it

```bash
git checkout stage-00
uv sync
uv run pytest
uv run feedgap config check
```

With no configuration, the check lists what's missing and exits with status 1. Then try:

```bash
cp .env.example .env    # then set FEEDGAP_DEFAULT_MODEL and GROQ_API_KEY
uv run feedgap config check
FEEDGAP_MODEL_CRITIC=anthropic:some-model uv run feedgap config check
FEEDGAP_MODEL_CRITC=groq:some-model uv run feedgap config check
```

The second command shows the Critic on another model and asks for `ANTHROPIC_API_KEY`. The third
rejects the typo and lists the valid roles.

## Left out on purpose

- **No model is called.** Turning a model reference into a working client is stage 2.
- **No check that a model can do its role's job**, such as accepting images for the vision role. That
  is stage 8, together with fallback models.
- **No configuration file format** such as YAML or TOML. Environment variables and `.env` cover
  everything stage 0 needs.

## Exercise

Add a sixth role, `report`, for a model that writes the merchant's summary. Start with a failing test in
`tests/config/test_roles.py`, then make it pass. What else needs changing so a learner can discover the
new setting?
