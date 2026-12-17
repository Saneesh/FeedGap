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

## Stage 1: Data

### A synthetic catalog with an answer key (draft)

- **Chosen:** a seeded generator that builds clean products, plants at most one known problem in about
  two thirds of them, and writes an answer key while it plants.
- **Considered:** hand-written fixtures, which are too few and easy to overfit; Amazon Berkeley Objects
  listings labelled by hand, which are realistic but slow to label and never certain.
- **Why:** every later stage needs exact ground truth to be measured against. Planting the problems
  ourselves makes the answer key right by construction. ABO comes in stage 8 as a realism check.

### Category packs as JSON data files (draft)

- **Chosen:** one JSON file per category in `src/feedgap/packs/data/`, validated with pydantic into
  frozen models. Each field has a name, kind, unit, plausible range and text labels. A pack also has a
  `description`, because JSON has no comments, and its category must match its file name.
- **Considered:** Python constants; YAML files.
- **Why:** adding a category should mean adding a file, not code. YAML would be a new dependency and a
  second format, which stage 0 chose to avoid.

### Our own unit table (draft)

- **Chosen:** a table of ten units in six kinds, with exact `Decimal` factors. Counts use the unit
  `pcs`, so an empty unit is always an error in the gap scan.
- **Considered:** Pint.
- **Why:** Pint is complete but heavy for ten units. Exact decimals mean 600 mm is exactly 60 cm.

### An immutable product format (draft)

- **Chosen:** frozen pydantic `Product` and `Attribute` models. Attributes sit in a read-only mapping,
  and `with_attribute` returns a new product. `merchant_id` defaults to `demo`.
- **Considered:** frozen dataclasses with hand-written validation.
- **Why:** pydantic is already a dependency and gives field-level errors for free. A frozen model alone
  still lets a dict field change in place, so the mapping is read-only too.

### JSON Lines feeds (draft)

- **Chosen:** one product per line, sorted by ID, with keys in a fixed order and numbers written as
  exact decimal strings. Import gathers every bad line, duplicate ID and unknown category into one
  error. Unknown keys on a product are rejected.
- **Considered:** CSV, which is closer to what merchants upload but flattens bullet points and images;
  both formats; ignoring unknown keys.
- **Why:** the same catalog always gives the same file, which keeps tests and diffs exact. Rejecting
  unknown keys catches typos; a real merchant importer may need to relax this.

### Plan the listing, then render it (draft)

- **Chosen:** each product is first a draft (true values, feed attributes, and which source states
  which field). Planting changes the draft; rendering turns it into listing text. Titles contain no
  digits.
- **Considered:** generating text first and editing it to plant problems.
- **Why:** the text can never disagree with the plan, and a stated value is never confused with a
  model number.

### Planting rules (draft)

- **Chosen:** a third of products stay clean. The rest get one problem each, rotating through the five
  kinds. `wrong_unit` problems state the true value only in the image. A conflict's wrong value is
  about 10% away (at least one step, never below 3%) and stays inside the plausible range.
  `missing_text` for width or depth always uses the compact `W600×D650mm` form.
- **Considered:** several problems per product; stating the true value in the text for `wrong_unit`;
  a fixed 10% for conflicts.
- **Why:** one problem per product keeps each finding traceable to one answer-key entry. True text for
  `wrong_unit` would also raise a conflict, two findings for one problem. A fixed 10% didn't fit narrow
  ranges, such as a dishwasher's 80-90 cm height, or steps larger than 10%, such as 200 rpm.

### Answer key format (draft)

- **Chosen:** `answer_key.json` with `format_version` 1, the seed, the count, and one entry per problem:
  true value, value as written in the feed, the sources that state the truth, and both stated values
  for conflicts. Reading refuses other versions and unknown problem kinds.
- **Considered:** no key file, with tests re-deriving the planted problems.
- **Why:** later stages need the key as a file anyway. The version lets them refuse an old key
  instead of misreading it.

### Spec images with Pillow (draft)

- **Chosen:** Pillow renders a plain spec-sheet PNG per product with its built-in Aileron font.
  Fields planted as `missing_nowhere` are left out. Tests check the inputs and the size, not the
  pixels.
- **Considered:** SVG files, which need no dependency; rendering images in stage 8.
- **Why:** facts hidden in images are the core of the problem, and the catalog shouldn't change
  between stages. Vision models expect raster images.

### Gap scan and conflict check as two passes (draft)

- **Chosen:** the gap scan judges each attribute (missing, then unit, then range, one gap per field).
  The conflict check compares values across the title, bullets, description and attribute, ignoring
  attributes the gap scan flags. Values more than 1% apart conflict.
- **Considered:** one combined pass.
- **Why:** "the feed field is bad" and "the listing contradicts itself" lead to different actions
  later: the loss classifier in stage 5 separates data loss from conflict.

### Only labelled values count in listing text (draft)

- **Chosen:** a value counts when it follows a field label (`Height: 85 cm`), or appears as compact
  dimensions (`W600×D650mm`) or a labelled triple. A number without a label is ignored.
- **Considered:** guessing the field from the unit or the size of the number.
- **Why:** guessing would make the scan wrong in ways the answer key can't explain. Working out which
  field a bare "86 cm" belongs to is the Fixer's job in stage 7.

### Measuring the scan against the answer key (draft)

- **Chosen:** each planted kind maps to the finding it should cause, and the scan's findings are
  compared as sets of (product, field, kind): found, missed and found in addition. `feedgap scan
  --answer-key` prints the table.
- **Considered:** checking the scan only with unit tests.
- **Why:** this is FeedGap's first measurement of code against a golden set. Stage 6 grows it into
  evals.

### Command layout (draft)

- **Chosen:** `feedgap data generate` as a Typer sub-command beside `config`, and `feedgap scan FEED`
  at the top level. Both are thin wrappers over pure functions. `scan` exits 0 whenever the feed
  imports, whatever it finds.
- **Considered:** `feedgap data scan`; making `scan` exit non-zero when it finds gaps.
- **Why:** scanning is something a merchant does to any feed, not only generated data. Findings are the
  expected result of a scan, not a failure, so a script can tell "the feed is broken" (exit 1) from
  "the feed has problems" (exit 0).
