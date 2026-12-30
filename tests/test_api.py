import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setenv("DEMO", "1")
    with TestClient(app) as client:
        yield client


def day_of(c):
    return c.get("/api/overview").json()["upcoming"][0]["start"][:10]


def test_demo_data_covers_every_state(c):
    chats = c.get("/api/chats").json()["chats"]
    assert len(chats) == 7 and {x["status"] for x in chats} == {"ai", "needs", "closed"}
    assert c.get("/api/overview").json()["upcoming_count"] == 4


def test_try_shows_in_dashboard_and_delete_removes_everything(c):
    r = c.post("/api/try", json={"phone": "+971500005555", "text": "hello"}).json()
    chat = c.get(f"/api/chats/{r['chat_id']}").json()
    assert [m["sender"] for m in chat["messages"]] == ["customer", "ai"]
    c.delete(f"/api/customers/{chat['customer_id']}")
    assert c.get(f"/api/chats/{r['chat_id']}").status_code == 404


def test_settings_change_reaches_replies_and_bad_hours_rejected(c):
    s = c.get("/api/settings").json()
    s["services"][0]["price"] = 777
    assert c.put("/api/settings", json=s).status_code == 200
    assert "777" in c.post("/api/try", json={"phone": "+971500000", "text": "price of hydrafacial"}).json()["reply"]
    s["hours"][0] = ["22:00", "10:00"]
    assert c.put("/api/settings", json=s).status_code == 422


def test_booking_by_hand_and_moving_it(c):
    d, sid = day_of(c), c.get("/api/services").json()[0]["id"]
    free = c.get(f"/api/slots?day={d}&service_id={sid}").json()
    new = {"name": "Huda", "phone": "050 123 4567", "service_id": sid, "start": f"{d}T{free[0]}", "remind": True}
    bid = c.post("/api/bookings", json=new).json()["id"]
    b = [x for x in c.get(f"/api/bookings?day={d}").json()["bookings"] if x["id"] == bid][0]
    assert (b["phone"], b["made_by"], b["name"]) == ("+971501234567", "team", "Huda")
    assert c.post(f"/api/bookings/{bid}/move", json={"start": f"{d}T{free[-1]}"}).status_code == 200
    assert c.post(f"/api/bookings/{bid}/move", json={"start": f"{d}T03:00"}).status_code == 409
    assert c.post("/api/bookings", json=new | {"phone": "+12345"}).status_code == 409
    assert c.post(f"/api/bookings/{bid}/remind").status_code == 200
    assert c.get("/api/chats").json()["chats"][0]["last"].startswith("Hello Huda, this is a reminder")


def test_ads_report_and_google_file(c):
    r = c.get("/api/ads").json()
    top = r["rows"][0]
    assert (top["campaign"], top["clicks"], top["chats"], top["bookings"], top["value"]) == ("Balayage offer", 21, 1, 1, 890)
    lines = c.get("/api/ads/conversions.csv").text.splitlines()
    assert lines[0] == "Google Click ID,Conversion Name,Conversion Time,Conversion Value,Conversion Currency"
    assert len(lines) == 3 and "demo-click-0104,WhatsApp booking," in "\n".join(lines) and "+0400,890,AED" in "\n".join(lines)
