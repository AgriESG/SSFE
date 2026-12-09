# Monitoring: uptime and latency

How to report **uptime %** and **p95 latency** for the AgriESG API as numbers.

## What to monitor

| Endpoint | Meaning | Use it for |
|---|---|---|
| `GET /health` | The process is up. Touches no data. | Uptime % (liveness) |
| `GET /ready` | Datasets load; includes data freshness. 503 if a required dataset is missing. | A second monitor for data problems |

Both are excluded from the API's usage counts, so monitors do not inflate them.

## Free uptime monitor

**UptimeRobot** (free plan) is the simplest fit:

1. Sign up at uptimerobot.com and add an **HTTP(s)** monitor for
   `https://agriesg-api.onrender.com/health`, 5-minute interval.
2. Optionally add a second monitor for `https://agriesg-api.onrender.com/ready`
   (it returns 503 when data is missing, which UptimeRobot counts as down).
3. Add your email as an alert contact.
4. Create a **status page** for the monitors to get a shareable link showing
   uptime % (24 h / 7 d / 30 d) and response times.

Alternatives with similar free tiers: Better Stack (Better Uptime), Freshping.

**Render free plan note.** Free web services sleep after a period without
traffic and take up to about a minute to wake. A 5-minute check keeps the
service awake, so users rarely hit a cold start; it also means the monitor's
first reading after a deploy can be slow. Check your plan's monthly instance
hours if you run more than one service.

## Uptime as a number

Read it from the monitor: **30-day uptime %** on the dashboard or status page
(e.g. "99.8 % over 30 days"). Quote the period with the number.

## p95 latency as a number

There are two different measurements; say which one you quote.

**1. Server-side latency (recommended).** Every request writes one JSON log line
(`backend/api/request_logging.py`) with `latency_ms`. Export logs from the Render
dashboard (service → Logs), save them to a file, then run:

```bash
python3 scripts/latency_report.py render-logs.txt
```

```
endpoint                         requests  5xx %  4xx %   p50 ms   p95 ms   p99 ms
ALL                                  1204    0.1    0.8     38.0    212.0    640.0
/optimise-basket                      310    0.0    0.3    120.0    480.0    910.0
...
```

This measures time inside the API only (no network, no cold start), per
endpoint, and gives the 5xx error rate alongside.

**2. External response time.** UptimeRobot's response-time chart measures from
its probe location, including network time and any cold start. Useful as a
user-perceived figure, but it only samples `/health` every 5 minutes, so it is
not a p95 of real traffic.

## Suggested reporting line

> Over the 30 days to DD Month YYYY: uptime 99.x % (UptimeRobot, `/health`,
> 5-minute checks); p95 server latency N ms across M requests, 5xx rate X %
> (request logs, `scripts/latency_report.py`).
