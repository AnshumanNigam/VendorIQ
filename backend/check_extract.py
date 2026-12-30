from pathlib import Path

from make_samples import OUT
from app.documents.extract import ExtractionError, extract_text

print("starting check")
for path in sorted(OUT.iterdir()):
    try:
        text, source = extract_text(path)
        print(f"\n{path.name} [{source.value}]\n{text}")
    except ExtractionError as e:
        print(f"\n{path.name} FAILED: {e}")