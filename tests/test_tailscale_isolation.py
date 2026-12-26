#!/usr/bin/env python3
"""Isolated regression suite for Milestone M1 — Tailscale Port Isolation (INC-001).

Uses strictly fixture JSON payloads and injected mock CLI runners. Never invokes
a live `tailscale` binary or mutates live system Tailscale configuration.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import admin
import config as cfg
import tailscale_manager as tsm
import watchdog

_RESULTS: list[bool] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    _RESULTS.append(bool(cond))
    tag = "PASS" if cond else "FAIL"
    suffix = f" ({detail})" if detail else ""
    print(f"[{tag}] {name}{suffix}")


class MockTailscaleRunner:
    """In-memory mock for Tailscale CLI commands (`serve/funnel status --json`, apply, off)."""

    def __init__(self, serve_json: dict | None = None, dns_name: str = "pc.tailnet.ts.net.") -> None:
        self.serve_json = copy.deepcopy(serve_json or {"Web": {}, "AllowFunnel": {}})
        self.dns_name = dns_name
        self.calls: list[list[str]] = []
        self.mutating_calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **_kwargs) -> SimpleNamespace:
        self.calls.append(list(cmd))
        # cmd looks like [ts_bin, subcommand, ...]
        args = cmd[1:]
        if args == ["serve", "status", "--json"] or args == ["funnel", "status", "--json"]:
            return SimpleNamespace(returncode=0, stdout=json.dumps(self.serve_json), stderr="")
        if args == ["status", "--json"]:
            payload = {"BackendState": "Running", "Self": {"DNSName": self.dns_name}}
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")

        self.mutating_calls.append(list(cmd))
        sub = args[0] if args else ""
        if sub in ("serve", "funnel"):
            https_port = 443
            off_mode = "off" in args
            target = ""
            for a in args[1:]:
                if a.startswith("--https="):
                    https_port = int(a.split("=", 1)[1])
                elif a not in ("--bg", "off"):
                    target = a
            key = f"{self.dns_name.rstrip('.')}:{https_port}"
            if off_mode:
                if sub == "funnel":
                    self.serve_json.setdefault("AllowFunnel", {}).pop(key, None)
                else:
                    self.serve_json.setdefault("Web", {}).pop(key, None)
                    self.serve_json.setdefault("AllowFunnel", {}).pop(key, None)
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            # Apply `--bg --https=<port> <target>`
            if target and "://" not in target:
                target = f"http://{target}"
            self.serve_json.setdefault("Web", {})[key] = {
                "Handlers": {"/": {"Proxy": target}}
            }
            self.serve_json.setdefault("AllowFunnel", {})[key] = (sub == "funnel")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        return SimpleNamespace(returncode=1, stdout="", stderr=f"unexpected cmd: {cmd}")


def _fixture_opencode_on_443(is_funnel: bool = True) -> dict:
    return {
        "Web": {
            "pc.tailnet.ts.net:443": {
                "Handlers": {"/": {"Proxy": "http://127.0.0.1:4096"}}
            }
        },
        "AllowFunnel": {
            "pc.tailnet.ts.net:443": is_funnel
        },
    }


def main() -> int:
    print("=" * 64)
    print("TAILSCALE PORT ISOLATION REGRESSION SUITE (M1 / INC-001)")
    print("=" * 64)

    # 1. Existing OpenCode mapping on port 443 remains untouched
    runner = MockTailscaleRunner(_fixture_opencode_on_443(is_funnel=True))
    res = tsm.safe_apply_tunnel(
        "tailscale",
        https_port=443,
        target_port=8767,
        expose="public",
        force_overwrite=False,
        runner=runner,
    )
    check("AC1: OpenCode on 443 triggers safe abort", (not res["ok"]) and res["action"] == "aborted_conflict", str(res.get("action")))
    check("AC1: Zero mutating Tailscale commands emitted", runner.mutating_calls == [], str(runner.mutating_calls))
    check("AC1: Suggests free ports [8443, 10000]", res.get("available_ports") == [8443, 10000], str(res.get("available_ports")))
    check("AC1: OpenCode mapping still intact on 443", runner.serve_json["Web"]["pc.tailnet.ts.net:443"]["Handlers"]["/"]["Proxy"] == "http://127.0.0.1:4096")

    # 2. Existing private Serve mapping is never converted into public Funnel
    priv_runner = MockTailscaleRunner(_fixture_opencode_on_443(is_funnel=False))
    res_priv = tsm.safe_apply_tunnel(
        "tailscale",
        https_port=443,
        target_port=8767,
        expose="public",
        force_overwrite=True,  # even with force_overwrite=True, foreign private Serve is protected!
        runner=priv_runner,
    )
    check(
        "AC2: Foreign private Serve on 443 protected even with force_overwrite=True",
        (not res_priv["ok"]) and res_priv["action"] == "aborted_private_serve_protected",
        str(res_priv.get("action")),
    )
    check("AC2: No mutation against private Serve mapping", priv_runner.mutating_calls == [])

    # Own private Serve is also NOT escalated to Funnel without force_overwrite=True
    own_priv = MockTailscaleRunner({
        "Web": {"pc.tailnet.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8767"}}}},
        "AllowFunnel": {"pc.tailnet.ts.net:8443": False},
    })
    res_own_priv = tsm.safe_apply_tunnel(
        "tailscale", https_port=8443, target_port=8767, expose="public", force_overwrite=False, runner=own_priv
    )
    check("AC2b: Own private Serve not escalated without force_overwrite", (not res_own_priv["ok"]) and own_priv.mutating_calls == [])

    # 3. Free 8443 configures with exact flags and formats public-url accurately
    res_8443 = tsm.safe_apply_tunnel(
        "tailscale",
        https_port=8443,
        target_port=8767,
        expose="public",
        force_overwrite=False,
        runner=runner,
    )
    expected_cmd = ["tailscale", "funnel", "--bg", "--https=8443", "127.0.0.1:8767"]
    check("AC3: Free 8443 applied cleanly", res_8443["ok"] and res_8443["action"] == "applied")
    check("AC3: Exact --https=8443 127.0.0.1:8767 command used", expected_cmd in runner.mutating_calls, str(runner.mutating_calls))
    check("AC3: Public URL includes :8443", res_8443.get("public_url") == "https://pc.tailnet.ts.net:8443", str(res_8443.get("public_url")))
    check("AC3: OpenCode on 443 still untouched alongside agent 8443", "http://127.0.0.1:4096" in json.dumps(runner.serve_json))
    check("AC3: is_agent_tunnel_configured verifies exact port/target", tsm.is_agent_tunnel_configured("tailscale", https_port=8443, target_port=8767, expose="public", runner=runner))
    check("AC3: is_agent_tunnel_configured rejects port 443 owned by OpenCode", not tsm.is_agent_tunnel_configured("tailscale", https_port=443, target_port=8767, expose="public", runner=runner))

    # 4. Conflicting 8443 aborts safely without modifying existing service
    conflict_8443 = MockTailscaleRunner({
        "Web": {
            "pc.tailnet.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:4096"}}},
            "pc.tailnet.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:5050"}}},
        },
        "AllowFunnel": {"pc.tailnet.ts.net:443": True, "pc.tailnet.ts.net:8443": True},
    })
    res_c8443 = tsm.safe_apply_tunnel("tailscale", https_port=8443, target_port=8767, expose="public", force_overwrite=False, runner=conflict_8443)
    check("AC4: Conflicting 8443 triggers safe abort", (not res_c8443["ok"]) and res_c8443["action"] == "aborted_conflict")
    check("AC4: Suggests only free port [10000]", res_c8443.get("available_ports") == [10000], str(res_c8443.get("available_ports")))
    check("AC4: Zero mutations on conflicting 8443", conflict_8443.mutating_calls == [])

    # 5. All permitted ports (443, 8443, 10000) occupied -> safe failure
    full_runner = MockTailscaleRunner({
        "Web": {
            "pc.tailnet.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:4096"}}},
            "pc.tailnet.ts.net:8443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:5050"}}},
            "pc.tailnet.ts.net:10000": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:9000"}}},
        },
        "AllowFunnel": {"pc.tailnet.ts.net:443": True, "pc.tailnet.ts.net:8443": True, "pc.tailnet.ts.net:10000": True},
    })
    res_full = tsm.safe_apply_tunnel("tailscale", https_port=10000, target_port=8767, expose="public", force_overwrite=False, runner=full_runner)
    check("AC5: All permitted ports occupied fails safely", (not res_full["ok"]) and res_full["status"]["all_ports_occupied"] is True)
    check("AC5: No available ports left", res_full.get("available_ports") == [] and full_runner.mutating_calls == [])

    # 6. Agent restart (idempotent check + watchdog integration) preserves unrelated mappings
    before_muts = len(runner.mutating_calls)
    res_restart = tsm.safe_apply_tunnel("tailscale", https_port=8443, target_port=8767, expose="public", force_overwrite=False, runner=runner)
    check("AC6: Restart finds owned_match -> already_configured", res_restart["ok"] and res_restart["action"] == "already_configured")
    check("AC6: Zero redundant CLI mutations on restart", len(runner.mutating_calls) == before_muts)

    with tempfile.TemporaryDirectory() as ac6_tmp:
        ac6_logs = Path(ac6_tmp) / "logs"
        ac6_logs.mkdir(parents=True, exist_ok=True)
        with patch.object(watchdog, "LOGS", ac6_logs), \
             patch.object(watchdog, "LOG_FILE", ac6_logs / "watchdog.log"), \
             patch.object(watchdog, "_tailscale_bin", return_value="tailscale"), \
             patch("tailscale_manager.subprocess.run", side_effect=runner):
            ok_wd = watchdog.tailscale_funnel_configured(expose="public", https_port=8443, target_port=8767)
            check("AC6b: watchdog.tailscale_funnel_configured checks exact port/target", ok_wd is True)
            bad_wd = watchdog.tailscale_funnel_configured(expose="public", https_port=443, target_port=8767)
            check("AC6b: watchdog rejects OpenCode 443 as agent tunnel", bad_wd is False)
            watchdog.spawn_tunnel("tailscale", 8767, 8767, expose="public", https_port=443, force_overwrite=False)
            check("AC6c: watchdog.spawn_tunnel aborts safely on 443 conflict without mutating", len(runner.mutating_calls) == before_muts)

    # 7. Safe teardown removes ONLY agent-owned mappings and never emits reset
    td_foreign = tsm.safe_teardown_tunnel("tailscale", https_port=443, target_port=8767, runner=runner)
    check("AC7: Teardown on 443 skips foreign OpenCode mapping", td_foreign["ok"] and td_foreign["action"] == "skipped_not_owned")
    check("AC7: OpenCode 443 remains intact after teardown attempt", "pc.tailnet.ts.net:443" in runner.serve_json["Web"])

    td_own = tsm.safe_teardown_tunnel("tailscale", https_port=8443, target_port=8767, runner=runner)
    check("AC7: Teardown on 8443 removes agent-owned mapping", td_own["ok"] and td_own["action"] == "torn_down")
    check("AC7: Agent 8443 removed cleanly", "pc.tailnet.ts.net:8443" not in runner.serve_json["Web"])
    check("AC7: OpenCode 443 still intact after agent 8443 teardown", "pc.tailnet.ts.net:443" in runner.serve_json["Web"])
    check(
        "AC7: Zero `reset` commands ever issued",
        not any("reset" in cmd for cmd in runner.calls + runner.mutating_calls),
    )

    # 8. URL formatting & config validation
    check("URL: port 443 omits :443", tsm.format_public_url("pc.tailnet.ts.net.", 443) == "https://pc.tailnet.ts.net")
    check("URL: port 8443 includes :8443", tsm.format_public_url("pc.tailnet.ts.net:8443", 8443) == "https://pc.tailnet.ts.net:8443")
    check("URL: port 10000 includes :10000", tsm.format_public_url("pc.tailnet.ts.net", 10000) == "https://pc.tailnet.ts.net:10000")

    base_cfg = copy.deepcopy(cfg.DEFAULT_CONFIG)
    check("CFG: default https_port == 443", base_cfg["tunnel"]["https_port"] == 443)
    check("CFG: default force_overwrite == False", base_cfg["tunnel"]["force_overwrite"] is False)
    for valid_p in (443, 8443, 10000):
        c_test = copy.deepcopy(base_cfg)
        c_test["tunnel"]["https_port"] = valid_p
        validated = cfg._validate(c_test)
        check(f"CFG: accepts valid https_port={valid_p}", validated["tunnel"]["https_port"] == valid_p)

    for bad_p in (9999, 80, True):
        c_bad = copy.deepcopy(base_cfg)
        c_bad["tunnel"]["https_port"] = bad_p
        raised = False
        try:
            cfg._validate(c_bad)
        except ValueError:
            raised = True
        check(f"CFG: rejects invalid https_port={bad_p!r}", raised)

    # 9. Admin integration & routes
    check("ADMIN: RESTART_REQUIRED_PATHS contains tunnel.https_port", "tunnel.https_port" in admin.RESTART_REQUIRED_PATHS)
    check("ADMIN: RESTART_REQUIRED_PATHS contains tunnel.force_overwrite", "tunnel.force_overwrite" in admin.RESTART_REQUIRED_PATHS)
    check("ADMIN: tunnel.expose is hot-reloaded (not in RESTART_REQUIRED_PATHS)", "tunnel.expose" not in admin.RESTART_REQUIRED_PATHS)
    app = admin.build_app()
    inner_app = getattr(app, "app", app)
    route_paths = {getattr(r, "path", "") for r in getattr(inner_app, "routes", [])}
    check("ADMIN: /api/tunnel/status route registered", "/api/tunnel/status" in route_paths, str(sorted(p for p in route_paths if "tunnel" in p)))

    # 10. Issue #8 regression: watchdog hot-reloads tunnel.expose & admin syncs runtime.json
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_root = Path(tmpdir)
        tmp_cfg_path = tmp_root / "config.json"
        orig_cfg_file = cfg.CONFIG_FILE
        orig_load = cfg.load
        orig_save = cfg.save
        orig_mtime = cfg._cached_mtime
        orig_data = cfg._cached_data
        try:
            cfg.CONFIG_FILE = tmp_cfg_path
            cfg._cached_mtime = None
            cfg._cached_data = None

            initial_cfg = copy.deepcopy(cfg.DEFAULT_CONFIG)
            initial_cfg["tunnel"]["expose"] = "private"
            orig_save(initial_cfg, tmp_cfg_path)
            watchdog.sync_runtime_from_config(base_dir=tmp_root)

            mtime0 = watchdog._config_mtime()
            cur = {"expose": "private", "https_port": 443, "target": 8767, "force_overwrite": False}
            m_same, u_same, ch_same = watchdog.reload_tunnel_config_if_changed(mtime0, cur)
            check("WATCHDOG: unchanged config.json mtime does not reload", (not ch_same) and u_same == cur and m_same == mtime0)

            updated_cfg = copy.deepcopy(initial_cfg)
            updated_cfg["tunnel"]["expose"] = "public"
            orig_save(updated_cfg, tmp_cfg_path)
            # Ensure mtime advances even on coarse-granularity filesystems
            os.utime(tmp_cfg_path, (mtime0 + 2.0, mtime0 + 2.0))

            m_new, u_new, ch_new = watchdog.reload_tunnel_config_if_changed(mtime0, cur)
            rt_data = json.loads((tmp_root / "logs" / "runtime.json").read_text(encoding="utf-8"))
            check(
                "WATCHDOG: reload_tunnel_config_if_changed detects expose private->public and syncs runtime.json",
                ch_new and u_new["expose"] == "public" and rt_data.get("expose") == "public",
                f"changed={ch_new}, new={u_new.get('expose')}, rt={rt_data.get('expose')}",
            )

            _, _, ch_after = watchdog.reload_tunnel_config_if_changed(m_new, u_new)
            check("WATCHDOG: subsequent poll with same mtime returns changed=False", not ch_after)

            # Verify admin api_config_put syncs runtime.json without requiring restart for tunnel.expose
            from starlette.testclient import TestClient

            with (
                patch.object(cfg, "load", lambda path=tmp_cfg_path, *, force=False: orig_load(tmp_cfg_path, force=force)),
                patch.object(cfg, "save", lambda data, path=tmp_cfg_path: orig_save(data, tmp_cfg_path)),
                patch.object(admin, "_require_auth", return_value=None),
                patch.object(admin, "_audit"),
            ):
                client = TestClient(admin.build_app())
                resp = client.put("/api/config", json={"tunnel": {"expose": "private"}})
                body = resp.json()
                rt_after_put = json.loads((tmp_root / "logs" / "runtime.json").read_text(encoding="utf-8"))
                check(
                    "ADMIN: PUT /api/config tunnel.expose=private syncs runtime.json with restart_required=False",
                    resp.status_code == 200 and body.get("ok") is True and body.get("restart_required") is False and rt_after_put.get("expose") == "private",
                    f"status={resp.status_code}, restart_required={body.get('restart_required')}, rt_expose={rt_after_put.get('expose')}",
                )

                # Issue #13(a) regression: partial PUT /api/config must preserve omitted fields
                # and allow explicit wholesale replacement of map keys like tool_policy.
                seeded_cfg = copy.deepcopy(orig_load(tmp_cfg_path, force=True))
                seeded_cfg["tunnel"]["expose"] = "public"
                seeded_cfg["auth"]["public_base_url"] = "https://pc.tailnet.ts.net"
                seeded_cfg["security"]["active_profile"] = "full_control"
                seeded_cfg["security"]["default_policy"] = "deny"
                seeded_cfg["security"]["access_scope"] = {
                    "mode": "full",
                    "allowed_projects": ["/tmp/demo"],
                    "allowed_apps": ["code"],
                    "restrict_global_gui": False,
                }
                seeded_cfg["security"]["tool_policy"] = {"run_command": "allow"}
                orig_save(seeded_cfg, tmp_cfg_path)

                r_partial = client.put("/api/config", json={"security": {"default_policy": "allow"}})
                r_get_cfg = client.get("/api/config")
                after_partial = orig_load(tmp_cfg_path, force=True)
                get_json = r_get_cfg.json()
                check(
                    "ISSUE #13(a): partial PUT /api/config preserves tunnel/auth/profile/scope/tool_policy",
                    r_partial.status_code == 200
                    and after_partial["security"]["default_policy"] == "allow"
                    and after_partial["tunnel"]["expose"] == "public"
                    and after_partial["auth"]["public_base_url"] == "https://pc.tailnet.ts.net"
                    and after_partial["security"]["active_profile"] == "full_control"
                    and after_partial["security"]["access_scope"]["mode"] == "full"
                    and after_partial["security"]["tool_policy"] == {"run_command": "allow"}
                    and r_get_cfg.status_code == 200
                    and get_json.get("security", {}).get("default_policy") == "allow",
                    f"expose={after_partial['tunnel']['expose']} pub={after_partial['auth']['public_base_url']}",
                )

                r_clear_map = client.put("/api/config", json={"security": {"tool_policy": {}}})
                after_clear = orig_load(tmp_cfg_path, force=True)
                check(
                    "ISSUE #13(a): explicit tool_policy={} clears map without dropping tunnel.expose",
                    r_clear_map.status_code == 200
                    and after_clear["security"]["tool_policy"] == {}
                    and after_clear["tunnel"]["expose"] == "public",
                    f"tool_policy={after_clear['security']['tool_policy']} expose={after_clear['tunnel']['expose']}",
                )

            # Verify Cloudflare Quick Tunnel command, stale log truncation, URL sync, and mode-aware state
            cf_logs = tmp_root / "logs"
            cf_logs.mkdir(parents=True, exist_ok=True)
            (cf_logs / "tunnel.log").write_text("https://old-stale-sub.trycloudflare.com\n", encoding="utf-8")
            (cf_logs / "tunnel.err.log").write_text("stale err\n", encoding="utf-8")
            captured_cf_cmds: list[list[str]] = []

            class _FakePopen:
                pid = 77777

                def poll(self):
                    return None

            def _fake_cf_popen(cmd, **kwargs):
                captured_cf_cmds.append(list(cmd))
                for k in ("stdout", "stderr"):
                    s = kwargs.get(k)
                    if s is not None and hasattr(s, "close"):
                        s.close()
                return _FakePopen()

            with (
                patch.object(watchdog, "LOGS", cf_logs),
                patch.object(watchdog, "LOG_FILE", cf_logs / "watchdog.log"),
                patch.object(watchdog, "BASE", tmp_root),
                patch.object(watchdog, "_LAST_SYNCED_CF_URL", None),
            ):
                with (
                    patch.object(watchdog, "_cloudflared_bin", return_value="/usr/bin/cloudflared"),
                    patch.object(watchdog.subprocess, "Popen", side_effect=_fake_cf_popen),
                ):
                    p_cf = watchdog.spawn_tunnel("cloudflare", 8767, 8767)
                cf_cmd = captured_cf_cmds[-1] if captured_cf_cmds else []
                check(
                    "CLOUDFLARE: spawn_tunnel uses --protocol http2, 127.0.0.1, and truncates stale tunnel logs",
                    p_cf is not None
                    and "--protocol" in cf_cmd
                    and "http2" in cf_cmd
                    and "http://127.0.0.1:8767" in cf_cmd
                    and (cf_logs / "tunnel.log").read_text(encoding="utf-8") == "",
                    f"cmd={cf_cmd}",
                )
                (cf_logs / "tunnel.err.log").write_text(
                    "INF +--------------------------------------+\nINF | https://fresh-quick-99.trycloudflare.com |\n",
                    encoding="utf-8",
                )
                synced = watchdog.sync_cloudflare_public_url(cf_logs, tmp_root, token="tok123", auth_mode="oauth")
                state_cf = json.loads((cf_logs / "state.json").read_text(encoding="utf-8"))
                pub_path = tmp_root / "public-url.txt"
                pub_txt = pub_path.read_text(encoding="utf-8").strip()
                pub_mode_ok = True if os.name == "nt" else ((pub_path.stat().st_mode & 0o777) == 0o600)
                check(
                    "CLOUDFLARE: sync_cloudflare_public_url writes fresh URL (0600 on POSIX) to public-url.txt and state.json",
                    synced == "https://fresh-quick-99.trycloudflare.com"
                    and pub_txt == "https://fresh-quick-99.trycloudflare.com/mcp"
                    and pub_mode_ok
                    and state_cf.get("mode") == "cloudflare"
                    and state_cf.get("url") == "https://fresh-quick-99.trycloudflare.com",
                    f"synced={synced}, pub={pub_txt}, mode_ok={pub_mode_ok}, state={state_cf}",
                )

            stale_state = tmp_root / "logs" / "state.json"
            stale_state.write_text(json.dumps({"mode": "tailscale", "url": "https://old.ts.net"}), encoding="utf-8")
            missing_url_file = tmp_root / "missing-public-url.txt"
            with (
                patch.object(admin, "STATE_FILE", stale_state),
                patch.object(admin, "URL_FILE", missing_url_file),
                patch.object(cfg, "load", lambda path=tmp_cfg_path, *, force=False: {**orig_load(tmp_cfg_path, force=force), "tunnel": {"mode": "cloudflare", "expose": "private", "https_port": 443}}),
            ):
                check(
                    "ADMIN: _public_base_url ignores mismatched tailscale state.json when tunnel.mode=cloudflare",
                    admin._public_base_url() is None,
                    f"got={admin._public_base_url()}",
                )
        finally:
            cfg.CONFIG_FILE = orig_cfg_file
            cfg._cached_mtime = orig_mtime
            cfg._cached_data = orig_data

    print()
    passed = sum(_RESULTS)
    total = len(_RESULTS)
    print(f"TOTAL: {passed}/{total} passed")
    return 0 if all(_RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
