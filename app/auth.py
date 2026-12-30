"""Accounts, passwords and sessions."""
import hashlib
import secrets
import time

DAYS = 30
COOKIE = "istiqbal"


def hash_password(pw):
    salt = secrets.token_bytes(16)
    return salt.hex() + ":" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_password(pw, stored):
    salt, want = stored.split(":")
    return secrets.compare_digest(hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex(), want)


NOBODY = hash_password(secrets.token_hex(16))   # checked for unknown emails, so timing tells nothing


def too_many(con, email, ip):
    t = int(time.time())
    con.execute("DELETE FROM attempts WHERE at<?", (t - 900,))
    count = lambda k: con.execute("SELECT count(*) FROM attempts WHERE key=?", (k,)).fetchone()[0]
    return count("e:" + email) >= 8 or count("i:" + ip) >= 30


def failed(con, email, ip):
    con.executemany("INSERT INTO attempts VALUES(?,?)", [("e:" + email, int(time.time())), ("i:" + ip, int(time.time()))])


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(con, user_id):
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
    con.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), user_id, int(time.time()) + DAYS * 86400))
    return token


def user_for(con, token):
    row = con.execute("SELECT u.id,u.email,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1",
                      (digest(token or ""), int(time.time()))).fetchone()
    return dict(row) if row else None
