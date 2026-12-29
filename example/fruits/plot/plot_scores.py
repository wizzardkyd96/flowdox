"""Draw how good each model is.

Reads: scores.json (written by evaluate/evaluate_models.py)
"""
import json

from folders import RESULTS


def main():
    """Print one bar per model."""
    for model, percent in json.loads((RESULTS / "scores.json").read_text(encoding="utf-8")).items():
        print(f"{model:10} {'#' * round(percent / 5)} {percent:.0f} %")


if __name__ == "__main__":
    main()
