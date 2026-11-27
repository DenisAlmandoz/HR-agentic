from vector_database.ingestion.rule_extraction import extract_policy_rules


def test_extracts_annual_leave_entitlement() -> None:
    rules = extract_policy_rules(
        "Annual Leave Policy",
        "Annual leave accrues at 2.08 days per month and requires 14 days notice. Employees receive 25 days of annual leave per year.",
    )
    assert len(rules) == 1
    rule = rules[0]
    assert rule.rule_type == "leave_entitlement"
    assert rule.subject == "annual_leave"
    assert rule.value == 25.0
    assert rule.unit == "days"


def test_extracts_parental_leave_entitlement() -> None:
    rules = extract_policy_rules(
        "Parental Leave Policy",
        "Eligible employees receive 16 weeks of paid parental leave after birth or adoption.",
    )
    assert len(rules) == 1
    assert rules[0].subject == "parental_leave"
    assert rules[0].unit == "weeks"
