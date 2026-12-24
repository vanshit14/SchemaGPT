"""Keep generated schema files together, including existing root-level builds."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
if not DATA_DIR.exists() and (ROOT / "schema_metadata.json").is_file():
    DATA_DIR = ROOT
