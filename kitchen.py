"""Pantry, recipes, and grocery order import. Local JSON only."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from paths import KITCHEN_PATH
from store import JsonStore, StoreError

PANTRY_UPDATE_TOOL = {
    "type": "function",
    "function": {
        "name": "pantry_update",
        "description": "Add or set a pantry item (what you have in the house).",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "qty": {"type": "number", "description": "Quantity on hand"},
                "unit": {"type": "string", "description": "e.g. count, gal, lb"},
            },
            "required": ["name"],
        },
    },
}

PANTRY_OUT_TOOL = {
    "type": "function",
    "function": {
        "name": "pantry_out",
        "description": "Mark an item as out / gone. Call this when the user says they are out of something.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
}

PANTRY_LIST_TOOL = {
    "type": "function",
    "function": {
        "name": "pantry_list",
        "description": "List pantry items. status may be have, out, or all (default all).",
        "parameters": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "have, out, or all"},
            },
        },
    },
}

IMPORT_ORDER_TOOL = {
    "type": "function",
    "function": {
        "name": "import_order",
        "description": (
            "Import grocery line items into the pantry (from chat, a pasted receipt, "
            "or mail MCP text). Does not log into a grocery store. "
            "Pass items as a list of {name, qty, unit} or a text blob with one item per line."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "store": {"type": "string", "description": "Store or source label, e.g. Marianos"},
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "text": {
                    "type": "string",
                    "description": "Raw receipt or email body, one item per line",
                },
                "items": {
                    "type": "array",
                    "items": {"type": "object"},
                    "description": "Structured line items with name and optional qty/unit",
                },
            },
        },
    },
}

RECIPE_SAVE_TOOL = {
    "type": "function",
    "function": {
        "name": "recipe_save",
        "description": "Save a recipe the user likes.",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "body": {"type": "string", "description": "Ingredients and steps"},
                "ingredients": {
                    "type": "string",
                    "description": "Comma-separated ingredient names for matching pantry stock",
                },
            },
            "required": ["title"],
        },
    },
}

RECIPE_LIST_TOOL = {
    "type": "function",
    "function": {
        "name": "recipe_list",
        "description": "List saved recipes.",
        "parameters": {"type": "object", "properties": {}},
    },
}

RECIPE_SUGGEST_TOOL = {
    "type": "function",
    "function": {
        "name": "recipe_suggest",
        "description": (
            "Suggest saved recipes that match current pantry stock. "
            "If none match, list what you have so you can search the web."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

KITCHEN_TOOLS = [
    PANTRY_UPDATE_TOOL,
    PANTRY_OUT_TOOL,
    PANTRY_LIST_TOOL,
    IMPORT_ORDER_TOOL,
    RECIPE_SAVE_TOOL,
    RECIPE_LIST_TOOL,
    RECIPE_SUGGEST_TOOL,
]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_name(name: str) -> str:
    return " ".join((name or "").strip().lower().split())


def parse_item_lines(text: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("-*").strip()
        if not line or line.lower().startswith(("order", "total", "subtotal", "thank")):
            continue
        qty = 1.0
        unit = "count"
        name = line
        if "x " in line[:8].lower() or (line[:1].isdigit() and " " in line):
            first, rest = line.split(None, 1)
            num = first.lower().rstrip("x")
            try:
                qty = float(num)
                name = rest
            except ValueError:
                name = line
        items.append({"name": name, "qty": qty, "unit": unit})
    return items


class KitchenStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(
            path if path is not None else KITCHEN_PATH,
            {"pantry": [], "recipes": [], "orders": []},
        )

    def _items(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        pantry = data.setdefault("pantry", [])
        if not isinstance(pantry, list):
            data["pantry"] = []
            return data["pantry"]
        return pantry

    def pantry_update(self, name: str, qty: Any = 1, unit: str = "count") -> str:
        key = _norm_name(name)
        if not key:
            return "pantry_update: name is empty."
        try:
            amount = float(qty if qty is not None else 1)
        except (TypeError, ValueError):
            amount = 1.0
        unit_s = (unit or "count").strip() or "count"

        def mut(data: Dict[str, Any]) -> None:
            pantry = self._items(data)
            for item in pantry:
                if _norm_name(str(item.get("name") or "")) == key:
                    item["qty"] = amount
                    item["unit"] = unit_s
                    item["status"] = "have"
                    item["updated"] = _now()
                    return
            pantry.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "name": name.strip(),
                    "qty": amount,
                    "unit": unit_s,
                    "status": "have",
                    "updated": _now(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "pantry_update error: {0}".format(exc)
        return "pantry: {0} set to {1} {2} (have).".format(name.strip(), amount, unit_s)

    def pantry_out(self, name: str) -> str:
        key = _norm_name(name)
        if not key:
            return "pantry_out: name is empty."
        found = {"n": 0}

        def mut(data: Dict[str, Any]) -> None:
            pantry = self._items(data)
            for item in pantry:
                if _norm_name(str(item.get("name") or "")) == key:
                    item["status"] = "out"
                    item["qty"] = 0
                    item["updated"] = _now()
                    found["n"] += 1
            if found["n"] == 0:
                pantry.append(
                    {
                        "id": uuid.uuid4().hex[:10],
                        "name": name.strip(),
                        "qty": 0,
                        "unit": "count",
                        "status": "out",
                        "updated": _now(),
                    }
                )
                found["n"] = 1

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "pantry_out error: {0}".format(exc)
        return "pantry: marked {0} out.".format(name.strip())

    def pantry_list(self, status: str = "all") -> str:
        try:
            pantry = list(self.store.read().get("pantry") or [])
        except StoreError as exc:
            return "pantry_list error: {0}".format(exc)
        want = (status or "all").strip().lower()
        lines = []
        for item in pantry:
            if not isinstance(item, dict):
                continue
            st = str(item.get("status") or "have")
            if want in ("have", "out") and st != want:
                continue
            lines.append(
                "- {0}: {1} {2} ({3})".format(
                    item.get("name"),
                    item.get("qty"),
                    item.get("unit") or "count",
                    st,
                )
            )
        if not lines:
            return "Pantry is empty."
        return "Pantry:\n" + "\n".join(lines)

    def import_order(
        self,
        items: Optional[List[Any]] = None,
        text: str = "",
        store: str = "",
        date: str = "",
    ) -> str:
        parsed: List[Dict[str, Any]] = []
        if isinstance(items, list):
            for raw in items:
                if isinstance(raw, dict) and raw.get("name"):
                    parsed.append(raw)
                elif isinstance(raw, str) and raw.strip():
                    parsed.append({"name": raw.strip(), "qty": 1, "unit": "count"})
        if not parsed and text:
            parsed = parse_item_lines(text)
        if not parsed:
            return "import_order: no line items."
        names = []
        for item in parsed:
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            self.pantry_update(name, item.get("qty", 1), str(item.get("unit") or "count"))
            names.append(name)

        def mut(data: Dict[str, Any]) -> None:
            orders = data.setdefault("orders", [])
            orders.append(
                {
                    "id": uuid.uuid4().hex[:10],
                    "store": (store or "").strip() or "unknown",
                    "date": (date or "").strip() or _now()[:10],
                    "items": names,
                    "imported": _now(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "import_order error: {0}".format(exc)
        return "imported {0} item(s) from {1}.".format(
            len(names), (store or "order").strip() or "order"
        )

    def recipe_save(self, title: str, body: str = "", ingredients: str = "") -> str:
        title_s = (title or "").strip()
        if not title_s:
            return "recipe_save: title is empty."
        ident = uuid.uuid4().hex[:10]

        def mut(data: Dict[str, Any]) -> None:
            recipes = data.setdefault("recipes", [])
            recipes.append(
                {
                    "id": ident,
                    "title": title_s,
                    "body": (body or "").strip(),
                    "ingredients": (ingredients or "").strip(),
                    "saved": _now(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "recipe_save error: {0}".format(exc)
        return "saved recipe {0}: {1}".format(ident, title_s)

    def recipe_list(self) -> str:
        try:
            recipes = list(self.store.read().get("recipes") or [])
        except StoreError as exc:
            return "recipe_list error: {0}".format(exc)
        if not recipes:
            return "No saved recipes."
        lines = []
        for item in recipes:
            if isinstance(item, dict):
                lines.append("- {0}: {1}".format(item.get("id"), item.get("title")))
        return "Saved recipes:\n" + "\n".join(lines)

    def recipe_suggest(self) -> str:
        try:
            data = self.store.read()
        except StoreError as exc:
            return "recipe_suggest error: {0}".format(exc)
        have = []
        for item in data.get("pantry") or []:
            if isinstance(item, dict) and str(item.get("status") or "have") == "have":
                have.append(_norm_name(str(item.get("name") or "")))
        have = [h for h in have if h]
        recipes = [r for r in (data.get("recipes") or []) if isinstance(r, dict)]
        if not recipes:
            stock = ", ".join(h for h in have) or "(empty pantry)"
            return "No saved recipes yet. Pantry now: {0}".format(stock)
        ranked = []
        for rec in recipes:
            ing = [
                _norm_name(part)
                for part in str(rec.get("ingredients") or "").split(",")
                if _norm_name(part)
            ]
            if not ing:
                ranked.append((0, rec, ing))
                continue
            hits = sum(1 for name in ing if any(name in h or h in name for h in have))
            ranked.append((hits / float(len(ing)), rec, ing))
        ranked.sort(key=lambda row: row[0], reverse=True)
        lines = ["Recipe ideas from saved list (best pantry match first):"]
        for score, rec, ing in ranked[:8]:
            missing = [name for name in ing if not any(name in h or h in name for h in have)]
            extra = ""
            if ing:
                extra = "; have {0:.0%} of named ingredients".format(score)
                if missing:
                    extra += "; missing: {0}".format(", ".join(missing[:6]))
            lines.append("- {0}{1}".format(rec.get("title"), extra))
        return "\n".join(lines)
