"""Logging helpers with a dependency-safe local fallback."""

from __future__ import annotations

import logging
import sys
from typing import Any

try:
    from loguru import logger as _loguru_logger
except ModuleNotFoundError:  # pragma: no cover - exercised only in minimal envs.
    _loguru_logger = None

_configured = False


class _BraceLogger:
    """Small Loguru-style adapter used only when Loguru is not installed."""

    def __init__(self, name: str, context: dict[str, Any] | None = None) -> None:
        self._logger = logging.getLogger(name)
        self._context = context or {}

    def bind(self, **context: Any) -> _BraceLogger:
        """Return a logger carrying additional structured context."""

        return _BraceLogger(
            self._logger.name,
            {**self._context, **context},
        )

    def _emit(self, level: int, message: str, *args: Any) -> None:
        rendered = message.format(*args)
        if self._context:
            rendered = f"{rendered} | context={self._context}"
        self._logger.log(level, rendered)

    def debug(self, message: str, *args: Any) -> None:
        """Log one debug message using Loguru brace formatting."""

        self._emit(logging.DEBUG, message, *args)

    def info(self, message: str, *args: Any) -> None:
        """Log one informational message using Loguru brace formatting."""

        self._emit(logging.INFO, message, *args)

    def warning(self, message: str, *args: Any) -> None:
        """Log one warning using Loguru brace formatting."""

        self._emit(logging.WARNING, message, *args)

    def error(self, message: str, *args: Any) -> None:
        """Log one error using Loguru brace formatting."""

        self._emit(logging.ERROR, message, *args)

    def exception(self, message: str, *args: Any) -> None:
        """Log one exception with the active traceback."""

        rendered = message.format(*args)
        self._logger.exception(rendered)


def configure_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    """Configure the preferred Loguru sink or a minimal stdlib fallback."""

    global _configured
    if _loguru_logger is not None:
        _loguru_logger.remove()
        _loguru_logger.add(
            sys.stderr,
            level=level.upper(),
            serialize=json_logs,
            backtrace=False,
            diagnose=False,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
                "<level>{level}</level> | {extra[module]} | {message}"
            ),
        )
    else:
        logging.basicConfig(
            level=getattr(logging, level.upper(), logging.INFO),
            stream=sys.stderr,
            force=True,
        )
    _configured = True


def get_logger(name: str, **context: Any) -> Any:
    """Return a module-bound logger without making import-time I/O calls."""

    if not _configured:
        configure_logging()
    if _loguru_logger is not None:
        return _loguru_logger.bind(module=name, **context)
    return _BraceLogger(name, {"module": name, **context})
