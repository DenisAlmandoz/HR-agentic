import re
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedPolicyRule:
    rule_type: str
    subject: str
    value: float
    unit: str
    comparison: str
    period: str
    confidence: float
    source_excerpt: str


_LEAVE_SUBJECTS = {
    "annual": "annual_leave",
    "vacation": "annual_leave",
    "pto": "annual_leave",
    "sick": "sick_leave",
    "parental": "parental_leave",
    "maternity": "maternity_leave",
    "paternity": "paternity_leave",
}

_RULE_PATTERNS = [
    re.compile(
        r"(?P<subject>annual|vacation|pto|sick|parental|maternity|paternity)\s+leave[^\n.!?]{0,80}?"
        r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>days?|weeks?)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>days?|weeks?)\s+(?:of\s+)?(?:[a-z]+\s+){0,3}"
        r"(?P<subject>annual|vacation|pto|sick|parental|maternity|paternity)\s+leave",
        re.IGNORECASE,
    ),
]


def extract_policy_rules(title: str, content: str) -> list[ExtractedPolicyRule]:
    text = f"{title}\n{content}"
    rules: list[ExtractedPolicyRule] = []
    seen: set[tuple[str, str, float, str]] = set()
    for pattern in _RULE_PATTERNS:
        for match in pattern.finditer(text):
            subject_word = match.group("subject").lower()
            subject = _LEAVE_SUBJECTS.get(subject_word)
            if subject is None:
                continue
            value = float(match.group("value"))
            unit = "weeks" if match.group("unit").lower().startswith("week") else "days"
            window = text[max(0, match.start() - 40) : min(len(text), match.end() + 40)].lower()
            # Skip accrual rates like "2.08 days per month".
            if "per month" in window or "accrues" in window or "accrual" in window:
                continue
            key = ("leave_entitlement", subject, value, unit)
            if key in seen:
                continue
            seen.add(key)
            start = max(0, match.start() - 80)
            end = min(len(text), match.end() + 80)
            excerpt = " ".join(text[start:end].split())
            rules.append(
                ExtractedPolicyRule(
                    rule_type="leave_entitlement",
                    subject=subject,
                    value=value,
                    unit=unit,
                    comparison="max",
                    period="year",
                    confidence=0.9,
                    source_excerpt=excerpt[:400],
                )
            )
    return rules
