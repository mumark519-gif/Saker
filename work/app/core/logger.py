import logging
import os
import sys

LOG_FOLDER = "logs"
os.makedirs(LOG_FOLDER, exist_ok=True)

LOG_FORMAT = "%(asctime)s | %(levelname)s | %(message)s"


class _BelowError(logging.Filter):
    """Lets through only records below ERROR (DEBUG, INFO, WARNING)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno < logging.ERROR


def build_console_handlers() -> list[logging.Handler]:
    """Ordinary lines go to stdout and errors to stderr.

    Railway (like most log collectors) marks every stderr line as an error, so
    writing request lines there made every request look like a failure.
    """
    formatter = logging.Formatter(LOG_FORMAT)

    out = logging.StreamHandler(sys.stdout)
    out.setLevel(logging.DEBUG)
    out.addFilter(_BelowError())
    out.setFormatter(formatter)

    err = logging.StreamHandler(sys.stderr)
    err.setLevel(logging.ERROR)
    err.setFormatter(formatter)

    return [out, err]


logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.FileHandler("logs/falcon.log"),
        *build_console_handlers(),
    ],
)

logger = logging.getLogger("FalconAI")
