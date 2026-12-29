"""Train a model that remembers every fruit and asks the closest ones (k nearest neighbours).

Reads: features.json (written by features/extract_features.py)
Saves: neighbours.json  the trained model, all fruits it learned from
"""
import json
from math import dist
from statistics import mode

from folders import RESULTS

NEIGHBOURS = 3


def predict_neighbours(model, features):
    """Name the kind that is most common among the closest fruits."""
    return mode(name for name, _ in sorted(model, key=lambda fruit: dist(fruit[1], features))[:NEIGHBOURS])


def main():
    """Train the model and save it."""
    fruits = json.loads((RESULTS / "features.json").read_text(encoding="utf-8"))["train"]
    (RESULTS / "neighbours.json").write_text(json.dumps(fruits), encoding="utf-8")


if __name__ == "__main__":
    main()
