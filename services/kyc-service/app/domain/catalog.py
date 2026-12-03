"""What an e-KYC application contains: ID types, liveness prompts, lifecycle.

ID numbers are personal data. Aadhaar numbers in particular may only be kept MASKED (UIDAI
rules): we store the last four digits and a keyed hash (to spot one ID used by several
accounts), never the full number.
"""

import re
from dataclasses import dataclass
from enum import StrEnum


class IdType(StrEnum):
    AADHAAR = "aadhaar"
    PAN = "pan"
    DRIVING_LICENCE = "driving_licence"
    PASSPORT = "passport"
    VOTER_ID = "voter_id"


@dataclass(frozen=True)
class IdSpec:
    label: str
    pattern: str  # the number's shape, checked before anything is stored
    example: str
    has_expiry: bool


ID_TYPES: dict[IdType, IdSpec] = {
    IdType.AADHAAR: IdSpec("Aadhaar card", r"^\d{12}$", "1234 5678 9012", False),
    IdType.PAN: IdSpec("PAN card", r"^[A-Z]{5}\d{4}[A-Z]$", "ABCDE1234F", False),
    IdType.DRIVING_LICENCE: IdSpec("Driving licence", r"^[A-Z]{2}\d{13}$", "MH1220190031874", True),
    IdType.PASSPORT: IdSpec("Passport", r"^[A-Z]\d{7}$", "K1234567", True),
    IdType.VOTER_ID: IdSpec("Voter ID (EPIC)", r"^[A-Z]{3}\d{7}$", "ABC1234567", False),
}

#: Random gestures for the live selfie. A photo of a photo, or an old picture, is unlikely
#: to show the exact gesture asked for a few seconds earlier.
LIVENESS_CHALLENGES: dict[str, str] = {
    "two_fingers": "Hold up two fingers (a V sign) next to your face",
    "thumbs_up": "Show a thumbs-up next to your face",
    "open_palm": "Show your open palm next to your face",
    "touch_ear": "Touch your left ear with your hand",
    "three_fingers": "Hold up three fingers next to your face",
}


class KycStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"  # the AI verification is running
    VERIFIED = "verified"
    MANUAL_REVIEW = "manual_review"
    REJECTED = "rejected"


STATUS_LABELS: dict[KycStatus, str] = {
    KycStatus.DRAFT: "Not submitted yet",
    KycStatus.SUBMITTED: "Checking your documents",
    KycStatus.VERIFIED: "Verified",
    KycStatus.MANUAL_REVIEW: "Being reviewed by our team",
    KycStatus.REJECTED: "Not verified",
}

#: Which statuses can move to which (one table, like the order and claim state machines).
TRANSITIONS: dict[KycStatus, frozenset[KycStatus]] = {
    KycStatus.DRAFT: frozenset({KycStatus.SUBMITTED}),
    KycStatus.SUBMITTED: frozenset(
        {KycStatus.VERIFIED, KycStatus.MANUAL_REVIEW, KycStatus.REJECTED}
    ),
    KycStatus.MANUAL_REVIEW: frozenset(
        {KycStatus.VERIFIED, KycStatus.REJECTED, KycStatus.SUBMITTED}
    ),
    KycStatus.VERIFIED: frozenset(),
    KycStatus.REJECTED: frozenset(),
}

FILE_KINDS = ("id_front", "id_back", "selfie")


def normalise_id_number(raw: str) -> str:
    """Upper-case and drop spaces and dashes ("1234 5678 9012" -> "123456789012")."""
    return re.sub(r"[\s-]", "", raw.upper())


def id_number_valid(id_type: IdType, number: str) -> bool:
    """The (normalised) number has the shape of this ID type."""
    return re.match(ID_TYPES[id_type].pattern, number) is not None


def mask(number: str) -> str:
    """ "123456789012" -> "XXXXXXXX9012" (only the last four characters stay visible)."""
    return "X" * max(0, len(number) - 4) + number[-4:]
