import hashlib
import hmac
import json
import re
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db, service, whatsapp, worker
from app.main import app

NOW = datetime(2027, 1, 4, 9, 0)
SETUP = {"code": "let-me-in", "email": "Owner@Salon.test", "name": "Aisha", "password": "a-long-password", "business": "Rose Salon",
         "country_code": "971", "timezone": "Asia/Dubai", "currency": "AED"}


class Wire:
    """Stands in for Meta and Telegram."""
    def __init__(self):
        self.sent, self.fail, self.n = [], [], 0

    def post(self, url, **kw):
        if self.fail:
            code, body = self.fail.pop(0)
        else:
            self.sent.append((url, kw["json"]))
            self.n += 1
            code, body = 200, {"messages": [{"id": f"wamid.out{self.n}"}]}
        return type("R", (), {"status_code": code, "json": lambda s: body})()


@pytest.fixture
def wire(monkeypatch):
    w = Wire()
    monkeypatch.setattr(whatsapp.httpx, "post", w.post)
    return w


@pytest.fixture
def c(monkeypatch, wire):
    for k, v in {"SETUP_CODE": "let-me-in", "WHATSAPP_TOKEN": "t", "WHATSAPP_PHONE_ID": "111", "WHATSAPP_APP_SECRET": "shh", "WHATSAPP_VERIFY_TOKEN": "vt",
                 "WHATSAPP_NUMBER": "+971 4 000 0000", "TELEGRAM_BOT_TOKEN": "b", "TELEGRAM_CHAT_ID": "9", "PUBLIC_URL": "http://testserver"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(service, "now", lambda cfg: NOW)
    with TestClient(app) as client:
        assert client.post("/api/setup", json=SETUP).status_code == 200
        s = client.get("/api/settings").json()
        s |= {"assistant_on": True, "reminder_on": True, "address": "Shop 1", "services": [{"name_en": "HydraFacial", "name_ar": "هيدرافيشل", "aliases": "hydra", "price": 420, "minutes": 60}]}
        assert client.put("/api/settings", json=s).status_code == 200
        yield client


def run():
    for _ in range(60):
        if not worker.read_inbox() and not worker.send_outbox():
            return


def hook(c, value, secret="shh", phone_id="111"):
    raw = json.dumps({"entry": [{"changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": phone_id}, **value}}]}]}).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/webhook/whatsapp", content=raw, headers={"X-Hub-Signature-256": sig}).status_code


def says(c, text, mid, phone="971500000001", **extra):
    m = {"id": mid, "timestamp": str(int(time.time())), "type": "text", "text": {"body": text}, **extra}
    if phone:
        m["from"] = phone
    assert hook(c, {"messages": [m], "contacts": [{"wa_id": phone, "profile": {"name": "Sara ✨"}}]}) == 200
    run()


def wa(wire):
    return [b for u, b in wire.sent if "graph.facebook" in u]


def tg(wire):
    return [b["text"] for u, b in wire.sent if "telegram" in u]


def one(q, *a):
    with db.tx() as con:
        return con.execute(q, a).fetchone()


# ---------- accounts ----------
def test_nothing_is_open_without_login(c):
    out = TestClient(app)
    for path in ("/api/chats", "/api/settings", "/api/bookings?day=2027-01-05", "/api/ads", "/api/ads/conversions.csv", "/api/me", "/api/users"):
        assert out.get(path).status_code == 401, path
    assert out.post("/api/try", json={"phone": "+971500000001", "text": "hi"}).status_code == 401
    assert out.post("/api/setup", json=SETUP).status_code == 403


def test_login_logout_and_lockout(c):
    out = TestClient(app)
    good = {"email": "owner@salon.test", "password": SETUP["password"]}
    assert out.post("/api/login", json=good).status_code == 200
    assert out.get("/api/me").json()["role"] == "owner"
    out.post("/api/logout")
    assert out.get("/api/me").status_code == 401
    for _ in range(8):
        assert out.post("/api/login", json=good | {"password": "wrong"}).status_code == 401
    assert out.post("/api/login", json=good).status_code == 429


def test_staff_limits_and_removal(c):
    c.post("/api/users", json={"email": "staff@salon.test", "name": "Mona", "password": "another-long-one", "role": "staff"})
    s = TestClient(app)
    assert s.post("/api/login", json={"email": "staff@salon.test", "password": "another-long-one"}).status_code == 200
    assert s.get("/api/chats").status_code == 200
    for path in ("/api/settings", "/api/users", "/api/ads", "/api/ads/conversions.csv", "/api/connections"):
        assert s.get(path).status_code == 403
    assert s.delete("/api/customers/1").status_code == 403
    uid = [u for u in c.get("/api/users").json() if u["role"] == "staff"][0]["id"]
    c.delete(f"/api/users/{uid}")
    assert s.get("/api/chats").status_code == 401


def test_other_sites_cannot_post(c):
    assert c.post("/api/logout", headers={"Origin": "https://evil.test"}).status_code == 403
    assert c.get("/api/me").status_code == 200


# ---------- WhatsApp ----------
def test_webhook_checks(c):
    assert c.get("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=vt&hub.challenge=42").text == "42"
    assert c.get("/webhook/whatsapp?hub.mode=subscribe&hub.verify_token=no&hub.challenge=42").status_code == 403
    assert hook(c, {"messages": []}, secret="wrong") == 403


def test_whatsapp_booking_end_to_end(c, wire):
    says(c, "book hydrafacial tomorrow at 4pm", "m1")
    says(c, "Sara", "m2")
    sent = wa(wire)
    assert sent[0]["to"] == "+971500000001" and "What name" in sent[0]["text"]["body"]
    assert "You're booked" in sent[1]["text"]["body"]
    assert one("SELECT start FROM bookings")["start"] == "2027-01-05T16:00:00"


def test_repeated_webhook_is_answered_once(c, wire):
    says(c, "hi", "same")
    says(c, "hi", "same")
    assert len(wa(wire)) == 1


def test_message_for_another_number_is_ignored(c, wire):
    hook(c, {"messages": [{"id": "x", "from": "971500000001", "type": "text", "text": {"body": "hi"}}]}, phone_id="222")
    run()
    assert not wire.sent


def test_customer_without_phone_number(c, wire):
    m = {"id": "b1", "from_user_id": "AE.123", "timestamp": str(int(time.time())), "type": "text", "text": {"body": "hello"}}
    hook(c, {"messages": [m], "contacts": [{"user_id": "AE.123", "profile": {"name": "Lina"}}]})
    run()
    assert wa(wire)[0]["recipient"] == "AE.123" and "to" not in wa(wire)[0]
    says(c, "hello again", "b2", phone="971500000077", from_user_id="AE.123")
    assert one("SELECT count(*) n FROM customers")["n"] == 1
    assert wa(wire)[1]["to"] == "+971500000077"


def test_voice_message_goes_to_team_with_alert(c, wire):
    hook(c, {"messages": [{"id": "v", "from": "971500000001", "timestamp": str(int(time.time())), "type": "audio", "audio": {"id": "9"}}], "contacts": [{"wa_id": "971500000001", "profile": {"name": "Sara"}}]})
    run()
    assert "only read text" in wa(wire)[0]["text"]["body"]
    assert one("SELECT status FROM chats")["status"] == "needs"
    assert tg(wire) == ["Sara: is waiting for a reply\nhttp://testserver/#chats"]


def test_alert_on_handover_is_not_repeated_and_has_no_message_text(c, wire):
    says(c, "I want to talk to a person", "p1")
    says(c, "secret detail", "p2")
    assert len(tg(wire)) == 1 and "secret" not in tg(wire)[0]


def test_team_reply_is_sent_and_blocked_after_24_hours(c, wire):
    says(c, "hi", "t1")
    cid = one("SELECT id FROM chats")["id"]
    assert c.post(f"/api/chats/{cid}/reply", json={"text": "Aisha here"}).status_code == 200
    run()
    assert wa(wire)[-1]["text"]["body"] == "Aisha here"
    with db.tx() as con:
        con.execute("UPDATE chats SET last_in=last_in-90000")
    r = c.post(f"/api/chats/{cid}/reply", json={"text": "still there?"})
    assert r.status_code == 409 and "24 hours" in r.json()["detail"]


def test_retry_keeps_order_then_sends(c, wire):
    wire.fail = [(500, {})]
    says(c, "hi", "r1")
    assert not wa(wire)
    cid = one("SELECT id FROM chats")["id"]
    c.post(f"/api/chats/{cid}/reply", json={"text": "second"})
    run()
    assert not wa(wire)
    with db.tx() as con:
        con.execute("UPDATE outbox SET next_at=0")
    run()
    assert [("welcome" in b["text"]["body"].lower()) for b in wa(wire)] == [True, False]


def test_rejected_message_is_marked_and_alerted(c, wire):
    wire.fail = [(400, {"error": {"message": "Token expired"}})]
    says(c, "hi", "f1")
    m = one("SELECT status,error FROM messages WHERE sender='ai'")
    assert (m["status"], m["error"]) == ("failed", "Token expired")
    assert "not delivered" in tg(wire)[0]


def test_delivery_status_and_failure(c, wire):
    says(c, "hi", "d1")
    hook(c, {"statuses": [{"id": "wamid.out1", "status": "read"}]})
    hook(c, {"statuses": [{"id": "wamid.out1", "status": "delivered"}]})
    run()
    assert one("SELECT status FROM messages WHERE sender='ai'")["status"] == "read"


def test_old_message_after_downtime_goes_to_team(c, wire):
    says(c, "hi", "old", timestamp=str(int(time.time()) - 8 * 3600))
    assert one("SELECT status FROM chats")["status"] == "needs" and not wa(wire)


def test_crash_while_answering_goes_to_team(c, wire, monkeypatch):
    monkeypatch.setattr(service.Turn, "run", lambda self: 1 / 0)
    says(c, "hi", "c1")
    assert one("SELECT status FROM chats")["status"] == "needs" and tg(wire)
    assert one("SELECT count(*) n FROM messages")["n"] == 1


# ---------- reminders ----------
def book(c, start, remind=True, phone="+971500000005"):
    r = c.post("/api/bookings", json={"name": "Huda", "phone": phone, "service_id": c.get("/api/services").json()[0]["id"], "start": start, "remind": remind})
    assert r.status_code == 200, r.text


def test_reminder_goes_out_once_at_the_right_time(c, wire, monkeypatch):
    book(c, "2027-01-06T16:00")
    assert service.send_due_reminders() == 0
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 5, 16, 5))
    assert service.send_due_reminders() == 1
    assert service.send_due_reminders() == 0
    run()
    t = wa(wire)[0]["template"]
    assert t["name"] == "appointment_reminder" and [p["text"] for p in t["components"][0]["parameters"]] == ["Huda", "HydraFacial", "Rose Salon", "Wed 6 Jan", "4:00 pm"]


def test_no_reminder_without_consent_after_stop_or_when_just_booked(c, wire, monkeypatch):
    book(c, "2027-01-06T16:00", remind=False)
    book(c, "2027-01-06T12:00", phone="+971500000006")
    book(c, "2027-01-04T15:00", phone="+971500000007")
    says(c, "STOP", "s1", phone="971500000006")
    assert "won't send you reminders" in wa(wire)[0]["text"]["body"]
    monkeypatch.setattr(service, "now", lambda cfg: NOW + timedelta(hours=1))
    assert service.send_due_reminders() == 0
    monkeypatch.setattr(service, "now", lambda cfg: datetime(2027, 1, 5, 17, 0))
    assert service.send_due_reminders() == 0


# ---------- ads ----------
def test_ad_click_to_booking_to_google_file(c, wire):
    r = TestClient(app).get("/go?gclid=Cj0K_abc-1&utm_campaign=Facial+Dubai&text=Hi", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("https://wa.me/97140000000?text=Hi")
    code = re.search(r"Ref%3A%20(\w{6})", r.headers["location"])[1]
    says(c, f"Hi (Ref: {code})", "a1")
    assert one("SELECT text FROM messages")["text"] == "Hi"
    says(c, "book hydrafacial tomorrow at 4pm", "a2")
    says(c, "Sara", "a3")
    row = c.get("/api/ads").json()["rows"][0]
    assert (row["source"], row["campaign"], row["clicks"], row["chats"], row["bookings"], row["value"]) == ("Google Ads", "Facial Dubai", 1, 1, 1, 420)
    assert "Cj0K_abc-1,WhatsApp booking,2027-01-04 09:00:00+0400,420,AED" in c.get("/api/ads/conversions.csv").text


def test_meta_ad_is_recorded(c, wire):
    says(c, "hi", "meta1", referral={"headline": "Eid offer", "source_id": "77", "ctwa_clid": "zz"})
    assert c.get("/api/ads").json()["rows"][0]["campaign"] == "Eid offer"


def test_backup_and_delete_customer(c, wire):
    says(c, "hi", "z1")
    worker.backup()
    from pathlib import Path
    assert list((Path(db.path()).parent / "backups").glob("istiqbal-*.db"))
    c.delete(f"/api/customers/{one('SELECT id FROM customers')['id']}")
    assert not one("SELECT 1 FROM messages") and not one("SELECT 1 FROM inbox WHERE key='m:z1'")
