"""Train a model that remembers the average fruit of each kind (nearest centroid classifier).

Reads: features.json (written by features/extract_features.py)
Saves: average.json  the trained model, one average fruit per kind
"""
import json
from math import dist
from statistics import mean

from folders import RESULTS


def predict_average(model, features):
    """Name the kind whose average fruit is closest."""
    return min(model, key=lambda name: dist(model[name], features))


def main():
    """Train the model and save it."""
    fruits = json.loads((RESULTS / "features.json").read_text(encoding="utf-8"))["train"]
    model = {name: [mean(x) for x in zip(*(f for n, f in fruits if n == name))] for name in sorted({n for n, _ in fruits})}
    (RESULTS / "average.json").write_text(json.dumps(model), encoding="utf-8")


if __name__ == "__main__":
    main()
