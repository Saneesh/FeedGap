# Stage 1: Data

Git tag: `stage-01`. OpenSpec change: `stage-01-data`.

## What this stage adds

- **Category packs:** one JSON file per appliance category (washing machine, refrigerator,
  dishwasher). Each lists the five facts a shopper needs, with a unit, a plausible range and the labels
  a listing uses for each one.
- **A product format:** one immutable product record that every later stage reads, with title,
  description, bullet points, images and structured attributes with units.
- **JSON Lines feeds:** export a catalog to a feed file and import it back. A bad feed is reported line
  by line, every problem at once.
- **A synthetic catalog:** 60 appliances generated from a seed, about two thirds of them with one
  planted problem. Each product has a spec-sheet image.
- **An answer key:** every planted problem with its true value and where that value is stated.
- **A gap scan and a conflict check:** code that finds empty, unusable, implausible and contradictory
  values, without any model.
- Two commands: `feedgap data generate` and `feedgap scan`.

## Why the problem needs it

FeedGap's claim is that facts hidden from a feed's structured fields cost a product its sale. To test
that claim, and every part of FeedGap that acts on it, we need products where we know exactly which
facts are hidden and where the evidence is. Real data can't tell us that. So we make the products
ourselves and plant the problems:

| Planted problem | The feed field | Where the truth is |
|---|---|---|
| `missing_text` | empty | the description, sometimes as `W600×D650mm` |
| `missing_image` | empty | only the spec image |
| `missing_nowhere` | empty | nowhere: the right answer is "unknown" |
| `wrong_unit` | the millimetre number labelled `cm` (`875 cm`) | only the spec image |
| `conflict` | correct | the title and bullet points disagree; one of them is right |

The gap scan and the conflict check come first because they are the cheapest signal in the pipeline.
They need no model, they're instant, and they are exact on the forms they know. Everything later, from
the shoppers to the Fixer, builds on what they find.

## The answer key as the golden set

`answer_key.json` is written while the problems are planted, so it is right by construction. It is the
golden set for the whole project:

- **This stage** checks the scan against it: on a generated catalog the scan must find every expected
  finding and nothing else. `feedgap scan --answer-key` prints that comparison.
- **Stage 5's** loss classifier needs to know which losses are data losses and which are conflicts.
- **Stage 7's** Fixer is graded on whether it recovers each `true_value` from the `sources` listed.
- **Stage 9** uses `missing_nowhere` as the hallucination trap: any value the Fixer proposes there is
  made up.
- **Stage 12** chooses its control group from it.

The key has a `format_version`, and FeedGap refuses a key whose version it doesn't know.

## Concepts

| Concept | Where to look |
|---|---|
| Units and conversion within a kind | `src/feedgap/packs/units.py` |
| Packs as validated data files | `src/feedgap/packs/pack.py`, `src/feedgap/packs/data/` |
| An immutable product format | `src/feedgap/catalog/product.py` |
| Deterministic export, line-numbered import errors | `src/feedgap/feed/jsonl.py` |
| Drafts: plan the listing, then render it | `src/feedgap/synth/draft.py` |
| Planting problems and recording the truth | `src/feedgap/synth/plant.py`, `src/feedgap/synth/answer_key.py` |
| Spec images | `src/feedgap/synth/images.py` |
| Gap scan | `src/feedgap/scan/gaps.py` |
| Values in listing text | `src/feedgap/scan/text_values.py` |
| Conflict check | `src/feedgap/scan/conflicts.py` |
| Measuring code against a golden set | `src/feedgap/scan/compare.py` |

## Try it

```bash
git checkout stage-01
uv sync
uv run pytest
uv run feedgap data generate
uv run feedgap scan data/generated/feed.jsonl --answer-key data/generated/answer_key.json
```

The scan lists 40 products with findings (24 `missing`, 8 `implausible`, 8 conflicts) and ends with
"Matches the answer key". Then look at one product closely:

```bash
grep '"DW-031"' data/generated/feed.jsonl
open data/generated/images/DW-031.png
```

`DW-031` has an empty width, and no text mentions it, but its spec image shows 48.5 cm. That gap is the
problem FeedGap exists to close; reading the image is stage 8.

To see the comparison catch a difference, copy the answer key, delete one entry from `problems`, and
scan with the copy. That finding is then reported as found in addition.

## Left out on purpose

- **No model is called.** Finding the hidden value is the Fixer's job (stage 7), and deciding which of
  two conflicting values is right is the merchant's (stage 11).
- **No image reading.** Images are rendered now so the catalog doesn't change between stages; reading
  them is stage 8.
- **Only the text forms our templates produce.** The text matcher knows labelled values (`Height: 85
  cm`), compact dimensions (`W600×D650mm`) and labelled triples. Real listings phrase values in many
  more ways, such as "60cm wide". The Amazon Berkeley Objects check in stage 8 measures how much that
  matters.
- **No SQLite merchant database, no search index:** stages 4 and 11.
- **JSON Lines only.** A CSV importer can sit beside it later.

## Exercise

Add a `tumble_dryer` category. Write its pack (width, height, depth, drum capacity in kg, and noise in
dB), give it an ID prefix and a product name in the generator, and run the tests. Which tests fail
first, and why? Then generate a catalog and check that the scan still matches the answer key. What
would you need to plant a problem in a field only tumble dryers have?
