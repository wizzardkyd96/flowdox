"""Clean the rooms."""
from rooms.key import make_key


def clean(room):
    """Clean one room, with its key."""
    print(f"cleaned with {make_key(room)}")
