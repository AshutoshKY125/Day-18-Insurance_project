"""Create the sample claims THROUGH the running system, exactly as a customer would.

    .\\.venv\\Scripts\\python.exe -m app.samples.submit              # all seven, submitted
    .\\.venv\\Scripts\\python.exe -m app.samples.submit --only H1,M1 # some of them
    .\\.venv\\Scripts\\python.exe -m app.samples.submit --draft      # stop before submitting
    .\\.venv\\Scripts\\python.exe -m app.samples.submit --files-only # just write the PDFs

For each scenario it picks a demo customer's issued policy of the right kind (a different
customer for each claim), reads the policy's facts, renders the proof PDFs around them, logs
in as that customer through the gateway, creates the claim, uploads the PDFs and submits.

Every scenario's PDFs and form answers are also written to ``data/sample-claims/<key>/`` so
you can make the same claim by hand in the browser. ``manifest.json`` there remembers which
scenarios were submitted, so running the script again does not create duplicates.
"""

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import httpx

from app.config import SAMPLE_CLAIMS_DIR, get_settings
from app.samples.scenarios import BUILDERS, KINDS, Sample
from insurewise_common.clock import today_ist

DEMO_PASSWORD = "Password@123"  # noqa: S105 - public demo password (CLAUDE.md section 9)
ADMIN_EMAIL = "admin@insurewise.in"
CATEGORIES = {"health": ("health",), "motor": ("motor_car", "motor_bike")}
TIMEOUT = httpx.Timeout(30.0, connect=5.0)


def _login(http: httpx.Client, email: str) -> dict[str, str]:
    response = http.post("/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    response.raise_for_status()
    return {"Authorization": f"Bearer {response.json()['tokens']['access_token']}"}


def _issued_orders(http: httpx.Client, admin: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = 1
    while True:
        response = http.get(
            "/orders/admin/orders",
            headers=admin,
            params={"status": "issued", "page": page, "page_size": 100},
        )
        response.raise_for_status()
        body = response.json()
        out += body["items"]
        if page * body["page_size"] >= body["total"]:
            return out
        page += 1


def _snapshot(order_id: str) -> dict[str, Any]:
    """Policy facts straight from order-service (internal API), to build matching papers."""
    settings = get_settings()
    response = httpx.get(
        f"{settings.order_service_url}/api/v1/internal/policies/{order_id}",
        headers={"X-Internal-Key": settings.internal_api_key.get_secret_value()},
        timeout=TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def write_files(sample: Sample, folder: Path, policy: dict[str, Any] | None) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for _, file_name, data in sample.documents:
        (folder / file_name).write_bytes(data)
    form = {
        "title": sample.title,
        "expected": sample.expected,
        "policy_number": policy and policy.get("policy_number"),
        "form": sample.body("<choose this policy>"),
        "documents": [{"doc_type": t, "file": f} for t, f, _ in sample.documents],
    }
    (folder / "claim.json").write_text(json.dumps(form, indent=2), encoding="utf-8")


def _pick(orders: list[dict[str, Any]], kind: str, used: set[int]) -> dict[str, Any] | None:
    # Prefer cars for motor scenarios (their papers mention boots and bonnets).
    preference = {"motor_car": 0, "motor_bike": 1, "health": 0}
    candidates = sorted(
        (o for o in orders if o["category"] in CATEGORIES[kind] and o["buyer_email"]),
        key=lambda o: (preference[o["category"]], o["order_ref"]),
    )
    for order in candidates:
        if order["user_id"] not in used and not order["buyer_email"].startswith("admin@"):
            return order
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000/api/v1")
    parser.add_argument("--only", default="", help="comma-separated keys, e.g. H1,M1")
    parser.add_argument("--draft", action="store_true", help="create drafts, do not submit")
    parser.add_argument("--files-only", action="store_true", help="only write the PDFs")
    args = parser.parse_args(argv)

    keys = [k.strip().upper() for k in args.only.split(",") if k.strip()] or list(BUILDERS)
    SAMPLE_CLAIMS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = SAMPLE_CLAIMS_DIR / "manifest.json"
    manifest: dict[str, Any] = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    )
    today: date = today_ist()

    with httpx.Client(base_url=args.api, timeout=TIMEOUT) as http:
        admin = _login(http, ADMIN_EMAIL)
        orders = _issued_orders(http, admin)
        used = {entry["user_id"] for entry in manifest.values()}
        for key in keys:
            if key in manifest and not args.files_only:
                print(f"{key}: already created ({manifest[key]['claim_ref']}), skipped")
                continue
            order, customer = None, None
            while (order := _pick(orders, KINDS[key[0]], used)) is not None:
                # Admin views mask e-mails (guardrail), so read the real one internally.
                order["buyer_email"] = _snapshot(order["id"])["buyer_email"]
                login = http.post(
                    "/auth/login", json={"email": order["buyer_email"], "password": DEMO_PASSWORD}
                )
                if login.status_code == 429:  # login rate limit: wait, then try the same user
                    time.sleep(int(login.headers.get("Retry-After", "5")))
                    continue
                if login.status_code == 200:  # seeded demo customer (not e.g. a smoke-test user)
                    token = login.json()["tokens"]["access_token"]
                    customer = {"Authorization": f"Bearer {token}"}
                    break
                used.add(order["user_id"])
            if order is None or customer is None:
                print(f"{key}: no free issued {KINDS[key[0]]} policy found, skipped")
                continue
            policy = _snapshot(order["id"])
            sample = BUILDERS[key](policy, today)
            write_files(sample, SAMPLE_CLAIMS_DIR / key, policy)
            if args.files_only:
                print(f"{key}: files written to {SAMPLE_CLAIMS_DIR / key}")
                continue

            created = http.post("/claims", json=sample.body(order["id"]), headers=customer)
            if created.is_error:
                print(f"{key}: claim rejected {created.status_code} {created.text[:300]}")
                continue
            claim = created.json()
            for doc_type, file_name, data in sample.documents:
                up = http.post(
                    f"/claims/{claim['id']}/documents",
                    headers=customer,
                    data={"doc_type": doc_type},
                    files={"file": (file_name, data, "application/pdf")},
                )
                up.raise_for_status()
            status = "draft"
            if not args.draft:
                sub = http.post(
                    f"/claims/{claim['id']}/submit", headers=customer, json={"declaration": True}
                )
                sub.raise_for_status()
                status = sub.json()["status"]
            used.add(order["user_id"])
            manifest[key] = {
                "claim_id": claim["id"],
                "claim_ref": claim["claim_ref"],
                "user_id": order["user_id"],
                "customer": order["buyer_email"],
                "policy_number": order["policy_number"],
                "expected": sample.expected,
                "title": sample.title,
            }
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(
                f"{key}: {claim['claim_ref']} {status} ({sample.title}; expected {sample.expected})"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
