"""Fictional demo data. Chats are made by running real conversations through the assistant."""
import json
from datetime import datetime, timedelta

from . import config, db, service

SETTINGS = {
    "name": "Noor & Sage Salon", "address": "Shop 4, Palm Court, Al Wasl Road, Dubai", "timezone": "Asia/Dubai",
    "currency": "AED", "currency_ar": "درهم", "assistant_on": True, "capacity": 2, "country_code": "971",
    "reminder_on": True, "reminder_hours": 24, "reminder_template": "appointment_reminder", "notice_hours": 2,
    "review_on": False, "review_link": "https://g.page/r/example/review", "review_template": "visit_review",
    "comeback_on": False, "comeback_days": 45, "comeback_template": "come_back",
    "quick": ["Thank you, we'll check and reply shortly.", "Parking is free behind the building.", "شكراً لك، راح نتأكد ونرد عليك قريباً."],
    "conversion_name": "WhatsApp booking",
    "hours": [["10:00", "22:00"]] * 4 + [["14:00", "22:00"]] + [["10:00", "22:00"]] * 2,
}
SERVICES = [
    ("HydraFacial", "هيدرافيشل", "hydra facial,hydra,هيدرا فيشل,هايدرافيشل", 420, 60),
    ("Gel Manicure", "مناكير جل", "manicure,gel nails,مناكير,اظافر", 130, 45),
    ("Spa Pedicure", "بديكير سبا", "pedicure,بديكير,باديكير", 160, 60),
    ("Balayage", "بالياج", "highlights,بلياج", 890, 180),
    ("Blow Dry", "سشوار", "blowdry,blow-dry,استشوار", 120, 45),
    ("Event Makeup", "مكياج مناسبات", "makeup,make up,ميكب,مكياج", 520, 90),
]
STAFF = [  # name, Arabic name, services by position, hours
    ("Maya", "مايا", [2, 3], [["10:00", "19:00"]] * 4 + [["14:00", "22:00"], ["10:00", "19:00"], None]),
    ("Dana", "دانا", [1, 6], [["12:00", "22:00"]] * 4 + [["14:00", "22:00"], ["10:00", "22:00"], ["12:00", "22:00"]]),
    ("Rita", "ريتا", [4, 5, 6, 2], [["10:00", "22:00"]] * 4 + [["14:00", "22:00"]] + [["10:00", "22:00"]] * 2),
]
PAST = [  # phone, name, service by position, days ago, start, how it went, agreed to offers
    ("+971500000101", "", 2, 34, "15:00", "came", 0), ("+971500000201", "Huda", 1, 52, "13:00", "came", 1), ("+971500000201", "Huda", 6, 80, "17:00", "came", 1),
    ("+971500000202", "Lina", 4, 20, "11:00", "noshow", 0), ("+971500000203", "نورة", 3, 1, "14:30", "came", 1),
]
TALKS = [  # minutes ago, phone, what the customer writes
    (290, "+971500000107", ["Hi", "how much is event makeup?", "yes", "tomorrow", "5pm", "Reem"]),
    (205, "+971500000106", ["Do you have parking?"]),
    (160, "+971500000105", ["Hello", "I want to talk to a person please"]),
    (125, "+971500000104", ["I'd like to book balayage tomorrow at 11am", "Priya"]),
    (90, "+971500000103", ["Are you open on Friday?", "How much is a pedicure?"]),
    (48, "+971500000102", ["مرحبا", "كم سعر الهيدرافيشل؟", "ابي احجز بكرة الساعة 4 مساء", "سارة"]),
    (12, "+971500000101", ["Hi! Can I book a gel manicure tomorrow at 2pm?", "Mariam"]),
]

CLICKS = [  # code used by a customer above, source, campaign, click id, clicks in all
    ("HYDRA2", "Google Ads", "HydraFacial Dubai", "demo-click-0102", 38), ("BALAY2", "Google Ads", "Balayage offer", "demo-click-0104", 21),
    ("PEDIC2", "Google Ads", "Nails near me", "demo-click-0103", 17), ("MAKEP2", "Instagram", "Event makeup reel", "", 12),
]
FROM_AD = {"0102": "HYDRA2", "0104": "BALAY2", "0103": "PEDIC2", "0107": "MAKEP2"}


def defaults(con, **changes):
    con.executemany("INSERT INTO settings VALUES(?,?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in {**SETTINGS, **changes}.items()])


def reset():
    db.init()
    with db.tx() as con:
        for t in ("timeoff", "outbox", "inbox", "bookings", "messages", "chats", "customers", "clicks", "staff", "services", "settings"):
            con.execute(f"DELETE FROM {t}")
        defaults(con)
        con.executemany("INSERT INTO services(name_en,name_ar,aliases,price,minutes) VALUES(?,?,?,?,?)", SERVICES)
        ids = [r["id"] for r in con.execute("SELECT id FROM services ORDER BY id")]
        for name, ar, does, hours in STAFF:
            con.execute("INSERT INTO staff(name,name_ar,services,hours) VALUES(?,?,?,?)", (name, ar, json.dumps([ids[i - 1] for i in does]), json.dumps(hours)))
        today = service.now(service.settings(con)).date()
        for phone, name, n, ago, hm, went, promo in PAST if TALKS else []:
            start = datetime.fromisoformat(f"{today - timedelta(days=ago)}T{hm}:00")
            s = dict(con.execute("SELECT * FROM services WHERE id=?", (ids[n - 1],)).fetchone())
            cid = service.find_customer(con, phone, None, "ar" if service.brain.language(name) == "ar" else "en", service.stamp(start))
            con.execute("UPDATE customers SET name=?, interest=?, promo=? WHERE id=?", (name, s["name_en"], promo, cid))
            bid = service.add_booking(con, cid, s, start, "team")
            con.execute("UPDATE bookings SET created=?, outcome=? WHERE id=?", (service.stamp(start - timedelta(days=2)), went, bid))
        at = service.stamp(service.now(service.settings(con)) - timedelta(days=1))
        for code, source, campaign, gclid, n in CLICKS if TALKS else []:
            con.executemany("INSERT INTO clicks(code,source,campaign,gclid,at) VALUES(?,?,?,?,?)", [(code if i == 0 else None, source, campaign, gclid if i == 0 else "", at) for i in range(n)])
    for ago, phone, lines in TALKS:
        for i, line in enumerate(lines):
            code = FROM_AD.get(phone[-4:]) if i == 0 else None
            out = service.receive(phone, line + (f" (Ref: {code})" if code else ""))
        with db.tx() as con:
            for r in con.execute("SELECT id,at FROM messages WHERE chat_id=?", (out["chat_id"],)).fetchall():
                at = service.stamp(datetime.fromisoformat(r["at"]) - timedelta(minutes=ago))
                con.execute("UPDATE messages SET at=? WHERE id=?", (at, r["id"]))
            con.execute("UPDATE chats SET updated=? WHERE id=?", (at, out["chat_id"]))
            if phone.endswith("0107"):
                con.execute("UPDATE chats SET status='closed' WHERE id=?", (out["chat_id"],))


def ensure():
    """Demo mode starts with sample data. A live install starts empty and waits for the owner's setup."""
    db.init()
    with db.tx() as con:
        empty = not con.execute("SELECT 1 FROM settings").fetchone()
        if not empty:
            fresh = {**SETTINGS, "review_link": "", "quick": []}
            con.executemany("INSERT OR IGNORE INTO settings VALUES(?,?)", [(k, json.dumps(v, ensure_ascii=False)) for k, v in fresh.items()])
    if empty and config.demo():
        reset()
