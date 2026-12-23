"""Errors the engine raises on purpose. Messages are safe to show to users."""

from __future__ import annotations


class EngineError(Exception):
    """Base class. ``code`` is stable and machine-readable."""

    code = "engine_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code


class IngestionError(EngineError):
    code = "ingestion_error"


class LimitExceededError(IngestionError):
    code = "limit_exceeded"


class ContractError(EngineError):
    code = "contract_error"


class ExpressionError(ContractError, ValueError):
    code = "expression_error"


class AnalysisError(EngineError):
    code = "analysis_error"
