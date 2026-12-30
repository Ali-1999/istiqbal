"use strict";
const $ = s => document.querySelector(s);
const f = (id, label, type = "text", more = "") => `<label><span>${label}</span><input id="${id}" type="${type}" required ${more}></label>`;
(async () => {
  const s = await (await fetch("/api/start")).json();
  if (s.demo) return location.replace("/");
  const zones = ["Asia/Dubai", "Asia/Riyadh", "Asia/Qatar", "Asia/Kuwait", "Asia/Bahrain", "Asia/Muscat", "Europe/London", "Asia/Karachi"];
  const pick = (id, label, list) => `<label><span>${label}</span><select id="${id}">${list.map(x => `<option>${x}</option>`).join("")}</select></label>`;
  $("h1").textContent = s.setup ? "Set up your salon" : "Log in";
  $("#intro").textContent = s.setup ? "This makes the owner account. The setup code is in your .env file or the server log." : "";
  $(".main").textContent = s.setup ? "Create owner account" : "Log in";
  $("#fields").innerHTML = s.setup
    ? f("code", "Setup code", "text", 'autocomplete="off"') + f("business", "Business name") + f("name", "Your name", "text", 'autocomplete="name"') + f("email", "Email", "email", 'autocomplete="username"') + f("password", "Password, at least 10 characters", "password", 'minlength="10" autocomplete="new-password"')
      + f("country_code", "Country code for phone numbers", "text", 'value="971" inputmode="numeric" pattern="[1-9][0-9]{0,3}"') + pick("timezone", "Time zone", zones) + pick("currency", "Currency", s.currencies)
    : f("email", "Email", "email", 'autocomplete="username"') + f("password", "Password", "password", 'autocomplete="current-password"');
  $("#f").hidden = false; $("#fields input").focus();
  $("#f").onsubmit = async e => {
    e.preventDefault(); $("#err").textContent = ""; $(".main").disabled = true;
    const body = Object.fromEntries([...document.querySelectorAll("#fields input,#fields select")].map(i => [i.id, i.value]));
    try {
      const r = await fetch(s.setup ? "/api/setup" : "/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (r.ok) return location.replace("/");
      const d = (await r.json()).detail; $("#err").textContent = Array.isArray(d) ? d.map(x => x.loc.at(-1) + ": " + x.msg).join(". ") : d;
    } catch { $("#err").textContent = "The server did not answer. Try again."; }
    $(".main").disabled = false;
  };
})();
