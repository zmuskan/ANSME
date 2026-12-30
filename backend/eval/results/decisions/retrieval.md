# Passage retrieval for unverified requirements

36 labelled queries over 26 synthetic pages (372 passages), plus 6 queries with no answer. Assistant-labelled, one relevant passage type per query.

| Method | P@1 | Recall@3 | MRR | nDCG@5 | ms per query |
|---|---|---|---|---|---|
| BM25 | 0.56 | 0.56 | 0.56 | 0.56 | 0.1 |
| BM25 + trigrams (used) | 0.75 | 0.81 | 0.78 | 0.80 | 0.1 |
| bge-small-en-v1.5 | 0.89 | 0.92 | 0.92 | 0.93 | 85.9 |
| BM25 + trigrams + bge (rank fusion) | 0.81 | 0.92 | 0.88 | 0.91 | 88.7 |

With the display threshold (1.0), a passage is shown for 22 of 42 queries and is the right one 21 times. It is shown for 0 of 6 queries with no answer.
