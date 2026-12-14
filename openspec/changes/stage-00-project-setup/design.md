# Design

## Context

The repository holds only a licence, the OpenSpec setup, `CLAUDE.md` and `docs/ROADMAP.md`. See
`proposal.md` for why this stage comes first and `specs/configuration/spec.md` for the required
behaviour. The machine has uv installed but only Python 3.9 from the system, so uv must provide the
project's Python. CI runs on GitHub Actions.

## Goals / Non-Goals

**Goals:**

- `uv sync` followed by the four checks works on a fresh clone with nothing else installed.
- Configuration problems are all reported at once, so a learner fixes them in one pass rather than one
  error per run.
- The configuration code is pure and immutable, so it is fully testable without environment side
  effects.

**Non-Goals:**

- Creating model clients. This stage only decides *which* model each role uses; stage 2 turns a model
  reference into a client.

## Decisions

### Why configuration is the first behaviour

Every later stage asks "which model does this role use?". The problem needs different roles to use
different models (a cheap model for many persona calls, a stronger one for the Critic), and the
learner's default setup must work with one free Groq key. Settling this now keeps model names out of
every later module.

### Python 3.13, provided by uv

- Chosen: Python 3.13, pinned in `.python-version`; uv downloads it.
- Alternatives: 3.12 (oldest still common, no benefit here); 3.14 (newest, but some libraries used in
  later stages may lag). The first task confirms that 3.13 is available to uv and that LangGraph and
  LangChain support it; if not, fall back to 3.12 and record why.

### uv with a `src/` package layout

- Chosen: `uv init --package`, code in `src/feedgap/`, a `feedgap` console script.
- Alternatives: Poetry (slower, a second tool to learn); plain pip and venv (no lock file).
- The `src/` layout means tests run against the installed package, which catches packaging mistakes
  early.

### Model reference as `<provider>:<model-id>`

- Chosen: one string per setting, for example `groq:some-model`. It reads naturally in a `.env` file and
  matches the `provider:model` form that LangChain's model loader uses from stage 2, so no translation
  layer is needed later beyond provider names that differ (mapped in stage 2).
- Alternative: separate provider and model settings per role. Doubles the number of settings and makes
  half-configured roles possible.

### Settings layout

- `FEEDGAP_DEFAULT_MODEL`: required.
- `FEEDGAP_MODEL_<ROLE>`: optional, one per role (`PERSONA`, `FIXER`, `VISION`, `CRITIC`, `GUARD`).
- Provider keys use each provider's standard variable name: `GROQ_API_KEY`, `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY`, `GOOGLE_API_KEY`. The provider client libraries read these same names, so a
  learner sets each key once.
- Loaded with pydantic-settings, which gives environment-over-`.env` precedence and `SecretStr` for keys.
  `SecretStr` hides the value in the text form of the settings, which covers most of the "keys never
  appear in output" requirement; tests cover the rest.
- Unknown roles: pydantic-settings ignores variables it doesn't know, so a typo such as
  `FEEDGAP_MODEL_CRITC` would be silently ignored. The loader therefore scans the environment and the
  `.env` file for the `FEEDGAP_MODEL_` prefix and rejects unknown roles.
- Alternatives: a YAML or TOML config file (one more file format, and keys must still come from the
  environment); environment variables without a `.env` file (awkward for learners).

### Validation as pure functions that collect every problem

- Chosen: small pure functions, each returning new immutable objects: parse a model reference, resolve
  the model for each role, find providers without keys. Validation gathers all problems and raises one
  error listing them.
- Alternative: pydantic validators on the settings class. They stop at the first failing field and mix
  parsing with environment loading, which makes the rules harder to test on their own.

### Command line with Typer

- Chosen: Typer, with `feedgap config check` as the first command; later stages add commands beside it.
- Alternatives: argparse (no dependency, but verbose for nested commands); Click (Typer is built on it,
  with type hints doing the declaration).

### Tooling settings

- Ruff for formatting and linting, line length 100, with rule sets for errors, imports, bug patterns,
  modern syntax, simplifications and pytest style.
- Pyright strict for `src/`, standard for `tests/`, so test fakes don't need full annotations.
- pytest with tests in `tests/`. An automatic fixture removes every `FEEDGAP_*` variable and provider
  key from the test environment and points settings at a temporary `.env`, so a developer's real keys
  and `.env` file can never affect or leak into a test.

### Continuous integration

- GitHub Actions on push and pull request: install uv, `uv sync --locked`, then `ruff format --check`,
  `ruff check`, `pyright`, `pytest`.
- No secrets in the workflow: the tests never need a real key.
- Action versions are checked against their current documentation when the workflow is written.

## Risks / Trade-offs

- [Groq model IDs change often] → No model ID is hard-coded in code. `.env.example` shows a placeholder
  and the stage doc tells the learner where to find Groq's current model list.
- [A learner's real `.env` is read by the program] → Intended for real runs; tests never read it
  because of the fixture above, and the configuration check never prints key values.
- [Supported-provider list will grow] → Kept as one constant; adding a provider is a one-line change plus
  its key setting and a test.
- [Strict typing slows the first stages] → Strict only for `src/`; the payoff is catching mistakes in
  data-heavy code from stage 1 on.
