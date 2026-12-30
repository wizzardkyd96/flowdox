"""Know the rooms of the hotel."""

ROOMS = {1: 1, 2: 2, 3: 2, 4: 4}                           # number of the room: beds


def rooms_with(beds):
    """List the rooms with enough beds, the smallest first."""
    return sorted((n for n, size in ROOMS.items() if size >= beds), key=lambda n: ROOMS[n])
