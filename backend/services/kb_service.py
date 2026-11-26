"""Tiny keyword-overlap retrieval over the FAQ knowledge base."""
import re
from typing import Dict, List, Set, Tuple

STOP: Set[str] = {
    "the", "and", "for", "are", "you", "your", "yours", "what", "how", "can", "does", "did",
    "have", "has", "with", "this", "that", "from", "about", "please", "hello", "any", "get",
    "will", "would", "could", "should", "was", "were", "who", "when", "which", "there",
    "their", "them", "our", "out", "but", "not", "also", "tell", "know", "want", "need",
}


def tokens(text: str) -> Set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2 and w not in STOP}


def best_faqs(message: str, faqs: List[Dict], limit: int = 3) -> List[Tuple[int, Dict]]:
    """Return [(score, faq)] sorted best-first. Keyword hits weigh double question-word hits."""
    msg = tokens(message)
    scored = []
    for faq in faqs:
        score = len(msg & tokens(faq["question"])) + 2 * len(msg & tokens(faq.get("keywords", "")))
        if score > 0:
            scored.append((score, faq))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    return scored[:limit]