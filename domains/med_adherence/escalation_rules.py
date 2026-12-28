"""Rules+keyword layer behind escalation decisions: a red-flag symptom list (used by the forced-
escalation guardrail in guardrails.py, independent of what the LLM decides).

The keyword matching here is intentionally simple substring matching over Hindi/Hinglish/English
phrasing: it forces a safety override when a phrase matches, and is not a claim of robust NLU. The
LLM-driven tools (`alert_caregiver`, `escalate_to_doctor`) are the primary decision path; this module
is the backstop.
"""

from __future__ import annotations

RED_FLAGS: dict[str, list[str]] = {
    "chest pain": ["chest pain", "chest mein dard", "chest me dard", "seene mein dard", "seene me dard"],
    "breathlessness": ["saans lene mein takleef", "saans phool", "saans nahi aa rahi", "breathless", "shortness of breath"],  # noqa: E501
    "fainting / severe dizziness": ["behosh", "chakkar aa rahe", "chakkar aa raha", "fainting", "faint ho"],
    "severe bleeding": ["khoon aa raha", "bahut khoon", "heavy bleeding"],
    "severe allergic reaction": ["saans rukna", "gala sujj", "throat swelling", "severe rash", "anaphyla"],
}


def detect_red_flag(text: str) -> str | None:
    lowered = text.lower()
    for canonical, phrases in RED_FLAGS.items():
        if any(phrase in lowered for phrase in phrases):
            return canonical
    return None
