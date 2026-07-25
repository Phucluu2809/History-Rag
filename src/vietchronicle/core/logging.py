"""Logging helpers."""

from __future__ import annotations

import sys
from typing import Any

from loguru import logger

_configured = False


def configure_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    global _configured
    logger.remove()
    logger.add(
        sys.stderr,
        level=level.upper(),
        serialize=json_logs,
        backtrace=False,
        diagnose=False,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {extra[module]} | {message}",
    )
    _configured = True


def get_logger(name: str, **context: Any):
    if not _configured:
        configure_logging()
    return logger.bind(module=name, **context)