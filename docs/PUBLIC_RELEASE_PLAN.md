# Rencana Fase 6 — Kontrol Akses Fleksibel, Multi-App MCP & Rilis Publik GitHub

Dokumen ini merancang 4 peningkatan besar untuk mengubah **Gemini-PC-Agent** dari proyek pribadi menjadi **aplikasi open-source siap pakai publik di GitHub**.

---

## 1. Fitur Baru yang Akan Dibangun

### A. Tombol ON/OFF Autostart di Dashboard (F-601)
- **Tujuan**: Menyalakan/mematikan autostart saat Windows menyala langsung dari tab **Dashboard / Pengaturan** tanpa buka PowerShell.
- **Implementasi**:
  - `GET /api/autostart` — mengecek apakah shortcut Startup Windows (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Gemini PC Agent.lnk`) ada.
  - `POST /api/autostart` (`{"enabled": true | false}`, butuh auth + CSRF) — menjalankan `install-autostart.ps1 -Install` atau `-Uninstall` dengan `CREATE_NO_WINDOW` dan mencatat di `actions.log`.
  - Toggle switch **Autostart saat Windows Menyala (ON/OFF)** di UI Dashboard.

### B. Mode Scope Akses: Full Access / Per Folder Project / Per Aplikasi (F-602)
- **Tujuan**: Memberi kendali penuh kepada pengguna untuk membatasi ruang gerak agent sesuai kebutuhan sesi kerja, langsung dari tab **Keamanan & Undo**.
- **3 Mode Scope** (tersimpan di `config.json` → `security.access_scope`, hot-reload instan):
  1. **`full` (Full Access)**: Akses seluruh PC (tetap dilindungi hard-block file token & denylist sistem seperti `System32`, `.ssh`).
  2. **`project` (Per Folder Project)**:
     - Pengguna memilih 1 atau lebih folder proyek (misal `D:\Projects\WebApp`).
     - Semua tool file (`read_file`, `write_file`, `edit_file`, `delete_path`, `move_path`, `list_directory`, `search_files`, `read_image`), `git_*`, serta `run_command` / `start_job` (validasi `cwd`) **hanya diizinkan di dalam folder project tersebut**.
     - Tool GUI global (`mouse_*`, `keyboard`, `take_screenshot` penuh) bisa otomatis dibatasi atau diarahkan ke `ask`.
  3. **`app` (Per Aplikasi)**:
     - Pengguna memilih daftar aplikasi yang diizinkan (`allowed_apps`, misal `notepad.exe`, `Code`, `Chrome`, `Obsidian`).
     - `open_application`, `focus_window`, `close_window`, `resize_move_window`, `set_window_state`, `inspect_ui`, `click_element`, dan `take_screenshot(window_title=...)` **hanya boleh menyentuh aplikasi di daftar tersebut**.
  4. **`combined` (Project + Aplikasi)**: Gabungan pembatasan folder project **dan** aplikasi sekaligus untuk kontrol paling ketat.
- **UI Dashboard**: Pilihan kartu/radio mode akses + daftar folder project (tambah/hapus) + daftar aplikasi diizinkan (dengan tombol cepat *"Deteksi Aplikasi Terbuka"* dari window aktif!).

### C. Hub Multi-App MCP — Sambungkan MCP Aplikasi Lain (F-603)
- **Tujuan**: Memungkinkan pengguna menambahkan MCP server dari aplikasi lain (misal Obsidian MCP, Blender MCP, Notion MCP, SQLite/Postgres MCP, Figma MCP, dll.) dan mengakses semuanya dari **satu URL Gemini Web yang sama**.
- **Arsitektur (`mcp_servers.json` + `tools/mcp_bridge.py`)**:
  - Menyimpan konfigurasi server eksternal di `mcp_servers.json` (format standar `stdio` atau `http`/`sse`, mirip konfigurasi Claude Desktop / Cursor / Antigravity):
    ```json
    {
      "servers": [
        {
          "id": "obsidian",
          "name": "Obsidian Vault",
          "transport": "stdio",
          "command": "npx",
          "args": ["-y", "mcp-obsidian", "C:\\Path\\To\\Vault"],
          "enabled": true
        }
      ]
    }
    ```
  - Saat server menyala (atau di-reload), `tools/mcp_bridge.py` menyambungkan diri sebagai MCP client ke server eksternal yang aktif, mengambil daftar tool-nya, dan mendaftarkannya ke `WindowsPCAgent` dengan prefix `<server_id>__<tool_name>` (tetap melewati policy, approval, rate limit, dan audit log!).
  - **Tab baru di Dashboard: "MCP Eksternal"**: Form tambah/edit/hapus server MCP lain, toggle aktif/nonaktif, tombol *Test Koneksi*, dan lihat jumlah tool yang berhasil dimuat.

---

## 2. Persiapan Wajib Sebelum Upload ke GitHub (Sanitasi & Pemula-Friendly)

Sebelum proyek ini dibagikan ke publik di GitHub, ada beberapa hal **wajib** yang harus dibersihkan agar privasimu aman dan orang lain bisa langsung pakai tanpa error:

### A. Sanitasi Data Pribadi & Path Hardcoded
| File | Yang Harus Dibersihkan |
|---|---|
| `README.md` | Hapus hostname Tailscale pribadi, path proyek lokal, dan path vault lokal; ganti dengan placeholder (`<your-host>.ts.net`, `<project-dir>`). |
| `admin.py` | Pindahkan direktori ekspor catatan dari hardcode lokal ke `config.json` (`features.obsidian_export_dir`, default `exports/`). |
| `start.ps1` | Ganti fallback path Python lokal menjadi dinamis (`$env:LOCALAPPDATA`, `$env:USERPROFILE`). |
| `server.py` | Ganti default folder Downloads di prompt `safe_workspace_cleanup` menjadi `str(Path.home() / "Downloads")`. |
| `test_tools.py` | Ganti path absolut lokal menjadi dinamis (`Path(__file__).resolve().parent`). |
| `config.json` | Pisahkan jadi `config.example.json` (yang di-commit ke GitHub), sementara `config.json` lokal pengguna di-ignore agar setting pribadi tidak bocor. |
| Git History | Karena commit lokal sebelumnya berisi path pribadi & email lokal, buat branch/commit rilis publik yang bersih (atau repo publik baru) agar **tidak ada satu pun jejak data pribadi** di riwayat GitHub! |

### B. Kelengkapan Standar Proyek Open-Source
1. **`LICENSE`** — Lisensi MIT (standar open-source paling populer & ramah pengguna).
2. **`SECURITY.md`** — Peringatan keamanan jelas bagi pengguna baru (jangan bagikan URL token, selalu pakai `admin.py` di `127.0.0.1`, aktifkan `ask` untuk tool berbahaya).
3. **`setup.ps1`** — Installer 1-klik untuk pengguna baru yang baru download dari GitHub (otomatis buat `.venv`, install `requirements.txt`, generate `secret-token.txt` & `admin-token.txt`, salin `config.example.json` → `config.json`).
4. **Screenshot Dashboard** di folder `docs/assets/` — agar halaman GitHub terlihat profesional dan meyakinkan.

---

## 3. Panduan Upload ke GitHub untuk Pemula (Step-by-Step)

Berikut langkah lengkap yang akan kita lakukan bersama nanti saat kode sudah siap rilis:

1. **Buat Akun GitHub**
   - Buka `https://github.com` → klik **Sign up** → daftar dengan email, buat username, dan verifikasi email.
2. **Buat Repository Baru**
   - Di pojok kanan atas GitHub klik tombol **`+`** → **New repository**.
   - Isi **Repository name**: misalnya `gemini-pc-agent`.
   - Isi **Description**: *"MCP server + Local Admin Dashboard to let Gemini Web safely control a Windows PC."*
   - Pilih **Public** (agar orang lain bisa melihat & memakai).
   - **Jangan** centang "Add a README" atau ".gitignore" (karena sudah kita siapkan di PC).
   - Klik **Create repository** → salin URL repo (misal `https://github.com/<username>/gemini-pc-agent.git`).
3. **Login Git di PC Windows**
   - Saat pertama kali `git push`, Windows akan otomatis membuka jendela login browser **Git Credential Manager** (tinggal klik *Sign in with your browser* → *Authorize*, tidak perlu repot bikin password/SSH key manual!).
4. **Upload (Push) Kode ke GitHub**
   - Kita akan siapkan commit rilis bersih di branch `main`, lalu jalankan:
     ```powershell
     git branch -M main
     git remote add origin https://github.com/<username>/gemini-pc-agent.git
     git push -u origin main
     ```
5. **Buat Release v1.0.0 (Opsional tapi Direkomendasikan)**
   - Di halaman GitHub repo → menu **Releases** → **Create a new release** → tag `v1.0.0` → tulis ringkasan fitur → **Publish release**.
   - Orang awam lain cukup klik **Code → Download ZIP** (atau `git clone`), jalankan `setup.ps1`, lalu `start.ps1`!

---

## 4. Urutan Eksekusi Fase 6

1. **Tahap 6A — Autostart Toggle (F-601) & Mode Scope Akses (F-602)**:
   - Implementasi API & toggle Autostart ON/OFF di dashboard.
   - Implementasi `access_scope` (`full` / `project` / `app` / `combined`) di `security.py`, `server.py`, `admin.py`, dan UI tab Keamanan.
2. **Tahap 6B — Hub Multi-App MCP (F-603)**:
   - Implementasi `tools/mcp_bridge.py` (`mcp_servers.json` stdio + HTTP/SSE) + tab **MCP Eksternal** di dashboard.
3. **Tahap 6C — Sanitasi & Persiapan Open-Source**:
   - Bersihkan seluruh path/hostname pribadi, buat `config.example.json`, `setup.ps1`, `LICENSE`, `SECURITY.md`, dan perbarui `README.md` menjadi panduan publik yang ramah pemula.
4. **Tahap 6D — Uji Total & Panduan Push ke GitHub**:
   - Jalankan seluruh test suite + audit akhir kebocoran data pribadi, lalu bantu kamu push ke GitHub step-by-step.
