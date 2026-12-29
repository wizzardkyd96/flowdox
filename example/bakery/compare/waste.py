"""Work out which share of the baked pieces was left over.

Reads: sold.json (written by count/count_sales.py)
       left.json (written by count/count_leftovers.py)
Saves: waste.json  share left over per day, in percent
"""
import json

from folders import RESULTS


def main():
    """Save the share left over per day, in percent."""
    sold = json.loads((RESULTS / "sold.json").read_text(encoding="utf-8"))
    left = json.loads((RESULTS / "left.json").read_text(encoding="utf-8"))
    share = {day: round(100 * left[day] / (sold[day] + left[day])) for day in sold}
    (RESULTS / "waste.json").write_text(json.dumps(share), encoding="utf-8")


if __name__ == "__main__":
    main()
