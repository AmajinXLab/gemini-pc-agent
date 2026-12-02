# Security Guide

**Gemini PC Agent** grants an AI assistant powerful control over your Windows PC (shell commands, file edits, GUI automation, browser control). Follow these rules to keep your machine safe:

## Core Protections Built In
1. **Separate Tokens**:
   - `secret-token.txt` protects the MCP endpoint (`/<TOKEN>/mcp`, `?token=`, or `Authorization: Bearer`).
   - `admin-token.txt` protects the Local Admin Dashboard (`http://127.0.0.1:8768`).
   - Both files are created with user-only Windows ACLs and are permanently blocked from all agent file tools.
2. **Local-Only Admin Dashboard**:
   - `admin.py` **always** binds strictly to `127.0.0.1` and refuses to share the MCP/tunnel port. Never expose port `8768` to the internet.
   - Protected by `HttpOnly; SameSite=Strict` signed JWT cookies, CSRF token enforcement (`X-CSRF-Token`), login rate limiting, and optional **TOTP 2FA**.
3. **Access Scope & Per-Tool Policies**:
   - Use **Access Scope** (`Per Folder Project`, `Per Aplikasi`, or `Project + Aplikasi`) in the Dashboard to restrict the agent strictly to specific folders or apps.
   - Set high-risk tools (`delete_path`, `run_command`, `kill_process`) to **`ask`** so they pause and wait for your approval in the Dashboard.
4. **Undo Stack & Emergency Kill**:
   - Pre-mutation snapshots (`undo/`) let you inspect diffs and restore overwritten/deleted files with 1 click.
   - The red **Emergency Kill** button immediately rotates `secret-token.txt`, shuts down Tailscale Funnel/Serve, and stops all agent processes.

## Best Practices
- **Never share or screenshot** your full MCP URL (it contains your secret token).
- Stop the tunnel (`start.ps1 -Stop`) whenever you are not actively using the agent.
- Use `tunnel.expose = "private"` (`tailscale serve`) if you only connect from devices on your own Tailscale tailnet.
- Review `logs/actions.log` (or the **Aktivitas** tab) periodically.
