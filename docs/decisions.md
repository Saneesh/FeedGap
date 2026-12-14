# Decisions

One entry per real decision: what was chosen, what else was considered, and why. Entries marked
**draft** were written during implementation and are waiting to be rewritten by the project owner.

## Stage 0: Setup

### Python 3.13 (draft)

- **Chosen:** Python 3.13, pinned in `.python-version` and installed by uv.
- **Considered:** 3.12, which works but gains nothing; 3.14, which LangGraph 1.3.3 doesn't list as
  supported yet.
- **Why:** the newest version every library planned for later stages supports.

### uv with a `src/` layout (draft)

- **Chosen:** uv for Python, dependencies and the lock file; code in `src/feedgap/`.
- **Considered:** Poetry; pip with a virtual environment.
- **Why:** one fast tool with a lock file. The `src/` layout makes tests run against the installed
  package, so packaging mistakes show up early.

### Model reference as `<provider>:<model-id>` (draft)

- **Chosen:** one string per setting, such as `groq:some-model`. The model ID may itself contain
  colons; only the first colon splits. Provider names are case-sensitive.
- **Considered:** separate provider and model settings for every role.
- **Why:** half as many settings, no half-configured roles, and the same form LangChain's model loader
  uses from stage 2.

### Settings from environment variables and `.env` (draft)

- **Chosen:** pydantic-settings, with the environment overriding `.env`. Provider keys use each
  provider's standard name, such as `GROQ_API_KEY`. An empty value counts as not set. Setting names are
  case-insensitive.
- **Considered:** a YAML or TOML file; environment variables only.
- **Why:** keys must come from the environment anyway, and `.env` is the easiest place for a learner to
  edit. Standard key names mean each key is set once for FeedGap and the provider libraries alike.
- **Detail:** pydantic-settings silently ignores names it doesn't know, so a typo such as
  `FEEDGAP_MODEL_CRITC` would vanish. FeedGap scans every `FEEDGAP_MODEL_*` name itself, reading the
  `.env` file with python-dotenv, and rejects unknown roles.

### Validation that reports every problem at once (draft)

- **Chosen:** small pure functions that each return a new immutable value, and one `ConfigError`
  carrying a list of problems.
- **Considered:** pydantic validators on the settings class, which stop at the first failing field.
- **Why:** a learner fixes everything in one pass, and each rule can be tested on its own.

### Keys never appear in output (draft)

- **Chosen:** keys are held as `SecretStr`, and every configuration error is scrubbed of all
  configured key values before it is raised.
- **Considered:** relying on `SecretStr` alone.
- **Why:** a test found that a key pasted into a model setting by mistake was echoed back in the "must
  have the form" error. `SecretStr` only protects the key where it is stored.

### Typer for the command line (draft)

- **Chosen:** Typer, with `feedgap config check` as the first command.
- **Considered:** argparse, which needs no dependency but is verbose for nested commands; Click, which
  Typer is built on.
- **Why:** commands are declared with type hints, and later stages add commands beside this one.

### CI with actions pinned to commit SHAs (draft)

- **Chosen:** GitHub Actions running format check, lint, type check and tests, with no secrets.
  `actions/checkout` and `astral-sh/setup-uv` are pinned to the commit of a release, with the version in
  a comment.
- **Considered:** version tags such as `@v7`.
- **Why:** a tag can be moved to different code; a commit SHA can't. The tests never call a real
  model, so CI needs no keys.

### Ruff ignores OpenSpec's generated files (draft)

- **Chosen:** exclude `.agents/` and `.claude/` from ruff.
- **Why:** ruff 0.17 also formats code blocks inside Markdown, and those files belong to OpenSpec.
  Our own docs and specs are still checked.
