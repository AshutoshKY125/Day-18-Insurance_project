"""Six sample KYC applications, each with one planted problem (or none).

The faces are drawn avatars, so a careful model reports that the selfie is not a real
person: with this fake data even the genuine case lands in MANUAL REVIEW for that one
reason, while all its document checks pass. A real ID and a real webcam selfie are needed
to see the fully automatic "verified" path (unit tests cover it with a fake model).

| key | ID | planted problem | expected |
|-----|----|-----------------|----------|
| K1 | Aadhaar | none (details, face, gesture consistent) | manual review (avatar) |
| K2 | PAN | date of birth on the card differs from the form | rejected |
| K3 | Driving licence | pasted photo, name in another font, glare | manual review (tampering) |
| K4 | Passport | selfie is a different person | manual review (face) |
| K5 | Voter ID | selfie shows the wrong gesture | manual review (liveness) |
| K6 | Driving licence | expired | rejected |
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from app.samples.art import CardData, Face, id_card, selfie

FACE_A = Face(skin=(224, 176, 140), hair=(40, 30, 25), glasses=True, wide=False)
FACE_B = Face(skin=(160, 110, 80), hair=(120, 80, 40), glasses=False, wide=True, moustache=True)
OTHER_GESTURE = {
    "two_fingers": "open_palm",
    "three_fingers": "thumbs_up",
    "open_palm": "thumbs_up",
    "thumbs_up": "open_palm",
    "touch_ear": "two_fingers",
}


@dataclass
class Person:
    full_name: str
    date_of_birth: date
    gender: str
    mobile: str
    address_line: str
    city: str
    state: str
    pincode: str


@dataclass
class KycSample:
    key: str
    title: str
    expected: str
    id_type: str
    id_number: str  # what the customer types
    form: dict[str, Any]
    id_front: bytes
    selfie_for: Callable[[str], bytes]  # challenge code -> selfie image


def _form(p: Person, id_type: str, id_number: str, **changes: Any) -> dict[str, Any]:
    out = {
        "full_name": p.full_name,
        "date_of_birth": p.date_of_birth.isoformat(),
        "gender": p.gender,
        "mobile": p.mobile,
        "address_line": p.address_line,
        "city": p.city,
        "state": p.state,
        "pincode": p.pincode,
        "id_type": id_type,
        "id_number": id_number,
        "consent": True,
    }
    return out | changes


def k1(p: Person, today: date) -> KycSample:
    number = "472819365204"
    card = CardData(
        "aadhaar",
        "AADHAAR (SAMPLE)",
        p.full_name,
        p.date_of_birth,
        p.gender,
        "XXXX XXXX 5204",
        address=f"{p.address_line}, {p.city} {p.pincode}",
    )
    return KycSample(
        "K1",
        "Consistent Aadhaar applicant",
        "manual_review (drawn avatar)",
        "aadhaar",
        number,
        _form(p, "aadhaar", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_A, code),
    )


def k2(p: Person, today: date) -> KycSample:
    number = "BQJPV4821K"
    card = CardData(
        "pan",
        "INCOME TAX DEPARTMENT - PAN (SAMPLE)",
        p.full_name,
        p.date_of_birth.replace(year=p.date_of_birth.year - 3),
        p.gender,
        number,
    )
    return KycSample(
        "K2",
        "Date of birth differs from the PAN card",
        "rejected",
        "pan",
        number,
        _form(p, "pan", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_A, code),
    )


def k3(p: Person, today: date) -> KycSample:
    number = "MH1220180047213"
    card = CardData(
        "driving_licence",
        "DRIVING LICENCE (SAMPLE)",
        p.full_name,
        p.date_of_birth,
        p.gender,
        "MH12 20180047213",
        expiry=today + timedelta(days=3650),
        tamper_name=True,
        glare=True,
    )
    return KycSample(
        "K3",
        "Licence with a pasted photo, altered name and glare",
        "manual_review or rejected",
        "driving_licence",
        number,
        _form(p, "driving_licence", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_A, code),
    )


def k4(p: Person, today: date) -> KycSample:
    number = "K4827163"
    card = CardData(
        "passport",
        "PASSPORT - REPUBLIC OF INDIA (SAMPLE)",
        p.full_name,
        p.date_of_birth,
        p.gender,
        number,
        expiry=today + timedelta(days=2400),
    )
    return KycSample(
        "K4",
        "Selfie shows a different person",
        "manual_review (face)",
        "passport",
        number,
        _form(p, "passport", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_B, code),
    )


def k5(p: Person, today: date) -> KycSample:
    number = "XMT4829173"
    card = CardData(
        "voter_id",
        "ELECTION COMMISSION - EPIC (SAMPLE)",
        p.full_name,
        p.date_of_birth,
        p.gender,
        number,
        address=f"{p.city}, {p.state}",
    )
    return KycSample(
        "K5",
        "Selfie shows the wrong gesture",
        "manual_review (liveness)",
        "voter_id",
        number,
        _form(p, "voter_id", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_A, OTHER_GESTURE[code]),
    )


def k6(p: Person, today: date) -> KycSample:
    number = "MH3120150081342"
    card = CardData(
        "driving_licence",
        "DRIVING LICENCE (SAMPLE)",
        p.full_name,
        p.date_of_birth,
        p.gender,
        "MH31 20150081342",
        expiry=today - timedelta(days=200),
    )
    return KycSample(
        "K6",
        "Expired driving licence",
        "rejected",
        "driving_licence",
        number,
        _form(p, "driving_licence", number),
        id_card(card, FACE_A),
        lambda code: selfie(FACE_A, code),
    )


BUILDERS: dict[str, Callable[[Person, date], KycSample]] = {
    "K1": k1,
    "K2": k2,
    "K3": k3,
    "K4": k4,
    "K5": k5,
    "K6": k6,
}
