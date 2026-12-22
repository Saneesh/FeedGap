# hybrid-search Specification

## Purpose

Combines keyword and embedding rankings into one list, so a product found by either kind of search
can reach the top, and says which methods produced a ranking.

## Requirements

### Requirement: Reciprocal rank fusion
With embeddings on, text search SHALL combine the keyword and embedding rankings by reciprocal rank
fusion: each product scores the sum, over the rankings it appears in, of 1 / (60 + its rank), and
products are ordered by score, highest first, with ties broken by product ID.

#### Scenario: Product found by both methods
- **WHEN** product A is 1st by keyword and 3rd by embeddings, and product B is 2nd by keyword and 1st
  by embeddings
- **THEN** A scores 1/61 + 1/63, B scores 1/62 + 1/61, and B is ranked above A

#### Scenario: Product found by one method only
- **WHEN** a product is 1st by embeddings and matches no keyword
- **THEN** it scores 1/61 and is still in the combined ranking

### Requirement: Keyword only when embeddings are off
With embeddings off, text search SHALL use the keyword ranking unchanged, before any reranking.

#### Scenario: Embeddings off
- **WHEN** text search runs with embeddings and the reranker off
- **THEN** its ranking equals the keyword ranking

### Requirement: A ranking names its method
Every text search result SHALL state its method: `keyword` when embeddings are off, and `hybrid` when
keyword and embedding rankings were fused, followed by `+rerank` when the reranker rescored it.

#### Scenario: Hybrid result
- **WHEN** text search runs with embeddings on and the reranker off
- **THEN** the result's method is `hybrid`
