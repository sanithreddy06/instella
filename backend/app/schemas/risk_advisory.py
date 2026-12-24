"""Contracts for the read-only academic advisory and its synthetic research artifact."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResearchRiskModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Literal[1]
    model_version: str = Field(min_length=1, max_length=100)
    dataset_version: Literal["kamppro-synthetic-risk-v1"]
    domain: Literal["synthetic_only"]
    features: list[str]
    medians: list[float]
    means: list[float]
    scales: list[float]
    coefficients: list[float]
    intercept: float
    threshold: float = Field(gt=0, lt=1)


class RiskContribution(BaseModel):
    feature: str
    value: float | None
    imputed: bool
    log_odds_contribution: float
    direction: Literal["increases", "decreases", "neutral"]


class AdvisoryRuleSignal(BaseModel):
    code: str
    indicator: str
    severity: str
    observed: str
    threshold: float
    operator: str


class AdvisoryAction(BaseModel):
    workflow: Literal["attendance_recovery", "academic_improvement", "mentor_follow_up", "mentor_review"]
    reason: str
    read_endpoint: str | None = None


class StudentRiskAdvisory(BaseModel):
    student_id: int
    source: Literal["rules", "synthetic_research_model"]
    category: Literal["review_suggested", "below_review_threshold", "no_rule_match", "insufficient_data"]
    probability: float | None = None
    model_version: str | None = None
    probability_threshold: float | None = None
    baseline_log_odds: float | None = None
    contributions: list[RiskContribution] = Field(default_factory=list)
    rule_matches: list[AdvisoryRuleSignal] = Field(default_factory=list)
    recommendations: list[AdvisoryAction] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    fallback_reason: Literal["research_disabled", "outside_synthetic_scope", "incomplete_data", "model_unavailable"] | None = None
