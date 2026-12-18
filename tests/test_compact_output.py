"""Regression tests for Batch B-006 (REV-006 / GitHub Issue #2):
Configurable output truncation limits, compact-output mode, and hot-reload.

All tests run against isolated temporary configs/files with zero production delta.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from mcp.types import EmbeddedResource, ImageContent, TextContent, TextResourceContents

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config as cfg
import server as mcp_srv

_PASS = 0
_FAIL = 0


def _check(name: str, cond: bool, detail: str = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"[PASS] {name}" + (f" ({detail})" if detail else ""))
    else:
        _FAIL += 1
        print(f"[FAIL] {name}" + (f" ({detail})" if detail else ""))


def _reset_cfg_cache() -> None:
    cfg._cached_mtime = -1.0
    cfg._cached_data = None


def run_tests() -> int:
    global _PASS, _FAIL
    _PASS = 0
    _FAIL = 0

    # 1. Default schema & config.example.json defaults
    srv_def = cfg.DEFAULT_CONFIG.get("server", {})
    _check(
        "DEFAULT_CONFIG exposes max_output_chars=50000, compact_output=False, compact_output_chars=8000",
        srv_def.get("max_output_chars") == 50000
        and srv_def.get("compact_output") is False
        and srv_def.get("compact_output_chars") == 8000,
        str(srv_def),
    )

    ex_raw = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8-sig"))
    ex_srv = ex_raw.get("server", {})
    _check(
        "config.example.json exposes output guard defaults",
        ex_srv.get("max_output_chars") == 50000
        and ex_srv.get("compact_output") is False
        and ex_srv.get("compact_output_chars") == 8000,
    )

    # 2. Validation & clamping
    v_clamped = cfg._validate(
        copy.deepcopy(
            {
                **cfg.DEFAULT_CONFIG,
                "server": {
                    **srv_def,
                    "max_output_chars": 999999,
                    "compact_output": 1,
                    "compact_output_chars": 100,
                },
            }
        )
    )
    _check(
        "cfg._validate clamps upper/lower bounds and coerces compact_output",
        v_clamped["server"]["max_output_chars"] == 200000
        and v_clamped["server"]["compact_output"] is True
        and v_clamped["server"]["compact_output_chars"] == 500,
        str(v_clamped["server"]),
    )

    v_bad_types = cfg._validate(
        copy.deepcopy(
            {
                **cfg.DEFAULT_CONFIG,
                "server": {
                    **srv_def,
                    "max_output_chars": True,
                    "compact_output_chars": "invalid",
                },
            }
        )
    )
    _check(
        "cfg._validate falls back to safe defaults for bool/invalid types",
        v_bad_types["server"]["max_output_chars"] == 50000
        and v_bad_types["server"]["compact_output_chars"] == 8000,
    )

    # 3. _compact_text noise stripping
    noisy = "\x1b[31mERROR_HEADER\x1b[0m   \r\n\r\n\r\n\t\r\nline two\t  \n\n\n\nTAIL_MARKER"
    compacted = mcp_srv._compact_text(noisy)
    _check(
        "_compact_text strips ANSI, normalizes CRLF, trims trailing spaces, collapses blank lines",
        compacted == "ERROR_HEADER\n\nline two\n\nTAIL_MARKER",
        repr(compacted),
    )

    # 4. _clip normal vs compact head+tail behavior
    under = mcp_srv._clip("hello\r\nworld   \n\n\n\nend", limit=100, compact=False)
    _check("_clip normal mode preserves text <= limit verbatim", under == "hello\r\nworld   \n\n\n\nend")

    over_norm = mcp_srv._clip("X" * 1000, limit=500, compact=False)
    _check(
        "_clip normal mode clips strictly <= limit including marker",
        len(over_norm) <= 500 and "[truncated " in over_norm,
        f"len={len(over_norm)}",
    )

    big_text = ("HEAD_START " + ("a" * 3000) + "\n\n\n\n" + ("b" * 3000) + " TAIL_END")
    clipped_cmp = mcp_srv._clip(big_text, limit=1200, compact=True)
    _check(
        "_clip compact mode keeps head + tail, stays <= limit, includes compact marker",
        clipped_cmp.startswith("HEAD_START ")
        and clipped_cmp.endswith(" TAIL_END")
        and "[compact mode: truncated " in clipped_cmp
        and len(clipped_cmp) <= 1200,
        f"len={len(clipped_cmp)}",
    )

    # 5. Hot-reload via temporary config.json + read_file cache invalidation + _shape_tool_result
    orig_load = cfg.load
    orig_get = cfg.get
    orig_cache = dict(mcp_srv._READ_CACHE)
    try:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            tmp_cfg_path = tdp / "config.json"
            mcp_srv._READ_CACHE.clear()

            def _iso_load(path: Path | None = None, *, force: bool = False):
                target = tmp_cfg_path if path is None or path == cfg.CONFIG_FILE else path
                return orig_load(target, force=force)

            def _iso_get(dotted_key: str, default=None, path: Path | None = None):
                target = tmp_cfg_path if path is None or path == cfg.CONFIG_FILE else path
                return orig_get(dotted_key, default=default, path=target)

            with ExitStack() as stack:
                stack.enter_context(mock.patch.object(cfg, "CONFIG_FILE", tmp_cfg_path))
                stack.enter_context(mock.patch.object(cfg, "load", side_effect=_iso_load))
                stack.enter_context(mock.patch.object(cfg, "get", side_effect=_iso_get))

                # Write initial normal config
                base_cfg = copy.deepcopy(cfg.DEFAULT_CONFIG)
                base_cfg["server"]["max_output_chars"] = 5000
                base_cfg["server"]["compact_output"] = False
                base_cfg["server"]["compact_output_chars"] = 900
                tmp_cfg_path.write_text(json.dumps(base_cfg), encoding="utf-8")
                _reset_cfg_cache()

                lim1, cmp1 = mcp_srv._effective_output_settings()
                _check("Hot-reload initial settings (normal, 5000)", lim1 == 5000 and cmp1 is False)

                sample = tdp / "sample.txt"
                sample_body = "START_OF_FILE\n\n\n\n" + ("M" * 4000) + "\nEND_OF_FILE"
                sample.write_text(sample_body, encoding="utf-8")

                r_norm = mcp_srv.read_file(str(sample))
                _check(
                    "read_file in normal mode returns uncompacted body <= 5000",
                    "START_OF_FILE\n\n\n\n" in r_norm and r_norm.endswith("END_OF_FILE"),
                )

                # Toggle compact_output=True hot without restarting server
                base_cfg["server"]["compact_output"] = True
                tmp_cfg_path.write_text(json.dumps(base_cfg), encoding="utf-8")
                _reset_cfg_cache()

                lim2, cmp2 = mcp_srv._effective_output_settings()
                _check("Hot-reload switched to compact mode (900)", lim2 == 900 and cmp2 is True)

                r_cmp = mcp_srv.read_file(str(sample))
                _check(
                    "read_file hot-reloads to compact mode without stale cache hit",
                    len(r_cmp) <= 900
                    and r_cmp.startswith("START_OF_FILE")
                    and r_cmp.endswith("END_OF_FILE")
                    and "[compact mode: truncated " in r_cmp,
                    f"len={len(r_cmp)}",
                )

                # Line range footer preserved under tight compact limit
                big_lines = "\n".join(f"line_{i}_" + ("Z" * 80) for i in range(1, 80))
                lines_file = tdp / "lines.txt"
                lines_file.write_text(big_lines, encoding="utf-8")
                r_lines = mcp_srv.read_file(str(lines_file), start_line=1, end_line=70)
                _check(
                    "read_file start_line/end_line preserves footer strictly <= compact limit",
                    "[lines 1-70 of 79]" in r_lines and len(r_lines) <= 900,
                    f"len={len(r_lines)}",
                )

                # _shape_tool_result: multi-block TextContent + EmbeddedResource text + ImageContent preservation
                blocks = [
                    TextContent(type="text", text="A" * 1500),
                    EmbeddedResource(
                        type="resource",
                        resource=TextResourceContents(uri="file:///tmp/b.txt", text="B" * 1500),
                    ),
                    ImageContent(type="image", data="AQID", mimeType="image/png"),
                ]
                shaped_blocks = mcp_srv._shape_tool_result("run_command", blocks)
                text_blocks = [b for b in shaped_blocks if getattr(b, "type", None) in ("text", "resource")]
                img_blocks = [b for b in shaped_blocks if getattr(b, "type", None) == "image"]
                total_blk_len = sum(
                    len(b.text) if getattr(b, "type", None) == "text" else len(b.resource.text)
                    for b in text_blocks
                )
                _check(
                    "_shape_tool_result strictly bounds multi-block TextContent/EmbeddedResource <= limit and preserves ImageContent",
                    len(img_blocks) == 1
                    and img_blocks[0].data == "AQID"
                    and total_blk_len <= 900
                    and any(
                        "remaining content blocks omitted" in (b.text if getattr(b, "type", None) == "text" else b.resource.text)
                        for b in text_blocks
                    ),
                    f"total_text_len={total_blk_len}",
                )

                # _shape_tool_result: JSON-structured tools minify safely within budget and bound oversized JSON
                small_bootstrap = json.dumps(
                    {
                        "status": "ok",
                        "rules": "R" * 120,
                        "nested": {"items": [1, 2, 3]},
                    },
                    indent=2,
                )
                shaped_small_json = mcp_srv._shape_tool_result("agent_bootstrap", small_bootstrap)
                parsed_small = json.loads(shaped_small_json)
                _check(
                    "_shape_tool_result minifies in-budget agent_bootstrap JSON in compact mode",
                    "\n" not in shaped_small_json
                    and len(shaped_small_json) <= 900
                    and parsed_small["status"] == "ok",
                    f"len={len(shaped_small_json)}",
                )

                big_bootstrap = json.dumps(
                    {
                        "status": "ok",
                        "rules": "R" * 1500,
                        "nested": {"items": list(range(50))},
                    },
                    indent=2,
                )
                shaped_big_json = mcp_srv._shape_tool_result("agent_bootstrap", big_bootstrap)
                parsed_big = json.loads(shaped_big_json)
                _check(
                    "_shape_tool_result bounds oversized agent_bootstrap JSON to <= limit while preserving valid JSON",
                    len(shaped_big_json) <= 900
                    and parsed_big.get("truncated") is True
                    and "preview" in parsed_big,
                    f"len={len(shaped_big_json)}",
                )

                shaped_tuple = mcp_srv._shape_tool_result(
                    "prompt_list",
                    ([TextContent(type="text", text=small_bootstrap)], {"ok": True}),
                )
                _check(
                    "_shape_tool_result handles (blocks, structured) tuple and preserves valid JSON",
                    isinstance(shaped_tuple, tuple)
                    and len(shaped_tuple[0][0].text) <= 900
                    and json.loads(shaped_tuple[0][0].text)["status"] == "ok"
                    and shaped_tuple[1] == {"ok": True},
                )

                # Dict payloads: pending_approval stays untouched; oversized external dicts get bounded
                pending = {"status": "pending_approval", "approval_id": "apr_1"}
                _check("_shape_tool_result preserves pending_approval dict", mcp_srv._shape_tool_result("run_command", pending) == pending)
                oversized_dict = {"items": "X" * 2500}
                bounded_dict = mcp_srv._shape_tool_result("ext_tool", oversized_dict)
                _check(
                    "_shape_tool_result bounds oversized dict payloads",
                    isinstance(bounded_dict, dict)
                    and bounded_dict.get("status") == "truncated"
                    and len(bounded_dict.get("preview", "")) <= 900,
                )
    finally:
        _reset_cfg_cache()
        mcp_srv._READ_CACHE.clear()
        mcp_srv._READ_CACHE.update(orig_cache)

    # 6. Dashboard Settings HTML & hot-reload RESTART_REQUIRED_PATHS + web/app.js binding
    import admin as admin_mod

    html_src = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    _check(
        "web/index.html exposes max_output_chars, compact_output, and compact_output_chars",
        'name="server.max_output_chars"' in html_src
        and 'name="server.compact_output"' in html_src
        and 'name="server.compact_output_chars"' in html_src
        and "Tool Output &amp; Context Guard" in html_src,
    )
    _check(
        "admin.RESTART_REQUIRED_PATHS excludes hot-reload output guard fields",
        "server.max_output_chars" not in admin_mod.RESTART_REQUIRED_PATHS
        and "server.compact_output" not in admin_mod.RESTART_REQUIRED_PATHS
        and "server.compact_output_chars" not in admin_mod.RESTART_REQUIRED_PATHS,
    )
    app_js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    _check(
        "web/app.js loadConfig/saveConfig handles checkboxes, numeric fields, and blank numeric guard",
        'if (el.type === "checkbox") el.checked = Boolean(v);' in app_js
        and 'if (el.type === "checkbox") val = el.checked;' in app_js
        and 'if (String(el.value).trim() === "") return;' in app_js,
    )

    print(f"SUMMARY: PASS={_PASS} FAIL={_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    sys.exit(run_tests())
