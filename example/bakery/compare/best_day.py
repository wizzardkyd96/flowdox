"""Find the day with the most sold pieces.

Reads: sold.json (written by count/count_sales.py)
Saves: best.json  name of the day with the most sold pieces
"""
import json

from folders import RESULTS


def main():
    """Save the name of the best day."""
    sold = json.loads((RESULTS / "sold.json").read_text(encoding="utf-8"))
    (RESULTS / "best.json").write_text(json.dumps(max(sold, key=sold.get)), encoding="utf-8")


if __name__ == "__main__":
    main()
