"""Business rules in the MCP tools (the hard error cases)."""
from concierge import mcp_server
from concierge.mcp_server import (get_menu, get_my_booking, kitchen_status, place_order,
                                  request_checkin, request_checkout)


def test_booking_not_found():
    r = get_my_booking("G999", "999")
    assert r == {"ok": False, "error": "No booking found for this guest."}


def test_read_own_booking():
    r = get_my_booking("G101", "305")
    assert r["ok"] and r["booking"]["checkout"] == "2026-11-29"


def test_mock_data_has_required_cases():
    statuses = {g["status"] for g in mcp_server.load("guests.json")}
    assert {"booked", "checked-in", "checked-out"} <= statuses
    items = get_menu()["items"]
    assert any(i["stock"] == 0 for i in items)
    assert any("peanuts" in i["allergens"] for i in items)


def test_kitchen_open_and_closed(monkeypatch):
    assert kitchen_status()["open"] is True
    monkeypatch.setenv("HOSTEL_NOW", "2026-11-28T16:00")
    r = kitchen_status()
    assert r["open"] is False and r["serving"] is None


def test_order_refused_when_kitchen_closed(monkeypatch):
    monkeypatch.setenv("HOSTEL_NOW", "2026-11-28T16:00")
    r = place_order("G101", "305", {"coffee": 1})
    assert not r["ok"] and "closed" in r["error"]


def test_order_refused_when_out_of_stock():
    r = place_order("G101", "305", {"coffee": 1, "fruit_bowl": 1})
    assert r == {"ok": False, "error": "Fruit Bowl is out of stock."}
    assert mcp_server.load("orders.json") == []  # partial orders are not saved


def test_order_for_later_breakfast():
    r = place_order("G101", "305", {"masala_omelette": 1}, deliver_at="2026-11-29 07:00")
    assert r["ok"] and r["order"]["deliver_at"] == "2026-11-29 07:00"


def test_order_reduces_stock():
    place_order("G101", "305", {"veg_sandwich": 2})
    stock = {i["id"]: i["stock"] for i in mcp_server.load("menu.json")}
    assert stock["veg_sandwich"] == 8


def test_checkout_tomorrow_is_scheduled():
    r = request_checkout("G101", "305", "2026-11-29 07:00")
    assert r["ok"]
    g = get_my_booking("G101", "305")["booking"]
    assert g["scheduled_checkout"] == "2026-11-29 07:00"


def test_checkout_after_stay_ends_is_refused():
    r = request_checkout("G101", "305", "2026-12-03 10:00")
    assert not r["ok"]


def test_checkout_refused_for_checked_out_guest():
    assert not request_checkout("G103", "112")["ok"]


def test_checkin_refused_before_arrival():
    r = request_checkin("G104", "210")
    assert not r["ok"] and "2026-12-02" in r["error"]


def test_checkin_allowed_on_arrival_day():
    assert request_checkin("G105", "118")["ok"]
    assert get_my_booking("G105", "118")["booking"]["status"] == "checked-in"


def test_checked_out_guest_cannot_order():
    assert not place_order("G103", "112", {"coffee": 1})["ok"]
