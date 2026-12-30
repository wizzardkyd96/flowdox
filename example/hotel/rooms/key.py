"""Make the keys."""
from rooms.room import ROOMS


def make_key(room):
    """Give the text on the key of a room."""
    if room not in ROOMS:
        raise ValueError(f"there is no room {room}")
    return f"key-{room:02}"
