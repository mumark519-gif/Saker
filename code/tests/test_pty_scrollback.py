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
