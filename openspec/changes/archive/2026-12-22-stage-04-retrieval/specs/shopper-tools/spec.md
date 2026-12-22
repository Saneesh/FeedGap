# Spec Delta

## ADDED Requirements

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
