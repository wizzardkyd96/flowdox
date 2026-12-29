"""Run all scripts of the example, step by step."""
from evaluate import evaluate_models
from features import extract_features
from plot import plot_features, plot_scores
from train import train_average, train_neighbours

if __name__ == "__main__":
    for script in (extract_features, train_average, train_neighbours, evaluate_models, plot_features, plot_scores):
        script.main()
