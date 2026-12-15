import os
import time
import uuid

import pytest

from app.services import pty_sessions


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell test")
def test_late_subscriber_receives_earlier_output():
    session = pty_sessions.create_session(user_id=uuid.uuid4(), project_id=uuid.uuid4(), shell="/bin/sh")
    try:
        pty_sessions.write_stdin(session.id, b"echo saker-ready\n")
        deadline = time.time() + 5
        while b"saker-ready" not in bytes(session._scrollback) and time.time() < deadline:
            time.sleep(0.05)
        received: list[bytes] = []
        pty_sessions.subscribe(session.id, received.append)
        assert b"saker-ready" in b"".join(received)
    finally:
        pty_sessions.close_session(session.id)


def test_closing_the_panel_detaches_and_the_shell_keeps_running():
    import time

    session = pty_sessions.create_session(user_id=uuid.uuid4(), project_id=uuid.uuid4(), shell="/bin/sh")
    try:
        seen: list[bytes] = []
        pty_sessions.subscribe(session.id, seen.append)
        pty_sessions.unsubscribe(session.id, seen.append)
        assert pty_sessions.get_session(session.id).alive and session.detached_at is not None
        assert pty_sessions.reap_detached(now=time.time() + 60) == 0  # reopened within the hour: still there
        pty_sessions.subscribe(session.id, seen.append)  # reopening clears the clock
        assert session.detached_at is None
        pty_sessions.unsubscribe(session.id, seen.append)
        assert pty_sessions.reap_detached(now=time.time() + pty_sessions.DETACHED_TTL + 5) >= 1
        assert pty_sessions.get_session(session.id) is None
    finally:
        pty_sessions.close_session(session.id)
