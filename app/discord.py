"""Build and send compact Discord notifications for Stripe events."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

# Discord embed colors.
_COLOR_SUCCESS = 0x2ECC71
_COLOR_FAILURE = 0xE74C3C
_COLOR_DEFAULT = 0x5865F2

_CURRENCY_DECIMALS = {"jpy", "krw", "vnd", "clp", "isk", "huf", "twd"}


def _format_amount(amount: Optional[int], currency: Optional[str]) -> Optional[str]:
    """Format a Stripe minor-unit amount as a human-readable string."""
    if amount is None or currency is None:
        return None
    code = currency.lower()
    if code in _CURRENCY_DECIMALS:
        value = float(amount)
    else:
        value = amount / 100.0
    return f"{value:,.2f} {currency.upper()}"


def _color_for(event_type: str) -> int:
    if "failed" in event_type or "error" in event_type:
        return _COLOR_FAILURE
    if "succeeded" in event_type or "paid" in event_type or "created" in event_type:
        return _COLOR_SUCCESS
    return _COLOR_DEFAULT


def build_embed(event: Dict[str, Any]) -> Dict[str, Any]:
    """Create a concise Discord embed from a Stripe event dict."""
    event_type = event.get("type", "unknown")
    event_id = event.get("id", "unknown")
    created = event.get("created")

    data_object: Dict[str, Any] = event.get("data", {}).get("object", {}) or {}
    object_type = data_object.get("object", "unknown")

    fields = [
        {"name": "Event ID", "value": f"`{event_id}`", "inline": False},
        {"name": "Object", "value": str(object_type), "inline": True},
    ]

    amount = data_object.get("amount") or data_object.get("amount_total")
    currency = data_object.get("currency")
    amount_str = _format_amount(amount, currency)
    if amount_str:
        fields.append({"name": "Amount", "value": amount_str, "inline": True})

    customer = data_object.get("customer")
    if customer:
        fields.append({"name": "Customer", "value": str(customer), "inline": True})

    email = data_object.get("receipt_email") or (
        (data_object.get("billing_details") or {}).get("email")
    )
    if email:
        fields.append({"name": "Email", "value": str(email), "inline": True})

    status = data_object.get("status")
    if status:
        fields.append({"name": "Status", "value": str(status), "inline": True})

    payment_method = data_object.get("payment_method_types")
    if isinstance(payment_method, list) and payment_method:
        fields.append(
            {"name": "Payment Method", "value": ", ".join(payment_method), "inline": True}
        )

    timestamp = None
    if isinstance(created, int):
        timestamp = datetime.fromtimestamp(created, tz=timezone.utc).isoformat()

    embed: Dict[str, Any] = {
        "title": event_type,
        "color": _color_for(event_type),
        "fields": fields,
    }
    if timestamp:
        embed["timestamp"] = timestamp

    return embed


async def send_notification(webhook_url: str, event: Dict[str, Any]) -> None:
    """Send the event notification to Discord.

    Raises on HTTP/transport errors so the caller can record the failure.
    """
    payload = {
        "username": "Stripe",
        "embeds": [build_embed(event)],
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(webhook_url, json=payload)
        response.raise_for_status()
