"""OpenCode CLI adapter with strict NDJSON event parsing.

OpenCode is used only to generate structured research artifacts. Deterministic
factor evaluation remains in the Python evaluator and is never delegated here.
"""
from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class OpenCodeError(RuntimeError):
    """Base error raised by the OpenCode runtime adapter."""


class OpenCodeUnavailableError(OpenCodeError):
    """The OpenCode executable is not available."""


class OpenCodeTimeoutError(OpenCodeError):
    """An OpenCode invocation exceeded its configured timeout."""


class OpenCodeProtocolError(OpenCodeError):
    """The CLI output did not match the expected JSONL event protocol."""


class OpenCodeBudgetExceededError(OpenCodeError):
    """The configured maximum number of model invocations was exhausted."""


@dataclass(frozen=True)
class OpenCodeToolCall:
    tool: str
    status: str
    title: str | None = None


@dataclass(frozen=True)
class OpenCodeRunResult:
    text: str
    session_id: str | None
    events: tuple[dict[str, Any], ...]
    tool_calls: tuple[OpenCodeToolCall, ...]
    return_code: int


ProcessRunner = Callable[..., subprocess.CompletedProcess[str]]


def parse_jsonl_events(stdout: str) -> tuple[dict[str, Any], ...]:
    """Parse OpenCode's newline-delimited JSON event stream."""
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(stdout.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise OpenCodeProtocolError(
                f"invalid OpenCode JSONL at line {line_number}: {exc.msg}"
            ) from exc
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise OpenCodeProtocolError(
                f"OpenCode event at line {line_number} must be an object with a type"
            )
        events.append(event)
    return tuple(events)


def _event_text(event: Mapping[str, Any]) -> str | None:
    if event.get("type") != "text":
        return None
    part = event.get("part")
    if not isinstance(part, dict):
        raise OpenCodeProtocolError("text event is missing its part object")
    value = part.get("text")
    if not isinstance(value, str):
        raise OpenCodeProtocolError("text event part.text must be a string")
    return value


def _event_error(event: Mapping[str, Any]) -> str | None:
    if event.get("type") != "error":
        return None
    error = event.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        if isinstance(message, str) and message:
            return message
    if isinstance(error, str) and error:
        return error
    return "OpenCode reported an unspecified error"


class OpenCodeCLI:
    """Invoke OpenCode without a shell and parse its structured event stream.

    Credentials are expected to be configured through OpenCode's own auth
    mechanisms or the caller's environment. This class never accepts or logs
    provider API keys.
    """

    def __init__(
        self,
        executable: str = "opencode",
        model: str | None = None,
        cwd: str | Path | None = None,
        timeout_seconds: int = 300,
        max_output_bytes: int = 2_000_000,
        archived: bool = True,
        runner: ProcessRunner | None = None,
        max_calls: int | None = None,
    ) -> None:
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")
        if max_output_bytes < 1:
            raise ValueError("max_output_bytes must be positive")
        if max_calls is not None and max_calls < 1:
            raise ValueError("max_calls must be positive when provided")
        self.executable = executable
        self.model = model
        self.cwd = Path(cwd).resolve() if cwd is not None else None
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = max_output_bytes
        self.archived = archived
        self._runner = runner or subprocess.run
        self.max_calls = max_calls
        self.call_count = 0
        self.last_result: OpenCodeRunResult | None = None

    def build_command(
        self,
        prompt: str,
        agent: str,
        model: str | None = None,
    ) -> list[str]:
        """Build arguments; prompt is sent through stdin to avoid OS arg limits."""
        if not prompt.strip():
            raise ValueError("prompt must be non-empty")
        if not agent.strip():
            raise ValueError("agent must be non-empty")
        command = [self.executable, "run", "--format", "json", "--agent", agent]
        selected_model = model or self.model
        if selected_model:
            command.extend(["--model", selected_model])
        if self.archived:
            command.append("--archived")
        return command

    def run(
        self,
        prompt: str,
        agent: str,
        model: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> OpenCodeRunResult:
        command = self.build_command(prompt=prompt, agent=agent, model=model)
        self.last_result = None
        if self.max_calls is not None and self.call_count >= self.max_calls:
            raise OpenCodeBudgetExceededError(
                f"model invocation budget exhausted ({self.call_count}/{self.max_calls})"
            )
        self.call_count += 1
        child_env = os.environ.copy()
        if env:
            child_env.update({str(key): str(value) for key, value in env.items()})
        try:
            completed = self._runner(
                command,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(self.cwd) if self.cwd is not None else None,
                env=child_env,
                timeout=self.timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise OpenCodeUnavailableError(
                f"OpenCode executable not found: {self.executable}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise OpenCodeTimeoutError(
                f"OpenCode exceeded {self.timeout_seconds} seconds"
            ) from exc
        except OSError as exc:
            raise OpenCodeError(f"failed to start OpenCode: {exc}") from exc

        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        output_size = len(stdout.encode("utf-8", errors="replace"))
        if output_size > self.max_output_bytes:
            raise OpenCodeProtocolError(
                f"OpenCode output exceeded {self.max_output_bytes} bytes"
            )

        events = parse_jsonl_events(stdout)
        session_ids = {
            event.get("sessionID")
            for event in events
            if isinstance(event.get("sessionID"), str) and event.get("sessionID")
        }
        if len(session_ids) > 1:
            raise OpenCodeProtocolError(
                "one OpenCode invocation emitted events for multiple sessions"
            )
        session_id = next(iter(session_ids), None)

        text_parts = [
            value
            for event in events
            if (value := _event_text(event)) is not None
        ]
        response_text = "".join(text_parts).strip()
        reported_errors = [message for event in events if (message := _event_error(event))]
        if completed.returncode != 0:
            detail = reported_errors[-1] if reported_errors else stderr.strip()
            if not detail:
                detail = f"OpenCode exited with status {completed.returncode}"
            raise OpenCodeError(detail)
        if reported_errors:
            raise OpenCodeError(reported_errors[-1])
        if not response_text:
            raise OpenCodeProtocolError(
                "OpenCode completed without emitting an assistant text event"
            )

        calls: list[OpenCodeToolCall] = []
        for event in events:
            if event.get("type") != "tool_use":
                continue
            part = event.get("part")
            if not isinstance(part, dict):
                continue
            state = part.get("state")
            if not isinstance(state, dict):
                continue
            tool_name = part.get("tool")
            status = state.get("status")
            if isinstance(tool_name, str) and isinstance(status, str):
                title = state.get("title")
                calls.append(
                    OpenCodeToolCall(
                        tool=tool_name,
                        status=status,
                        title=title if isinstance(title, str) else None,
                    )
                )

        self.last_result = OpenCodeRunResult(
            text=response_text,
            session_id=session_id,
            events=events,
            tool_calls=tuple(calls),
            return_code=int(completed.returncode),
        )
        return self.last_result


def parse_json_response(text: str) -> Any:
    """Parse a JSON-only assistant response, optionally wrapped in one code fence."""
    value = text.strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if len(lines) < 3 or not lines[-1].strip().startswith("```"):
            raise OpenCodeProtocolError("assistant response has an unclosed JSON code fence")
        value = "\n".join(lines[1:-1]).strip()
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise OpenCodeProtocolError(
            f"assistant response is not valid JSON: {exc.msg}"
        ) from exc
