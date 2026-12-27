"""Bounded CISA KEV catalog totals for defensive governance; no entry storage."""
from __future__ import annotations
import json
import re
import secrets
import time
from datetime import date, datetime, timezone
from urllib.error import URLError
from urllib.request import Request, build_opener
from .publisher import NoRedirect

# CISA-maintained official mirror, as documented in cisagov/kev-data.
ENDPOINT = "https://raw.githubusercontent.com/cisagov/kev-data/develop/known_exploited_vulnerabilities.json"
PUBLISHER = "CISA KEV catalog (official mirror)"
MAX_BYTES = 5 * 1024 * 1024
MAX_ENTRIES = 25000
TTL = 300
BUCKETS = ("0_to_30_days", "31_to_90_days", "91_to_365_days", "over_365_days")
STAMP = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?Z")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
SEMANTICS = ("Catalog totals and age since addition, measured at the catalog release date; "
             "Known means CISA has confirmed ransomware use, Unknown does not prove absence. "
             "No entry identifiers, affected systems, descriptions or catalog rows retained. "
             "Not incident telemetry, organizational exposure or a patch-compliance assessment.")

def _pairs(items):
    values = {}
    for key, value in items:
        if key in values:
            raise ValueError("Duplicate key")
        values[key] = value
    return values

def _invalid_constant(_value):
    raise ValueError("Invalid JSON constant")

def _stamp(value):
    match = STAMP.fullmatch(value) if isinstance(value, str) and len(value) <= 40 else None
    if not match:
        raise ValueError("Invalid release timestamp")
    fraction = (match.group(2) or "").ljust(6, "0")[:6]
    return datetime.fromisoformat(match.group(1) + "." + fraction + "+00:00")

def _count(value):
    if type(value) is not int or not 0 <= value <= MAX_ENTRIES:
        raise ValueError("Invalid count")
    return value

def summarize(raw):
    """Parse a bounded official snapshot and return only the aggregate projection."""
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Oversized/nonbinary response")
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_invalid_constant)
    if not isinstance(obj, dict):
        raise ValueError("Invalid catalog")
    released = _stamp(obj.get("dateReleased"))
    version = obj.get("catalogVersion")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9.]{1,40}", version):
        raise ValueError("Invalid catalog version")
    total = _count(obj.get("count"))
    entries = obj.get("vulnerabilities")
    if not isinstance(entries, list) or total != len(entries) or total == 0:
        raise ValueError("Catalog count mismatch")
    ages = dict.fromkeys(BUCKETS, 0)
    use = {"known": 0, "unknown": 0}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Invalid catalog record")
        added = entry.get("dateAdded")
        if not isinstance(added, str) or not DATE.fullmatch(added):
            raise ValueError("Invalid addition date")
        days = (released.date() - date.fromisoformat(added)).days
        if days < 0:
            raise ValueError("Addition after release")
        bucket = BUCKETS[0 if days <= 30 else 1 if days <= 90 else 2 if days <= 365 else 3]
        ages[bucket] += 1
        flag = entry.get("knownRansomwareCampaignUse")
        if flag not in ("Known", "Unknown"):
            raise ValueError("Invalid ransomware status")
        use[flag.lower()] += 1
    return {"released_at": released.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "total": total, "age_buckets": ages, "ransomware_use": use}

def fetch_metrics():
    req = Request(ENDPOINT, headers={"User-Agent":"ARGUS-catalog-metrics/1",
                                      "Accept":"application/json", "Accept-Encoding":"identity"}, method="GET")
    chunks = []
    size = 0
    deadline = time.monotonic() + 20
    with build_opener(NoRedirect()).open(req, timeout=8) as res:
        if res.status != 200 or res.geturl() != ENDPOINT:
            raise ValueError("Catalog unavailable")
        while True:
            if time.monotonic() > deadline:
                raise ValueError("Catalog deadline exceeded")
            chunk = res.read(min(65536, MAX_BYTES + 1 - size))
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("Catalog too large")
            chunks.append(chunk)
    return summarize(b"".join(chunks))

def validate_metrics(value):
    if not isinstance(value, dict) or set(value) != {"released_at", "total", "age_buckets", "ransomware_use"}:
        raise ValueError("Unexpected aggregate fields")
    release = _stamp(value["released_at"])
    total = _count(value["total"])
    if not total:
        raise ValueError("Empty catalog")
    result = {"released_at": release.strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "total": total}
    for key, names in (("age_buckets", BUCKETS), ("ransomware_use", ("known", "unknown"))):
        bucket = value[key]
        if not isinstance(bucket, dict) or set(bucket) != set(names):
            raise ValueError("Unexpected aggregate buckets")
        values = {name: _count(bucket[name]) for name in names}
        if sum(values.values()) != total:
            raise ValueError("Aggregate count mismatch")
        result[key] = values
    return result

def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS argus_catalog_metrics (
        id INTEGER PRIMARY KEY CHECK(id=1), snapshot_json TEXT,
        checked_at BIGINT, last_success BIGINT, error TEXT,
        lease_id TEXT, lease_until BIGINT)""")

def status(db):
    row = db.execute("SELECT snapshot_json,checked_at,last_success,error,lease_until FROM argus_catalog_metrics WHERE id=1").fetchone()
    def iso(value):
        return datetime.fromtimestamp(value, timezone.utc).isoformat() if value is not None else None
    now = time.time()
    return {"publisher": PUBLISHER,
            "metrics": validate_metrics(json.loads(row["snapshot_json"])) if row and row["snapshot_json"] else None,
            "checked_at": iso(row["checked_at"]) if row else None,
            "last_success_at": iso(row["last_success"]) if row else None,
            "error": row["error"] if row else None,
            "refresh_in_progress": bool(row and row["lease_until"] is not None and row["lease_until"] > now),
            "fresh": bool(row and row["last_success"] is not None and 0 <= now - row["last_success"] < TTL and not row["error"]),
            "semantics": SEMANTICS}

def refresh(db, fetcher=fetch_metrics):
    current = int(time.time())
    lease = secrets.token_hex(16)
    # Persist a shared lease, never hold a DB lock over a network request.
    with db:
        db.execute("INSERT INTO argus_catalog_metrics(id) VALUES (1) ON CONFLICT DO NOTHING")
        changed = db.execute(
            "UPDATE argus_catalog_metrics SET lease_id=?,lease_until=? WHERE id=1 "
            "AND (lease_until IS NULL OR lease_until<=?) AND (checked_at IS NULL OR checked_at<=?)",
            (lease,current+60,current,current-TTL)).rowcount
    if not changed:
        return status(db)
    try:
        value = validate_metrics(fetcher())
        updated = int(time.time())
        with db:
            db.execute("UPDATE argus_catalog_metrics SET snapshot_json=?,checked_at=?,last_success=?,error=NULL,"
                       "lease_id=NULL,lease_until=NULL WHERE id=1 AND lease_id=?",
                       (json.dumps(value,sort_keys=True),updated,updated,lease))
    except (OSError, URLError, ValueError, TypeError, OverflowError, RecursionError):
        # Preserve the last successful projection; never return exception text or raw source data.
        with db:
            db.execute("UPDATE argus_catalog_metrics SET checked_at=?,error=?,lease_id=NULL,lease_until=NULL "
                       "WHERE id=1 AND lease_id=?",
                       (int(time.time()),"Catalog unavailable or invalid",lease))
    return status(db)
