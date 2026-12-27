"""Deterministic Demo Mode LLM provider for Twiggy Genie.

Operates with ZERO external API keys and ZERO external network calls.
Simulates ONLY the LLM reasoning step while returning real structured MCP
`ToolCall`s so every restaurant, dish, price, cart total, guardrail check,
order preview, confirmation, and tracking status comes from the real MCP server
and live Supabase PostgreSQL database.

Never fabricates catalog facts, order IDs, or successful executions.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from .base import LLMProvider, LLMResponse, Message, StreamEvent, TokenUsage, ToolCall, ToolDef

CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
CUISINES = (
    "South Indian",
    "North Indian",
    "Chinese",
    "Biryani",
    "Street Food",
    "Healthy",
    "Desserts",
    "Seafood",
)
ALLERGEN_KEYWORDS: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
}

DEMO_BANNER = "[Demo Mode — deterministic, not live generative AI]"


def _safe_json(text: str) -> dict[str, Any]:
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _extract_int(pattern: str, text: str) -> int | None:
    m = re.search(pattern, text, re.IGNORECASE)
    return int(m.group(1)) if m else None


def _extract_city(text: str) -> str | None:
    lower = text.lower()
    for city in CITIES:
        if city.lower() in lower:
            return city
    if "bangalore" in lower:
        return "Bengaluru"
    return None


def _extract_cuisine(text: str) -> str | None:
    lower = text.lower()
    for cuisine in CUISINES:
        if cuisine.lower() in lower:
            return cuisine
    return None


def _extract_allergens(text: str) -> list[str]:
    lower = text.lower()
    found: list[str] = []
    # Match "no X", "without X", "X-free", "avoid X"
    for kw, canonical in ALLERGEN_KEYWORDS.items():
        if re.search(rf"\b(no|without|avoid|free of|allergic to)\s+{re.escape(kw)}\b", lower) or (
            f"{kw}-free" in lower or f"{kw} free" in lower
        ):
            if canonical not in found:
                found.append(canonical)
    return found


def _extract_diet(text: str) -> str | None:
    lower = text.lower()
    if re.search(r"\bjain\b", lower):
        return "jain"
    if re.search(r"\b(non-?veg|non vegetarian|chicken|mutton|fish|seafood)\b", lower):
        return "nonveg"
    if re.search(r"\b(eggetarian|egg-?friendly)\b", lower):
        return "eggetarian"
    if re.search(r"\b(veg|vegetarian)\b", lower):
        return "veg"
    return None


def _extract_profile_city(messages: list[Message]) -> str | None:
    for m in messages:
        if m.role == "system":
            match = re.search(r"city=([^,\n]+)", m.content)
            if match:
                return match.group(1).strip()
    return None


def _extract_profile_diet(messages: list[Message]) -> str | None:
    for m in messages:
        if m.role == "system":
            match = re.search(r"diet=([^,\n]+)", m.content)
            if match:
                return match.group(1).strip()
    return None


def _collect_recent_context(messages: list[Message]) -> dict[str, Any]:
    """Gather real restaurant, dish, and cart references from prior tool outputs."""
    last_restaurants: list[dict[str, Any]] = []
    last_dishes: list[dict[str, Any]] = []
    last_restaurant_id: str | None = None
    last_cart: dict[str, Any] | None = None

    for m in messages:
        if m.role != "tool":
            continue
        data = _safe_json(m.content)
        if m.name == "search_restaurants" and isinstance(data.get("items"), list):
            last_restaurants = data["items"]
            if last_restaurants:
                last_restaurant_id = last_restaurants[0].get("id")
        elif m.name == "get_menu" and isinstance(data.get("dishes"), list):
            last_dishes = data["dishes"]
            rest = data.get("restaurant") or {}
            if rest.get("id"):
                last_restaurant_id = rest["id"]
        elif m.name in ("add_to_cart", "update_cart_item", "remove_from_cart", "swap_cart_item", "view_cart"):
            if "items" in data:
                last_cart = data
                if data.get("restaurant_id"):
                    last_restaurant_id = data["restaurant_id"]
    return {
        "restaurants": last_restaurants,
        "dishes": last_dishes,
        "restaurant_id": last_restaurant_id,
        "cart": last_cart,
    }


def _last_turn_tool_messages(messages: list[Message]) -> list[Message]:
    """Return tool messages emitted since the most recent user message."""
    out: list[Message] = []
    for m in reversed(messages):
        if m.role == "user":
            break
        if m.role == "tool":
            out.append(m)
    out.reverse()
    return out


class DemoLLMProvider(LLMProvider):
    """Deterministic demo provider emitting real MCP ToolCalls without external APIs."""

    name = "demo"

    def __init__(self, model: str = "genie-demo-deterministic-v1") -> None:
        self.model = model

    @property
    def is_configured(self) -> bool:
        return True

    def _reply(self, content: str, tool_calls: list[ToolCall] | None = None, start: float = 0.0) -> LLMResponse:
        latency_ms = (time.perf_counter() - start) * 1000 if start else 1.0
        return LLMResponse(
            content=content,
            tool_calls=tool_calls or [],
            provider=self.name,
            model=self.model,
            usage=TokenUsage(prompt_tokens=0, completion_tokens=0, total_tokens=0),
            latency_ms=latency_ms,
            estimated_cost_usd=None,
            finish_reason="tool_calls" if tool_calls else "stop",
        )

    def _call(self, name: str, arguments: dict[str, Any]) -> ToolCall:
        return ToolCall(id=f"demo_{uuid.uuid4().hex[:10]}", name=name, arguments=arguments)

    def _summarize_tool_results(self, turn_tools: list[Message]) -> str:
        """Build an honest plain-text summary strictly from real MCP tool JSON."""
        lines: list[str] = []
        saw_error = False
        for m in turn_tools:
            data = _safe_json(m.content)
            if "error" in data:
                saw_error = True
                err = data["error"]
                msg = err.get("message") if isinstance(err, dict) else str(err)
                lines.append(f"Blocked/Error ({m.name}): {msg}")
                rec = data.get("recovery")
                if isinstance(rec, dict) and rec.get("alternatives"):
                    lines.append(
                        f"Genie Recovery found {len(rec['alternatives'])} safe alternative(s) "
                        "preserving your rules (nothing was changed in your cart)."
                    )
                continue
            if m.name == "search_restaurants":
                items = data.get("items") or []
                total = data.get("total", len(items))
                if not items:
                    lines.append("No open restaurants matched your filters in the dataset.")
                else:
                    top_names = ", ".join(f"{r['name']} ({r['id']}, ★{r['rating']})" for r in items[:3])
                    lines.append(f"Found {total} open matching restaurant(s). Top results: {top_names}.")
                    lines.append("You can ask me to show a menu (e.g., \"show menu for R001\").")
            elif m.name == "get_menu":
                rest = data.get("restaurant") or {}
                dishes = data.get("dishes") or []
                status_txt = "Open" if rest.get("is_open", True) else "CLOSED (cannot order)"
                lines.append(
                    f"Menu for {rest.get('name', rest.get('id', 'restaurant'))} [{status_txt}] — "
                    f"{len(dishes)} matching dish(es) shown."
                )
                if dishes:
                    sample = ", ".join(f"{d['name']} ({d['id']}, ₹{d['price']})" for d in dishes[:3])
                    lines.append(f"Top matches: {sample}.")
                    lines.append(
                        "Safety note: allergen checks use listed dataset tags only; full ingredient "
                        "lists and kitchen cross-contact information are unavailable."
                    )
            elif m.name in ("add_to_cart", "update_cart_item", "remove_from_cart", "swap_cart_item", "view_cart"):
                items = data.get("items") or []
                total = data.get("total_inr", 0)
                budget = data.get("budget_inr")
                if not items:
                    lines.append("Your cart is currently empty.")
                else:
                    summary = ", ".join(f"{it['quantity']}× {it['dish_name']} (₹{it['line_total_inr']})" for it in items)
                    budget_note = f" | Remaining budget: ₹{budget - total}" if budget is not None else ""
                    lines.append(f"Cart v{data.get('version', 1)}: {summary}. Total: ₹{total}{budget_note}.")
                    if data.get("estimated_eta_minutes") is not None:
                        lines.append(f"Estimated ETA: {data['estimated_eta_minutes']} min (simulated).")
            elif m.name == "preview_order":
                hv = data.get("requires_high_value_approval")
                hv_note = " Extra high-value approval is required because the total exceeds ₹2,000." if hv else ""
                lines.append(
                    f"Order preview ready (simulated total: ₹{data.get('total_inr')}, "
                    f"ETA: {data.get('estimated_eta_minutes')} min).{hv_note} "
                    "Please use the trusted approval card above to confirm or reject — Demo Mode cannot self-approve."
                )
            elif m.name == "track_order":
                lines.append(
                    f"Order {str(data.get('order_id', ''))[:8]} status: {data.get('status')} "
                    f"(simulated ETA: {data.get('eta_minutes')} min, can_cancel={data.get('can_cancel')})."
                )
            elif m.name == "cancel_order":
                lines.append(data.get("message") or "Cancellation approval card shown. Confirm explicitly to cancel.")
            elif m.name == "place_order":
                lines.append(data.get("message") or "Explicit human approval is required before placing any order.")

        if not lines:
            lines.append("Done.")
        if saw_error:
            lines.append("All backend safety and budget guardrails remain strictly enforced.")
        return f"{DEMO_BANNER}\n" + "\n".join(lines)

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        start = time.perf_counter()
        turn_tools = _last_turn_tool_messages(messages)
        if turn_tools:
            # We already executed real MCP tool(s) this turn — summarize them honestly!
            return self._reply(self._summarize_tool_results(turn_tools), start=start)

        user_messages = [m.content for m in messages if m.role == "user"]
        text = user_messages[-1].strip() if user_messages else ""
        lower = text.lower()
        ctx = _collect_recent_context(messages)
        profile_city = _extract_profile_city(messages)
        profile_diet = _extract_profile_diet(messages)

        # 1. Track order
        uuid_match = re.search(
            r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
            lower,
        )
        if re.search(r"\b(track|where is my order|order status)\b", lower):
            if uuid_match:
                return self._reply("", [self._call("track_order", {"order_id": uuid_match.group(1)})], start)
            return self._reply(
                f"{DEMO_BANNER}\nWhich order would you like to track? Please share the order ID "
                "(or check the My Orders page).",
                start=start,
            )

        # 2. Cancel order (always routes through approval gate in orchestrator!)
        if re.search(r"\bcancel\b", lower):
            if uuid_match:
                return self._reply(
                    "",
                    [self._call("cancel_order", {"order_id": uuid_match.group(1), "reason": "Requested via chat"})],
                    start,
                )
            return self._reply(
                f"{DEMO_BANNER}\nTo request a cancellation, please share the order ID "
                "(or use Request Cancellation in My Orders). Explicit confirmation is always required.",
                start=start,
            )

        # 3. Preview / place order (never self-approves!)
        if re.search(r"\b(preview|checkout|place (my )?order|final order|confirm order|buy now)\b", lower):
            return self._reply("", [self._call("preview_order", {})], start)

        # 4. Show cart / remaining budget (skip when sentence is adding/removing/swapping!)
        if re.search(r"\b(show (my )?cart|view cart|remaining budget|how much left|budget left)\b", lower) or (
            re.search(r"\bmy cart\b", lower)
            and not re.search(r"\b(add|put|order|remove|drop|delete|replace|swap|update)\b", lower)
        ):
            return self._reply("", [self._call("view_cart", {})], start)

        # 5. Swap / cheaper option
        if re.search(r"\b(replace|swap|cheaper|less expensive)\b", lower):
            cart = ctx.get("cart")
            dishes = ctx.get("dishes") or []
            if not cart or not cart.get("items"):
                return self._reply(
                    f"{DEMO_BANNER}\nYour cart is empty right now, so there is nothing to replace yet. "
                    "Try searching for restaurants or viewing a menu first.",
                    start=start,
                )
            old_item = cart["items"][0]
            cheaper = sorted(
                [d for d in dishes if d.get("id") != old_item["dish_id"] and d.get("price", 99999) < old_item["unit_price_inr"]],
                key=lambda x: x.get("price", 99999),
            )
            if cheaper:
                return self._reply(
                    "",
                    [
                        self._call(
                            "swap_cart_item",
                            {
                                "old_dish_id": old_item["dish_id"],
                                "new_dish_id": cheaper[0]["id"],
                                "quantity": old_item["quantity"],
                            },
                        )
                    ],
                    start,
                )
            return self._reply(
                f"{DEMO_BANNER}\nI didn't find a cheaper alternative in the last loaded menu. "
                "Ask me to show the restaurant's menu first so I can pick an exact verified dish.",
                start=start,
            )

        # 6. Remove / decrease item
        if re.search(r"\b(remove|decrease|drop|delete)\b", lower):
            cart = ctx.get("cart")
            if not cart or not cart.get("items"):
                return self._reply(f"{DEMO_BANNER}\nYour cart is already empty.", start=start)
            target_idx = 1 if ("second" in lower and len(cart["items"]) > 1) else 0
            target_item = cart["items"][target_idx]
            if re.search(r"\bone\b", lower) and target_item["quantity"] > 1:
                return self._reply(
                    "",
                    [
                        self._call(
                            "update_cart_item",
                            {"dish_id": target_item["dish_id"], "quantity": target_item["quantity"] - 1},
                        )
                    ],
                    start,
                )
            return self._reply(
                "",
                [self._call("remove_from_cart", {"dish_id": target_item["dish_id"]})],
                start,
            )

        # 7. Add dish to cart (explicit dish ID or reference resolution)
        dish_id_match = re.search(r"\b(D\d{4})\b", text, re.IGNORECASE)
        if re.search(r"\b(add|order|put)\b", lower) and (
            dish_id_match
            or re.search(r"\b(first|second|that dish|another|it)\b", lower)
        ):
            qty = 1
            if re.search(r"\btwo\b", lower):
                qty = 2
            elif re.search(r"\bthree\b", lower):
                qty = 3
            else:
                num_match = re.search(r"\b(?:add|order)\s+(\d{1,2})\b", lower)
                if num_match:
                    qty = max(1, min(50, int(num_match.group(1))))

            chosen_id = dish_id_match.group(1).upper() if dish_id_match else None
            if not chosen_id and ctx["dishes"]:
                idx = 1 if ("second" in lower and len(ctx["dishes"]) > 1) else 0
                chosen_id = ctx["dishes"][idx]["id"]
            elif not chosen_id and ctx["cart"] and ctx["cart"].get("items"):
                chosen_id = ctx["cart"]["items"][0]["dish_id"]

            if chosen_id:
                return self._reply("", [self._call("add_to_cart", {"dish_id": chosen_id, "quantity": qty})], start)
            return self._reply(
                f"{DEMO_BANNER}\nWhich dish would you like to add? Ask me to show a restaurant menu "
                "(e.g., \"show menu for R001\") or specify a dish ID like D0001.",
                start=start,
            )

        # 8. Show menu (explicit R### or last restaurant)
        rest_id_match = re.search(r"\b(R\d{3})\b", text, re.IGNORECASE)
        if re.search(r"\bmenu\b", lower) or rest_id_match:
            target_rest = rest_id_match.group(1).upper() if rest_id_match else ctx["restaurant_id"]
            if target_rest:
                args: dict[str, Any] = {"restaurant_id": target_rest}
                diet = _extract_diet(lower) or profile_diet
                if diet:
                    args["diet"] = diet
                if "jain" in lower:
                    args["jain_friendly"] = True
                allergens = _extract_allergens(lower)
                if allergens:
                    args["exclude_allergens"] = allergens
                max_price = _extract_int(r"(?:under|below|max|less than)\s*(?:₹|rs\.?|inr)?\s*(\d{2,5})", lower)
                if max_price:
                    args["max_price"] = max_price
                return self._reply("", [self._call("get_menu", args)], start)
            return self._reply(
                f"{DEMO_BANNER}\nWhich restaurant's menu should I show? Try \"show menu for R001\" "
                "or ask me to search restaurants first.",
                start=start,
            )

        # 9. Restaurant / food search
        if re.search(
            r"\b(find|show|search|recommend|suggest|restaurants?|food|meal|lunch|dinner|breakfast|dishes?|spicy|jain|veg|vegetarian|non-?veg|rated|quick|fast)\b",
            lower,
        ):
            args = {"only_open": True}
            city = _extract_city(text) or profile_city
            if city:
                args["city"] = city
            cuisine = _extract_cuisine(text)
            if cuisine:
                args["cuisine"] = cuisine
            diet = _extract_diet(lower) or profile_diet
            if diet:
                args["diet"] = diet
            if "jain" in lower:
                args["jain_friendly"] = True
            allergens = _extract_allergens(lower)
            if allergens:
                args["exclude_allergens"] = allergens
            max_price = _extract_int(r"(?:under|below|max|less than|within)\s*(?:₹|rs\.?|inr)\s*(\d{2,5})", lower)
            if max_price is None:
                max_price = _extract_int(r"(?:under|below|max|less than)\s*(\d{2,5})(?!\s*(?:min|minute))", lower)
            if max_price:
                args["max_price"] = max_price
            if re.search(r"\b(high(ly)? rated|top rated|best)\b", lower):
                args["min_rating"] = 4.5
            max_eta = _extract_int(r"(?:within|under|in)\s*(\d{1,3})\s*(?:min|mins|minute|minutes)", lower)
            if max_eta:
                args["max_eta_minutes"] = max_eta
            elif re.search(r"\b(quick|fast)\b", lower):
                args["max_eta_minutes"] = 35
            if re.search(r"\b(mild|not spicy|less spicy)\b", lower):
                args["max_spice_level"] = 2
            elif re.search(r"\bspicy\b", lower):
                args["max_spice_level"] = 5
            return self._reply("", [self._call("search_restaurants", args)], start)

        # 10. Honest fallback for unsupported or ambiguous requests
        return self._reply(
            f"{DEMO_BANNER}\nI'm running in deterministic Demo Mode (no external AI API key connected). "
            "I couldn't safely interpret that specific request. Try one of:\n"
            "- \"Find vegetarian food under ₹500\"\n"
            "- \"Find restaurants in Hyderabad\"\n"
            "- \"Show menu for R001\"\n"
            "- \"Add the first dish to my cart\"\n"
            "- \"Show my cart\" or \"Preview my order\"\n"
            "- \"Remember that I prefer spicy food\" or \"What do you remember?\"\n"
            "- \"Optimize a meal within ₹500\" or \"Compare R001 and R002\"\n"
            "You can also connect your own Gemini, Groq, or OpenRouter key in **Genie AI Connect**.",
            start=start,
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[ToolDef] | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[StreamEvent]:
        resp = await self.generate(messages, tools=tools, temperature=temperature)
        if resp.content:
            yield StreamEvent(type="text", provider=self.name, model=self.model, text=resp.content)
        for tc in resp.tool_calls:
            yield StreamEvent(type="tool_call", provider=self.name, model=self.model, tool_call=tc)
        yield StreamEvent(type="done", provider=self.name, model=self.model, response=resp)
