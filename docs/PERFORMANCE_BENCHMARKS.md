# Performance validation

The Phase 09 benchmark uses synthetic listings and the existing PostgreSQL canonical vacancy service. It runs locally in the disposable Cloud environment. It does not represent live provider throughput or Contabo performance.

The requested integrated two-hour soak and measurements of all scheduling, rendering, browser and notification stages remain open.

| Synthetic ingest measurement | Result |
| --- | ---: |
| Input listings | 1,000 |
| Canonical vacancies | 500 |
| Cross-source consolidations | 500 |
| Listings missing details | 250 |
| Wall time | 28.28 s |
| Throughput | 35.4 listings/s |
| Median per listing | 22.4 ms |
| 95th percentile per listing | 66.5 ms |

The benchmark rolled back its transaction and made no provider calls.
