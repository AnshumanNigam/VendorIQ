import logging

from app.llm.gemini import GeminiProvider
from app.llm.gemini_extractor import extract_fields
from make_samples import OUT

logging.basicConfig(level=logging.INFO)
provider = GeminiProvider()
for name in ["gst.pdf", "bank_scan.png"]:
    info = extract_fields(OUT / name, name, provider)
    print(info.model_dump_json(indent=2, exclude_none=True))