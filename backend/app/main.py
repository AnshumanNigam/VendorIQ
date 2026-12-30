
import hashlib
import json
import mimetypes
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx
from fastapi import (
    BackgroundTasks,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_BYTES,
    N8N_WEBHOOK_URL,
    UPLOAD_DIR,
)
from app.schemas.models import (
    AuditEvent,
    DocumentMeta,
    ProcessingStage,
    StageStatus,
    VendorSubmission,
)


app = FastAPI(title="VendorIQ")

# Persistent application storage
DATA_DIR = Path(__file__).resolve().parents[2] / "data"
APPLICATIONS_FILE = DATA_DIR / "applications.json"

APPLICATIONS: dict[str, dict] = {}

# Callback configuration
PUBLIC_URL = os.getenv("VENDORIQ_PUBLIC_URL", "").rstrip("/")
CALLBACK_TOKEN = os.getenv("VENDORIQ_CALLBACK_TOKEN", "")


def to_jsonable(value):
    """Convert Pydantic models and nested objects into JSON-compatible data."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")

    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}

    if isinstance(value, list):
        return [to_jsonable(item) for item in value]

    return value


def save_applications():
    """Atomically persist all application records."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    serializable = to_jsonable(APPLICATIONS)
    temporary_file = APPLICATIONS_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(serializable, file, indent=2, ensure_ascii=False)

    temporary_file.replace(APPLICATIONS_FILE)


def load_applications():
    """Load previously saved applications when FastAPI starts."""
    global APPLICATIONS

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not APPLICATIONS_FILE.exists():
        APPLICATIONS = {}
        save_applications()
        return

    try:
        with APPLICATIONS_FILE.open("r", encoding="utf-8") as file:
            loaded = json.load(file)

        if not isinstance(loaded, dict):
            raise ValueError("Application data must be a JSON object")

        APPLICATIONS = loaded

    except (json.JSONDecodeError, ValueError) as error:
        raise RuntimeError(
            f"Could not load application data from {APPLICATIONS_FILE}: {error}"
        ) from error


@app.on_event("startup")
def startup_event():
    load_applications()


class ReviewRequest(BaseModel):
    action: Literal["approve", "reject", "request_more_info"]
    comments: str = Field(default="", max_length=1000)


class ReleaseHoldRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    released_by: str = Field(min_length=2, max_length=100)
    reason: str = Field(min_length=10, max_length=1000)
    verification_method: Literal[
        "callback_known_contact",
        "penny_drop_simulated",
        "bank_confirmation_letter",
    ]
    evidence_reference: str = Field(min_length=3, max_length=200)


class WorkflowCallback(BaseModel):
    stage: ProcessingStage
    status: StageStatus
    detail: str = Field(default="", max_length=2000)
    decision: dict | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


def add_event(
    application: dict,
    app_id: str,
    stage: ProcessingStage,
    detail: str,
    status: StageStatus = StageStatus.COMPLETED,
):
    """Append a processing or audit event."""
    application.setdefault("events", []).append(
        AuditEvent(
            application_id=app_id,
            stage=stage,
            status=status,
            detail=detail,
        )
    )


def mark_workflow_failed(app_id: str, detail: str):
    """Record a workflow failure."""
    application = APPLICATIONS.get(app_id)

    if application is None:
        return

    application["processing_status"] = "FAILED"

    add_event(
        application,
        app_id,
        ProcessingStage.DECISION,
        detail,
        StageStatus.FAILED,
    )

    save_applications()


def trigger_n8n_workflow(app_id: str):
    """
    Background task that forwards saved documents to n8n.
    The submission endpoint does not wait for this task to finish.
    """
    application = APPLICATIONS.get(app_id)

    if application is None:
        return

    if not PUBLIC_URL or not CALLBACK_TOKEN:
        mark_workflow_failed(
            app_id,
            "Missing VENDORIQ_PUBLIC_URL or VENDORIQ_CALLBACK_TOKEN configuration.",
        )
        return

    submission = application["submission"]
    folder = UPLOAD_DIR / app_id

    multipart_files = {}

    try:
        for document in application["documents"]:
            filename = document["filename"]
            document_type = document["document_type"]
            extension = Path(filename).suffix.lower()

            file_path = folder / f"{document['document_id']}{extension}"

            if not file_path.exists():
                raise FileNotFoundError(
                    f"Saved document not found: {filename}"
                )

            content_type = (
                document.get("content_type")
                or mimetypes.guess_type(filename)[0]
                or "application/octet-stream"
            )

            multipart_files[document_type] = (
                filename,
                file_path.read_bytes(),
                content_type,
            )

        form_data = {
            "vendor_id": app_id,
            "company_name": submission.vendor_name,
            "contact_email": submission.contact_email,
            "callback_url": (
                f"{PUBLIC_URL}/internal/applications/{app_id}/events"
            ),
        }

        with httpx.Client(timeout=600.0) as client:
            response = client.post(
                N8N_WEBHOOK_URL,
                data=form_data,
                files=multipart_files,
            )
            response.raise_for_status()

    except Exception as error:
        mark_workflow_failed(
            app_id,
            f"Could not trigger n8n workflow: {error}",
        )


@app.post("/applications", status_code=201)
def create_application(
    background_tasks: BackgroundTasks,
    vendor_name: str = Form(...),
    contact_email: str = Form(...),
    submission_type: str = Form("new_vendor"),
    existing_vendor_id: str | None = Form(None),
    application_id: str | None = Form(None),
    pan: UploadFile | None = File(None),
    gst: UploadFile | None = File(None),
    bank: UploadFile | None = File(None),
):
    data = {
        "vendor_name": vendor_name,
        "contact_email": contact_email,
        "submission_type": submission_type,
        "existing_vendor_id": existing_vendor_id or None,
    }

    if application_id:
        try:
            data["application_id"] = str(UUID(application_id))
        except ValueError:
            raise HTTPException(422, "application_id must be a UUID")

    try:
        submission = VendorSubmission(**data)
    except ValidationError as error:
        raise HTTPException(
            422,
            error.errors(
                include_url=False,
                include_context=False,
                include_input=False,
            ),
        )

    app_id = submission.application_id

    if app_id in APPLICATIONS:
        raise HTTPException(409, "application already exists")

    # Validate all uploaded files before saving anything.
    checked = {}

    for doc_type, uploaded_file in {
        "pan": pan,
        "gst": gst,
        "bank": bank,
    }.items():
        if uploaded_file is None:
            continue

        filename = Path(uploaded_file.filename or "").name

        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                415,
                f"unsupported file type: {filename}",
            )

        content = uploaded_file.file.read(MAX_FILE_BYTES + 1)

        if not content or len(content) > MAX_FILE_BYTES:
            raise HTTPException(
                413,
                f"empty or over 5 MB: {filename}",
            )

        checked[doc_type] = (
            filename,
            content,
            uploaded_file.content_type,
        )

    if not checked:
        raise HTTPException(422, "Upload at least one document")

    folder = UPLOAD_DIR / app_id
    folder.mkdir(parents=True, exist_ok=True)

    documents = []

    for doc_type, (filename, content, content_type) in checked.items():
        document = DocumentMeta(
            application_id=app_id,
            filename=filename,
            sha256=hashlib.sha256(content).hexdigest(),
        )

        extension = Path(filename).suffix.lower()
        file_path = folder / f"{document.document_id}{extension}"
        file_path.write_bytes(content)

        document_data = document.model_dump(mode="json")
        document_data["document_type"] = doc_type
        document_data["content_type"] = content_type

        documents.append(document_data)

    # Save the application before starting the workflow.
    APPLICATIONS[app_id] = {
        "submission": submission,
        "documents": documents,
        "events": [],
        "decision": None,
        "processing_status": "PROCESSING",
    }

    add_event(
        APPLICATIONS[app_id],
        app_id,
        ProcessingStage.RECEIVED,
        f"{len(documents)} file(s) received",
    )

    save_applications()

    # Trigger n8n in the background.
    background_tasks.add_task(trigger_n8n_workflow, app_id)

    return {
        "application_id": app_id,
        "documents": documents,
        "processing_status": "PROCESSING",
        "workflow_triggered": True,
    }


@app.post("/internal/applications/{app_id}/events")
def workflow_callback(
    app_id: str,
    callback: WorkflowCallback,
    x_vendoriq_token: str = Header(...),
):
    """Receive authenticated processing updates from n8n."""

    if not CALLBACK_TOKEN or not secrets.compare_digest(
        x_vendoriq_token,
        CALLBACK_TOKEN,
    ):
        raise HTTPException(401, "Invalid callback token")

    application = find(app_id)

    if (
        callback.stage == ProcessingStage.DECISION
        and callback.status == StageStatus.COMPLETED
        and callback.decision is None
    ):
        raise HTTPException(
            422,
            "A completed decision callback must include decision data",
        )

    add_event(
        application,
        app_id,
        callback.stage,
        callback.detail,
        callback.status,
    )

    if callback.status == StageStatus.FAILED:
        application["processing_status"] = "FAILED"

    elif (
        callback.stage == ProcessingStage.DECISION
        and callback.status == StageStatus.COMPLETED
    ):
        application["decision"] = callback.decision
        application["processing_status"] = "COMPLETED"

    save_applications()

    return {
        "application_id": app_id,
        "processing_status": application["processing_status"],
    }


def find(app_id: str) -> dict:
    if app_id not in APPLICATIONS:
        raise HTTPException(404, "application not found")

    return APPLICATIONS[app_id]


def find_decision(application: dict) -> dict:
    decision = application.get("decision")

    if not isinstance(decision, dict):
        raise HTTPException(400, "No decision available for this application")

    return decision


@app.get("/applications")
def get_all_applications():
    return list(APPLICATIONS.values())


@app.get("/applications/{app_id}")
def get_application(app_id: str):
    return find(app_id)


@app.get("/applications/{app_id}/events")
def get_events(app_id: str):
    return find(app_id)["events"]


@app.post("/applications/{app_id}/review")
def review_application(app_id: str, review: ReviewRequest):
    application = find(app_id)
    decision = find_decision(application)

    if decision.get("onboarding_status") != "PENDING":
        raise HTTPException(
            400,
            "Only pending applications can be reviewed",
        )

    if not review.comments.strip():
        raise HTTPException(422, "Reviewer comments are required")

    status, review_status = {
        "approve": ("APPROVED", "APPROVED_BY_REVIEWER"),
        "reject": ("REJECTED", "REJECTED_BY_REVIEWER"),
        "request_more_info": ("PENDING", "INFORMATION_REQUESTED"),
    }[review.action]

    decision["onboarding_status"] = status
    decision["review_status"] = review_status

    review_event = {
        "action": review.action,
        "comments": review.comments.strip(),
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }

    application.setdefault("review_history", []).append(review_event)

    add_event(
        application,
        app_id,
        ProcessingStage.DECISION,
        f"Review: {review.action}. {review.comments.strip()}",
    )

    save_applications()

    return {
        "application_id": app_id,
        "onboarding_status": status,
        "payment_control": decision.get("payment_control"),
        "review_status": review_status,
        "review_event": review_event,
    }


@app.post("/applications/{app_id}/release-hold")
def release_hold(app_id: str, release: ReleaseHoldRequest):
    application = find(app_id)
    decision = find_decision(application)

    if decision.get("payment_control") != "PAYMENT_HOLD":
        raise HTTPException(400, "This application has no payment hold")

    if decision.get("onboarding_status") != "APPROVED":
        raise HTTPException(
            400,
            "Approve the application before releasing",
        )

    release_event = {
        **release.model_dump(),
        "released_at": datetime.now(timezone.utc).isoformat(),
    }

    decision["payment_control"] = "NORMAL"

    application.setdefault("hold_releases", []).append(release_event)

    add_event(
        application,
        app_id,
        ProcessingStage.DECISION,
        f"Payment hold released by {release.released_by} via "
        f"{release.verification_method} "
        f"({release.evidence_reference}): {release.reason}",
    )

    save_applications()

    return {
        "application_id": app_id,
        "onboarding_status": decision["onboarding_status"],
        "payment_control": decision["payment_control"],
        "release_event": release_event,
    }
