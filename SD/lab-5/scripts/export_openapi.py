"""Exportă documentul OpenAPI generat din codul sursă.

Comandă (din folderul lab5):
    python scripts/export_openapi.py
Rezultat: openapi.yaml și openapi.json
"""

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

schema = app.openapi()
(ROOT / "openapi.json").write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
(ROOT / "openapi.yaml").write_text(
    yaml.safe_dump(schema, sort_keys=False, allow_unicode=True, width=120), encoding="utf-8"
)
print(f"OpenAPI {schema['openapi']}: {len(schema['paths'])} căi -> openapi.yaml, openapi.json")
