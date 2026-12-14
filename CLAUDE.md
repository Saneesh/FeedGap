# FeedGap: rules for coding assistants

Read `docs/ROADMAP.md` and the active OpenSpec change before any task.

## Working method

- **Spec first.** Each stage starts from its OpenSpec change under `openspec/changes/`. Implement only
  what the change lists. If the design needs to change, update the change first and say so.
- **One task at a time.** Before coding a task, give its design in at most five bullets and wait for
  the go-ahead.
- **Stop after each task** for review. Never start the next task without being asked.

## Tests and code

- **Test-driven development for logic:** write a failing test, show it failing, write the code, show
  it passing, then refactor. Show the test output each time.
- **Never call a real model in unit tests.** Use fakes or recorded responses. Live model runs happen
  only when asked.
- **Never weaken a test or an eval threshold to make it pass.** Report the failure instead.
- Small functions, immutable data (return new objects), typed public functions. Pyright runs in strict
  mode for `src/`.
- **Check the current documentation before using a library API.** LangGraph, LangChain and similar
  libraries change quickly.
- **No new dependency without asking.** Add with `uv add`; `uv.lock` is committed.

## After each task

Run and show the results of:

```
uv run ruff format
uv run ruff check
uv run pyright
uv run pytest
```

Then summarise the change and suggest a commit message. The human commits; never run `git commit`,
`git push` or create tags.

## Commit messages

Conventional Commits: `<type>(<scope>): <subject>`, with an optional body and footer.

- Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `chore`, `ci`, `build`.
- Scopes: `data`, `feed`, `scan`, `search`, `persona`, `swarm`, `fixer`, `critic`, `vision`, `guard`,
  `evals`, `approval`, `api`, `ui`, `tracing`, `config`, `deps`, or `stage-NN` for stage docs.
- Breaking change: `!` after the scope and a `BREAKING CHANGE:` footer.

## Secrets and data

- **Never read, print or commit `.env` or any key.** `.env.example` holds placeholders only.
- Data is synthetic, or from public datasets whose licence permits this use (currently Amazon Berkeley
  Objects). Never company data or personal data. Downloaded datasets are never committed.

## Models and cost

- Prompts live in files with a version ID. When a prompt changes, propose an eval run; run it only when
  asked.
- Before any live run, state the model and the budget cap. Any call to a paid model needs explicit
  approval each time.

## Environment

- Never start Docker or Podman unless asked: the development machine has 8 GB of RAM.

## End of each stage

- Update the stage doc in `docs/stages/`.
- Add an entry to `docs/decisions.md` for each real decision, with the alternatives considered.
- Suggest the git tag (`stage-NN`). The human creates it.
