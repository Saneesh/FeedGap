# shopper-tools Specification

## Purpose

Defines what an AI shopper can do with a merchant's feed: which fields it can filter on, how a search
treats missing or unusable values, and what a product's listing shows. These rules decide whether a
hidden fact costs a product its place in the results.

## Requirements

### Requirement: List filterable fields
The `list_fields` tool SHALL return, for a category, each required field with its unit, kind and
plausible range. An unknown category SHALL return an error result naming the known categories.

#### Scenario: Dishwasher fields
- **WHEN** the shopper lists the fields of `dishwasher`
- **THEN** the result includes `width` in `cm` with its plausible range

### Requirement: Search by structured attributes
The `search_products` tool SHALL return the products of a category whose attributes meet every filter.
A filter names a field, an operator (`max`, `min` or `equals`), a value and a unit, and the comparison
is made in the pack's unit. Results are sorted by product ID and capped at a limit, and the result says
how many products matched.

#### Scenario: Maximum width
- **WHEN** the shopper searches dishwashers with width at most 45 cm
- **THEN** every result's width is at most 45 cm, and every dishwasher whose width is at most 45 cm
  is counted

#### Scenario: Filter in another unit
- **WHEN** the shopper filters width at most 450 mm
- **THEN** the results equal those for width at most 45 cm

### Requirement: Search can't see what the feed leaves out
A product whose filtered attribute is empty, has an unusable unit, or is implausible SHALL NOT match
that filter, even when its description states a value that would match. The search result SHALL NOT
say that any product was left out.

#### Scenario: Width only in the description
- **WHEN** a dishwasher has an empty width attribute and its description says `W450×D600mm`
- **THEN** a search for width at most 45 cm does not return it

### Requirement: Invalid filters are explained
A filter on a field the category doesn't have, with an unknown operator, or with a unit of the wrong
kind SHALL produce an error result naming the problem, so the shopper can correct it.

#### Scenario: Unit of the wrong kind
- **WHEN** the shopper filters dishwasher width at most 45 kg
- **THEN** the result is an error naming the unit and the field

### Requirement: Read one product's listing
The `get_product` tool SHALL return a product's ID, category, title, bullet points, description and
attributes with units. It SHALL NOT return image contents; it SHALL say how many images the listing
has. An unknown product ID SHALL return an error result.

#### Scenario: Product with an image
- **WHEN** the shopper reads a product that has one spec image
- **THEN** the result has its title, bullet points, description and attributes, and says it has 1 image
  that can't be viewed

### Requirement: Tool results are text for the model
Every tool result, including errors, SHALL be returned to the model as text, so a bad call never stops
the run.

#### Scenario: Error does not stop the run
- **WHEN** the shopper calls `get_product` with an unknown ID
- **THEN** the run continues and the model receives the error text

### Requirement: Search by listing text
The `search_text` tool SHALL take a query, an optional category and a limit from 1 to 25 (default 10),
and SHALL return products ranked by how well their listing text matches the query, each with its ID,
category and title, plus the method that ranked them. It SHALL NOT filter on structured attributes.

#### Scenario: Words from the request
- **WHEN** the shopper searches text `quiet slim` in `dishwasher` with limit 5
- **THEN** the result has at most 5 dishwashers, best match first, each with ID and title, and the
  method `keyword` when embeddings and the reranker are off

#### Scenario: Product with an empty attribute
- **WHEN** a dishwasher's width attribute is empty and its description contains the query's words
- **THEN** `search_text` can return it, while `search_products` with a width filter still does not

### Requirement: Invalid text searches are explained
A text search with no words, an unknown category, or a limit outside 1 to 25 SHALL produce an error
result naming the problem, so the shopper can correct it.

#### Scenario: Unknown category
- **WHEN** the shopper searches text `quiet` in `toaster`
- **THEN** the result is an error naming `toaster` and the known categories

### Requirement: Text search says nothing matched
A text search in which no product matches SHALL return an empty list of products and its method, not
an error.

#### Scenario: No match
- **WHEN** the shopper searches text `xylophone` in `dishwasher` with embeddings and the reranker off
- **THEN** the result has no products and the method `keyword`
