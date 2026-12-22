# product-index Specification

## Purpose

Holds one merchant's feed in a searchable index for the length of a run: structured attributes in each
category pack's unit for filtering, and listing text for keyword search.

## Requirements

### Requirement: Index stores attributes in pack units
The index SHALL hold each product's structured attributes converted to its category pack's unit. An
attribute that is empty, has an unusable unit or that the gap scan rejects SHALL be stored as empty,
so it never meets a filter.

#### Scenario: Value in another unit
- **WHEN** a dishwasher's width is `450 mm` and the pack's width unit is `cm`
- **THEN** the index holds its width as 45 cm

#### Scenario: Implausible value
- **WHEN** a dishwasher's width is `4.5 cm`, below the pack's plausible range
- **THEN** the index holds its width as empty

### Requirement: Filtering gives the same results as before
Filtering on the index SHALL return exactly the products the stage 2 search returned for the same
category and filters, in the same order.

#### Scenario: Mission requirements on the generated catalog
- **WHEN** each mission's requirements are applied as filters to the catalog generated with the default
  seed
- **THEN** the index returns the same product IDs, in the same order, as the stage 2 search

### Requirement: Keyword search over listing text
The index SHALL rank the products whose title, bullet points or description contain any word of a
query, best match first by BM25, with ties broken by product ID. Matching SHALL ignore case and word
endings such as plurals.

#### Scenario: Word in the description only
- **WHEN** a dishwasher's description, and no other listing, contains the word `quiet`, and the query
  is `quiet dishwasher`
- **THEN** that dishwasher is ranked first

#### Scenario: Plural matches singular
- **WHEN** a listing contains `settings` and the query is `setting`
- **THEN** that listing is in the results

### Requirement: Keyword search accepts any text
A query SHALL be split into words, and punctuation or search-syntax characters in it SHALL NOT cause
an error. A query with no words SHALL be rejected, with a message saying it has no words to search
for.

#### Scenario: Quotes and operators in the query
- **WHEN** the query is `"slim" AND (45cm)*`
- **THEN** the search runs on the words `slim`, `and` and `45cm` and returns ranked results without
  an error

#### Scenario: No words
- **WHEN** the query is `?!`
- **THEN** the search is rejected, saying the query has no words

### Requirement: Search within a category
Keyword search SHALL return only products of the given category when a category is given, and
products of every category otherwise.

#### Scenario: Category given
- **WHEN** the query `quiet` is searched in `refrigerator`
- **THEN** every result is a refrigerator
