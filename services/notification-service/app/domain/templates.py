"""Rendering emails from Jinja2 templates.

Templates live in ``app/templates/email/<name>.txt.j2`` (plain text, always sent) and
``<name>.html.j2`` (HTML version). Keeping wording in template files, not Python
strings, lets the copy be edited without touching code.
"""

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError, select_autoescape

from insurewise_common.errors import ValidationFailedError
from insurewise_common.money import format_inr

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates" / "email"

SUBJECTS = {
    "welcome": "Welcome to InsureWise, {{ name }}",
    "policy_issued": "Your policy {{ policy_number }} is active",
    "payment_receipt": "Payment receipt: {{ amount_paise | inr }}",
    "payment_failed": "Your payment did not go through",
    "order_cancelled": "Your order {{ order_ref }} was cancelled",
    "refund_processed": "Refund of {{ amount_paise | inr }} processed",
    "claim_received": "We received your claim {{ claim_ref }}",
    "claim_approved": "Your claim {{ claim_ref }} is approved",
    "claim_rejected": "Decision on your claim {{ claim_ref }}",
}


def _build_environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        # Escape <, >, & in HTML templates so a name like "<script>" is shown, not run.
        # Plain-text templates must NOT be escaped (they would show &lt; literally).
        autoescape=select_autoescape(enabled_extensions=("html.j2",), default=False),
        # A missing variable is an ERROR, not a silently empty "Dear ," email.
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["inr"] = lambda paise: format_inr(int(paise))
    return env


ENV = _build_environment()


def render(template: str, data: dict) -> tuple[str, str, str]:
    """Return (subject, text body, html body), or raise 422 if data is missing."""
    try:
        subject = ENV.from_string(SUBJECTS[template]).render(**data)
        text = ENV.get_template(f"{template}.txt.j2").render(**data)
        html = ENV.get_template(f"{template}.html.j2").render(**data)
    except TemplateError as exc:
        raise ValidationFailedError(
            "Template data is incomplete.",
            code="TEMPLATE_DATA_MISSING",
            details={"template": template, "problem": str(exc)},
        ) from exc
    return subject.strip(), text.strip() + "\n", html
