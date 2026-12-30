"use strict";
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PAGES = {
  chats: ["Chats", '<path d="M4 5h16v11H9l-5 4z"/>'], overview: ["Overview", '<path d="M4 20V10M12 20V4M20 20v-7"/>'],
  bookings: ["Bookings", '<path d="M4 6h16v14H4zM4 10h16M8 3v4M16 3v4"/>'], customers: ["Customers", '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 15-5 16 0"/>'],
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
    T.innerHTML = `<div class="thead"></div><div class="msgs" tabindex="0" aria-label="Messages"></div><div class="nt"></div><div class="quick"></div><form class="compose"><input aria-label="Your reply" dir="auto" maxlength="2000" autocomplete="off"><button class="main">Send</button></form>`;
    $("form", T).onsubmit = act(async e => { e.preventDefault(); const i = $(".compose input", T), text = i.value.trim(); if (!text) return; await api(`chats/${id}/reply`, "POST", { text }); i.value = ""; await tick(); });
    api("basics").then(b => {
      if (T.dataset.id !== String(id) || !b.quick.length) return;
      $(".quick", T).innerHTML = `<select aria-label="Saved replies"><option value="">Saved replies</option>${b.quick.map(q => `<option>${esc(q)}</option>`).join("")}</select>`;
      $(".quick select", T).onchange = e => { const i = $(".compose input", T); i.value = e.target.value; e.target.value = ""; i.focus(); };
    }).catch(() => {});
    $(".thead", T).onclick = act(async e => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.to === "back") return blank(); await api(`chats/${id}/status`, "POST", { status: b.dataset.to }); await tick(); });
  }
  S.open = c; $(".desk").classList.add("open");
  paint($(".thead", T), `<button class="back" data-to="back" aria-label="Back to chats">‹</button><div class="who"><b>${who(c)}</b>${stat(c.status)}</div>` +
    (c.status === "ai" ? '<button data-to="team">Take over</button>' : `<button data-to="ai">${c.status === "closed" ? "Reopen" : "Let AI answer"}</button>`) + (c.status !== "closed" ? '<button data-to="closed">Close</button>' : ""));
  $(".compose", T).hidden = $(".quick", T).hidden = c.can_write === false;
  paint($(".nt", T), c.can_write === false ? '<div class="notice">The last message from this customer is more than 24 hours old. WhatsApp lets you write again once they message you.</div>' : c.status === "needs" ? '<div class="notice">The assistant has stopped. This customer is waiting for a person.</div>' : "");
  $(".compose input", T).placeholder = c.status === "ai" ? "Reply yourself (this takes over the chat)" : "Write a reply";
  paintMsgs($(".msgs", T), bubbles(c.messages));
  const ok = c.bookings.filter(b => b.status === "confirmed");
  if (paint($(".side"), `<h2>${who(c)}</h2><dl><dt>Phone</dt><dd>${esc(c.phone)}</dd><dt>Language</dt><dd>${c.lang === "ar" ? "Arabic" : "English"}</dd>${c.ad ? `<dt>Came from</dt><dd>${esc(c.ad.source)}${c.ad.campaign ? `<br><span class="soft">${esc(c.ad.campaign)}</span>` : ""}</dd>` : ""}<dt>Appointments</dt><dd>${ok.length}</dd><dt>Booked value</dt><dd>${money(ok.reduce((a, b) => a + b.price, 0))}</dd></dl>
    ${c.note ? `<h2>Note</h2><p dir="auto" class="pre">${esc(c.note)}</p>` : ""}<button data-person="${c.customer_id}">Notes and history</button>
    <h2 style="margin-top:22px">Appointments</h2>${c.bookings.map(b => `<div class="bk ${b.status === "cancelled" ? "off" : ""}"><b>${esc(b.service_en)}</b><br>${day(b.start)}, ${time(b.start)}<br>${money(b.price)}</div>`).join("") || '<p class="soft">None yet.</p>'}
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

/* Bookings: one page of the appointment book, a column for each person */
const told = (r, tell, done) => r.not_told ? done + ". " + r.not_told : done + (tell ? " and the customer was told" : ". The customer was not told");
const staffPick = (st, now) => `<label><span>With</span><select name="staff"><option value="">Anyone free</option>${st.map(p => `<option value="${p.id}" ${p.id === now ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></label>`;
async function bookings() {
  if (!S.day) { const o = await api("overview"); S.day = (o.upcoming[0]?.start || S.data.now).slice(0, 10); }
  const d = S.day, [r, base] = await Promise.all([api("bookings?day=" + d), api("basics")]); if (page() !== "bookings") return;
  const list = r.bookings.filter(b => b.status === "confirmed"), H = s => +s.slice(0, 2) + s.slice(3, 5) / 60, past = b => b.start <= S.data.now;
  const from = Math.floor(Math.min(r.hours ? H(r.hours[0]) : 10, ...list.map(b => H(b.start.slice(11))))), to = Math.ceil(Math.max(r.hours ? H(r.hours[1]) : 18, ...list.map(b => H(b.end.slice(11)))));
  let cols = r.staff.map(p => ({ id: p.id, name: p.name, sub: p.hours ? `${time(d + "T" + p.hours[0])} to ${time(d + "T" + p.hours[1])}` : "Off" }));
  const rest = list.filter(b => !cols.some(p => p.id === b.staff_id)), ends = [];
  rest.forEach(b => { let i = ends.findIndex(e => e <= b.start); if (i < 0) i = ends.length; ends[i] = b.end; b.col = cols.length + i; });
  list.forEach(b => { if (b.col == null) b.col = cols.findIndex(p => p.id === b.staff_id); });
  if (cols.length) ends.forEach(() => cols.push({ name: "No one named", sub: "" }));
  const n = Math.max(1, cols.length || ends.length), w = 100 / n;
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>${dt(d + "T12:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</h1><button data-d="-1">Previous</button><input type="date" aria-label="Go to date" value="${d}" style="width:auto"><button data-d="1">Next</button><button class="main" id="new">Add booking</button></div><div id="form"></div>
  <p class="soft">${r.hours ? `Open ${time(d + "T" + r.hours[0])} to ${time(d + "T" + r.hours[1])}.` : `Closed on this day${r.closed_note ? ": " + esc(r.closed_note) : ""}.`} ${list.length} appointment${list.length === 1 ? "" : "s"}. Select one to change it.</p>
  <div class="scroll"><div style="min-width:${86 + n * 118}px">${cols.length ? `<div class="heads">${cols.map(p => `<div style="width:${w}%"><b dir="auto">${esc(p.name)}</b><span class="soft small">${p.sub}</span></div>`).join("")}</div>` : ""}
  <div class="book">${Array.from({ length: to - from }, (_, i) => `<div class="hr">${(from + i) % 12 || 12} ${from + i < 12 ? "am" : "pm"}</div>`).join("")}<div class="pad">${cols.slice(1).map((_, i) => `<i style="left:${(i + 1) * w}%"></i>`).join("")}${list.map(b => { const a = H(b.start.slice(11)), z = H(b.end.slice(11)); return `<button class="ap ${b.outcome === "noshow" ? "no" : ""}" data-b="${b.id}" style="top:${(a - from) * 64 + 1}px;height:${(z - a) * 64 - 3}px;left:calc(${b.col * w}% + 6px);width:calc(${w}% - 8px)"><b>${who(b)}</b>${esc(b.service_en)}, ${time(b.start)}</button>`; }).join("")}</div></div></div></div><div id="pick"></div></div>`;
  const go = v => { S.day = v; act(bookings)(); };
  $$("[data-d]").forEach(x => x.onclick = () => { const n = dt(d + "T12:00"); n.setDate(n.getDate() + +x.dataset.d); go(iso(n)); });
  $("#new").onclick = act(() => newBooking(d, base));
  $(".phead input[type=date]").onchange = e => e.target.value && go(e.target.value);
  $$("[data-b]").forEach(x => x.onclick = () => {
    const b = list.find(q => q.id === +x.dataset.b), done = past(b);
    $("#pick").innerHTML = `<section class="sheet" style="margin-top:18px"><h2>${who(b)}</h2><p>${esc(b.service_en)}${b.staff ? " with " + esc(b.staff) : ""}, ${time(b.start)} to ${time(b.end)}, ${money(b.price)}<br><span class="soft">${esc(b.phone)}</span></p>${b.ad_source ? `<p class="soft">Came from ${esc(b.ad_source)}${b.ad_campaign ? ", " + esc(b.ad_campaign) : ""}</p>` : ""}
      <p class="soft">${done ? { came: "Marked as came", noshow: "Marked as did not come", "": "Not marked yet" }[b.outcome] : b.reminded ? "Reminder sent " + day(b.reminded) + ", " + time(b.reminded) : "No reminder sent yet"}</p>
      <div class="acts"><button data-person="${b.customer_id}">Notes and history</button>${b.chat_id ? `<button data-chat="${b.chat_id}">Open chat</button>` : ""}${done ? '<button data-o="came">Came</button><button data-o="noshow">Did not come</button>' : '<button id="mv">Move</button><button id="rm">Send reminder now</button><button class="danger" id="cx">Cancel appointment</button>'}</div><div id="mvf"></div></section>`;
    $("#pick").scrollIntoView({ behavior: "smooth", block: "nearest" });
    $$("[data-o]").forEach(q => q.onclick = act(async () => { await api(`bookings/${b.id}/outcome`, "POST", { outcome: q.dataset.o }); toast("Saved"); await bookings(); }));
    if (done) return;
    $("#rm").onclick = act(async () => { if (b.reminded && !await ask("This customer already had a reminder. Send another one?", "Send reminder")) return; await api(`bookings/${b.id}/remind`, "POST"); toast("Reminder sent"); await bookings(); });
    const tell = '<label class="check"><input type="checkbox" name="tell" checked><span>Tell the customer on WhatsApp</span></label>';
    $("#mv").onclick = () => {
      $("#mvf").innerHTML = `<form class="fields" style="margin-top:14px"><label><span>New day</span><input type="date" name="day" value="${d}" required></label>${base.staff.length ? staffPick(base.staff, b.staff_id) : ""}<label><span>Free times</span><select name="time" required></select></label>${tell}<button class="main">Move appointment</button></form>`;
      const f = $("#mvf form"), load = act(() => fillSlots(f, `booking=${b.id}`)); f.day.onchange = load; if (f.staff) f.staff.onchange = load; load();
      f.onsubmit = act(async e => { e.preventDefault(); if (!f.time.value) throw Error("Choose a free time"); const t = f.tell.checked, q = await api(`bookings/${b.id}/move`, "POST", { start: f.day.value + "T" + f.time.value, tell: t, staff_id: +f.staff?.value || null }); S.day = f.day.value; toast(told(q, t, "Appointment moved")); await bookings(); });
    };
    $("#cx").onclick = () => {
      $("#mvf").innerHTML = `<form style="margin-top:14px">${tell}<button class="danger">Yes, cancel this appointment</button></form>`;
      $("#mvf form").onsubmit = act(async e => { e.preventDefault(); const t = e.target.tell.checked, q = await api(`bookings/${b.id}/cancel`, "POST", { tell: t }); toast(told(q, t, "Appointment cancelled")); await bookings(); });
    };
  });
}

async function fillSlots(f, q) {
  f.time.innerHTML = ""; if (!f.day.value) return;
  const l = await api(`slots?day=${f.day.value}&${q}${f.staff?.value ? "&staff_id=" + f.staff.value : ""}`);
  f.time.innerHTML = l.length ? l.map(t => `<option value="${t}">${time(f.day.value + "T" + t)}</option>`).join("") : '<option value="">Nothing free</option>';
}
async function newBooking(d, base) {
  const sv = base.services;
  if (!sv.length) throw Error("Add a service in Settings first");
  $("#form").innerHTML = `<form class="sheet" style="margin-bottom:18px"><h2>Add booking</h2><div class="fields"><label><span>Customer name</span><input name="who" required maxlength="40" dir="auto"></label><label><span>Phone</span><input name="phone" type="tel" required maxlength="25" placeholder="050 123 4567"></label>
    <label><span>Service</span><select name="sid">${sv.map(s => `<option value="${s.id}">${esc(s.name_en)}, ${money(s.price)}</option>`).join("")}</select></label><label><span>Day</span><input type="date" name="day" value="${d}" required></label>${base.staff.length ? staffPick(base.staff) : ""}<label><span>Free times</span><select name="time" required></select></label>
    <label class="check"><input type="checkbox" name="ok"><span>Customer agreed to WhatsApp reminders</span></label><label class="check"><input type="checkbox" name="promo"><span>Customer agreed to offers</span></label></div><div class="acts" style="margin-top:16px"><button class="main">Save booking</button><button type="button" id="nx">Close</button></div></form>`;
  const f = $("#form form"), load = act(() => fillSlots(f, "service_id=" + f.sid.value)); f.sid.onchange = f.day.onchange = load; if (f.staff) f.staff.onchange = load; load(); f.who.focus();
  $("#nx").onclick = () => $("#form").innerHTML = "";
  f.onsubmit = act(async e => { e.preventDefault(); if (!f.time.value) throw Error("Choose a free time"); await api("bookings", "POST", { name: f.who.value.trim(), phone: f.phone.value, service_id: +f.sid.value, start: f.day.value + "T" + f.time.value, remind: f.ok.checked, promo: f.promo.checked, staff_id: +f.staff?.value || null }); S.day = f.day.value; toast("Booking saved"); await bookings(); });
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

/* Customers */
const FIND = { all: ["Everyone", () => true], leads: ["No appointment yet", c => !c.visits && !c.next_visit], next: ["Coming up", c => c.next_visit], away: ["Not seen for 45 days", c => c.last_visit && !c.next_visit && dt(S.data.now) - dt(c.last_visit) > 45 * 864e5], noshow: ["Missed one", c => c.noshows] };
async function customers() {
  if (S.person) return person(S.person);
  const l = await api("customers"); if (page() !== "customers") return;
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Customers</h1></div><input id="cq" type="search" aria-label="Search customers" placeholder="Search name, number or note"><div class="tabs" style="padding:8px 0 0;margin-bottom:16px"></div><section class="sheet" id="cl"></section></div>`;
  const draw = () => {
    const q = (S.cq || "").toLowerCase(), k = S.cf || "all", rows = l.filter(FIND[k][1]).filter(c => !q || [c.name, c.phone, c.note].join(" ").toLowerCase().includes(q));
    $(".tabs").innerHTML = Object.entries(FIND).map(([x, [t, f]]) => `<button data-f="${x}" aria-pressed="${x === k}">${t} ${l.filter(f).length}</button>`).join("");
    $("#cl").innerHTML = rows.map(c => `<div class="line"><span><b>${who(c)}</b><span class="soft small">${c.visits ? `${c.visits} visit${c.visits === 1 ? "" : "s"}, ${money(c.spent)}` : c.interest ? "Asked about " + esc(c.interest) : "No visits yet"}${c.noshows ? `, missed ${c.noshows}` : ""}${c.ad_source ? `. From ${esc(c.ad_source)}` : ""}</span></span><span class="soft small hide-s">${c.next_visit ? "Next: " + day(c.next_visit) : c.last_visit ? "Last: " + day(c.last_visit) : ""}</span><button data-person="${c.id}">Open</button></div>`).join("") || '<p class="soft">No customers here.</p>';
  };
  $("#cq").value = S.cq || ""; $("#cq").oninput = e => { S.cq = e.target.value; draw(); };
  $(".tabs").onclick = e => { const b = e.target.closest("[data-f]"); if (b) { S.cf = b.dataset.f; draw(); } };
  draw();
}
async function person(id) {
  let c; try { c = await api("customers/" + id); } catch { S.person = null; return customers(); }
  if (page() !== "customers") return;
  const now = S.data.now, ok = c.bookings.filter(b => b.status === "confirmed" && b.end <= now && b.outcome !== "noshow");
  $("#main").innerHTML = `<div class="page"><div class="phead"><button id="bk">All customers</button><h1>${who(c)}</h1>${c.chat_id ? `<button data-chat="${c.chat_id}">Open chat</button>` : ""}</div>
  <p class="sum">${ok.length ? `<b>${ok.length}</b> visit${ok.length === 1 ? "" : "s"} worth <b>${money(ok.reduce((a, b) => a + b.price, 0))}</b>.` : "No visits yet."}</p>
  <div class="two"><section class="sheet"><h2>Appointments</h2>${c.bookings.map(b => `<div class="line"><span><b>${esc(b.service_en)}${b.staff ? " with " + esc(b.staff) : ""}</b><span class="soft small">${day(b.start)} ${b.start.slice(0, 4)}, ${time(b.start)}</span></span><span>${b.status === "cancelled" ? "Cancelled" : b.start > now ? "Coming up" : b.outcome === "noshow" ? '<span class="bad">Did not come</span>' : "Came"}</span></div>`).join("") || '<p class="soft">None yet.</p>'}</section>
  <form class="sheet" id="cf"><h2>Details</h2><label><span>Name</span><input name="nm" maxlength="40" dir="auto" value="${esc(c.name)}"></label><p class="soft small">${esc(c.phone)}</p><label><span>Note for the team, never sent to the customer</span><textarea name="note" rows="4" maxlength="2000" dir="auto">${esc(c.note)}</textarea></label>
  <label class="check"><input type="checkbox" name="rem" ${c.remind ? "checked" : ""}><span>Agreed to reminders</span></label><label class="check"><input type="checkbox" name="pro" ${c.promo ? "checked" : ""}><span>Agreed to offers</span></label><button class="main" style="margin-top:14px">Save details</button>
  <h2 style="margin-top:26px">Send a message</h2><div class="acts"><button type="button" data-send="review">Ask for a review</button><button type="button" data-send="comeback">Invite back</button></div>${c.comeback ? `<p class="soft small">Last invited ${day(c.comeback)}</p>` : ""}</form></div></div>`;
  $("#bk").onclick = () => { S.person = null; act(customers)(); };
  const f = $("#cf");
  f.onsubmit = act(async e => { e.preventDefault(); await api("customers/" + id, "PUT", { name: f.nm.value, note: f.note.value, remind: f.rem.checked, promo: f.pro.checked }); toast("Details saved"); await tick(); await person(id); });
  $$("[data-send]").forEach(b => b.onclick = act(async () => {
    const r = b.dataset.send === "review"; if (!await ask(r ? "Send this customer your Google review link?" : "Send this customer an invitation to come back?", "Send")) return;
    await api(`customers/${id}/send/${b.dataset.send}`, "POST"); toast(r ? "Review request sent" : "Invitation sent"); await person(id);
  }));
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
const week = l => l.map(r => { const [on, a, b] = $$("input", r); return on.checked ? [a.value, b.value] : null; });
async function settings() {
  const [s, cn, us, off] = await Promise.all([api("settings"), api("connections"), api("users"), api("timeoff")]); if (page() !== "setup") return;
  const row = v => `<div class="sv" data-id="${v.id || ""}"><label><span>Name</span><input name="name_en" required maxlength="80" value="${esc(v.name_en)}"></label><label><span>Arabic name</span><input name="name_ar" dir="rtl" maxlength="80" value="${esc(v.name_ar)}"></label><label><span>Other words customers use</span><input name="aliases" dir="auto" maxlength="300" value="${esc(v.aliases)}"></label><label><span>Price</span><input name="price" type="number" min="0" required value="${v.price ?? ""}"></label><label><span>Minutes</span><input name="minutes" type="number" min="5" max="720" required value="${v.minutes ?? 60}"></label><button type="button" class="danger rm">Remove</button></div>`;
  const DAY3 = DAYS.map(x => x.slice(0, 3));
  const man = p => { const on = p.hours.find(Boolean) || ["10:00", "22:00"]; return `<fieldset class="man" data-id="${p.id || ""}"><div class="fields"><label><span>Name</span><input name="name" required maxlength="40" value="${esc(p.name)}"></label><label><span>Arabic name</span><input name="name_ar" dir="rtl" maxlength="40" value="${esc(p.name_ar)}"></label></div>
    <div class="picks"><span class="soft small">Does</span>${s.services.map(v => `<label class="check"><input type="checkbox" name="sv" value="${v.id}" ${!p.services.length || p.services.includes(v.id) ? "checked" : ""}><span>${esc(v.name_en)}</span></label>`).join("")}</div>
    <details><summary>Working hours</summary>${DAY3.map((x, i) => `<div class="day"><label class="check"><input type="checkbox" ${p.hours[i] ? "checked" : ""}><span>${x}</span></label><input type="time" aria-label="${x} starts" value="${(p.hours[i] || on)[0]}"><input type="time" aria-label="${x} ends" value="${(p.hours[i] || on)[1]}"></div>`).join("")}</details><button type="button" class="danger rmm">Remove</button></fieldset>`; };
  $("#main").innerHTML = `<div class="page"><div class="phead"><h1>Settings</h1></div><form class="set">
  <section class="sheet"><h2>Business</h2><div class="fields"><label><span>Name</span><input id="s-name" required maxlength="80" value="${esc(s.name)}"></label><label><span>Address</span><input id="s-address" maxlength="200" value="${esc(s.address)}"></label><label><span>Appointments at the same time, when no staff are listed</span><input id="s-cap" type="number" min="1" max="50" required value="${s.capacity}"></label><label class="check" style="align-self:end;min-height:40px"><input id="s-on" type="checkbox" ${s.assistant_on ? "checked" : ""}><span>Assistant answers new messages</span></label></div></section>
  <section class="sheet"><h2>Services and prices</h2><p class="soft">The assistant only quotes what is written here, in ${esc(s.currency)}.</p><div id="svs">${s.services.map(row).join("")}</div><button type="button" id="add">Add a service</button></section>
  <section class="sheet"><h2>Who does the work</h2><p class="soft">Each person gets their own column in Bookings. The assistant only offers times when someone who does that service is free.</p><div id="men">${s.staff.map(man).join("")}</div><button type="button" id="addm">Add a person</button></section>
  <section class="sheet"><h2>Opening hours</h2><div id="open">${DAYS.map((d, i) => `<div class="day"><label class="check"><input type="checkbox" ${s.hours[i] ? "checked" : ""}><span>${d.slice(0, 3)}</span></label><input type="time" aria-label="${d} opens" value="${s.hours[i]?.[0] || "10:00"}"><input type="time" aria-label="${d} closes" value="${s.hours[i]?.[1] || "22:00"}"></div>`).join("")}</div></section>
  <section class="sheet"><h2>Messages sent by themselves</h2><p class="soft">WhatsApp must approve each template first. Review requests and invitations go out between 10 am and 8 pm.</p><div class="fields"><label class="check"><input id="s-rem" type="checkbox" ${s.reminder_on ? "checked" : ""}><span>Send WhatsApp reminders</span></label><label><span>Hours before the appointment</span><input id="s-hrs" type="number" min="2" max="72" required value="${s.reminder_hours}"></label><label><span>Approved template name</span><input id="s-tpl" required pattern="[a-z0-9_]+" value="${esc(s.reminder_template)}"></label><label><span>Hours before an appointment when customers can no longer change it themselves</span><input id="s-not" type="number" min="0" max="72" required value="${s.notice_hours}"></label>
    <label class="check"><input id="s-rev" type="checkbox" ${s.review_on ? "checked" : ""}><span>Ask for a Google review 2 hours after a visit</span></label><label><span>Google review link</span><input id="s-link" type="url" maxlength="300" placeholder="https://g.page/r/..." value="${esc(s.review_link)}"></label><label><span>Review template name</span><input id="s-rtp" required pattern="[a-z0-9_]+" value="${esc(s.review_template)}"></label>
    <label class="check"><input id="s-cb" type="checkbox" ${s.comeback_on ? "checked" : ""}><span>Invite customers back, only those who agreed to offers</span></label><label><span>Days since the last visit</span><input id="s-cbd" type="number" min="14" max="365" required value="${s.comeback_days}"></label><label><span>Invitation template name</span><input id="s-cbt" required pattern="[a-z0-9_]+" value="${esc(s.comeback_template)}"></label></div></section>
  <section class="sheet"><h2>Saved replies and ads</h2><div class="fields"><label><span>Saved replies, one on each line</span><textarea id="s-quick" rows="4" dir="auto">${esc(s.quick.join("\n"))}</textarea></label><label><span>Conversion name in Google Ads</span><input id="s-cnv" required maxlength="100" value="${esc(s.conversion_name)}"></label></div></section>
  <div class="save"><button class="main">Save settings</button>${S.me.demo ? '<button type="button" class="link danger" id="reset">Reset demo data</button>' : ""}</div></form>
  <section class="sheet" style="margin-top:22px"><h2>Days off and closed days</h2>${off.map(o => `<div class="line"><span><b>${o.staff_id ? esc(o.name) + " is off" : "Salon closed"}</b><span class="soft small">${day(o.first)}${o.last !== o.first ? " to " + day(o.last) : ""}${o.note ? ", " + esc(o.note) : ""}</span></span><button class="danger" data-off="${o.id}">Remove</button></div>`).join("") || '<p class="soft">None planned.</p>'}
  <form id="nof" class="fields" style="margin-top:18px"><label><span>Who</span><select name="who"><option value="">Whole salon</option>${s.staff.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select></label><label><span>Reason</span><input name="note" maxlength="100" placeholder="Eid holiday"></label><label><span>First day</span><input name="a" type="date" required></label><label><span>Last day</span><input name="b" type="date" required></label><button>Add days off</button></form></section>
  <section class="sheet" style="margin-top:22px"><h2>Connections</h2>${[["whatsapp", "WhatsApp", "Webhook address: " + cn.webhook], ["telegram", "Phone alerts by Telegram", "Rings when a customer is waiting for a person"], ["ai", "AI model", cn.ai ? "Reads free wording. Built-in rules take over if it fails" : "Built-in rules are reading the messages"]].map(([k, t, x]) => `<div class="line"><span><b>${t}</b><span class="soft small">${esc(x)}</span></span>${cn[k] ? `<button data-test="${k}">Test</button>` : '<span class="soft">Not connected</span>'}</div>`).join("")}</section>
  ${S.me.demo ? "" : `<section class="sheet" style="margin-top:22px"><h2>People</h2>${us.map(u => `<div class="line"><span><b>${esc(u.name)}</b><span class="soft small">${esc(u.email)}</span></span><span>${u.role === "owner" ? "Owner" : "Staff"}</span>${u.id === S.me.id ? "" : `<button class="danger" data-rmu="${u.id}">Remove</button>`}</div>`).join("")}
  <form id="nu" class="fields" style="margin-top:18px"><label><span>Name</span><input name="nm" required maxlength="60"></label><label><span>Email</span><input name="em" type="email" required></label><label><span>First password, at least 10 characters</span><input name="pw" type="password" minlength="10" required autocomplete="new-password"></label><label><span>Can do</span><select name="rl"><option value="staff">Staff: chats and bookings</option><option value="owner">Owner: everything</option></select></label><button>Add person</button></form></section>`}</div>`;
  let dirty = false; const saved = () => { if (dirty) throw Error("Save your settings first, so your changes are not lost"); };
  $("form.set").addEventListener("input", () => dirty = true); $("form.set").addEventListener("click", e => { if (e.target.matches("#add,#addm,.rm,.rmm")) dirty = true; });
  $("#addm").onclick = () => { $("#men").insertAdjacentHTML("beforeend", man({ name: "", name_ar: "", services: [], hours: s.hours })); $("#men .man:last-child input").focus(); };
  $("#men").onclick = e => { if (e.target.matches(".rmm")) e.target.closest(".man").remove(); };
  $("#nof").a.onchange = e => { const b = $("#nof").b; if (!b.value || b.value < e.target.value) b.value = e.target.value; };
  $("#nof").onsubmit = act(async e => { e.preventDefault(); saved(); const f = e.target, q = await api("timeoff", "POST", { staff_id: +f.who.value || null, first: f.a.value, last: f.b.value, note: f.note.value }); toast(q.booked ? `Saved. ${q.booked} appointment${q.booked === 1 ? " is" : "s are"} already booked then: move or cancel ${q.booked === 1 ? "it" : "them"} in Bookings.` : "Days off saved"); await settings(); });
  $$("[data-off]").forEach(b => b.onclick = act(async () => { saved(); await api("timeoff/" + b.dataset.off, "DELETE"); await settings(); }));
  $$("[data-test]").forEach(b => b.onclick = act(async () => { b.disabled = true; try { toast((await api(`connections/${b.dataset.test}/test`, "POST")).text); } finally { b.disabled = false; } }));
  $$("[data-rmu]").forEach(b => b.onclick = act(async () => { saved(); if (!await ask("Remove this person? They are logged out at once.", "Remove")) return; await api("users/" + b.dataset.rmu, "DELETE"); await settings(); }));
  if ($("#nu")) $("#nu").onsubmit = act(async e => { e.preventDefault(); saved(); const f = e.target; await api("users", "POST", { name: f.nm.value, email: f.em.value, password: f.pw.value, role: f.rl.value }); toast("Person added"); await settings(); });
  $("#add").onclick = () => { $("#svs").insertAdjacentHTML("beforeend", row({})); $("#svs .sv:last-child input").focus(); };
  $("#svs").onclick = e => { if (e.target.matches(".rm")) e.target.closest(".sv").remove(); };
  $("form.set").onsubmit = act(async e => {
    e.preventDefault();
    await api("settings", "PUT", { name: $("#s-name").value, address: $("#s-address").value, capacity: +$("#s-cap").value, assistant_on: $("#s-on").checked, reminder_on: $("#s-rem").checked, reminder_hours: +$("#s-hrs").value, reminder_template: $("#s-tpl").value, conversion_name: $("#s-cnv").value, notice_hours: +$("#s-not").value, review_on: $("#s-rev").checked, review_link: $("#s-link").value.trim(), review_template: $("#s-rtp").value, comeback_on: $("#s-cb").checked, comeback_days: +$("#s-cbd").value, comeback_template: $("#s-cbt").value, quick: $("#s-quick").value.split("\n").filter(x => x.trim()),
      staff: $$(".man").map(m => {
        const v = $$("[name=sv]", m), on = v.filter(x => x.checked).map(x => +x.value); if (v.length && !on.length) throw Error("Choose at least one service for " + ($("[name=name]", m).value || "each person"));
        return { id: +m.dataset.id || null, name: $("[name=name]", m).value, name_ar: $("[name=name_ar]", m).value, services: on.length === v.length ? [] : on, hours: week($$(".day", m)) };
      }),
      services: $$(".sv").map(r => ({ id: +r.dataset.id || null, ...Object.fromEntries($$("input", r).map(i => [i.name, i.type === "number" ? +i.value : i.value])) })),
      hours: week($$("#open .day")) });
    toast("Settings saved"); await tick(); await settings();
  });
  if ($("#reset")) $("#reset").onclick = act(async () => { if (!await ask("Replace everything with the demo data? Your changes will be lost.", "Reset demo data")) return; await api("reset", "POST"); S.chat = S.tryChat = S.trace = S.day = null; await tick(); await settings(); toast("Demo data reset"); });
}

async function tick() {
  S.data = await api("chats");
  $("#biz").textContent = S.data.business; $("#onoff").textContent = S.data.assistant_on ? "Assistant is on" : "Assistant is off";
  const n = S.data.chats.filter(c => c.status === "needs").length;
  document.title = (n ? `(${n}) ` : "") + "Istiqbal";
  paint($("#nav"), Object.entries(PAGES).filter(([k]) => allowed(k)).map(([k, [t, i]]) => `<a href="#${k}" data-nav ${page() === k ? 'aria-current="page"' : ""}><svg viewBox="0 0 24 24" aria-hidden="true">${i}</svg>${t}${k === "chats" && n ? `<span class="count" title="Waiting for you">${n}</span>` : ""}</a>`).join(""));
  if (page() === "chats" && $(".rows")) { list(); if (S.chat) await openChat(S.chat); }
  if (page() === "try" && $(".phone")) await tryRefresh();
}
const show = act(async () => { await tick(); await { chats, overview, bookings, customers, ads: adsPage, try: tryIt, setup: settings }[page()](); });
document.addEventListener("click", e => {
  if (e.target.closest('[data-nav][href="#customers"]')) { S.person = null; if (page() === "customers") act(customers)(); }
  const p = e.target.closest("[data-person]"); if (p) { S.person = +p.dataset.person; if (page() === "customers") act(customers)(); else location.hash = "customers"; }
  const b = e.target.closest("[data-chat]"); if (b) { S.chat = +b.dataset.chat; S.filter = "all"; S.q = ""; location.hash = "chats"; } });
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
