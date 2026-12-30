"""Write the bill."""
from bills.total import total
from kitchen.menu import MENU


def print_bill(booking, order):
    """Print the room, every dish and the total."""
    print(f"room {booking['room']:<10} {booking['price']:>7.2f}")
    for dish, price in order.items():
        print(f"{dish:15} {price:>7.2f}")
    print(f"{'total':15} {total([booking['price'], *order.values()]):>7.2f}")
    print(f"Next time, try one of our {len(MENU)} dishes again.")
