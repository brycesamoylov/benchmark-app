"""Structured logging setup for the API service."""

import logging
import sys


class KeyValueFormatter(logging.Formatter):
    """Formats log records as `key=value` pairs for easy parsing/grepping."""

    def format(self, record: logging.LogRecord) -> str:
        base = (
            f'time="{self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z")}" '
            f"level={record.levelname} "
            f"logger={record.name} "
            f'message="{record.getMessage()}"'
        )
        if record.exc_info:
            base += f"\n{self.formatException(record.exc_info)}"
        return base


def configure_logging(level: str = "INFO") -> None:
    """Configure the root logger to emit structured, single-line records to stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(KeyValueFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
