"""Know what a room costs."""
from rooms.room import ROOMS

PER_BED = 40


def room_price(room):
    """Give the price of a room for one night."""
    return ROOMS[room] * PER_BED
