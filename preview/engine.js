"use strict";
/* Browser copy of app/brain.py + app/service.py, for the hosted preview only.
   preview/parity.py checks that both give the same answers. */
(root => {
const T = /*TEMPLATES*/null, SEED = /*SEED*/null, FILLER = new Set(/*FILLER*/[]), PATTERNS = /*PATTERNS*/[], SMALL = /*SMALL*/[], DAYS = /*DAYS*/{}, CLICKS = /*CLICKS*/[], FROM_AD = /*FROMAD*/{}, STAFF = /*STAFF*/[], PAST = /*PAST*/[], ANYONE = /*ANYONE*/null, TALK = /*TALK*/null;
const MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
const DAY_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], DAY_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const p2 = n => String(n).padStart(2, "0"), KEY = "istiqbal-demo-3";
const fail = m => { throw Error(m); };
let D;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(D)); } catch { /* private mode: memory only */ } };
/* times are plain "YYYY-MM-DDTHH:MM:SS" strings in the salon's own clock */
const now = () => root.DEMO_NOW || new Date().toLocaleString("sv-SE", { timeZone: D?.cfg.timezone || SEED.cfg.timezone }).replace(" ", "T");
const ms = s => Date.parse(s + "Z"), str = n => new Date(n).toISOString().slice(0, 19);
const addDays = (d, n) => str(ms(d + "T00:00:00") + n * 864e5).slice(0, 10);
const wd = d => (new Date(d + "T00:00:00Z").getUTCDay() + 6) % 7;
const mins = t => +t.slice(0, 2) * 60 + +t.slice(3, 5), hm = m => p2(Math.floor(m / 60)) + ":" + p2(m % 60);
const re = s => s.replace(/[.*+?^${}()|[\]\\-]/g, "\\$&");
const language = t => /[\u0600-\u06FF]/.test(t) ? "ar" : "en", ascii = t => /^[\x00-\x7F]*$/.test(t);
const norm = t => t.replace(/[٠-٩]/g, c => c.charCodeAt(0) - 0x660).replace(/[۰-۹]/g, c => c.charCodeAt(0) - 0x6F0).toLowerCase()
  .replace(/[\u064B-\u0652\u0640]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").replace(/’/g, "'").replace(/\s+/g, " ").trim();
const mk = (y, m, d) => { const x = new Date(Date.UTC(y, m - 1, d)); return x.getUTCMonth() === m - 1 && x.getUTCDate() === d ? x.toISOString().slice(0, 10) : null; };

function parseDate(t, today) {
  for (const [r, n] of [[/\bday after tomorrow\b|بعد (بكره|بكرا|غد)/g, 2], [/\b(tomorrow|tmrw|tmw|tomorow)\b|بكره|بكرا|غدا/g, 1], [/\b(today|tonight)\b|اليوم/g, 0]])
    if (t.search(r) >= 0) return [addDays(today, n), t.replace(r, " ")];
  const M = MONTHS.join("|"); let m, v;
  if (m = t.match(/\b(\d{4})-(\d{1,2})-(\d{1,2})\b/)) v = [+m[3], +m[2], +m[1]];
  else if (m = t.match(/\b(\d{1,2})\/(\d{1,2})\b/)) v = [+m[1], +m[2]];
  else if (m = t.match(new RegExp(`\\b(\\d{1,2})(?:st|nd|rd|th)? (?:of )?(${M})[a-z]*\\b`))) v = [+m[1], MONTHS.indexOf(m[2]) + 1];
  else if (m = t.match(new RegExp(`\\b(${M})[a-z]* (\\d{1,2})(?:st|nd|rd|th)?\\b`))) v = [+m[2], MONTHS.indexOf(m[1]) + 1];
  if (m) {
    const y = +today.slice(0, 4); let f = mk(v[2] || y, v[1], v[0]);
    if (f && !v[2] && f < today) f = mk(y + 1, v[1], v[0]);
    return [f, t.replaceAll(m[0], " ")];
  }
  for (const [w, n] of Object.entries(DAYS)) {
    const r = ascii(w) ? new RegExp(`\\b${w}\\b`, "g") : new RegExp(w, "g");
    if (t.search(r) >= 0) return [addDays(today, (n - wd(today) + 7) % 7), t.replace(r, " ")];
  }
  return [null, t];
}
function parseTime(t, bare) {
  let m = t.match(/\b(noon|midday)\b/);
  if (m) return ["12:00", true, t.replaceAll(m[0], " ")];
  const pm = "pm|p\\.m\\.?|مساء|العصر|المغرب|المساء|الظهر|بالليل|ليلا|in the (?:afternoon|evening)", am = "am|a\\.m\\.?|صباحا|الصبح|الصباح|in the morning";
  m = t.match(new RegExp(`(?<!\\d)(\\d{1,2})(?::(\\d{2}))? ?(${pm}|${am})(?![a-z])`)) || t.match(/(?<!\d)(\d{1,2}):(\d{2})(?!\d)()/)
    || t.match(/(?:\bat|\baround|الساعه|ساعه) ?(\d{1,2})(?!\d)()()/) || (bare && t.match(/^\D{0,12}(\d{1,2})\D{0,8}$()()/));
  if (!m) return [null, true, t];
  let h = +m[1]; const mi = +(m[2] || 0), k = m[3] || "";
  if (h > 23 || mi > 59) return [null, true, t];
  if (k) { if (new RegExp(`^(?:${pm})$`).test(k)) h = h >= 12 ? h : h + 12; else if (h === 12) h = 0; }
  return [p2(h) + ":" + p2(mi), !!k || h > 12 || h === 0, t.replaceAll(m[0], " ")];
}
function findServices(t, services) {
  let best = 0, ids = [], w = "";
  for (const s of services) for (const al of [s.name_en, s.name_ar, ...s.aliases.split(",")]) {
    const a = norm(al); if (!a) continue;
    const hit = ascii(a) ? new RegExp(`\\b${re(a)}s?\\b`).test(t) : t.includes(a);
    if (hit && a.length > best) { best = a.length; ids = [s.id]; w = a; } else if (hit && a.length === best && !ids.includes(s.id)) ids.push(s.id);
  }
  return [ids, w ? t.replaceAll(w, " ") : t];
}
function findStaff(t, staff) {
  for (const p of staff) for (const n of [norm(p.name), norm(p.name_ar)]) {
    const m = n && t.match(new RegExp(ascii(n) ? `\\b(?:with|by|see) ${re(n)}\\b` : `(?:مع|عند) ${re(n)}`));
    if (m) return [p.id, t.replaceAll(m[0], " ")];
  }
  return [null, t];
}
function understand(text, services, today, awaiting, staff) {
  const t = norm(text), u = { intent: "none", source: "rules", name: null }; let plain;
  [u.staff, plain] = findStaff(t, staff); u.anyone = new RegExp(ANYONE).test(plain); plain = plain.replace(new RegExp(ANYONE, "g"), " ");
  const bare = t.replace(/[!.,،؟?\u{1F300}-\u{1FAFF}✅❤\uFE0F]+/gu, " ").trim(); let rest;
  [u.services, rest] = findServices(plain, services);
  [u.date, rest] = parseDate(rest, today);
  [u.time, u.known, rest] = parseTime(rest, awaiting === "time");
  u.intent = (PATTERNS.find(([, r]) => new RegExp(r).test(plain)) || SMALL.find(([, r]) => new RegExp(`^(?:${r})$`).test(bare)) || ["none"])[0];
  if (u.staff && (u.intent === "none" || u.intent === "book") && new RegExp(TALK).test(plain)) u.intent = "human";
  const m = text.trim().match(/(?:my name is|name's|this is|اسمي|باسم) +([^\d,.!?،؟]{2,40})/i);
  if (m) u.name = m[1].trim();
  else if (awaiting === "name" && u.intent === "none" && !(u.services.length || u.date || u.time || u.staff || u.anyone)) {
    const n = text.replace(/^[ .!،,]+|[ .!،,]+$/g, "").replace(/^(i'?m|i am|it'?s|انا)\s+/i, "");
    if (n.length >= 2 && n.length <= 40 && !/[\d?؟<>@/]/.test(n) && n.split(/\s+/).length <= 4) u.name = n;
  }
  let left = (rest.match(/[\p{L}\p{M}]+(?:'[a-z]+)?/gu) || []).filter(w => !FILLER.has(w) && w.length > 1);
  if (ascii(t)) left = left.filter(w => !PATTERNS.some(([i, r]) => i === u.intent && new RegExp(r).test(w)));
  u.extra = left.length > 0 && !u.name;
  return u;
}

const fTime = (t, l) => { const h = +t.slice(0, 2); return `${h % 12 || 12}:${t.slice(3, 5)} ${l === "en" ? (h < 12 ? "am" : "pm") : h < 12 ? "صباحاً" : "مساءً"}`; };
const fDay = (d, l) => l === "en" ? `${DAY_EN[wd(d)]} ${+d.slice(8)} ${MON[+d.slice(5, 7) - 1]}` : `${DAY_AR[wd(d)]} ${+d.slice(8)}/${+d.slice(5, 7)}`;
const sname = (s, l) => l === "ar" ? s.name_ar || s.name_en : s.name_en;
const line = (s, l) => l === "en" ? `${s.name_en}: ${D.cfg.currency} ${s.price}, ${s.minutes} minutes` : `${sname(s, "ar")}: ${s.price} ${D.cfg.currency_ar}، ${s.minutes} دقيقة`;
const menu = l => D.services.map(s => "• " + line(s, l)).join("\n");
const live = () => D.bookings.filter(b => b.status === "confirmed");
const lenOf = b => (ms(b.end) - ms(b.start)) / 6e4, pname = (p, l) => l === "ar" ? p.name_ar || p.name : p.name;
const offOn = d => D.timeoff.filter(o => o.first <= d && o.last >= d);
function openings(d, len, skip, sid, staffId) {
  const h = D.cfg.hours[wd(d)], off = offOn(d).map(o => o.staff_id), out = {}; if (!h || off.includes(null)) return out;
  const at = x => str(ms(d + "T00:00:00") + x * 6e4), busy = live().filter(b => b.start < at(mins(h[1])) && b.end > at(mins(h[0])) && b.id !== skip);
  const team = D.staff.filter(p => !off.includes(p.id) && p.hours[wd(d)] && (!p.services.length || !sid || p.services.includes(sid))), load = id => busy.filter(b => b.staff_id === id).length;
  for (let m = mins(h[0]); m + len <= mins(h[1]); m += 30) {
    const a = at(m), z = at(m + len), clash = busy.filter(b => b.start < z && b.end > a).map(b => b.staff_id ?? null);
    if (a <= now()) continue;
    if (!D.staff.length) { if (clash.length < D.cfg.capacity) out[hm(m)] = [null]; continue; }
    const free = team.filter(p => !clash.includes(p.id) && mins(p.hours[wd(d)][0]) <= m && m + len <= mins(p.hours[wd(d)][1])).map(p => p.id);
    if (free.length > clash.filter(x => x === null).length && (!staffId || free.includes(staffId))) out[hm(m)] = staffId ? [staffId] : free.sort((x, y) => load(x) - load(y) || x - y);
  }
  return out;
}
function hoursText(l, d) {
  const span = h => h ? `${fTime(h[0], l)} - ${fTime(h[1], l)}` : l === "en" ? "closed" : "مغلق";
  if (d) { const h = D.cfg.hours[wd(d)]; return l === "en" ? (h ? `On ${fDay(d, l)} we're open ${span(h)}.` : `We're closed on ${fDay(d, l)}.`) : `${fDay(d, l)}: ${span(h)}.`; }
  return (l === "en" ? "Our hours:\n" : "أوقات الدوام:\n") + (l === "en" ? DAY_EN : DAY_AR).map((n, i) => `${n}: ${span(D.cfg.hours[i])}`).join("\n");
}

function turn(chat, cust, l, u, text) {
  let d = chat.draft, status = "ai";
  const say = (k, v = {}) => T[k][+(l === "ar")].replace(/\{(\w+)\}/g, (_, x) => x === "name" ? D.cfg.name : v[x]);
  const svc = id => D.services.find(s => s.id === id), slots = a => a.map(x => fTime(x, l)).join(l === "en" ? ", " : "، ");
  const hand = (k = "handover") => { status = "needs"; d = {}; return say(k); }, offer = (w, r) => { d.offer = w; return r; };
  const pending = r => r + (d.awaiting ? "\n\n" + book() : "");
  const tooLate = b => ms(b.start) - ms(now()) < D.cfg.notice_hours * 36e5;
  function reschedule() {
    const b = upcoming(); if (!b) return offer("team", say("cancel_none"));
    const s = svc(b.service_id) || D.services.find(x => x.name_en === b.service_en);
    if (!s || tooLate(b)) return hand();
    d = { move: b.id, service: s.id, staff: D.staff.some(p => p.id === b.staff_id) ? b.staff_id : null, keep: true };
    return book(true);
  }
  function book(fresh) {
    if (fresh) {
      delete d.miss;
      if (u.staff || u.anyone) { d.staff = u.anyone ? null : u.staff; delete d.keep; }
      if (d.move) { /* moving never changes the treatment */ } else if (u.services.length === 1) d.service = u.services[0]; else if (u.services.length || (u.intent === "book" && u.extra && !d.awaiting)) delete d.service;
      if (u.date) { d.date = u.date; delete d.time; }
      if (u.time) { d.time = u.time; d.ampm = u.known; }
    }
    const s = svc(d.service);
    if (!s) { d.awaiting = "service"; return say("ask_service") + "\n" + menu(l); }
    cust.interest = s.name_en; let label = sname(s, l), note = "", p = D.staff.find(x => x.id === d.staff);
    if (p && p.services.length && !p.services.includes(s.id)) { note = say("staff_no", { staff: pname(p, l), service: label }) + "\n"; p = null; d.staff = null; }
    if (!d.date) { d.awaiting = "date"; return note + say("ask_date", { service: label }); }
    const day = d.date, today = now().slice(0, 10), other = (k, v) => { delete d.date; d.awaiting = "date"; return say(k, v); };
    if (day < today || day > addDays(today, 90)) return other("bad_date", { n: 90 });
    const nice = fDay(day, l), h = D.cfg.hours[wd(day)];
    if (!h) return other("closed", { day: nice });
    const old = d.move && live().find(b => b.id === d.move);
    if (d.move && !old) return hand();
    const find = x => openings(day, old ? lenOf(old) : s.minutes, old?.id, s.id, x);
    let found = find(p?.id);
    if (p && d.keep && (!Object.keys(found).length || (d.time && d.ampm !== false && !found[d.time]))) found = find();
    const free = Object.keys(found).sort();
    if (!free.length) return note + (p && !d.keep ? other("staff_full", { day: nice, staff: pname(p, l) }) : other("full", { day: nice }));
    if (!d.time) { d.awaiting = "time"; const n = free.length - 1, even = x => { const f = Math.floor(x); return x - f === .5 ? f + f % 2 : Math.round(x); }; return note + say("ask_time", { day: nice, slots: slots(n < 6 ? free : [0, 1, 2, 3, 4, 5].map(i => free[even(i * n / 5)])) }); }
    let t = d.time;
    if (d.ampm === false) { const later = p2((+t.slice(0, 2) + 12) % 24) + t.slice(2), open = x => h[0] <= x && x < h[1]; t = open(t) ? t : open(later) ? later : t; d.time = t; d.ampm = true; }
    if (!free.includes(t)) { const near = [...free].sort((a, b) => Math.abs(mins(a) - mins(t)) - Math.abs(mins(b) - mins(t))).slice(0, 3).sort(); delete d.time; d.awaiting = "time"; return note + say("taken", { time: fTime(t, l), day: nice, slots: slots(near) }); }
    if (!old && !cust.name) { d.awaiting = "name"; return say("ask_name", { when: l === "en" ? `${nice}, ${fTime(t, l)}` : `${nice} الساعة ${fTime(t, l)}` }); }
    const w = D.staff.find(x => x.id === found[t][0]); if (w) label += l === "en" ? ` with ${w.name}` : ` مع ${pname(w, "ar")}`;
    d = {};
    if (old) { shift(old, `${day}T${t}:00`, found[t][0]); return note + say("moved", { service: label, day: nice, time: fTime(t, l) }); }
    addBooking(cust, s, `${day}T${t}:00`, "ai", found[t][0]);
    return note + say("booked", { service: label, day: nice, time: fTime(t, l), address: D.cfg.address });
  }
  function price() {
    let ids = u.services; if (!ids.length && !u.extra && d.service) ids = [d.service];
    const f = ids.map(svc).filter(Boolean);
    if (!f.length) return offer("team", say("no_price", { menu: menu(l) }));
    delete d.miss; cust.interest = f[0].name_en; const x = f.map(s => line(s, l)).join("\n");
    if (d.awaiting) return pending(x + ".");
    if (f.length === 1) d.service = f[0].id;
    return offer("book", x + ".\n" + say("find_time"));
  }
  const upcoming = () => live().filter(x => x.customer_id === cust.id && x.start > now()).sort((a, z) => a.start < z.start ? -1 : 1)[0];
  function cancel() {
    const b = upcoming();
    if (!b) return offer("team", say("cancel_none"));
    if (tooLate(b)) return hand();
    return offer("cancel:" + b.id, say("cancel_ask", { service: l === "ar" ? b.service_ar || b.service_en : b.service_en, day: fDay(b.start.slice(0, 10), l), time: fTime(b.start.slice(11), l) }));
  }
  function run() {
    const o = d.offer, w = d.awaiting; delete d.offer;
    if (u.name && (w === "name" || !cust.name)) cust.name = u.name;
    const i = u.intent;
    if (i === "human") return hand();
    if (i === "reschedule") return reschedule();
    if (i === "medical") return hand("medical");
    if (i === "optout") { cust.remind = cust.promo = false; d = {}; return say("optout"); }
    if (i === "yes" && o) { if (o === "team") return hand(); if (o === "book") return book(); d = {}; const b = D.bookings.find(x => x.id === +o.slice(7)); if (b) b.status = "cancelled"; return say("cancelled"); }
    if (i === "yes" && !w) { const b = upcoming(); return b ? say("noted", { day: fDay(b.start.slice(0, 10), l), time: fTime(b.start.slice(11), l) }) : say("greet"); }
    if (i === "no") { const mv = d.move; d = {}; return say(mv ? "kept" : w ? "stopped" : "fine"); }
    if (i === "cancel") { const stop = w && !d.move; d = {}; return stop ? say("stopped") : cancel(); }
    if (i === "price") return price();
    if (i === "hours") { delete d.miss; return pending(hoursText(l, u.date)); }
    if (i === "location") return D.cfg.address ? pending(D.cfg.address) : offer("team", say("no_address"));
    if (i === "services") return w ? pending(menu(l)) : offer("book", menu(l) + "\n" + say("find_time"));
    if (i === "book" || (w && (u.services.length || u.date || u.time || u.staff || u.anyone || (u.name && w === "name"))) || (d.service && (u.date || u.time)) || u.staff) return book(true);
    if (u.services.length) { const s = svc(u.services[0]); d.service = s.id; cust.interest = s.name_en; return u.extra ? offer("team", say("known_only", { line: line(s, l) })) : offer("book", line(s, l) + ".\n" + say("find_time")); }
    if (i === "thanks") return say("thanks");
    if (i === "greeting") return say("greet");
    d.miss = (d.miss || 0) + 1;
    if (d.miss >= 3) return hand("confused");
    if (w && !/[?؟]/.test(text)) return say("retry") + " " + book();
    return offer("team", say("unknown"));
  }
  const reply = run(); chat.draft = d; chat.status = status; return reply;
}

function shift(b, start, staff) { const n = lenOf(b); b.start = start; b.end = str(ms(start) + n * 6e4); b.staff_id = staff; b.reminded = ""; }
function addBooking(cust, s, start, made_by, staff_id = null) {
  D.bookings.push({ id: ++D.seq, customer_id: cust.id, service_en: s.name_en, service_ar: s.name_ar, price: s.price, start, end: str(ms(start) + s.minutes * 6e4), status: "confirmed", created: now(), made_by, reminded: "", click_id: cust.click_id || null, staff_id, service_id: s.id, outcome: "", review: "" });
  return D.seq;
}
function customer(phone, lang) { let c = D.customers.find(x => x.phone === phone); if (!c) D.customers.push(c = { id: ++D.seq, phone, name: "", lang, interest: "", remind: true, promo: false, note: "", comeback: "", click_id: null, created: now() }); return c; }
function openChat(cust) { let c = D.chats.find(x => x.customer_id === cust.id); if (!c) D.chats.push(c = { id: ++D.seq, customer_id: cust.id, status: "ai", unread: 0, draft: {}, updated: now() }); return c; }
function put(chat, sender, text) { const at = now(); D.messages.push({ id: ++D.seq, chat_id: chat.id, sender, text, at }); chat.updated = at; if (sender === "customer") chat.unread++; if (sender === "team") chat.unread = 0; }
function receive(phone, text) {
  const ref = text.match(/\s*\(?\bref:\s*([A-Z2-9]{6})\b\)?/i); if (ref) text = text.replace(ref[0], "");
  text = text.trim().slice(0, 2000) || "Hello"; const l = language(text);
  const cust = customer(phone, l), chat = openChat(cust);
  const click = ref && D.clicks.find(k => k.code === ref[1].toUpperCase()); if (click) cust.click_id = click.id;
  put(chat, "customer", text); cust.lang = l;
  if (chat.status === "closed") chat.status = "ai";
  if (chat.status === "ai" && !D.cfg.assistant_on) chat.status = "needs";
  if (chat.status !== "ai") return { chat_id: chat.id, reply: null, status: chat.status, understood: null };
  const u = understand(text, D.services, now().slice(0, 10), chat.draft.awaiting, D.staff), reply = turn(chat, cust, l, u, text);
  put(chat, "ai", reply); if (chat.status === "ai") chat.unread = 0;
  return { chat_id: chat.id, reply, status: chat.status, understood: { intent: u.intent, service: D.services.filter(s => u.services.includes(s.id)).map(s => s.name_en).join(", "), date: u.date, time: u.time, source: "rules" } };
}
function reset(talks = SEED.talks) {
  D = { seq: 1000, cfg: structuredClone(SEED.cfg), services: structuredClone(SEED.services), customers: [], chats: [], messages: [], bookings: [], clicks: [], timeoff: [], staff: STAFF.map(([name, name_ar, does, hours], i) => ({ id: i + 1, name, name_ar, services: does, hours: structuredClone(hours) })) };
  if (talks.length) for (const [phone, name, n, ago, t, went, promo] of PAST) {
    const s = D.services[n - 1], start = `${addDays(now().slice(0, 10), -ago)}T${t}:00`, c = customer(phone, language(name)); c.name = name; c.interest = s.name_en; c.promo = !!promo; c.created = start;
    addBooking(c, s, start, "team"); const b = D.bookings.at(-1); b.outcome = went; b.created = str(ms(start) - 2 * 864e5);
  }
  if (talks.length) for (const [code, source, campaign, gclid, n] of CLICKS) for (let i = 0; i < n; i++) D.clicks.push({ id: ++D.seq, code: i ? null : code, source, campaign, gclid: i ? "" : gclid, at: str(ms(now()) - 864e5) });
  for (const [ago, phone, lines] of talks) {
    let r; lines.forEach((x, i) => { const k = !i && FROM_AD[phone.slice(-4)]; r = receive(phone, x + (k ? ` (Ref: ${k})` : "")); });
    const chat = D.chats.find(c => c.id === r.chat_id);
    for (const m of D.messages) if (m.chat_id === chat.id) chat.updated = m.at = str(ms(m.at) - ago * 6e4);
    if (phone.endsWith("0107")) chat.status = "closed";
  }
}
const view = c => { const p = D.customers.find(x => x.id === c.customer_id), last = D.messages.findLast(m => m.chat_id === c.id); return { id: c.id, status: c.status, unread: c.unread, updated: c.updated, customer_id: p.id, name: p.name, phone: p.phone, lang: p.lang, note: p.note, last: last?.text }; };
const bview = b => { const p = D.customers.find(x => x.id === b.customer_id); return { ...b, ...ad(b.click_id), name: p.name, phone: p.phone, staff: D.staff.find(x => x.id === b.staff_id)?.name, chat_id: D.chats.find(c => c.customer_id === p.id)?.id }; };
const ad = id => { const k = D.clicks.find(x => x.id === id); return k ? { ad_source: k.source, ad_campaign: k.campaign } : {}; };
const fill = (key, c, b) => T[key][+(c.lang === "ar")].replace(/\{(\w+)\}/g, (_, k) => ({ person: c.name || (c.lang === "ar" ? "عميلنا العزيز" : "there"), name: D.cfg.name, link: D.cfg.review_link, ...(b && { service: c.lang === "ar" ? b.service_ar || b.service_en : b.service_en, day: fDay(b.start.slice(0, 10), c.lang), time: fTime(b.start.slice(11), c.lang) }) })[k]);
const tell = (b, key) => { const c = D.customers.find(x => x.id === b.customer_id), h = D.chats.find(x => x.customer_id === c.id); if (!h) return "They have never written here, so please call them."; put(h, "ai", fill(key, c, b)); return ""; };
const by = (k, dir = 1) => (a, b) => (a[k] < b[k] ? -1 : a[k] > b[k] ? 1 : a.id - b.id) * dir;

async function demoApi(path, method, body) {
  const [p, q] = path.split("?"), [a, id, act] = p.split("/"), chat = a === "chats" && id ? D.chats.find(c => c.id === +id) || fail("This chat no longer exists") : null;
  const done = x => { save(); return structuredClone(x ?? { ok: true }); };
  if (chat) {
    if (act === "read") { chat.unread = 0; return done(); }
    if (act === "reply") { put(chat, "team", body.text.trim()); chat.status = "team"; chat.draft = {}; return done(); }
    if (act === "status") { chat.status = body.status; chat.draft = {}; chat.unread = 0; return done(); }
    const k = ad(D.customers.find(p => p.id === chat.customer_id).click_id);
    return structuredClone({ ...view(chat), can_write: true, ad: k.ad_source ? { source: k.ad_source, campaign: k.ad_campaign } : null, messages: D.messages.filter(m => m.chat_id === chat.id), bookings: D.bookings.filter(b => b.customer_id === chat.customer_id).sort(by("start", -1)) });
  }
  if (a === "chats") return { now: now(), business: D.cfg.name, assistant_on: D.cfg.assistant_on, currency: D.cfg.currency, chats: D.chats.map(view).sort(by("updated", -1)) };
  if (a === "customers" && method === "DELETE") { const n = +id, c = D.chats.find(x => x.customer_id === n); D.messages = D.messages.filter(m => m.chat_id !== c?.id); D.bookings = D.bookings.filter(b => b.customer_id !== n); D.chats = D.chats.filter(x => x !== c); D.customers = D.customers.filter(x => x.id !== n); return done(); }
  if (a === "try") return done(receive(body.phone, body.text));
  if (a === "me") return { id: 0, name: "Demo", role: "owner", demo: true, try_it: true, csv: false };
  if (a === "services") return structuredClone(D.services);
  if (a === "users") return [];
  if (a === "connections") return { whatsapp: false, telegram: false, ai: false, webhook: "https://your-domain/webhook/whatsapp" };
  if (a === "slots") {
    const x = new URLSearchParams(q), b = D.bookings.find(y => y.id === +x.get("booking")), v = D.services.find(y => y.id === +x.get("service_id")), w = +x.get("staff_id") || null;
    return Object.keys(b ? openings(x.get("day"), lenOf(b), b.id, b.service_id, w) : v ? openings(x.get("day"), v.minutes, 0, v.id, w) : {}).sort();
  }
  if (a === "ads" && id === "csv") {
    const off = new Date(ms(now()) - Date.now() + 3e4).getTime() / 6e4, z = (off < 0 ? "-" : "+") + p2(Math.floor(Math.abs(off) / 60)) + p2(Math.floor(Math.abs(off) % 60));
    return { text: ["Google Click ID,Conversion Name,Conversion Time,Conversion Value,Conversion Currency", ...live().map(b => [b, D.clicks.find(k => k.id === b.click_id)]).filter(([, k]) => k?.gclid).map(([b, k]) => [k.gclid, D.cfg.conversion_name, b.created.replace("T", " ") + z, b.price, D.cfg.currency].join(","))].join("\n") };
  }
  if (a === "ads") {
    const since = str(ms(now()) - (+q.slice(5)) * 864e5), g = {}, b = live();
    for (const k of D.clicks.filter(k => k.at >= since)) {
      const x = g[k.source + "|" + k.campaign] ||= { source: k.source, campaign: k.campaign, clicks: 0, chats: 0, bookings: 0, value: 0 }, mine = b.filter(y => y.click_id === k.id);
      x.clicks++; x.bookings += mine.length; x.value += mine.reduce((n, y) => n + y.price, 0); if (D.customers.some(c => c.click_id === k.id)) x.chats++;
    }
    const o = b.filter(y => !y.click_id);
    return { rows: Object.values(g).sort((x, y) => y.value - x.value || y.clicks - x.clicks), other: { bookings: o.length, value: 0 }, script: '<script src="https://your-domain/wa.js" defer><\/script>' };
  }
  if (a === "bookings" && method === "POST") {
    const b = D.bookings.find(x => x.id === +id), l = b && D.customers.find(c => c.id === b.customer_id);
    const take = (x, len, skip, sid) => openings(body.start.slice(0, 10), len, skip, sid, body.staff_id)[body.start.slice(11, 16)] || fail("This time is no longer free. Choose another one.");
    if (act === "move") { const f = take(body, lenOf(b), b.id, b.service_id); shift(b, body.start + ":00", f.includes(b.staff_id) ? b.staff_id : f[0]); return done({ not_told: body.tell ? tell(b, "moved") : "" }); }
    if (act === "cancel") { b.status = "cancelled"; return done({ not_told: body.tell ? tell(b, "team_cancelled") : "" }); }
    if (act === "outcome") { b.outcome = body.outcome; return done(); }
    if (act === "remind") {
      if (b.start <= now()) fail("This appointment has passed or was cancelled.");
      if (!l.remind) fail("This customer did not agree to reminders, or asked us to stop.");
      put(openChat(l), "ai", fill("reminder", l, b)); b.reminded = now(); return done();
    }
    const s = D.services.find(x => x.id === body.service_id), f = take(body, s.minutes, 0, s.id);
    let n = body.phone.replace(/\D/g, ""); const cc = D.cfg.country_code;
    if (!body.phone.trim().startsWith("+")) n = n.startsWith("00") ? n.slice(2) : n.startsWith("0") ? cc + n.slice(1) : n.startsWith(cc) ? n : cc + n;
    if (n.length < 8 || n.length > 15) fail("Check the phone number. Write it with the country code, for example +971 50 123 4567.");
    const c = customer("+" + n, "en"); c.name = body.name; c.interest = s.name_en; c.remind = body.remind; c.promo ||= body.promo;
    return done({ id: addBooking(c, s, body.start + ":00", "team", f[0]) });
  }
  if (a === "bookings") { const day = q.slice(4); const off = offOn(day), shut = off.find(o => o.staff_id === null); return { hours: shut ? null : D.cfg.hours[wd(day)], closed_note: shut?.note || "", staff: D.staff.map(p => ({ id: p.id, name: p.name, hours: off.some(o => o.staff_id === p.id) ? null : p.hours[wd(day)] })), bookings: D.bookings.filter(b => b.start.startsWith(day)).sort(by("start")).map(bview) }; }
  if (a === "customers" && !id) return D.customers.map(c => {
    const b = live().filter(x => x.customer_id === c.id), t = now(), v = b.filter(x => x.end <= t && x.outcome !== "noshow"), nx = b.filter(x => x.end > t).map(x => x.start).sort(), h = D.chats.find(x => x.customer_id === c.id);
    return { ...c, ...ad(c.click_id), chat_id: h?.id, visits: v.length, noshows: b.filter(x => x.outcome === "noshow").length, spent: v.reduce((n, x) => n + x.price, 0), last_visit: v.map(x => x.start).sort().at(-1) || null, next_visit: nx[0] || null, seen: h?.updated || c.created };
  }).sort(by("seen", -1));
  if (a === "customers" && method !== "DELETE") {
    const c = D.customers.find(x => x.id === +id) || fail("This customer no longer exists");
    if (method === "PUT") { Object.assign(c, { name: body.name.trim(), note: body.note.trim(), remind: body.remind, promo: body.promo }); return done(); }
    if (method === "POST") {
      const review = p.endsWith("/review"), v = live().filter(b => b.customer_id === c.id && b.end <= now() && b.outcome !== "noshow").sort(by("end")).at(-1);
      if (review && !D.cfg.review_link) fail("Add your Google review link in Settings first.");
      if (review && !v) fail("This customer has not visited yet.");
      if (review && !c.remind) fail("This customer did not agree to messages, or asked us to stop.");
      if (!review && !c.promo) fail("This customer has not agreed to offers.");
      put(openChat(c), "ai", fill(review ? "review" : "comeback", c)); if (review) v.review = now(); else c.comeback = now(); return done();
    }
    return structuredClone({ ...c, chat_id: D.chats.find(x => x.customer_id === c.id)?.id, bookings: D.bookings.filter(b => b.customer_id === c.id).sort(by("start", -1)).map(bview) });
  }
  if (a === "basics") return structuredClone({ services: D.services, staff: D.staff, quick: D.cfg.quick });
  if (a === "timeoff") {
    if (method === "POST") {
      if (body.last < body.first) fail("The last day can't be before the first");
      D.timeoff.push({ id: ++D.seq, ...body, name: D.staff.find(x => x.id === body.staff_id)?.name });
      return done({ booked: live().filter(b => (!body.staff_id || b.staff_id === body.staff_id) && b.start.slice(0, 10) >= body.first && b.start.slice(0, 10) <= body.last && b.end > now()).length });
    }
    if (method === "DELETE") { D.timeoff = D.timeoff.filter(o => o.id !== +id); return done(); }
    return structuredClone(D.timeoff.filter(o => o.last >= now().slice(0, 10)).sort(by("first")));
  }
  if (a === "overview") {
    const up = live().filter(b => b.end > now()).sort(by("start")), g = {};
    live().forEach(b => { const x = g[b.service_en] ||= { name: b.service_en, n: 0, value: 0 }; x.n++; x.value += b.price; });
    return { upcoming: up.slice(0, 6).map(bview), waiting: D.chats.filter(c => c.status === "needs").sort(by("updated")).map(view), upcoming_count: up.length, upcoming_value: up.reduce((x, b) => x + b.price, 0), customers: D.chats.length,
      ai_only: D.chats.filter(c => ["ai", "closed"].includes(c.status) && !D.messages.some(m => m.chat_id === c.id && m.sender === "team")).length, services: Object.values(g).sort((x, y) => y.n - x.n || y.value - x.value) };
  }
  if (a === "settings" && method === "PUT") {
    if (body.hours.some(h => h && !(h[0] && h[1] && h[0] < h[1]))) fail("Closing time must be later than opening time");
    if (body.assistant_on && !body.services.length) fail("Add at least one service before you turn the assistant on");
    if (body.review_on && !body.review_link) fail("Add your Google review link first");
    const { services, staff, ...cfg } = body; D.staff = staff.map(p => ({ ...p, id: p.id || ++D.seq })); D.bookings.forEach(b => { if (!D.staff.some(p => p.id === b.staff_id)) b.staff_id = null; }); Object.assign(D.cfg, cfg); D.services = services.map(s => ({ ...s, id: s.id || ++D.seq }));
    return done({ ...D.cfg, services: D.services, staff: D.staff });
  }
  if (a === "settings") return structuredClone({ ...D.cfg, services: D.services, staff: D.staff });
  if (a === "reset") { reset(); return done(); }
  fail("Unknown request");
}
let old; try { old = JSON.parse(localStorage.getItem(KEY)); } catch { /* start fresh */ }
if (old?.cfg && old.bookings?.some(b => b.end > now())) D = old; else { reset(); save(); }
root.demoApi = demoApi; root.demoTest = { receive, reset, bookings: () => D.bookings };
})(globalThis);
