# Guardrail: mask personal or secret details before anything is sent to the LLM.
# Order matters: emails first, then card numbers, then tokens, then phone numbers.
import re

RULES = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]", 0),
    ("card number", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "[CARD NUMBER]", 0),
    ("token", re.compile(r"\b(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{20,}\b"), "[SECRET]", 0),
    # phone or any other long number: only masked with 8+ digits, so "500 users" or "error 502" stay
    ("phone", re.compile(r"\+?\d[\d\s().-]{6,}\d"), "[PHONE]", 8),
]

item = _items[0]["json"]
found = []


def redact(text):
    text = str(text or "")
    for name, pattern, mask, min_digits in RULES:
        def replace(match, name=name, mask=mask, min_digits=min_digits):
            if min_digits and sum(c.isdigit() for c in match.group()) < min_digits:
                return match.group()
            if name not in found:
                found.append(name)
            return mask
        text = pattern.sub(replace, text)
    return text


return [{"json": {
    **item,
    "error_summary": redact(item.get("error_summary")),
    "specific_error": redact(item.get("specific_error")),
    "redacted": found,
}}]
