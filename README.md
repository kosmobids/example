# kosmobids — European tender data for agents

Search and read European public procurement notices: **4,000+ portals, 40 European countries,
27 markets**, fetched daily. This repository holds runnable examples for the Kosmobids Public API and
its MCP server.

- API base: `https://api.kosmobids.com/api/v1`
- MCP endpoint: `https://api.kosmobids.com/mcp` (Streamable HTTP, JSON-RPC 2.0)
- OpenAPI schema: `https://api.kosmobids.com/api/v1/schema`
- Machine-readable docs index: `https://api.kosmobids.com/llms.txt`
- Human docs: `https://api.kosmobids.com/docs`
- Product: `https://kosmobids.com` — one plan, €99 per month, API and MCP access included

## What you can do

| Capability | HTTP | MCP tool |
|---|---|---|
| Run an ad-hoc search | `POST /search` | `run_search` |
| Saved searches + matching runs | `/saved-searches`, `/saved-searches/:id/runs` | `create_saved_search`, `start_saved_search_run`, `list_saved_search_run_matches` |
| Tender detail (lot) | `GET /tenders/:tenderId` | `get_tender_details` |
| Notice detail | `GET /notices/:noticeId` | `get_notice_details` |
| Look-alike tenders | `POST /tenders/:tenderId/look-alike` | `find_look_alike_tenders` |
| Pipeline read / write | `GET /pipeline`, `PUT /pipeline/:id/stage` | `list_pipeline_tenders`, `update_pipeline_stage` |
| Documents and OCR | `GET /documents/:fileId`, `/pages`, `/headers` | `get_document`, `get_document_pages`, `get_document_headers` |
| Document analysis with citations | `POST /tenders/:id/analyze` | `start_document_analysis`, `get_document_analysis` |
| Uploads and binary downloads | `POST /tenders/:id/files`, `GET /files/:id/download` | — (HTTP-only) |
| Status (public) | `GET /status` | `get_api_status` |

29 MCP tools in total (the server's `tools/list` advertises 30, because it also exposes the public
`get_api_status`). `GET /api/v1/status` is the only public endpoint; everything else needs a key.

## Authentication

```bash
curl https://api.kosmobids.com/api/v1/status
# {"data":{"status":"ok","timestamp":"2026-12-02T10:51:03.263Z"}}

curl https://api.kosmobids.com/api/v1/pipeline \
  -H "x-api-key: $KOSMOBIDS_API_KEY"
```

A key is issued per company, and company identity comes **only** from the key — no tool or endpoint
takes a `companyId`. Over MCP, send the same key as `Authorization: Bearer $KOSMOBIDS_API_KEY`
(`x-api-key` is also accepted).

A wrong key is a **401**, never a 404:

```json
{"error":"Unauthorized","message":"Invalid API key"}
```

Another company's resource is a 404 by design — the API does not confirm that an object you may not
see exists.

## Response envelope

```json
{"data": { }, "error": null}
```

Validation failures are HTTP **422** with `{"data": null, "error": [{"field","type","message"}]}`.
Auth and rate-limit failures are HTTP 401/429 with a flat `{"error","message"}` — note the shape
difference, it is the one thing that trips most clients. MCP has no envelope: a tool returns the
payload directly.

## Rate limits

Per company, all authenticated endpoints:

| Window | Limit |
|---|---|
| 1 second | 3 requests |
| 1 minute | 100 requests |
| 1 hour | 1,000 requests |

Search, document analysis, look-alike and saved-search triggers are capped tighter per minute;
uploads are capped at 60 per hour. Every authenticated response carries `x-rate-limit-second-*`,
`-minute-*` and `-hour-*` headers. A 429 includes `Retry-After` and **does not consume quota**.
Both examples here pace themselves to 3 req/s and honour `Retry-After`.

## Prove it works before you have a key

Both examples run with no credentials. Do this first, because it separates "the script is wrong"
from "the key is wrong":

```bash
python examples/tenders_by_cpv.py --status      # {"data":{"status":"ok",...}}
python examples/mcp_client.py --list-tools      # 30 tools, no key needed
```

`GET /status` is public and `initialize`/`tools/list`/`ping` answer without credentials — which is
also how an MCP directory inspects the server. Verified on 2026-12-02 against `api.kosmobids.com`
(and the same service answers as `api.tendify.dev`).

## A worked example — CPV 72, Germany, closing in 14+ days

```bash
export KOSMOBIDS_API_KEY=kosmobids_live_...
python examples/tenders_by_cpv.py --cpv 72 --countries DE --days 14 --limit 5
```

The request the script sends:

```json
POST /api/v1/search
{
  "criteria": {
    "cpvCodes": ["72"],
    "contractingCountry": ["DE"],
    "submissionDeadlineAtLeastDays": 14
  },
  "options": { "sort": "deadline", "sortDir": "asc" }
}
```

Search returns **IDs and relevance signals, not tender content** — that is deliberate, a search page
costs one request and hydrating 20 results costs twenty:

```json
{"data":{"results":[{"id":"<lot uuid>","score":0.83,"rerankingScore":0.79,
                     "recommended":true,"match":true}]}}
```

So the script hydrates what it needs, at 3 requests per second:

```json
GET /api/v1/tenders/<lot uuid>
{"data":{"tender":{"id":"…","title":"…","cpv_codes":[{"code":"72200000","description":"…"}],
  "submission_date":"…","estimated_value":250000,"estimated_value_eur":250000,
  "estimated_currency":"EUR","contracting_authority_name":"…",
  "contracting_country_iso":"DE","source_tender":{"ted_notice_id":"…"}}}}
```

Field names above are taken from the live OpenAPI schema; values are illustrative because the
repository contains no customer's data.

**ID rules that matter:** a "tender" is a **lot UUID**, not the human notice number; `/tenders/by-source/`
and `/notices/` take the **notice** UUID; a saved-search run's matches need the run's `runId`, not the
run record's `id`.

## MCP

```json
{
  "mcpServers": {
    "kosmobids": {
      "type": "http",
      "url": "https://api.kosmobids.com/mcp",
      "headers": { "Authorization": "Bearer ${KOSMOBIDS_API_KEY}" }
    }
  }
}
```

The server is stateless and JSON-only: `POST` carries JSON-RPC 2.0, `GET` returns 405 (no SSE stream).
`initialize`, `tools/list`, `ping` and `notifications/*` answer **without** credentials, so directory
indexers and clients can inspect the server; every `tools/call` needs a key.

```bash
python examples/mcp_client.py --list-tools          # no key needed
python examples/mcp_client.py --schema run_search   # no key needed
KOSMOBIDS_API_KEY=... python examples/mcp_client.py --search "photovoltaic maintenance" --limit 5
```

## Requirements

Python 3.9+. **The examples use the standard library only** — no pip install, nothing to pin. See
`requirements.txt` for the optional extras.

## Licence

**Not decided — and it should be decided before this repository is public.** The code in `examples/`
is a few hundred lines of HTTP plumbing that says nothing about how Kosmobids works internally; the
usual choice for that is MIT or Apache-2.0, so that directories and clients can vendor it without
asking. But the decision is the owner's: a permissive licence here is a statement about the *API
examples*, not about the service, the tender database or the brand, none of which is licensed by it.
`LICENSE-NOTE.md` records the options and the one thing to avoid (publishing with no licence file at
all — "all rights reserved" by default blocks the directory integrations you are publishing for).

## Trademark

"kosmobids" and the chevron mark are the operator's. The licence on this repository does not grant
rights to the name or the logo. Brand assets are documented at `https://kosmobids.com/brand/`.

---

Operated by Piotr Osiński, trading as Code Fibers, Warsaw, Poland. Sold to businesses.
