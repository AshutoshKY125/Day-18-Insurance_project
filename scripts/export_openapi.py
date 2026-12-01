"""Write one FastAPI service's OpenAPI document to a JSON file.

Run by scripts/export-openapi.ps1 with the SERVICE's own venv and the service folder as the
working directory (so ``app`` is that service's package). Settings need secrets to load, so
throwaway values are set first; nothing connects to a database or another service.
"""

import json
import os
import sys
from pathlib import Path

PLACEHOLDER = "openapi-export-placeholder-" + "x" * 32
for name in ("JWT_SECRET", "INTERNAL_API_KEY", "PAYMENT_WEBHOOK_SECRET"):
    os.environ.setdefault(name, PLACEHOLDER)
os.environ.setdefault("DATABASE_URL", "sqlite://")  # in-memory: never touches a real database
os.environ.setdefault("LOG_LEVEL", "WARNING")
sys.path.insert(0, os.getcwd())

from app.main import create_app  # noqa: E402 - must come after the environment is prepared


def main() -> None:
    target = Path(sys.argv[1])
    spec = create_app().openapi()
    target.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    paths = len(spec.get("paths", {}))
    print(f"{spec['info']['title']} {spec['info']['version']}: {paths} paths -> {target}")


if __name__ == "__main__":
    main()
