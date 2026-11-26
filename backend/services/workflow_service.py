"""Business workflow: enquiry -> lead (create/merge) -> follow-up reminders."""
from datetime import datetime, timedelta, timezone
from typing import Dict, Tuple

from ..database import get_conn, now_iso
from ..schemas import EnquiryIn
from .ai_service import generate_reply
from .lead_extractor import extract_lead

URGENCY_DELAY = {"high": timedelta(hours=1), "medium": timedelta(hours=24), "low": timedelta(hours=72)}
RANK = {"low": 0, "medium": 1, "high": 2}


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def normalize_dt(value: str) -> str:
    """Parse an ISO-8601 string (naive = UTC) and return the canonical UTC format used in the DB."""
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid date/time. Use ISO 8601, e.g. 2026-12-01T10:30:00Z") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return iso(dt)


def _display(lead) -> str:
    return lead["name"] or lead["contact"] or f"lead #{lead['id']}"


def add_reminder(conn, lead_id, title: str, notes: str, due_iso: str) -> int:
    cur = conn.execute(
        "INSERT INTO reminders (lead_id, title, notes, due_at, status, created_at) "
        "VALUES (?,?,?,?, 'pending', ?)",
        (lead_id, title, notes, due_iso, now_iso()),
    )
    return cur.lastrowid


def create_followup_reminders(conn, lead_id: int) -> list:
    """Priority-based follow-up (1h / 24h / 72h) + a 'collect contact' task if no contact exists."""
    lead = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
    now = datetime.now(timezone.utc)
    who = _display(lead)
    ids = [add_reminder(
        conn, lead_id,
        f"Follow up with {who} ({lead['urgency']} priority)",
        lead["requirement"],
        iso(now + URGENCY_DELAY[lead["urgency"]]),
    )]
    if not lead["contact"]:
        ids.append(add_reminder(
            conn, lead_id, f"Collect contact details for {who}",
            "No phone/email was captured from the enquiry.", iso(now + timedelta(hours=2)),
        ))
    return ids


def upsert_lead(conn, info: Dict, channel: str) -> Tuple[int, bool]:
    """Merge into an open lead with the same contact, otherwise create. Returns (lead_id, created)."""
    now = now_iso()
    existing = None
    if info["contact"]:
        existing = conn.execute(
            "SELECT * FROM leads WHERE contact=? AND status NOT IN ('won','lost') "
            "ORDER BY id DESC LIMIT 1", (info["contact"],)).fetchone()
    if existing:
        req = existing["requirement"]
        if info["requirement"] and info["requirement"] not in req:
            req = f"{req} | {info['requirement']}" if req else info["requirement"]
        urgency = max(existing["urgency"], info["urgency"], key=RANK.get)
        conn.execute(
            "UPDATE leads SET name=?, requirement=?, urgency=?, updated_at=? WHERE id=?",
            (existing["name"] or info["name"], req[:1000], urgency, now, existing["id"]),
        )
        return existing["id"], False
    cur = conn.execute(
        "INSERT INTO leads (name, contact, requirement, urgency, status, notes, source_channel, "
        "created_at, updated_at) VALUES (?,?,?,?, 'new', '', ?, ?, ?)",
        (info["name"], info["contact"], info["requirement"], info["urgency"], channel, now, now),
    )
    return cur.lastrowid, True


def process_enquiry(payload: EnquiryIn) -> Dict:
    # 1) read context (short transaction, so the DB is not locked during slow AI calls)
    with get_conn() as conn:
        business = dict(conn.execute("SELECT * FROM business_profile WHERE id=1").fetchone())
        faqs = [dict(r) for r in conn.execute("SELECT * FROM faqs ORDER BY id")]

    # 2) AI work: lead extraction + reply
    info = extract_lead(payload.message, payload.customer_name)
    reply, mode = generate_reply(payload.message, info, business, faqs)

    # 3) persist enquiry, lead and reminders atomically
    with get_conn() as conn:
        lead_id, created, reminder_ids = None, False, []
        if info["is_lead"]:
            lead_id, created = upsert_lead(conn, info, payload.channel)
            if created:
                reminder_ids = create_followup_reminders(conn, lead_id)
            else:
                pending = conn.execute(
                    "SELECT COUNT(*) FROM reminders WHERE lead_id=? AND status='pending'",
                    (lead_id,)).fetchone()[0]
                if not pending:
                    reminder_ids = create_followup_reminders(conn, lead_id)

        cur = conn.execute(
            "INSERT INTO enquiries (channel, customer_name, message, ai_response, ai_mode, lead_id, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (payload.channel, info["name"], payload.message, reply, mode, lead_id, now_iso()),
        )
        enquiry = dict(conn.execute("SELECT * FROM enquiries WHERE id=?", (cur.lastrowid,)).fetchone())
        lead = None
        if lead_id:
            lead = dict(conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone())
        reminders = []
        if reminder_ids:
            marks = ",".join("?" * len(reminder_ids))
            reminders = [dict(r) for r in conn.execute(
                f"SELECT * FROM reminders WHERE id IN ({marks}) ORDER BY due_at", reminder_ids)]

    return {
        "enquiry": enquiry,
        "reply": reply,
        "ai_mode": mode,
        "extracted": info,
        "lead": lead,
        "lead_created": created,
        "reminders": reminders,
    }