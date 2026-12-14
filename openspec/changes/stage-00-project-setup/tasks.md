# Tasks

## 1. Project skeleton and tooling

- [x] 1.1 Confirm uv can install Python 3.13 and that LangGraph and LangChain support it (current docs); pin it in `.python-version`, or pin 3.12 and record why. Verify: `uv run python --version` prints the pinned version.
- [x] 1.2 Create the package with `uv init --package` (`src/feedgap/`, `feedgap` console script) and add development dependencies ruff, pyright and pytest. Verify: `uv sync --locked` succeeds on the committed `uv.lock`.
- [x] 1.3 Configure ruff (line length 100, rule sets from design.md), pyright (strict for `src/`, standard for `tests/`) and pytest in `pyproject.toml`. First failing test: `tests/test_package.py` imports `feedgap` and checks it exposes a version string. Verify: `uv run ruff format --check`, `uv run ruff check`, `uv run pyright` and `uv run pytest` all pass.
- [x] 1.4 Add `.gitignore` (`.env`, `.venv/`, caches, `data/downloads/`, `data/generated/`, `*.db`, `.DS_Store`) and `.env.example` with placeholder values only. Verify: `git check-ignore .env` reports it ignored and `.env.example` contains no real key.

## 2. Model references

- [x] 2.1 First failing tests: `groq:some-model` parses to provider `groq` and model ID `some-model`; `some-model`, `groq:` and `:some-model` are rejected with a message naming the setting and the form `<provider>:<model-id>`. Implement an immutable model reference and its parser. Verify: the tests pass.
- [x] 2.2 First failing test: `acme:some-model` is rejected with a message listing `groq`, `openai`, `anthropic` and `google`. Implement the supported-provider check. Verify: the test passes.

## 3. Roles and model resolution

- [x] 3.1 First failing tests: with only a default model every role (`persona`, `fixer`, `vision`, `critic`, `guard`) resolves to it; with a `critic` model only `critic` changes; resolving returns a new mapping and leaves its input unchanged. Implement the role list and resolution. Verify: the tests pass.
- [x] 3.2 First failing tests: `FEEDGAP_MODEL_CRITC` (a typo) is rejected with a message listing the valid roles, and every problem found is reported together. Implement the prefix scan over a set of variables. Verify: the tests pass. (The `.env`-file case moved to 4.1, where the file is first read.)

## 4. Settings loading and key checks

- [x] 4.1 Add pydantic and pydantic-settings. Add an automatic test fixture that removes every `FEEDGAP_*` variable and provider key from the test environment and points settings at a temporary `.env`. First failing tests: a missing default model fails with a message naming `FEEDGAP_DEFAULT_MODEL`; an environment variable overrides the same setting in `.env`; a role typo such as `FEEDGAP_MODEL_CRITC` in the `.env` file is rejected. Implement the settings loader. Verify: the tests pass and no test reads the developer's real `.env`.
- [x] 4.2 First failing tests: all-Groq configuration with only the Groq key passes; a `critic` on `anthropic` without an Anthropic key fails naming `anthropic` and `critic`; an unused provider needs no key; several problems are reported together in one error. Implement the key check and combined validation. Verify: the tests pass.
- [ ] 4.3 First failing tests: the text form of the loaded settings, and a validation error raised while keys are set, contain none of the key values. Implement whatever the tests show is missing. Verify: the tests pass.

## 5. Configuration check command

- [ ] 5.1 Add Typer. First failing tests, using Typer's test runner: with a valid configuration `feedgap config check` prints each role, its model and "key present", and exits 0; with a missing key it prints the validation message and exits non-zero; a test that makes any network connection fail proves the command makes none. Implement the command. Verify: the tests pass and `uv run feedgap config check` runs with a placeholder configuration.
- [ ] 5.2 Write `README.md`: one-paragraph pitch, status "in progress, stage 0", setup (`uv sync`, copy `.env.example` to `.env`, choose a current Groq model, `uv run feedgap config check`) and how to run the checks. Verify: each command in the README runs as written on this machine.

## 6. Continuous integration

- [ ] 6.1 Write `.github/workflows/ci.yml` (on push and pull request: set up uv, `uv sync --locked`, format check, lint, type check, tests; no secrets), checking the current versions of the actions used. Verify: the same command sequence passes locally; after the human pushes, the workflow run on GitHub is green.

## 7. Close the stage

- [ ] 7.1 Write `docs/stages/00-setup.md`: what this stage adds, why the problem needs it, how to run it, what was left out, and one exercise (for example: add a `report` role). Verify: the steps in the doc run as written.
- [ ] 7.2 Create `docs/decisions.md` with draft entries for this stage's decisions (Python version, uv and `src/` layout, model reference format, settings layout, validation style, Typer, CI), each with the alternatives considered, for the human to rewrite in their own words. Verify: every decision in design.md has an entry.
- [ ] 7.3 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-00-project-setup --strict`; summarise the stage and suggest the commit messages and the tag `stage-00`. Verify: all checks pass.

## Workflow follow-up

- The human reviews, commits and creates the `stage-00` tag.
- Archive the change with `openspec archive stage-00-project-setup` once committed.
