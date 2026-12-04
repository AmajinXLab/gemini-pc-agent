# Gemini Web Verification Procedure

Use this manual checklist to verify real end-to-end integration after starting or restarting Gemini PC Agent.

## Prerequisites
1. Confirm local server health (`GET http://127.0.0.1:8768/health`) and public Tailscale/Cloudflare MCP endpoint.
2. Open `gemini.google.com` -> **Settings** -> **Connected Apps** -> **Custom apps**.
3. If the server added new tools (`agent_bootstrap`, `prompt_list`, `prompt_get`), **refresh/re-sync** the MCP app connection in Gemini Web so Gemini loads the updated 61-tool schema.
4. Import or attach `gemini-web-skill/SKILL.md` as your Gemini Web Skill / Custom Gem instructions.
5. Enable Gemini **Developer Mode / Event Log** (or tool-call inspection view if available) so you can inspect raw MCP tool invocations and JSON payloads.

## Verification Checklist
1. **Bootstrap Session Start**:
   - Prompt Gemini: *"Start a PC Agent session, inspect our rules, memory, active OS, and saved prompts, then summarize without running any shell commands yet."*
   - Verify in Event Log: Gemini calls `agent_bootstrap` first, receives JSON with `agent_rules`, `memory_context`, `runtime_environment`, `prompt_catalog`, and accurately names the detected `os_family` / `os_name`.
2. **Prompt Library Discovery**:
   - Save a test prompt in Dashboard **Prompts & Memory**, then ask Gemini: *"Find my saved prompts and load the one about `<keyword>`."*
   - Verify in Event Log: Gemini calls `prompt_list` and `prompt_get(prompt_id=...)` with the exact ID and quotes the exact prompt text.
3. **Memory Read & Write Persistence**:
   - Ask Gemini: *"Read full memory, append a note `<safe test note>`, then verify it persisted."*
   - Verify in Event Log: Gemini calls `memory_read`, `memory_write(append=True)`, and `memory_read` again; confirm the update also appears in Dashboard **Prompts & Memory** after clicking **Reload**.
4. **Cross-Platform Runtime Honesty**:
   - When connected to Linux, ask Gemini whether `inspect_ui` or Windows UI Automation is available.
   - Verify Gemini checks `runtime_environment` / `available_capability_domains` and clearly states Linux limitations instead of assuming Windows.
