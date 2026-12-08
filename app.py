import csv
import hashlib
import hmac
import io
import json
import os
import re
import smtplib
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from string import Template
from threading import Thread

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

DB_PATH = os.getenv("DB_PATH", "leads.db")
PLACES_KEY = os.getenv("GOOGLE_PLACES_API_KEY", "")
SECRET = os.getenv("APP_SECRET", "change-me")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
FROM_EMAIL = os.getenv("FROM_EMAIL", SMTP_USER)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
FIELDS = ("name", "phone", "website", "address", "email", "category")

jobs = {"search": "idle", "enrich": "idle", "send": "idle"}

app = FastAPI(title="Lead Finder & Mailer")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS contacts (
            id INTEGER PRIMARY KEY,
            name TEXT, phone TEXT, website TEXT, address TEXT,
            email TEXT, category TEXT,
            status TEXT DEFAULT 'new',
            unsubscribed INTEGER DEFAULT 0,
            UNIQUE(name, address))"""
    )
    return conn


def save(rows):
    with db() as conn:
        cur = conn.executemany(
            "INSERT OR IGNORE INTO contacts (name, phone, website, address, email, category) VALUES (?,?,?,?,?,?)",
            [tuple(r.get(f) or None for f in FIELDS) for r in rows],
        )
        return cur.rowcount


def extract_emails(html, website=""):
    found = []
    for e in EMAIL_RE.findall(html):
        e = e.lower().strip(".")
        if not e.endswith(IMAGE_EXT) and e not in found:
            found.append(e)
    domain = re.sub(r"^https?://(www\.)?", "", website.lower()).split("/")[0]
    found.sort(key=lambda e: not (domain and e.endswith(domain)))
    return found


def render(text, contact):
    values = {k: contact.get(k) or "" for k in FIELDS}
    values["company"] = values["name"]
    return Template(text).safe_substitute(values)


def unsubscribe_token(contact_id):
    return hmac.new(SECRET.encode(), str(contact_id).encode(), hashlib.sha256).hexdigest()[:20]


def places_search(query, location, want):
    results, token = [], None
    while len(results) < want:
        body = {"textQuery": f"{query} in {location}", "pageSize": 20}
        if token:
            body["pageToken"] = token
        req = urllib.request.Request(
            "https://places.googleapis.com/v1/places:searchText",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": PLACES_KEY,
                "X-Goog-FieldMask": "places.displayName,places.formattedAddress,places.nationalPhoneNumber,places.websiteUri,nextPageToken",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
        for p in data.get("places", []):
            results.append({
                "name": p.get("displayName", {}).get("text"),
                "phone": p.get("nationalPhoneNumber"),
                "website": p.get("websiteUri"),
                "address": p.get("formattedAddress"),
                "category": query,
            })
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(2)
    return results[:want]


def fetch_email(contact):
    try:
        req = urllib.request.Request(contact["website"], headers={"User-Agent": "Mozilla/5.0 (compatible; LeadFinder/1.0)"})
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read(500_000).decode("utf-8", "ignore")
        emails = extract_emails(html, contact["website"])
        return contact["id"], emails[0] if emails else None
    except Exception:
        return contact["id"], None


class SearchIn(BaseModel):
    query: str
    locations: list[str]
    limit: int = Field(100, ge=1, le=5000)


class ImportIn(BaseModel):
    csv: str
    category: str = ""


class SendIn(BaseModel):
    subject: str
    body: str
    limit: int = Field(50, ge=1, le=5000)
    delay: float = Field(5, ge=0)
    category: str = ""


@app.get("/", response_class=HTMLResponse)
def index():
    return FileResponse("static/index.html")


@app.post("/search")
def search(data: SearchIn):
    if not PLACES_KEY:
        raise HTTPException(400, "GOOGLE_PLACES_API_KEY not set")
    if jobs["search"] == "running":
        raise HTTPException(409, "Search already running")

    def run():
        jobs["search"] = "running"
        added = 0
        try:
            for loc in [l.strip() for l in data.locations if l.strip()]:
                if added >= data.limit:
                    break
                added += save(places_search(data.query, loc, data.limit - added))
            jobs["search"] = f"done: {added} new contacts"
        except Exception as e:
            jobs["search"] = f"error: {e}"

    Thread(target=run, daemon=True).start()
    return {"started": True}


@app.post("/import")
def import_csv(data: ImportIn):
    rows = []
    for r in csv.DictReader(io.StringIO(data.csv)):
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        r["category"] = r.get("category") or data.category
        rows.append(r)
    return {"added": save(rows)}


@app.post("/enrich")
def enrich():
    if jobs["enrich"] == "running":
        raise HTTPException(409, "Email finder already running")
    with db() as conn:
        todo = [dict(r) for r in conn.execute("SELECT id, website FROM contacts WHERE email IS NULL AND website IS NOT NULL")]

    def run():
        jobs["enrich"] = "running"
        found = 0
        with ThreadPoolExecutor(10) as pool:
            for cid, email in pool.map(fetch_email, todo):
                if email:
                    found += 1
                    with db() as conn:
                        conn.execute("UPDATE contacts SET email=? WHERE id=?", (email, cid))
        jobs["enrich"] = f"done: {found}/{len(todo)} emails found"

    Thread(target=run, daemon=True).start()
    return {"checking": len(todo)}


@app.get("/contacts")
def contacts(category: str = ""):
    with db() as conn:
        sql = "SELECT * FROM contacts" + (" WHERE category=?" if category else "") + " ORDER BY id DESC"
        return [dict(r) for r in conn.execute(sql, (category,) if category else ())]


@app.delete("/contacts")
def clear_contacts():
    with db() as conn:
        conn.execute("DELETE FROM contacts")
    return {"cleared": True}


@app.get("/status")
def status():
    with db() as conn:
        counts = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) n FROM contacts GROUP BY status")}
        with_email = conn.execute("SELECT COUNT(*) FROM contacts WHERE email IS NOT NULL").fetchone()[0]
    return {"jobs": jobs, "counts": counts, "with_email": with_email}


@app.post("/send")
def send(data: SendIn):
    if not (SMTP_USER and SMTP_PASS):
        raise HTTPException(400, "SMTP_USER / SMTP_PASS not set")
    if jobs["send"] == "running":
        raise HTTPException(409, "Sending already running")
    with db() as conn:
        sql = "SELECT * FROM contacts WHERE email IS NOT NULL AND unsubscribed=0 AND status!='sent'"
        args = ()
        if data.category:
            sql += " AND category=?"
            args = (data.category,)
        targets = [dict(r) for r in conn.execute(sql + " LIMIT ?", (*args, data.limit))]

    def run():
        jobs["send"] = "running"
        sent = 0
        try:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
                smtp.starttls()
                smtp.login(SMTP_USER, SMTP_PASS)
                for c in targets:
                    link = f"{BASE_URL}/unsubscribe?id={c['id']}&token={unsubscribe_token(c['id'])}"
                    msg = EmailMessage()
                    msg["From"] = FROM_EMAIL
                    msg["To"] = c["email"]
                    msg["Subject"] = render(data.subject, c)
                    msg["List-Unsubscribe"] = f"<{link}>"
                    msg.set_content(render(data.body, c) + f"\n\n--\nUnsubscribe: {link}")
                    try:
                        smtp.send_message(msg)
                        result = "sent"
                        sent += 1
                    except Exception:
                        result = "failed"
                    with db() as conn:
                        conn.execute("UPDATE contacts SET status=? WHERE id=?", (result, c["id"]))
                    jobs["send"] = f"running: {sent}/{len(targets)}"
                    time.sleep(data.delay)
            jobs["send"] = f"done: {sent}/{len(targets)} sent"
        except Exception as e:
            jobs["send"] = f"error: {e}"

    Thread(target=run, daemon=True).start()
    return {"queued": len(targets)}


@app.get("/unsubscribe", response_class=HTMLResponse)
def unsubscribe(id: int, token: str):
    if not hmac.compare_digest(token, unsubscribe_token(id)):
        raise HTTPException(400, "Invalid link")
    with db() as conn:
        conn.execute("UPDATE contacts SET unsubscribed=1 WHERE id=?", (id,))
    return "<p>You have been unsubscribed.</p>"
