from __future__ import annotations

from typing import Any


class DataSentinelError(Exception):
    """Base class of every error this package raises."""


class ConnectionFailed(DataSentinelError):
    """The server could not be reached."""


class ApiError(DataSentinelError):
    """The server refused the request."""

    def __init__(
        self, status: int, code: str, message: str, request_id: str | None = None, details: Any = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.request_id = request_id
        self.details = details


class AnalysisFailed(DataSentinelError):
    """The analysis ended without a result."""

    def __init__(self, analysis_id: str, status: str, message: str | None) -> None:
        super().__init__(f"Analysis {analysis_id} {status}: {message or 'no reason given'}")
        self.analysis_id = analysis_id
        self.status = status


class WaitTimeout(DataSentinelError):
    """The analysis is still running. It continues on the server."""
