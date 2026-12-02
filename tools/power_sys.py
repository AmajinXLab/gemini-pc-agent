"""Power, battery, audio volume, and lock-screen tools (F-404)."""

from __future__ import annotations

import ctypes
from typing import Literal

from mcp.types import ToolAnnotations

import security

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
KEYEVENTF_KEYUP = 0x0002


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


def _press_vk(vk: int, times: int = 1) -> None:
    u32 = ctypes.windll.user32
    for _ in range(max(1, min(times, 50))):
        u32.keybd_event(vk, 0, 0, 0)
        u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)


def register(mcp) -> None:
    @mcp.tool(annotations=RW, structured_output=False)
    def prevent_sleep(enabled: bool = True, keep_display_on: bool = False) -> str:
        """Prevent (or re-allow) Windows from going to sleep during long-running tasks."""
        flags = ES_CONTINUOUS
        if enabled:
            flags |= ES_SYSTEM_REQUIRED
            if keep_display_on:
                flags |= ES_DISPLAY_REQUIRED
        res = ctypes.windll.kernel32.SetThreadExecutionState(flags)
        security.audit_log("prevent_sleep", f"enabled={enabled} display={keep_display_on}")
        if res == 0:
            return "ERROR: SetThreadExecutionState failed"
        return f"OK: sleep prevention {'ENABLED' if enabled else 'DISABLED'} (keep_display_on={keep_display_on})"

    @mcp.tool(annotations=RO, structured_output=False)
    def get_battery_info() -> str:
        """Get laptop battery percentage, AC power status, and battery-saver state."""
        st = _SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return "ERROR: GetSystemPowerStatus failed"
        ac = {0: "Battery (unplugged)", 1: "AC Power (plugged in)"}.get(st.ACLineStatus, "Unknown")
        pct = f"{st.BatteryLifePercent}%" if 0 <= st.BatteryLifePercent <= 100 else "unknown"
        mins = f"{st.BatteryLifeTime // 60} min" if st.BatteryLifeTime != 0xFFFFFFFF else "n/a"
        saver = "ON" if st.SystemStatusFlag == 1 else "OFF"
        return f"power: {ac}\nbattery: {pct}\nremaining: {mins}\nbattery_saver: {saver}"

    @mcp.tool(annotations=RW, structured_output=False)
    def set_volume(action: Literal["up", "down", "mute"], steps: int = 5) -> str:
        """Control Windows master audio volume (up, down, or toggle mute)."""
        steps = max(1, min(int(steps), 50))
        if action == "mute":
            _press_vk(VK_VOLUME_MUTE, 1)
        elif action == "up":
            _press_vk(VK_VOLUME_UP, steps)
        else:
            _press_vk(VK_VOLUME_DOWN, steps)
        security.audit_log("set_volume", f"action={action} steps={steps}")
        return f"OK: volume {action}" + (f" ({steps} steps)" if action != "mute" else "")

    @mcp.tool(annotations=RW, structured_output=False)
    def lock_screen() -> str:
        """Lock the Windows desktop session immediately."""
        security.audit_log("lock_screen", "LockWorkStation")
        ok = ctypes.windll.user32.LockWorkStation()
        return "OK: screen locked" if ok else "ERROR: LockWorkStation failed"
