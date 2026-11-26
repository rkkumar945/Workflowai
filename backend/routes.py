"""REST API (all routes under /api)."""
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from .config import get_settings
from .database import get_conn, now_iso
from .schemas import (BusinessIn, EnquiryIn, FAQIn, LeadIn, LeadStatus, LeadUpdate,
                      ReminderIn, ReminderUpdate, Urgency)
from .services.ai_service import ai_enabled
from .services.workflow_service import create_followup_reminders, normalize_dt, process_enquiry

router = APIRouter(prefix="/api")

STATUSES = ["new", "contacted", "qualified", "won", "lost"]
URGENCIES = ["low", "medium", "high"]


def _not_found(what: str):
    return HTTPException(status_code=404, detail=f"{what} not found")


def _fetch_lead(conn, lead_id: int):
    row = conn.execute(
        "SELECT leads.*, (SELECT COUNT(*) FROM reminders r WHERE r.lead_id = leads.id "
        "AND r.status='pending') AS pending_reminders FROM leads WHERE id=?", (lead_id,)).fetchone()
    if not row:
        raise _not_found("Lead")
    return dict(row)


def _fetch_reminder(conn, reminder_id: int):
    row = conn.execute(
        "SELECT r.*, l.name AS lead_name, l.contact AS lead_contact, "
        "(r.status='pending' AND r.due_at < ?) AS is_overdue "
        "FROM reminders r LEFT JOIN leads l ON l.id = r.lead_id WHERE r.id=?",
        (now_iso(), reminder_id)).fetchone()
    if not row:
        raise _not_found("Reminder")
    d = dict(row)
    d["is_overdue"] = bool(d["is_overdue"])
    return d


# ------------------------------------------------------------------ health
@router.get("/health")
def health():
    s = get_settings()
    return {"status": "ok", "ai_mode": "ai" if ai_enabled() else "mock", "model": s.ai_model}


# ------------------------------------------------------------------ business profile
@router.get("/business")
def get_business():
    with get_conn() as c:
        return dict(c.execute("SELECT * FROM business_profile WHERE id=1").fetchone())


@router.put("/business")
def update_business(data: BusinessIn):
    with get_conn() as c:
        c.execute(
            "UPDATE business_profile SET name=?, business_type=?, description=?, phone=?, email=?, "
            "address=?, working_hours=?, services=?, tone=?, updated_at=? WHERE id=1",
            (data.name.strip(), data.business_type, data.description, data.phone, data.email,
             data.address, data.working_hours, data.services, data.tone or "friendly and professional",
             now_iso()))
        return dict(c.execute("SELECT * FROM business_profile WHERE id=1").fetchone())


# ------------------------------------------------------------------ FAQs
@router.get("/faqs")
def list_faqs():
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM faqs ORDER BY id")]


@router.post("/faqs", status_code=201)
def create_faq(data: FAQIn):
    with get_conn() as c:
        cur = c.execute("INSERT INTO faqs (question, answer, keywords, created_at) VALUES (?,?,?,?)",
                        (data.question.strip(), data.answer.strip(), data.keywords.strip(), now_iso()))
        return dict(c.execute("SELECT * FROM faqs WHERE id=?", (cur.lastrowid,)).fetchone())


@router.put("/faqs/{faq_id}")
def update_faq(faq_id: int, data: FAQIn):
    with get_conn() as c:
        cur = c.execute("UPDATE faqs SET question=?, answer=?, keywords=? WHERE id=?",
                        (data.question.strip(), data.answer.strip(), data.keywords.strip(), faq_id))
        if cur.rowcount == 0:
            raise _not_found("FAQ")
        return dict(c.execute("SELECT * FROM faqs WHERE id=?", (faq_id,)).fetchone())


@router.delete("/faqs/{faq_id}", status_code=204)
def delete_faq(faq_id: int):
    with get_conn() as c:
        if c.execute("DELETE FROM faqs WHERE id=?", (faq_id,)).rowcount == 0:
            raise _not_found("FAQ")


# ------------------------------------------------------------------ enquiries
@router.post("/enquiries", status_code=201)
def create_enquiry(payload: EnquiryIn):
    return process_enquiry(payload)


@router.get("/enquiries")
def list_enquiries(limit: int = Query(50, ge=1, le=200)):
    with get_conn() as c:
        rows = c.execute(
            "SELECT e.*, l.name AS lead_name FROM enquiries e LEFT JOIN leads l ON l.id = e.lead_id "
            "ORDER BY e.id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


# ------------------------------------------------------------------ leads
@router.get("/leads")
def list_leads(status: Optional[LeadStatus] = None, urgency: Optional[Urgency] = None,
               q: Optional[str] = None):
    sql = ("SELECT leads.*, (SELECT COUNT(*) FROM reminders r WHERE r.lead_id = leads.id "
           "AND r.status='pending') AS pending_reminders FROM leads WHERE 1=1")
    params = []
    if status:
        sql += " AND status=?"
        params.append(status)
    if urgency:
        sql += " AND urgency=?"
        params.append(urgency)
    if q and q.strip():
        like = f"%{q.strip()}%"
        sql += " AND (name LIKE ? OR contact LIKE ? OR requirement LIKE ? OR notes LIKE ?)"
        params += [like, like, like, like]
    sql += " ORDER BY id DESC"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]


@router.post("/leads", status_code=201)
def create_lead(data: LeadIn):
    now = now_iso()
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO leads (name, contact, requirement, urgency, status, notes, source_channel, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?, 'manual', ?, ?)",
            (data.name.strip(), data.contact.strip(), data.requirement.strip(), data.urgency,
             data.status, data.notes, now, now))
        if data.status not in ("won", "lost"):
            create_followup_reminders(c, cur.lastrowid)
        return _fetch_lead(c, cur.lastrowid)


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int):
    with get_conn() as c:
        return _fetch_lead(c, lead_id)


@router.patch("/leads/{lead_id}")
def update_lead(lead_id: int, data: LeadUpdate):
    fields = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    with get_conn() as c:
        if not c.execute("SELECT 1 FROM leads WHERE id=?", (lead_id,)).fetchone():
            raise _not_found("Lead")
        sets = ", ".join(f"{k}=?" for k in fields)  # keys come from the validated model, not the client
        c.execute(f"UPDATE leads SET {sets}, updated_at=? WHERE id=?",
                  (*fields.values(), now_iso(), lead_id))
        if fields.get("status") in ("won", "lost"):  # workflow: closed leads need no more follow-ups
            c.execute("UPDATE reminders SET status='dismissed' WHERE lead_id=? AND status='pending'",
                      (lead_id,))
        return _fetch_lead(c, lead_id)


@router.delete("/leads/{lead_id}", status_code=204)
def delete_lead(lead_id: int):
    with get_conn() as c:
        if c.execute("DELETE FROM leads WHERE id=?", (lead_id,)).rowcount == 0:
            raise _not_found("Lead")


# ------------------------------------------------------------------ reminders
@router.get("/reminders")
def list_reminders(status: Optional[str] = None, lead_id: Optional[int] = None):
    now = now_iso()
    sql = ("SELECT r.*, l.name AS lead_name, l.contact AS lead_contact, "
           "(r.status='pending' AND r.due_at < ?) AS is_overdue "
           "FROM reminders r LEFT JOIN leads l ON l.id = r.lead_id WHERE 1=1")
    params = [now]
    if status == "overdue":
        sql += " AND r.status='pending' AND r.due_at < ?"
        params.append(now)
    elif status in ("pending", "done", "dismissed"):
        sql += " AND r.status=?"
        params.append(status)
    elif status:
        raise HTTPException(status_code=422, detail="status must be pending, overdue, done or dismissed")
    if lead_id is not None:
        sql += " AND r.lead_id=?"
        params.append(lead_id)
    sql += " ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.due_at ASC"
    with get_conn() as c:
        out = []
        for row in c.execute(sql, params):
            d = dict(row)
            d["is_overdue"] = bool(d["is_overdue"])
            out.append(d)
        return out


@router.post("/reminders", status_code=201)
def create_reminder(data: ReminderIn):
    try:
        due = normalize_dt(data.due_at)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    with get_conn() as c:
        if data.lead_id is not None and not c.execute(
                "SELECT 1 FROM leads WHERE id=?", (data.lead_id,)).fetchone():
            raise _not_found("Lead")
        cur = c.execute(
            "INSERT INTO reminders (lead_id, title, notes, due_at, status, created_at) "
            "VALUES (?,?,?,?, 'pending', ?)",
            (data.lead_id, data.title.strip(), data.notes, due, now_iso()))
        return _fetch_reminder(c, cur.lastrowid)


@router.patch("/reminders/{reminder_id}")
def update_reminder(reminder_id: int, data: ReminderUpdate):
    fields = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    if "due_at" in fields:
        try:
            fields["due_at"] = normalize_dt(fields["due_at"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
    with get_conn() as c:
        sets = ", ".join(f"{k}=?" for k in fields)
        cur = c.execute(f"UPDATE reminders SET {sets} WHERE id=?", (*fields.values(), reminder_id))
        if cur.rowcount == 0:
            raise _not_found("Reminder")
        return _fetch_reminder(c, reminder_id)


@router.delete("/reminders/{reminder_id}", status_code=204)
def delete_reminder(reminder_id: int):
    with get_conn() as c:
        if c.execute("DELETE FROM reminders WHERE id=?", (reminder_id,)).rowcount == 0:
            raise _not_found("Reminder")


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard():
    now = now_iso()
    today = now[:10]
    with get_conn() as c:
        def one(sql, params=()):
            return c.execute(sql, params).fetchone()[0]

        total_leads = one("SELECT COUNT(*) FROM leads")
        by_status = {s: 0 for s in STATUSES}
        for r in c.execute("SELECT status, COUNT(*) AS n FROM leads GROUP BY status"):
            by_status[r["status"]] = r["n"]
        by_urgency = {u: 0 for u in URGENCIES}
        for r in c.execute("SELECT urgency, COUNT(*) AS n FROM leads GROUP BY urgency"):
            by_urgency[r["urgency"]] = r["n"]

        days = [(datetime.now(timezone.utc) - timedelta(days=i)).strftime("%Y-%m-%d")
                for i in range(6, -1, -1)]
        counts = {r["d"]: r["n"] for r in c.execute(
            "SELECT substr(created_at,1,10) AS d, COUNT(*) AS n FROM enquiries "
            "WHERE substr(created_at,1,10) >= ? GROUP BY d", (days[0],))}

        upcoming = [dict(r) for r in c.execute(
            "SELECT r.id, r.title, r.due_at, l.name AS lead_name, (r.due_at < ?) AS is_overdue "
            "FROM reminders r LEFT JOIN leads l ON l.id = r.lead_id "
            "WHERE r.status='pending' ORDER BY r.due_at ASC LIMIT 6", (now,))]
        recent = [dict(r) for r in c.execute(
            "SELECT e.id, e.message, e.ai_mode, e.created_at, l.name AS lead_name "
            "FROM enquiries e LEFT JOIN leads l ON l.id = e.lead_id ORDER BY e.id DESC LIMIT 5")]

        return {
            "total_leads": total_leads,
            "new_today": one("SELECT COUNT(*) FROM leads WHERE created_at >= ?", (today,)),
            "by_status": by_status,
            "by_urgency": by_urgency,
            "total_enquiries": one("SELECT COUNT(*) FROM enquiries"),
            "ai_enquiries": one("SELECT COUNT(*) FROM enquiries WHERE ai_mode='ai'"),
            "pending_reminders": one("SELECT COUNT(*) FROM reminders WHERE status='pending'"),
            "overdue_reminders": one(
                "SELECT COUNT(*) FROM reminders WHERE status='pending' AND due_at < ?", (now,)),
            "done_reminders": one("SELECT COUNT(*) FROM reminders WHERE status='done'"),
            "conversion_rate": round(by_status["won"] / total_leads * 100, 1) if total_leads else 0,
            "enquiries_7d": [{"date": d, "count": counts.get(d, 0)} for d in days],
            "upcoming_reminders": [{**u, "is_overdue": bool(u["is_overdue"])} for u in upcoming],
            "recent_enquiries": recent,
        }