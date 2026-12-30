"""Background work: incoming webhooks, outgoing messages, reminders, daily backup."""
import json
import logging
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

import httpx

from . import config, db, service, whatsapp

log = logging.getLogger("worker")
stop = threading.Event()
INBOX_TRIES, OUTBOX_TRIES = 6, 7


def telegram(text):
    r = httpx.post(f"https://api.telegram.org/bot{config.env('TELEGRAM_BOT_TOKEN')}/sendMessage", timeout=15,
                   json={"chat_id": config.env("TELEGRAM_CHAT_ID"), "text": text, "disable_web_page_preview": True})
    if r.status_code != 200:
        raise RuntimeError(f"Telegram answered {r.status_code}")


def read_inbox():
    with db.tx() as con:
        row = con.execute("SELECT * FROM inbox WHERE done=0 AND next_at<=? ORDER BY id LIMIT 1", (int(time.time()),)).fetchone()
    if not row:
        return False
    ok = False
    try:
        ok = whatsapp.handle(row)
    except Exception as e:
        log.error("incoming event %s failed: %s", row["id"], type(e).__name__)
    if not ok:
        with db.tx() as con:
            con.execute("UPDATE inbox SET tries=tries+1, next_at=?, done=CASE WHEN tries+1>=? THEN 1 ELSE done END WHERE id=? AND done=0",
                        (int(time.time()) + 5 * 2 ** row["tries"], INBOX_TRIES, row["id"]))
    return True


def send_outbox():
    with db.tx() as con:
        # Messages in one chat leave in order: a waiting retry holds back the ones after it.
        row = con.execute("""SELECT o.* FROM outbox o WHERE o.done=0 AND o.next_at<=? AND NOT EXISTS(
            SELECT 1 FROM outbox p WHERE p.done=0 AND p.id<o.id AND p.chat_id=o.chat_id) ORDER BY o.id LIMIT 1""", (int(time.time()),)).fetchone()
        to = con.execute("SELECT c.phone,c.bsuid FROM chats ch JOIN customers c ON c.id=ch.customer_id WHERE ch.id=?", (row["chat_id"],)).fetchone() if row and row["chat_id"] else None
    if not row:
        return False
    body, wa_id, error, again = json.loads(row["body"]), None, "", False
    try:
        if row["kind"] == "telegram":
            telegram(body["text"])
        elif to:
            wa_id = whatsapp.send(to["phone"], to["bsuid"], row["kind"], body)
    except whatsapp.Rejected as e:
        error = str(e)
    except Exception as e:
        again = row["tries"] + 1 < OUTBOX_TRIES
        error = "" if again else "Could not reach the service"
        log.warning("sending %s failed (%s), try %s", row["kind"], type(e).__name__, row["tries"] + 1)
    with db.tx() as con:
        if again:
            con.execute("UPDATE outbox SET tries=tries+1, next_at=? WHERE id=?", (int(time.time()) + 10 * 2 ** row["tries"], row["id"]))
            return True
        con.execute("UPDATE outbox SET done=1 WHERE id=?", (row["id"],))
        if row["message_id"]:
            con.execute("UPDATE messages SET wa_id=?, status=?, error=? WHERE id=?", (wa_id, "failed" if error else "sent", error, row["message_id"]))
            if error and to:
                service.alert(con, row["chat_id"], "a message to them was not delivered", force=True)
    return True


def recover():
    """After a crash: a customer whose message was saved but never answered goes to the team."""
    with db.tx() as con:
        ids = [r["id"] for r in con.execute("""SELECT ch.id FROM chats ch WHERE ch.status='ai' AND ch.channel='whatsapp' AND
            (SELECT sender FROM messages WHERE chat_id=ch.id ORDER BY id DESC LIMIT 1)='customer'""")]
    for i in ids:
        service.to_team(i)


def backup():
    folder = Path(db.path()).parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"istiqbal-{datetime.now():%Y%m%d}.db"
    if target.exists():
        return
    part = target.with_suffix(".part")
    part.unlink(missing_ok=True)
    con = sqlite3.connect(db.path())
    con.execute("VACUUM INTO ?", (str(part),))
    con.close()
    part.replace(target)
    for old in sorted(folder.glob("istiqbal-*.db"))[:-14]:
        old.unlink()


def tidy():
    with db.tx() as con:
        con.execute("DELETE FROM inbox WHERE done=1 AND id<(SELECT max(id)-5000 FROM inbox)")
        con.execute("DELETE FROM outbox WHERE done=1 AND id<(SELECT max(id)-5000 FROM outbox)")


def loop(job, pause):
    while not stop.is_set():
        try:
            busy = job()
        except Exception as e:
            log.error("%s: %s", job.__name__, type(e).__name__)
            busy = False
        if not busy:
            stop.wait(pause)


def housekeeping():
    service.send_due_reminders()
    service.send_due_followups()
    if not config.demo():
        backup()
        tidy()


def start():
    stop.clear()
    recover()
    for job, pause in ((read_inbox, .5), (send_outbox, .5), (housekeeping, 60)):
        threading.Thread(target=loop, args=(job, pause), daemon=True, name=job.__name__).start()
