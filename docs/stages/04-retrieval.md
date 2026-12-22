# Stage 4: Retrieval

Git tag: `stage-04`. OpenSpec change: `stage-04-retrieval`.

## What this stage adds

- **A product index:** each run's feed goes into an in-memory SQLite database. `search_products`
  becomes an SQL query over values already converted to each pack's unit, and gives exactly the
  results of stage 2's Python loop.
- **Keyword search:** an FTS5 table over each listing's title, bullet points and description, ranked
  by BM25.
- **Optional embeddings:** with `FEEDGAP_EMBEDDINGS=on`, listings and queries are embedded locally
  by fastembed (`BAAI/bge-small-en-v1.5`). The keyword and embedding rankings are then fused by RRF
  (reciprocal rank fusion) into one hybrid ranking.
- **Optional reranking:** with `FEEDGAP_RERANKER=on`, a cross-encoder
  (`Xenova/ms-marco-MiniLM-L-6-v2`) rescores the top 20 of either ranking.
- **A fifth shopper tool, `search_text`:** it searches listing text, never structured attributes.
  Prompt `shopper/v2` tells the shopper when to use it and is the new default. `feedgap shop
  --prompt shopper/v1` still runs the old prompt, with the same five tools.
- **Richer listing text:** the generator adds a sentence such as "runs quietly" for a value in the
  bottom or top third of the pack's range. It adds none for a planted field, and no phrase has a
  digit.
- **Retrieval evals:** 30 queries with relevance from the answer key, recall@k, nDCG@k and MRR per
  method, and recall on hidden facts by problem kind. `feedgap retrieval` prints them all.

## Why the problem needs each kind of search

FeedGap's claim is that an AI shopper misses products because the feed hides facts it needs. Stage 2
showed that with filters alone. A real AI shopper has more than filters, though, so the claim
holds only if text search fails too, or this stage measures how much it recovers:

| Search | What it can see | What it can't |
|---|---|---|
| SQL filters | Structured values the gap scan accepts | Anything stated only in text or images, or in a wrong unit |
| Keyword (BM25) | Words in the listing text | Meaning: "whisper-quiet" doesn't match "silent", and numbers rarely match (see below) |
| Embeddings | Meaning close to the query's | Exact values: "44 cm" and "60 cm" have close vectors |
| Reranker | A finer reading of query and listing together | Anything outside the top 20 it is given |

None of them reads an image, so `missing_image` stays hidden until stage 8, and nothing can find a
`missing_nowhere` fact.

## How this maps to a production pipeline

| FeedGap now | Production stand-in |
|---|---|
| SQLite `attribute_values` and SQL filters | Structured filters in Elasticsearch, OpenSearch or Postgres |
| SQLite FTS5 with BM25 | Elasticsearch or OpenSearch BM25 |
| In-memory vectors with fastembed | A vector index (pgvector, Qdrant, OpenSearch k-NN) and an embedding service |
| RRF in Python | The hybrid query (RRF) built into OpenSearch, Elasticsearch or Azure AI Search |
| fastembed cross-encoder on the top 20 | A reranking service (Cohere Rerank, a hosted cross-encoder, Vertex AI ranking) |
| `feedgap retrieval` with the answer key | An offline retrieval eval on a labelled query set, run before ranking changes ship |

```mermaid
flowchart LR
    FEED[Feed JSONL] --> VIEW[FeedView.of]
    VIEW --> IDX[(In-memory SQLite)]
    IDX --> ATTR[attribute_values<br/>pack units, NULL if rejected]
    IDX --> FTS[listing_text<br/>FTS5 + BM25]
    VIEW -. FEEDGAP_EMBEDDINGS=on .-> EMB[fastembed vectors]
    ATTR --> SP[search_products]
    FTS --> KW[keyword ranking]
    EMB --> VEC[embedding ranking]
    KW --> RRF[RRF k=60]
    VEC --> RRF
    KW -. embeddings off .-> RR{FEEDGAP_RERANKER}
    RRF --> RR
    RR -- on --> CE[cross-encoder<br/>top 20]
    RR -- off --> ST[search_text]
    CE --> ST
    SP --> EVAL[feedgap retrieval]
    ST --> EVAL
    KEY[Answer key] --> EVAL
```

## The SQL filters keep the stage 2 rule

Stage 2's rule: a filter sees only a value the gap scan would accept. The index enforces it through
the data. Each pack field is stored once, converted to the pack's unit, and a rejected value
(empty, an unusable unit, implausible) is stored as NULL. In SQL a comparison with NULL is never
true, so a rejected value can't meet a filter.

An equivalence test applies every mission's requirements, and a grid of single filters on every pack
field and operator, to the default catalog. It checks that the SQL search returns exactly what the
stage 2 loop returned. Every value goes in through a `?` placeholder; only fixed comparison strings
are ever written into the SQL.

## How FTS5 reads a listing, and why numbers don't match

The tokenizer is `porter unicode61`. `unicode61` splits text on anything that isn't a letter or a
digit and ignores case; `porter` cuts each word to its stem, so `settings` matches `setting`. A run
of letters and digits stays one word. Here is what FTS5 stores for one sample listing:

```
Compact: W450×D600mm, 45 cm wide, 44.5cm, 9 place settings, quietest
→ compact, w450, d600mm, 45, cm, wide, 44, 5cm, 9, place, set, quietest
```

So a customer's "45 cm" matches the word `45` anywhere, but not `w450`, not `450 mm`, and not
`44.5cm`, which became `44` and `5cm`. Keyword search finds the words around a value, not the value.

A query is never passed to FTS5 as written: FTS5 has its own query language, in which a stray quote
is an error and `AND` is an operator. FeedGap keeps only the words (`\w+`), quotes each, and joins
them with OR, so a listing that lacks one word can still rank.

## Embeddings, RRF and the reranker

- **An embedding** turns a text into a vector, 384 numbers for `bge-small`, placed so that texts
  with similar meaning point in similar directions. Each listing is embedded once per run, and each
  query when it's searched. Products are ranked by cosine similarity, the cosine of the angle between
  the two vectors.
- **RRF** combines rankings, not scores, because BM25 scores and cosines aren't on the same scale.
  A product at rank r in a ranking gets 1 / (60 + r), summed over the rankings it appears in. A
  product found by only one method still ranks, and k = 60 keeps one first place from outweighing
  steady places in both.
- **A cross-encoder reranker** reads the query and one listing together and scores the pair. An
  embedding model reads each text alone, so a cross-encoder can weigh how the words relate. It costs
  one model pass per pair, so it rescores only the top 20 of a cheaper ranking.

## The standard data and RAG pipeline, step by step

A common reference design has a **data pipeline** (raw sources → extract and clean → chunking →
embedding model → vector database) and a **RAG pipeline** (user question → query rewrite → hybrid
retrieval → reranking → deduplication → context assembly → LLM generation). FeedGap follows it as
**agentic retrieval**: the search steps are tools the shopper calls as often as it needs, not one
fixed pass.

| Step | FeedGap | Why |
|---|---|---|
| Raw sources | The merchant feed (JSONL) and spec images; ABO later | A feed is the data an AI shopper gets |
| Extract and clean | Feed import, unit conversion, gap scan (stage 1) | It already exists |
| Chunking | **None**: one product listing is one document | Listings are about 100 words; splitting one would separate a product's facts |
| Embedding model | fastembed `bge-small`, optional | Small, local, no PyTorch |
| Vector database | **In-memory vectors** | 60 products; production would use pgvector or Qdrant |
| User question | The mission request | |
| Query rewrite | **Done by the agent**: the model turns the request into filters and search words | A separate rewrite step would duplicate the shopper's own job |
| Hybrid retrieval | BM25 and embeddings, fused by RRF | |
| Reranking | Cross-encoder on the top 20, optional | |
| Deduplication | RRF merges rankings by product ID, so each product appears once | One document per product |
| Context assembly | **Done by the agent**: it reads the listings it chooses with `get_product` | The agent decides what to read |
| LLM generation | `submit_pick`, a validated structured answer | Stage 2 |

```mermaid
flowchart LR
    ASK[Mission request] --> AGENT[Shopper LLM]
    AGENT -- writes filters --> SP[search_products<br/>SQL]
    AGENT -- writes words --> ST[search_text<br/>BM25 + embeddings, RRF, rerank]
    SP --> AGENT
    ST --> AGENT
    AGENT -- reads listings --> GP[get_product]
    GP --> AGENT
    AGENT --> PICK[submit_pick<br/>structured answer]
```

Chunking and a vector database are left out because neither changes the result at this size. A
chunk smaller than a listing would split a product's facts, and 60 vectors fit in a Python dict.

## Relevance comes from the answer key

The query file `src/feedgap/retrieval/data/queries.json` has 30 queries: the six missions, with
their request as the text, and 8 more per category in customer words. Each has structured
requirements in the same form as a mission's.

- A field's **true value** is the answer key's when the key lists a problem for that product and
  field, and the feed's otherwise.
- A product is **relevant** when it's in the query's category and its true values meet every
  requirement, checked with the same rule as a filter. So a dishwasher whose feed leaves the width
  empty, but which is truly 44 cm wide, is relevant to "at most 45 cm". Relevance is yes or no.
- A relevant product has a **hidden fact** when the key lists a problem on a field the query requires
  and the feed's value for that field isn't the true one. A conflict where the feed is right, and only
  the listing text is wrong, hides nothing from a filter. The first run counted 9 such conflicts as
  successes for `filters`, so they were taken out.

**The queries were written before any retrieval result was seen,** and are frozen in the file. That
stops them from being tuned to the generator's sentences. Two fridge queries were loosened before
any search was run, because no fridge in the default catalog is truly that small: height from ≤ 90
to ≤ 100 cm, and width from ≤ 55 to ≤ 58 cm. Only relevance counts from the answer key were looked
at.

## Results

`feedgap retrieval` on the default catalog (seed 7, 60 products, 20 per category), k = 10, with
embeddings and the reranker on. With either off, the rows they don't need are identical to these.

```
Method             recall@10   nDCG@10       MRR
filters                0.866     0.902     0.967
keyword                0.646     0.573     0.702
embeddings             0.636     0.533     0.661
hybrid                 0.706     0.587     0.659
keyword+rerank         0.706     0.621     0.742
embeddings+rerank      0.706     0.621     0.742
hybrid+rerank          0.706     0.621     0.742
```

Recall on hidden facts: of the 141 relevant (query, product) pairs, 19 have a hidden required fact.
Each cell gives the share found in the top 10, then found / total:

```
Method                         all    missing_text   missing_image missing_nowhere      wrong_unit        conflict
filters                0.00 (0/19)      0.00 (0/5)      0.00 (0/4)      0.00 (0/7)      0.00 (0/3)               -
keyword                0.21 (4/19)      0.20 (1/5)      0.50 (2/4)      0.14 (1/7)      0.00 (0/3)               -
embeddings             0.32 (6/19)      0.60 (3/5)      0.50 (2/4)      0.00 (0/7)      0.33 (1/3)               -
hybrid                 0.26 (5/19)      0.40 (2/5)      0.50 (2/4)      0.00 (0/7)      0.33 (1/3)               -
keyword+rerank         0.16 (3/19)      0.20 (1/5)      0.25 (1/4)      0.00 (0/7)      0.33 (1/3)               -
embeddings+rerank      0.16 (3/19)      0.20 (1/5)      0.25 (1/4)      0.00 (0/7)      0.33 (1/3)               -
hybrid+rerank          0.16 (3/19)      0.20 (1/5)      0.25 (1/4)      0.00 (0/7)      0.33 (1/3)               -
```

What they say:

- **Filters are the best search for the products the feed describes correctly, and blind to every
  hidden fact.** They score 0 of 19, by FeedGap's own rule. Their MRR and nDCG reflect ID order: a
  filter doesn't rank, so the first match is the lowest ID.
- **Text search recovers a few hidden facts, and the numbers are small.** Embeddings find 3 of the 5
  `missing_text` products and keyword finds 1. With 5 products, that's a hint, not a result.
- **"Found" isn't "confirmed".** Keyword and embeddings "find" 2 of the 4 `missing_image` products,
  and keyword "finds" a `missing_nowhere` one. No listing text states those facts, so these products
  ranked on the query's other words. A shopper that reads them still can't confirm the requirement,
  and stage 5 measures what it then does.
- **Hybrid has the best recall of the text methods** (0.706), but a lower MRR than keyword, and lower
  hidden-fact recall than embeddings alone.
- **Reranking improved the ordering** (nDCG 0.587 → 0.621, MRR 0.659 → 0.742 over hybrid) **and
  lowered hidden-fact recall** (0.26 → 0.16). It pushes a listing that clearly states what the query
  asks above one that doesn't, which is exactly how a hidden fact sinks.
- **All three `+rerank` rows are identical, and that's a property of this catalog.** Each category
  has 20 products, and keyword search matches 19 or 20 of them for every query, because words like
  "dishwasher" are in every listing. So the reranker always rescores the whole category, and
  the first stage no longer matters. With a larger catalog, the top 20 would differ by method.

### Prompt v1 against v2

Prompt `shopper/v2` changed, so an eval run is proposed: the six missions under `shopper/v1` and
`shopper/v2` on the default Groq model, at most 2 × 6 runs × 8 model calls of at most 1024 output
tokens each. Compare them with `feedgap runs --by prompt --by outcome`. **Not run yet:** it runs only
when asked, and its result will be recorded here.

## Try it

No chat model is called, and with both settings off nothing is downloaded:

```bash
git checkout stage-04
uv sync
uv run feedgap data generate
uv run feedgap retrieval
uv run feedgap retrieval --k 5
uv run pytest tests/retrieval -v
```

With the local models (a one-time download of about 67 MB and 80 MB into `data/models/`):

```bash
uv sync --extra embeddings
FEEDGAP_EMBEDDINGS=on uv run feedgap retrieval
FEEDGAP_EMBEDDINGS=on FEEDGAP_RERANKER=on uv run feedgap retrieval
```

The shopper with text search (calls the persona model, at most 8 calls):

```bash
uv run feedgap shop slim-quiet-dishwasher
uv run feedgap shop slim-quiet-dishwasher --prompt shopper/v1
uv run feedgap runs --by prompt
```

## Left out on purpose

- **Chunking and a vector database:** one listing is one document, and 60 vectors fit in memory.
- **Reading images:** `missing_image` facts stay hidden until stage 8's vision model.
- **Changing `search_products` to see text:** its rule is FeedGap's measuring stick; `search_text` is
  a separate tool.
- **Graded relevance and hand labels:** requirements pass or fail, and the answer key already holds
  the truth.
- **Tuning RRF's k, the reranker's top 20 or the query words** to improve the numbers. They are
  reported as they came out.
- **The v1 against v2 eval run:** proposed above, run only when asked.

## Exercise

Change RRF's `K` in `src/feedgap/retrieval/fusion.py` from 60 to 1, then run
`FEEDGAP_EMBEDDINGS=on uv run feedgap retrieval` again and compare the `hybrid` row. A small k lets
one first place decide the fusion, and a large k averages the two rankings. Which way does hybrid's
MRR move, and why? Then set `TOP` in `src/feedgap/retrieval/rerank.py` to 5. Do the three `+rerank`
rows stop being identical?
