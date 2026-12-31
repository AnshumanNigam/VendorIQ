
import streamlit as st
import requests
import pandas as pd
import os

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")

# --------------------------------------------------
# PAGE CONFIGURATION
# --------------------------------------------------

st.set_page_config(
    page_title="VendorIQ",
    page_icon="🏢",
    layout="wide"
)

st.title("VendorIQ")
st.caption("AI-powered vendor onboarding and identity resolution")


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def safe_dict(value):
    return value if isinstance(value, dict) else {}


def safe_list(value):
    return value if isinstance(value, list) else []


def get_submission(app):
    return safe_dict(safe_dict(app).get("submission"))


def get_decision(app):
    return safe_dict(safe_dict(app).get("decision"))


def get_application_id(app):
    return get_submission(app).get("application_id", "")


def get_status(app):
    decision = get_decision(app)

    if decision.get("onboarding_status"):
        return decision["onboarding_status"]

    return safe_dict(app).get("processing_status", "PROCESSING")


def get_payment_control(app):
    return get_decision(app).get("payment_control", "NORMAL")


def get_vendor_name(app):
    return get_submission(app).get("vendor_name", "Unknown Vendor")


def get_application_label(app):
    app_id = get_application_id(app)
    return f"{get_vendor_name(app)} ({app_id[:8]})"


def fetch_applications():
    response = requests.get(
        f"{API_URL}/applications",
        timeout=10
    )
    response.raise_for_status()

    data = response.json()

    if not isinstance(data, list):
        raise ValueError("Unexpected API response: applications must be a list.")

    return [safe_dict(app) for app in data]


def get_api_error(response):
    """Extract a useful error message from FastAPI."""
    try:
        data = response.json()

        if isinstance(data, dict):
            detail = data.get("detail")

            if isinstance(detail, str):
                return detail

            if detail is not None:
                return str(detail)

        return response.text or f"HTTP {response.status_code}"

    except (ValueError, requests.exceptions.JSONDecodeError):
        return response.text or f"HTTP {response.status_code}"


def submit_review(application_id, action, comments):
    """Submit a human review and validate the API response."""

    response = requests.post(
        f"{API_URL}/applications/{application_id}/review",
        json={
            "action": action,
            "comments": comments
        },
        timeout=15
    )

    if not response.ok:
        raise RuntimeError(get_api_error(response))

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError(
            "FastAPI returned a successful HTTP status but an unreadable response."
        )

    if not isinstance(result, dict):
        raise RuntimeError("Unexpected review response from FastAPI.")

    return result


def release_payment_hold(application_id, payload):
    response = requests.post(
        f"{API_URL}/applications/{application_id}/release-hold",
        json=payload,
        timeout=15
    )

    if not response.ok:
        raise RuntimeError(get_api_error(response))

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError(
            "FastAPI returned a successful HTTP status but an unreadable response."
        )

    if not isinstance(result, dict):
        raise RuntimeError("Unexpected payment-hold response from FastAPI.")

    return result


def submit_application(vendor_name, contact_email, submission_type, pan_file, gst_file, bank_file):
    """Send vendor details and documents to the FastAPI submission endpoint."""
    files = {
        "pan": (pan_file.name, pan_file.getvalue(), pan_file.type or "application/octet-stream"),
        "gst": (gst_file.name, gst_file.getvalue(), gst_file.type or "application/octet-stream"),
        "bank": (bank_file.name, bank_file.getvalue(), bank_file.type or "application/octet-stream"),
    }
    data = {
        "vendor_name": vendor_name.strip(),
        "contact_email": contact_email.strip(),
        "submission_type": submission_type,
    }

    response = requests.post(
        f"{API_URL}/applications",
        data=data,
        files=files,
        timeout=60,
    )

    if not response.ok:
        raise RuntimeError(get_api_error(response))

    try:
        result = response.json()
    except ValueError:
        raise RuntimeError("FastAPI returned an unreadable submission response.")

    if not isinstance(result, dict):
        raise RuntimeError("Unexpected submission response from FastAPI.")

    return result


# --------------------------------------------------
# FLASH MESSAGES
# --------------------------------------------------

if "review_message" in st.session_state:
    message = st.session_state.pop("review_message")
    st.success(message)

if "review_error" in st.session_state:
    message = st.session_state.pop("review_error")
    st.error(message)

if "release_message" in st.session_state:
    message = st.session_state.pop("release_message")
    st.success(message)

if "release_error" in st.session_state:
    message = st.session_state.pop("release_error")
    st.error(message)

if "submission_message" in st.session_state:
    message = st.session_state.pop("submission_message")
    st.success(message)


# --------------------------------------------------
# NEW VENDOR APPLICATION
# --------------------------------------------------

st.divider()
st.subheader("Submit a Vendor Application")
st.caption("Upload the vendor's PAN, GST and bank documents to start the onboarding workflow.")

with st.form("vendor_submission_form", clear_on_submit=True):
    vendor_name = st.text_input("Vendor name", placeholder="e.g. Sharma Traders")
    contact_email = st.text_input("Contact email", placeholder="e.g. accounts@vendor.com")
    submission_type = st.selectbox(
        "Submission type",
        options=["new_vendor", "change_request"],
        format_func=lambda value: "New Vendor" if value == "new_vendor" else "Change Request",
    )

    col_pan, col_gst, col_bank = st.columns(3)
    with col_pan:
        pan_file = st.file_uploader("PAN document", type=["pdf", "png", "jpg", "jpeg"], key="submit_pan")
    with col_gst:
        gst_file = st.file_uploader("GST document", type=["pdf", "png", "jpg", "jpeg"], key="submit_gst")
    with col_bank:
        bank_file = st.file_uploader("Bank document", type=["pdf", "png", "jpg", "jpeg"], key="submit_bank")

    submit_clicked = st.form_submit_button("Submit Vendor", type="primary")

if submit_clicked:
    if not vendor_name.strip() or not contact_email.strip():
        st.error("Vendor name and contact email are required.")
    elif not all([pan_file, gst_file, bank_file]):
        st.error("Upload all three documents: PAN, GST and bank proof.")
    else:
        with st.spinner("Submitting vendor and starting the onboarding workflow..."):
            try:
                result = submit_application(
                    vendor_name, contact_email, submission_type,
                    pan_file, gst_file, bank_file
                )
                application_id = result.get("application_id") or result.get("id")
                st.session_state["submission_message"] = (
                    f"Vendor application submitted. Application ID: {application_id}"
                    if application_id else "Vendor application submitted successfully. The workflow is processing it."
                )
                st.rerun()
            except (requests.RequestException, RuntimeError) as exc:
                st.error(f"Vendor submission failed: {exc}")
            except Exception as exc:
                st.error(f"Unexpected submission error: {exc}")


# --------------------------------------------------
# --------------------------------------------------
# LIVE APPLICATION STATUS AND DASHBOARD
# --------------------------------------------------

# Refresh application data automatically without reloading the entire page.
# Requires Streamlit 1.37 or newer (st.fragment support).
@st.fragment(run_every="5s")
def render_live_dashboard():

    try:
        applications = fetch_applications()

    except requests.RequestException as e:
        st.error(f"Could not connect to FastAPI: {e}")
        st.stop()

    except ValueError as e:
        st.error(str(e))
        st.stop()


    # --------------------------------------------------
    # PREPARE APPLICATION TABLE
    # --------------------------------------------------

    rows = []

    for app in applications:
        submission = get_submission(app)

        rows.append({
            "Application ID": submission.get("application_id", ""),
            "Vendor Name": submission.get("vendor_name", "Unknown"),
            "Email": submission.get("contact_email", ""),
            "Status": get_status(app),
            "Payment Control": get_payment_control(app),
            "Submitted At": submission.get("submitted_at", "")
        })

    df = pd.DataFrame(
        rows,
        columns=[
            "Application ID",
            "Vendor Name",
            "Email",
            "Status",
            "Payment Control",
            "Submitted At"
        ]
    )


    # --------------------------------------------------
    # OVERVIEW
    # --------------------------------------------------

    st.subheader("Overview")

    total = len(df)

    approved = len(df[df["Status"] == "APPROVED"])
    pending = len(df[df["Status"] == "PENDING"])
    rejected = len(df[df["Status"] == "REJECTED"])
    processing = len(df[df["Status"] == "PROCESSING"])

    col1, col2, col3, col4, col5 = st.columns(5)

    col1.metric("Total Applications", total)
    col2.metric("Approved", approved)
    col3.metric("Pending", pending)
    col4.metric("Rejected", rejected)
    col5.metric("Processing", processing)

    st.divider()


    # --------------------------------------------------
    # APPLICATION HISTORY
    # --------------------------------------------------

    st.subheader("Application History")

    if df.empty:
        st.info("No applications submitted yet.")

    else:
        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        st.divider()

        # --------------------------------------------------
        # APPLICATION DETAILS
        # --------------------------------------------------

        st.subheader("Application Details")

        application_options = {
            get_application_label(app): app
            for app in applications
            if get_application_id(app)
        }

        if application_options:

            selected_label = st.selectbox(
                "Select an application",
                list(application_options.keys())
            )

            selected = application_options[selected_label]

            submission = get_submission(selected)
            decision = get_decision(selected)

            selected_id = get_application_id(selected)

            with st.expander(
                f"Application: {get_vendor_name(selected)}",
                expanded=True
            ):

                with st.expander("Vendor Information", expanded=False):

                    st.write(
                        f"**Vendor:** {submission.get('vendor_name', 'N/A')}"
                    )

                    st.write(
                        f"**Email:** {submission.get('contact_email', 'N/A')}"
                    )

                    st.write(f"**Application ID:** {selected_id}")

                with st.expander("Onboarding Decision", expanded=True):

                    st.write(f"**Onboarding Status:** {get_status(selected)}")

                    st.write(
                        f"**Payment Control:** {get_payment_control(selected)}"
                    )

                    if not decision:
                        st.info(
                            "Processing is still underway. This section checks for updates automatically every 5 seconds. "
                            "The final decision will appear here when the workflow completes."
                        )

                with st.expander("Decision Reasons", expanded=False):

                    reasons = safe_list(
                        decision.get("decision_reasons")
                    )

                    if reasons:
                        for reason in reasons:
                            st.write(f"- {reason}")
                    else:
                        st.info("No decision reasons available yet.")

                with st.expander("Resolved Identity", expanded=False):

                    identity = safe_dict(
                        decision.get("resolved_identity")
                    )

                    if identity:
                        st.json(identity)
                    else:
                        st.info("No resolved identity available yet.")

                with st.expander("Validation Checks", expanded=False):

                    checks = safe_list(decision.get("checks"))

                    if checks:
                        st.dataframe(
                            pd.DataFrame(checks),
                            use_container_width=True,
                            hide_index=True
                        )
                    else:
                        st.info("No validation checks available yet.")

                with st.expander("Review History", expanded=False):

                    history = safe_list(
                        selected.get("review_history")
                    )

                    if history:
                        st.dataframe(
                            pd.DataFrame(history),
                            use_container_width=True,
                            hide_index=True
                        )
                    else:
                        st.info("No reviewer actions recorded.")


    # --------------------------------------------------
    # HUMAN REVIEW PANEL
    # --------------------------------------------------

    st.divider()
    st.subheader("Human Review Panel")

    pending_applications = [
        app for app in applications
        if get_status(app) == "PENDING"
    ]

    if not pending_applications:

        st.success("No applications currently require human review.")

    else:

        st.info(
            f"{len(pending_applications)} application(s) awaiting review."
        )

        pending_options = {
            get_application_label(app): app
            for app in pending_applications
            if get_application_id(app)
        }

        if pending_options:

            selected_vendor = st.selectbox(
                "Select vendor for review",
                list(pending_options.keys()),
                key="review_vendor"
            )

            review_app = pending_options[selected_vendor]

            review_id = get_application_id(review_app)
            review_decision = get_decision(review_app)

            st.write(f"**Vendor:** {get_vendor_name(review_app)}")

            st.write(
                f"**Current Status:** {get_status(review_app)}"
            )

            st.write(
                f"**Payment Control:** {get_payment_control(review_app)}"
            )

            with st.expander("View validation evidence", expanded=False):

                st.write("**Decision Reasons**")

                reasons = safe_list(
                    review_decision.get("decision_reasons")
                )

                if reasons:
                    for reason in reasons:
                        st.write(f"- {reason}")
                else:
                    st.info("No decision reasons available.")

                st.write("**Resolved Identity**")

                identity = safe_dict(
                    review_decision.get("resolved_identity")
                )

                if identity:
                    st.json(identity)
                else:
                    st.info("No resolved identity available.")

                st.write("**Validation Checks**")

                checks = safe_list(review_decision.get("checks"))

                if checks:
                    st.dataframe(
                        pd.DataFrame(checks),
                        use_container_width=True,
                        hide_index=True
                    )
                else:
                    st.info("No validation checks available.")

            st.markdown("### Reviewer Decision")

            with st.form("human_review_form"):

                action = st.selectbox(
                    "Choose an action",
                    options=[
                        "approve",
                        "reject",
                        "request_more_info"
                    ],
                    format_func=lambda x: {
                        "approve": "Approve Vendor",
                        "reject": "Reject Vendor",
                        "request_more_info": "Request More Information"
                    }[x]
                )

                comments = st.text_area(
                    "Reviewer Comments",
                    placeholder="Explain your decision...",
                    max_chars=1000
                )

                submitted = st.form_submit_button(
                    "Submit Review",
                    type="primary"
                )

            # Process submission outside the form.
            if submitted:

                if not comments.strip():

                    st.error("Reviewer comments are required.")

                else:

                    with st.spinner("Submitting reviewer decision..."):

                        try:
                            result = submit_review(
                                review_id,
                                action,
                                comments.strip()
                            )

                            st.session_state["review_message"] = (
                                f"Review submitted successfully for "
                                f"{get_vendor_name(review_app)}. "
                                f"Action: {action.replace('_', ' ').title()}."
                            )

                            st.rerun()

                        except (
                            requests.RequestException,
                            RuntimeError
                        ) as e:

                            st.error(
                                f"Review submission failed: {e}"
                            )

                        except Exception as e:

                            st.error(
                                f"Unexpected review error: {e}"
                            )


    # --------------------------------------------------
    # PAYMENT HOLD RELEASE
    # --------------------------------------------------

    st.divider()
    st.header("Payment Holds")

    held_applications = {
        get_application_id(app): app
        for app in applications
        if get_application_id(app)
        and get_payment_control(app) == "PAYMENT_HOLD"
        and get_status(app) != "REJECTED"
    }

    if not held_applications:

        st.info("No active payment holds.")

    else:

        app_id = st.selectbox(
            "Application on hold",
            list(held_applications.keys()),
            format_func=lambda i: (
                f"{get_vendor_name(held_applications[i])} ({i[:8]})"
            ),
            key="hold_app"
        )

        held_app = held_applications[app_id]

        if get_status(held_app) != "APPROVED":

            st.warning(
                "Approve this application before releasing its payment hold."
            )

        else:

            st.error("Approved, but payments are still on hold.")

            with st.form(f"release_{app_id}"):

                released_by = st.text_input("Your name")

                method = st.selectbox(
                    "Verification method",
                    [
                        "callback_known_contact",
                        "penny_drop_simulated",
                        "bank_confirmation_letter"
                    ]
                )

                reference = st.text_input("Evidence reference")

                reason = st.text_area(
                    "Reason (at least 10 characters)"
                )

                st.caption(
                    "Recorded as reviewer-attested, not system-verified."
                )

                submitted = st.form_submit_button(
                    "Release payment hold"
                )

            if submitted:

                if (
                    not released_by.strip()
                    or not reference.strip()
                    or len(reason.strip()) < 10
                ):

                    st.error(
                        "Fill in every field. The reason must contain "
                        "at least 10 characters."
                    )

                else:

                    with st.spinner("Releasing payment hold..."):

                        try:

                            release_payment_hold(
                                app_id,
                                {
                                    "released_by": released_by.strip(),
                                    "reason": reason.strip(),
                                    "verification_method": method,
                                    "evidence_reference": reference.strip()
                                }
                            )

                            st.session_state["release_message"] = (
                                "Payment hold released successfully."
                            )

                            st.rerun()

                        except (
                            requests.RequestException,
                            RuntimeError
                        ) as e:

                            st.error(
                                f"Payment hold release failed: {e}"
                            )

                        except Exception as e:

                            st.error(
                                f"Unexpected payment release error: {e}"
                            )


# Render the automatically refreshing dashboard section.
render_live_dashboard()
