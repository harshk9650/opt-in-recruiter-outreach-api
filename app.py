import os, re, smtplib, sqlite3, secrets
from email.message import EmailMessage
from flask import Flask, jsonify, request, g

DB = os.environ.get("DB_PATH", "outreach.db")
DRY_RUN = os.environ.get("DRY_RUN", "1") == "1"
BASE_URL = os.environ.get("BASE_URL", "http://localhost:5000")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

app = Flask(__name__)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def init_db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS contacts(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT NOT NULL UNIQUE,
        company TEXT,
        source TEXT,
        opted_in INTEGER DEFAULT 0,
        unsubscribed INTEGER DEFAULT 0,
        token TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS templates(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        subject TEXT NOT NULL,
        body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS email_log(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        contact_id INTEGER, template_id INTEGER,
        status TEXT, sent_at TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    con.commit(); con.close()


@app.post("/contacts")
def add_contact():
    d = request.get_json(force=True, silent=True) or {}
    name, email = (d.get("name") or "").strip(), (d.get("email") or "").strip().lower()
    if not name or not EMAIL_RE.match(email):
        return jsonify(error="valid name and email required"), 400
    try:
        cur = db().execute(
            "INSERT INTO contacts(name,email,company,source,opted_in,token) VALUES(?,?,?,?,?,?)",
            (name, email, d.get("company"), d.get("source"),
             1 if d.get("opted_in") else 0, secrets.token_urlsafe(16)))
        db().commit()
    except sqlite3.IntegrityError:
        return jsonify(error="contact already exists"), 409
    return jsonify(id=cur.lastrowid), 201


@app.get("/contacts")
def list_contacts():
    rows = db().execute("SELECT id,name,email,company,source,opted_in,unsubscribed FROM contacts").fetchall()
    return jsonify([dict(r) for r in rows])


@app.patch("/contacts/<int:cid>")
def update_contact(cid):
    d = request.get_json(force=True, silent=True) or {}
    allowed = {k: d[k] for k in ("name", "company", "source", "opted_in") if k in d}
    if not allowed:
        return jsonify(error="nothing to update"), 400
    sets = ", ".join(f"{k}=?" for k in allowed)
    db().execute(f"UPDATE contacts SET {sets} WHERE id=?", (*allowed.values(), cid))
    db().commit()
    r = db().execute("SELECT id,name,email,opted_in,unsubscribed FROM contacts WHERE id=?", (cid,)).fetchone()
    return jsonify(dict(r) if r else None)


@app.delete("/contacts/<int:cid>")
def delete_contact(cid):
    db().execute("DELETE FROM contacts WHERE id=?", (cid,))
    db().commit()
    return "", 204


@app.post("/templates")
def add_template():
    d = request.get_json(force=True, silent=True) or {}
    if not all(d.get(k) for k in ("name", "subject", "body")):
        return jsonify(error="name, subject, body required"), 400
    try:
        cur = db().execute("INSERT INTO templates(name,subject,body) VALUES(?,?,?)",
                           (d["name"], d["subject"], d["body"]))
        db().commit()
    except sqlite3.IntegrityError:
        return jsonify(error="template name exists"), 409
    return jsonify(id=cur.lastrowid), 201


@app.get("/templates")
def list_templates():
    return jsonify([dict(r) for r in db().execute("SELECT * FROM templates")])


def render(text, c):
    return (text.replace("{{name}}", c["name"])
                .replace("{{company}}", c["company"] or "your company"))


def deliver(c, subject, body):
    footer = f"\n\n--\nTo stop receiving emails: {BASE_URL}/unsubscribe/{c['token']}"
    if DRY_RUN:
        print(f"[DRY RUN] To: {c['email']}\nSubject: {subject}\n{body}{footer}\n")
        return "dry_run"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = os.environ["SMTP_USER"], c["email"], subject
    msg["List-Unsubscribe"] = f"<{BASE_URL}/unsubscribe/{c['token']}>"
    msg.set_content(body + footer)
    with smtplib.SMTP(os.environ.get("SMTP_HOST", "smtp.gmail.com"),
                      int(os.environ.get("SMTP_PORT", 587))) as s:
        s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(msg)
    return "sent"


@app.post("/send")
def send():
    d = request.get_json(force=True, silent=True) or {}
    t = db().execute("SELECT * FROM templates WHERE id=?", (d.get("template_id"),)).fetchone()
    if not t:
        return jsonify(error="template not found"), 404
    q = "SELECT * FROM contacts WHERE opted_in=1 AND unsubscribed=0"
    ids = d.get("contact_ids")
    params = []
    if ids:
        q += f" AND id IN ({','.join('?' * len(ids))})"
        params = ids
    contacts = db().execute(q, params).fetchall()
    results = []
    for c in contacts:
        status = deliver(c, render(t["subject"], c), render(t["body"], c))
        db().execute("INSERT INTO email_log(contact_id,template_id,status) VALUES(?,?,?)",
                     (c["id"], t["id"], status))
        results.append({"contact_id": c["id"], "status": status})
    db().commit()
    return jsonify(dry_run=DRY_RUN, processed=len(results), results=results)


@app.get("/unsubscribe/<token>")
def unsubscribe(token):
    cur = db().execute("UPDATE contacts SET unsubscribed=1 WHERE token=?", (token,))
    db().commit()
    return ("You have been unsubscribed.", 200) if cur.rowcount else ("Invalid link.", 404)


@app.get("/logs")
def logs():
    return jsonify([dict(r) for r in db().execute("SELECT * FROM email_log ORDER BY id DESC LIMIT 100")])


init_db()
if __name__ == "__main__":
    app.run(debug=True)
