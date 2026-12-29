"""Run all scripts of the bakery, step by step."""
from compare import best_day, waste
from count import count_leftovers, count_sales
from draw import draw_sales, draw_waste

if __name__ == "__main__":
    for script in (count_sales, count_leftovers, best_day, waste, draw_sales, draw_waste):
        script.main()
