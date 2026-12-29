"""Add up the sold pieces of each day.

Reads: the lines of the till (from read/read_till.py)
Saves: sold.json  sold pieces per day
"""
import json

from folders import RESULTS
from read.read_till import read_till


def main():
    """Save the sold pieces per day."""
    sold = {}
    for day, _, pieces in read_till():
        sold[day] = sold.get(day, 0) + pieces
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "sold.json").write_text(json.dumps(sold), encoding="utf-8")


if __name__ == "__main__":
    main()
