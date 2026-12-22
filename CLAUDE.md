# FeedGap: rules for coding assistants

Read `docs/ROADMAP.md` and the active OpenSpec change before any task.

## Working method

- **Spec first.** Each stage starts from its OpenSpec change under `openspec/changes/`. Implement only
  what the change lists. If the design needs to change, update the change first and say so.
- **Tasks run in order, one at a time,** each with its own tests and its own commit.
- **How far to go before stopping:**
  - Setup stages (stage 0, and others the human names): implement the whole stage, then stop for
    review.
  - From stage 2 on: stop at the review checkpoints listed at the top of the change's `tasks.md`:
    2 or 3 per stage, each after a task group whose work can be tried on its own. Within a
    checkpoint, go on from one group to the next without stopping.
- **Always stop early** when a check fails and can't be fixed within the spec, when the work needs
  something the spec doesn't cover, or when a design question comes up. Never work around these
  silently.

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

Then commit the task:

- Stage files by name, never whole folders, and check `git status` first.
- One commit per task, in the format below, with no AI attribution footer.
- Never run `git push` and never create tags: the human reviews, tests and pushes.

When stopping for review, summarise each commit and the check results, and say how to try the work.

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

- Never start Docker, Podman or Colima unless asked: the development machine has 8 GB of RAM.

## End of each stage

- Update the stage doc in `docs/stages/`.
- Add an entry to `docs/decisions.md` for each real decision, with the alternatives considered.
- Suggest the git tag (`stage-NN`). The human creates it.
