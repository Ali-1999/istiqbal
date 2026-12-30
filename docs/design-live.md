# Live version (approved 2026-12-30)
Scope: server, login, WhatsApp, alerts, then AI model, reminders, adding bookings by hand, then ads tracking.
Not now: payments, Google Calendar.

Calls made while building
- One install per client, SQLite on a persistent disk, one process. Simple to run and keeps clients' data apart.
- Webhooks are stored before processing; outgoing messages go through a retrying queue. Repeats are ignored by message id.
- WhatsApp can hide a customer's phone number, so customers are matched by phone or by WhatsApp user id.
- Phone alerts use a Telegram bot (free). They carry the customer's name, never the message.
- Reminders use an approved template and respect "stop".
- Ads: links on the client's own landing page pass the click id; ads must not point straight at a redirect.
- Secrets live in `.env`, never in the dashboard.

# Second round (2026-12-30)
Added: staff with their own services and hours, days off and closed days, moving an appointment in chat, telling customers about changes,
customer history, notes and no-shows, review requests, invitations to come back, saved replies.
Calls: two hours before an appointment, changes go to a person (setting). Every visitor is asked for a review, not only happy ones.
Invitations need consent and stop at 20 a day. Old databases upgrade on start.
