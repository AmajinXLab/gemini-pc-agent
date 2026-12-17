"""Unit tests for tools/word_com.py (14 Live Microsoft Word COM tools)."""

from __future__ import annotations

import base64
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from tools import word_com


class _DummyMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, **kwargs):
        def _decorator(fn):
            self.tools[fn.__name__] = (fn, kwargs)
            return fn

        return _decorator


def _register_tools():
    mcp = _DummyMCP()
    word_com.register(mcp)
    return mcp.tools


def test_register_exposes_all_fourteen_tools_with_expected_annotations():
    tools = _register_tools()
    expected = {
        "word_get_active_document",
        "word_inspect_document",
        "word_append_text",
        "word_replace_text",
        "word_format_paragraph",
        "word_edit_paragraph",
        "word_insert_table",
        "word_insert_list",
        "word_insert_image",
        "word_page_setup",
        "word_set_header_footer",
        "word_manage_toc_and_fields",
        "word_manage_comments",
        "word_insert_page_break",
        "word_export_pdf",
    }
    assert set(tools.keys()) == expected
    assert tools["word_get_active_document"][1]["annotations"].readOnlyHint is True
    assert tools["word_inspect_document"][1]["annotations"].readOnlyHint is True
    for name in expected - {"word_get_active_document", "word_inspect_document"}:
        assert tools[name][1]["annotations"].readOnlyHint is False


def test_hex_to_word_bgr_and_builtin_style_constants():
    assert word_com._hex_to_word_bgr("#1E3A8A") == 0x8A3A1E
    assert word_com._hex_to_word_bgr("FF8800") == 0x0088FF
    assert word_com._hex_to_word_bgr("invalid") is None

    fmt, err = word_com._build_format_dict(style="Heading 1", font_size=14, color="#1E3A8A")
    assert err is None
    assert fmt["style_id"] == -2
    assert "style" not in fmt
    assert fmt["color_bgr"] == 0x8A3A1E


def test_encode_and_parse_json_helpers():
    sample = "Write-Output 'Halo — π'"
    assert base64.b64decode(word_com._encode_ps_script(sample)).decode("utf-16-le") == sample
    assert word_com._parse_json_output("WARN\n{\"ok\": true}\n") == {"ok": True}
    assert word_com._parse_json_output("bad")["ok"] is False


def test_inspect_document_formats_telemetry_and_headings():
    tools = _register_tools()
    fn = tools["word_inspect_document"][0]
    fake_proc = SimpleNamespace(
        stdout=json.dumps(
            {
                "ok": True,
                "name": "Skripsi.docx",
                "full_name": r"C:\Users\Lenovo\Documents\Skripsi.docx",
                "saved": True,
                "pages": 12,
                "words": 3400,
                "lines": 210,
                "paragraphs": 85,
                "sections": 3,
                "tables": 4,
                "inline_images": 2,
                "shapes": 0,
                "tocs": 1,
                "comments": 1,
                "track_revisions": False,
                "headings": [{"index": 1, "level": 1, "text": "BAB 1 PENDAHULUAN"}],
            }
        ),
        stderr="",
        returncode=0,
    )
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", return_value=fake_proc):
        out = fn()
    assert "Pages: 12 | Words: 3400" in out
    assert "[p1] H1: BAB 1 PENDAHULUAN" in out


def test_page_setup_f4_and_margins():
    tools = _register_tools()
    fn = tools["word_page_setup"][0]
    fake_proc = SimpleNamespace(
        stdout=json.dumps({"ok": True, "name": "Skripsi.docx", "sections_updated": 2, "saved": False, "save_warning": ""}),
        stderr="",
        returncode=0,
    )
    with (
        patch.object(word_com.pos, "IS_WINDOWS", True),
        patch.object(subprocess, "run", return_value=fake_proc) as mrun,
        patch.object(word_com.security, "audit_log"),
    ):
        out = fn(paper_size="F4", orientation="portrait", margin_top_cm=3, margin_left_cm=4, margin_bottom_cm=3, margin_right_cm=3)
    assert "OK: updated page setup" in out
    sent = json.loads(mrun.call_args.kwargs["input"])
    assert sent["paper_size_code"] == 41
    assert sent["margin_left_cm"] == 4


def test_insert_list_and_image_and_header_footer():
    tools = _register_tools()
    list_fn = tools["word_insert_list"][0]
    img_fn = tools["word_insert_image"][0]
    hf_fn = tools["word_set_header_footer"][0]

    p_list = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "items_added": 2, "saved": False, "warnings": []}), stderr="", returncode=0)
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", return_value=p_list), patch.object(word_com.security, "audit_log"):
        assert "inserted 2 bullet list item(s)" in list_fn(["A", "B"], list_type="bullet")

    p_img = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "width_pt": 283.5, "height_pt": 180.0, "saved": False, "save_warning": ""}), stderr="", returncode=0)
    with (
        patch.object(word_com.pos, "IS_WINDOWS", True),
        patch.object(word_com.security, "check_path_access", return_value=(True, "")),
        patch.object(subprocess, "run", return_value=p_img),
        patch.object(word_com.security, "audit_log"),
    ):
        assert "OK: inserted image" in img_fn(r"C:\Users\Lenovo\Downloads\img.png", width_cm=10.0, caption="Gambar 1")

    p_hf = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "section": 2, "target": "footer", "saved": False, "save_warning": ""}), stderr="", returncode=0)
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", return_value=p_hf) as mrun, patch.object(word_com.security, "audit_log"):
        assert "OK: updated footer" in hf_fn("footer", section_index=2, add_page_number=True, page_number_style="lower_roman", restart_page_number_at=1)
    sent = json.loads(mrun.call_args.kwargs["input"])
    assert sent["page_number_style_code"] == 2
    assert sent["restart_at"] == 1


def test_toc_fields_comments_and_export_pdf():
    tools = _register_tools()
    toc_fn = tools["word_manage_toc_and_fields"][0]
    cm_fn = tools["word_manage_comments"][0]
    pdf_fn = tools["word_export_pdf"][0]

    p_toc = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "stories_updated": 3, "tocs_updated": 1, "saved": False, "save_warning": ""}), stderr="", returncode=0)
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", return_value=p_toc), patch.object(word_com.security, "audit_log"):
        assert "updated 3 story range(s)" in toc_fn("update_all")

    p_cm = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "count": 1, "comments": [{"index": 1, "author": "AI", "text": "Cek typo", "scope": "halo"}]}), stderr="", returncode=0)
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", return_value=p_cm):
        assert "Cek typo" in cm_fn("list")

    p_pdf = SimpleNamespace(stdout=json.dumps({"ok": True, "name": "D.docx", "output_path": r"C:\Users\Lenovo\Downloads\out.pdf", "exists": True}), stderr="", returncode=0)
    with (
        patch.object(word_com.pos, "IS_WINDOWS", True),
        patch.object(word_com.security, "check_path_access", return_value=(True, "")),
        patch.object(subprocess, "run", return_value=p_pdf),
        patch.object(word_com.security, "audit_log"),
    ):
        assert pdf_fn(r"C:\Users\Lenovo\Downloads\out.pdf").startswith("OK: exported")


def test_non_windows_and_timeout_handling():
    with patch.object(word_com.pos, "IS_WINDOWS", False):
        assert word_com._run_word_com({"action": "inspect"})["ok"] is False
    with patch.object(word_com.pos, "IS_WINDOWS", True), patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="powershell.exe", timeout=35)):
        res = word_com._run_word_com({"action": "inspect"})
        assert res["ok"] is False and "timed out" in res["error"]
