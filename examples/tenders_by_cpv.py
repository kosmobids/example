#!/usr/bin/env python3
"""Find open European tenders by CPV code, then hydrate the ones worth reading.

Standard library only. Verified against https://api.kosmobids.com on 2026-12-02:
  - GET  /api/v1/status            public, 200
  - POST /api/v1/search            needs x-api-key; a bad key returns 401
                                   {"error":"Unauthorized","message":"Invalid API key"}
  - GET  /api/v1/tenders/<uuid>    needs x-api-key; a bad key returns 401 (not 404)

Usage:
    export KOSMOBIDS_API_KEY=kosmobids_live_...
    python tenders_by_cpv.py --cpv 72 --countries DE,PL --days 14 --limit 10
    python tenders_by_cpv.py --cpv 45210000 --min-value 500000 --phrase "roof renovation"

Why it is written this way:
  * POST /search returns IDs plus relevance signals, never tender content, so every
    result you want to read costs one request. The script hydrates only --limit rows
    and paces itself to the documented 3 requests / second.
  * 401 and 429 come back as a flat {"error","message"}, while 422 comes back as
    {"data":null,"error":[{field,type,message}]}. Both shapes are handled.
  * A 429 carries Retry-After and does not consume quota, so it is retried once
    rather than treated as a failure.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("KOSMOBIDS_API_BASE", "https://api.kosmobids.com/api/v1")
USER_AGENT = "kosmobids-example/1.0 (+https://kosmobids.com)"
MIN_INTERVAL = 1.0 / 3.0  # 3 requests per second, the documented limit


class ApiError(RuntimeError):
    """A non-retryable API failure, carrying the HTTP status and the API's own message."""

    def __init__(self, status: int, message: str, details=None):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message
        self.details = details


class Client:
    def __init__(self, key: str, timeout: float = 30.0):
        if not key:
            raise SystemExit(
                "KOSMOBIDS_API_KEY is not set. Create a key in the Kosmobids app, then:\n"
                "  export KOSMOBIDS_API_KEY=kosmobids_live_..."
            )
        self.key = key
        self.timeout = timeout
        self._last_call = 0.0

    def _pace(self) -> None:
        wait = MIN_INTERVAL - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def request(self, method: str, path: str, body=None, _retried: bool = False) -> dict:
        self._pace()
        payload = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            BASE + path,
            data=payload,
            method=method,
            headers={
                "x-api-key": self.key,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                parsed = {"raw": raw}

            # 429: Retry-After is authoritative and the rejected request cost no quota.
            if exc.code == 429 and not _retried:
                retry_after = int(exc.headers.get("Retry-After") or 1)
                time.sleep(min(retry_after, 60))
                return self.request(method, path, body, _retried=True)

            # 422: {"data":null,"error":[{field,type,message}]}
            if isinstance(parsed.get("error"), list):
                detail = "; ".join(
                    f"{e.get('field', '?')}: {e.get('message', '')}" for e in parsed["error"]
                )
                raise ApiError(exc.code, detail or "validation failed", parsed["error"])

            # 401 / 403 / 404 / 500: flat {"error","message"}
            raise ApiError(
                exc.code,
                parsed.get("message") or parsed.get("error") or raw[:200],
                parsed,
            )
        except urllib.error.URLError as exc:
            raise ApiError(0, f"network error: {exc.reason}") from exc

    # -- endpoints ---------------------------------------------------------

    def search(self, criteria: dict, options: dict | None = None) -> list[dict]:
        body: dict = {"criteria": criteria}
        if options:
            body["options"] = options
        data = self.request("POST", "/search", body).get("data") or {}
        return data.get("results") or []

    def tender(self, tender_id: str) -> dict:
        data = self.request("GET", f"/tenders/{tender_id}").get("data") or {}
        return data.get("tender") or {}


def money(tender: dict) -> str:
    value = tender.get("estimated_value_eur")
    if value is None:
        value = tender.get("estimated_value")
        if value is None:
            return "—"
    return f"{value:,.0f} {tender.get('estimated_currency') or 'EUR'}"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Find open European tenders by CPV code.")
    p.add_argument("--cpv", action="append", default=[],
                   help="CPV code or prefix, 8 chars or fewer (e.g. 72, 45210000). Repeatable.")
    p.add_argument("--countries", default="",
                   help="Comma-separated ISO-2 codes, e.g. DE,PL,FR (contracting country).")
    p.add_argument("--phrase", action="append", default=[],
                   help="Semantic phrase, at least 5 characters. Repeatable.")
    p.add_argument("--days", type=int, default=0,
                   help="Only tenders with at least N days left before the deadline.")
    p.add_argument("--min-value", type=float, default=None,
                   help="Minimum estimated contract value in EUR.")
    p.add_argument("--limit", type=int, default=10,
                   help="How many results to hydrate (each is one request). Default 10.")
    p.add_argument("--json", action="store_true", help="Print raw JSON instead of a table.")
    p.add_argument("--status", action="store_true",
                   help="Prove the script works with no key: call the public GET /status "
                        "and exit. Run this first when something looks wrong.")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)

    # GET /status is public. Reaching it with no key is the cheapest proof that
    # the script, the network path and the base URL are all right, and it keeps
    # the example runnable by someone who has not signed up yet.
    if args.status:
        req = urllib.request.Request(BASE + "/status", headers={"User-Agent": USER_AGENT,
                                                                "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                print(json.dumps(json.loads(resp.read() or b"{}"), indent=2))
                return 0
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            print(f"error: could not reach {BASE}/status: {exc}", file=sys.stderr)
            return 2

    client = Client(os.environ.get("KOSMOBIDS_API_KEY", "").strip())

    criteria: dict = {}
    if args.cpv:
        criteria["cpvCodes"] = [c.strip() for c in args.cpv if c.strip()]
    if args.countries:
        criteria["contractingCountry"] = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    if args.days > 0:
        # Cannot be combined with submissionDeadlineAfter/Before — the API returns 422.
        criteria["submissionDeadlineAtLeastDays"] = args.days
    if args.min_value is not None:
        criteria["minContractValueEur"] = args.min_value

    options: dict = {"sort": "deadline", "sortDir": "asc"}
    if args.phrase:
        options["searchPhrase"] = [
            {"phrase": p, "id": f"p{i}"} for i, p in enumerate(args.phrase, start=1)
        ]

    try:
        results = client.search(criteria, options)
        print(f"{len(results)} result(s) matched; hydrating {min(args.limit, len(results))}.",
              file=sys.stderr)

        rows = []
        for hit in results[: args.limit]:
            tender = client.tender(hit["id"])
            rows.append(
                {
                    "id": tender.get("id") or hit["id"],
                    "score": hit.get("score"),
                    "recommended": hit.get("recommended"),
                    "deadline": tender.get("submission_date"),
                    "country": tender.get("contracting_country_iso"),
                    "value": money(tender),
                    "buyer": tender.get("contracting_authority_name"),
                    "title": (tender.get("title") or "").strip(),
                    "cpv": ", ".join(
                        c.get("code") or "" for c in (tender.get("cpv_codes") or [])
                    ).strip(", "),
                }
            )
    except ApiError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.status == 401:
            print("hint: the key is wrong or revoked — check x-api-key.", file=sys.stderr)
        if exc.status == 422:
            print("hint: submissionDeadlineAtLeastDays cannot be combined with "
                  "submissionDeadlineAfter/Before.", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0

    if not rows:
        print("No tenders matched. Widen --cpv, --days, or drop --min-value.")
        return 0

    for row in rows:
        print(f"\n{row['title'][:100]}")
        print(f"  deadline  {row['deadline']}   country {row['country']}   value {row['value']}")
        print(f"  buyer     {row['buyer'] or '—'}")
        print(f"  cpv       {row['cpv'] or '—'}   relevance {row['score']}"
              f"{'  recommended' if row['recommended'] else ''}")
        print(f"  id        {row['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
