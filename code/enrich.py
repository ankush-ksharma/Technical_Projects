# Derive severity_hint and urgency from what the front desk typed.
# Thresholds:
#   customers affected: under 10 = low, 10 to 99 = medium, 100 or more = high
#   money involved (payment, charged, refund, checkout, card) = one level higher
#   minutes since first report: under 15 = new, 15 to 60 = ongoing, over 60 = prolonged
import re

item = _items[0]["json"]


def estimate_users(value):
    s = str(value or "").lower().replace(",", "")
    number = re.search(r"\d+", s)
    if number:
        return int(number.group())
    words = [
        (r"\b(everyone|all customers|nobody|no one|thousands)\b", 1000),
        (r"\bhundreds\b", 200),
        (r"\b(dozens|lots|many)\b", 50),
        (r"\b(a few|handful|couple|some|several)\b", 5),
        (r"\b(one|single)\b", 1),
    ]
    for pattern, estimate in words:
        if re.search(pattern, s):
            return estimate
    return 10  # unknown, treat as medium rather than ignore it


users = estimate_users(item.get("users_affected"))
levels = ["low", "medium", "high"]
level = 2 if users >= 100 else 1 if users >= 10 else 0

text = f"{item.get('error_summary', '')} {item.get('specific_error', '')}".lower()
money_involved = bool(re.search(r"payment|\bpay\b|charged|refund|checkout|\bcard\b", text))
if money_involved:
    level = min(level + 1, 2)

minutes = float(item.get("minutes_since_start") or 0)
urgency = "prolonged" if minutes > 60 else "ongoing" if minutes >= 15 else "new"

return [{"json": {
    **item,
    "users_estimate": users,
    "money_involved": money_involved,
    "severity_hint": levels[level],
    "urgency": urgency,
}}]
