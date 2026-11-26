"""SQLite persistence: schema, connection helper and first-run demo data."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS business_profile (
    id             INTEGER PRIMARY KEY CHECK (id = 1),
    name           TEXT NOT NULL,
    business_type  TEXT NOT NULL DEFAULT '',
    description    TEXT NOT NULL DEFAULT '',
    phone          TEXT NOT NULL DEFAULT '',
    email          TEXT NOT NULL DEFAULT '',
    address        TEXT NOT NULL DEFAULT '',
    working_hours  TEXT NOT NULL DEFAULT '',
    services       TEXT NOT NULL DEFAULT '',
    tone           TEXT NOT NULL DEFAULT 'friendly and professional',
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS faqs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    question    TEXT NOT NULL,
    answer      TEXT NOT NULL,
    keywords    TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL DEFAULT '',
    contact        TEXT NOT NULL DEFAULT '',
    requirement    TEXT NOT NULL DEFAULT '',
    urgency        TEXT NOT NULL DEFAULT 'low'
                   CHECK (urgency IN ('low','medium','high')),
    status         TEXT NOT NULL DEFAULT 'new'
                   CHECK (status IN ('new','contacted','qualified','won','lost')),
    notes          TEXT NOT NULL DEFAULT '',
    source_channel TEXT NOT NULL DEFAULT 'web',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS enquiries (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    channel        TEXT NOT NULL DEFAULT 'web',
    customer_name  TEXT NOT NULL DEFAULT '',
    message        TEXT NOT NULL,
    ai_response    TEXT NOT NULL DEFAULT '',
    ai_mode        TEXT NOT NULL DEFAULT 'mock',
    lead_id        INTEGER REFERENCES leads(id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reminders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id     INTEGER REFERENCES leads(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    notes       TEXT NOT NULL DEFAULT '',
    due_at      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending','done','dismissed')),
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_leads_status     ON leads(status);
CREATE INDEX IF NOT EXISTS idx_reminders_status ON reminders(status, due_at);
"""

SEED_FAQS = [
    ("What are your class timings?",
     "Our centre is open Monday to Saturday, 8:00 AM to 8:00 PM. Batches run in morning (8-11 AM) and evening (4-8 PM) slots.",
     "timing,timings,hours,schedule,batch,slot,open,time"),
    ("What are the fees for courses?",
     "Fees start at Rs. 1,500 per month for school classes (6-10) and Rs. 3,500 per month for JEE/NEET foundation batches. Sibling and early-payment discounts are available.",
     "fee,fees,price,cost,charges,discount"),
    ("Do you offer a free demo class?",
     "Yes! We offer a free demo class for every new batch. Share your name and phone number and we will book a slot for you.",
     "demo,trial,free,sample"),
    ("Where is the centre located?",
     "We are located at 12, Shastri Nagar, Meerut, Uttar Pradesh (near the Central Market).",
     "address,location,where,located,directions,map,reach"),
    ("How do I get admission?",
     "Admission is simple: fill the enquiry form, attend a free demo class, and complete registration with a photo ID and the previous marksheet. Seats are limited per batch.",
     "admission,enrol,enroll,register,registration,join,apply,seat"),
    ("Which courses do you offer?",
     "We offer Class 6-10 all subjects, Class 11-12 PCM/PCB, JEE/NEET foundation, Spoken English and Basic Computer courses.",
     "course,courses,subjects,offer,jee,neet,english,computer,classes"),
    ("How can I pay the fees?",
     "We accept UPI, debit/credit cards, net banking and cash at the front desk. Monthly and quarterly plans are available.",
     "pay,payment,upi,card,cash,installment,emi"),
]


def now_iso() -> str:
    """Current UTC time as ISO-8601 (fixed format, so string comparison == time comparison)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn():
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create tables and, on a fresh database, insert a demo business profile + FAQs."""
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM business_profile").fetchone()[0] == 0:
            now = now_iso()
            conn.execute(
                """INSERT INTO business_profile
                   (id, name, business_type, description, phone, email, address,
                    working_hours, services, tone, updated_at)
                   VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    "Bright Future Coaching Centre",
                    "Coaching Centre",
                    "Trusted coaching centre in Meerut for school students and competitive-exam "
                    "aspirants, with experienced faculty and small batches.",
                    "+91 98765 00000",
                    "info@brightfuture.example",
                    "12, Shastri Nagar, Meerut, Uttar Pradesh",
                    "Mon-Sat, 8:00 AM - 8:00 PM",
                    "Class 6-10 tuition, Class 11-12 PCM/PCB, JEE/NEET foundation, Spoken English, Basic Computer course",
                    "friendly and professional",
                    now,
                ),
            )
            for q, a, k in SEED_FAQS:
                conn.execute(
                    "INSERT INTO faqs (question, answer, keywords, created_at) VALUES (?,?,?,?)",
                    (q, a, k, now),
                )