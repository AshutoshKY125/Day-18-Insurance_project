"""The ONLY payment methods this mock gateway accepts: named test methods.

A real card number must never reach this system. Real gateways solve this with
**tokenisation**: the card is typed into the gateway's own secure form, and the merchant
only ever receives a token like "tok_1Nx...". The rules for anyone who does store or
process card numbers (PCI-DSS) are strict and expensive. Our mock skips cards entirely:
the checkout offers buttons that map to these names, each with a fixed outcome, the
same way gateway test modes provide "magic" test cards.
"""

from dataclasses import dataclass
from enum import StrEnum


class TestMethod(StrEnum):
    UPI_SUCCESS = "upi_test_success"
    CARD_SUCCESS = "card_test_success"
    CARD_DECLINED = "card_test_declined"
    CARD_INSUFFICIENT_FUNDS = "card_test_insufficient_funds"


@dataclass(frozen=True)
class Outcome:
    succeeds: bool
    label: str
    failure_code: str | None = None
    failure_message: str | None = None


OUTCOMES: dict[TestMethod, Outcome] = {
    TestMethod.UPI_SUCCESS: Outcome(True, "UPI (test)"),
    TestMethod.CARD_SUCCESS: Outcome(True, "Card (test)"),
    TestMethod.CARD_DECLINED: Outcome(
        False, "Card (test)", "card_declined", "Your bank declined the payment"
    ),
    TestMethod.CARD_INSUFFICIENT_FUNDS: Outcome(
        False, "Card (test)", "insufficient_funds", "Insufficient funds in the account"
    ),
}
