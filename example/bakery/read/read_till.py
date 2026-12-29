"""Read what the till has recorded.

Reads: data files
       data/till.csv  one line per sale, with day, item and pieces
"""
import csv

from folders import DATA


def read_till():
    """Give one (day, item, pieces) per line of the till."""
    with open(DATA / "till.csv", encoding="utf-8") as f:
        return [(r["day"], r["item"], int(r["pieces"])) for r in csv.DictReader(f)]
