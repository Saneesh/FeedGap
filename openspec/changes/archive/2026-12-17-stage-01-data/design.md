# Design

## Context

Stage 0 left a `feedgap` package with typed configuration and a Typer CLI (`feedgap config check`),
strict pyright for `src/`, and tests that never touch the developer's `.env`. `data/generated/` is
already ignored by git. See `proposal.md` for why this stage exists and `specs/` for the required
behaviour. Nothing in this stage calls a model or the network.

## Goals / Non-Goals

**Goals:**

- One product format and one source of category knowledge (the packs), used by the generator, the
  scan and every later stage.
- A catalog whose every problem is known: the scan's results on it can be checked exactly against the
  answer key.
- All logic is pure functions over immutable data. Only the CLI and the file writers do I/O.

**Non-Goals:**

- Realistic prose. Listing text comes from templates. Real-world text arrives with ABO in stage 8.
- Speed. The catalog is tens of products, not thousands.

## Decisions

### Why a synthetic catalog with planted problems

The problem is facts hidden from the feed's structured fields. To measure whether FeedGap finds and
fixes them, we need to know exactly which facts are hidden and where the evidence is. Real data can't
tell us that, and labelling it by hand is slow. So we plant the problems ourselves and record them in
an answer key as we do it.

- Chosen: a seeded generator that builds clean products first, then plants at most one problem in some
  of them, writing an answer-key entry for each.
- Alternatives: hand-written fixtures, which are too few and too easy to overfit to; ABO listings
  labelled by hand, kept for stage 8 as a realism check rather than as ground truth.

### Category packs as JSON data files

The scan must know what a shopper needs for each category ("a dishwasher needs a width"), and the
generator must make values that fit. Keeping that knowledge in one data file per category means adding
a category is a new file, not new code.

- Chosen: `src/feedgap/packs/data/<category>.json`, loaded and validated with pydantic into frozen
  models. Each field has `name`, `kind` (length, mass, volume, speed, sound, count), `unit`, `min`,
  `max` and `labels` (for example `["Height", "H"]`). Each pack also has a `description` saying its
  ranges are typical values, not limits, since JSON has no comments. A pack's `category` must match
  its file name, so the names later stages rely on can't drift.
- Fields for this stage:
  - washing machine: width, height, depth, capacity (kg), spin speed (rpm)
  - refrigerator: width, height, depth, total capacity (l), noise (dB)
  - dishwasher: width, height, depth, place settings (count), noise (dB)
- Alternatives: Python constants (no learning value in "packs are data"; harder for a merchant to
  extend); YAML (a new dependency and a second format, which stage 0 chose to avoid).

### Units in a small conversion table

Wrong units are one of the problems we plant, and the conflict check must see that 60 cm and 600 mm
agree. A table of units per kind, each with a factor to the kind's base unit, covers what the packs
need: mm, cm, m; g, kg; ml, l; rpm; dB; and `pcs` for counts. Counts get a unit too, because the
gap scan treats an empty unit as `invalid_unit`.

- Chosen: our own table of about 12 units, with exact factors kept as `Decimal`.
- Alternative: Pint, which is complete but a heavy dependency for about 12 units.

### Internal product format

- Chosen: frozen pydantic models, `Product` and `Attribute(value, unit)`, with value a `Decimal` or
  empty. `Product.with_attribute(...)` returns a new product. Attributes are keyed by the pack's field
  names. `merchant_id` is kept for multi-merchant later (see the roadmap) and defaults to `demo`.
- Alternative: frozen dataclasses with hand-written validation. Pydantic is already a dependency and
  gives JSON parsing with line-level errors for free.

### Feed in JSON Lines

- Chosen: one product per line, keys in a fixed order, products sorted by ID, numbers written as
  strings of their decimal form (`"60"`, `"85.5"`) so a round trip is exact. Export sorts and writes;
  import parses each line, gathers every line's errors, then checks for duplicate IDs and unknown
  categories.
- Alternatives: CSV, which is closer to what merchants upload but flattens bullet points and images
  awkwardly; both, which doubles the import code for no gain in this stage. Recorded as a decision
  because a CSV importer may be added later next to this one.

### Generator: clean first, then plant

- Clean product: draw each field uniformly inside a sub-range of the pack's plausible range, rounded
  to realistic steps (width to 0.5 cm, capacity to 0.5 kg, place settings to whole numbers). Text
  templates state some fields in the bullet points and description, always with the true values.
- Planting: a seeded shuffle picks the products that get a problem. Each picked product gets one
  problem of a given kind in one field. Kinds rotate so 60 products give each kind about 8 times, and
  about 20 products stay clean. Each kind changes the product as the spec describes. For example,
  `missing_text` clears the attribute and puts the value in the description; for width and depth it
  always uses the compact `W600×D650mm` form, so every catalog exercises it. About a third of the
  other descriptions use the compact form too.
- `conflict`: the title and the bullet points both state the field, and one of them holds a wrong
  value. The wrong value is about 10% away from the truth but at least one step (200 rpm for spin
  speed), and it stays inside the plausible range. Narrow ranges, such as a dishwasher's 80-90 cm
  height, shrink the gap to fit; it never drops below 3%, well clear of the conflict check's 1%
  tolerance. Titles contain no digits otherwise, so a stated value is never confused with a model
  number.
- `wrong_unit`: the attribute keeps the millimetre number with unit `cm`, and no listing text states
  that field, so the only clue is the implausible value plus the image. Otherwise the true value in
  the text would also raise a conflict, which is a second finding for one problem and would blur the
  answer key.
- All randomness comes from one `random.Random(seed)` passed explicitly; nothing reads the clock.
- Alternative: Faker for text. A new dependency for templated appliance text we can write in a few
  lines.

### Answer key format

- Chosen: `answer_key.json` with `format_version` (`1`), `seed`, `product_count` and `problems`, a
  list sorted by product ID. Each problem has `product_id`, `field`, `kind`, `true_value`, `unit`,
  `feed_value` (empty or the value as written), `sources` (`title`, `bullets`, `description`, `image`)
  and, for conflicts, `stated_values` per source.
- The key is the golden set later stages reuse. The Fixer (stage 7) is graded on it, `missing_nowhere`
  becomes the hallucination trap (stage 9), and stage 12 picks the control group from it. Its
  `format_version` lets those stages detect an old key.
- Alternative: no key, with tests that re-derive the planted problems. Rejected because later stages
  need it as a file anyway.

### Spec images with Pillow

The problem's hardest case is a fact printed only in an image. Stage 8 reads images, but the catalog
should not change between stages, so images are rendered now.

- Chosen: Pillow draws a plain white PNG per product (`images/<product_id>.png`) with the title and a
  "Specifications" table of its required fields, using Pillow's built-in font. Fields planted as
  `missing_nowhere` are left out. The current Pillow API for the built-in font and text drawing is
  checked when the task starts. Images are checked by size and by the values handed to the renderer,
  not by reading pixels back (no OCR in this stage).
- Alternative: SVG text files. There's no new dependency, but vision models expect raster images, and
  stage 8 would need to convert them.

### Gap scan and conflict check as two passes

- Gap scan: per product, per required field: empty value → `missing`; empty, unknown or wrong-kind
  unit → `invalid_unit`; converted value outside the range → `implausible`. One finding per field at
  most, in that order.
- Text values: regular expressions built from each field's labels: `<label>[:]? <number> <unit>`, and
  the compact `W<n>×H<n>×D<n><unit>` family (any subset, `×` or `x`). A number without a label is
  ignored on purpose. Guessing which field "86 cm" belongs to is the Fixer's job, not the scan's.
- Conflict: group each field's values by source, convert them to the canonical unit, and report when
  the largest and smallest differ by more than 1%. An attribute with a gap is not a source.
- Findings are frozen records (`Gap`, `Conflict`) returned as tuples. The command formats them.
- Alternative: one combined pass. Two passes keep "the feed field is bad" separate from "the listing
  contradicts itself", which the loss classifier (stage 5) treats differently: data loss against
  conflict.

### Comparison with the answer key

- Chosen: map each answer-key entry to the finding it should cause (see the gap-scan spec), compare as
  sets of `(product_id, field, finding kind)`, and print found, missed and found in addition, per kind.
  A test asserts that the generated catalog gives zero missed and zero found in addition.
- This is the stage's first measurement of code against a golden set. Stage 6 grows it into evals.

### Command layout

- `feedgap data generate [--out DIR] [--seed N] [--count N]` (defaults `data/generated`, `7`, `60`).
- `feedgap scan FEED [--answer-key FILE]`.
- Typer sub-apps beside `config`, each a thin wrapper over the pure functions.

## Risks / Trade-offs

- [Templated text is too regular, so the text matcher looks better than it would on real listings] →
  Accepted for stage 1. The ABO realism check in stage 8 measures it on real text.
- [PNG bytes differ between Pillow versions] → The tests check that the feed and key files are
  byte-identical, but for images only their existence, size and inputs. `uv.lock` pins Pillow.
- [The 1% conflict tolerance hides small real conflicts] → It is one named constant, and a test covers
  each side of it.
- [Pack ranges are our guesses] → They are documented in the pack files as typical ranges for EU
  appliances, not authoritative limits.
