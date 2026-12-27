"""Read-only inspector for the official Twiggy Genie v1 dataset."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATASET_DIR = ROOT_DIR / "twiggy_genie_v1"


def inspect_dataset(dataset_dir: Path = DATASET_DIR) -> None:
    """Print filenames, field names, counts, and foreign-key integrity."""
    restaurants_json = dataset_dir / "restaurants.json"
    restaurants_csv = dataset_dir / "restaurants.csv"
    dishes_json = dataset_dir / "dishes.json"
    dishes_csv = dataset_dir / "dishes.csv"
    intents_json = dataset_dir / "intents.json"

    with restaurants_json.open(encoding="utf-8") as f:
        restaurants = json.load(f)
    with dishes_json.open(encoding="utf-8") as f:
        dishes = json.load(f)
    with intents_json.open(encoding="utf-8") as f:
        intents = json.load(f)

    with restaurants_csv.open(encoding="utf-8") as f:
        rest_csv_cols = csv.DictReader(f).fieldnames
    with dishes_csv.open(encoding="utf-8") as f:
        dish_csv_cols = csv.DictReader(f).fieldnames

    r_ids = {r["id"] for r in restaurants}
    orphan_count = sum(1 for d in dishes if d["restaurant_id"] not in r_ids)
    dishes_per_rest = Counter(d["restaurant_id"] for d in dishes)

    print(f"Dataset directory: {dataset_dir}")
    print(f"restaurants.json: {len(restaurants)} records | fields: {list(restaurants[0].keys())}")
    print(f"restaurants.csv columns: {rest_csv_cols}")
    print(f"dishes.json: {len(dishes)} records | fields: {list(dishes[0].keys())}")
    print(f"dishes.csv columns: {dish_csv_cols}")
    print(f"intents.json: {len(intents)} records | fields: {list(intents[0].keys())}")
    print(f"Relationship dishes.restaurant_id -> restaurants.id | orphans: {orphan_count}")
    print(f"Dishes per restaurant distribution: {dict(Counter(dishes_per_rest.values()))}")
    print(f"Closed restaurants (is_open=false): {sum(1 for r in restaurants if not r['is_open'])}")


if __name__ == "__main__":
    inspect_dataset()
