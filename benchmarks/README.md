# Authenticated evidence workflow benchmark

Measured on the v0.4.1 service source at commit `9e8ec125aa1748742975f736121dc98785f10928`. Run from the repository root with Python 3.10+:

```sh
PYTHONPATH=src python benchmarks/service_benchmark.py --count 100 --repeats 5
PYTHONPATH=src python -m unittest discover -s tests -p test_service_benchmark.py
```

This result was generated in a local Linux execution environment, Python 3.12.16, SQLite 3.55.0, Linux 6.18.64 x86_64/glibc 2.41. Python reported 9 logical CPUs; actual CPU model, allocation and storage performance were unavailable. One sequential worker was used. Five trials each start with a fresh temporary disk-backed database and 100 fictional observations (500 distinct observations across trials); account provisioning and application initialization occur outside the timer. The timed WSGI requests include JSON decoding/encoding, connection creation, migrations/checks, authentication, DB operations and response decoding, but do not include HTTP sockets, concurrent users, browser rendering, WAN transport or provider calls. No warmup is discarded. Median and nearest-rank p95 summarize elapsed time; with five samples p95 equals the observed maximum.

| Operation | Samples | Median (ms) | p95 (ms) |
|---|---:|---:|---:|
| Login | 5 | 86.876 | 98.917 |
| Import 100 observations | 5 | 3.028 | 3.147 |
| Re-import 100 duplicates | 5 | 2.299 | 2.464 |
| Timeline (100) | 5 | 1.511 | 1.690 |
| Review one observation | 500 | 0.290 | 0.426 |
| Export 100 reviewed events | 5 | 1.571 | 2.191 |
| Logout | 5 | 0.293 | 0.321 |

Aggregate ingestion rate: **33,261.30 observations/s** over the five timed ingest requests. Aggregate review rate: **3,063.24 observations/s** over 500 timed review requests. Neither rate represents overall pipeline throughput, human reviewing speed or deployed capacity.

The script checks every import count, duplicate suppression, timeline size, reviewer identity, event count and event uniqueness. The fixture contains no live indicators or adversary infrastructure. The script is bounded to 500 observations and 10 trials; the existing report size bound remains in effect. Real measurements are stored in [local-results.json](local-results.json). Re-running produces host-specific results. Concurrent request limits, database growth, PostgreSQL throughput, and remote deployment latency remain unmeasured. The smoke test intentionally makes no machine-specific timing assertion.
