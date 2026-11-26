"""Lead extraction: deterministic regex rules always run; AI output (if available) refines them."""
import logging
import re
from typing import Dict

from .ai_service import ai_enabled, llm_extract_lead

log = logging.getLogger("workflowai.extract")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IN_PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]*)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")
INTL_PHONE_RE = re.compile(r"\+\d[\d\s-]{8,14}\d")

NAME_CHARS = r"[A-Za-z][A-Za-z'-]*"
NAME_PATTERNS = [
    re.compile(rf"\bmy name is\s+({NAME_CHARS}(?:\s+{NAME_CHARS}){{0,2}})", re.I),
    re.compile(rf"\b(?:i am|i'm|im|this is)\s+({NAME_CHARS}(?:\s+{NAME_CHARS}){{0,2}})", re.I),
    re.compile(rf"\bname\s*[:\-]\s*({NAME_CHARS}(?:\s+{NAME_CHARS}){{0,2}})", re.I),
    re.compile(rf"\bmera naam\s+({NAME_CHARS}(?:\s+{NAME_CHARS}){{0,2}})", re.I),
]
NAME_STOP = {
    "and", "from", "looking", "interested", "want", "need", "calling", "here", "in", "at", "a", "an",
    "the", "for", "wanting", "planning", "trying", "writing", "contact", "my", "phone", "number",
    "email", "is", "to", "with", "who", "please", "urgent", "urgently", "asap", "not", "just", "sure",
    "new", "student", "parent", "owner", "manager", "also", "very", "really", "fine", "ok", "okay",
    "happy", "hai", "ko", "ka", "ki", "of", "on", "so", "but", "would", "will", "can", "have",
}

HIGH_RE = re.compile(
    r"\b(urgent|urgently|asap|immediately|right now|emergency|today|tonight|tomorrow|"
    r"as soon as possible|jaldi|abhi|turant)\b", re.I)
MEDIUM_RE = re.compile(
    r"\b(this week|next week|soon|within \d+ days?|few days|weekend|this month|coming days)\b", re.I)
INTENT_RE = re.compile(
    r"\b(want|wants|wanted|need|needs|looking for|interested|admission|enrol|enroll|book|booking|"
    r"quote|quotation|order|buy|purchase|demo|appointment|join|require|required|call me|contact me|"
    r"call back|callback|enquire|inquire|apply)\b", re.I)


def _extract_contact(text: str) -> str:
    phone = ""
    m = IN_PHONE_RE.search(text)
    if m:
        phone = re.sub(r"\D", "", m.group(1))
    else:
        m = INTL_PHONE_RE.search(text)
        if m:
            phone = re.sub(r"[\s-]", "", m.group(0))
    email_m = EMAIL_RE.search(text)
    email = email_m.group(0) if email_m else ""
    return ", ".join(x for x in (phone, email) if x)


def _extract_name(text: str) -> str:
    for pattern in NAME_PATTERNS:
        m = pattern.search(text)
        if not m:
            continue
        kept = []
        for tok in m.group(1).split():
            if tok.lower() in NAME_STOP:
                break
            kept.append(tok)
        if kept:
            return " ".join(t.capitalize() for t in kept)
    return ""


def _extract_urgency(text: str) -> str:
    if HIGH_RE.search(text):
        return "high"
    if MEDIUM_RE.search(text):
        return "medium"
    return "low"


def _extract_requirement(text: str) -> str:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
    for s in sentences:
        if INTENT_RE.search(s):
            return s[:240]
    return text.strip()[:240]


def rule_based_extract(message: str, customer_name: str = "") -> Dict:
    contact = _extract_contact(message)
    has_intent = bool(INTENT_RE.search(message))
    return {
        "name": customer_name.strip() or _extract_name(message),
        "contact": contact,
        "requirement": _extract_requirement(message),
        "urgency": _extract_urgency(message),
        "is_lead": bool(contact) or has_intent,
        "method": "rules",
    }


def _valid_contact(value: str) -> bool:
    return "@" in value or len(re.sub(r"\D", "", value)) >= 7


def extract_lead(message: str, customer_name: str = "") -> Dict:
    """Rules first; if an API key is configured, merge in the AI's structured answer."""
    info = rule_based_extract(message, customer_name)
    if not ai_enabled():
        return info
    try:
        ai = llm_extract_lead(message)
    except Exception as exc:
        log.warning("AI lead extraction failed (%s); using rule-based result.", exc)
        return info
    if not ai:
        return info

    if not customer_name.strip() and str(ai.get("name", "")).strip():
        info["name"] = str(ai["name"]).strip()[:120]
    if not info["contact"] and _valid_contact(str(ai.get("contact", ""))):
        info["contact"] = str(ai["contact"]).strip()[:120]
    if str(ai.get("requirement", "")).strip():
        info["requirement"] = str(ai["requirement"]).strip()[:240]
    if ai.get("urgency") in ("low", "medium", "high"):
        info["urgency"] = ai["urgency"]
    if isinstance(ai.get("is_lead"), bool):
        info["is_lead"] = ai["is_lead"] or bool(info["contact"])
    info["method"] = "ai+rules"
    return info