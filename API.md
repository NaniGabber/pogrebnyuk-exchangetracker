# API client benchmark

## Running the measurements

Run from the repository root with the project environment active:

```bash
python -m scripts.benchmark_api
```

The script starts the local fake API on an ephemeral port, resets its counters
between scenarios, and prints the server's request/connection counts and the
client-side elapsed time. The server responds locally; observed durations vary
slightly by machine.

## Retry, timeout, and pagination scenarios

Measured on 2026-12-03:

| Scenario | Requests | Connections | Time | Result |
|---|---:|---:|---:|---|
| 250 records, pages of 100 | 4 | 1 | 0.02 s | 3 non-empty pages and one empty page |
| 500, 500, then 200 | 3 | 1 | 1.52 s | Success after two retries |
| 429 with `Retry-After: 1` | 2 | 1 | 1.03 s | Waited for the server's 1-second delay |
| 404 | 1 | 1 | 0.01 s | `SourceError`, no retry |
| Read longer than the 2-second timeout | 2 | 2 | 4.52 s | `SourceError` caused by `ReadTimeout` |
| 200 with invalid JSON | 1 | 1 | 0.02 s | `SourceError` caused by `JSONDecodeError` |

Retry scenarios use a 0.5-second exponential base delay. The timeout case uses
two attempts, a 2-second client timeout, and a 0.5-second retry delay. Its total
duration is therefore mostly timeout and retry waiting, rather than server
processing time.

## Connection reuse experiment

The script sent 200 requests to `/rates` in each run:

| Client strategy | Requests | Connections | Time |
|---|---:|---:|---:|
| One shared client | 200 | 1 | 0.18 s |
| New client for every request | 200 | 200 | 2.89 s |

Reusing a client kept all requests on one HTTP/1.1 connection and was about
16.1 times faster in this run. Creating a client for each request opened a new
connection every time.
