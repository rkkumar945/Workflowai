"""Run with:  pytest   (uses a temporary SQLite DB and always runs in mock-AI mode)."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402
from backend.services.lead_extractor import rule_based_extract  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_is_mock_mode(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ai_mode"] == "mock"


def test_seeded_business_and_faqs(client):
    assert client.get("/api/business").json()["name"]
    assert len(client.get("/api/faqs").json()) >= 5


def test_rule_extraction_name_phone_urgency():
    info = rule_based_extract(
        "Hi, my name is Ankit Sharma. I want admission in the JEE batch. Call me urgently on +91 98765 43210.")
    assert info["name"] == "Ankit Sharma"
    assert info["contact"] == "9876543210"
    assert info["urgency"] == "high"
    assert info["is_lead"] is True


def test_faq_question_is_not_a_lead():
    info = rule_based_extract("What are your timings and fees for the Class 10 maths coaching?")
    assert info["is_lead"] is False


def test_enquiry_creates_lead_and_reminder(client):
    r = client.post("/api/enquiries", json={
        "message": "Hi, my name is Rahul Verma. I want admission in the NEET batch. "
                   "Please call me today on 9123456780."})
    assert r.status_code == 201
    body = r.json()
    assert body["ai_mode"] == "mock" and "Rahul" in body["reply"]
    assert body["lead"]["urgency"] == "high" and body["lead"]["contact"] == "9123456780"
    assert len(body["reminders"]) == 1


def test_repeat_contact_merges_into_same_lead(client):
    msg = {"message": "Rahul again. Also need the fee details, my number is 9123456780."}
    r = client.post("/api/enquiries", json=msg).json()
    assert r["lead_created"] is False
    leads = client.get("/api/leads", params={"q": "9123456780"}).json()
    assert len(leads) == 1


def test_missing_contact_creates_collect_contact_task(client):
    r = client.post("/api/enquiries", json={"message": "I am Meena and I want to join the spoken English course."}).json()
    titles = [m["title"] for m in r["reminders"]]
    assert any(t.startswith("Collect contact details") for t in titles)
    assert "phone number or email" in r["reply"]


def test_faq_only_enquiry_has_no_lead(client):
    r = client.post("/api/enquiries", json={"message": "What are your timings and fees?"}).json()
    assert r["lead"] is None and "8:00 AM" in r["reply"]


def test_closing_lead_dismisses_pending_reminders(client):
    lead = client.get("/api/leads", params={"q": "9123456780"}).json()[0]
    assert lead["pending_reminders"] >= 1
    updated = client.patch(f"/api/leads/{lead['id']}", json={"status": "won"}).json()
    assert updated["status"] == "won" and updated["pending_reminders"] == 0


def test_reminder_crud_and_overdue(client):
    r = client.post("/api/reminders", json={"title": "Old task", "due_at": "2020-01-01T10:00:00Z"})
    assert r.status_code == 201 and r.json()["is_overdue"] is True
    rid = r.json()["id"]
    assert any(x["id"] == rid for x in client.get("/api/reminders", params={"status": "overdue"}).json())
    assert client.patch(f"/api/reminders/{rid}", json={"status": "done"}).json()["status"] == "done"
    assert client.delete(f"/api/reminders/{rid}").status_code == 204


def test_validation_errors(client):
    assert client.post("/api/reminders", json={"title": "x", "due_at": "not-a-date-at-all"}).status_code == 422
    assert client.get("/api/leads", params={"status": "bogus"}).status_code == 422
    assert client.patch("/api/leads/99999", json={"status": "won"}).status_code == 404


def test_dashboard_metrics(client):
    d = client.get("/api/dashboard").json()
    assert d["total_leads"] >= 2 and d["total_enquiries"] >= 4
    assert len(d["enquiries_7d"]) == 7 and "won" in d["by_status"]
    assert d["conversion_rate"] > 0