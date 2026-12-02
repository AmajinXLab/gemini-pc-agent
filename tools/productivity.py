"""Productivity tools: notifications (F-304), memory (F-306), clipboard history/image (F-307)."""

from __future__ import annotations

import json
import subprocess
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from mcp.server.fastmcp import Image
from mcp.types import ToolAnnotations
from PIL import ImageGrab

import config as cfg
import security

BASE_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = BASE_DIR / "logs"
SHOTS_DIR = BASE_DIR / "shots"
CLIP_HISTORY_FILE = LOGS_DIR / "clipboard-history.json"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True)


def _memory_path() -> Path:
    name = str(cfg.get("features.memory_file", "memory.md") or "memory.md")
    return BASE_DIR / Path(name).name


def record_clipboard_entry(text: str, source: str = "clipboard") -> None:
    if not text or not cfg.get("features.clipboard_history", True):
        return
    items = security._read_json_retry(CLIP_HISTORY_FILE, [])
    if not isinstance(items, list):
        items = []
    preview = text[:2000]
    if items and items[-1].get("text") == preview:
        return
    items.append(
        {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "source": source,
            "length": len(text),
            "text": preview,
        }
    )
    try:
        security._write_json_atomic(CLIP_HISTORY_FILE, items[-50:])
    except OSError:
        pass


def send_windows_toast(title: str, message: str) -> tuple[bool, str]:
    safe_title = title.replace("'", "''")[:120]
    safe_msg = message.replace("'", "''")[:400]
    ps_script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
        "$t = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
        "$nodes = $t.GetElementsByTagName('text'); "
        f"$nodes.Item(0).AppendChild($t.CreateTextNode('{safe_title}')) > $null; "
        f"$nodes.Item(1).AppendChild($t.CreateTextNode('{safe_msg}')) > $null; "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($t); "
        "$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Gemini PC Agent'); "
        "$notifier.Show($toast)"
    )
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode == 0:
        return True, "Windows toast sent"
    return False, (proc.stderr or proc.stdout or f"exit={proc.returncode}").strip()


def send_notification(title: str, message: str, channel: str = "auto") -> tuple[bool, str]:
    provider = channel.lower()
    if provider == "auto":
        provider = str(cfg.get("features.notifications.provider", "windows") or "windows").lower()
        if provider == "none":
            provider = "windows"

    if provider == "windows":
        return send_windows_toast(title, message)

    if provider == "ntfy":
        topic = str(cfg.get("features.notifications.topic", "") or "").strip()
        if not topic:
            return False, "ntfy topic is not configured in config.json (features.notifications.topic)"
        url = topic if topic.startswith("http") else f"https://ntfy.sh/{topic}"
        req = urllib.request.Request(
            url,
            data=message.encode("utf-8"),
            headers={"Title": title},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status < 300, f"ntfy status={resp.status}"

    return False, f"Unsupported notification channel: {provider}"


def register(mcp) -> None:
    @mcp.tool(annotations=RW, structured_output=False)
    def notify_user(
        title: str,
        message: str,
        channel: Literal["auto", "windows", "ntfy"] = "auto",
    ) -> str:
        """Send a desktop notification (Windows Toast or ntfy) to alert the user."""
        security.audit_log("notify_user", f"channel={channel} title={title!r}")
        try:
            ok, detail = send_notification(title, message, channel=channel)
            return f"OK: {detail}" if ok else f"ERROR: {detail}"
        except Exception as exc:
            return f"ERROR: {exc}"

    @mcp.tool(annotations=RO, structured_output=False)
    def memory_read() -> str:
        """Read persistent cross-session memory (`memory.md`) about user preferences and projects."""
        mp = _memory_path()
        if not mp.exists():
            return "(memory.md is empty — use memory_write to save preferences or project notes)"
        return mp.read_text(encoding="utf-8", errors="replace")

    @mcp.tool(annotations=RW, structured_output=False)
    def memory_write(content: str, append: bool = True) -> str:
        """Save or append persistent notes into `memory.md` so future Gemini sessions remember context."""
        mp = _memory_path()
        security.audit_log("memory_write", f"append={append} chars={len(content)}")
        if append and mp.exists():
            existing = mp.read_text(encoding="utf-8", errors="replace")
            sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
            mp.write_text(existing + sep + content, encoding="utf-8")
        else:
            mp.write_text(content, encoding="utf-8")
        return f"OK: {'appended to' if append else 'wrote'} {mp.name} ({len(content)} chars)"

    @mcp.tool(annotations=RO, structured_output=False)
    def clipboard_history(limit: int = 15) -> str:
        """Read recent clipboard text history captured by the agent."""
        items = security._read_json_retry(CLIP_HISTORY_FILE, [])
        if not isinstance(items, list) or not items:
            return "(clipboard history empty)"
        rows = [
            f"[{i['timestamp']}] ({i.get('length', 0)} chars) {str(i.get('text', '')).replace(chr(10), ' ')[:140]}"
            for i in reversed(items[-max(1, min(limit, 50)) :])
        ]
        return "\n".join(rows)

    @mcp.tool(annotations=RO, structured_output=False)
    def clipboard_image() -> Image:
        """Capture an image currently stored on the Windows clipboard so you can see it."""
        grabbed = ImageGrab.grabclipboard()
        if grabbed is None or isinstance(grabbed, list):
            raise RuntimeError("No bitmap image currently on the Windows clipboard.")
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        out = SHOTS_DIR / f"clip_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        grabbed.save(out, format="PNG")
        return Image(path=str(out), format="png")
