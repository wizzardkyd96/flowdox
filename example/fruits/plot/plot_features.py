"""Draw how round the fruits of each kind are.

Reads: features.json (written by features/extract_features.py)
"""
import json

from folders import RESULTS


def main():
    """Print one line per kind, with a mark for each fruit."""
    fruits = json.loads((RESULTS / "features.json").read_text(encoding="utf-8"))["train"]
    print("roundness from 0.5 (long) to 1.0 (round)")
    for kind in sorted({name for name, _ in fruits}):
        marks = {round((features[0] - 0.5) * 60) for name, features in fruits if name == kind}
        print(f"{kind:10} {''.join('o' if i in marks else '.' for i in range(31))}")


if __name__ == "__main__":
    main()
