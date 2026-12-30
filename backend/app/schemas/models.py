from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field, computed_field, model_validator


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


# ---------- Enums ----------
class SubmissionType(str, Enum):
    NEW_VENDOR = "new_vendor"
    CHANGE_REQUEST = "change_request"


class DocumentType(str, Enum):
    PAN = "pan"
    GST = "gst"
    UDYAM = "udyam"
    BANK_PROOF = "bank_proof"
    INCORPORATION_CERTIFICATE = "incorporation_certificate"
    OTHER = "other"


class TextSource(str, Enum):
    PDF_TEXT = "pdf_text"
    VISION = "vision"


class Extractor(str, Enum):
    GEMINI = "gemini"
    MOCK = "mock"


class EnterpriseCategory(str, Enum):
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"


class BusinessActivity(str, Enum):
    MANUFACTURING = "manufacturing"
    SERVICES = "services"
    TRADING = "trading"


class EvidenceState(str, Enum):
    VERIFIED = "verified"
    CONSISTENT = "consistent"
    CONFLICTING = "conflicting"
    UNPROVEN = "unproven"


class VerificationSource(str, Enum):
    NONE = "none"
    MOCK = "mock"
    AUTHORITATIVE = "authoritative"


class OnboardingStatus(str, Enum):
    APPROVED = "approved"
    PENDING = "pending"
    REJECTED = "rejected"


class PaymentControl(str, Enum):
    NORMAL = "normal"
    PAYMENT_HOLD = "payment_hold"


class ProcessingStage(str, Enum):
    RECEIVED = "received"
    DOCUMENTS_EXTRACTED = "documents_extracted"
    AI_EXTRACTION = "ai_extraction"
    IDENTITY_RESOLUTION = "identity_resolution"
    CROSS_VALIDATION = "cross_validation"
    RISK_CHECKS = "risk_checks"
    DECISION = "decision"
    COMMUNICATION = "communication"


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


# ---------- Input ----------
class VendorSubmission(BaseModel):
    application_id: str = Field(default_factory=new_id)
    submission_type: SubmissionType = SubmissionType.NEW_VENDOR
    existing_vendor_id: str | None = None
    vendor_name: str = Field(min_length=2)
    contact_email: str
    submitted_at: datetime = Field(default_factory=now)

    @model_validator(mode="after")
    def check_vendor_id(self):
        is_change = self.submission_type == SubmissionType.CHANGE_REQUEST
        if is_change and not self.existing_vendor_id:
            raise ValueError("change_request needs existing_vendor_id")
        if not is_change and self.existing_vendor_id:
            raise ValueError("new_vendor cannot have existing_vendor_id")
        return self


class DocumentMeta(BaseModel):
    document_id: str = Field(default_factory=new_id)
    application_id: str
    filename: str
    sha256: str


# ---------- Extraction: what a document says ----------
class ExtractedInfo(BaseModel):
    document_id: str
    document_type: DocumentType

    text_source: TextSource
    extractor: Extractor
    model_name: str | None = None
    from_cache: bool = False
    confidence: float | None = Field(default=None, ge=0, le=1)

    legal_name: str | None = None
    trade_name: str | None = None
    pan: str | None = None
    gstin: str | None = None
    udyam_number: str | None = None
    bank_account: str | None = None
    ifsc: str | None = None
    account_holder: str | None = None

    enterprise_category: EnterpriseCategory | None = None
    business_activities: list[BusinessActivity] = Field(default_factory=list)


# ---------- Assessment: what we can support ----------
class Evidence(BaseModel):
    evidence_id: str = Field(default_factory=new_id)
    claim: str
    state: EvidenceState
    document_ids: list[str] = Field(default_factory=list)
    verification_source: VerificationSource = VerificationSource.NONE
    reason: str

    @model_validator(mode="after")
    def check_support(self):
        if (self.state == EvidenceState.VERIFIED
                and self.verification_source == VerificationSource.NONE):
            raise ValueError("verified needs a verification source")
        if (self.state == EvidenceState.CONSISTENT
                and len(set(self.document_ids)) < 2):
            raise ValueError("consistent needs two or more documents")
        if (self.state == EvidenceState.CONFLICTING
                and not self.document_ids):
            raise ValueError("conflicting needs a document reference")
        return self

    @computed_field
    @property
    def display_label(self) -> str:
        if self.verification_source == VerificationSource.MOCK:
            return f"{self.state.value} (simulated)"
        return self.state.value


class EvidenceAssessment(BaseModel):
    application_id: str
    items: list[Evidence] = Field(default_factory=list)


# ---------- Decision: what we do ----------
class Decision(BaseModel):
    application_id: str
    status: OnboardingStatus
    payment_control: PaymentControl
    needs_human_review: bool = False
    reasons: list[str] = Field(default_factory=list, min_length=1)
    missing_items: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    decided_at: datetime = Field(default_factory=now)

    @model_validator(mode="after")
    def check_approval(self):
        if self.status == OnboardingStatus.APPROVED and self.missing_items:
            raise ValueError("cannot approve with missing items")
        return self


# ---------- Live view and audit trail ----------
class AuditEvent(BaseModel):
    application_id: str
    stage: ProcessingStage
    status: StageStatus
    detail: str = ""
    timestamp: datetime = Field(default_factory=now)