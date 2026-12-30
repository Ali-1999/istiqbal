"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PAGES = {
  chats: ["Chats", '<path d="M4 5h16v11H9l-5 4z"/>'], overview: ["Overview", '<path d="M4 20V10M12 20V4M20 20v-7"/>'],
  bookings: ["Bookings", '<path d="M4 6h16v14H4zM4 10h16M8 3v4M16 3v4"/>'], leads: ["Leads", '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 15-5 16 0"/>'],
  ads: ["Ads", '<path d="M4 10v4h4l8 5V5l-8 5zM19 9a4 4 0 0 1 0 6"/>'],
  try: ["Try it", '<path d="M7 2h10v20H7zM11 19h2"/>'], setup: ["Settings", '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>'],
};
const STATUS = { ai: "AI answering", needs: "Needs you", team: "With team", closed: "Closed" };
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const TICK = { queued: "Sending", sent: "Sent", delivered: "Delivered", read: "Read" };
const S = { me: { role: "owner", demo: true, try_it: true },  data: { chats: [], now: "" }, filter: "all", q: "", chat: null, open: null, day: null, phone: null, tryChat: null, trace: null };

async function api(path, method = "GET", body) {
  if (window.demoApi) return window.demoApi(path, method, body && JSON.parse(JSON.stringify(body)));
  const r = await fetch("/api/" + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body && JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { location.replace("/login"); throw Error("Log in again"); }
  if (!r.ok) {
    const d = j.detail;
    throw Error(Array.isArray(d) ? d.map(x => (x.loc || []).slice(1).join(" ") + ": " + x.msg.replace("Value error, ", "")).join(". ") : d || "The server did not answer. Try again.");
  }
  return j;
}
let tt; const toast = m => { const t = $("#toast"); t.textContent = m; t.className = "on"; clearTimeout(tt); tt = setTimeout(() => t.className = "", 3500); };
const act = f => async e => { try { await f(e); } catch (x) { toast(x.message); } };
const ask = (text, yes) => new Promise(done => {
  const d = document.createElement("dialog"); d.innerHTML = `<p>${esc(text)}</p><form method="dialog"><button value="">Go back</button> <button class="danger" value="y">${esc(yes)}</button></form>`;
  document.body.append(d); d.onclose = () => { done(d.returnValue === "y"); d.remove(); }; d.showModal();
});
const allowed = k => PAGES[k] && (S.me.role === "owner" || !["ads", "setup"].includes(k)) && (k !== "try" || S.me.try_it);
const page = () => allowed(location.hash.slice(1)) ? location.hash.slice(1) : "chats";
const dt = s => new Date(s);
const time = s => dt(s).toLocaleTimeString("en-GB", { hour: "numeric", minute: "2-digit", hour12: true });
const day = s => dt(s).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const ago = s => { const m = Math.max(0, Math.round((dt(S.data.now) - dt(s)) / 6e4)); return m < 1 ? "now" : m < 60 ? m + " min" : m < 1440 ? Math.floor(m / 60) + " h" : day(s); };
const who = c => `<bdi>${esc(c.name || c.phone || "WhatsApp customer")}</bdi>`, money = n => S.data.currency + " " + Number(n).toLocaleString("en");
const stat = s => `<span class="st ${s}">${STATUS[s]}</span>`;
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const bubbles = ms => ms.map(m => `<div class="m ${m.sender}"><p dir="auto">${esc(m.text)}</p><small>${{ customer: "", ai: "Assistant, ", team: esc(m.by_name || "Team") + ", " }[m.sender]}${time(m.at)}${m.status === "failed" ? `<br><b class="bad">Not delivered. ${esc(m.error)}</b>` : TICK[m.status] ? ", " + TICK[m.status] : ""}</small></div>`).join("");
function paint(el, html) { if (el && el._h !== html) { el._h = html; el.innerHTML = html; return true; } }
function paintMsgs(el, html) { const end = !el._h || el.scrollHeight - el.scrollTop - el.clientHeight < 80; if (paint(el, html) && end) el.scrollTop = el.scrollHeight; }

/* Chats */
function chats() {
  $("#main").innerHTML = `<div class="desk"><section class="list" aria-label="Chat list"><div class="find"><input id="q" type="search" aria-label="Search chats" placeholder="Search name, number or message"></div>
  <div class="tabs"></div><div class="rows"></div></section><section class="thread" aria-label="Conversation"></section><aside class="side" aria-label="Customer"></aside></div>`;
  $("#q").value = S.q; $("#q").oninput = e => { S.q = e.target.value; list(); };
  $(".rows").onclick = act(e => { const b = e.target.closest("[data-id]"); if (b) return openChat(+b.dataset.id); });
  $(".tabs").onclick = e => { const b = e.target.closest("[data-f]"); if (b) { S.filter = b.dataset.f; list(); } };
  list(); if (S.chat) openChat(S.chat); else blank();
}
function blank() { S.chat = S.open = null; $(".desk").classList.remove("open"); $(".thread").innerHTML = '<p class="empty">Choose a chat to read it. The ones with a yellow edge are waiting for you.</p>'; $(".side").innerHTML = ""; list(); }
function list() {
  const n = f => S.data.chats.filter(c => f === "all" || c.status === f).length;
  paint($(".tabs"), Object.entries({ all: "All", ...STATUS }).map(([k, v]) => `<button data-f="${k}" aria-pressed="${S.filter === k}">${v} ${n(k) || ""}</button>`).join(""));
  const q = S.q.toLowerCase(), rows = S.data.chats.filter(c => (S.filter === "all" || c.status === S.filter) && (!q || [c.name, c.phone, c.last].join(" ").toLowerCase().includes(q)));
  paint($(".rows"), rows.map(c => `<button class="row ${c.status}" data-id="${c.id}" ${S.chat === c.id ? 'aria-current="true"' : ""}><span class="l1"><b>${who(c)}</b><span class="soft small">${ago(c.updated)}</span></span>
    <div class="l2" dir="auto">${esc((c.last || "").split("\n")[0])}</div><span class="l3">${stat(c.status)}${c.unread ? `<span class="count">${c.unread}</span>` : ""}</span></button>`).join("") || '<p class="empty">No chats here.</p>');
}
async function openChat(id) {
  S.chat = id; let c;
  try { c = await api("chats/" + id); } catch (e) { return blank(); }
  if (S.chat !== id || page() !== "chats") return;
  if (c.unread) { await api(`chats/${id}/read`, "POST"); }
  const T = $(".thread");
  if (T.dataset.id !== String(id) || !$(".msgs", T)) {
    T.dataset.id = id;
    T.innerHTML = `<div class="thead"></div><div class="msgs" tabindex="0" aria-label="Messages"></div><div class="nt"></div><form class="compose"><input aria-label="Your reply" dir="auto" maxlength="2000" autocomplete="off"><button class="main">Send</button></form>`;
    $("form", T).onsubmit = act(async e => { e.preventDefault(); const i = $(".compose input", T), text = i.value.trim(); if (!text) return; await api(`chats/${id}/reply`, "POST", { text }); i.value = ""; await tick(); });
    $(".thead", T).onclick = act(async e => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.to === "back") return blank(); await api(`chats/${id}/status`, "POST", { status: b.dataset.to }); await tick(); });
  }
  S.open = c; $(".desk").classList.add("open");
  paint($(".thead", T), `<button class="back" data-to="back" aria-label="Back to chats">‹</button><div class="who"><b>${who(c)}</b>${stat(c.status)}</div>` +
    (c.status === "ai" ? '<button data-to="team">Take over</button>' : `<button data-to="ai">${c.status === "closed" ? "Reopen" : "Let AI answer"}</button>`) + (c.status !== "closed" ? '<button data-to="closed">Close</button>' : ""));
  $(".compose", T).hidden = c.can_write === false;
  paint($(".nt", T), c.can_write === false ? '<div class="notice">The last message from this customer is more than 24 hours old. WhatsApp lets you write again once they message you.</div>' : c.status === "needs" ? '<div class="notice">The assistant has stopped. This customer is waiting for a person.</div>' : "");
  $(".compose input", T).placeholder = c.status === "ai" ? "Reply yourself (this takes over the chat)" : "Write a reply";
  paintMsgs($(".msgs", T), bubbles(c.messages));
  const ok = c.bookings.filter(b => b.status === "confirmed");
  if (paint($(".side"), `<h2>${who(c)}</h2><dl><dt>Phone</dt><dd>${esc(c.phone)}</dd><dt>Language</dt><dd>${c.lang === "ar" ? "Arabic" : "English"}</dd>${c.ad ? `<dt>Came from</dt><dd>${esc(c.ad.source)}${c.ad.campaign ? `<br><span class="soft">${esc(c.ad.campaign)}</span>` : ""}</dd>` : ""}<dt>Appointments</dt><dd>${ok.length}</dd><dt>Booked value</dt><dd>${money(ok.reduce((a, b) => a + b.price, 0))}</dd></dl>
    <h2>Appointments</h2>${c.bookings.map(b => `<div class="bk ${b.status === "cancelled" ? "off" : ""}"><b>${esc(b.service_en)}</b><br>${day(b.start)}, ${time(b.start)}<br>${money(b.price)}</div>`).join("") || '<p class="soft">None yet.</p>'}
    ${S.me.role === "owner" ? '<button class="link danger" id="forget">Delete this customer\'s data</button>' : ""}`) && $("#forget")) $("#forget").onclick = act(async () => {
      if (!await ask("Delete this customer, their messages and their appointments? This cannot be undone.", "Delete customer")) return;
      await api("customers/" + c.customer_id, "DELETE"); blank(); await tick(); toast("Customer deleted");
    });
  list();
}

/* Overview */
async function overview() {
  const o = await api("overview"); if (page() !== "overview") return;
  const max = Math.max(1, ...o.services.map(s => s.n));
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Overview</h1></div>
  <p class="sum"><b>${o.upcoming_count}</b> upcoming appointment${o.upcoming_count === 1 ? "" : "s"} worth <b>${money(o.upcoming_value)}</b>. The assistant handled <b>${o.ai_only} of ${o.customers}</b> chats without the team.</p>
  <div class="two"><section class="sheet"><h2>Next appointments</h2>${o.upcoming.map(b => `<div class="line"><span><b>${who(b)}</b>${esc(b.service_en)}</span><span>${day(b.start)}, ${time(b.start)}</span></div>`).join("") || '<p class="soft">Nothing booked yet.</p>'}</section>
  <div><section class="sheet" style="border-color:var(--bell);margin-bottom:22px"><h2>Waiting for you</h2>${o.waiting.map(c => `<div class="line"><span><b>${who(c)}</b><span class="soft">waiting ${ago(c.updated)}</span></span><button data-chat="${c.id}">Open chat</button></div>`).join("") || '<p class="soft">Nobody is waiting.</p>'}</section>
  <section class="sheet"><h2>Booked services</h2>${o.services.map(s => `<div style="margin-bottom:12px">${esc(s.name)} <span class="soft">${s.n}, ${money(s.value)}</span><div class="bar" style="width:${s.n / max * 100}%"></div></div>`).join("") || '<p class="soft">Nothing booked yet.</p>'}</section></div></div></div>`;
}

/* Bookings: one page of the appointment book */
async function bookings() {
  if (!S.day) { const o = await api("overview"); S.day = (o.upcoming[0]?.start || S.data.now).slice(0, 10); }
  const d = S.day, r = await api("bookings?day=" + d); if (page() !== "bookings") return;
  const list = r.bookings.filter(b => b.status === "confirmed"), H = s => +s.slice(0, 2) + s.slice(3, 5) / 60;
  const from = Math.floor(Math.min(r.hours ? H(r.hours[0]) : 10, ...list.map(b => H(b.start.slice(11))))), to = Math.ceil(Math.max(r.hours ? H(r.hours[1]) : 18, ...list.map(b => H(b.end.slice(11)))));
  const ends = []; list.forEach(b => { let i = ends.findIndex(e => e <= b.start); if (i < 0) i = ends.length; ends[i] = b.end; b.col = i; });
  const w = 100 / Math.max(1, ends.length);
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>${dt(d + "T12:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</h1><button data-d="-1">Previous</button><input type="date" aria-label="Go to date" value="${d}" style="width:auto"><button data-d="1">Next</button><button class="main" id="new">Add booking</button></div><div id="form"></div>
  <p class="soft">${r.hours ? `Open ${time(d + "T" + r.hours[0])} to ${time(d + "T" + r.hours[1])}.` : "Closed on this day."} ${list.length} appointment${list.length === 1 ? "" : "s"}. Select one to move, remind or cancel.</p>
  <div class="book">${Array.from({ length: to - from }, (_, i) => `<div class="hr">${(from + i) % 12 || 12} ${from + i < 12 ? "am" : "pm"}</div>`).join("")}<div class="pad">${list.map(b => { const a = H(b.start.slice(11)), z = H(b.end.slice(11)); return `<button class="ap" data-b="${b.id}" style="top:${(a - from) * 64 + 1}px;height:${(z - a) * 64 - 3}px;left:calc(${b.col * w}% + 6px);width:calc(${w}% - 8px)"><b>${who(b)}</b>${esc(b.service_en)}, ${time(b.start)}</button>`; }).join("")}</div></div><div id="pick"></div></div>`;
  const go = v => { S.day = v; act(bookings)(); };
  $$("[data-d]").forEach(x => x.onclick = () => { const n = dt(d + "T12:00"); n.setDate(n.getDate() + +x.dataset.d); go(iso(n)); });
  $("#new").onclick = act(() => newBooking(d));
  $(".phead input[type=date]").onchange = e => e.target.value && go(e.target.value);
  $$("[data-b]").forEach(x => x.onclick = () => {
    const b = list.find(q => q.id === +x.dataset.b);
    $("#pick").innerHTML = `<section class="sheet" style="margin-top:18px"><h2>${who(b)}</h2><p>${esc(b.service_en)}, ${time(b.start)} to ${time(b.end)}, ${money(b.price)}<br><span class="soft">${esc(b.phone)}</span></p>${b.ad_source ? `<p class="soft">Came from ${esc(b.ad_source)}${b.ad_campaign ? ", " + esc(b.ad_campaign) : ""}</p>` : ""}<p class="soft">${b.reminded ? "Reminder sent " + day(b.reminded) + ", " + time(b.reminded) : "No reminder sent yet"}</p><div class="acts">${b.chat_id ? `<button data-chat="${b.chat_id}">Open chat</button>` : ""}<button id="mv">Move</button><button id="rm">Send reminder now</button><button class="danger" id="cx">Cancel appointment</button></div><div id="mvf"></div></section>`;
    $("#rm").onclick = act(async () => { if (b.reminded && !await ask("This customer already had a reminder. Send another one?", "Send reminder")) return; await api(`bookings/${b.id}/remind`, "POST"); toast("Reminder sent"); await bookings(); });
    $("#mv").onclick = () => {
      $("#mvf").innerHTML = `<form class="fields" style="margin-top:14px"><label><span>New day</span><input type="date" name="day" value="${d}" required></label><label><span>Free times</span><select name="time" required></select></label><button class="main">Move appointment</button></form>`;
      const f = $("#mvf form"), load = act(() => fillSlots(f, `booking=${b.id}`)); f.day.onchange = load; load();
      f.onsubmit = act(async e => { e.preventDefault(); if (!f.time.value) throw Error("Choose a free time"); await api(`bookings/${b.id}/move`, "POST", { start: f.day.value + "T" + f.time.value }); S.day = f.day.value; toast("Appointment moved. The customer is not told automatically."); await bookings(); });
    };
    $("#pick").scrollIntoView({ behavior: "smooth", block: "nearest" });
    $("#cx").onclick = act(async () => { if (!await ask("Cancel this appointment? The customer is not told automatically.", "Cancel appointment")) return; await api(`bookings/${b.id}/cancel`, "POST"); toast("Appointment cancelled"); await bookings(); });
  });
}

async function fillSlots(f, q) {
  f.time.innerHTML = ""; if (!f.day.value) return;
  const l = await api(`slots?day=${f.day.value}&${q}`);
  f.time.innerHTML = l.length ? l.map(t => `<option value="${t}">${time(f.day.value + "T" + t)}</option>`).join("") : '<option value="">Nothing free</option>';
}
async function newBooking(d) {
  const sv = await api("services");
  if (!sv.length) throw Error("Add a service in Settings first");
  $("#form").innerHTML = `<form class="sheet" style="margin-bottom:18px"><h2>Add booking</h2><div class="fields"><label><span>Customer name</span><input name="who" required maxlength="40" dir="auto"></label><label><span>Phone</span><input name="phone" type="tel" required maxlength="25" placeholder="050 123 4567"></label>
    <label><span>Service</span><select name="sid">${sv.map(s => `<option value="${s.id}">${esc(s.name_en)}, ${money(s.price)}</option>`).join("")}</select></label><label><span>Day</span><input type="date" name="day" value="${d}" required></label><label><span>Free times</span><select name="time" required></select></label>
    <label class="check"><input type="checkbox" name="ok"><span>Customer agreed to WhatsApp reminders</span></label></div><div class="acts" style="margin-top:16px"><button class="main">Save booking</button><button type="button" id="nx">Close</button></div></form>`;
  const f = $("#form form"), load = act(() => fillSlots(f, "service_id=" + f.sid.value)); f.sid.onchange = f.day.onchange = load; load(); f.who.focus();
  $("#nx").onclick = () => $("#form").innerHTML = "";
  f.onsubmit = act(async e => { e.preventDefault(); if (!f.time.value) throw Error("Choose a free time"); await api("bookings", "POST", { name: f.who.value.trim(), phone: f.phone.value, service_id: +f.sid.value, start: f.day.value + "T" + f.time.value, remind: f.ok.checked }); S.day = f.day.value; toast("Booking saved"); await bookings(); });
}

/* Ads */
async function adsPage() {
  const r = await api("ads?days=" + (S.days || 30)); if (page() !== "ads") return;
  const n = r.rows.reduce((a, x) => a + x.bookings, 0), v = r.rows.reduce((a, x) => a + x.value, 0);
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Ads</h1><select id="days" aria-label="Period" style="width:auto">${[7, 30, 90].map(x => `<option value="${x}" ${x === (S.days || 30) ? "selected" : ""}>Last ${x} days</option>`).join("")}</select></div>
  <p class="sum">Tracked links brought <b>${n}</b> booking${n === 1 ? "" : "s"} worth <b>${money(v)}</b>. Another <b>${r.other.bookings}</b> came without a tracked link.</p>
  <section class="sheet"><h2>From click to booking</h2>${r.rows.length ? `<table class="tbl nums"><thead><tr><th>Campaign<th>Clicks<th>Chats<th>Bookings<th>Value</tr></thead><tbody>${r.rows.map(x => `<tr><td>${esc(x.campaign || "No campaign name")}<br><span class="soft small">${esc(x.source)}</span><td>${x.clicks}<td>${x.chats}<td>${x.bookings}<td>${money(x.value)}</tr>`).join("")}</tbody></table>` : '<p class="soft">No tracked clicks yet. Add the line below to the landing page.</p>'}</section>
  <div class="two" style="margin-top:22px"><section class="sheet"><h2>Put this on the landing page</h2><p class="soft">Add it once, before the closing body tag. Every WhatsApp button on that page then carries the ad click with it.</p><code id="snip">${esc(r.script)}</code><p><button id="copy">Copy</button></p></section>
  <section class="sheet"><h2>Send bookings to Google Ads</h2><p class="soft">A file of confirmed bookings from the last 63 days that have a Google click ID. Cancelled ones are left out.</p><button id="csv">${S.me.csv === false ? "Show file" : "Download file"}</button><div id="csvout"></div></section></div></div>`;
  $("#days").onchange = e => { S.days = +e.target.value; act(adsPage)(); };
  $("#copy").onclick = act(async () => { try { await navigator.clipboard.writeText(r.script); toast("Copied"); } catch { throw Error("Select the line and copy it by hand"); } });
  $("#csv").onclick = act(async () => { if (S.me.csv === false) $("#csvout").innerHTML = `<pre>${esc((await api("ads/csv")).text)}</pre>`; else location.href = "/api/ads/conversions.csv"; });
}

async function leads() {
  const l = await api("leads"); if (page() !== "leads") return;
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Leads</h1></div><p class="soft">People who wrote in and have no appointment yet.</p><section class="sheet">${l.length ? `<table class="tbl"><thead><tr><th>Customer<th>Asked about<th class="hide-s">Status<th class="hide-s">Last message<th></tr></thead><tbody>${l.map(c => `<tr><td>${who(c)}${c.name ? `<br><span class="soft small">${esc(c.phone)}</span>` : ""}${c.ad_source ? `<br><span class="soft small">${esc(c.ad_source)}${c.ad_campaign ? ", " + esc(c.ad_campaign) : ""}</span>` : ""}<td>${esc(c.interest) || '<span class="soft">Not said</span>'}<td class="hide-s">${stat(c.status)}<td class="hide-s">${ago(c.updated)}<td style="text-align:right"><button data-chat="${c.chat_id}">Open chat</button></tr>`).join("")}</tbody></table>` : '<p class="soft">Everyone who wrote in has an appointment.</p>'}</section></div>`;
}

/* Try it */
const ASKS = ["How much is the HydraFacial?", "Book a gel manicure tomorrow at 5pm", "Do you do botox?", "I want to talk to a person", "كم سعر البالياج؟", "ابي احجز بكرة الساعة 6 مساء"];
const newPhone = () => "+97150000" + String(1000 + Math.floor(Math.random() * 8999));
function tryIt() {
  S.phone ||= newPhone();
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Try it</h1><button id="again">Start as a new customer</button></div><div class="try"><div class="phone"><div class="thead"><div class="who"><b>${esc(S.data.business)}</b><span class="soft small">You are the customer</span></div></div><div class="msgs" tabindex="0" aria-label="Messages"></div>
  <form class="compose"><input aria-label="Message" placeholder="Message" dir="auto" maxlength="2000" autocomplete="off"><button class="main">Send</button></form></div><div><h2>Send one of these</h2><div class="asks">${ASKS.map(a => `<button dir="auto">${a}</button>`).join("")}</div><section class="sheet"><h2>What happened behind the counter</h2><div id="trace"></div></section></div></div></div>`;
  const send = act(async text => {
    const b = $(".phone .main"); b.disabled = true;
    try { const r = await api("try", "POST", { phone: S.phone, text }); S.tryChat = r.chat_id; S.trace = r; } finally { b.disabled = false; }
    await tick();
  });
  $(".phone form").onsubmit = e => { e.preventDefault(); const i = $(".phone input"), v = i.value.trim(); if (v && !$(".phone .main").disabled) { i.value = ""; send(v); } };
  $(".asks").onclick = e => { if (e.target.matches("button") && !$(".phone .main").disabled) send(e.target.textContent); };
  $("#again").onclick = () => { S.phone = newPhone(); S.tryChat = S.trace = null; tryIt(); };
  act(tryRefresh)();
}
async function tryRefresh() {
  const box = $(".phone .msgs"), t = S.trace, u = t?.understood;
  if (!S.tryChat) { paint(box, '<p class="empty">Write a message in English or Arabic.</p>'); return paint($("#trace"), '<p class="soft">Send a message to see what the assistant understood and who is answering.</p>'); }
  let c; try { c = await api("chats/" + S.tryChat); } catch { S.tryChat = S.trace = null; return tryRefresh(); }
  if (page() !== "try") return;
  paintMsgs($(".phone .msgs"), bubbles(c.messages));
  const L = { human: "Wants a person", medical: "Health question, for the team", reschedule: "Wants to move an appointment", cancel: "Wants to cancel", price: "Asks a price", hours: "Asks opening hours", location: "Asks the address", book: "Wants to book", services: "Asks what you offer", thanks: "Says thanks", greeting: "Says hello", yes: "Says yes", no: "Says no", none: "No clear request" };
  paint($("#trace"), `<dl class="facts"><dt>Answering now</dt><dd>${stat(c.status)}</dd>${u ? `<dt>Understood</dt><dd>${L[u.intent]}</dd>${u.service ? `<dt>Service</dt><dd>${esc(u.service)}</dd>` : ""}${u.date ? `<dt>Date</dt><dd>${day(u.date + "T12:00")}</dd>` : ""}${u.time ? `<dt>Time said</dt><dd>${u.time}</dd>` : ""}<dt>Read by</dt><dd>${u.source === "model" ? "AI model" : "Built-in rules"}</dd>` : "<dt>Last message</dt><dd>The assistant stayed silent. The team has this chat.</dd>"}<dt>Appointments</dt><dd>${c.bookings.filter(b => b.status === "confirmed").map(b => `${esc(b.service_en)}, ${day(b.start)}, ${time(b.start)}`).join("<br>") || "None"}</dd></dl><p><button data-chat="${c.id}">Open in Chats</button></p>`);
}

/* Settings */
async function settings() {
  const [s, cn, us] = await Promise.all([api("settings"), api("connections"), api("users")]); if (page() !== "setup") return;
  const row = v => `<div class="sv" data-id="${v.id || ""}"><label><span>Name</span><input name="name_en" required maxlength="80" value="${esc(v.name_en)}"></label><label><span>Arabic name</span><input name="name_ar" dir="rtl" maxlength="80" value="${esc(v.name_ar)}"></label><label><span>Other words customers use</span><input name="aliases" dir="auto" maxlength="300" value="${esc(v.aliases)}"></label><label><span>Price</span><input name="price" type="number" min="0" required value="${v.price ?? ""}"></label><label><span>Minutes</span><input name="minutes" type="number" min="5" max="720" required value="${v.minutes ?? 60}"></label><button type="button" class="danger rm">Remove</button></div>`;
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Settings</h1></div><form class="set">
  <section class="sheet"><h2>Business</h2><div class="fields"><label><span>Name</span><input id="s-name" required maxlength="80" value="${esc(s.name)}"></label><label><span>Address</span><input id="s-address" maxlength="200" value="${esc(s.address)}"></label><label><span>Appointments at the same time</span><input id="s-cap" type="number" min="1" max="50" required value="${s.capacity}"></label><label class="check" style="align-self:end;min-height:40px"><input id="s-on" type="checkbox" ${s.assistant_on ? "checked" : ""}><span>Assistant answers new messages</span></label></div></section>
  <section class="sheet"><h2>Services and prices</h2><p class="soft">The assistant only quotes what is written here, in ${esc(s.currency)}.</p><div id="svs">${s.services.map(row).join("")}</div><button type="button" id="add">Add a service</button></section>
  <section class="sheet"><h2>Opening hours</h2>${DAYS.map((d, i) => `<div class="day"><label class="check"><input type="checkbox" ${s.hours[i] ? "checked" : ""}><span>${d.slice(0, 3)}</span></label><input type="time" aria-label="${d} opens" value="${s.hours[i]?.[0] || "10:00"}"><input type="time" aria-label="${d} closes" value="${s.hours[i]?.[1] || "22:00"}"></div>`).join("")}</section>
  <section class="sheet"><h2>Reminders and ads</h2><div class="fields"><label class="check"><input id="s-rem" type="checkbox" ${s.reminder_on ? "checked" : ""}><span>Send WhatsApp reminders</span></label><label><span>Hours before the appointment</span><input id="s-hrs" type="number" min="2" max="72" required value="${s.reminder_hours}"></label><label><span>Approved template name</span><input id="s-tpl" required pattern="[a-z0-9_]+" value="${esc(s.reminder_template)}"></label><label><span>Conversion name in Google Ads</span><input id="s-cnv" required maxlength="100" value="${esc(s.conversion_name)}"></label></div></section>
  <div class="save"><button class="main">Save settings</button>${S.me.demo ? '<button type="button" class="link danger" id="reset">Reset demo data</button>' : ""}</div></form>
  <section class="sheet" style="margin-top:22px"><h2>Connections</h2>${[["whatsapp", "WhatsApp", "Webhook address: " + cn.webhook], ["telegram", "Phone alerts by Telegram", "Rings when a customer is waiting for a person"], ["ai", "AI model", cn.ai ? "Reads free wording. Built-in rules take over if it fails" : "Built-in rules are reading the messages"]].map(([k, t, x]) => `<div class="line"><span><b>${t}</b><span class="soft small">${esc(x)}</span></span>${cn[k] ? `<button data-test="${k}">Test</button>` : '<span class="soft">Not connected</span>'}</div>`).join("")}</section>
  ${S.me.demo ? "" : `<section class="sheet" style="margin-top:22px"><h2>People</h2>${us.map(u => `<div class="line"><span><b>${esc(u.name)}</b><span class="soft small">${esc(u.email)}</span></span><span>${u.role === "owner" ? "Owner" : "Staff"}</span>${u.id === S.me.id ? "" : `<button class="danger" data-rmu="${u.id}">Remove</button>`}</div>`).join("")}
  <form id="nu" class="fields" style="margin-top:18px"><label><span>Name</span><input name="nm" required maxlength="60"></label><label><span>Email</span><input name="em" type="email" required></label><label><span>First password, at least 10 characters</span><input name="pw" type="password" minlength="10" required autocomplete="new-password"></label><label><span>Can do</span><select name="rl"><option value="staff">Staff: chats and bookings</option><option value="owner">Owner: everything</option></select></label><button>Add person</button></form></section>`}</div>`;
  $$("[data-test]").forEach(b => b.onclick = act(async () => { b.disabled = true; try { toast((await api(`connections/${b.dataset.test}/test`, "POST")).text); } finally { b.disabled = false; } }));
  $$("[data-rmu]").forEach(b => b.onclick = act(async () => { if (!await ask("Remove this person? They are logged out at once.", "Remove")) return; await api("users/" + b.dataset.rmu, "DELETE"); await settings(); }));
  if ($("#nu")) $("#nu").onsubmit = act(async e => { e.preventDefault(); const f = e.target; await api("users", "POST", { name: f.nm.value, email: f.em.value, password: f.pw.value, role: f.rl.value }); toast("Person added"); await settings(); });
  $("#add").onclick = () => { $("#svs").insertAdjacentHTML("beforeend", row({})); $("#svs .sv:last-child input").focus(); };
  $("#svs").onclick = e => { if (e.target.matches(".rm")) e.target.closest(".sv").remove(); };
  $("form.set").onsubmit = act(async e => {
    e.preventDefault();
    await api("settings", "PUT", { name: $("#s-name").value, address: $("#s-address").value, capacity: +$("#s-cap").value, assistant_on: $("#s-on").checked, reminder_on: $("#s-rem").checked, reminder_hours: +$("#s-hrs").value, reminder_template: $("#s-tpl").value, conversion_name: $("#s-cnv").value,
      services: $$(".sv").map(r => ({ id: +r.dataset.id || null, ...Object.fromEntries($$("input", r).map(i => [i.name, i.type === "number" ? +i.value : i.value])) })),
      hours: $$(".day").map(r => { const [on, a, b] = $$("input", r); return on.checked ? [a.value, b.value] : null; }) });
    toast("Settings saved"); await tick(); await settings();
  });
  if ($("#reset")) $("#reset").onclick = act(async () => { if (!await ask("Replace everything with the demo data? Your changes will be lost.", "Reset demo data")) return; await api("reset", "POST"); S.chat = S.tryChat = S.trace = S.day = null; await tick(); await settings(); toast("Demo data reset"); });
}

async function tick() {
  S.data = await api("chats");
  $("#biz").textContent = S.data.business; $("#onoff").textContent = S.data.assistant_on ? "Assistant is on" : "Assistant is off";
  const n = S.data.chats.filter(c => c.status === "needs").length;
  document.title = (n ? `(${n}) ` : "") + "Istiqbal";
  paint($("#nav"), Object.entries(PAGES).filter(([k]) => allowed(k)).map(([k, [t, i]]) => `<a href="#${k}" ${page() === k ? 'aria-current="page"' : ""}><svg viewBox="0 0 24 24" aria-hidden="true">${i}</svg>${t}${k === "chats" && n ? `<span class="count" title="Waiting for you">${n}</span>` : ""}</a>`).join(""));
  if (page() === "chats" && $(".rows")) { list(); if (S.chat) await openChat(S.chat); }
  if (page() === "try" && $(".phone")) await tryRefresh();
}
const show = act(async () => { await tick(); await { chats, overview, bookings, leads, ads: adsPage, try: tryIt, setup: settings }[page()](); });
document.addEventListener("click", e => { const b = e.target.closest("[data-chat]"); if (b) { S.chat = +b.dataset.chat; S.filter = "all"; S.q = ""; location.hash = "chats"; } });
addEventListener("hashchange", () => { $("#main").scrollTop = 0; show(); });
act(async () => {
  S.me = await api("me");
  if (!S.me.demo) {
    $(".biz").insertAdjacentHTML("afterend", '<details class="acct"><summary></summary><div><button id="pw">Change password</button><button id="out">Log out</button></div></details>');
    $(".acct summary").textContent = S.me.name;
    $("#out").onclick = act(async () => { await api("logout", "POST"); location.replace("/login"); });
    $("#pw").onclick = () => {
      const d = document.createElement("dialog"); d.innerHTML = '<form><label><span>Current password</span><input name="a" type="password" required autocomplete="current-password"></label><label><span>New password, at least 10 characters</span><input name="b" type="password" minlength="10" required autocomplete="new-password"></label><p></p><button type="button">Go back</button> <button class="main">Change password</button></form>';
      document.body.append(d); d.onclose = () => d.remove(); d.showModal(); $("button", d).onclick = () => d.close();
      $("form", d).onsubmit = async e => { e.preventDefault(); try { await api("password", "POST", { old: e.target.a.value, new: e.target.b.value }); d.close(); toast("Password changed"); } catch (x) { $("p", d).textContent = x.message; } };
    };
  }
  show();
})(); setInterval(() => document.hidden || tick().catch(() => {}), 2500);
