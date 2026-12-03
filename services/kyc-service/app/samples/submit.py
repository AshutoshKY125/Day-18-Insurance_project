"""Create the sample KYC applications THROUGH the running system, as customers would.

    .\\.venv\\Scripts\\python.exe -m app.samples.submit              # all six, submitted
    .\\.venv\\Scripts\\python.exe -m app.samples.submit --only K1,K2 # some of them
    .\\.venv\\Scripts\\python.exe -m app.samples.submit --files-only # just write the images

Each scenario uses a different demo customer (taken from the issued orders, names as on
their account): details -> ID photo -> liveness challenge -> selfie drawn WITH (or, for K5,
without) the requested gesture -> submit. Images and form answers are also written to
``data/sample-kyc/<key>/`` for manual tests in the browser; ``manifest.json`` there
prevents duplicates.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import SAMPLE_KYC_DIR, get_settings
from app.samples.scenarios import BUILDERS, KycSample, Person
from insurewise_common.clock import today_ist

DEMO_PASSWORD = "Password@123"  # noqa: S105 - public demo password (CLAUDE.md section 9)
ADMIN_EMAIL = "admin@insurewise.in"
TIMEOUT = httpx.Timeout(60.0, connect=5.0)


def _login(http: httpx.Client, email: str) -> dict[str, str]:
    response = http.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['tokens']['access_token']}"}


def _customers(http: httpx.Client, admin: dict[str, str]) -> list[tuple[str, str]]:
    """(email, name) of demo customers, from the orders they placed."""
    seen: dict[str, str] = {}
    page = 1
    while True:
        body = http.get(
            "/orders/admin/orders", headers=admin, params={"page": page, "page_size": 100}
        ).json()
        for o in body["items"]:
            # Admin views mask e-mails (guardrail), so read the real one internally.
            email = _real_email(o["id"])
            if email and not email.startswith("admin@") and o.get("buyer_name"):
                seen.setdefault(email, o["buyer_name"])
        if page * body["page_size"] >= body["total"]:
            return sorted(seen.items())
        page += 1


def _real_email(order_id: str) -> str | None:
    settings = get_settings()
    response = httpx.get(
        f"http://127.0.0.1:8006/api/v1/internal/policies/{order_id}",
        headers={"X-Internal-Key": settings.internal_api_key.get_secret_value()},
        timeout=TIMEOUT,
    )
    return response.json().get("buyer_email") if response.is_success else None


def _person(name: str, index: int) -> Person:
    return Person(
        full_name=name,
        date_of_birth=date(1988 + index, 3 + index, 10 + index),
        gender="female" if index % 2 else "male",
        mobile=f"98765{43210 + index:05d}"[:10],
        address_line=f"Flat {12 + index}, Sample Residency, Lane {3 + index}",
        city="Pune",
        state="Maharashtra",
        pincode="411045",
    )


def write_files(sample: KycSample, folder: Path, challenge: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "id_front.jpg").write_bytes(sample.id_front)
    (folder / f"selfie_{challenge}.jpg").write_bytes(sample.selfie_for(challenge))
    info = {"title": sample.title, "expected": sample.expected, "form": sample.form}
    (folder / "form.json").write_text(json.dumps(info, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--only", default="")
    parser.add_argument("--files-only", action="store_true")
    args = parser.parse_args(argv)

    keys = [k.strip().upper() for k in args.only.split(",") if k.strip()] or list(BUILDERS)
    SAMPLE_KYC_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = SAMPLE_KYC_DIR / "manifest.json"
    manifest: dict[str, Any] = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    )
    today = today_ist()

    with httpx.Client(base_url=args.api, timeout=TIMEOUT) as http:
        customers = _customers(http, _login(http, ADMIN_EMAIL))
        used = {entry["customer"] for entry in manifest.values()}
        free = [c for c in customers if c[0] not in used]
        for index, key in enumerate(keys):
            if key in manifest and not args.files_only:
                print(f"{key}: already created ({manifest[key]['ref']}), skipped")
                continue
            if not free:
                print(f"{key}: no free demo customer left, skipped")
                continue
            email, name = free.pop(0)
            sample = BUILDERS[key](_person(name, index), today)
            if args.files_only:
                write_files(sample, SAMPLE_KYC_DIR / key, "two_fingers")
                print(f"{key}: files written to {SAMPLE_KYC_DIR / key}")
                continue
            user = _login(http, email)
            created = http.post("/kyc/applications", headers=user, json=sample.form)
            if created.is_error:
                print(f"{key}: refused {created.status_code} {created.text[:300]}")
                continue
            app = created.json()
            url = f"/kyc/applications/{app['id']}"
            http.post(
                f"{url}/id-document",
                headers=user,
                data={"side": "front"},
                files={"file": ("id_front.jpg", sample.id_front, "image/jpeg")},
            ).raise_for_status()
            code = http.post(f"{url}/challenge", headers=user).json()["challenge"]["code"]
            http.post(
                f"{url}/selfie",
                headers=user,
                data={"challenge_code": code},
                files={"file": ("selfie.jpg", sample.selfie_for(code), "image/jpeg")},
            ).raise_for_status()
            submitted = http.post(f"{url}/submit", headers=user)
            submitted.raise_for_status()
            write_files(sample, SAMPLE_KYC_DIR / key, code)
            manifest[key] = {
                "id": app["id"],
                "ref": app["ref"],
                "customer": email,
                "challenge": code,
                "expected": sample.expected,
                "title": sample.title,
            }
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(f"{key}: {app['ref']} submitted ({sample.title}; expected {sample.expected})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
