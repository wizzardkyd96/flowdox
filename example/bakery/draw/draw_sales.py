"""Draw the sold pieces of each day and mark the best day.

Reads: sold.json (written by count/count_sales.py)
       best.json (written by compare/best_day.py)
"""
import json

from folders import RESULTS


def main():
    """Print one bar per day."""
    sold = json.loads((RESULTS / "sold.json").read_text(encoding="utf-8"))
    best = json.loads((RESULTS / "best.json").read_text(encoding="utf-8"))
    for day, pieces in sold.items():
        print(f"{day:10} {'#' * (pieces // 2)} {pieces}{'  best day' if day == best else ''}")


if __name__ == "__main__":
    main()
