# Rancangan Pengembangan Terpadu — Gemini Web → PC Agent (Windows)

Dokumen ini adalah **rencana pengembangan terpadu** untuk **Gemini-PC-Agent** (selaras dengan spesifikasi arsitektur & dashboard GUI).

---

## 1. Prinsip Arsitektur (Disepakati)

1. **Kontrol > kemewahan** — Fitur yang menambah kekuatan tanpa menambah kendali didahulukan di belakang.
2. **Tidak ada yang publik tanpa sadar** — Dashboard (`admin.py`) **wajib** bind `127.0.0.1:8768`, tidak pernah diekspos ke Tailscale Funnel, dengan token terpisah (`admin-token.txt`).
3. **Reversibel & inkremental** — Tidak menulis ulang `server.py` dari nol; 23 tools eksisting tetap terjaga dan modularisasi dilakukan bertahap untuk fitur baru.
4. **Offline-first & nol dependensi frontend** — Web dashboard memakai Starlette + SSE (`sse-starlette`) + Vanilla HTML/CSS/JS + SVG inline (tanpa npm/build step).
5. **Terukur & aman** — Setiap mutasi tercatat di `actions.log`, dilindungi policy per-tool, dan diverifikasi oleh test suite.

---

## 2. Kondisi Saat Ini (Baseline Audit)

| Komponen | Lokasi | Temuan Utama |
|---|---|---|
| MCP Server | `server.py` (956 baris, 23 tools) | Berjalan di port `8767`. Perlu hardening ringan: `hmac.compare_digest` pada `BearerTokenMiddleware` dan hilangkan `shell=True` pada `open_application`. |
| Supervisor | `watchdog.py` (320 baris) | Mengawasi `server.py` & tunnel, menulis `logs/heartbeat.json`. Akan diperluas untuk mengawasi `admin.py` + scheduler lokal. |
| Orkestrator | `start.ps1` | WMI detached spawn. Akan membaca `config.json` sebagai sumber tunggal kebenaran (CLI jadi fallback). |
| Dependensi | `requirements.txt` | Pin `mcp==1.30.0` di `.venv`. Perlu dilengkapi dengan `pygetwindow`, `pyperclip`, `psutil` yang sudah dipakai `server.py`. |
| Version Control | Root proyek | Belum memakai Git — perlu `git init` + audit `.gitignore` sebelum masuk implementasi F0. |

---

## 3. Target Arsitektur Terpadu

```
Browser (localhost saja)              Gemini Web (gemini.google.com)
   │ http://127.0.0.1:8768                 │ HTTPS (+ secret-token.txt)
   ▼                                       ▼
admin.py (Starlette + SSE)         Tailscale Funnel / Serve → 127.0.0.1:8767
   │ (admin-token.txt)                     ▼
   └──────────► config.json ◄──────── server.py (MCP, 23+ tools)
             (sumber tunggal)              │ (modul baru di tools/ secara bertahap)
                     ▲                     ▼
                     └─── watchdog.py ◄────┘
                 (supervisor server + admin + cron)
```

### Struktur File Target
```
<project-root>\
├── server.py                 # MCP server (existing, tetap entry point utama)
├── watchdog.py               # Supervisor (server + admin + scheduled tasks)
├── admin.py                  # BARU (F0) — Web Dashboard lokal (127.0.0.1:8768)
├── config.py                 # BARU (F0) — Loader config.json (cache mtime, thread-safe)
├── config.json               # BARU (F0) — Sumber tunggal kebenaran konfigurasi
├── tools/                    # BARU (F3–F5) — Modul tool tambahan (inkremental, tanpa rewrite)
│   ├── files_ext.py          # edit_file, read_image, line-range helper
│   ├── jobs.py               # start_job, get_job_output, stop_job (F-305)
│   ├── uia.py                # inspect_ui, click_element (Windows UI Automation)
│   └── browser.py            # Playwright browser_* (F-501, venv terpisah)
├── web\                      # BARU (F1) — Aset statis dashboard (index.html, app.js, style.css)
├── approvals\                # BARU (F2) — Antrean approval pending (JSON)
├── undo\                     # BARU (F2) — Snapshot undo stack
├── admin-token.txt           # BARU (F0) — Token dashboard terpisah (ACL user-only)
├── memory.md                 # BARU (F3) — Memori persisten antar-sesi
├── prompts.json              # BARU (F3) — Pustaka prompt
├── tasks.json                # BARU (F3) — Scheduled tasks
├── docs\DEVELOPMENT_PLAN.md  # Dokumen rancangan terpadu ini
└── logs\ & shots\
```

---

## 4. Peta Fase Terpadu (F0 → F5)

### Fase 0 — Fondasi & Kebersihan Kode (P0) ✅ SELESAI (`4081ca6`)
- **F-001** `config.py` — loader `config.json`, cache by mtime, thread-safe.
- **F-002** `config.json` — sumber tunggal kebenaran, migrasi dari argumen CLI (`start.ps1` CLI jadi fallback).
- **F-003** `admin.py` — scaffold proses dashboard kedua (`127.0.0.1:8768`) + integrasi `watchdog.py`.
- **F-004 & F-005** `admin-token.txt` — token dashboard terpisah dari `secret-token.txt` (ACL user-only).
- **F-006 (Tambahan Audit)** Inisialisasi Git repository + audit `.gitignore` + lengkapi `requirements.txt` (`pygetwindow`, `pyperclip`, `psutil`).
- **F-007 (Tambahan Audit)** Hardening cepat `server.py`: `hmac.compare_digest` di `BearerTokenMiddleware` dan hilangkan `shell=True` di `open_application`.

### Fase 1 — Dashboard Inti (P0) ✅ SELESAI (`e926219`)
- **F-101** Dashboard status real-time (SSE) di `http://127.0.0.1:8768`.
- **F-102** Editor Pengaturan (semua config 1 form, hot-reload vs badge *restart required*).
- **F-103** Viewer audit log + pencarian + filter + ekspor CSV/JSON.
- **F-104** Monitor resource (CPU/RAM/Disk + sparkline SVG inline).
- **F-105** Tombol kontrol: Start / Stop / Restart.
- **F-106** Live log stream (SSE).

### Fase 2 — Keamanan & Kendali (P0) ✅ SELESAI (`5674ac6`)
- **F-201** Policy per tool (`deny` / `ask` / `allow`) + preset (*Read-only saja*, *Semua Ask*, dll.).
- **F-202** Path allowlist & denylist untuk semua tool file.
- **F-203** Denylist regex untuk `run_command` + sanitasi env var sensitif.
- **F-204** Approval workflow ⭐ — tool `ask` menunggu persetujuan di dashboard (atau via HP/ntfy).
- **F-205** Rate limit (sliding window) + kuota harian + alert login/token gagal.
- **F-206** Undo stack ⭐ — snapshot otomatis sebelum aksi destruktif, restore 1 klik.
- **F-207** Auto-lock dashboard + TOTP opsional.
- **F-208** Emergency Kill — stop server + rotate token + matikan exposure tunnel.
- **F-209** Blokir akses ke path sensitif (`secret-token.txt`, `admin-token.txt`, `.git`, `.ssh`, `System32`, WSA data).

### Fase 3 — Produktivitas (P1) ✅ SELESAI (`2a9475a`)
- **F-301** Pustaka prompt (`prompts.json`) ⭐ — simpan & reuse prompt siap pakai.
- **F-302** Galeri screenshot + **auto-cleanup `shots/`** (batas jumlah/umur) & rotasi log (`logging.audit_max_bytes`).
- **F-303** Scheduled tasks ⭐ — cron lokal di `watchdog.py`, jalan tanpa Gemini.
- **F-304** Notifikasi multi-channel ⭐ — Windows Toast (`notify_user`), ntfy, Telegram.
- **F-305** Antrean task panjang + progres ⭐ — digabung dengan tool MCP **`start_job` / `get_job_output` / `stop_job`**.
- **F-306** Memory file (`memory.md`) ⭐ — konteks persisten antar-sesi Gemini.
- **F-307** Clipboard history (ring buffer) + dukungan **clipboard gambar**.
- **F-308** Riwayat perintah + tombol "run lagi".
- **F-309** Export hasil sesi ke vault Obsidian (`Automation/Logs/`).
- **F-310 (Tambahan)** Tool file produktivitas: **`edit_file`** (search & replace parsial), **`read_file` rentang baris** (`start_line`/`end_line`), dan **`read_image`** (kirim gambar lokal ke Gemini).

### Fase 4 — Agent Lebih Cerdas (P1) ✅ SELESAI (`c958f9c`)
- **F-401** Cache hasil tool (TTL + invalidasi).
- **F-402** Diff viewer untuk `write_file` / `edit_file` (before/after).
- **F-403** Upgrade `take_screenshot`: multi-monitor + **region & window capture** + **grid overlay (`grid=True`)** + **kompresi JPEG/resize**.
- **F-404** Power management — cegah sleep saat task berjalan (`SetThreadExecutionState`), info baterai, `lock_screen`, kontrol volume/mute.
- **F-405** Multi-profil (arsip konfigurasi berbeda).
- **F-406** Self-update agent (verifikasi checksum).
- **F-407** Statistik pemakaian per tool per hari.
- **F-408** Template `run_command` (parameterized).
- **F-409 (Tambahan)** **Windows UI Automation (`inspect_ui`, `click_element`)** — membaca accessibility tree aplikasi desktop native (melengkapi Playwright di F-501).
- **F-410 (Tambahan)** **Smart Wait (`wait_for_window`, `sleep`)** & **Window Management Lanjutan** (`resize_move_window`, `set_window_state`, snap kiri/kanan).

### Fase 5 — Integrasi & Ekstensi (P2) ✅ SELESAI (`34896b8`)
- **F-501** Browser automation (Playwright, venv terpisah) — `browser_*` ⭐.
- **F-502** Mode private Tailscale (`tailscale serve` vs `funnel`) ⭐.
- **F-503** Git-aware tools (`git_diff`, `git_branch`, `git_commit`).
- **F-504** Voice/audio push-to-talk → Gemini.
- **F-505** Webhook inbound trigger (signed).
- **F-506** Integrasi Home Assistant / shortcut.
- **F-507 (Tambahan)** **MCP Resources & Prompts** (`pc://system/summary`, `pc://memory`, `pc://logs/recent`) yang membaca langsung `memory.md` & `prompts.json`.

---

## 5. Non-Goals (Sesuai Obsidian)
- Dashboard **tidak pernah** diekspos ke internet.
- Tidak multi-user / tidak untuk dibagikan ke orang lain.
- Tidak membuat desktop app berat (Electron/Tauri) atau frontend framework dengan build step (`npm`).
- Tidak menulis ulang 23 tools eksisting di `server.py` dari nol.

---

## 6. Strategi Verifikasi
Setiap perubahan fase wajib lolos:
1. `test_auth.py` (5/5 PASS + uji constant-time & rate limit).
2. `test_tools.py` (20/20+ PASS mencakup tool baru).
3. Verifikasi isolasi dashboard (`127.0.0.1:8768` tidak bisa diakses dari IP/URL publik).
4. `start.ps1 -Status` (Watchdog ALIVE, LocalHealth & PublicHealth OK).
