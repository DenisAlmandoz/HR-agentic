from pydantic import BaseModel


class PolicyRuleRead(BaseModel):
    policy_id: str
    policy_title: str
    rule_type: str
    subject: str
    value: float
    unit: str
    comparison: str
    period: str
    confidence: float
    source_excerpt: str


class PolicyRuleResponse(BaseModel):
    rules: list[PolicyRuleRead]
