"""FastAPI service that ingests Stripe webhooks, persists them to SQLite,
and forwards a concise notification to a Discord webhook.

Flow for POST /stripe/webhook:
  1. Read the raw request body.
  2. Verify the Stripe-Signature header against STRIPE_WEBHOOK_SECRET.
  3. Parse the verified Stripe event.
  4. Insert the event into SQLite (duplicates ignored -> idempotent).
  5. Forward a compact embed to Discord.
  6. Update the row with the Discord delivery outcome.
  7. Return 200 for verified events (even if Discord delivery failed),
     so Stripe does not retry forever because Discord is down.
"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager

import stripe
from fastapi import FastAPI, Header, Request, Response

from . import db, discord
from .config import settings

logger = logging.getLogger("stripehook")
logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db(settings.database_path)
    logger.info("Initialized SQLite database at %s", settings.database_path)
    if not settings.stripe_configured:
        logger.warning("STRIPE_WEBHOOK_SECRET is not set; signature checks will fail.")
    if not settings.discord_configured:
        logger.warning("DISCORD_WEBHOOK_URL is not set; notifications will be skipped.")
    yield


app = FastAPI(title="Stripe -> Discord Webhook", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/stripe/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
) -> Response:
    payload = await request.body()

    # Verify the signature before doing anything else.
    try:
        event = stripe.Webhook.construct_event(
            payload=payload,
            sig_header=stripe_signature,
            secret=settings.stripe_webhook_secret,
        )
    except ValueError:
        logger.warning("Invalid Stripe payload received.")
        return Response(content="Invalid payload", status_code=400)
    except stripe.SignatureVerificationError:
        logger.warning("Invalid Stripe signature received.")
        return Response(content="Invalid signature", status_code=400)

    event_dict = dict(event)
    event_id = event_dict.get("id", "")
    event_type = event_dict.get("type", "unknown")
    created = event_dict.get("created")

    inserted = db.insert_event(
        settings.database_path,
        stripe_event_id=event_id,
        event_type=event_type,
        created=created,
        payload=json.dumps(event_dict),
    )
    if not inserted:
        logger.info("Duplicate Stripe event %s ignored.", event_id)
        return Response(content="Duplicate event ignored", status_code=200)

    # Deliver to Discord. A failure must not lose the event or trigger
    # endless Stripe retries, so we record the failure and still return 200.
    if not settings.discord_configured:
        db.update_discord_status(
            settings.database_path,
            stripe_event_id=event_id,
            status="skipped",
            error="DISCORD_WEBHOOK_URL not configured",
        )
        return Response(content="Stored; Discord not configured", status_code=200)

    try:
        await discord.send_notification(settings.discord_webhook_url, event_dict)
        db.update_discord_status(
            settings.database_path,
            stripe_event_id=event_id,
            status="delivered",
        )
        logger.info("Delivered event %s (%s) to Discord.", event_id, event_type)
    except Exception as exc:  # noqa: BLE001 - record any delivery failure
        db.update_discord_status(
            settings.database_path,
            stripe_event_id=event_id,
            status="failed",
            error=str(exc),
        )
        logger.error("Discord delivery failed for %s: %s", event_id, exc)

    return Response(content="OK", status_code=200)
