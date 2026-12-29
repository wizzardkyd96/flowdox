"""Test both models on the fruits that were kept back.

Reads: features.json (written by features/extract_features.py)
       average.json (written by train/train_average.py)
       neighbours.json (written by train/train_neighbours.py)
Saves: scores.json  share of the test fruits each model named right, in percent
"""
import json

from folders import RESULTS
from train.train_average import predict_average
from train.train_neighbours import predict_neighbours


def main():
    """Save the score of each model."""
    read = lambda name: json.loads((RESULTS / name).read_text(encoding="utf-8"))
    test, scores = read("features.json")["test"], {}
    for title, model, predict in (("average", read("average.json"), predict_average), ("neighbours", read("neighbours.json"), predict_neighbours)):
        scores[title] = 100 * sum(predict(model, features) == name for name, features in test) / len(test)
    (RESULTS / "scores.json").write_text(json.dumps(scores), encoding="utf-8")


if __name__ == "__main__":
    main()
