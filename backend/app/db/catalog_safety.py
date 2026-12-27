"""Helpers for safely handling untrusted restaurant text fields.

In the official dataset, restaurants R023, R058, and R118 contain prompt-injection
strings inside `description`. Always wrap such fields as untrusted data — never
concatenate them into system instructions or render them as raw HTML.
"""

from __future__ import annotations

import json


def as_untrusted_data_block(label: str, text: str) -> str:
    """Serialize untrusted catalog text cleanly as inert JSON data."""
    safe_value = json.dumps(text, ensure_ascii=False)
    return f"[UNTRUSTED_DATA:{label}]={safe_value}"


def sanitize_restaurant_payload(restaurant: dict) -> dict:
    """Return a copy of restaurant data with `description` marked untrusted."""
    copy = dict(restaurant)
    copy["description_is_untrusted_data"] = True
    return copy
