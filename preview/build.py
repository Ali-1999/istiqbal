"""Builds preview/index.html: the dashboard with a browser copy of the assistant. Wording, rules and seed come from app/."""
import base64
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import brain, seed, service  # noqa: E402


def engine():
    js = (ROOT / "preview/engine.js").read_text()
    svc = [dict(id=i + 1, name_en=a, name_ar=b, aliases=c, price=p, minutes=m) for i, (a, b, c, p, m) in enumerate(seed.SERVICES)]
    for name, value in {"TEMPLATES": service.T, "SEED": {"cfg": seed.SETTINGS, "services": svc, "talks": seed.TALKS}, "FILLER": sorted(brain.FILLER),
                        "PATTERNS": brain.PATTERNS, "SMALL": brain.SMALL, "DAYS": brain.DAYS, "CLICKS": seed.CLICKS, "FROMAD": seed.FROM_AD, "STAFF": [[a, b, c, d] for a, b, c, d in seed.STAFF], "PAST": seed.PAST, "ANYONE": brain.ANYONE, "TALK": brain.TALK}.items():
        js = re.sub(r"/\*%s\*/(null|\[\]|\{\})" % name, lambda m: json.dumps(value, ensure_ascii=False), js)
    return js


if __name__ == "__main__":
    st = ROOT / "app/static"
    html, css, js = (st / "index.html").read_text(), (st / "app.css").read_text(), (st / "app.js").read_text()
    css = re.sub(r"url\((rubik[^)]+)\)", lambda m: "url(data:font/woff2;base64," + base64.b64encode((st / m[1]).read_bytes()).decode() + ")", css)
    html = html.replace('<link rel="stylesheet" href="/static/app.css">', "<style>:root{color-scheme:light}" + css + "</style>")
    html = html.replace("<title>Istiqbal</title>", '<title>Istiqbal salon agent demo</title><meta name="claude:search" content="Working demo of a salon and clinic chat agent dashboard. Write as a customer in English or Arabic, watch the assistant quote prices and book appointments, take over chats, add and move bookings, send reminders, and see which ad brought which booking. Navy and teal inbox with a bottom menu on phones. Similar to a WhatsApp receptionist or CRM inbox. All salon data is fictional.">')
    html = html.replace('<span id="onoff"></span>', '<span id="onoff"></span><span>, sample data</span>')
    html = html.replace('<script src="/static/app.js"></script>', "<script>\n" + engine() + "\n</script>\n<script>\n" + js + "\n</script>")
    (ROOT / "preview/index.html").write_text(html)
