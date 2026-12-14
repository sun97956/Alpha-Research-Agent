import json
import subprocess

import pytest

from alpha_research.agents.opencode_cli import (
    OpenCodeBudgetExceededError,
    OpenCodeCLI,
    OpenCodeError,
    OpenCodeProtocolError,
    parse_json_response,
    parse_jsonl_events,
)


def stream_event(event_type, **fields):
    return json.dumps({"type": event_type, **fields})


def test_opencode_cli_sends_prompt_on_stdin_and_parses_text_events():
    stdout = "\n".join(
        [
            stream_event("step_start", timestamp=1, sessionID="ses-001", part={}),
            stream_event("text", timestamp=2, sessionID="ses-001", part={"text": '{"ok":'}),
            stream_event("text", timestamp=3, sessionID="ses-001", part={"text": "true}"}),
            stream_event(
                "tool_use",
                timestamp=4,
                sessionID="ses-001",
                part={
                    "tool": "read",
                    "state": {"status": "completed", "title": "Read permitted context"},
                },
            ),
        ]
    )
    calls = []

    def fake_runner(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout, "")

    cli = OpenCodeCLI(
        executable="opencode-test",
        model="provider/model",
        cwd=".",
        runner=fake_runner,
    )
    result = cli.run(prompt="Generate JSON", agent="quant-researcher")

    command, kwargs = calls[0]
    assert command[:4] == ["opencode-test", "run", "--format", "json"]
    assert command[command.index("--agent") + 1] == "quant-researcher"
    assert command[command.index("--model") + 1] == "provider/model"
    assert "--archived" in command
    assert kwargs["input"] == "Generate JSON"
    assert kwargs["capture_output"] is True
    assert result.text == '{"ok":true}'
    assert result.session_id == "ses-001"
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].tool == "read"


def test_opencode_cli_rejects_nonzero_exit():
    def fake_runner(command, **kwargs):
        return subprocess.CompletedProcess(
            command,
            1,
            stream_event(
                "error",
                timestamp=1,
                sessionID="ses-err",
                error={"type": "unknown", "message": "provider authentication failed"},
            ),
            "",
        )

    cli = OpenCodeCLI(runner=fake_runner)
    with pytest.raises(OpenCodeError, match="authentication"):
        cli.run("prompt", "quant-researcher")


def test_opencode_cli_rejects_malformed_jsonl():
    def fake_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, '{"type":', "")

    with pytest.raises(OpenCodeProtocolError, match="invalid OpenCode JSONL"):
        OpenCodeCLI(runner=fake_runner).run("prompt", "quant-researcher")


def test_opencode_cli_rejects_multiple_sessions():
    stdout = "\n".join(
        [
            stream_event("text", sessionID="ses-1", part={"text": "a"}),
            stream_event("text", sessionID="ses-2", part={"text": "b"}),
        ]
    )

    def fake_runner(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, stdout, "")

    with pytest.raises(OpenCodeProtocolError, match="multiple sessions"):
        OpenCodeCLI(runner=fake_runner).run("prompt", "quant-researcher")


def test_parse_json_response_accepts_plain_json_and_code_fence():
    fence = chr(96) * 3
    assert parse_json_response('{"x": 1}') == {"x": 1}
    fenced = fence + "json\n" + '{"x": 1}' + "\n" + fence
    assert parse_json_response(fenced) == {"x": 1}


def test_parse_jsonl_events_requires_event_type():
    with pytest.raises(OpenCodeProtocolError, match="with a type"):
        parse_jsonl_events('{"timestamp": 1}')



def test_opencode_cli_enforces_global_invocation_budget():
    calls = []

    def fake_runner(command, **kwargs):
        calls.append(command)
        stdout = stream_event(
            "text",
            timestamp=len(calls),
            sessionID=f"session-{len(calls)}",
            part={"text": '{"ok": true}'},
        )
        return subprocess.CompletedProcess(command, 0, stdout, "")

    cli = OpenCodeCLI(runner=fake_runner, max_calls=2)
    cli.run("first", "quant-researcher")
    cli.run("second", "factor-builder")

    assert cli.call_count == 2
    assert len(calls) == 2
    with pytest.raises(OpenCodeBudgetExceededError, match="2/2"):
        cli.run("third", "factor-reviewer")
    assert cli.call_count == 2
    assert len(calls) == 2


def test_opencode_cli_rejects_non_positive_invocation_budget():
    with pytest.raises(ValueError, match="max_calls must be positive"):
        OpenCodeCLI(max_calls=0)
