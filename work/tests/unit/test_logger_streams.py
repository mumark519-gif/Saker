import io
import logging

from app.core.logger import build_console_handlers


def _run(level: int) -> tuple[str, str]:
    out, err = build_console_handlers()
    out_buf, err_buf = io.StringIO(), io.StringIO()
    out.setStream(out_buf)
    err.setStream(err_buf)
    log = logging.getLogger(f"saker.test.streams.{level}")
    log.propagate = False
    log.setLevel(logging.DEBUG)
    log.handlers = [out, err]
    log.log(level, "GET /v1/work/usage 200 0.02s")
    return out_buf.getvalue(), err_buf.getvalue()


def test_info_goes_to_stdout_only():
    out, err = _run(logging.INFO)
    assert "| INFO | GET /v1/work/usage" in out
    assert err == ""


def test_warning_goes_to_stdout_only():
    out, err = _run(logging.WARNING)
    assert "| WARNING |" in out
    assert err == ""


def test_error_goes_to_stderr_only():
    out, err = _run(logging.ERROR)
    assert out == ""
    assert "| ERROR |" in err


def test_critical_goes_to_stderr_only():
    out, err = _run(logging.CRITICAL)
    assert out == ""
    assert "| CRITICAL |" in err
