
from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "data" / "synthetic_docs"
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PAN = "ABCPS1234K"
MISMATCH_PAN = "ABCDE1234F"


def gstin(base: str) -> str:
    total = 0
    for i, ch in enumerate(base):
        p = CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += p // 36 + p % 36
    return base + CHARS[(36 - total % 36) % 36]


def create_pdf(filename, lines):
    doc = pymupdf.open()
    page = doc.new_page()

    all_lines = ["SYNTHETIC - NOT A REAL DOCUMENT", *lines]

    for i, line in enumerate(all_lines):
        page.insert_text((60, 80 + i * 30), line, fontsize=14)

    doc.save(OUT / filename)
    doc.close()


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    docs = {
        "pan.pdf": [
            "PAN CARD",
            "Name: Ramesh Sharma",
            f"PAN: {PAN}",
        ],
        "gst.pdf": [
            "GST REGISTRATION CERTIFICATE",
            "Legal Name: Ramesh Sharma",
            "Trade Name: Sharma Traders",
            f"GSTIN: {gstin('29' + PAN + '1Z')}",
        ],
        "gst_pan_mismatch.pdf": [
            "GST REGISTRATION CERTIFICATE",
            "Legal Name: Ramesh Sharma",
            "Trade Name: Sharma Traders",
            f"GSTIN: {gstin('29' + MISMATCH_PAN + '1Z')}",
        ],
        "bank.pdf": [
            "BANK ACCOUNT PROOF",
            "Account Holder: Sharma Traders",
            "Account Number: 000111222333",
            "IFSC: TEST0001234",
        ],
        "bank_invalid_ifsc.pdf": [
            "BANK ACCOUNT PROOF",
            "Account Holder: Sharma Traders",
            "Account Number: 000111222333",
            "IFSC: TES0001234",
        ],
    }

    for filename, lines in docs.items():
        create_pdf(filename, lines)

    print("Samples written to", OUT)
    print("PAN-GST mismatch test created.")


if __name__ == "__main__":
    main()
