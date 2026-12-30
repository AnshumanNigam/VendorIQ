from app.schemas.models import Decision, Evidence, VendorSubmission


def blocked(name, fn):
    try:
        fn()
        print("FAIL:", name)
    except ValueError:
        print("blocked:", name)


blocked("change without vendor ID", lambda: VendorSubmission(
    submission_type="change_request", vendor_name="Sharma Traders",
    contact_email="a@example.com"))
blocked("verified without source", lambda: Evidence(
    claim="PAN", state="verified", reason="test"))
blocked("consistent with one document", lambda: Evidence(
    claim="PAN", state="consistent", document_ids=["d1"], reason="test"))
blocked("approval with missing items", lambda: Decision(
    application_id="x", status="approved", payment_control="normal",
    reasons=["test"], missing_items=["GST"]))

e = Evidence(claim="PAN", state="verified",
             verification_source="mock", reason="test")
print(e.display_label)