# REST API

Run the API from the repository root with:

```bash
uvicorn exchangetracker.api.app:app --reload
```

The server uses the PostgreSQL database configured by `DATABASE_URL`.

## Endpoints

| Method | Path | Purpose | Success | Client errors |
|---|---|---|---|---|
| `GET` | `/rates` | List and filter exchange rates | `200` | `422` |
| `GET` | `/search` | Alias for listing and filtering exchange rates | `200` | `422` |
| `GET` | `/rates/{asset}/{asset_type}/{date}` | Get one exchange rate | `200` | `404`, `422` |
| `GET` | `/stats` | Get collection statistics | `200` | `422` |
| `POST` | `/rates` | Create one exchange-rate record | `201` | `409`, `422` |
| `GET` | `/openapi.json` | OpenAPI contract | `200` | — |
| `GET` | `/docs` | Swagger UI | `200` | — |

Database errors return `503 Service Unavailable`; other unexpected server
errors return `500`. The two collection paths `/rates` and `/search` accept
the same filters and pagination parameters.

## List and search

`GET /rates` and its `/search` alias return a JSON array, including `[]` when
no records match. Results are ordered by `asset`, `asset_type`, and `date`.
The response does not include a separate total count.

| Query parameter | Type | Default | Constraints |
|---|---|---:|---|
| `asset` | string | — | Exact asset match |
| `asset_type` | string | — | Exact type match |
| `min_rate` | number | — | Must be `>= 0` |
| `limit` | integer | `100` | `1` to `1000` |
| `offset` | integer | `0` | Must be `>= 0` |
| `page` | integer | — | Must be `>= 1`; legacy pagination |
| `per_page` | integer | `100` | `1` to `1000`; legacy pagination |

Use `limit` and `offset` for offset pagination. `page` and `per_page` remain
available for existing clients. Use one style at a time: `limit` takes
precedence over `per_page`, `offset` takes precedence over the offset
calculated from `page`, and `page` is ignored when `limit` is supplied.

Example:

```bash
curl 'http://127.0.0.1:8000/search?limit=2'
```

Response captured from a live server backed by PostgreSQL:

```http
HTTP/1.1 200 OK
content-type: application/json

[{"asset":"ASSET-000","asset_type":"currency","rate":1.25,"date":"2026-12-01"},{"asset":"ASSET-001","asset_type":"currency","rate":2.25,"date":"2026-12-01"}]
```

The response above was captured from `GET /rates?limit=2`; the records came
from an isolated PostgreSQL schema.

Invalid query parameters return `422`. For example, `limit=0` produced this
response from the server:

```json
{
  "detail": [
    {
      "type": "greater_than_equal",
      "loc": ["query", "limit"],
      "msg": "Input should be greater than or equal to 1",
      "input": "0",
      "ctx": {"ge": 1}
    }
  ]
}
```

## Get one rate

The detail route uses the asset, type, and ISO date as the record key:

```bash
curl 'http://127.0.0.1:8000/rates/USD/currency/2026-12-08'
```

Successful response captured from the live server:

```http
HTTP/1.1 200 OK
content-type: application/json

{"asset":"USD","asset_type":"currency","rate":41.25,"date":"2026-12-08"}
```

If that key does not exist, the API returns `404 Not Found`. An invalid date
returns `422 Unprocessable Entity`.

## Statistics

`GET /stats` reports the number of records, the average of non-null rates, and
the most frequent assets. `top_assets_limit` defaults to `10` and must be
between `1` and `100`.

```bash
curl 'http://127.0.0.1:8000/stats?top_assets_limit=2'
```

Response captured from the live PostgreSQL-backed server after creating a
record:

```http
HTTP/1.1 200 OK
content-type: application/json

{"count":102,"average_rate":50.6764705882353,"top_assets":[{"asset":"ASSET-000","count":1},{"asset":"ASSET-001","count":1}]}
```

## Create a record

`POST /rates` accepts `asset`, `asset_type`, `rate`, and an ISO date. `rate`
may be `null`; otherwise it must be greater than `0` and no greater than
`1,000,000`. Surrounding whitespace in string fields is stripped.

```bash
curl -X POST 'http://127.0.0.1:8000/rates' \
  -H 'Content-Type: application/json' \
  -d '{"asset":"GBP","asset_type":"currency","rate":52.75,"date":"2026-12-08"}'
```

Successful response captured from the live server:

```http
HTTP/1.1 201 Created
content-type: application/json

{"asset":"GBP","asset_type":"currency","rate":52.75,"date":"2026-12-08"}
```

Submitting the same `(asset, asset_type, date)` again returns `409 Conflict`:

```json
{"detail":"An exchange rate for this asset, type, and date already exists."}
```

Invalid request bodies return `422 Unprocessable Entity`.

## Response-size measurements

Measured on 2026-12-08 by requesting the live Uvicorn server over HTTP. The
temporary PostgreSQL schema contained 100 generated `ASSET-000`–`ASSET-099`
records and one `USD` record. Sizes are the uncompressed UTF-8 response-body
bytes (`curl` download size), excluding headers and network framing.

| Request | Records returned | Body size |
|---|---:|---:|
| `GET /rates?limit=20` | 20 | 1,572 bytes |
| `GET /rates?limit=100` | 100 | 7,893 bytes |
