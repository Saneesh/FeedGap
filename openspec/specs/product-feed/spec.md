# product-feed Specification

## Purpose

Gives every stage one internal product format and a way to move products in and out of JSON Lines
feed files, so a merchant's feed can be read, scanned, corrected and exported again.

## Requirements

### Requirement: Internal product format
Each product SHALL have a merchant ID, a product ID unique within the feed, a category, a title, a
description, a list of bullet points, a list of image references, and structured attributes. Each
attribute holds a value and a unit, either of which may be empty. Products SHALL NOT be changed in
place; an update produces a new product.

#### Scenario: Empty attribute
- **WHEN** a product's `width` attribute has no value
- **THEN** the product is still valid, and `width` reads as empty

#### Scenario: Update returns a new product
- **WHEN** a product's attribute is updated
- **THEN** a new product with the new value is returned and the original is unchanged

### Requirement: Export to JSON Lines
Exporting SHALL write one JSON object per product, one per line, in a fixed order of products and keys,
encoded as UTF-8.

#### Scenario: Same catalog, same file
- **WHEN** the same products are exported twice
- **THEN** the two files are byte-identical

### Requirement: Import from JSON Lines
Importing SHALL read a JSON Lines feed into the internal format and SHALL report every invalid line
with its line number and the reason, without stopping at the first one. Blank lines are ignored.

#### Scenario: Round trip
- **WHEN** a catalog is exported and the file is imported
- **THEN** the imported products equal the originals

#### Scenario: Bad lines reported together
- **WHEN** line 3 is not valid JSON and line 7 has no title
- **THEN** import fails with one error naming line 3 and line 7 and the reason for each

#### Scenario: Duplicate product ID
- **WHEN** two lines have the same product ID
- **THEN** import fails, naming the ID and both line numbers

#### Scenario: Unknown category
- **WHEN** a line's category has no category pack
- **THEN** import fails, naming the line and the category
