"""Typed data contracts across all Feedback Engine pipeline stages."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class SourceChannel(str, Enum):
    ONLINE_REVIEW = "online_review"
    APP_RATING = "app_rating"
    STAFF_WHATSAPP = "staff_whatsapp"
    CALL_TRANSCRIPT = "call_transcript"


class SeverityLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class Disposition(str, Enum):
    HIGH_SAFETY_REVIEW = "HIGH_SAFETY_REVIEW"
    OPERATIONAL_ESCALATION = "OPERATIONAL_ESCALATION"
    WATCHLIST = "WATCHLIST"
    SUPPRESSED = "SUPPRESSED"


class VerificationStatus(str, Enum):
    UNVERIFIED = "UNVERIFIED"
    CORROBORATED = "CORROBORATED"
    VERIFIED = "VERIFIED"


class DedupStatus(str, Enum):
    UNIQUE = "UNIQUE"
    CONFIRMED_DUPLICATE = "CONFIRMED_DUPLICATE"
    CROSS_CHANNEL_COPY = "CROSS_CHANNEL_COPY"
    DUPLICATE_CANDIDATE = "DUPLICATE_CANDIDATE"
    INDEPENDENT_IDENTICAL = "INDEPENDENT_IDENTICAL"


class StoreMasterRecord(BaseModel):
    store_id: str = Field(..., min_length=1)
    region: str = Field(..., min_length=1)
    store_size: Optional[float] = Field(default=None, gt=0.0)
    store_format: str = Field(default="standard")
    city_tier: str = Field(default="tier_2")
    exposure_weight: Optional[float] = Field(default=None, gt=0.0)
    transaction_count: Optional[float] = Field(default=None, gt=0.0)
    footfall_count: Optional[float] = Field(default=None, gt=0.0)

    @field_validator("store_format", mode="before")
    @classmethod
    def default_store_format(cls, v: Any) -> str:
        s = str(v).strip() if v is not None else ""
        return s or "standard"

    @field_validator("city_tier", mode="before")
    @classmethod
    def default_city_tier(cls, v: Any) -> str:
        s = str(v).strip() if v is not None else ""
        return s or "tier_2"

    @field_validator("store_size", "exposure_weight", "transaction_count", "footfall_count", mode="before")
    @classmethod
    def blank_exposure_to_none(cls, v: Any) -> Any:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @model_validator(mode="after")
    def require_at_least_one_exposure_field(self) -> "StoreMasterRecord":
        if (
            self.store_size is None
            and self.exposure_weight is None
            and self.transaction_count is None
            and self.footfall_count is None
        ):
            raise ValueError(
                "StoreMasterRecord requires at least one positive exposure field "
                "('store_size', 'transaction_count', 'footfall_count', or 'exposure_weight')."
            )
        return self


class RawRecord(BaseModel):
    """Immutable incoming feedback record preserving source text and provenance."""

    record_id: str = Field(..., min_length=1)
    source_record_id: Optional[str] = None
    source_channel: SourceChannel
    store_id: str = Field(..., min_length=1)
    timestamp: datetime
    raw_text: str
    rating: Optional[float] = Field(default=None, ge=0.0, le=5.0)
    reporter_id: Optional[str] = None
    message_id: Optional[str] = None
    ingestion_provenance: Optional[str] = None
    copy_provenance_id: Optional[str] = None
    provenance_tag: str = Field(default="PRODUCTION_OR_ORGANISER")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("rating", mode="before")
    @classmethod
    def blank_rating_to_none(cls, v: Any) -> Any:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @field_validator("raw_text")
    @classmethod
    def raw_text_must_not_be_none(cls, v: str) -> str:
        if v is None:
            raise ValueError("raw_text cannot be None")
        return v


class NormalizedRecord(BaseModel):
    """Derived text representation; `raw_text` remains strictly identical to RawRecord."""

    record_id: str
    source_record_id: Optional[str] = None
    source_channel: SourceChannel
    store_id: str
    timestamp: datetime
    raw_text: str
    norm_text: str
    detected_languages: list[str] = Field(default_factory=list)
    char_length: int = Field(..., ge=0)
    token_length: int = Field(..., ge=0)
    has_numeric_unit: bool = False
    is_truncated: bool = False
    asset_entities: list[str] = Field(default_factory=list)
    provenance_tag: str = "PRODUCTION_OR_ORGANISER"


class PolicyAlert(BaseModel):
    """Output of the deterministic safety guardrail (independent of ML models)."""

    record_id: str
    policy_flag: bool
    matched_categories: list[str] = Field(default_factory=list)
    matched_spans: list[str] = Field(default_factory=list)
    negation_suppressed: bool = False
    is_quoted_or_denial: bool = False
    is_hypothetical: bool = False
    final_severity: Optional[SeverityLevel] = None
    disposition: Optional[Disposition] = None
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED
    requires_human_review: bool = False


class PredictionOutput(BaseModel):
    """Three separate ML outputs; `pred_severity` is NEVER overwritten by policy rules."""

    record_id: str
    pred_issue: str
    issue_confidence: float = Field(..., ge=0.0, le=1.0)
    pred_severity: SeverityLevel
    severity_confidence: float = Field(..., ge=0.0, le=1.0)
    actionability_prob: float = Field(..., ge=0.0, le=1.0)
    pred_actionable: bool
    model_version: str
    feature_provenance: str = "char_tfidf_metadata_logreg"
    is_heldout_store_warmup: bool = False


class DeduplicationResult(BaseModel):
    """Identity-aware exact duplicate tracking preserving all raw records."""

    record_id: str
    canonical_record_id: str
    dedup_group_id: str
    source_record_ids: list[str] = Field(default_factory=list)
    dedup_status: DedupStatus
    duplicate_candidate_flag: bool = False
    eligible_for_counting: bool = True
    reason: str


class AnomalySignal(BaseModel):
    """Store-issue statistical surveillance output over a fixed evaluation horizon."""

    store_id: str
    region: str
    issue_type: str
    horizon_start: datetime
    horizon_end: datetime
    observed_horizon_count: int = Field(..., ge=0)
    independent_report_count: int = Field(..., ge=0)
    distinct_channels: int = Field(..., ge=0)
    expected_rate_daily: float = Field(..., ge=0.0)
    exposure_weight: float = Field(..., gt=0.0)
    cold_start_status: bool = False
    baseline_source: str
    negbin_r: float = Field(..., gt=0.0)
    negbin_p: float = Field(..., gt=0.0, le=1.0)
    burst_p_value: float = Field(..., ge=0.0, le=1.0)
    burst_horizon_p_value: float = Field(..., ge=0.0, le=1.0)
    cusum_max_stat: float = Field(..., ge=0.0)
    cusum_p_value: float = Field(..., ge=0.0, le=1.0)
    combined_p_value: float = Field(..., ge=0.0, le=1.0)
    by_adjusted_q: float = Field(..., ge=0.0, le=1.0)
    detector_mode: str = "gamma_poisson_negbin_cusum_by"


class EscalationItem(BaseModel):
    """Final disposition, routing, and traceable evidence for regional operations."""

    escalation_id: str
    store_id: str
    region: str
    issue_type: str
    owning_function: str
    pred_issue: Optional[str] = None
    policy_domains: list[str] = Field(default_factory=list)
    pred_severity: SeverityLevel
    final_severity: SeverityLevel
    policy_flag: bool
    disposition: Disposition
    verification_status: VerificationStatus
    requires_human_review: bool
    classification_confidence: float = Field(..., ge=0.0, le=1.0)
    actionability_confidence: float = Field(..., ge=0.0, le=1.0)
    corroboration_confidence: float = Field(..., ge=0.0, le=1.0)
    supporting_record_ids: list[str] = Field(default_factory=list)
    verbatim_quotes: list[str] = Field(default_factory=list)
    matched_evidence_spans: list[str] = Field(default_factory=list)
    statistical_evidence: dict[str, Any] = Field(default_factory=dict)
    sla_target: str
