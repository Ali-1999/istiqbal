# WhatsApp-style salon agent: demo design (approved 2026-12-28)

**Why:** a demo Ali can show agencies and clients; WhatsApp connects later.

**Goals**
- Chats (All / Needs you / AI answering / Closed), take over, customer details
- Try it: act as a customer in English or Arabic, see it in the dashboard at once
- Bookings, Leads, Overview, Settings (services, prices, hours, address)

**Rules**
1. Prices and hours come only from Settings. No answer there: say so.
2. The database confirms slots; a double booking is impossible.
3. Customer asks for a person: chat becomes "Needs you" and the AI stops.
4. A team reply stops the AI until it is switched back on.

**Non-goals in v1:** reminders, review requests, payments, live WhatsApp.
**Anti-goals:** copying AgentDesk's name or look; the AI inventing a price or slot.

**Approaches**
- Picked: FastAPI + SQLite + web dashboard, with a channel layer WhatsApp can plug into.
- Live WhatsApp from day one: needs a Meta account and verified number before anything can be shown.
- n8n flow: fast to wire, weak at takeover state and has no dashboard.

**Builder's calls**
- Works without an API key through a rule-based brain; an API key upgrades the language understanding only. Rules 1-4 live in code either way.
- Sample data is fictional and labelled as demo data.
