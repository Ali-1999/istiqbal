"""Which ad brought which booking."""
import csv
import io
import re
import secrets
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

from . import config, service

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"

SCRIPT = """/* Put this on the landing page: it carries the ad click into WhatsApp. */
(function () {
  var base = "%s", keys = ["gclid", "gbraid", "wbraid", "utm_source", "utm_campaign", "utm_term"], kept = {};
  try { kept = JSON.parse(localStorage.getItem("istiqbal_ad") || "{}"); } catch (e) {}
  if (!kept.at || Date.now() - kept.at > 7776e6) kept = {};
  var q = new URLSearchParams(location.search), found = {};
  keys.forEach(function (k) { if (q.get(k)) found[k] = q.get(k); });
  if (Object.keys(found).length) { kept = found; kept.at = Date.now(); try { localStorage.setItem("istiqbal_ad", JSON.stringify(kept)); } catch (e) {} }
  function fix(e) {
    var a = e.target.closest && e.target.closest('a[href*="wa.me/"],a[href*="api.whatsapp.com/"],a[href^="whatsapp:"]');
    if (!a) return;
    var p = new URLSearchParams(); keys.forEach(function (k) { if (kept[k]) p.set(k, kept[k]); });
    try { var t = new URL(a.href).searchParams.get("text"); if (t) p.set("text", t); } catch (x) {}
    a.href = base + "/go?" + p.toString();
  }
  document.addEventListener("click", fix, true); document.addEventListener("auxclick", fix, true);
})();
"""


def record(con, q):
    """Saves a click and returns the WhatsApp link that carries its code."""
    take = lambda k, n=120: re.sub(r"[\x00-\x1f<>]", "", q.get(k) or "")[:n]
    ids = {k: re.sub(r"[^\w.-]", "", q.get(k) or "")[:300] for k in ("gclid", "gbraid", "wbraid")}
    source = "Google Ads" if any(ids.values()) else take("utm_source", 40) or "Website"
    code = "".join(secrets.choice(ALPHABET) for _ in range(6))
    con.execute("INSERT INTO clicks(code,source,campaign,term,gclid,other_id,at) VALUES(?,?,?,?,?,?,?)",
                (code, source, take("utm_campaign"), take("utm_term"), ids["gclid"], ids["gbraid"] or ids["wbraid"], service.stamp(service.now(service.settings(con)))))
    text = take("text", 300) or "Hello, I'd like to ask about an appointment."
    return f"https://wa.me/{re.sub(r'[^0-9]', '', config.env('WHATSAPP_NUMBER'))}?text={quote(text + f' (Ref: {code})')}"


def report(con, days):
    since = service.stamp(service.now(service.settings(con)) - timedelta(days=days))
    rows = [dict(r) for r in con.execute("""SELECT k.source, k.campaign, count(*) clicks,
        sum(EXISTS(SELECT 1 FROM customers c WHERE c.click_id=k.id) OR EXISTS(SELECT 1 FROM bookings b WHERE b.click_id=k.id)) chats,
        sum((SELECT count(*) FROM bookings b WHERE b.click_id=k.id AND b.status='confirmed')) bookings,
        sum((SELECT coalesce(sum(price),0) FROM bookings b WHERE b.click_id=k.id AND b.status='confirmed')) value
        FROM clicks k WHERE k.at>=? GROUP BY k.source, k.campaign ORDER BY value DESC, clicks DESC""", (since,))]
    other = con.execute("SELECT count(*) n, coalesce(sum(price),0) v FROM bookings WHERE click_id IS NULL AND status='confirmed' AND created>=?", (since,)).fetchone()
    return {"rows": rows, "other": {"bookings": other["n"], "value": other["v"]}}


def conversions(con):
    """A file for Google Ads: one row per confirmed booking that came from a click with a GCLID."""
    cfg = service.settings(con)
    zone, out = ZoneInfo(cfg["timezone"]), io.StringIO()
    w = csv.writer(out)
    w.writerow(["Google Click ID", "Conversion Name", "Conversion Time", "Conversion Value", "Conversion Currency"])
    for b in con.execute("SELECT b.created, b.price, k.gclid FROM bookings b JOIN clicks k ON k.id=b.click_id WHERE k.gclid<>'' AND b.status='confirmed' AND b.created>=? ORDER BY b.created",
                         (service.stamp(service.now(cfg) - timedelta(days=63)),)):
        at = datetime.fromisoformat(b["created"]).replace(tzinfo=zone)
        w.writerow([b["gclid"], cfg["conversion_name"].lstrip("=+-@ "), at.strftime("%Y-%m-%d %H:%M:%S%z"), b["price"], cfg["currency"]])
    return out.getvalue()
