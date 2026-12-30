"""Open the hotel for one evening: a guest arrives, eats and pays."""
from bills.bill import print_bill
from bookings.booking import book
from kitchen.order import take_order
from rooms.cleaning import clean


def main():
    """Play the evening of one guest."""
    booking = book("Ada", beds=2, nights=3)
    order = take_order(["soup", "bread"])
    print_bill(booking, order)
    clean(booking["room"])


if __name__ == "__main__":
    main()
