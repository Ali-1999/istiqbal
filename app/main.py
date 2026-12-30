import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import ads, auth, brain, config, db, seed, service, whatsapp, worker

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("uvicorn.error")
logging.getLogger("httpx").setLevel(logging.WARNING)    # its info log would print the Telegram token


@asynccontextmanager
async def start(_):
    seed.ensure()
    if not config.demo():
        with db.tx() as con:
            if not con.execute("SELECT 1 FROM users").fetchone():
                log.warning("First start: open /login and use setup code %s", config.setup_code())
    if config.env("NO_WORKER") != "1":
        worker.start()
    yield
    worker.stop.set()


app = FastAPI(title="Istiqbal", lifespan=start, docs_url=None, redoc_url=None, openapi_url=None)
OPEN = {"/api/login", "/api/setup", "/api/start"}
DEMO_USER = {"id": 0, "email": "", "name": "Demo", "role": "owner"}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "This request came from another site"}, 403)
        if config.demo():
            request.state.user = DEMO_USER
        else:
            request.state.user = await run_in_threadpool(who, request.cookies.get(auth.COOKIE))
        if not request.state.user and path not in OPEN:
            return JSONResponse({"detail": "Log in again"}, 401)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    return r


def who(token):
    if not token:
        return None
    with db.tx() as con:
        return auth.user_for(con, token)


@app.exception_handler(service.Refused)
async def refused(_, e):
    return JSONResponse({"detail": str(e)}, 409)


def me(request: Request):
    return request.state.user


def owner(request: Request):
    if request.state.user["role"] != "owner":
        raise HTTPException(403, "Only the owner can do this")
    return request.state.user


def rows(con, q, *a):
    return [dict(r) for r in con.execute(q, a[0] if a and isinstance(a[0], dict) else a)]


# ---------- accounts ----------
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class Setup(BaseModel):
    code: str = Field(max_length=100)
    email: str = Field(pattern=EMAIL, max_length=200)
    name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=10, max_length=200)
    business: str = Field(min_length=1, max_length=80)
    country_code: str = Field(pattern=r"^[1-9]\d{0,3}$")
    timezone: str
    currency: str

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        try:
            ZoneInfo(v)
        except Exception:
            raise ValueError("Unknown time zone") from None
        return v

    @field_validator("currency")
    @classmethod
    def money(cls, v):
        if v not in config.CURRENCIES:
            raise ValueError("Choose a currency from the list")
        return v


class NewUser(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=200)
    name: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=10, max_length=200)
    role: Literal["owner", "staff"]


class Password(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)


def sign_in(con, response, request, user_id):
    secure = request.url.scheme == "https" or config.public_url().startswith("https")
    response.set_cookie(auth.COOKIE, auth.new_session(con, user_id), max_age=auth.DAYS * 86400, httponly=True, samesite="lax", secure=secure)


@app.get("/api/start")
def start_state():
    with db.tx() as con:
        return {"demo": config.demo(), "setup": not config.demo() and not con.execute("SELECT 1 FROM users").fetchone(), "currencies": list(config.CURRENCIES)}


@app.post("/api/setup")
def setup(body: Setup, request: Request, response: Response):
    ip = request.client.host
    with db.tx() as con:
        if config.demo() or con.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(403, "This system is already set up")
        blocked = auth.too_many(con, "setup", ip)
        ok = not blocked and secrets.compare_digest(body.code.strip().encode(), config.setup_code().encode())
        if ok:
            uid = con.execute("INSERT INTO users(email,name,role,password) VALUES(?,?,'owner',?)", (body.email.lower(), body.name.strip(), auth.hash_password(body.password))).lastrowid
            seed.defaults(con, name=body.business.strip(), address="", assistant_on=False, capacity=1, reminder_on=False, review_link="", quick=[], timezone=body.timezone,
                          currency=body.currency, currency_ar=config.CURRENCIES[body.currency], country_code=body.country_code)
            sign_in(con, response, request, uid)
        elif not blocked:
            auth.failed(con, "setup", ip)
    if not ok:
        raise HTTPException(429 if blocked else 403, "Too many tries. Wait 15 minutes." if blocked else "The setup code is not right. It is in your .env file or the server log.")
    return {"ok": True}


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    email, ip = body.email.strip().lower(), request.client.host
    with db.tx() as con:
        if auth.too_many(con, email, ip):
            raise HTTPException(429, "Too many tries. Wait 15 minutes.")
        u = con.execute("SELECT * FROM users WHERE email=? AND active=1", (email,)).fetchone()
        auth.failed(con, email, ip)          # counted first, forgiven on success
    if not auth.check_password(body.password, u["password"] if u else auth.NOBODY) or not u:
        raise HTTPException(401, "The email or password is not right")
    with db.tx() as con:
        con.execute("DELETE FROM attempts WHERE key=?", ("e:" + email,))
        sign_in(con, response, request, u["id"])
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with db.tx() as con:
        con.execute("DELETE FROM sessions WHERE token=?", (auth.digest(request.cookies.get(auth.COOKIE, "")),))
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/me")
def my_account(user=Depends(me)):
    return {**user, "demo": config.demo(), "try_it": config.demo() or not config.whatsapp_ready()}


@app.post("/api/password")
def change_password(body: Password, request: Request, response: Response, user=Depends(me)):
    with db.tx() as con:
        u = con.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not u or not auth.check_password(body.old, u["password"]):
            raise HTTPException(403, "The current password is not right")
        con.execute("UPDATE users SET password=? WHERE id=?", (auth.hash_password(body.new), u["id"]))
        con.execute("DELETE FROM sessions WHERE user_id=?", (u["id"],))
        sign_in(con, response, request, u["id"])
    return {"ok": True}


@app.get("/api/users", dependencies=[Depends(owner)])
def users():
    with db.tx() as con:
        return rows(con, "SELECT id,email,name,role FROM users WHERE active=1 ORDER BY id")


@app.post("/api/users", dependencies=[Depends(owner)])
def add_user(body: NewUser):
    if config.demo():
        raise HTTPException(409, "Accounts are off in the demo")
    with db.tx() as con:
        old = con.execute("SELECT * FROM users WHERE email=?", (body.email.lower(),)).fetchone()
        if old and old["active"]:
            raise HTTPException(409, "This email already has an account")
        con.execute("INSERT INTO users(email,name,role,password) VALUES(?,?,?,?) ON CONFLICT(email) DO UPDATE SET name=excluded.name, role=excluded.role, password=excluded.password, active=1",
                    (body.email.lower(), body.name.strip(), body.role, auth.hash_password(body.password)))
    return {"ok": True}


@app.delete("/api/users/{uid}")
def remove_user(uid: int, user=Depends(owner)):
    if uid == user["id"]:
        raise HTTPException(409, "You can't remove your own account")
    with db.tx() as con:
        con.execute("UPDATE users SET active=0 WHERE id=?", (uid,))
        con.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    return {"ok": True}


# ---------- chats ----------
class Text(BaseModel):
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, v):
        if not v.strip():
            raise ValueError("Write a message first")
        return v


class Try(Text):
    phone: str = Field(pattern=r"^\+\d{6,15}$")


class Status(BaseModel):
    status: Literal["ai", "team", "closed"]


SHOWN = "coalesce(nullif(c.name,''), c.wa_name) name, coalesce(c.phone,'') phone"
CHATS = f"""SELECT ch.id, ch.status, ch.unread, ch.updated, ch.customer_id, ch.channel, ch.last_in, {SHOWN}, c.lang, c.note,
  (SELECT text FROM messages WHERE chat_id=ch.id ORDER BY id DESC LIMIT 1) last
  FROM chats ch JOIN customers c ON c.id=ch.customer_id"""
BOOKINGS = f"SELECT b.*, {SHOWN}, ch.id chat_id, k.source ad_source, k.campaign ad_campaign, p.name staff FROM bookings b JOIN customers c ON c.id=b.customer_id LEFT JOIN chats ch ON ch.customer_id=c.id LEFT JOIN clicks k ON k.id=b.click_id LEFT JOIN staff p ON p.id=b.staff_id"


@app.get("/api/chats")
def chats():
    with db.tx() as con:
        cfg = service.settings(con)
        return {"now": service.stamp(service.now(cfg)), "business": cfg["name"], "assistant_on": cfg["assistant_on"],
                "currency": cfg["currency"], "chats": rows(con, CHATS + " ORDER BY ch.updated DESC, ch.id DESC LIMIT 500")}


@app.get("/api/chats/{cid}")
def chat(cid: int):
    with db.tx() as con:
        found = rows(con, CHATS + " WHERE ch.id=?", cid)
        if not found:
            raise HTTPException(404, "This chat no longer exists")
        ad = con.execute("SELECT k.source, k.campaign FROM customers c JOIN clicks k ON k.id=c.click_id WHERE c.id=?", (found[0]["customer_id"],)).fetchone()
        return {**found[0], "can_write": service.can_write(found[0]), "ad": dict(ad) if ad else None,
                "messages": rows(con, "SELECT * FROM (SELECT id,sender,text,at,by_name,status,error FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT 300) ORDER BY id", cid),
                "bookings": rows(con, "SELECT * FROM bookings WHERE customer_id=? ORDER BY start DESC", found[0]["customer_id"])}


@app.post("/api/chats/{cid}/read")
def read(cid: int):
    with db.tx() as con:
        con.execute("UPDATE chats SET unread=0 WHERE id=?", (cid,))
    return {"ok": True}


@app.post("/api/chats/{cid}/reply")
def reply(cid: int, body: Text, user=Depends(me)):
    if not service.team_reply(cid, body.text, "" if config.demo() else user["name"]):
        raise HTTPException(404, "This chat no longer exists")
    return {"ok": True}


@app.post("/api/chats/{cid}/status")
def status(cid: int, body: Status):
    with db.tx() as con:
        con.execute("UPDATE chats SET status=?, draft='{}', unread=0, alerted=0 WHERE id=?", (body.status, cid))
    return {"ok": True}


@app.delete("/api/customers/{cid}", dependencies=[Depends(owner)])
def forget(cid: int):
    with db.tx() as con:
        c = con.execute("SELECT phone,bsuid FROM customers WHERE id=?", (cid,)).fetchone()
        if c:
            con.execute("DELETE FROM outbox WHERE chat_id IN (SELECT id FROM chats WHERE customer_id=?)", (cid,))
            for ident in ((c["phone"] or "").lstrip("+"), c["bsuid"]):
                if ident:       # the stored copy of their WhatsApp events goes too
                    con.execute("DELETE FROM inbox WHERE done=1 AND instr(body, ?)", ('"' + ident + '"',))
            con.execute("DELETE FROM customers WHERE id=?", (cid,))
    return {"ok": True}


@app.post("/api/try")
def try_it(body: Try):
    if not config.demo() and config.whatsapp_ready():
        raise HTTPException(409, "WhatsApp is connected, so test from a real phone")
    return service.receive(body.phone, body.text)


# ---------- bookings ----------
class NewBooking(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    phone: str = Field(min_length=5, max_length=25)
    service_id: int
    start: datetime
    remind: bool = False
    promo: bool = False
    staff_id: int | None = None


class Move(BaseModel):
    start: datetime
    tell: bool = False
    staff_id: int | None = None


class Tell(BaseModel):
    tell: bool = False


class Outcome(BaseModel):
    outcome: Literal["", "came", "noshow"]


class Customer(BaseModel):
    name: str = Field("", max_length=40)
    note: str = Field("", max_length=2000)
    remind: bool
    promo: bool


@app.get("/api/services")
def services():
    with db.tx() as con:
        return service.settings(con)["services"]


@app.get("/api/basics")
def basics():
    """What every member of the team may read from the settings."""
    with db.tx() as con:
        cfg = service.settings(con)
        return {"services": cfg["services"], "staff": [{"id": p["id"], "name": p["name"], "services": p["services"]} for p in cfg["staff"]], "quick": cfg.get("quick", [])}


@app.get("/api/slots")
def slots(day: date, service_id: int = 0, booking: int = 0, staff_id: int = 0):
    with db.tx() as con:
        cfg = service.settings(con)
        if booking:
            b = con.execute("SELECT * FROM bookings WHERE id=?", (booking,)).fetchone()
            minutes, service_id = (service.minutes_of(b), b["service_id"]) if b else (0, 0)
        else:
            minutes = next((s["minutes"] for s in cfg["services"] if s["id"] == service_id), 0)
        return service.free_slots(con, cfg, day, minutes, booking, service_id or None, staff_id or None) if minutes else []


@app.get("/api/bookings")
def bookings(day: date):
    with db.tx() as con:
        cfg = service.settings(con)
        off = rows(con, "SELECT staff_id, note FROM timeoff WHERE first<=? AND last>=?", day.isoformat(), day.isoformat())
        shut = next((o for o in off if o["staff_id"] is None), None)
        return {"hours": None if shut else cfg["hours"][day.weekday()], "closed_note": shut["note"] if shut else "",
                "staff": [{"id": p["id"], "name": p["name"], "hours": None if p["id"] in {o["staff_id"] for o in off} else p["hours"][day.weekday()]} for p in cfg["staff"]],
                "bookings": rows(con, BOOKINGS + " WHERE b.start>=? AND b.start<? ORDER BY b.start, b.id", day.isoformat(), (day + timedelta(days=1)).isoformat())}


@app.post("/api/bookings")
def add_booking(body: NewBooking):
    return {"id": service.book_by_hand(body.name, body.phone, body.service_id, body.start.replace(tzinfo=None, second=0, microsecond=0), body.remind, body.promo, body.staff_id)}


@app.post("/api/bookings/{bid}/move")
def move(bid: int, body: Move):
    return {"not_told": service.move_booking(bid, body.start.replace(tzinfo=None, second=0, microsecond=0), body.tell, body.staff_id)}


@app.post("/api/bookings/{bid}/cancel")
def cancel(bid: int, body: Tell):
    return {"not_told": service.cancel_booking(bid, body.tell)}


@app.post("/api/bookings/{bid}/outcome")
def outcome(bid: int, body: Outcome):
    with db.tx() as con:
        now = service.stamp(service.now(service.settings(con)))
        if not con.execute("UPDATE bookings SET outcome=? WHERE id=? AND status='confirmed' AND start<=?", (body.outcome, bid, now)).rowcount:
            raise service.Refused("You can mark this once the appointment has started")
    return {"ok": True}


@app.post("/api/bookings/{bid}/remind")
def remind_now(bid: int):
    with db.tx() as con:
        cfg = service.settings(con)
        b = con.execute("SELECT * FROM bookings WHERE id=? AND status='confirmed' AND start>?", (bid, service.stamp(service.now(cfg)))).fetchone()
        why = service.remind(con, cfg, b) if b else "This appointment has passed or was cancelled."
        if why:
            raise service.Refused(why)
    return {"ok": True}


# ---------- customers ----------
@app.get("/api/customers")
def customers():
    """Everyone, with their visits. The ones with no appointment yet are the leads."""
    with db.tx() as con:
        t = service.stamp(service.now(service.settings(con)))
        return rows(con, f"""SELECT c.id, {SHOWN}, c.lang, c.interest, c.note, c.promo, ch.id chat_id, ch.status, k.source ad_source, k.campaign ad_campaign,
          count(CASE WHEN b.end<=:t AND b.outcome<>'noshow' THEN 1 END) visits, count(CASE WHEN b.outcome='noshow' THEN 1 END) noshows,
          coalesce(sum(CASE WHEN b.end<=:t AND b.outcome<>'noshow' THEN b.price END),0) spent,
          max(CASE WHEN b.end<=:t AND b.outcome<>'noshow' THEN b.start END) last_visit, min(CASE WHEN b.end>:t THEN b.start END) next_visit,
          max(coalesce(ch.updated,''), c.created) seen
          FROM customers c LEFT JOIN chats ch ON ch.customer_id=c.id LEFT JOIN clicks k ON k.id=c.click_id
          LEFT JOIN bookings b ON b.customer_id=c.id AND b.status='confirmed' GROUP BY c.id ORDER BY seen DESC, c.id DESC LIMIT 1000""", {"t": t})


@app.get("/api/customers/{cid}")
def customer(cid: int):
    with db.tx() as con:
        found = rows(con, f"SELECT c.id, {SHOWN}, c.lang, c.note, c.remind, c.promo, c.comeback, ch.id chat_id FROM customers c LEFT JOIN chats ch ON ch.customer_id=c.id WHERE c.id=?", cid)
        if not found:
            raise HTTPException(404, "This customer no longer exists")
        return {**found[0], "bookings": rows(con, "SELECT b.*, p.name staff FROM bookings b LEFT JOIN staff p ON p.id=b.staff_id WHERE b.customer_id=? ORDER BY b.start DESC", cid)}


@app.put("/api/customers/{cid}")
def edit_customer(cid: int, body: Customer):
    with db.tx() as con:
        con.execute("UPDATE customers SET name=?, note=?, remind=?, promo=? WHERE id=?", (body.name.strip(), body.note.strip(), int(body.remind), int(body.promo), cid))
    return {"ok": True}


@app.post("/api/customers/{cid}/send/{what}")
def send_to_customer(cid: int, what: Literal["review", "comeback"]):
    with db.tx() as con:
        cfg = service.settings(con)
        if not con.execute("SELECT 1 FROM customers WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404, "This customer no longer exists")
        why = (service.ask_review if what == "review" else service.invite_back)(con, cfg, cid)
        if why:
            raise service.Refused(why)
    return {"ok": True}


@app.get("/api/overview")
def overview():
    with db.tx() as con:
        t = service.now(service.settings(con))
        one = lambda q, *a: con.execute(q, a).fetchone()[0]
        return {
            "upcoming": rows(con, BOOKINGS + " WHERE b.status='confirmed' AND b.end>? ORDER BY b.start LIMIT 6", service.stamp(t)),
            "waiting": rows(con, CHATS + " WHERE ch.status='needs' ORDER BY ch.updated"),
            "upcoming_count": one("SELECT count(*) FROM bookings WHERE status='confirmed' AND end>?", service.stamp(t)),
            "upcoming_value": one("SELECT coalesce(sum(price),0) FROM bookings WHERE status='confirmed' AND end>?", service.stamp(t)),
            "customers": one("SELECT count(*) FROM chats"),
            "ai_only": one("SELECT count(*) FROM chats ch WHERE status IN ('ai','closed') AND NOT EXISTS(SELECT 1 FROM messages m WHERE m.chat_id=ch.id AND m.sender='team')"),
            "services": rows(con, "SELECT service_en name, count(*) n, sum(price) value FROM bookings WHERE status='confirmed' GROUP BY service_en ORDER BY n DESC, value DESC"),
        }


# ---------- ads ----------
@app.get("/api/ads", dependencies=[Depends(owner)])
def ads_report(days: int = 30):
    with db.tx() as con:
        return {**ads.report(con, min(max(days, 1), 365)), "script": f'<script src="{config.public_url() or "https://your-domain"}/wa.js" defer></script>'}


@app.get("/api/ads/conversions.csv", dependencies=[Depends(owner)])
def conversions():
    with db.tx() as con:
        return Response(ads.conversions(con), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="google-ads-bookings.csv"'})


@app.get("/wa.js")
def wa_js():
    return Response(ads.SCRIPT % config.public_url(), media_type="text/javascript", headers={"Cache-Control": "public, max-age=3600"})


_clicks = {}


@app.get("/go")
def go(request: Request):
    if not config.env("WHATSAPP_NUMBER"):
        raise HTTPException(503, "WhatsApp is not connected yet")
    ip, t = request.client.host, time.time()
    recent = [x for x in _clicks.get(ip, []) if t - x < 60]
    if len(_clicks) > 5000:
        _clicks.clear()
    _clicks[ip] = recent + [t]
    if len(recent) >= 20:       # still let the person through, just don't count it
        return RedirectResponse("https://wa.me/" + re.sub(r"\D", "", config.env("WHATSAPP_NUMBER")), 302)
    with db.tx() as con:
        if not con.execute("SELECT 1 FROM settings").fetchone():
            raise HTTPException(503, "Not set up yet")
        return RedirectResponse(ads.record(con, request.query_params), 302, headers={"Cache-Control": "no-store"})


# ---------- WhatsApp webhook ----------
@app.get("/webhook/whatsapp")
def verify(request: Request):
    q, want = request.query_params, config.env("WHATSAPP_VERIFY_TOKEN")
    if want and q.get("hub.mode") == "subscribe" and secrets.compare_digest(q.get("hub.verify_token", "").encode(), want.encode()):
        return PlainTextResponse(q.get("hub.challenge", ""))
    raise HTTPException(403, "The verify token is not right")


@app.post("/webhook/whatsapp")
async def webhook(request: Request):
    if int(request.headers.get("content-length") or 0) > 4_000_000:
        raise HTTPException(413, "Too large")
    raw = await request.body()
    if not config.whatsapp_ready() or not whatsapp.signed(raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(403, "The signature is not right")
    await run_in_threadpool(whatsapp.store, json.loads(raw))
    return {"ok": True}


# ---------- settings ----------
class Service(BaseModel):
    id: int | None = None
    name_en: str = Field(min_length=1, max_length=80)
    name_ar: str = Field("", max_length=80)
    aliases: str = Field("", max_length=300)
    price: int = Field(ge=0, le=1_000_000)
    minutes: int = Field(ge=5, le=720)


HM = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


def check_hours(v):
    for h in v:
        if h is not None and (len(h) != 2 or not all(HM.fullmatch(x) for x in h) or h[0] >= h[1]):
            raise ValueError("Closing time must be later than opening time")
    return v


class Staff(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=40)
    name_ar: str = Field("", max_length=40)
    services: list[int] = []
    hours: list[list[str] | None] = Field(min_length=7, max_length=7)
    _hours = field_validator("hours")(classmethod(lambda cls, v: check_hours(v)))


class TimeOff(BaseModel):
    staff_id: int | None = None
    first: date
    last: date
    note: str = Field("", max_length=100)


class Settings(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    address: str = Field("", max_length=200)
    capacity: int = Field(ge=1, le=50)
    assistant_on: bool
    reminder_on: bool
    reminder_hours: int = Field(ge=2, le=72)
    reminder_template: str = Field(pattern=r"^[a-z0-9_]{1,100}$")
    conversion_name: str = Field(min_length=1, max_length=100)
    notice_hours: int = Field(ge=0, le=72)
    review_on: bool
    review_link: str = Field("", max_length=300, pattern=r"^(https://\S+)?$")
    review_template: str = Field(pattern=r"^[a-z0-9_]{1,100}$")
    comeback_on: bool
    comeback_days: int = Field(ge=14, le=365)
    comeback_template: str = Field(pattern=r"^[a-z0-9_]{1,100}$")
    quick: list[str] = Field(max_length=20)
    staff: list[Staff] = Field(max_length=50)
    hours: list[list[str] | None] = Field(min_length=7, max_length=7)
    services: list[Service]

    @field_validator("hours")
    @classmethod
    def valid_hours(cls, v):
        return check_hours(v)


@app.get("/api/settings", dependencies=[Depends(owner)])
def get_settings():
    with db.tx() as con:
        return service.settings(con)


@app.put("/api/settings", dependencies=[Depends(owner)])
def put_settings(body: Settings):
    if body.assistant_on and not body.services:
        raise HTTPException(409, "Add at least one service before you turn the assistant on")
    if body.review_on and not body.review_link:
        raise HTTPException(409, "Add your Google review link first")
    with db.tx() as con:
        data = body.model_dump()
        items, team = data.pop("services"), data.pop("staff")
        data["quick"] = [q.strip()[:500] for q in data["quick"] if q.strip()]
        for k, v in data.items():
            con.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v, ensure_ascii=False)))
        keep = [s["id"] for s in items if s["id"]]
        con.execute(f"DELETE FROM services WHERE id NOT IN ({','.join('?' * len(keep))})", keep)
        for s in items:
            vals = (s["name_en"].strip(), s["name_ar"].strip(), s["aliases"].strip(), s["price"], s["minutes"])
            if s["id"]:
                con.execute("UPDATE services SET name_en=?,name_ar=?,aliases=?,price=?,minutes=? WHERE id=?", (*vals, s["id"]))
            else:
                con.execute("INSERT INTO services(name_en,name_ar,aliases,price,minutes) VALUES(?,?,?,?,?)", vals)
        keep = [p["id"] for p in team if p["id"]]
        con.execute(f"DELETE FROM staff WHERE id NOT IN ({','.join('?' * len(keep))})", keep)
        for p in team:
            vals = (p["name"].strip(), p["name_ar"].strip(), json.dumps(p["services"]), json.dumps(p["hours"]))
            if p["id"]:
                con.execute("UPDATE staff SET name=?,name_ar=?,services=?,hours=? WHERE id=?", (*vals, p["id"]))
            else:
                con.execute("INSERT INTO staff(name,name_ar,services,hours) VALUES(?,?,?,?)", vals)
        return service.settings(con)


@app.get("/api/timeoff", dependencies=[Depends(owner)])
def timeoff():
    with db.tx() as con:
        today = service.now(service.settings(con)).date().isoformat()
        return rows(con, "SELECT t.*, p.name FROM timeoff t LEFT JOIN staff p ON p.id=t.staff_id WHERE t.last>=? ORDER BY t.first, t.id", today)


@app.post("/api/timeoff", dependencies=[Depends(owner)])
def add_timeoff(body: TimeOff):
    """Appointments already booked on those days stay; the count tells the owner to look at them."""
    if body.last < body.first:
        raise HTTPException(409, "The last day can't be before the first")
    with db.tx() as con:
        con.execute("INSERT INTO timeoff(staff_id,first,last,note) VALUES(?,?,?,?)", (body.staff_id, body.first.isoformat(), body.last.isoformat(), body.note.strip()))
        n = con.execute("SELECT count(*) FROM bookings WHERE status='confirmed' AND (? IS NULL OR staff_id=?) AND start>=? AND start<? AND end>?",
                        (body.staff_id, body.staff_id, body.first.isoformat(), (body.last + timedelta(days=1)).isoformat(), service.stamp(service.now(service.settings(con))))).fetchone()[0]
    return {"booked": n}


@app.delete("/api/timeoff/{tid}", dependencies=[Depends(owner)])
def drop_timeoff(tid: int):
    with db.tx() as con:
        con.execute("DELETE FROM timeoff WHERE id=?", (tid,))
    return {"ok": True}


@app.get("/api/connections", dependencies=[Depends(owner)])
def connections():
    return {"whatsapp": config.whatsapp_ready(), "ai": bool(config.env("ANTHROPIC_API_KEY")), "telegram": config.telegram_ready(),
            "webhook": (config.public_url() or "https://your-domain") + "/webhook/whatsapp"}


@app.post("/api/connections/{name}/test", dependencies=[Depends(owner)])
def test_connection(name: Literal["whatsapp", "ai", "telegram"]):
    if not connections()[name]:
        raise HTTPException(409, "Add its keys to the .env file and restart first")
    try:
        if name == "whatsapp":
            return {"text": whatsapp.test()}
        if name == "telegram":
            worker.telegram("Test from Istiqbal. Alerts will arrive here.")
            return {"text": "Sent. Check Telegram."}
        with db.tx() as con:
            cfg = service.settings(con)
        u = brain.by_model("Hi, what time do you close on Friday?", cfg["services"], service.now(cfg).date())
        return {"text": "Working" if u.intent == "hours" else "It answered, but misread the test question"}
    except Exception as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        raise HTTPException(502, f"It did not work{f' (answer {code})' if code else ''}. Check the keys in the .env file.") from None


@app.post("/api/reset", dependencies=[Depends(owner)])
def reset():
    if not config.demo():
        raise HTTPException(403, "Only the demo can be reset")
    seed.reset()
    return {"ok": True}


# ---------- pages ----------
@app.get("/healthz")
def health():
    with db.tx() as con:
        con.execute("SELECT 1")
    return {"ok": True}


@app.get("/login")
def login_page():
    return FileResponse(STATIC / "login.html", headers={"Cache-Control": "no-cache"})


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
