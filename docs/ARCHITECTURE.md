# ARGUS architecture

ARGUS separates evidence intake, human review, and defensive reporting. Two user interfaces are intentionally distinct.

```mermaid
flowchart TB
  subgraph Demo["Public static browser demonstration"]
    S["Structured fictional or sanitized report"] --> J["Browser validation / local session"]
    J --> B["Local timeline / review / export"]
    J -. "Optional user-triggered public metadata only" .-> G["Fixed official GitHub publisher repository metadata"]
  end
  subgraph Service["Authenticated single-workspace service"]
    C["Browser service UI / API client"] --> A["WSGI API / JSON limits"]
    A --> L["Login / bearer session / role guard"]
    L --> N["Normalize report / hash / deduplicate"]
    L --> R["Human review / server actor and timestamp"]
    L --> T["As-of timeline / expiry filter"]
    L --> P["Publisher and catalog aggregate status / administrator or analyst refresh"]
    N --> D[("SQLite or PostgreSQL")]
    R --> D
    T --> D
    P --> D
    P -. "Explicit, bounded HTTPS refresh" .-> G
    P -. "Aggregate-only fixed mirror refresh" .-> K["Official CISA catalog mirror"]
    T --> E["Reviewed unexpired event JSON / intelligence brief"]
  end
```

## Boundaries and persistence

- The static demonstration has no server account or durable shared database. It is not the hosted authenticated service.
- The WSGI service uses named analyst, admin and viewer roles; local salted PBKDF2 login and revocable expiring bearer sessions. Viewer access is read-only except logout. The application is a single shared workspace, not multi-tenant isolation.
- Reports contain declared observation types and source labels. Intake stores normalized observations, receipt digests and review history separately. A digest identifies supplied evidence; it is not independent validation of source claims.
- Review identity and time come from the authenticated user and server. Timeline queries use an explicit cutoff. Events export only reviewed, accepted, unexpired observations.
- The database layer provides SQLite and PostgreSQL adapters. Schema migrations are guarded; initial owner bootstrap is optional and fail-closed. Hosted configuration requires verified database TLS.
- Publisher refresh exposes official repository metadata and timestamps. A separate catalog refresh validates the fixed CISA-maintained mirror and stores only aggregate totals, source release/attempt/success timing, age buckets and known/unknown ransomware-use counts; it never stores or returns raw records or targeting data. Both are bounded, cached, explicit, and not live detection feeds.

## Performance and limits

[Local measurements](../benchmarks/README.md) describe a real sequential authenticated service run against SQLite. They do not measure hosted latency or concurrent requests. Timeline currently scans all observations and performs per-observation review and receipt queries; this is an explicit scalability constraint. Login deliberately uses expensive password hashing. Production rollout requires deployment validation, access management, database sizing, monitoring and backup/restore tests. No service-level guarantee or live production telemetry is claimed.
