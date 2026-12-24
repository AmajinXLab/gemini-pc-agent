"""UI Automation filters must reach the Windows query before its result limit."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tools import uia


@pytest.fixture
def ui(monkeypatch):
    tools = {}

    def register(fn):
        tools[fn.__name__] = fn
        return fn

    uia.register(SimpleNamespace(tool=lambda **kwargs: register))
    monkeypatch.setattr(uia.pos, "IS_WINDOWS", True)
    monkeypatch.setattr(uia, "pyautogui", Mock())
    monkeypatch.setattr(uia.security, "audit_log", Mock())
    return tools


def test_click_searches_beyond_first_200_controls(ui, monkeypatch):
    def query(cmd, **kwargs):
        env = kwargs.get("env", {})
        name = env.get("GEMINI_UIA_NAME", "").lower()
        kind = env.get("GEMINI_UIA_TYPE", "").lower()
        rows = [{"type": "Text", "name": "Save", "id": ""}] * 250
        rows.append({"type": "Button", "name": "OK", "id": "saveAs", "cx": 4, "cy": 8})
        matches = [row for row in rows if (not kind or row["type"].lower() == kind)
                   and (name in row["name"].lower() or name in row["id"].lower())]
        return SimpleNamespace(stdout=json.dumps({"elements": matches[:200]}))

    monkeypatch.setattr(uia.subprocess, "run", query)
    result = ui["click_element"](" Save ", control_type=" button ")
    assert result.startswith("OK:")
    uia.pyautogui.moveTo.assert_called_once_with(4, 8, duration=0.12)


def test_inspect_passes_literal_filters_separately_from_script(ui, monkeypatch):
    run = Mock(return_value=SimpleNamespace(stdout='{"elements": []}'))
    monkeypatch.setattr(uia.subprocess, "run", run)
    name = "User's [draft]"
    ui["inspect_ui"](name_filter=name, control_type="Edit")
    assert name not in run.call_args.args[0][-1]
    env = run.call_args.kwargs["env"]
    assert (env["GEMINI_UIA_NAME"], env["GEMINI_UIA_TYPE"]) == (name, "Edit")
    ui["inspect_ui"]()
    env = run.call_args.kwargs["env"]
    assert (env["GEMINI_UIA_NAME"], env["GEMINI_UIA_TYPE"]) == ("", "")
