"""Add up the pieces that were left over each day.

Reads: data files, opened here and not by a script of step 1
       data/leftovers.csv  one line per item and day, with the pieces left over
Saves: left.json  pieces left over per day
"""
import csv
import json

from folders import DATA, RESULTS


def main():
    """Save the pieces left over per day."""
    left = {}
    with open(DATA / "leftovers.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            left[r["day"]] = left.get(r["day"], 0) + int(r["pieces"])
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "left.json").write_text(json.dumps(left), encoding="utf-8")


if __name__ == "__main__":
    main()
