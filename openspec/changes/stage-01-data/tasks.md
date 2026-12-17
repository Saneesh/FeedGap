# Tasks

Stop for review after each `##` group.

## 1. Units and category packs

- [x] 1.1 First failing tests: 600 mm converts to 60 cm, 2 l to 2000 ml, and 1.5 kg to 1500 g; `furlong` is refused as unknown; `kg` to `cm` is refused as a kind mismatch, naming both units. Implement the unit table and conversion with `Decimal`. Verify: the tests pass.
- [x] 1.2 First failing tests: a pack with a range upside down fails naming the file and the field; a pack with a duplicate field and a field with no labels fails with one error listing both; a unit of the wrong kind is rejected. Implement the frozen pack models and the loader. Verify: the tests pass.
- [x] 1.3 Write the three pack files (washing machine, refrigerator, dishwasher) with the fields in design.md. First failing tests: loading the shipped packs gives exactly those three categories, and each requires `width`, `height` and `depth` as lengths in cm. Verify: the tests pass, and the pack files are included in the built package (`uv build`, then list the wheel's contents).

## 2. Product format and JSON Lines feed

- [x] 2.1 First failing tests: a product with an empty `width` is valid and reads `width` as empty; `with_attribute` returns a new product and leaves the original unchanged; a product can't be changed in place. Implement `Product` and `Attribute`. Verify: the tests pass.
- [x] 2.2 First failing tests: exporting the same products twice gives byte-identical files; the lines are sorted by product ID with keys in a fixed order; decimals are written exactly (`"85.5"`). Implement export. Verify: the tests pass.
- [x] 2.3 First failing tests: export then import gives equal products; a feed whose line 3 is invalid JSON and whose line 7 has no title fails with one error naming both lines; a duplicate ID names both lines; an unknown category names the line; blank lines are ignored. Implement import. Verify: the tests pass.

## 3. Synthetic catalog

- [x] 3.1 First failing tests: with seed 7 and 60 products, generation is identical on two runs and differs with seed 8; every clean product has every required field filled, in range and in the canonical unit; every value its text states matches the attribute. Implement clean generation and the text templates with one explicit `random.Random`. Verify: the tests pass.
- [x] 3.2 First failing tests, one per problem kind, checking the product changes in the spec's scenarios; at most one problem per product; each kind planted at least twice and at least a quarter of products clean at 60 products; `W600×D650mm`-style text appears for at least one `missing_text` width or depth. Implement planting. Verify: the tests pass.
- [x] 3.3 First failing tests: the answer key has `format_version` 1, the seed and the count; there is one entry per planted problem, sorted by product ID; a `missing_image` entry has an empty feed value and only `image` as a source; a `conflict` entry lists both stated values; writing it twice gives byte-identical files. Implement the answer key and its writer. Verify: the tests pass.
- [x] 3.4 Add Pillow with `uv add pillow` (approved for this stage), checking the current documentation for the built-in font and text drawing. First failing tests: the renderer is given every required field except `missing_nowhere` ones; it writes a PNG of the expected size; every product's image reference names an existing file. Implement the spec image. Verify: the tests pass and one image, opened by hand, is readable.
- [x] 3.5 First failing tests, with Typer's test runner and a temporary directory: `feedgap data generate --out <tmp>` writes `feed.jsonl`, `answer_key.json` and one image per product, prints the paths and exits 0; a test that makes any network connection fail proves the command makes none. Implement the command. Verify: the tests pass and `uv run feedgap data generate` fills `data/generated/`, which `git status` doesn't show.

## 4. Gap scan

- [x] 4.1 First failing tests: an empty `width` gives `missing`; height 180 `kg` gives `invalid_unit` naming the unit; an empty unit gives `invalid_unit`; width 600 `cm` on a dishwasher gives `implausible` with the value and the range; width 600 `mm` gives nothing; a field gets at most one gap. Implement the gap scan. Verify: the tests pass.
- [x] 4.2 First failing test: on a generated catalog, the gaps found equal the `missing` and `implausible` findings expected from its answer key, and no clean product has a gap. Fix whatever the test shows, in the scan or in the generator. Verify: the test passes.

## 5. Conflict check

- [x] 5.1 First failing tests: `Height: 85 cm` gives height 85 cm; `H 85cm` gives the same; `W600×D650mm` gives width 60 cm and depth 65 cm; `60 x 85 x 60 cm` with a `W×H×D` label gives all three; `86 cm` with no label gives nothing; a number in a word, such as a model code `WM860`, gives nothing. Implement the text value finder from the pack labels. Verify: the tests pass.
- [x] 5.2 First failing tests: a title saying `Height 86 cm` against bullet points saying `Height 96 cm` gives one conflict listing both; a 60 cm attribute against `Width 600 mm` in the description gives none; a 0.9% difference gives none and a 1.1% difference gives one; an empty or implausible attribute is not a source. Implement the conflict check. Verify: the tests pass.
- [x] 5.3 First failing test: on a generated catalog, the conflicts found equal the planted `conflict` entries, and no clean product has a conflict. Fix whatever the test shows. Verify: the test passes.

## 6. Scan command and answer-key comparison

- [x] 6.1 First failing tests: comparing findings with an answer key gives found, missed and found-in-addition counts for each kind; a missed and an extra finding are each listed by product and field. Implement the comparison. Verify: the tests pass.
- [x] 6.2 First failing tests, with Typer's test runner: `feedgap scan <feed>` lists findings per product and a count of each kind, exits 0, and makes no network connection; an unreadable feed exits non-zero with the import error; `--answer-key` adds the comparison, and on a generated catalog shows zero missed and zero found in addition. Implement the command. Verify: the tests pass, and `uv run feedgap data generate && uv run feedgap scan data/generated/feed.jsonl --answer-key data/generated/answer_key.json` runs as described.
- [ ] 6.3 Update `README.md`: the status line, and a "Try the data" section with the two commands above. Verify: the commands run as written.

## 7. Close the stage

- [ ] 7.1 Write `docs/stages/01-data.md`: what this stage adds, why the problem needs it, how to run it, the answer key as the golden set, what was left out, and one exercise (for example, add a `tumble_dryer` pack and a planted problem in its own field). Verify: the steps in the doc run as written.
- [ ] 7.2 Add draft entries to `docs/decisions.md` for this stage's decisions (synthetic catalog with an answer key, packs as JSON, own unit table, product format, JSON Lines, planting rules, answer-key format, Pillow images, two-pass scan, answer-key comparison), each with the alternatives considered. Verify: every decision in design.md has an entry.
- [ ] 7.3 Run `uv run ruff format`, `uv run ruff check`, `uv run pyright`, `uv run pytest` and `openspec validate stage-01-data --strict`; summarise the stage and suggest the tag `stage-01`. Verify: all checks pass.

## Workflow follow-up

- The human reviews and pushes after each group, and checks that CI is green.
- Archive the change once stage 1 is reviewed, before the `stage-01` tag is created.
- The human creates the `stage-01` tag.
