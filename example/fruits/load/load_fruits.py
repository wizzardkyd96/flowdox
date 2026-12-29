"""Read the measured fruits.

Reads: the raw data
       fruits.csv  one line per fruit, with its name, length, width and weight
"""
import csv

from folders import DATA


def load_fruits():
    """Give one (name, length in mm, width in mm, weight in g) per fruit."""
    with open(DATA / "fruits.csv", encoding="utf-8", newline="") as f:
        return [(r["fruit"], float(r["length_mm"]), float(r["width_mm"]), float(r["weight_g"])) for r in csv.DictReader(f)]
