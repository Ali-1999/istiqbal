"""Conversation flow, bookings and handover. Every reply is a template filled from Settings."""
import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import brain, config, db

STEP = 30          # minutes between offered start times
MAX_DAYS = 90
WINDOW = 24 * 3600  # WhatsApp allows free text only this long after the customer's last message
REF = re.compile(r"\s*\(?\bref:\s*([A-Z2-9]{6})\b\)?", re.I)
DAY_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]


def settings(con):
    s = {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT * FROM settings")}
    s["services"] = [dict(r) for r in con.execute("SELECT * FROM services ORDER BY id")]
    return s


def now(cfg):
    return datetime.now(ZoneInfo(cfg["timezone"])).replace(tzinfo=None, microsecond=0)


def stamp(dt):
    return dt.isoformat(timespec="seconds")


def f_time(hm, lang):
    h, m = int(hm[:2]), hm[3:5]
    half = ("am" if h < 12 else "pm") if lang == "en" else ("صباحاً" if h < 12 else "مساءً")
    return f"{h % 12 or 12}:{m} {half}"


def f_day(d, lang):
    return f"{DAY_EN[d.weekday()]} {d.day} {d:%b}" if lang == "en" else f"{DAY_AR[d.weekday()]} {d.day}/{d.month}"


def sname(s, lang):
    return (s["name_ar"] or s["name_en"]) if lang == "ar" else s["name_en"]


# ---------- slots ----------
def free_slots(con, cfg, d, minutes, skip=0):
    hours = cfg["hours"][d.weekday()]
    if not hours:
        return []
    base = datetime.combine(d, datetime.min.time())
    at = lambda hm: base + timedelta(hours=int(hm[:2]), minutes=int(hm[3:]))
    t, close, current = at(hours[0]), at(hours[1]), now(cfg)
    busy = con.execute("SELECT start,end FROM bookings WHERE status='confirmed' AND start<? AND end>? AND id<>?",
                       (stamp(close), stamp(t), skip)).fetchall()
    out = []
    while t + timedelta(minutes=minutes) <= close:
        a, b = stamp(t), stamp(t + timedelta(minutes=minutes))
        if t > current and sum(r["start"] < b and r["end"] > a for r in busy) < cfg["capacity"]:
            out.append(t.strftime("%H:%M"))
        t += timedelta(minutes=STEP)
    return out


# ---------- replies ----------
def price_line(cfg, s, lang):
    return (f"{s['name_en']}: {cfg['currency']} {s['price']}, {s['minutes']} minutes" if lang == "en"
            else f"{sname(s, 'ar')}: {s['price']} {cfg['currency_ar']}، {s['minutes']} دقيقة")


def menu(cfg, lang):
    return "\n".join("• " + price_line(cfg, s, lang) for s in cfg["services"])


def hours_text(cfg, lang, d=None):
    closed = "closed" if lang == "en" else "مغلق"
    span = lambda h: f"{f_time(h[0], lang)} - {f_time(h[1], lang)}" if h else closed
    if d:
        h = cfg["hours"][d.weekday()]
        if lang == "en":
            return f"On {f_day(d, lang)} we're open {span(h)}." if h else f"We're closed on {f_day(d, lang)}."
        return f"{f_day(d, lang)}: {span(h)}."
    names = DAY_EN if lang == "en" else DAY_AR
    return ("Our hours:\n" if lang == "en" else "أوقات الدوام:\n") + "\n".join(f"{n}: {span(h)}" for n, h in zip(names, cfg["hours"]))


T = {
    "greet": ("Hello, and welcome to {name}! I can help with prices, opening hours and appointments. What would you like?",
              "أهلاً وسهلاً في {name}! أقدر أساعدك بالأسعار وأوقات الدوام وحجز المواعيد. كيف أقدر أخدمك؟"),
    "find_time": ("Would you like me to find you a time?", "تحب أشوف لك موعد متاح؟"),
    "ask_service": ("Which service would you like to book?", "أي خدمة تحب تحجز؟"),
    "ask_date": ("Which day suits you for {service}?", "أي يوم يناسبك لـ{service}؟"),
    "ask_time": ("Free times on {day}: {slots}. Which one works for you?", "الأوقات المتاحة {day}: {slots}. أي وقت يناسبك؟"),
    "ask_name": ("{when} is free. What name should I put the booking under?", "{when} متاح. باسم من أسجل الحجز؟"),
    "taken": ("Sorry, {time} on {day} isn't free. The closest times are {slots}.", "عذراً، الساعة {time} {day} غير متاحة. أقرب الأوقات: {slots}."),
    "full": ("Sorry, there's nothing free on {day}. Which other day works?", "عذراً، لا يوجد وقت متاح {day}. أي يوم ثاني يناسبك؟"),
    "closed": ("We're closed on {day}. Which other day works?", "نحن مغلقون {day}. أي يوم ثاني يناسبك؟"),
    "bad_date": ("I can only book from today up to {n} days ahead. Which day works?", "أقدر أحجز من اليوم وحتى {n} يوم قدام. أي يوم يناسبك؟"),
    "booked": ("You're booked! ✅\n{service}\n{day}, {time}\n{address}\nMessage us here if you need to change it.",
               "تم الحجز! ✅\n{service}\n{day} الساعة {time}\n{address}\nراسلنا هنا لأي تغيير."),
    "no_price": ("These are the services and prices I have:\n{menu}\nIf yours isn't here, shall I ask the team?",
                 "هذه الخدمات والأسعار الموجودة عندي:\n{menu}\nإذا خدمتك غير موجودة، تحب أسأل الفريق؟"),
    "unknown": ("I don't have that information. Shall I ask the team to reply to you?", "ما عندي هذه المعلومة. تحب أطلب من الفريق يرد عليك؟"),
    "known_only": ("What I have on this is:\n{line}\nI don't have more than that. Shall I ask the team?", "المعلومات الموجودة عندي:\n{line}\nما عندي أكثر من ذلك. تحب أسأل الفريق؟"),
    "handover": ("Of course. I've passed this chat to our team and someone will reply here.", "أكيد. حولت المحادثة للفريق وراح يردون عليك هنا."),
    "medical": ("That's one for our team, not me. I've passed them this chat and someone will reply here. If it feels urgent, please contact a doctor or emergency services.",
                "هذا السؤال يجاوب عليه الفريق وليس أنا. حولت لهم المحادثة وراح يردون عليك هنا. إذا كان الأمر عاجلاً، تواصل مع طبيب أو الطوارئ."),
    "confused": ("Sorry, I'm not following. I've passed this chat to our team and someone will reply here.", "عذراً، ما فهمت عليك. حولت المحادثة للفريق وراح يردون عليك هنا."),
    "retry": ("Sorry, I didn't catch that.", "عذراً، ما فهمت."),
    "cancel_ask": ("Shall I cancel your {service} on {day} at {time}?", "تحب ألغي موعد {service} {day} الساعة {time}؟"),
    "cancelled": ("Done, your appointment is cancelled.", "تم إلغاء موعدك."),
    "cancel_none": ("I can't find an upcoming appointment under this number. Shall I ask the team?", "ما لقيت موعد قادم على هذا الرقم. تحب أسأل الفريق؟"),
    "stopped": ("No problem, I haven't booked anything. Message me any time.", "ولا يهمك، ما حجزت شيء. راسلنا في أي وقت."),
    "fine": ("No problem. Message me any time.", "ولا يهمك. راسلنا في أي وقت."),
    "thanks": ("You're welcome!", "العفو!"),
    "optout": ("Done. We won't send you reminders any more. You can still message us here.", "تم. لن نرسل لك تذكيرات بعد الآن. تقدر تراسلنا هنا في أي وقت."),
    "noted": ("Great, see you on {day} at {time}!", "ممتاز، نشوفك {day} الساعة {time}!"),
    "cant_read": ("I can only read text. I've passed this chat to our team and someone will reply here.", "أقدر أقرأ النصوص فقط. حولت المحادثة للفريق وراح يردون عليك هنا."),
    "reminder": ("Hello {person}, this is a reminder of your {service} appointment at {name} on {day} at {time}. Reply here if you need to change it.",
                 "مرحباً {person}، نذكرك بموعد {service} في {name} يوم {day} الساعة {time}. راسلنا هنا إذا احتجت أي تغيير."),
    "no_address": ("I don't have the address. Shall I ask the team?", "العنوان غير موجود عندي. تحب أسأل الفريق؟"),
}


class Turn:
    """Handles one customer message inside one transaction."""

    def __init__(self, con, cfg, chat, customer, lang, u, text):
        self.con, self.cfg, self.chat, self.customer, self.lang, self.u, self.text = con, cfg, chat, customer, lang, u, text
        self.draft = json.loads(chat["draft"])
        self.status = "ai"

    def say(self, key, **kw):
        return T[key][self.lang == "ar"].format(name=self.cfg["name"], **kw)

    def service(self, sid):
        return next((s for s in self.cfg["services"] if s["id"] == sid), None)

    def slots(self, items):
        return (", " if self.lang == "en" else "، ").join(f_time(x, self.lang) for x in items)

    def hand(self, key="handover"):
        self.status, self.draft = "needs", {}
        return self.say(key)

    def offer(self, what, reply):
        self.draft["offer"] = what
        return reply

    def with_pending(self, reply):
        """Answer a side question, then return to the unfinished booking."""
        return reply + ("\n\n" + self.book() if self.draft.get("awaiting") else "")

    def run(self):
        u, d = self.u, self.draft
        offer = d.pop("offer", None)
        awaiting = d.get("awaiting")
        if u.name and (awaiting == "name" or not self.customer["name"]):
            self.customer["name"] = u.name
        if u.intent in ("human", "reschedule"):
            return self.hand()
        if u.intent == "medical":
            return self.hand("medical")
        if u.intent == "optout":
            self.customer["remind"], self.draft = 0, {}
            return self.say("optout")
        if u.intent == "yes" and offer:
            if offer == "team":
                return self.hand()
            if offer == "book":
                return self.book()
            if offer.startswith("cancel:"):
                self.con.execute("UPDATE bookings SET status='cancelled' WHERE id=? AND customer_id=?", (int(offer[7:]), self.customer["id"]))
                return self.say("cancelled")
        if u.intent == "yes" and not awaiting:
            b = self.upcoming()
            if not b:
                return self.say("greet")
            start = datetime.fromisoformat(b["start"])
            return self.say("noted", day=f_day(start, self.lang), time=f_time(start.strftime("%H:%M"), self.lang))
        if u.intent == "no":
            self.draft = {}
            return self.say("stopped" if awaiting else "fine")
        if u.intent == "cancel":
            if awaiting:
                self.draft = {}
                return self.say("stopped")
            return self.cancel()
        if u.intent == "price":
            return self.price()
        if u.intent == "hours":
            d.pop("miss", None)
            return self.with_pending(hours_text(self.cfg, self.lang, date.fromisoformat(u.date) if u.date else None))
        if u.intent == "location":
            if not self.cfg["address"]:
                return self.offer("team", self.say("no_address"))
            return self.with_pending(self.cfg["address"])
        if u.intent == "services":
            return self.with_pending(menu(self.cfg, self.lang)) if awaiting else self.offer("book", menu(self.cfg, self.lang) + "\n" + self.say("find_time"))
        progress = u.services or u.date or u.time or (u.name and awaiting == "name")
        if u.intent == "book" or (awaiting and progress) or (d.get("service") and (u.date or u.time)):
            return self.book(fresh=True)
        if u.services:
            s = self.service(u.services[0])
            d["service"] = s["id"]
            self.customer["interest"] = s["name_en"]
            if u.extra:
                return self.offer("team", self.say("known_only", line=price_line(self.cfg, s, self.lang)))
            return self.offer("book", price_line(self.cfg, s, self.lang) + ".\n" + self.say("find_time"))
        if u.intent == "thanks":
            return self.say("thanks")
        if u.intent == "greeting":
            return self.say("greet")
        question = "?" in self.text or "؟" in self.text
        d["miss"] = d.get("miss", 0) + 1
        if d["miss"] >= 3:
            return self.hand("confused")
        if awaiting and not question:
            return self.say("retry") + " " + self.book()
        return self.offer("team", self.say("unknown"))

    def price(self):
        u, d = self.u, self.draft
        ids = u.services
        # "how much is it?" may use the last service; "how much is botox?" must not.
        if not ids and not u.extra and d.get("service"):
            ids = [d["service"]]
        found = [s for s in map(self.service, ids) if s]
        if not found:
            return self.offer("team", self.say("no_price", menu=menu(self.cfg, self.lang)))
        d.pop("miss", None)
        self.customer["interest"] = found[0]["name_en"]
        lines = "\n".join(price_line(self.cfg, s, self.lang) for s in found)
        if d.get("awaiting"):
            return self.with_pending(lines + ".")
        if len(found) == 1:
            d["service"] = found[0]["id"]
        return self.offer("book", lines + ".\n" + self.say("find_time"))

    def upcoming(self):
        return self.con.execute("SELECT * FROM bookings WHERE customer_id=? AND status='confirmed' AND start>? ORDER BY start LIMIT 1",
                                (self.customer["id"], stamp(now(self.cfg)))).fetchone()

    def cancel(self):
        b = self.upcoming()
        if not b:
            return self.offer("team", self.say("cancel_none"))
        start = datetime.fromisoformat(b["start"])
        return self.offer(f"cancel:{b['id']}", self.say("cancel_ask", service=(b["service_ar"] or b["service_en"]) if self.lang == "ar" else b["service_en"],
                                                        day=f_day(start, self.lang), time=f_time(start.strftime("%H:%M"), self.lang)))

    def book(self, fresh=False):
        u, d = self.u, self.draft
        if fresh:
            d.pop("miss", None)
            if len(u.services) == 1:
                d["service"] = u.services[0]
            elif u.services or (u.intent == "book" and u.extra and not d.get("awaiting")):
                d.pop("service", None)       # unclear or unknown treatment: ask, never assume
            if u.date:
                d["date"] = u.date
                d.pop("time", None)
            if u.time:
                d["time"], d["ampm"] = u.time, u.ampm_known
        s = self.service(d.get("service"))
        if not s:
            d["awaiting"] = "service"
            return self.say("ask_service") + "\n" + menu(self.cfg, self.lang)
        self.customer["interest"] = s["name_en"]
        label = sname(s, self.lang)
        if not d.get("date"):
            d["awaiting"] = "date"
            return self.say("ask_date", service=label)
        day, today = date.fromisoformat(d["date"]), now(self.cfg).date()

        def another_day(key, **kw):
            d.pop("date", None)
            d["awaiting"] = "date"
            return self.say(key, **kw)

        if not today <= day <= today + timedelta(days=MAX_DAYS):
            return another_day("bad_date", n=MAX_DAYS)
        nice = f_day(day, self.lang)
        if not self.cfg["hours"][day.weekday()]:
            return another_day("closed", day=nice)
        free = free_slots(self.con, self.cfg, day, s["minutes"])
        if not free:
            return another_day("full", day=nice)
        if not d.get("time"):
            d["awaiting"] = "time"
            pick = free if len(free) <= 6 else [free[round(i * (len(free) - 1) / 5)] for i in range(6)]
            return self.say("ask_time", day=nice, slots=self.slots(pick))
        t = d["time"]
        if not d.get("ampm", True):          # "at 4": take the reading that falls inside opening hours
            later = "%02d%s" % ((int(t[:2]) + 12) % 24, t[2:])
            opening, closing = self.cfg["hours"][day.weekday()]
            t = t if opening <= t < closing else later if opening <= later < closing else t
            d["time"], d["ampm"] = t, True
        mins = lambda x: int(x[:2]) * 60 + int(x[3:])

        def taken():
            near = sorted(sorted(free, key=lambda x: abs(mins(x) - mins(t)))[:3])
            d.pop("time", None)
            d["awaiting"] = "time"
            return self.say("taken", time=f_time(t, self.lang), day=nice, slots=self.slots(near))

        if t not in free:
            return taken()
        when = f"{nice}, {f_time(t, self.lang)}" if self.lang == "en" else f"{nice} الساعة {f_time(t, self.lang)}"
        if not self.customer["name"]:
            d["awaiting"] = "name"
            return self.say("ask_name", when=when)
        start = datetime.fromisoformat(f"{day}T{t}:00")
        try:
            add_booking(self.con, self.customer["id"], s, start)
        except sqlite3.IntegrityError:
            return taken()
        self.draft = {}
        return self.say("booked", service=label, day=nice, time=f_time(t, self.lang), address=self.cfg["address"])


def add_booking(con, customer_id, s, start, made_by="ai"):
    at = now(settings(con))
    click = con.execute("SELECT k.id FROM customers c JOIN clicks k ON k.id=c.click_id WHERE c.id=? AND k.at>?",
                        (customer_id, stamp(at - timedelta(days=90)))).fetchone()
    return con.execute("INSERT INTO bookings(customer_id,service_en,service_ar,price,start,end,created,made_by,click_id) VALUES(?,?,?,?,?,?,?,?,?)",
                       (customer_id, s["name_en"], s["name_ar"], s["price"], stamp(start), stamp(start + timedelta(minutes=s["minutes"])),
                        stamp(at), made_by, click["id"] if click else None)).lastrowid


# ---------- messages ----------
def add_message(con, chat_id, sender, text, at, by_name=""):
    """Saves a message. On a WhatsApp chat, anything we write is queued for sending in the same transaction."""
    mid = con.execute("INSERT INTO messages(chat_id,sender,text,at,by_name) VALUES(?,?,?,?,?)", (chat_id, sender, text, at, by_name)).lastrowid
    con.execute("UPDATE chats SET updated=?, unread=CASE WHEN ?='customer' THEN unread+1 WHEN ?='team' THEN 0 ELSE unread END WHERE id=?",
                (at, sender, sender, chat_id))
    if sender != "customer" and con.execute("SELECT 1 FROM chats WHERE id=? AND channel='whatsapp'", (chat_id,)).fetchone():
        queue(con, "text", {"text": text}, chat_id, mid)
    return mid


def queue(con, kind, body, chat_id=None, message_id=None):
    con.execute("INSERT INTO outbox(kind,chat_id,message_id,body) VALUES(?,?,?,?)", (kind, chat_id, message_id, json.dumps(body, ensure_ascii=False)))
    if message_id:
        con.execute("UPDATE messages SET status='queued' WHERE id=?", (message_id,))


def alert(con, chat_id, why, force=False):
    """Phone alert to the team, at most one per chat every 10 minutes. Carries no message text."""
    if not config.telegram_ready():
        return
    c = con.execute("SELECT ch.alerted, coalesce(nullif(c.name,''), nullif(c.wa_name,''), c.phone, 'A customer') who FROM chats ch JOIN customers c ON c.id=ch.customer_id WHERE ch.id=?", (chat_id,)).fetchone()
    t = int(time.time())
    if force or t - c["alerted"] >= 600:
        queue(con, "telegram", {"text": f"{c['who']}: {why}" + (f"\n{config.public_url()}/#chats" if config.public_url() else "")})
        con.execute("UPDATE chats SET alerted=? WHERE id=?", (t, chat_id))


def find_customer(con, phone, bsuid, lang, at):
    """WhatsApp may send a phone number, a user id, or both. Either one finds the same customer."""
    by_phone = con.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone() if phone else None
    by_id = con.execute("SELECT * FROM customers WHERE bsuid=?", (bsuid,)).fetchone() if bsuid else None
    row = by_phone or by_id
    if not row:
        cid = con.execute("INSERT INTO customers(phone,bsuid,lang,created) VALUES(?,?,?,?)", (phone or None, bsuid or None, lang, at)).lastrowid
        return cid
    if by_phone and by_id and by_phone["id"] != by_id["id"]:
        con.execute("UPDATE customers SET bsuid=NULL WHERE id=?", (by_id["id"],))
    con.execute("UPDATE customers SET phone=coalesce(phone,?), bsuid=coalesce(?,bsuid) WHERE id=?", (phone or None, bsuid or None, row["id"]))
    return row["id"]


def open_chat(con, customer_id, channel, at):
    con.execute("INSERT OR IGNORE INTO chats(customer_id,channel,updated) VALUES(?,?,?)", (customer_id, channel, at))
    return con.execute("SELECT * FROM chats WHERE customer_id=?", (customer_id,)).fetchone()


def receive(phone, text, channel="demo", bsuid=None, wa_name="", ad=None, unreadable=False, late=False, inbox_id=None):
    """The one entry point for a customer message, whichever channel it came from."""
    ref = REF.search(text)
    text = (REF.sub("", text) if ref else text).strip()[:2000] or "Hello"
    lang = brain.language(text)
    with db.tx() as con:
        cfg = settings(con)
        at = stamp(now(cfg))
        cid = find_customer(con, phone, bsuid, lang, at)
        chat = open_chat(con, cid, channel, at)
        click = con.execute("SELECT id FROM clicks WHERE code=?", (ref[1].upper(),)).fetchone() if ref else None
        click_id = click["id"] if click else None
        if ad:
            click_id = con.execute("INSERT INTO clicks(source,campaign,other_id,at) VALUES('Meta ad',?,?,?)", (ad["campaign"][:120], ad["id"][:300], at)).lastrowid
        if click_id:
            con.execute("UPDATE customers SET click_id=? WHERE id=?", (click_id, cid))
        if wa_name:
            con.execute("UPDATE customers SET wa_name=? WHERE id=?", (wa_name[:60], cid))
        add_message(con, chat["id"], "customer", text, at)
        if not unreadable:
            con.execute("UPDATE customers SET lang=? WHERE id=?", (lang, cid))
        else:
            lang = con.execute("SELECT lang FROM customers WHERE id=?", (cid,)).fetchone()["lang"]
        status = "ai" if chat["status"] == "closed" else chat["status"]
        fresh_handover = status == "ai" and (unreadable or late or not cfg["assistant_on"])
        reply = None
        if fresh_handover:
            status = "needs"
            if unreadable and not late and cfg["assistant_on"]:
                reply = T["cant_read"][lang == "ar"]
                add_message(con, chat["id"], "ai", reply, at)
        con.execute("UPDATE chats SET status=?, channel=?, last_in=?, draft=CASE WHEN ?='ai' THEN draft ELSE '{}' END WHERE id=?",
                    (status, channel, int(time.time()), status, chat["id"]))
        if status != "ai":
            alert(con, chat["id"], "is waiting for a reply")
        if inbox_id:
            con.execute("UPDATE inbox SET done=1 WHERE id=?", (inbox_id,))
    result = {"chat_id": chat["id"], "reply": reply, "status": status, "understood": None}
    if status != "ai":
        return result
    try:
        return answer(chat["id"], text, lang, result)
    except Exception:
        to_team(chat["id"])
        raise


def to_team(chat_id):
    """Safety net: a customer the assistant failed to answer goes to a person."""
    with db.tx() as con:
        con.execute("UPDATE chats SET status='needs', draft='{}', unread=max(unread,1) WHERE id=?", (chat_id,))
        alert(con, chat_id, "is waiting for a reply")


def answer(chat_id, text, lang, result):
    with db.tx() as con:
        cfg = settings(con)
        chat = con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
    # Thinking happens outside the transaction, so the team can take over meanwhile.
    u = brain.understand(text, cfg["services"], now(cfg).date(), json.loads(chat["draft"]).get("awaiting"))
    with db.tx() as con:
        chat = con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
        if not chat or chat["status"] != "ai":
            return {**result, "status": chat["status"] if chat else "closed"}
        cfg = settings(con)
        cust = dict(con.execute("SELECT * FROM customers WHERE id=?", (chat["customer_id"],)).fetchone())
        turn = Turn(con, cfg, chat, cust, lang, u, text)
        reply = turn.run()
        add_message(con, chat_id, "ai", reply, stamp(now(cfg)))
        con.execute("UPDATE customers SET name=?,interest=?,remind=? WHERE id=?", (cust["name"], cust["interest"], cust["remind"], cust["id"]))
        con.execute("UPDATE chats SET status=?,draft=?,unread=CASE WHEN ?='ai' THEN 0 ELSE unread END,alerted=0 WHERE id=?",
                    (turn.status, json.dumps(turn.draft), turn.status, chat_id))
        if turn.status == "needs":
            alert(con, chat_id, "asked for the team")
    names = [s["name_en"] for s in cfg["services"] if s["id"] in u.services]
    return {**result, "reply": reply, "status": turn.status,
            "understood": {"intent": u.intent, "service": ", ".join(names), "date": u.date, "time": u.time, "source": u.source}}


class Refused(Exception):
    """A request that can't be done; the message is shown to the user."""


def team_reply(chat_id, text, by_name=""):
    with db.tx() as con:
        chat = con.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
        if not chat:
            return False
        if not can_write(chat):
            raise Refused("The customer's last message is more than 24 hours old. WhatsApp only lets you write again after they message you.")
        add_message(con, chat_id, "team", text.strip(), stamp(now(settings(con))), by_name)
        con.execute("UPDATE chats SET status='team', draft='{}', alerted=0 WHERE id=?", (chat_id,))
    return True


def can_write(chat):
    return chat["channel"] != "whatsapp" or time.time() - chat["last_in"] < WINDOW


# ---------- bookings made by the team ----------
def clean_phone(raw, cfg):
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0"):
        digits = cfg["country_code"] + digits[1:]
    elif not digits.startswith(cfg["country_code"]):
        digits = cfg["country_code"] + digits
    if not 8 <= len(digits) <= 15:
        raise Refused("Check the phone number. Write it with the country code, for example +971 50 123 4567.")
    return "+" + digits


def book_by_hand(name, phone, service_id, start, remind):
    with db.tx() as con:
        cfg = settings(con)
        s = next((x for x in cfg["services"] if x["id"] == service_id), None)
        if not s:
            raise Refused("Choose a service")
        if start.strftime("%H:%M") not in free_slots(con, cfg, start.date(), s["minutes"]):
            raise Refused("This time is no longer free. Choose another one.")
        cid = find_customer(con, clean_phone(phone, cfg), None, "en", stamp(now(cfg)))
        con.execute("UPDATE customers SET name=?, interest=?, remind=? WHERE id=?", (name.strip(), s["name_en"], int(remind), cid))
        return add_booking(con, cid, s, start, "team")


def move_booking(booking_id, start):
    with db.tx() as con:
        cfg = settings(con)
        b = con.execute("SELECT * FROM bookings WHERE id=? AND status='confirmed'", (booking_id,)).fetchone()
        if not b:
            raise Refused("This appointment no longer exists")
        length = datetime.fromisoformat(b["end"]) - datetime.fromisoformat(b["start"])
        if start.strftime("%H:%M") not in free_slots(con, cfg, start.date(), int(length.total_seconds() // 60), booking_id):
            raise Refused("This time is no longer free. Choose another one.")
        con.execute("UPDATE bookings SET start=?, end=?, reminded='' WHERE id=?", (stamp(start), stamp(start + length), booking_id))


# ---------- reminders ----------
def remind(con, cfg, b):
    """Sends one reminder. Returns why not, or None when it went out."""
    c = con.execute("SELECT * FROM customers WHERE id=?", (b["customer_id"],)).fetchone()
    if not c["remind"]:
        return "This customer did not agree to reminders, or asked us to stop."
    if not config.whatsapp_ready() and not config.demo():
        return "Connect WhatsApp first."
    at = stamp(now(cfg))
    chat = open_chat(con, c["id"], "whatsapp" if config.whatsapp_ready() else "demo", at)
    lang, start = c["lang"], datetime.fromisoformat(b["start"])
    parts = dict(person=c["name"] or c["wa_name"] or ("عميلنا العزيز" if lang == "ar" else "there"), service=(b["service_ar"] or b["service_en"]) if lang == "ar" else b["service_en"],
                 name=cfg["name"], day=f_day(start, lang), time=f_time(start.strftime("%H:%M"), lang))
    mid = con.execute("INSERT INTO messages(chat_id,sender,text,at) VALUES(?,'ai',?,?)", (chat["id"], T["reminder"][lang == "ar"].format(**parts), at)).lastrowid
    con.execute("UPDATE chats SET updated=? WHERE id=?", (at, chat["id"]))
    if chat["channel"] == "whatsapp":
        queue(con, "template", {"name": cfg["reminder_template"], "lang": lang, "params": [parts[k] for k in ("person", "service", "name", "day", "time")]}, chat["id"], mid)
    con.execute("UPDATE bookings SET reminded=? WHERE id=?", (at, b["id"]))


def send_due_reminders():
    with db.tx() as con:
        cfg = settings(con)
        if not cfg or not cfg.get("reminder_on"):
            return 0
        t, ahead, n = now(cfg), timedelta(hours=cfg["reminder_hours"]), 0
        for b in con.execute("SELECT b.* FROM bookings b JOIN customers c ON c.id=b.customer_id WHERE b.status='confirmed' AND b.reminded='' AND c.remind=1 AND b.start>? AND b.start<=?",
                             (stamp(t + timedelta(hours=1)), stamp(t + ahead))).fetchall():
            if b["created"] > stamp(datetime.fromisoformat(b["start"]) - ahead):
                continue        # booked after the reminder time: they have only just arranged it
            n += remind(con, cfg, b) is None
        return n
