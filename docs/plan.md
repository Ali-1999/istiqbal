# Plan
Spec: docs/design.md. Built inline, test-first for rules.
1. `db.py` schema; a trigger enforces capacity, so no code path can double book.
2. `brain.py` text -> Understanding (rules, or an LLM that returns fields only).
3. `service.py` `receive(phone, text)`, takeover, booking flow. All replies are templates filled from Settings.
4. `main.py` API + `static/` dashboard. 5. `seed.py` fictional sample data made by running real conversations.
Review focus: unknown treatment after a known one, slot taken while the name is being asked,
takeover while the AI is thinking, closed days and past times, HTML typed by a customer.
