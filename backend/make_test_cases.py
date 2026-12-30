import pymupdf

from make_samples import OUT

CASES = {
    "bank_mismatch": ("Gupta Enterprises", "TEST0001234"),
    "bank_bad_ifsc": ("Sharma Traders", "TEST1234"),
    "bank_proprietor": ("Ramesh Sharma", "TEST0001234"),
}

for name, (holder, ifsc) in CASES.items():
    doc = pymupdf.open()
    page = doc.new_page()
    lines = ["SYNTHETIC - NOT A REAL DOCUMENT", "BANK ACCOUNT PROOF",
             f"Account Holder: {holder}",
             "Account Number: 000111222333", f"IFSC: {ifsc}"]
    for i, line in enumerate(lines):
        page.insert_text((60, 80 + i * 30), line, fontsize=14)
    doc.save(OUT / f"{name}.pdf")
    doc.close()

print("test cases written to", OUT)