"""Work out how round and how heavy each fruit is.

Reads: the fruits (from load/load_fruits.py)
Saves: features.json  roundness and weight of every fruit, split into fruits to train and to test
"""
import json

from folders import RESULTS
from load.load_fruits import load_fruits

TEST_EVERY = 4                                             # every 4th fruit is kept for the test


def main():
    """Save the features of all fruits."""
    out = {"train": [], "test": []}
    for i, (name, length, width, weight) in enumerate(load_fruits()):
        out["train" if i % TEST_EVERY else "test"].append([name, [width / length, weight / 100]])
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "features.json").write_text(json.dumps(out), encoding="utf-8")


if __name__ == "__main__":
    main()
