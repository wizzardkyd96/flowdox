"""Print a receipt."""
from prices import total


def main():
    """Print the total of one order."""
    print(total(["tea", "cake", None]))


def forgotten():
    return 1


if __name__ == "__main__":
    main()
