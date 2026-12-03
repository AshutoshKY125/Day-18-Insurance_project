"""From the model's reading of the images to a decision, in plain, testable code.

The vision model only REPORTS what it sees (fields printed on the ID, glare, signs of
tampering, whether the faces look alike, whether the gesture was made). Everything that
decides the outcome is here:

* **cross-validation**: the declared details against the fields read from the ID;
* **objective failures** (wrong document, different date of birth or ID number, expired
  document, unreadable photo, under 18) -> ``rejected``, with a reason the customer can act on;
* **judgement calls** (face similarity, liveness gesture, possible tampering, ID reused by
  another account) -> ``manual_review``: a person decides. A model must not reject someone
  because it thinks two faces differ;
* everything passes -> ``verified``.
"""

from dataclasses import asdict, dataclass
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Any, Literal

from app.domain.catalog import ID_TYPES, IdType, KycStatus, normalise_id_number

Status = Literal["pass", "warn", "fail"]

NAME_MATCH = 0.85  # similarity ratio for "same name" (handles initials, small typos)
NAME_DOUBT = 0.60  # below this the names are clearly different
FACE_MATCH_MIN = 70  # model similarity (0-100) needed for a confident face match
ADULT_AGE = 18
FAIL_WEIGHT = 35
WARN_WEIGHT = 12


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    status: Status
    detail: str
    customer_reason: str = ""  # shown to the customer when this check fails

    def as_dict(self) -> dict[str, str]:
        out = asdict(self)
        out.pop("customer_reason")
        return out


def _words(name: str) -> str:
    return " ".join(sorted(name.lower().replace(".", " ").split()))


def name_similarity(a: str, b: str) -> float:
    """Order-insensitive similarity ("Verma Asha" ~ "Asha Verma")."""
    return SequenceMatcher(None, _words(a), _words(b)).ratio()


DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y")


def _date(value: Any) -> date | None:
    """ISO, or the Indian day-first formats printed on IDs (12/05/1980, 12-05-1980...)."""
    text = str(value or "").strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def run_checks(
    *,
    declared: dict[str, Any],
    id_last4: str,
    challenge_code: str,
    ai: dict[str, Any],
    quality: dict[str, dict[str, Any]],
    duplicate_accounts: int,
    today: date,
) -> list[Check]:
    """All checks, in the order an officer reads them.

    ``declared``: what the customer typed. ``id_last4``: last 4 of the declared ID number
    (the full number is never stored). ``ai``: the model's structured output. ``quality``:
    local image metrics per file kind.
    """
    doc = ai.get("document", {})
    face = ai.get("face", {})
    live = ai.get("liveness", {})
    id_type = IdType(declared["id_type"])
    out: list[Check] = []
    add = out.append

    dob = _date(declared["date_of_birth"])
    if dob and age_on(dob, today) < ADULT_AGE:
        add(
            Check(
                "adult",
                "Applicant is 18 or older",
                "fail",
                f"Age {age_on(dob, today)}.",
                "You must be 18 or older to complete KYC.",
            )
        )

    detected = doc.get("detected_type")
    if detected == id_type.value:
        add(
            Check(
                "document_type",
                "Document is the declared ID type",
                "pass",
                f"Looks like a {ID_TYPES[id_type].label}.",
            )
        )
    elif detected in (None, "unreadable"):
        add(
            Check(
                "document_type",
                "Document is the declared ID type",
                "fail",
                "The ID could not be read.",
                "We could not read your ID. Please upload a clear, complete photo.",
            )
        )
    else:
        add(
            Check(
                "document_type",
                "Document is the declared ID type",
                "fail",
                f"Declared {ID_TYPES[id_type].label}; the image looks like: {detected}.",
                f"The photo does not look like a {ID_TYPES[id_type].label}.",
            )
        )

    if doc.get("has_face_photo") is False:  # every accepted ID type carries a photo
        add(
            Check(
                "id_photo",
                "ID shows a photo of the holder",
                "fail",
                "No face photo found on the ID.",
                "Your ID photo must show your picture clearly.",
            )
        )

    extracted_name = doc.get("full_name")
    if extracted_name:
        ratio = name_similarity(declared["full_name"], extracted_name)
        status: Status = (
            "pass" if ratio >= NAME_MATCH else "warn" if ratio >= NAME_DOUBT else "fail"
        )
        add(
            Check(
                "name_match",
                "Name matches the ID",
                status,
                f"Typed '{declared['full_name']}', ID shows '{extracted_name}' "
                f"({ratio:.0%} similar).",
                "The name you entered does not match your ID.",
            )
        )
    else:
        add(Check("name_match", "Name matches the ID", "warn", "No name could be read."))

    id_dob = _date(doc.get("date_of_birth"))
    if id_dob:
        same = id_dob == dob
        add(
            Check(
                "dob_match",
                "Date of birth matches the ID",
                "pass" if same else "fail",
                f"Typed {dob}, ID shows {id_dob}.",
                "The date of birth you entered does not match your ID.",
            )
        )
    else:
        add(
            Check(
                "dob_match",
                "Date of birth matches the ID",
                "warn",
                "No date of birth could be read.",
            )
        )

    read_number = normalise_id_number(doc.get("id_number") or "")
    read_last4 = "".join(c for c in read_number if c.isalnum())[-4:]
    if read_last4:
        same = read_last4.upper() == id_last4.upper()
        add(
            Check(
                "id_number_match",
                "ID number matches",
                "pass" if same else "fail",
                f"Typed ...{id_last4}, ID shows ...{read_last4}.",
                "The ID number you entered does not match your ID.",
            )
        )
    else:
        add(Check("id_number_match", "ID number matches", "warn", "No ID number could be read."))

    gender = doc.get("gender")
    if gender and gender.lower()[0] != declared["gender"][0]:
        add(
            Check(
                "gender_match",
                "Gender matches the ID",
                "warn",
                f"Typed {declared['gender']}, ID shows {gender}.",
            )
        )

    if ID_TYPES[id_type].has_expiry:
        expiry = _date(doc.get("expiry_date"))
        if expiry and expiry < today:
            add(
                Check(
                    "not_expired",
                    "ID is not expired",
                    "fail",
                    f"Expired on {expiry}.",
                    "Your ID has expired. Please use a valid ID.",
                )
            )
        elif expiry:
            add(Check("not_expired", "ID is not expired", "pass", f"Valid until {expiry}."))
        else:
            add(Check("not_expired", "ID is not expired", "warn", "No expiry date could be read."))

    severe = [k for k in ("glare", "blur") if doc.get(k) == "severe"]
    local = [w for kind, q in quality.items() for w in quality_warnings(q, kind)]
    if severe:
        add(
            Check(
                "image_quality",
                "ID photo is clear",
                "fail",
                f"Severe {' and '.join(severe)} on the ID.",
                "Your ID photo has too much glare or blur. Please retake it in even light.",
            )
        )
    elif local or doc.get("glare") == "minor" or doc.get("blur") == "minor":
        add(
            Check(
                "image_quality",
                "ID photo is clear",
                "warn",
                "; ".join(local) or "Minor glare or blur.",
            )
        )
    else:
        add(Check("image_quality", "ID photo is clear", "pass", "No glare or blur problems."))

    if doc.get("tampering_suspected"):
        signs = "; ".join(doc.get("tampering_signs") or []) or "no details"
        add(Check("tampering", "No signs of tampering", "warn", f"Possible tampering: {signs}."))
    else:
        add(Check("tampering", "No signs of tampering", "pass", "None seen."))
    if doc.get("is_screen_or_photocopy"):
        add(
            Check(
                "original_document",
                "Photo of the original ID",
                "warn",
                "Looks like a screen, printout or photocopy of the ID.",
            )
        )

    comparison, similarity = face.get("comparison"), int(face.get("similarity") or 0)
    if comparison == "match" and similarity >= FACE_MATCH_MIN:
        add(
            Check(
                "face_match",
                "Selfie matches the ID photo",
                "pass",
                f"Model: match ({similarity}/100).",
            )
        )
    else:
        add(
            Check(
                "face_match",
                "Selfie matches the ID photo",
                "warn",
                f"Model: {comparison or 'no answer'} ({similarity}/100). "
                f"{face.get('notes') or ''}".strip(),
            )
        )

    seen = live.get("gesture_seen")
    add(
        Check(
            "liveness_gesture",
            "Selfie shows the requested gesture",
            "pass" if seen and seen == challenge_code else "warn",
            f"Asked for {challenge_code or '-'}, model saw {seen or 'no answer'}. "
            f"{live.get('notes') or ''}".strip(),
        )
    )
    if live.get("single_real_person") != "yes":
        add(
            Check(
                "real_person",
                "One real person in the selfie",
                "warn",
                f"Model: {live.get('single_real_person') or 'no answer'}.",
            )
        )

    if duplicate_accounts:
        add(
            Check(
                "duplicate_id",
                "ID not used by another account",
                "warn",
                f"The same ID number is on {duplicate_accounts} other account(s).",
            )
        )
    return out


def quality_warnings(q: dict[str, Any], kind: str) -> list[str]:
    label = kind.replace("_", " ")
    words = {
        "too_dark": "too dark",
        "too_bright": "too bright",
        "glare": "glare",
        "blurry": "blurry",
    }
    return [f"{label} {w}" for k, w in words.items() if q.get(k)]


def decide(checks: list[Check]) -> tuple[KycStatus, int, list[str]]:
    """(status, risk score 0-100, customer reasons)."""
    fails = [c for c in checks if c.status == "fail"]
    warns = [c for c in checks if c.status == "warn"]
    risk = min(100, FAIL_WEIGHT * len(fails) + WARN_WEIGHT * len(warns))
    if fails:
        return KycStatus.REJECTED, risk, [c.customer_reason or c.detail for c in fails]
    if warns:
        return KycStatus.MANUAL_REVIEW, risk, []
    return KycStatus.VERIFIED, risk, []
