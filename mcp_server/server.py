"""MCP server with the hostel tools (booking + kitchen).

Business rules live here, not in prompts. guest_id and room are always
supplied by the agent runtime from the session context, never by the model.

Run standalone with:  python -m mcp_server.server
"""
from datetime import datetime

from mcp.server.fastmcp import FastMCP

from mcp_server import store

mcp = FastMCP("sunrise-hostel", log_level="WARNING")

TIME_FORMAT = "%Y-%m-%d %H:%M"


def fail(message):
    return {"ok": False, "error": message}


def parse_time(text):
    """Empty -> now. Accepts 'YYYY-MM-DD HH:MM' or just 'HH:MM' (today)."""
    text = (text or "").strip()
    if not text:
        return store.now()
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    try:
        t = datetime.strptime(text, "%H:%M").time()
        return datetime.combine(store.now().date(), t)
    except ValueError:
        return None


def find_booking(guests, guest_id, room):
    for g in guests:
        if g["id"] == guest_id and g["room"] == room:
            return g
    return None


def meal_at(when):
    hours = store.load("kitchen_hours.json")
    hhmm = when.strftime("%H:%M")
    for meal, h in hours.items():
        if h["open"] <= hhmm < h["close"]:
            return meal
    return None


def hours_text():
    hours = store.load("kitchen_hours.json")
    return ", ".join(f"{m} {h['open']}-{h['close']}" for m, h in hours.items())


# ---------------- booking tools ----------------

@mcp.tool()
def get_my_booking(guest_id: str, room: str) -> dict:
    """Get the logged-in guest's booking: room, check-in date, checkout date and status."""
    booking = find_booking(store.load("guests.json"), guest_id, room)
    if not booking:
        return fail("No booking found for this guest.")
    return {"ok": True, "booking": booking}


@mcp.tool()
def request_checkin(guest_id: str, room: str) -> dict:
    """Check the guest in. Needs guest approval. Only works for a booked stay that has started."""
    guests = store.load("guests.json")
    booking = find_booking(guests, guest_id, room)
    if not booking:
        return fail("No booking found for this guest.")
    if booking["status"] == "checked-in":
        return fail("The guest is already checked in.")
    if booking["status"] == "checked-out":
        return fail("This stay is already checked out.")

    today = store.now().date().isoformat()
    if today < booking["check_in"]:
        return fail(f"Check-in is not possible before {booking['check_in']}.")
    if today > booking["checkout"]:
        return fail(f"This booking ended on {booking['checkout']}.")

    booking["status"] = "checked-in"
    store.save("guests.json", guests)
    return {"ok": True, "message": f"Room {room} is now checked in."}


@mcp.tool()
def request_checkout(guest_id: str, room: str, time: str = "") -> dict:
    """Check the guest out now, or schedule checkout for a later time.
    time: 'YYYY-MM-DD HH:MM', leave empty for right now. Needs guest approval."""
    when = parse_time(time)
    if when is None:
        return fail("Could not read the time. Use YYYY-MM-DD HH:MM.")

    guests = store.load("guests.json")
    booking = find_booking(guests, guest_id, room)
    if not booking:
        return fail("No booking found for this guest.")
    if booking["status"] == "booked":
        return fail("The guest has not checked in yet, so there is nothing to check out.")
    if booking["status"] == "checked-out":
        return fail("This stay is already checked out.")

    now = store.now()
    if when < now:
        return fail("That time is in the past.")
    if when.date().isoformat() > booking["checkout"]:
        return fail(f"The booking ends on {booking['checkout']}, checkout cannot be later than that.")

    if when == now:
        booking["status"] = "checked-out"
        message = f"Room {room} is checked out."
    else:
        booking["scheduled_checkout"] = when.strftime(TIME_FORMAT)
        message = f"Checkout for room {room} is scheduled for {when.strftime(TIME_FORMAT)}."
    store.save("guests.json", guests)
    return {"ok": True, "message": message}


# ---------------- kitchen tools ----------------

@mcp.tool()
def get_menu() -> dict:
    """List the menu with price (INR), allergens and how many are left in stock."""
    items = store.load("menu.json")
    for item in items:
        item["in_stock"] = item["stock"] > 0
    return {"ok": True, "items": items}


@mcp.tool()
def kitchen_status(time: str = "") -> dict:
    """Is the kitchen open? time: 'YYYY-MM-DD HH:MM' or 'HH:MM', empty means right now."""
    when = parse_time(time)
    if when is None:
        return fail("Could not read the time. Use YYYY-MM-DD HH:MM.")
    meal = meal_at(when)
    return {
        "ok": True,
        "time": when.strftime(TIME_FORMAT),
        "open": meal is not None,
        "serving": meal,
        "hours": hours_text(),
    }


@mcp.tool()
def place_order(guest_id: str, room: str, items: dict[str, int], deliver_at: str = "") -> dict:
    """Place a room-service order for the guest's room. Needs guest approval.
    items: menu item id -> quantity, e.g. {"coffee": 2}.
    deliver_at: 'YYYY-MM-DD HH:MM', empty means as soon as possible."""
    booking = find_booking(store.load("guests.json"), guest_id, room)
    if not booking:
        return fail("No booking found for this guest.")
    if booking["status"] != "checked-in":
        return fail("Room service is only available to guests who are checked in.")

    when = parse_time(deliver_at)
    if when is None:
        return fail("Could not read the delivery time. Use YYYY-MM-DD HH:MM.")
    if when < store.now():
        return fail("The delivery time is in the past.")
    if meal_at(when) is None:
        return fail(f"The kitchen is closed at {when.strftime(TIME_FORMAT)}. Hours: {hours_text()}.")
    if not items:
        return fail("The order has no items.")

    menu = store.load("menu.json")
    by_id = {m["id"]: m for m in menu}
    lines = []
    for item_id, qty in items.items():
        item = by_id.get(item_id)
        if not item:
            return fail(f"'{item_id}' is not on the menu.")
        if not isinstance(qty, int) or qty < 1:
            return fail(f"Bad quantity for {item['name']}.")
        if item["stock"] == 0:
            return fail(f"{item['name']} is out of stock.")
        if item["stock"] < qty:
            return fail(f"Only {item['stock']} {item['name']} left.")
        lines.append({"id": item_id, "name": item["name"], "qty": qty, "price": item["price"]})

    # all checks passed, now change state
    for line in lines:
        by_id[line["id"]]["stock"] -= line["qty"]
    store.save("menu.json", menu)

    orders = store.load("orders.json")
    order = {
        "order_id": f"ORD-{len(orders) + 1:03d}",
        "room": room,
        "items": lines,
        "total": sum(l["qty"] * l["price"] for l in lines),
        "deliver_at": when.strftime(TIME_FORMAT),
        "placed_at": store.now().strftime(TIME_FORMAT),
    }
    orders.append(order)
    store.save("orders.json", orders)
    return {"ok": True, "order": order}


if __name__ == "__main__":
    mcp.run()
