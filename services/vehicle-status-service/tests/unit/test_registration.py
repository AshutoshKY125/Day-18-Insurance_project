import pytest

from app.domain.registration import mask_for_logs, normalise, parse
from insurewise_common.errors import ValidationFailedError


@pytest.mark.parametrize(
    ("raw", "number", "state", "rto"),
    [
        ("MH12AB1234", "MH12AB1234", "Maharashtra", "MH12"),
        ("mh 12 ab 1234", "MH12AB1234", "Maharashtra", "MH12"),
        ("MH-12-AB-1234", "MH12AB1234", "Maharashtra", "MH12"),
        ("DL3CAB0001", "DL3CAB0001", "Delhi", "DL3"),
        ("KA01M1234", "KA01M1234", "Karnataka", "KA01"),
        ("TG09AB0042", "TG09AB0042", "Telangana", "TG09"),
        ("TS09AB0042", "TS09AB0042", "Telangana", "TS09"),
        ("22 BH 1234 AA", "22BH1234AA", "Bharat series (all-India)", None),
    ],
)
def test_valid_numbers(raw, number, state, rto):
    reg = parse(raw)
    assert (reg.number, reg.state, reg.rto) == (number, state, rto)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "HELLO",
        "XX12AB1234",  # unknown state code
        "MH12AB0000",  # serial 0000 is never issued
        "MH00AB1234",  # RTO 00 does not exist
        "MH12ABCD1234",  # series too long
        "MH12AB12345",
        "22BH0000AA",
        "MH12AB1234; DROP TABLE vehicles",
        "x" * 21,
    ],
)
def test_invalid_numbers(raw):
    with pytest.raises(ValidationFailedError) as info:
        parse(raw)
    assert info.value.code == "INVALID_REGISTRATION_NUMBER"
    assert info.value.details["examples"]


def test_normalise_and_mask():
    assert normalise(" ka.05-mj 2024 ") == "KA05MJ2024"
    assert mask_for_logs("MH12AB1234") == "MH12****34"
