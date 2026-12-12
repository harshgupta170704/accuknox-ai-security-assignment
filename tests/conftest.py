import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "assignment-1"
for sub in ("books_api", "student_scores", "csv_import"):
    sys.path.insert(0, str(ROOT / sub))
