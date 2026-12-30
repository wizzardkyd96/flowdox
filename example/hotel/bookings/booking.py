"""Book a room for a guest."""
from bookings.free_rooms import find_room
from bookings.guest import greet
from bookings.stay import stay_price
from rooms.key import make_key


def book(name, beds, nights):
    """Find a room, hand over the key and remember the price."""
    room = find_room(beds)
    print(f"{greet(name)}, here is {make_key(room)}")
    return {"room": room, "price": stay_price(room, nights)}
