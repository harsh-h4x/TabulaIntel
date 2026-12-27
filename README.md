# TabulaIntel

**Document evidence, separate observations from decisions, create a defensible brief.**

Offline case workbench for threat-intelligence training and authorized analyst review.
This prototype is intentionally local only: no scraping, external feeds, scanning,
or target discovery. It accepts a documented custom JSON format—not STIX—and stores
cases and evidence in SQLite. The included inputs are fictional.

## Quick start

Python 3.10+, no runtime dependencies.

```sh
python -m pip install .
tabulaintel --db demo.db ingest examples/case.json
tabulaintel --db demo.db export LAB-001
tabulaintel --db demo.db export LAB-001 --format html > dashboard.html
```

Open dashboard.html locally in a browser. Copy an evidence digest from the JSON or
dashboard to submit an explicit human review:

```sh
tabulaintel --db demo.db review LAB-001 <digest> accepted --reviewer "Demo Analyst" --rationale "Corroborated by synthetic ticket"
tabulaintel --db demo.db export LAB-001 --format brief > brief.txt
```

Repeat the ingest to demonstrate deduplication; the same records are not inserted twice.
Only accepted evidence enters the narrative brief, while the JSON and dashboard retain
all observations and review rationales. No external communication or operation is performed.

## Architecture / data contract

```
Authorized JSON -> bounded validation -> content digest -> SQLite evidence register
                                               |                  |
                                    canonical record          explicit review
                                                                  |
                                              chronological JSON / HTML / text brief
```

Input: top-level case_id, title, records. Each record contains timestamp (ISO with
timezone), source, source_grade (verified/corroborated/unverified), confidence
(integer 0–100 assigned by analyst), subject and observation. Times normalize to UTC.
Stable digests are SHA-256 of compact sorted-key JSON of normalized fields; identical
records within a case deduplicate. Digest does not authenticate the source. Source
grade is an analyst-supplied label not computed from external evidence. Files up to
2 MiB and 1000 records; field lengths are bounded, duplicate JSON keys rejected.
No hidden network calls. HTML escapes input. SQLite statements are parameterized.

## Recruiter demo / limits

- Load fictional case and rerun import; show duplicate detection.
- Inspect source/time and confidence; explain why unverified evidence stays pending.
- Review one evidence item; export a brief and explain why pending items are excluded.
- Demonstrate repeatable tests: `python -m unittest discover -s tests -v`.

Prototype does not provide enterprise authentication, tenant isolation, encryption,
immutable audit logs, live source validation, STIX interoperability, or regulated
case-management compliance. Reviewer names are local annotations, not identity attestation.
Store authorized input and outputs using organizational data handling procedures.

CV: "Built a local Python/SQLite intelligence-evidence review prototype with bounded
JSON validation, deduplication, chronological evidence tracking, human review decisions,
and portable HTML and intelligence-brief exports; demonstrated with synthetic fixtures."
