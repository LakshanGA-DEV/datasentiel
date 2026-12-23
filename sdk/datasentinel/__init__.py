"""DataSentinel: know whether your data is trustworthy before your models depend on it."""

from .client import DataSentinel
from .errors import AnalysisFailed, ApiError, ConnectionFailed, DataSentinelError, WaitTimeout
from .models import Analysis, Contract, Dataset, Decision, Finding, Policy, Profile, Version

__version__ = "1.0.0"

__all__ = [
    "Analysis",
    "AnalysisFailed",
    "ApiError",
    "ConnectionFailed",
    "Contract",
    "DataSentinel",
    "DataSentinelError",
    "Dataset",
    "Decision",
    "Finding",
    "Policy",
    "Profile",
    "Version",
    "WaitTimeout",
]
