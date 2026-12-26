"""UI Automation filters must reach the Windows query before its result limit."""
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools import uia


class UIATests(unittest.TestCase):
    def setUp(self):
        self.tools = {}

        def register(fn):
            self.tools[fn.__name__] = fn
            return fn

        uia.register(SimpleNamespace(tool=lambda **kwargs: register))
        self.enterContext(patch.object(uia.pos, "IS_WINDOWS", True))
        self.mouse = self.enterContext(patch.object(uia, "pyautogui", Mock()))
        self.enterContext(patch.object(uia.security, "audit_log"))
        self.run = self.enterContext(patch.object(uia.subprocess, "run"))
        self.run.return_value = SimpleNamespace(stdout='{"elements": []}')

    def test_click_searches_beyond_first_200_controls(self):
        def query(cmd, **kwargs):
            env = kwargs["env"]
            name = env["GEMINI_UIA_NAME"].lower()
            kind = env["GEMINI_UIA_TYPE"].lower()
            rows = [{"type": "Text", "name": "Save", "id": ""}] * 250
            rows.append({"type": "Button", "name": "OK", "id": "saveAs", "cx": 4, "cy": 8})
            matches = [row for row in rows if (not kind or row["type"].lower() == kind)
                       and (name in row["name"].lower() or name in row["id"].lower())]
            return SimpleNamespace(stdout=json.dumps({"elements": matches[:200]}))

        self.run.side_effect = query
        result = self.tools["click_element"](" Sa\x00ve ", control_type=" but\x00ton ")
        self.assertTrue(result.startswith("OK:"), result)
        self.mouse.moveTo.assert_called_once_with(4, 8, duration=0.12)

    def test_inspect_passes_literal_filters_separately_from_script(self):
        name = "User's [draft]"
        with patch.dict(os.environ, {"GEMINI_AGENT_TOKEN": "dummy"}):
            self.tools["inspect_ui"](name_filter=name, control_type="Edit")
        self.assertNotIn(name, self.run.call_args.args[0][-1])
        env = self.run.call_args.kwargs["env"]
        self.assertNotIn("GEMINI_AGENT_TOKEN", env.keys())
        self.assertEqual((env["GEMINI_UIA_NAME"], env["GEMINI_UIA_TYPE"]), (name, "Edit"))

    def test_inspect_normalizes_filters(self):
        for filters, expected in [
            ({}, ("", "")),
            ({"name_filter": None, "control_type": None}, ("", "")),
            ({"name_filter": " Dr\x00aft ", "control_type": " Edi\x00t "}, ("Draft", "Edit")),
        ]:
            with self.subTest(filters=filters):
                self.tools["inspect_ui"](**filters)
                env = self.run.call_args.kwargs["env"]
                self.assertEqual((env["GEMINI_UIA_NAME"], env["GEMINI_UIA_TYPE"]), expected)

    def test_empty_click_name_never_selects_first_result(self):
        self.run.return_value = SimpleNamespace(
            stdout='{"elements":[{"type":"Button","name":"First","cx":1,"cy":2}]}'
        )
        for name in (None, "", "  ", " \x00 "):
            with self.subTest(name=name):
                self.run.reset_mock()
                self.mouse.reset_mock()
                result = self.tools["click_element"](name)
                self.assertTrue(result.startswith("ERROR:"), result)
                self.mouse.moveTo.assert_not_called()
                self.mouse.click.assert_not_called()
                self.run.assert_not_called()

    def test_powershell_filters_before_adding_results(self):
        script = uia._UIA_PS_SCRIPT
        add = script.index("[void]$items.Add(")
        for check in ("if ($env:GEMINI_UIA_TYPE", "if ($env:GEMINI_UIA_NAME"):
            self.assertLess(script.index(check), add)


if __name__ == "__main__":
    unittest.main()
