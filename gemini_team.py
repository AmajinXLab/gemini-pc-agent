"""Browser-only three-account Gemini task workflow for the local admin UI."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
STORE = ROOT / "logs" / "gemini-team.json"
ORCA = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "orca" / "resources" / "bin" / "orca.exe"
CONFIG = ROOT / "gemini_team_config.json"
# Jawaban terakhir Gemini diambil langsung dari DOM; pohon aksesibilitas berbeda antar akun.
# Dua tampilan Gemini: <model-response> (lama) dan section[data-test-id="model-response"] (baru).
# Rumus dirender KaTeX dengan tiga salinan (MathML, tampilan, LaTeX), jadi innerText-nya berantakan dan
# dobel. Tiap rumus diganti LaTeX aslinya ($$...$$ untuk blok, $...$ sebaris) pada salinan halaman.
REPLY_JS = """(() => { const e = [...document.querySelectorAll('model-response, [data-test-id="model-response"]')].pop();
if (!e) return JSON.stringify(null);
const clone = (e.querySelector('message-content, [data-model-response-turn-id]') || e).cloneNode(true);
const tex = (m, t) => { if (m.classList.contains('math-block') || m.querySelector('.katex-display')) {
  const d = document.createElement('div'); d.textContent = '$$' + t + '$$'; return d; } return document.createTextNode('$' + t + '$'); };
clone.querySelectorAll('[data-math]').forEach(m => m.replaceWith(tex(m, m.getAttribute('data-math'))));
clone.querySelectorAll('.katex').forEach(k => { const a = k.querySelector('annotation'); k.replaceWith(tex(k, a ? a.textContent : '')); });
const host = document.createElement('div'); host.style.cssText = 'position:fixed;left:-99999px;top:0;width:800px';
host.appendChild(clone); document.body.appendChild(host); const text = host.innerText; host.remove();
return JSON.stringify({text, done: e.getAttribute('data-turn-status') === 'settled' || !!e.querySelector('[aria-label="Good response"]')}); })()"""
BOX_JS = """const box = document.querySelector('rich-textarea [contenteditable="true"], [role="textbox"][contenteditable="true"]');
if (!box) return 'no-box'; box.focus(); """
SELECT_JS = "(() => { " + BOX_JS + "getSelection().selectAllChildren(box); return 'ok'; })()"
# Tempel, bukan insertText: editor akun tertentu menghilangkan baris baru kalau diketik.
PASTE_JS = "(() => { " + BOX_JS + """const d = new DataTransfer(); d.setData('text/plain', window.__prompt);
const e = new ClipboardEvent('paste', {clipboardData: d, bubbles: true, cancelable: true}); box.dispatchEvent(e);
if (!e.defaultPrevented) document.execCommand('insertText', false, window.__prompt); return 'ok'; })()"""
# Dicek terpisah karena editor baru menampilkan teks sesaat kemudian. Hanya huruf dan angka yang
# dibandingkan: sebagian editor mengubah "- " atau "1. " menjadi daftar.
CHECK_JS = "(() => { " + BOX_JS + r"""const f = t => t.replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, '').replace(/[^\p{L}\p{N}]/gu, '');
return f(box.innerText) === f(window.__prompt) ? 'ok' : 'beda'; })()"""
SEND_JS = """(() => { const b = document.querySelector('button[aria-label="Send message"], button.send-button, .send-button button');
if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true') return 'wait'; b.click(); return 'sent'; })()"""
LOCK = threading.RLock()
WORKER: threading.Thread | None = None
CANCELLED: set[str] = set()

ROLE_LABELS = {"Arsitek": "Arsitek · PM + pimpinan teknis", "Eksekutor": "Eksekutor · pembuat", "Penguji": "Penguji · QA + kritikus"}


def load_config(path: Path = CONFIG) -> tuple[str, list[dict[str, str]]]:
    """Baca akun dan workspace Orca dari berkas lokal (tidak ikut git). Mengembalikan (worktree, akun)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"{path.name} belum ada. Salin gemini_team_config.example.json menjadi {path.name}, isi akun dan profil Orca-mu, lalu muat ulang layanan admin.")
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path.name} tidak bisa dibaca: {exc}")
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} harus berupa objek JSON.")
    worktree = str(data.get("orca_worktree", "")).strip()
    if not worktree or "<" in worktree:
        raise ValueError(f"{path.name}: isi orca_worktree dengan workspace Orca yang dipakai.")
    given = {str(a.get("role")): a for a in data.get("accounts", []) if isinstance(a, dict)}
    accounts = []
    for role, label in ROLE_LABELS.items():
        a = given.get(role) or {}
        profile, email = str(a.get("profile", "")).strip(), str(a.get("account", "")).strip()
        if not profile or "<" in profile or "@" not in email:
            raise ValueError(f"{path.name}: akun {role} butuh profile (id profil Orca) dan account (email).")
        accounts.append({"role": role, "label": label, "profile": profile, "account": email, "profile_label": str(a.get("profile_label") or profile)})
    return worktree, accounts


try:
    WORKTREE, ACCOUNTS = load_config()
    CONFIG_ERROR = ""
except ValueError as _exc:
    WORKTREE, ACCOUNTS, CONFIG_ERROR = "", [], str(_exc)


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _read() -> dict[str, Any]:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"tasks": []}
    except (OSError, json.JSONDecodeError):
        return {"tasks": []}


def _save(data: dict[str, Any]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STORE)


def _recover_interrupted() -> None:
    """Do not leave dashboard tasks looking active after an admin restart."""
    with LOCK:
        data = _read()
        changed = False
        for task in data.get("tasks", []):
            if task.get("status") in ("queued", "running", "cancelling"):
                task["status"] = "error"
                task["stage"] = "Terhenti saat server dimulai ulang"
                task["error"] = "Proses dashboard dimulai ulang. Tinjau hasil yang tersimpan lalu buat tugas baru untuk melanjutkan."
                task["updated_at"] = _now()
                changed = True
        if changed:
            _save(data)


def list_tasks() -> list[dict[str, Any]]:
    with LOCK:
        return _read().get("tasks", [])[:25]


def _call(*args: str, timeout: int = 90) -> dict[str, Any]:
    if not ORCA.is_file():
        raise RuntimeError(f"Orca CLI tidak ditemukan: {ORCA}")
    cmd = [str(ORCA), *args, "--json"]
    p = subprocess.run(cmd, text=True, encoding="utf-8", capture_output=True, timeout=timeout, cwd=str(ROOT), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        result = json.loads(p.stdout)
    except json.JSONDecodeError:
        raise RuntimeError((p.stderr or p.stdout or "Orca CLI gagal").strip()[:600])
    if p.returncode or not result.get("ok"):
        err = result.get("error") or p.stderr or "Perintah Orca gagal"
        raise RuntimeError(str(err)[:600])
    return result.get("result", {})


def _snapshot(page: str) -> dict[str, Any]:
    return _call("snapshot", "--page", page)


def _email(snapshot: dict[str, Any]) -> str | None:
    for ref in (snapshot.get("refs") or {}).values():
        name = str(ref.get("name", ""))
        match = re.search(r"\(([^()\s]+@[^()\s]+)\)", name)
        if match:
            return match.group(1).lower()
    return None


def _set_task(task_id: str, mutate) -> None:
    with LOCK:
        data = _read()
        for task in data.get("tasks", []):
            if task.get("id") == task_id:
                mutate(task)
                task["updated_at"] = _now()
                break
        _save(data)


def _stage(task_id: str, stage: str, status: str, output: str = "", error: str = "") -> None:
    def update(task: dict[str, Any]) -> None:
        task["stage"] = stage
        # Perpindahan tahap tidak boleh menimpa permintaan batal yang sudah masuk.
        if not (status == "running" and task.get("status") == "cancelling"):
            task["status"] = status
        task["updated_at"] = _now()
        if output:
            task.setdefault("outputs", {})[stage] = output[-30000:]
        if error:
            task["error"] = error[:1000]
    _set_task(task_id, update)


def _cancelled(task_id: str) -> bool:
    with LOCK:
        return task_id in CANCELLED


def _js(page: str, expression: str) -> str:
    return str(_call("eval", "--page", page, "--expression", expression).get("result") or "")


def _wake(page: str) -> None:
    # Tab yang tidak tampil tidak digambar, sehingga Gemini tidak memperbarui halamannya.
    # Mengambil gambar layar memaksa satu frame.
    try:
        _call("screenshot", "--page", page, timeout=60)
    except (RuntimeError, subprocess.TimeoutExpired):
        pass


def _send(page: str, account: dict[str, str], prompt: str) -> None:
    # Dipotong-potong karena batas panjang baris perintah Windows (~32 ribu karakter).
    for i in range(0, len(prompt), 6000):
        chunk = json.dumps(prompt[i:i + 6000], ensure_ascii=False)
        _js(page, f"window.__prompt = {'window.__prompt + ' if i else ''}{chunk}; 'ok'")
    state = ""
    for _ in range(10):
        state = _js(page, SELECT_JS)
        if state == "ok":
            _js(page, PASTE_JS)
            _wake(page)
            state = _js(page, CHECK_JS)
            if state == "ok":
                break
        time.sleep(2)
    if state != "ok":
        raise RuntimeError(f"Kolom prompt Gemini tidak bisa diisi di akun {account['profile_label']} ({state})")
    for _ in range(10):
        _wake(page)
        if _js(page, SEND_JS) == "sent":
            _wake(page)
            return
        time.sleep(2)
    raise RuntimeError(f"Tombol kirim Gemini tidak ditemukan di akun {account['profile_label']}")


def _tab_ids() -> set[str]:
    tabs = _call("tab", "list", "--worktree", WORKTREE, timeout=60).get("tabs", [])
    return {str(t.get("browserPageId")) for t in tabs if str(t.get("url", "")).startswith(("about:blank", "data:text/html"))}


def _new_tab(account: dict[str, str]) -> str:
    # Orca kadang kehabisan waktu saat CPU penuh, tapi tetap meninggalkan tab kosong.
    error = "Orca tidak mengembalikan tab"
    for _ in range(4):
        before = _tab_ids()
        try:
            # Tab kosong dulu: "tab create" dengan alamat lebih sering kehabisan waktu.
            page = _call("tab", "create", "--url", "about:blank", "--profile", account["profile"], "--worktree", WORKTREE, timeout=180).get("browserPageId")
            if page:
                return str(page)
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            error = str(exc)
        time.sleep(15)
        for orphan in _tab_ids() - before:
            try:
                _call("tab", "close", "--page", orphan)
            except Exception:
                pass
    raise RuntimeError(f"Tab untuk profil {account['profile_label']} tidak bisa dibuat: {error[:300]}")


def _ask(account: dict[str, str], prompt: str, task_id: str, stage: str) -> str:
    page = _new_tab(account)
    try:
        for attempt in range(3):
            try:
                _call("goto", "--page", page, "--url", "https://gemini.google.com/app", timeout=180)
                break
            except (RuntimeError, subprocess.TimeoutExpired):
                if attempt == 2 or "timed out" not in str(sys.exc_info()[1]):
                    raise
                time.sleep(10)
        return _converse(page, account, prompt, task_id, stage)
    finally:
        # Percakapan tetap ada di riwayat Gemini; tab ditutup agar tidak menumpuk di RAM.
        try:
            _call("tab", "close", "--page", page)
        except Exception:
            pass


def _converse(page: str, account: dict[str, str], prompt: str, task_id: str, stage: str) -> str:
    deadline = time.time() + 180
    last_error = ""
    snap: dict[str, Any] = {}
    while time.time() < deadline:
        if _cancelled(task_id):
            raise RuntimeError("Tugas dibatalkan")
        try:
            snap = _snapshot(page)
            actual = _email(snap)
            if actual:
                if actual != account["account"].lower():
                    raise RuntimeError(f"Profil {account['profile_label']} masuk sebagai {actual}, seharusnya {account['account']}. Prompt tidak dikirim.")
                break
        except RuntimeError as exc:
            if "seharusnya" in str(exc):
                raise
            last_error = str(exc)
        time.sleep(2)
    else:
        raise RuntimeError(f"Akun {account['profile_label']} belum siap/login{': ' + last_error if last_error else ''}")

    _send(page, account, prompt)

    _stage(task_id, stage, "running")
    deadline = time.time() + 420
    previous = ""
    stable = 0
    while time.time() < deadline:
        if _cancelled(task_id):
            raise RuntimeError("Tugas dibatalkan")
        _wake(page)
        reply = json.loads(_call("eval", "--page", page, "--expression", REPLY_JS).get("result") or "null") or {}
        response = str(reply.get("text", "")).strip()
        stable = stable + 1 if response and response == previous else 0
        previous = response
        # Tombol penilaian baru muncul setelah jawaban selesai; cadangannya teks yang lama tidak berubah.
        if response and (reply.get("done") or stable >= 4):
            return response[:30000]
        time.sleep(3)
    raise RuntimeError(f"Tidak mendapat jawaban dari akun {account['profile_label']} dalam 7 menit")


def create_task(title: str, prompt: str) -> dict[str, Any]:
    global WORKER
    if CONFIG_ERROR:
        raise ValueError(CONFIG_ERROR)
    with LOCK:
        data = _read()
        if any(t.get("status") in ("queued", "running", "cancelling") for t in data.get("tasks", [])):
            raise ValueError("Satu alur tugas sedang berjalan. Tunggu sampai selesai sebelum menambah tugas baru.")
        task = {"id": uuid.uuid4().hex[:12], "title": title.strip()[:120], "prompt": prompt.strip()[:12000], "status": "queued", "stage": "Arsitek", "created_at": _now(), "updated_at": _now(), "outputs": {}, "decision": ""}
        data["tasks"] = [task, *data.get("tasks", [])][:25]
        _save(data)
        WORKER = threading.Thread(target=_run_task, args=(task["id"],), daemon=True, name="gemini-team-task")
        WORKER.start()
        return task


def cancel_task(task_id: str) -> bool:
    with LOCK:
        task = next((t for t in _read().get("tasks", []) if t.get("id") == task_id), None)
        if not task or task.get("status") not in ("queued", "running"):
            return False
        CANCELLED.add(task_id)
    _stage(task_id, task.get("stage", "Arsitek"), "cancelling")
    return True


def _run_task(task_id: str) -> None:
    task = next((t for t in list_tasks() if t.get("id") == task_id), None)
    if not task:
        return
    try:
        _stage(task_id, "Arsitek", "running")
        plan = _ask(ACCOUNTS[0], "Anda ARSITEK (PM dan pimpinan teknis). Tugas Anda hanya mengubah permintaan menjadi rencana kerja, daftar subtugas, batas lingkup, risiko, dan kriteria selesai yang bisa diverifikasi. Jangan menulis kode/dokumen final, jangan mengerjakan tugas. Jawab Bahasa Indonesia dengan format: TUJUAN; KRITERIA SELESAI bernomor; RENCANA EKSEKUSI bernomor; BATASAN/RISIKO. Jangan gunakan konektor, alat, atau tindakan eksternal; teks saja.\n\nPermintaan pengguna:\n" + task["prompt"], task_id, "Arsitek")
        _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Arsitek": plan}))
        if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")

        _stage(task_id, "Eksekutor", "running")
        work = _ask(ACCOUNTS[1], "Anda EKSEKUTOR. Kerjakan permintaan berdasarkan rencana Arsitek. Buat hasil kerja yang diminta dan jelaskan berkas/isi/perubahan yang dihasilkan. Jangan menyatakan hasil lulus QA dan jangan menilai pekerjaan sendiri. Jika perlu kode, berikan kode lengkap dalam jawaban teks; Anda tidak memiliki akses ke berkas lokal. Jangan gunakan konektor, alat, atau tindakan eksternal.\n\nPermintaan pengguna:\n" + task["prompt"] + "\n\nRencana Arsitek:\n" + plan, task_id, "Eksekutor")
        _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Eksekutor": work}))
        if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")

        _stage(task_id, "Penguji", "running")
        qa = _ask(ACCOUNTS[2], "Anda PENGUJI/QA independen. Coba temukan kegagalan dengan menguji hasil seperti pengguna nyata; cocokkan dengan setiap kriteria selesai; cek angka, fakta, konsistensi, kasus tepi, dan instruksi. Anda hanya melaporkan, tidak memperbaiki atau menulis ulang hasil. Sertakan bukti spesifik (kutipan/angka/langkah) dan putusan QA: LULUS atau GAGAL. Jangan gunakan konektor, alat, atau tindakan eksternal.\n\nPermintaan:\n" + task["prompt"] + "\n\nKriteria/rencana Arsitek:\n" + plan + "\n\nHasil Eksekutor:\n" + work, task_id, "Penguji")
        _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Penguji": qa}))
        if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")

        _stage(task_id, "Keputusan Arsitek", "running")
        decision = _ask(ACCOUNTS[0], "Anda ARSITEK. Tugas Anda hanya memutuskan apakah hasil memenuhi kriteria berdasarkan laporan QA. Jangan memperbaiki apa pun. Jawab tegas: PUTUSAN: LULUS atau PUTUSAN: PERLU PERBAIKAN, lalu alasan berbasis bukti dan kriteria yang belum terpenuhi. Jika QA menyatakan GAGAL atau ada kriteria penting tanpa bukti, putuskan PERLU PERBAIKAN. Teks saja; tanpa alat/konektor/tindakan eksternal.\n\nKriteria awal:\n" + plan + "\n\nHasil Eksekutor:\n" + work + "\n\nLaporan Penguji:\n" + qa, task_id, "Keputusan Arsitek")
        _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Keputusan Arsitek": decision}))
        passed = bool(re.search(r"PUTUSAN\s*:\s*LULUS\b", decision, re.I)) and not bool(re.search(r"PUTUSAN\s*:\s*(?:PERLU PERBAIKAN|GAGAL)\b", decision, re.I))
        final_decision = decision
        revised = not passed
        if revised:
            if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")
            fix = _ask(ACCOUNTS[1], "Anda EKSEKUTOR. Lakukan satu putaran perbaikan sesuai temuan Penguji dan keputusan Arsitek di bawah. Ubah hanya hal yang diminta; berikan hasil revisi lengkap dan ringkasan perbaikan. Jangan menilai hasil sendiri. Teks saja, tanpa alat/konektor/tindakan eksternal.\n\nPermintaan:\n" + task["prompt"] + "\n\nRencana dan kriteria:\n" + plan + "\n\nHasil sebelumnya:\n" + work + "\n\nTemuan Penguji:\n" + qa + "\n\nKeputusan/arahan Arsitek:\n" + decision, task_id, "Perbaikan Eksekutor")
            _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Perbaikan Eksekutor": fix}))
            if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")
            recheck = _ask(ACCOUNTS[2], "Anda PENGUJI independen. Uji ulang hasil revisi terhadap semua kriteria awal dan temuan sebelumnya. Hanya laporkan hasil dengan bukti; jangan memperbaiki. Putuskan LULUS atau GAGAL. Teks saja, tanpa alat/konektor/tindakan eksternal.\n\nKriteria:\n" + plan + "\n\nTemuan awal:\n" + qa + "\n\nHasil revisi Eksekutor:\n" + fix, task_id, "Uji Ulang Penguji")
            _set_task(task_id, lambda t: t.setdefault("outputs", {}).update({"Uji Ulang Penguji": recheck}))
            if _cancelled(task_id): raise RuntimeError("Tugas dibatalkan")
            final_decision = _ask(ACCOUNTS[0], "Anda ARSITEK. Berikan putusan akhir berdasarkan kriteria dan uji ulang independen. Jangan memperbaiki. Jika ada kriteria penting yang gagal/tanpa bukti, putuskan PERLU PERBAIKAN. Jawab dengan PUTUSAN: LULUS atau PUTUSAN: PERLU PERBAIKAN, lalu bukti singkat. Teks saja, tanpa alat/konektor/tindakan eksternal.\n\nKriteria:\n" + plan + "\n\nLaporan uji ulang:\n" + recheck + "\n\nHasil revisi:\n" + fix, task_id, "Keputusan Akhir Arsitek")
            passed = bool(re.search(r"PUTUSAN\s*:\s*LULUS\b", final_decision, re.I)) and not bool(re.search(r"PUTUSAN\s*:\s*(?:PERLU PERBAIKAN|GAGAL)\b", final_decision, re.I))
        def finish(t: dict[str, Any]) -> None:
            t["status"] = "completed"
            t["decision"] = "LULUS" if passed else "PERLU PERBAIKAN"
            t["stage"] = "Selesai"
            t.setdefault("outputs", {})["Keputusan Akhir Arsitek" if revised else "Keputusan Arsitek"] = final_decision
        _set_task(task_id, finish)
    except Exception as exc:
        status = "cancelled" if _cancelled(task_id) else "error"
        _stage(task_id, "Dibatalkan" if status == "cancelled" else "Gagal", status, error=str(exc))
    finally:
        with LOCK:
            CANCELLED.discard(task_id)


STATUS_TTL = 30
_status_cache: dict[str, Any] = {"at": 0.0, "data": None}


def _read_orca_state() -> dict[str, Any]:
    tabs = _call("tab", "list", "--worktree", "all", timeout=20).get("tabs", [])
    profiles = _call("tab", "profile", "list", timeout=20).get("profiles", [])
    profile_ids = {p.get("id") for p in profiles}
    result = []
    for account in ACCOUNTS:
        tab = next((t for t in tabs if t.get("profileId") == account["profile"] and "gemini.google.com" in t.get("url", "")), None)
        result.append({"role": account["role"], "label": account["label"], "profile_label": account["profile_label"], "account": account["account"], "available": account["profile"] in profile_ids, "open": bool(tab)})
    return {"accounts": result, "browser": "connected"}


def _short_error(exc: Exception) -> str:
    if isinstance(exc, subprocess.TimeoutExpired):
        return f"Orca tidak menjawab dalam {int(exc.timeout)} detik."
    return str(exc).strip().splitlines()[0][:200] if str(exc).strip() else "Orca tidak menjawab."


def status(force: bool = False) -> dict[str, Any]:
    """Akun dan tugas untuk dashboard. Status Orca disimpan 30 detik: dipanggil tiap beberapa detik,
    bacaan Orca yang lambat justru menambah beban saat alur kerja sedang berjalan."""
    if CONFIG_ERROR:
        return {"accounts": [], "browser": "unconfigured", "error": CONFIG_ERROR, "tasks": list_tasks()}
    with LOCK:
        cached, age = _status_cache["data"], time.time() - _status_cache["at"]
    if cached is None or force or age >= STATUS_TTL:
        try:
            cached = _read_orca_state()
            with LOCK:
                _status_cache.update(at=time.time(), data=cached)
        except Exception as exc:
            if cached is None:
                cached = {"accounts": [{"role": a["role"], "label": a["label"], "profile_label": a["profile_label"], "account": a["account"], "available": None, "open": False} for a in ACCOUNTS]}
            return {**cached, "browser": "disconnected", "error": _short_error(exc), "tasks": list_tasks()}
    return {**cached, "tasks": list_tasks()}


_recover_interrupted()
