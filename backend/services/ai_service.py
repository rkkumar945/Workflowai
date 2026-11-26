"""AI reply generation + AI lead extraction, with a rule-based mock fallback.

If ANTHROPIC_API_KEY is empty, or the API call fails for any reason, the mock engine
answers from the business profile + FAQs so the app always works.
"""
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

import httpx

from ..config import get_settings
from .kb_service import best_faqs

log = logging.getLogger("workflowai.ai")
API_URL = "https://api.anthropic.com/v1/messages"


def ai_enabled() -> bool:
    return bool(get_settings().anthropic_api_key)


def _call_claude(system: str, user: str, max_tokens: int = 400) -> str:
    s = get_settings()
    resp = httpx.post(
        API_URL,
        headers={
            "x-api-key": s.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": s.ai_model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        },
        timeout=s.ai_timeout,
    )
    resp.raise_for_status()
    blocks = resp.json().get("content", [])
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
    if not text:
        raise ValueError("Empty response from AI provider")
    return text


def build_system_prompt(business: Dict, faqs: List[Dict]) -> str:
    faq_text = "\n".join(f"Q: {f['question']}\nA: {f['answer']}" for f in faqs[:40]) or "(none)"
    return f"""You are the customer-enquiry assistant for "{business['name']}", a {business.get('business_type') or 'small business'}.
Tone: {business.get('tone') or 'friendly and professional'}.

BUSINESS PROFILE
Description: {business.get('description', '')}
Services: {business.get('services', '')}
Phone: {business.get('phone', '')} | Email: {business.get('email', '')}
Address: {business.get('address', '')}
Working hours: {business.get('working_hours', '')}

KNOWLEDGE BASE (FAQs)
{faq_text}

RULES
1. Answer ONLY from the profile and knowledge base above. Never invent prices, dates, offers or policies.
2. If the answer is not available, say the team will get back to the customer shortly.
3. If the customer wants to buy/enrol/book and has not given a phone number or email, politely ask for it.
4. Reply in the same language the customer used (English, Hindi or Hinglish). Keep it under 120 words.
5. Output only the reply text, with no preamble and no markdown."""


# ---------------------------------------------------------------- reply generation
INTENTS = [
    ({"timing", "timings", "hours", "open", "close", "closed", "time", "schedule"}, "working_hours",
     "Our working hours are {v}."),
    ({"address", "location", "located", "where", "directions", "map"}, "address",
     "You can find us at {v}."),
    ({"services", "offer", "offers", "provide", "courses", "products"}, "services",
     "We offer: {v}."),
]
CONTACT_WORDS = {"phone", "number", "call", "contact", "email", "whatsapp"}


def mock_reply(message: str, info: Dict, business: Dict, faqs: List[Dict]) -> str:
    name = info.get("name") or ""
    parts = [f"Hello{' ' + name if name else ''}! Thank you for contacting {business['name']}."]

    matches = best_faqs(message, faqs)
    answered = False
    if matches:
        top_score = matches[0][0]
        parts.append(matches[0][1]["answer"])
        answered = True
        if len(matches) > 1 and matches[1][0] >= max(2, top_score):
            parts.append(matches[1][1]["answer"])

    words = set(re.findall(r"[a-z]+", message.lower()))
    if not answered:
        for keys, field, template in INTENTS:
            if words & keys and business.get(field):
                parts.append(template.format(v=business[field]))
                answered = True
                break
    if not answered and words & CONTACT_WORDS and not info.get("contact") and business.get("phone"):
        parts.append(f"You can reach us on {business['phone']}"
                     + (f" or {business['email']}." if business.get("email") else "."))
        answered = True
    if not answered:
        parts.append("We have received your message and our team will get back to you shortly.")
        if business.get("services"):
            parts.append(f"In the meantime, here is what we offer: {business['services']}.")

    if info.get("is_lead"):
        if info.get("contact"):
            line = f"We have noted your requirement and our team will contact you on {info['contact']}."
            if info.get("urgency") == "high":
                line += " As this looks urgent, we will prioritise your request."
            parts.append(line)
        else:
            parts.append("Could you please share your phone number or email so our team can reach you?")
    return " ".join(parts)


def generate_reply(message: str, info: Dict, business: Dict, faqs: List[Dict]) -> Tuple[str, str]:
    """Return (reply_text, mode) where mode is 'ai' or 'mock'."""
    if ai_enabled():
        try:
            user = f"Customer message: {message}"
            if info.get("name"):
                user = f"Customer name: {info['name']}\n{user}"
            return _call_claude(build_system_prompt(business, faqs), user, 400), "ai"
        except Exception as exc:  # network, auth, rate limit, bad payload...
            log.warning("AI reply failed (%s); falling back to mock mode.", exc)
    return mock_reply(message, info, business, faqs), "mock"


# ---------------------------------------------------------------- lead extraction (AI)
EXTRACT_SYSTEM = (
    "You extract sales-lead details from a customer message. Return ONLY a JSON object with keys: "
    '"name" (string), "contact" (phone or email, string), "requirement" (short summary, string), '
    '"urgency" ("low", "medium" or "high"), "is_lead" (boolean: true if the customer shows buying '
    "or enrolment intent or shares contact details). Use an empty string when unknown. No extra text."
)


def llm_extract_lead(message: str) -> Optional[Dict]:
    raw = _call_claude(EXTRACT_SYSTEM, message, 300)
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise ValueError("No JSON object in AI extraction output")
    data = json.loads(match.group(0))
    return data if isinstance(data, dict) else None