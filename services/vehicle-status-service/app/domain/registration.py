"""Indian vehicle registration numbers: normalise, validate, explain.

Formats accepted:
* Standard: state (2 letters) + RTO number (1-2 digits) + series (0-3 letters) + 4 digits,
  e.g. ``MH12AB1234``, ``DL3CAB0001``, ``KA01M1234``.
* Bharat (BH) series, for people who move between states: year (2 digits) + ``BH`` +
  4 digits + 1-2 letters, e.g. ``22BH1234AA``.

People type numbers in many ways (``mh 12 ab 1234``, ``MH-12-AB-1234``), so we normalise
before validating. Stored values are always the normalised form.
"""

import re
from dataclasses import dataclass

from insurewise_common.errors import ValidationFailedError

STATE_NAMES: dict[str, str] = {
    "AN": "Andaman and Nicobar Islands",
    "AP": "Andhra Pradesh",
    "AR": "Arunachal Pradesh",
    "AS": "Assam",
    "BR": "Bihar",
    "CG": "Chhattisgarh",
    "CH": "Chandigarh",
    "DD": "Dadra and Nagar Haveli and Daman and Diu",
    "DL": "Delhi",
    "GA": "Goa",
    "GJ": "Gujarat",
    "HP": "Himachal Pradesh",
    "HR": "Haryana",
    "JH": "Jharkhand",
    "JK": "Jammu and Kashmir",
    "KA": "Karnataka",
    "KL": "Kerala",
    "LA": "Ladakh",
    "LD": "Lakshadweep",
    "MH": "Maharashtra",
    "ML": "Meghalaya",
    "MN": "Manipur",
    "MP": "Madhya Pradesh",
    "MZ": "Mizoram",
    "NL": "Nagaland",
    "OD": "Odisha",
    "PB": "Punjab",
    "PY": "Puducherry",
    "RJ": "Rajasthan",
    "SK": "Sikkim",
    "TG": "Telangana",
    "TN": "Tamil Nadu",
    "TR": "Tripura",
    "TS": "Telangana",  # older Telangana code, still on many vehicles
    "UK": "Uttarakhand",
    "UP": "Uttar Pradesh",
    "WB": "West Bengal",
}

_STANDARD = re.compile(r"^([A-Z]{2})(\d{1,2})([A-Z]{0,3})(\d{4})$")
_BHARAT = re.compile(r"^(\d{2})BH(\d{4})([A-Z]{1,2})$")
_SEPARATORS = re.compile(r"[\s\-.]+")
MAX_INPUT_LENGTH = 20


@dataclass(frozen=True, slots=True)
class Registration:
    number: str  # normalised, e.g. "MH12AB1234"
    state: str  # e.g. "Maharashtra" or "Bharat series (all-India)"
    rto: str | None  # e.g. "MH12"; None for BH series


def _invalid(message: str) -> ValidationFailedError:
    return ValidationFailedError(
        message,
        code="INVALID_REGISTRATION_NUMBER",
        details={"examples": ["MH12AB1234", "DL3CAB0001", "22BH1234AA"]},
    )


def normalise(raw: str) -> str:
    """``" mh-12 ab.1234 "`` -> ``"MH12AB1234"``."""
    return _SEPARATORS.sub("", raw).upper()


def parse(raw: str) -> Registration:
    """Normalise and validate, or raise ``ValidationFailedError`` with a helpful message."""
    if not raw or len(raw) > MAX_INPUT_LENGTH:
        raise _invalid("Enter a registration number like MH12AB1234.")
    number = normalise(raw)

    if match := _BHARAT.fullmatch(number):
        if match.group(2) == "0000":
            raise _invalid("The last four digits cannot be 0000.")
        return Registration(number=number, state="Bharat series (all-India)", rto=None)

    match = _STANDARD.fullmatch(number)
    if match is None:
        raise _invalid("That doesn't look like an Indian registration number.")
    state_code, rto_digits, _series, serial = match.groups()
    if state_code not in STATE_NAMES:
        raise _invalid(f"'{state_code}' is not an Indian state or union-territory code.")
    if serial == "0000" or int(rto_digits) == 0:
        raise _invalid("That registration number is not valid.")
    return Registration(
        number=number, state=STATE_NAMES[state_code], rto=f"{state_code}{rto_digits}"
    )


def mask_for_logs(number: str) -> str:
    """``MH12AB1234`` -> ``MH12****34``: enough to debug, not enough to identify."""
    return number[:4] + "*" * max(len(number) - 6, 0) + number[-2:]
