"""Draw the share left over of each day.

Reads: waste.json (written by compare/waste.py)
"""
import json

from folders import RESULTS


def main():
    """Print one bar per day."""
    for day, share in json.loads((RESULTS / "waste.json").read_text(encoding="utf-8")).items():
        print(f"{day:10} {'#' * share} {share} %")


if __name__ == "__main__":
    main()
