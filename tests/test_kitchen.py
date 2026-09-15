from __future__ import annotations

from kitchen import KitchenStore, parse_item_lines
from domains import DomainHub
from tools import ToolDispatcher


def test_parse_item_lines():
    items = parse_item_lines("2 Eggs\nMilk\n- Oat milk\n")
    names = [i["name"] for i in items]
    assert "Eggs" in names[0]
    assert items[0]["qty"] == 2.0
    assert "Milk" in names


def test_pantry_out_and_import(tmp_path):
    store = KitchenStore(tmp_path / "kitchen.json")
    store.pantry_update("Eggs", 12, "count")
    assert "have" in store.pantry_list("have")
    store.pantry_out("eggs")
    listed = store.pantry_list("out")
    assert "Eggs" in listed
    assert "out" in listed
    msg = store.import_order(text="3 Oat milk\nButter", store="Marianos", date="2026-09-01")
    assert "imported 2" in msg
    have = store.pantry_list("have")
    assert "Oat milk" in have
    assert "Butter" in have


def test_recipes_suggest_uses_stock(tmp_path):
    store = KitchenStore(tmp_path / "kitchen.json")
    store.pantry_update("pasta", 1)
    store.pantry_update("tomato", 1)
    store.recipe_save(
        "Pasta night",
        body="Boil pasta",
        ingredients="pasta, tomato, basil",
    )
    store.recipe_save("Pie", body="bake", ingredients="apples, flour")
    text = store.recipe_suggest()
    assert "Pasta night" in text
    assert "basil" in text


def test_kitchen_tools_via_hub(tmp_path):
    hub = DomainHub(state_dir=tmp_path)
    dispatcher = ToolDispatcher(embed_fn=lambda text: [1.0], hub=hub)
    dispatcher.dispatch("pantry_update", {"name": "rice", "qty": 1})
    out = dispatcher.dispatch("pantry_list", {})
    assert "rice" in out
