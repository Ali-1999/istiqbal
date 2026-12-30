"""Same messages through the Python assistant and the browser copy: replies must match exactly."""
import json
import os
import random
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402
from app import db, seed, service  # noqa: E402

LINES = """Hi|hello there|How much is the HydraFacial?|how much is it?|how much is botox?|do you do botox?|do you have parking?|prices|what services do you offer|Are you open on Friday?|your hours?|where are you|
Book a gel manicure tomorrow at 5pm|I want to book|manicure|balayage|Friday|tomorrow|4|at 4|11am|10:30|22:00|3 jan at 6pm|29/12|next month|book botox tomorrow at 4pm|Can I come in on saturday at noon for a pedicure?|
STOP|yes|yes please|reschedule|move my booking to friday at 5pm|change my appointment|ابي اغير موعدي|book manicure with Maya tomorrow at 3pm|with Rita|with Dana please|anyone|can I speak with Dana|ابي احجز مناكير مع ريتا بكرة|اي احد|Lina|cancel|Lina|my name is Sara Khan|yes|no|ok|thanks|cancel my appointment|I want to talk to a person|I'm allergic to latex|change my booking|is the balayage good for short hair?|asdf|hmm not sure|do you have a discount on makeup|
مرحبا|كم سعر الهيدرافيشل؟|كم سعر البوتوكس؟|ابي احجز بكرة الساعة ٤ مساءً|ابي احجز مناكير الجمعة|سارة|نعم|لا|متى تفتحون؟|وين موقعكم|عندكم مواقف سيارات؟|ابي اكلم موظفة|الغي موعدي|شكرا|الساعة 6|بديكير بعد بكرة 5 العصر""".replace("\n", "").split("|")
NOW = datetime(2026, 12, 28, 21, 10)
rnd = random.Random(7)
talks = [[f"+{100 + i}", [l for l in rnd.choices(LINES, k=9)]] for i in range(600)]
SV = ["hydrafacial", "manicure", "pedicure", "balayage", "blow dry", "makeup"]
DAY = ["tomorrow", "friday", "saturday", "sunday", "monday", "5 jan", "9 jan", "12 jan"]
TM = ["11am", "1pm", "2:30pm", "4", "6pm", "8:30pm"]
one = rnd.choice
for i in range(300):        # whole conversations: book, then move it
    who = one(["", "", " with Maya", " with Dana", " with Rita"])
    talks.append([f"+{9000 + i}", [f"book {one(SV)}{who} {one(DAY)} at {one(TM)}", one(TM), "Lina", one(["reschedule", "ابي اغير موعدي", f"move my appointment to {one(DAY)}"]), one(DAY), one(TM), one(["anyone", "cancel", "no", "yes"]), "yes"]])
os.environ["DB_PATH"] = tempfile.mktemp(suffix=".db")
os.environ.pop("ANTHROPIC_API_KEY", None)
service.now = lambda cfg: NOW
seed.TALKS = []
seed.reset()
want = [[(r := service.receive(p, l))["reply"], r["status"]] for p, ls in talks for l in ls]
with db.tx() as con:
    booked = [[r["service_en"], r["start"], r["status"], r["staff_id"]] for r in con.execute("SELECT * FROM bookings ORDER BY id")]
js = "globalThis.DEMO_NOW='2026-12-28T21:10:00';\n" + build.engine() + f"""
demoTest.reset([]); const talks={json.dumps(talks)}; const got=[];
for(const [p,ls] of talks) for(const l of ls){{const r=demoTest.receive(p,l);got.push([r.reply,r.status]);}}
console.log(JSON.stringify([got,demoTest.bookings().map(b=>[b.service_en,b.start,b.status,b.staff_id])]));"""
f = tempfile.mktemp(suffix=".js")
Path(f).write_text(js)
got, jsb = json.loads(subprocess.run(["node", f], capture_output=True, text=True, check=True).stdout)
flat = [(p, l) for p, ls in talks for l in ls]
bad = [(flat[i], want[i], got[i]) for i in range(len(want)) if want[i] != got[i]]
print(len(want), "messages,", len(bad), "differences,", len(booked), "bookings, same:", booked == jsb, "|", sum("moved" in (w[0] or "") or "تم تغيير" in (w[0] or "") for w in want), "moves")
for b in bad[:5]:
    print(*b, sep="\n  ")
sys.exit(bool(bad) or booked != jsb)
