"""Agent role implementations and model-runtime adapters."""

from .opencode_cli import (
    OpenCodeBudgetExceededError,\n    OpenCodeCLI,
    OpenCodeError,
    OpenCodeProtocolError,
    OpenCodeRunResult,
    OpenCodeTimeoutError,
    OpenCodeUnavailableError,
    parse_json_response,
    parse_jsonl_events,
)
from .opencode_roles import (
    OpenCodeFactorBuilder,
    OpenCodeResearcher,
    OpenCodeResultAnalyst,
    OpenCodeReviewer,
)

__all__ = [
    "OpenCodeBudgetExceededError",\n    "OpenCodeCLI",
    "OpenCodeError",
    "OpenCodeFactorBuilder",
    "OpenCodeProtocolError",
    "OpenCodeResearcher",
    "OpenCodeResultAnalyst",
    "OpenCodeReviewer",
    "OpenCodeRunResult",
    "OpenCodeTimeoutError",
    "OpenCodeUnavailableError",
    "parse_json_response",
    "parse_jsonl_events",
]
