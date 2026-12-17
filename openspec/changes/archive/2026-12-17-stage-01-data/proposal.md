# Proposal

Learning-path stage: **Stage 1, Data** (see `docs/ROADMAP.md`).

## Why

Every later stage needs products to work on. Shoppers search them, the Fixer repairs them, and evals
score the results. Those products must contain the problems FeedGap exists to find: values missing
from structured fields, values only in the description or an image, wrong units, and listings that
contradict themselves. A synthetic catalog where we plant those problems ourselves gives us something
no real dataset gives: an exact answer key. With it, every later stage can be measured instead of
eyeballed. The code-only gap scan and conflict check also come first, because they are the cheapest
signal in the pipeline and need no model.

## What Changes

- **Category packs:** one data file per appliance category (washing machine, refrigerator,
  dishwasher). Each lists the fields a shopper needs, with the unit, the plausible range and the
  labels a listing may use for each field.
- **An internal product format:** one validated, immutable product record (title, description,
  bullet points, image references and structured attributes with units) that every later stage reads.
- **Feed export and import in JSON Lines:** write a catalog to a feed file and read a feed file back
  into the internal format. Invalid lines are reported with their line numbers.
- **A synthetic catalog generator:** deterministic from a seed. It writes the feed, a spec-sheet PNG
  image per product, and an answer key. It plants these problems: a value missing from the field but
  stated in the description, missing but shown only in the image, missing everywhere, stated in the
  wrong unit, and a title that contradicts the bullet points.
- **An answer key:** a versioned file listing every planted problem, with the true value and where the
  evidence for it is. It is the golden set for this and every later stage.
- **A gap scan (code only):** for each product, the pack's required fields that are empty, have an
  unknown unit, or hold an implausible value.
- **A conflict check (code only):** values for the same field that the title, bullet points,
  description and structured attributes state differently.
- **Commands:** `feedgap data generate` writes a catalog. `feedgap scan` reports gaps and conflicts
  for a feed, and can compare them with an answer key.

Out of scope for this stage:

- Any model call. Finding the value, and deciding which of two conflicting values is right, are the
  Fixer's job (stage 7) and the merchant's (stage 11).
- Reading images. Stage 1 only renders them; reading them is stage 8.
- Amazon Berkeley Objects listings (stage 8).
- The SQLite merchant database and write-back (stages 4 and 11), and search indexes (stage 4).
- Feed formats other than JSON Lines, such as CSV or merchant-centre XML.
- Shopper personas, missions and the loss classifier (stages 2 and 5).
- Choosing the control group for the final comparison (stage 12).

## Capabilities

### New Capabilities

- `category-packs`: what each product category requires (fields, units, plausible ranges, the labels
  used in listing text) and how packs are loaded and validated.
- `product-feed`: the internal product format, and exporting to and importing from JSON Lines feed
  files.
- `synthetic-catalog`: generating a reproducible catalog with planted problems, spec images and an
  answer key.
- `gap-scan`: finding missing, invalid and implausible required values and conflicting values in a feed,
  and comparing the findings with an answer key.

### Modified Capabilities

None.

## Impact

- New code: `src/feedgap/packs/` (packs, units), `src/feedgap/catalog/` (the product format),
  `src/feedgap/feed/` (JSON Lines), `src/feedgap/synth/` (generator, images, answer key),
  `src/feedgap/scan/` (gaps, conflicts, text quantities), new CLI commands, and tests for each.
- New dependency: Pillow, to render spec images (approved for this stage).
- Generated files go to `data/generated/`, which git already ignores. Nothing generated is committed.
- No model calls, no network, no secrets.
