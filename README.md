# ARGUS Intelligence (TabulaIntel)

A threat-intelligence case workbench with a persistent evidence register, authenticated analyst review and exportable timelines, briefs and reviewed events. Administrator, analyst and viewer roles control writes. SQLite is the local storage path; PostgreSQL is available for configured hosting. The authenticated workspace can retrieve and summarize an official CISA KEV catalog snapshot: total records, age buckets and ransomware-use counts, alongside the existing publisher-repository freshness check. Individual source entries are not stored or exposed.

[Static browser walkthrough](https://harsh-h4x.github.io/demos/argus/)

[Architecture diagram](docs/ARCHITECTURE.md) · [Local benchmark and reproducibility](benchmarks/README.md)

No public backend deployment is verified. Input uses a custom schema for supplied, authorized sanitized observations; no target discovery, active scanning, individual catalog-entry enrichment or STIX/TAXII integration.

## Release verification and deployment acceptance

**Verified source baseline (27 December 2026):** [39a47c8c](https://github.com/harsh-h4x/TabulaIntel/commit/39a47c8c043dd08bfe82cca1b1691540314369c3) · [CI run 52124501276](https://github.com/harsh-h4x/TabulaIntel/actions/runs/52124501276). 7/7 jobs passed: four Python OS/version jobs, browser model, rendered Chromium and PostgreSQL service integration.

**Hosted acceptance gate:** Select an owner-authorized host with PostgreSQL verified TLS and privately configured owner bootstrap. The existing static demo is not the authenticated service. Verify sign-in and role separation, synthetic evidence ingestion/deduplication, independent review and export, persistence after reload, and the aggregate catalog freshness display. Public deployment and owner configuration remain unverified.

Source verification, static demonstration and a deployed authenticated backend are different milestones. The successful CI used ephemeral test infrastructure, not a production tenant.

## Authenticated ARGUS service (v0.4.0)

[Verified v0.4.1 CI](https://github.com/harsh-h4x/TabulaIntel/actions/runs/52102558021): seven jobs passed, including PostgreSQL integration and service access checks.

The authenticated ARGUS service is a durable, single-workspace case workbench. The static demo and CLI are separately described below. Named local accounts have administrator, analyst
or viewer permissions; only administrators/analysts may ingest or review.
Review identity comes from the authenticated session, not client input. Passwords
are PBKDF2-SHA256 salted verifiers; session tokens are generated randomly,
stored as hashes, expire after eight hours and can be revoked by signing out.
SQLite stores records, review history, credentials and sessions. Starting the
service adds versioned authentication tables without rewriting existing ARGUS
observations. Browser tokens are held in memory, not localStorage.

### Start the service locally

```sh
python -m pip install .
argus-service --db workspace.sqlite create-user analyst --role analyst
argus-service --db workspace.sqlite create-user viewer --role viewer
argus-service --db workspace.sqlite serve
```

The account creation commands securely prompt for distinct passwords (12+
characters); no default credentials or environment-embedded passwords are provided.
Open http://127.0.0.1:8080 and sign in. Import the supplied fictional
`examples/argus-report.json` through the UI, load `TRAINING-01`, save a review
and download the reviewed events. A viewer can inspect/export but cannot ingest
or review; reopening the service preserves cases, sessions and reviews.

### API and deployment

The localhost API exposes `/health`, `/api/login`, `/api/logout`,
`/api/campaigns`, `/api/ingest`, `/api/review`, `/api/timeline`,
`/api/events` and `/api/brief`. It also exposes `GET /api/publisher` and `POST /api/publisher/refresh`. Login issues a short-lived bearer token;
other API routes require it. Writes require the analyst/admin role, API
review timestamps are server UTC, JSON bodies are limited to 1 MiB, and the
service restricts browser resources to same-origin. GET timeline/events/brief
take explicit campaign and as_of parameters. This service does not query live
targets or automatically collect third-party evidence.

```sh
docker build -t argus-service .
docker volume create argus-data
docker run --rm -it -v argus-data:/data argus-service create-user analyst --role analyst
docker run --rm -p 127.0.0.1:8080:8080 -v argus-data:/data argus-service
```

Container runs as a non-root user; durable SQLite data is in its named volume.
This is a local/reference service, not a public production deployment. Keep
the volume private, protect backups, use TLS and a production-grade WSGI proxy
if deploying beyond loopback, and enforce upstream request-rate controls.
Accounts share one workspace—not tenant isolation. No SSO, MFA, immutable
audit ledger, external identity provider, high-availability service, or live
threat telemetry is claimed. The static hosted workbench remains separate,
with its optional official aggregate repository-metadata status check; the authenticated service also has an explicit opt-in publisher metadata refresh described below.

### CISA catalog metrics (authenticated workspace)

Administrators and analysts may explicitly refresh a fixed public JSON feed from the [official CISA-maintained KEV mirror](https://github.com/cisagov/kev-data); viewers may only read previously stored aggregates. The projection contains the release timestamp, catalog total, age buckets (days from inclusion to release) and known/unknown ransomware-use totals. Unknown is not proof of absence. It is a governance indicator, not an organization-specific risk assessment or incident detection feed. Raw catalog rows, identifiers, products, URLs, descriptions and actions are neither persisted nor returned. The public static demo remains separate.

- **GET /api/catalog**: authenticated cached aggregate and freshness metadata.
- **POST /api/catalog/refresh**: analyst/admin only; empty JSON object, no URL or parameters. Shared five-minute cooldown and bounded refresh lease; HTTPS only, no redirects, 5 MiB cap, timeouts and strict aggregate validation.
- A failed refresh preserves the previous successful result, marked stale, with attempt and success timestamps and a generic error.

An independent source read and this Python connector's live runtime check on 2026-12-27 (UTC) both returned 1,867 catalog records, release 2026-12-23T17:48:01.4745Z, with 366 known and 1,501 unknown ransomware-use labels. Addition-age totals at release were 77 (0–30 days), 69 (31–90), 238 (91–365) and 1,483 (over 365). This is an observed public source snapshot, not a deployed ARGUS result or a claim about current organizational exposure. CI uses fictional catalog inputs; actual network availability can vary.

### Official public publisher status

Authenticated users may read the cached official CISA KEV mirror repository
metadata, and admin/analyst accounts may explicitly refresh it. The backend
uses one fixed HTTPS GitHub repository metadata endpoint; no arbitrary URL,
catalog listing, actual CVE/item data, target coordinates, credential or
private evidence is sent or displayed. It verifies the publisher repository
name, bounds the response at 128 KiB, rejects redirects, uses an eight-second
socket timeout and a shared five-minute database cache with a refresh lease.
The UI shows mirror push time, last checked time, last successful check and
error/freshness status. This is repository freshness, not an advisory
publication date, record count, incident feed or independent attribution.
A failed check preserves prior successful metadata visibly marked not current.

For owner-hosted service deployment use persistent volume storage and TLS in
front of the container. Stateless function hosting (including Vercel's
ephemeral filesystem) is **not** a compatible durable SQLite deployment.
Complete production migration (including copying existing SQLite evidence into a new database), self-service account administration, tenant isolation and operational monitoring are future work.

### Optional PostgreSQL storage and hosting configuration (v0.4.0)

The same service can select PostgreSQL using the optional `postgres` extra.
Schema initialization is forward-only and serialized with PostgreSQL transaction
advisory locks; existing SQLite workspaces are unchanged. This does **not**
automatically copy old SQLite records to PostgreSQL.

Install locally with `python -m pip install '.[postgres]'`. Set a private
`DATABASE_URL` through the host's secret environment configuration and use
`argus-service create-user analyst --role analyst` (interactive password prompt).
The CLI reads the database URL from the environment when `--db` is absent.
Never put credentials into command-line arguments or commit configuration secrets.

The Vercel-compatible WSGI candidate is `api/index.py`; routing configuration
is provided in vercel.json. Hosted initialization refuses non-PostgreSQL
URLs, and requires both `sslmode=verify-full` and `sslrootcert=system`.
No public backend URL has been deployed or verified. Vercel plan/account and
database costs are external eligibility and quota questions: this project
does not provision a database, account or paid service. Verify the selected
provider's TLS trust, least-privilege database permissions, quotas, data
retention and HTTPS routing before storing anything other than fictional
data. See [Vercel Python runtime documentation](https://vercel.com/docs/functions/runtimes/python).

A dedicated hosted CI job runs the actual PostgreSQL adapter against an
ephemeral test database. It executes login, viewer restrictions, deduplicated
case ingest, persisted review, cached publisher metadata and logout; no
production database or real credentials are present in that job.

### One-time hosted owner setup (v0.4.1)

For a new empty PostgreSQL workspace, the WSGI adapter supports a one-time
owner bootstrap using the hosting provider's secret environment configuration:

- `ARGUS_BOOTSTRAP_USER`: the chosen initial admin username.
- `ARGUS_BOOTSTRAP_PASSWORD`: an independently generated URL-safe random
  secret of 43–128 characters. A password manager can generate and store a
  suitable high-entropy password; do not commit or expose it.

Both variables must be present or both absent. A malformed password or partial
configuration fails initialization. The database lock guards concurrent account
creation and bootstrap. Bootstrap creates one admin **only when no accounts
exist**, and subsequent invocations never overwrite an existing user's
password/role or create another account. After first successful sign-in as the
initial admin, remove both bootstrap environment variables and redeploy. Use
the secure local CLI with privately configured DATABASE_URL for subsequent
account provisioning. Neither hosted provisioning nor actual hosted TLS routing
has been performed by this repo.

---

## Earlier standalone demonstrations

These CLI and static browser workflows predate the authenticated service; they retain their separate local data and review limitations.

## Quick start

**Earlier local TabulaIntel CLI.** Python 3.10+, no runtime dependencies. This standalone interface does not use authenticated accounts.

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

## Analyst demo / limits

- Load fictional case and rerun import; show duplicate detection.
- Inspect source/time and confidence; explain why unverified evidence stays pending.
- Review one evidence item; export a brief and explain why pending items are excluded.
- Demonstrate repeatable tests: `python -m unittest discover -s tests -v`.

This earlier CLI does not provide enterprise authentication, tenant isolation, encryption,
immutable audit logs, live source validation, STIX interoperability, or regulated
case-management compliance. The v0.4 service above provides authenticated single-workspace roles. Reviewer names are local annotations, not identity attestation.
Store authorized input and outputs using organizational data handling procedures.

## ARGUS analyst workflow (v0.2.0)

ARGUS extends TabulaIntel without replacing the existing interface. It accepts
**structured, sanitized defensive observations** from an authorized report summary
or a fictional exercise, not raw hostile infrastructure, untrusted websites,
or free-form scraped artifacts. The example uses fictional data only.

```sh
argus-intel --db argus.db ingest examples/argus-report.json
argus-intel --db argus.db timeline TRAINING-01 --as-of 2026-12-27T10:00:00Z
argus-intel --db argus.db review <id> accepted --at 2026-12-26T08:00:00Z --reviewer "Analyst" --rationale "Verified fictional exercise"
argus-intel --db argus.db brief TRAINING-01 --as-of 2026-12-27T10:00:00Z
argus-intel --db argus.db events TRAINING-01 --as-of 2026-12-27T10:00:00Z
```

The ARGUS import contract is a custom JSON object, `schema=argus-observations/1`,
with opaque uppercase campaign/report IDs, source label and grade, and a
list of typed observations (UTC-normalized timestamp, expiry, enum category,
severity, analyst confidence, sanitized note). The input cap is 1 MiB and
500 observations. Content-based IDs deduplicate observations, while distinct
source-file digests are retained. Reviews append timestamped decisions, and
timeline/export respects the specified review cutoff and expiry. The explicit
cutoff is on supplied observation/review times; it does not establish when
source history was originally available or provide cryptographic authenticity.

The event command emits a bounded local JSON event list only for accepted,
nonexpired observations; the summary is generated from the enum and evidence
references are opaque identifiers. No input note, source label, or coordinates
are sent in this export. Event schema: schema_version "1", source
"argus-intelligence", event_id, observed_at, event_type, severity, summary and
evidence_refs. JSON event files are intended for manual import into authorized
local tools. No STIX/TAXII compatibility or live feed access is claimed.

Use the evidence timeline and brief for human analysis; source labels/notes
remain local private input. All scoring, review decisions and expiry values
are user supplied; the system does not infer attribution, verify identities
or generate offensive actions. The earlier CLI has no account authentication or role enforcement. The v0.4 service
above adds named local accounts and role checks. Tenant isolation, immutable audit,
source verification, SOC integration and retention policies remain future work.

## Browser workbench

**Earlier static browser demo.** The static site under `docs/index.html` is a real browser interface for local
intake, deduplication, review history, expiry and shared-event export. No account
or API key is needed; use HTTPS on a static host or serve the directory on
localhost (`python -m http.server --directory docs 8000`). Load the fictional
exercise, complete the reviewer and rationale fields, record an explicit review,
then download the reviewed event JSON. Reference Desk links are ordinary official
resource links, not a feed or live enrichment service.

Browser records stay in session memory; refreshing closes the workbench and clears
inputs. Browser IDs use Web Crypto SHA-256 over the browser's canonical JSON
serialization (ISO millisecond timestamps), and are **not interchangeable** with
Python's ID codec. Input JSON parsing follows browser JSON.parse behavior; use the
strict Python importer for duplicate-key rejection. Export schemas interoperate
at the event-field level only. Evidence IDs identify observations, not authenticated
sources. No analytics, maps of infrastructure or paid services are used. An optional explicit button checks only the official CISA KEV mirror repository metadata at a fixed public GitHub API URL. A successful response displays last repository push time and check time, not catalog contents or publication date. No advisory data, target or private evidence is fetched or transmitted. It omits credentials, uses an eight-second timeout, and visibly reports unavailability rather than stale success. GitHub API rate limits apply.

Tests: `node tests/browser_model_test.cjs` exercises the actual UI JS functions
under a DOM double (does not verify rendering). The separate rendered-browser
scenario `python tests/browser_demo.py` requires Python Playwright and a working
Chromium executable (CHROMIUM_BIN environment variable); it records genuine
screenshots during fixture import and review. Do not treat browser model tests
as rendered-browser evidence.

### Browser fixture walkthrough

[Open the hosted ARGUS workbench](https://harsh-h4x.github.io/demos/argus/).

These captures were produced by the actual Chromium workflow on the fictional
fixture, in [successful run 52096357771](https://github.com/harsh-h4x/TabulaIntel/actions/runs/52096357771) (source commit `e0a72804a4211a6677fedd6ab7007424fe62ea69`).
The test imports, deduplicates, records analyst review, downloads the accepted
event, and confirms expiration excludes it. The animated file is a two-frame
sequence of genuine browser screenshots, not continuous video and not live incident records.

![ARGUS fixture intake](docs/media/argus-intake.png)

![ARGUS reviewed evidence](docs/media/argus-review.png)

![ARGUS fixture walkthrough, two captured frames](docs/media/argus-workflow.gif)

Artifact SHA-256: `8b7ad89d579e99c65a931be6f04a39b14c691a3a78388c9e448507b4aa64e30b`.
