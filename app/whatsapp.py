"""WhatsApp Cloud API: check and read webhooks, send messages."""
import hashlib
import hmac
import json
import time

import httpx

from . import config, db, service

TEXTLESS = {"audio": "Voice message", "image": "Photo", "video": "Video", "document": "Document", "sticker": "Sticker", "location": "Location", "contacts": "Contact card"}
RANK = {"": 0, "queued": 0, "sent": 1, "delivered": 2, "read": 3, "failed": 9}


def signed(raw, header):
    want = "sha256=" + hmac.new(config.env("WHATSAPP_APP_SECRET").encode(), raw, hashlib.sha256).hexdigest()
    return bool(config.env("WHATSAPP_APP_SECRET")) and hmac.compare_digest(want.encode(), (header or "").encode())


def store(payload):
    """Saves each event once. Meta repeats webhooks, so the key makes a repeat harmless."""
    with db.tx() as con:
        for entry in payload.get("entry") or []:
            for change in entry.get("changes") or []:
                v = change.get("value") or {}
                if change.get("field") != "messages" or (v.get("metadata") or {}).get("phone_number_id") != config.env("WHATSAPP_PHONE_ID"):
                    continue
                people = v.get("contacts") or []
                for m in v.get("messages") or []:
                    who = next((p for p in people if (m.get("from") and p.get("wa_id") == m["from"]) or (m.get("from_user_id") and p.get("user_id") == m["from_user_id"])), people[0] if len(people) == 1 else {})
                    con.execute("INSERT OR IGNORE INTO inbox(key,body) VALUES(?,?)", ("m:" + m["id"], json.dumps({"message": m, "name": (who.get("profile") or {}).get("name", "")})))
                for s in v.get("statuses") or []:
                    con.execute("INSERT OR IGNORE INTO inbox(key,body) VALUES(?,?)", (f"s:{s['id']}:{s['status']}", json.dumps({"status": s})))


def handle(row):
    """Processes one stored event. Returns False when it should be tried again later."""
    body = json.loads(row["body"])
    if "status" in body:
        return set_status(row, body["status"])
    m = body["message"]
    kind = m.get("type", "")
    text = {"text": lambda: m["text"]["body"], "button": lambda: m["button"]["text"],
            "interactive": lambda: (m["interactive"].get("button_reply") or m["interactive"].get("list_reply") or {}).get("title", "")}.get(kind, lambda: "")()
    if kind in ("reaction", "system") or (kind in ("unsupported", "unknown") and not m.get("from") and not m.get("from_user_id")):
        return mark(row)
    unreadable = not text
    if unreadable:
        caption = (m.get(kind) or {}).get("caption", "") if isinstance(m.get(kind), dict) else ""
        text = f"[{TEXTLESS.get(kind, 'Message that can only be seen in WhatsApp')}]" + (f" {caption}" if caption else "")
    ref = m.get("referral")
    ad = {"campaign": ref.get("headline") or ref.get("source_id") or "", "id": ref.get("ctwa_clid") or ref.get("source_id") or ""} if ref else None
    service.receive("+" + m["from"].lstrip("+") if m.get("from") else None, text, "whatsapp", bsuid=m.get("from_user_id"), wa_name=body.get("name", ""), ad=ad,
                    unreadable=unreadable, late=time.time() - int(m.get("timestamp") or time.time()) > 6 * 3600, inbox_id=row["id"])
    return True


def mark(row):
    with db.tx() as con:
        con.execute("UPDATE inbox SET done=1 WHERE id=?", (row["id"],))
    return True


def set_status(row, s):
    with db.tx() as con:
        msg = con.execute("SELECT * FROM messages WHERE wa_id=?", (s["id"],)).fetchone()
        if not msg:
            return False        # the status can arrive before we have saved the message id
        if RANK.get(s["status"], 0) > RANK[msg["status"]]:
            err = (s.get("errors") or [{}])[0]
            con.execute("UPDATE messages SET status=?, error=? WHERE id=?", (s["status"], str(err.get("title") or err.get("message") or "")[:200], msg["id"]))
            if s["status"] == "failed":
                service.alert(con, msg["chat_id"], "a message to them was not delivered", force=True)
        con.execute("UPDATE inbox SET done=1 WHERE id=?", (row["id"],))
    return True


class Rejected(Exception):
    """Meta refused the message; sending it again will not help."""


def url(path):
    return f"https://graph.facebook.com/{config.env('WHATSAPP_API_VERSION', 'v26.0')}/{path}"


def headers():
    return {"Authorization": "Bearer " + config.env("WHATSAPP_TOKEN")}


def send(phone, bsuid, kind, body):
    """Sends one message and returns WhatsApp's id for it."""
    msg = {"messaging_product": "whatsapp", "recipient_type": "individual", **({"to": phone} if phone else {"recipient": bsuid})}
    if kind == "text":
        msg |= {"type": "text", "text": {"body": body["text"][:4096], "preview_url": False}}
    else:
        msg |= {"type": "template", "template": {"name": body["name"], "language": {"code": body["lang"]},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in body["params"]]}]}}
    r = httpx.post(url(config.env("WHATSAPP_PHONE_ID") + "/messages"), headers=headers(), json=msg, timeout=20)
    if r.status_code == 429 or r.status_code >= 500:
        raise RuntimeError(f"WhatsApp answered {r.status_code}")
    if r.status_code >= 400:
        try:
            raise Rejected(str(r.json()["error"]["message"])[:200])
        except (KeyError, ValueError, TypeError):
            raise Rejected(f"WhatsApp answered {r.status_code}") from None
    return r.json()["messages"][0]["id"]


def test():
    r = httpx.get(url(config.env("WHATSAPP_PHONE_ID")), params={"fields": "display_phone_number,verified_name"}, headers=headers(), timeout=15)
    r.raise_for_status()
    return "Connected to " + r.json().get("display_phone_number", "your number")
