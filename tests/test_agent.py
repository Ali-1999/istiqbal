import sqlite3
from datetime import datetime, timedelta

import pytest

from app import brain, db, seed, service

NOW = datetime(2027, 1, 4, 9, 0)   # a Monday
P = "+971 50 000 0999"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(service, "now", lambda cfg: NOW)
    monkeypatch.setattr(seed, "TALKS", [])
    monkeypatch.setattr(seed, "STAFF", [])
    seed.reset()


def talk(*lines, phone=P):
    for l in lines:
        out = service.receive(phone, l)
    return out


def rows(q, *a):
    with db.tx() as con:
        return [dict(r) for r in con.execute(q, a)]


def setting(k, v):
    with db.tx() as con:
        con.execute("UPDATE settings SET value=? WHERE key=?", (v, k))


def test_price_comes_from_settings():
    assert "AED 420" in talk("How much is the HydraFacial?")["reply"]
    with db.tx() as con:
        con.execute("UPDATE services SET price=999 WHERE name_en='HydraFacial'")
    assert "AED 999" in talk("how much is it?")["reply"]


@pytest.mark.parametrize("q", ["Do you have parking?", "do you do botox?", "عندكم مواقف سيارات؟"])
def test_says_so_when_it_does_not_know(q):
    r = talk(q)
    assert "don't have" in r["reply"] or "ما عندي" in r["reply"]
    assert talk("yes" if q.isascii() else "نعم")["status"] == "needs"


def test_unknown_treatment_never_gets_previous_price_or_booking():
    talk("how much is hydrafacial?")
    assert "These are the services" in talk("how much is botox?")["reply"]
    assert "Which service" in talk("book botox tomorrow at 4pm")["reply"]
    assert not rows("SELECT * FROM bookings")


def test_english_booking():
    r = talk("Hi, can I book a HydraFacial tomorrow at 4pm?", "Sara")
    assert "You're booked" in r["reply"]
    b = rows("SELECT b.*,c.name FROM bookings b JOIN customers c ON c.id=customer_id")[0]
    assert (b["start"], b["end"], b["name"], b["price"]) == ("2027-01-05T16:00:00", "2027-01-05T17:00:00", "Sara", 420)


def test_arabic_booking():
    r = talk("كم سعر الهيدرافيشل؟", "ابي احجز بكرة الساعة ٤ مساءً", "سارة")
    assert "تم الحجز" in r["reply"]
    assert rows("SELECT start FROM bookings")[0]["start"] == "2027-01-05T16:00:00"


def test_step_by_step_booking_with_bare_hour():
    r = talk("I want to book", "manicure", "Friday", "4", "Lina")
    assert "Fri 8 Jan, 4:00 pm" in r["reply"]


def test_side_question_keeps_booking():
    r = talk("book manicure tomorrow at 3pm", "how much is balayage?")
    assert "890" in r["reply"] and "What name" in r["reply"]
    assert "Gel Manicure" in talk("Lina")["reply"]


def test_taken_slot_is_refused_and_db_blocks_double_booking():
    setting("capacity", "1")
    talk("book hydrafacial tomorrow 4pm", "Sara")
    r = talk("book hydrafacial tomorrow 4pm", phone="+2")
    assert "isn't free" in r["reply"]
    with pytest.raises(sqlite3.IntegrityError), db.tx() as con:
        s = service.settings(con)["services"][0]
        service.add_booking(con, 1, s, datetime(2027, 1, 5, 16, 30))


def test_slot_taken_while_asking_name():
    setting("capacity", "1")
    talk("book hydrafacial tomorrow 4pm")
    talk("book hydrafacial tomorrow 4pm", "Mona", phone="+2")
    assert "isn't free" in talk("Sara")["reply"]
    assert len(rows("SELECT * FROM bookings")) == 1


def test_closed_past_and_outside_hours():
    setting("hours", '[["10:00","22:00"],null,["10:00","22:00"],["10:00","22:00"],["14:00","22:00"],["10:00","22:00"],["10:00","22:00"]]')
    assert "closed" in talk("book manicure tomorrow at 4pm")["reply"]
    assert "isn't free" in talk("book manicure on friday at 11am", phone="+2")["reply"]
    assert "isn't free" in talk("book manicure today at 8am", phone="+3")["reply"]


@pytest.mark.parametrize("q", ["I want to talk to a person", "can I speak with someone from the team", "ابي اكلم موظفة", "I'm allergic, is it safe?", "I want to complain"])
def test_handover_silences_ai(q):
    assert talk(q)["status"] == "needs"
    assert talk("hello?")["reply"] is None


def test_team_reply_stops_ai_until_switched_back():
    c = talk("hi")["chat_id"]
    service.team_reply(c, "Hello, Aisha here")
    assert talk("how much is balayage?")["reply"] is None
    with db.tx() as con:
        con.execute("UPDATE chats SET status='ai' WHERE id=?", (c,))
    assert "890" in talk("how much is balayage?")["reply"]


def test_takeover_while_ai_is_thinking(monkeypatch):
    c = talk("hi")["chat_id"]
    real = brain.understand
    def slow(*a):
        service.team_reply(c, "I'll take this")
        return real(*a)
    monkeypatch.setattr(brain, "understand", slow)
    assert talk("how much is balayage?")["reply"] is None
    assert rows("SELECT sender FROM messages ORDER BY id DESC LIMIT 1")[0]["sender"] == "team"


def test_cancel_needs_a_yes():
    talk("book hydrafacial tomorrow 4pm", "Sara")
    talk("cancel my appointment")
    assert rows("SELECT status FROM bookings")[0]["status"] == "confirmed"
    talk("yes")
    assert rows("SELECT status FROM bookings")[0]["status"] == "cancelled"


def test_model_failure_and_bad_output_fall_back(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(brain.httpx, "post", boom)
    assert "420" in talk("how much is hydrafacial?")["reply"]


def test_model_fields_are_validated(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    class R:
        def raise_for_status(self): pass
        def json(self): return {"content": [{"type": "text", "text": '{"intent":"price","service_id":77,"extra":true}'}]}
    monkeypatch.setattr(brain.httpx, "post", lambda *a, **k: R())
    assert "These are the services" in talk("botox cost pls")["reply"]


@pytest.mark.parametrize("text,d,t", [("26/12 at 5", "2027-12-26", "05:00"), ("10 jan 4:30pm", "2027-01-10", "16:30"),
                                      ("السبت الساعة 6 مساء", "2027-01-09", "18:00"), ("day after tomorrow noon", "2027-01-06", "12:00")])
def test_dates(text, d, t):
    u = brain.by_rules(text, [], NOW.date())
    assert (u.date, u.time) == (d, t)
