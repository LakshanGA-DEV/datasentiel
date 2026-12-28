"""DataSentinel: know whether your data is trustworthy before your models depend on it."""

from ._version import __version__
from .client import DataSentinel
from .errors import AnalysisFailed, ApiError, ConnectionFailed, DataSentinelError, WaitTimeout
from .models import Analysis, CleaningPlan, Contract, Dataset, Decision, Finding, Policy, Profile, Version

__all__ = [
    "Analysis",
    "AnalysisFailed",
    "ApiError",
    "CleaningPlan",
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
    "__version__",
]
