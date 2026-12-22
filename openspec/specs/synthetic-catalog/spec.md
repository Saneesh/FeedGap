# synthetic-catalog Specification

## Purpose

Produces a reproducible appliance catalog with known, planted feed problems, a spec image for each
product and an answer key, so that every stage can be tested and measured against exact ground truth.

## Requirements

### Requirement: Reproducible generation
Generating a catalog SHALL depend only on the seed and the product count. The same seed and count SHALL
give byte-identical feed and answer-key files.

#### Scenario: Same seed
- **WHEN** a catalog is generated twice with seed 7 and 60 products
- **THEN** the feed files are identical and the answer-key files are identical

#### Scenario: Different seed
- **WHEN** catalogs are generated with seeds 7 and 8
- **THEN** the feeds differ

### Requirement: Clean products are consistent
A product with no planted problem SHALL have every required field filled with a plausible value in the
canonical unit. Every value its title, bullet points or description state SHALL match that attribute.

#### Scenario: Clean product scans clean
- **WHEN** a product without planted problems is scanned
- **THEN** no gap and no conflict is reported for it

### Requirement: Planted problem kinds
The generator SHALL plant five kinds of problem in required fields, at most one per product:
`missing_text`, `missing_image`, `missing_nowhere`, `wrong_unit` and `conflict`.

#### Scenario: Missing, stated in the description
- **WHEN** `missing_text` is planted for a field
- **THEN** the field is empty, the description states its value, and the title and bullet points do not

#### Scenario: Missing, shown only in the image
- **WHEN** `missing_image` is planted for a field
- **THEN** the field is empty, the spec image shows its value, and no listing text states it

#### Scenario: Missing everywhere
- **WHEN** `missing_nowhere` is planted for a field
- **THEN** the field is empty, and neither the listing text nor the spec image states its value

#### Scenario: Wrong unit
- **WHEN** `wrong_unit` is planted for a length field
- **THEN** the field holds the millimetre number with unit `cm`, which is implausible, no listing text
  states the field, and only the spec image shows the true value

#### Scenario: Title contradicts bullet points
- **WHEN** `conflict` is planted for a field
- **THEN** the title and the bullet points state different values for it, and the attribute and the
  spec image hold the true value

#### Scenario: Every kind appears
- **WHEN** a catalog of 60 products is generated
- **THEN** each of the five problem kinds is planted at least twice, and at least a quarter of the
  products have no planted problem

#### Scenario: Compact dimension text
- **WHEN** `missing_text` is planted for width or depth
- **THEN** in some products the description states it in compact form, such as `W600×D650mm`

### Requirement: Spec images
Each product SHALL have a spec-sheet PNG image showing the values of its required fields, referenced
from the product's image list. A field planted as `missing_nowhere` SHALL NOT appear in the image.

#### Scenario: Image for every product
- **WHEN** a catalog is generated
- **THEN** every product's image reference names an existing PNG file in the output directory

### Requirement: Answer key
The generator SHALL write an answer key with a format version, the seed, the product count, and one
entry per planted problem. Each entry gives the product ID, the field, the kind, the true value and
unit, the value as it appears in the feed, and the sources where the true value is stated
(`description`, `title`, `bullets`, `image`, or none).

#### Scenario: Entry for a missing-from-image problem
- **WHEN** `missing_image` is planted for a dishwasher's height
- **THEN** its answer-key entry has kind `missing_image`, the true height in centimetres, an empty feed
  value, and `image` as its only source

#### Scenario: Entry for a conflict
- **WHEN** a conflict is planted between a title saying 86 cm and bullet points saying 96 cm
- **THEN** its answer-key entry has kind `conflict` and the true value, and lists both stated values

### Requirement: Generate command
`feedgap data generate` SHALL write the feed, the images and the answer key into an output directory,
`data/generated/` by default, with the seed and product count as options. It SHALL print where each
file was written and make no network connection.

#### Scenario: Default run
- **WHEN** `feedgap data generate` runs with no options
- **THEN** `data/generated/` contains the feed, the answer key and one image per product, and the
  command exits 0

### Requirement: Listing text describes products in words
A product's description SHALL include one descriptive sentence for each field whose true value lies in
the bottom or top third of its pack's range and that has a phrase for that band. The sentence SHALL be
chosen the same way for the same product every time, and SHALL contain no digits.

#### Scenario: Quiet dishwasher
- **WHEN** a dishwasher's true noise is in the bottom third of the pack's noise range
- **THEN** its description has one of the dishwasher sentences for low noise

#### Scenario: Middle value
- **WHEN** a dishwasher's true noise is in the middle third of the range
- **THEN** its description has no noise sentence

### Requirement: Planted fields get no descriptive sentence
A field with a planted problem SHALL have no descriptive sentence, so the description gives no hint of
a value the feed hides.

#### Scenario: Hidden noise
- **WHEN** a quiet dishwasher has a planted problem on noise
- **THEN** its description has no noise sentence
