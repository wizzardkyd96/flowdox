"""Find the rooms that are free."""
from rooms.room import rooms_with

TAKEN = {2}


def find_room(beds):
    """Give the smallest free room with enough beds."""
    return next(room for room in rooms_with(beds) if room not in TAKEN)
