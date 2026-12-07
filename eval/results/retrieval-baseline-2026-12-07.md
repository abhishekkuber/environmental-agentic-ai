# retrieval-baseline-2026-12-07 (`rules-dev`, k = 5)

Exercise content: fictional data.

| Mode | Filter | recall@5 | precision@5 | hit@5 | MRR | superseded | traps |
|---|---|---|---|---|---|---|---|
| keyword | no | 0.910 | 0.203 | 0.927 | 0.773 | 0.607 | 0.960 |
| keyword | yes | 0.930 | 0.208 | 0.940 | 0.842 | 0.000 | 0.000 |
| vector | no | 0.933 | 0.208 | 0.947 | 0.778 | 0.473 | 0.960 |
| vector | yes | 0.960 | 0.215 | 0.967 | 0.851 | 0.000 | 0.000 |
| hybrid | no | 0.937 | 0.209 | 0.947 | 0.785 | 0.547 | 0.960 |
| hybrid | yes | 0.953 | 0.213 | 0.960 | 0.872 | 0.000 | 0.000 |
| hybrid+semantic | no | 0.937 | 0.208 | 0.953 | 0.845 | 0.707 | 1.000 |
| hybrid+semantic | yes | 0.957 | 0.212 | 0.973 | 0.905 | 0.000 | 0.000 |

## Targets (production mode: hybrid + semantic, filtered)

- PASS: recall@5 >= 0.90 (FR-1.8)
- PASS: no superseded version with the filter on (FR-1.7)

## Misses in production mode

- RQ-034: missing RD-01-v2-Art6; got RD-06-v1-Art1, RD-06-v1-Art2, RD-02-v1-Art2, RD-01-v2-Art5, RD-01-v2-Art2
- RQ-046: missing RD-02-v1-Art5; got RD-01-v2-Art7, RD-01-v2-Art5, RD-02-v1-Art1, RD-01-v2-Art3, RD-07-v1-Art1
- RQ-050: missing RD-07-v1-Art5; got RD-02-v1-Art3, RD-02-v1-Art2, RD-02-v1-Art5, RD-07-v1-Art2, RD-01-v2-Art5
- RQ-092: missing RD-05-v1-Art2; got RD-01-v2-Art9, RD-07-v1-Art2, RD-05-v1-Art3, RD-05-v1-Art4, RD-05-v1-Art1
- RQ-094: missing RD-05-v1-Art2; got RD-01-v2-Art9, RD-05-v1-Art4, RD-04-v1-Art3, RD-07-v1-Art2, RD-05-v1-Art5
- RQ-095: missing RD-01-v2-Art6; got RD-06-v1-Art5, RD-06-v1-Art2, RD-04-v1-Art7, RD-04-v1-Art6, RD-01-v2-Art2
- RQ-103: missing RD-01-v1-Art6; got RD-06-v1-Art2, RD-04-v1-Art4, RD-01-v1-Art2, RD-06-v1-Art5, RD-04-v1-Art3
- RQ-104: missing RD-01-v2-Art6; got RD-06-v1-Art2, RD-06-v1-Art1, RD-06-v1-Art4, RD-06-v1-Art5, RD-01-v2-Art2
- RQ-110: missing RD-07-v1-Art5; got RD-07-v1-Art2, RD-04-v1-Art5, RD-04-v1-Art4, RD-06-v1-Art4, RD-06-v1-Art2

## Top-1 reranker score (for an abstention threshold later; FR-1.10 is measured on answers)

- answerable: {'n': 150, 'min': 1.6037, 'p10': 2.1165, 'median': 2.7912, 'p90': 3.3796, 'max': 3.7241}
- unanswerable: {'n': 30, 'min': 1.2152, 'p10': 1.5364, 'median': 1.7512, 'p90': 2.0483, 'max': 2.28}
