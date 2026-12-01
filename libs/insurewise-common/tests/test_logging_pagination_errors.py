import json
import logging

import pytest
from pydantic import ValidationError

from insurewise_common.context import reset_request_id, set_request_id
from insurewise_common.errors import ConflictError, NotFoundError, error_body
from insurewise_common.logging_setup import JsonFormatter
from insurewise_common.pagination import Page, PageParams


def _record(msg="hello", **extra):
    record = logging.LogRecord("test.logger", logging.INFO, __file__, 1, msg, None, None)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_json_formatter_basic_fields():
    out = json.loads(JsonFormatter("svc").format(_record()))
    assert out["service"] == "svc"
    assert out["level"] == "INFO"
    assert out["message"] == "hello"
    assert out["logger"] == "test.logger"
    assert out["ts"].endswith("+00:00")
    assert "request_id" not in out


def test_json_formatter_includes_context_request_id_and_extras():
    token = set_request_id("rid-42")
    try:
        out = json.loads(JsonFormatter("svc").format(_record(user_id=7)))
    finally:
        reset_request_id(token)
    assert out["request_id"] == "rid-42"
    assert out["user_id"] == 7


def test_json_formatter_includes_exception():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", None, sys.exc_info())
    out = json.loads(JsonFormatter("svc").format(record))
    assert "ValueError: boom" in out["exception"]


def test_configure_logging_routes_everything_to_one_json_handler(capsys):
    from insurewise_common.logging_setup import configure_logging

    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        configure_logging("svc", "debug")
        assert root.level == logging.DEBUG
        assert len(root.handlers) == 1
        assert isinstance(root.handlers[0].formatter, JsonFormatter)
        assert logging.getLogger("uvicorn").propagate is True
        assert logging.getLogger("uvicorn.access").level == logging.WARNING

        logging.getLogger("app.test").info("hi", extra={"order_id": 9})
        line = capsys.readouterr().out.strip().splitlines()[-1]
        assert json.loads(line)["order_id"] == 9
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)


def test_page_params_offset_and_limits():
    assert PageParams(page=3, page_size=10).offset == 20
    with pytest.raises(ValidationError):
        PageParams(page=0)
    with pytest.raises(ValidationError):
        PageParams(page_size=101)


def test_page_computes_pages():
    page = Page[int](items=[1, 2], total=21, page=1, page_size=10)
    assert page.model_dump()["pages"] == 3
    assert Page[int](items=[], total=0, page=1, page_size=10).pages == 0


def test_error_envelope_and_overrides():
    exc = NotFoundError("Policy not found", code="POLICY_NOT_FOUND", details={"id": 5})
    assert exc.status_code == 404
    body = error_body(exc.code, exc.message, exc.details, "rid")
    assert body == {
        "error": {
            "code": "POLICY_NOT_FOUND",
            "message": "Policy not found",
            "details": {"id": 5},
            "request_id": "rid",
        }
    }
    # Overriding code on one instance must not change the class default.
    assert ConflictError().code == "CONFLICT"
    assert NotFoundError().code == "NOT_FOUND"
