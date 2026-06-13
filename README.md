# Stripe → Discord Webhook (with SQLite)

A small FastAPI service that receives Stripe webhook events, verifies Stripe's
signature, stores every event in SQLite, and forwards a concise notification to
a Discord webhook.

## Features

- Single endpoint: `POST /stripe/webhook`
- Verifies the `Stripe-Signature` header with the official Stripe SDK before
  doing anything else.
- Persists every event to SQLite: event ID, type, created timestamp, full JSON
  payload, Discord delivery status, and processing timestamps.
- Idempotent: the Stripe event ID is unique, so retries never create duplicate
  rows.
- Sends a compact Discord embed (type, event ID, object type, created time, and
  key amount/customer/payment fields when present) — not a raw payload dump.
- If Discord is down, the event is still saved and the endpoint returns `200`
  (with the failure recorded), so Stripe does not retry forever.

## Setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

## Configuration

Set the following environment variables (see `.env.example`):

| Variable                | Required | Default             | Description                              |
| ----------------------- | -------- | ------------------- | ---------------------------------------- |
| `STRIPE_WEBHOOK_SECRET` | yes      | —                   | Stripe webhook signing secret (`whsec_`) |
| `DISCORD_WEBHOOK_URL`   | yes      | —                   | Discord channel webhook URL              |
| `DATABASE_PATH`         | no       | `stripe_events.db`  | Path to the SQLite database file         |

PowerShell example:

```powershell
$env:STRIPE_WEBHOOK_SECRET = "whsec_..."
$env:DISCORD_WEBHOOK_URL   = "https://discord.com/api/webhooks/..."
```

## Run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Test with the Stripe CLI

In one terminal, forward events to the local server (this prints the
`whsec_...` secret to set as `STRIPE_WEBHOOK_SECRET`):

```bash
stripe listen --forward-to localhost:8000/stripe/webhook
```

In another terminal, trigger events:

```bash
stripe trigger payment_intent.succeeded
stripe trigger payment_intent.payment_failed
```

### What to verify

- Invalid signatures are rejected with `400`.
- Valid events are saved to SQLite (`stripe_events` table).
- Duplicate Stripe event IDs do not create duplicate rows.
- Discord receives a message for each valid event.
- A Discord failure is recorded (`discord_status = 'failed'`) without losing the
  Stripe event, and the endpoint still returns `200`.

Inspect stored events:

```bash
sqlite3 stripe_events.db "SELECT stripe_event_id, event_type, discord_status FROM stripe_events;"
```

## Database schema

Table `stripe_events`:

| Column            | Notes                                            |
| ----------------- | ------------------------------------------------ |
| `stripe_event_id` | unique — enables idempotent retry handling       |
| `event_type`      | e.g. `payment_intent.succeeded`                  |
| `created`         | Stripe event created time (unix seconds)         |
| `payload`         | full event JSON                                  |
| `discord_status`  | `pending` / `delivered` / `failed` / `skipped`   |
| `discord_error`   | error detail when delivery fails                 |
| `received_at`     | when the service received the event (UTC ISO)    |
| `processed_at`    | when Discord delivery was attempted (UTC ISO)    |
```
