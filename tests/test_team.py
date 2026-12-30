import json
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db, seed, service
from app.main import app

NOW = datetime(2027, 1, 4, 9, 0)   # a Monday; Maya: nails until 7 pm, Dana: facial and makeup from noon, Rita: hair, makeup and nails
P = "+971500000999"


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setenv("DEMO", "1")
    monkeypatch.setattr(service, "now", lambda cfg: NOW)
    monkeypatch.setattr(seed, "TALKS", [])
    with TestClient(app) as client:
        yield client


def talk(*lines, phone=P):
    for l in lines:
        out = service.receive(phone, l)
    return out


def rows(q, *a):
    with db.tx() as con:
        return [dict(r) for r in con.execute(q, a)]


def booked():
    return rows("SELECT b.*, p.name staff FROM bookings b LEFT JOIN staff p ON p.id=b.staff_id WHERE status='confirmed' ORDER BY b.id")


def sid(name):
    return rows("SELECT id FROM services WHERE name_en=?", name)[0]["id"]


def staff(name):
    return rows("SELECT id FROM staff WHERE name=?", name)[0]["id"]


def test_only_staff_who_do_the_service(c):
    assert "isn't free" in talk("book hydrafacial tomorrow at 10am")["reply"]       # Dana starts at noon
    r = talk("1pm", "Sara")["reply"]
    assert "HydraFacial with Dana" in r and booked()[0]["staff"] == "Dana"


def test_one_person_cannot_be_booked_twice(c):
    talk("book hydrafacial tomorrow at 1pm", "Sara")
    assert "isn't free" in talk("book hydrafacial tomorrow at 1:30pm", phone="+97150001")["reply"]
    dana = staff("Dana")
    with pytest.raises(sqlite3.IntegrityError), db.tx() as con:
        service.add_booking(con, 1, service.settings(con)["services"][0], datetime(2027, 1, 5, 13, 30), staff_id=dana)


def test_work_is_shared_and_a_person_can_be_asked_for(c):
    talk("book manicure tomorrow at 2pm", "Sara")
    talk("book manicure tomorrow at 2pm", "Mona", phone="+97150001")
    assert {b["staff"] for b in booked()} == {"Maya", "Rita"}
    r = talk("book manicure with Rita tomorrow at 5pm", "Lina", phone="+97150002")["reply"]
    assert "with Rita" in r
    r = talk("ابي احجز مناكير مع مايا بكرة الساعة 5 مساء", "نورة", phone="+97150003")["reply"]
    assert "مع مايا" in r


def test_person_who_does_not_do_it_or_is_off(c):
    r = talk("book hydrafacial with Maya tomorrow at 2pm", "Sara")["reply"]
    assert "with Dana" in r
    c.post("/api/timeoff", json={"staff_id": staff("Rita"), "first": "2027-01-05", "last": "2027-01-06"})
    r = talk("book manicure with Rita tomorrow", phone="+97150001")["reply"]
    assert "Rita has nothing free" in r
    assert "Free times" in talk("anyone", "tomorrow", phone="+97150001")["reply"]


def test_talking_to_a_named_person_is_a_handover(c):
    assert talk("can I speak with Maya")["status"] == "needs"


def test_salon_closed_day(c):
    talk("book manicure tomorrow at 2pm", "Sara")
    assert c.post("/api/timeoff", json={"first": "2027-01-05", "last": "2027-01-05", "note": "Holiday"}).json()["booked"] == 1
    assert "nothing free" in talk("book manicure tomorrow at 3pm", phone="+97150001")["reply"]
    day = c.get("/api/bookings?day=2027-01-05").json()
    assert day["hours"] is None and day["closed_note"] == "Holiday" and len(day["bookings"]) == 1


def test_customer_moves_own_appointment(c):
    talk("book hydrafacial tomorrow at 1pm", "Sara")
    assert "Which day" in talk("I want to change my appointment")["reply"]
    r = talk("Wednesday", "1:30pm")["reply"]
    assert "moved" in r and "Wed 6 Jan, 1:30 pm" in r
    assert [b["start"] for b in booked()] == ["2027-01-06T13:30:00"]
    assert "moved" in talk("move my booking to thursday at 3pm")["reply"]
    assert "stays as it is" in talk("reschedule", "no")["reply"]
    assert len(booked()) == 1


def test_move_overlapping_itself_and_cancel_midway(c):
    talk("book hydrafacial tomorrow at 1pm", "Sara")
    assert "moved" in talk("move my appointment to tomorrow at 1:30pm")["reply"]
    talk("reschedule")
    assert "Shall I cancel" in talk("cancel")["reply"]
    talk("yes")
    assert not booked()


def test_change_close_to_the_time_goes_to_team(c, monkeypatch):
    talk("book hydrafacial today at 1pm", "Sara")
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 4, 12, 0))
    assert talk("reschedule")["status"] == "needs"


def test_team_moves_and_tells_the_customer(c):
    talk("book hydrafacial tomorrow at 1pm", "Sara")
    b = booked()[0]["id"]
    assert c.post(f"/api/bookings/{b}/move", json={"start": "2027-01-05T15:00", "tell": True}).json()["not_told"] == ""
    assert "moved" in rows("SELECT text FROM messages ORDER BY id DESC LIMIT 1")[0]["text"]
    assert c.post(f"/api/bookings/{b}/cancel", json={"tell": True}).json()["not_told"] == ""
    assert "cancelled" in rows("SELECT text FROM messages ORDER BY id DESC LIMIT 1")[0]["text"]
    new = {"name": "Huda", "phone": "0501112223", "service_id": sid("HydraFacial"), "start": "2027-01-05T15:00", "staff_id": staff("Dana")}
    b = c.post("/api/bookings", json=new).json()["id"]
    assert "never written" in c.post(f"/api/bookings/{b}/cancel", json={"tell": True}).json()["not_told"]


def visit(c, start, phone="0501112223", promo=True, remind=True, monkeypatch=None):
    new = {"name": "Huda", "phone": phone, "service_id": sid("HydraFacial"), "start": start, "remind": remind, "promo": promo}
    r = c.post("/api/bookings", json=new)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def configure(c, **kw):
    s = c.get("/api/settings").json() | kw
    r = c.put("/api/settings", json=s)
    assert r.status_code == 200, r.text


def test_review_request_once_and_not_for_no_shows(c, monkeypatch):
    configure(c, review_on=True, review_link="https://g.page/r/abc/review")
    visit(c, "2027-01-04T13:00")
    b2 = visit(c, "2027-01-04T14:00", phone="0501112224")
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 4, 17, 30))
    assert c.post(f"/api/bookings/{b2}/outcome", json={"outcome": "noshow"}).status_code == 200
    assert service.send_due_followups() == 1
    assert service.send_due_followups() == 0
    assert "https://g.page/r/abc/review" in rows("SELECT text FROM messages")[0]["text"]


def test_no_followups_at_night(c, monkeypatch):
    configure(c, review_on=True)
    visit(c, "2027-01-04T19:00")
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 4, 22, 30))
    assert service.send_due_followups() == 0
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 5, 10, 5))
    assert service.send_due_followups() == 1


def test_come_back_needs_consent_and_goes_once(c, monkeypatch):
    configure(c, comeback_on=True, comeback_days=30)
    visit(c, "2027-01-04T13:00")
    visit(c, "2027-01-04T14:00", phone="0501112224", promo=False)
    visit(c, "2027-01-04T15:00", phone="0501112225")
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 2, 10, 12, 0))
    visit(c, "2027-02-12T15:00", phone="0501112225")     # already has a new appointment
    assert service.send_due_followups() == 1
    assert service.send_due_followups() == 0
    talk("STOP", phone="+971501112223")
    assert rows("SELECT promo,remind FROM customers WHERE phone='+971501112223'") == [{"promo": 0, "remind": 0}]


def test_customer_list_history_and_notes(c, monkeypatch):
    visit(c, "2027-01-04T13:00")
    talk("how much is balayage?")
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 6, 12, 0))
    l = {x["phone"]: x for x in c.get("/api/customers").json()}
    assert (l["+971501112223"]["visits"], l["+971501112223"]["spent"]) == (1, 420)
    assert l[P]["visits"] == 0 and l[P]["next_visit"] is None and l[P]["interest"] == "Balayage"
    cid = l["+971501112223"]["id"]
    assert c.put(f"/api/customers/{cid}", json={"name": "Huda K", "note": "Prefers Dana", "remind": True, "promo": False}).status_code == 200
    one = c.get(f"/api/customers/{cid}").json()
    assert one["note"] == "Prefers Dana" and one["bookings"][0]["staff"] == "Dana"
    assert c.post(f"/api/customers/{cid}/send/comeback").status_code == 409


def test_removing_staff_keeps_their_bookings_covered(c):
    talk("book hydrafacial tomorrow at 1pm", "Sara")
    s = c.get("/api/settings").json()
    s["staff"] = [p | {"services": []} for p in s["staff"] if p["name"] == "Maya"]
    assert c.put("/api/settings", json=s).status_code == 200
    assert booked()[0]["staff"] is None
    assert "13:00" not in c.get(f"/api/slots?day=2027-01-05&service_id={sid('HydraFacial')}").json()     # Maya must cover it


def test_old_database_is_upgraded(tmp_path, monkeypatch):
    p = str(tmp_path / "old.db")
    monkeypatch.setenv("DB_PATH", p)
    db.init()
    con = sqlite3.connect(p)
    con.executescript("DROP TABLE timeoff; DROP TABLE bookings; DROP TABLE customers;"
                      "CREATE TABLE customers(id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT UNIQUE, bsuid TEXT UNIQUE, name TEXT NOT NULL DEFAULT '', wa_name TEXT NOT NULL DEFAULT '', remind INTEGER NOT NULL DEFAULT 1, click_id INTEGER, lang TEXT NOT NULL DEFAULT 'en', interest TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);"
                      "CREATE TABLE bookings(id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INTEGER NOT NULL, service_en TEXT NOT NULL, service_ar TEXT NOT NULL, price INTEGER NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed', created TEXT NOT NULL DEFAULT '', made_by TEXT NOT NULL DEFAULT 'ai', reminded TEXT NOT NULL DEFAULT '', click_id INTEGER);"
                      "INSERT INTO settings VALUES('name','\"Rose\"'),('capacity','1'),('timezone','\"Asia/Dubai\"'),('assistant_on','true'),('currency','\"AED\"'),('hours','[null,null,null,null,null,null,null]');"
                      "INSERT INTO customers(phone,created) VALUES('+1','x'); INSERT INTO bookings(customer_id,service_en,service_ar,price,start,end) VALUES(1,'A','',5,'2027-01-05T10:00:00','2027-01-05T11:00:00');")
    con.commit(); con.close()
    seed.ensure(); seed.ensure()
    with db.tx() as con:
        cfg = service.settings(con)
        assert cfg["name"] == "Rose" and cfg["notice_hours"] == 2 and cfg["review_link"] == ""
        assert con.execute("SELECT outcome FROM bookings").fetchone()["outcome"] == ""
    with pytest.raises(sqlite3.IntegrityError), db.tx() as con:
        con.execute("INSERT INTO bookings(customer_id,service_en,service_ar,price,start,end) VALUES(1,'A','',5,'2027-01-05T10:30:00','2027-01-05T11:00:00')")
