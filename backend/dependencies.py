"""Shared auth/permission dependencies and audit helper."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, Request
from db import db
from core_utils import safe_doc, now_iso, new_id
from permissions_config import DEFAULT_PERMISSIONS

SESSION_COOKIE = "session_token"

# FASE E-1 (E1.6) — metode yang MENGUBAH data; dipakai penjaga kunci-tulis entitas.
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def session_expiry(hours: int) -> datetime:
    """Kedaluwarsa sesi `hours` jam dari sekarang. KF-T7 — `hours` = `keamanan.umur_sesi_jam` yang dibaca pemanggil
    saat sesi dibuat (disimpan di sesi sebagai `ttl_hours`)."""
    return datetime.now(timezone.utc) + timedelta(hours=int(hours))


def session_ttl_hours(session: Dict[str, Any]) -> int:
    """KF-T7 — umur sesi INI (jam): `ttl_hours` yang dicatat saat login. Sesi yang dibuat sebelum umur sesi bisa diatur
    tidak mencatatnya → bawaan registry (24 jam, nilai yang berlaku saat sesi itu dibuat). Sesi yang sudah ada tidak
    ikut berubah saat pengaturan diubah; perpanjangan memakai umur sesinya sendiri."""
    try:
        ttl = int(session.get("ttl_hours") or 0)
    except (TypeError, ValueError):
        ttl = 0
    if ttl > 0:
        return ttl
    from config_registry import default_of
    return int(default_of("keamanan.umur_sesi_jam"))


def _as_utc(dt: Any) -> Optional[datetime]:
    if isinstance(dt, datetime):
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


def extract_token(request: Request) -> str:
    """Token sesi permintaan ini — SATU aturan: header Bearer DIUTAMAKAN, cookie HttpOnly hanya cadangan.

    FIX-1 (audit B1b UI-44, silang UI-39) — dulu cookie diutamakan (SEC-2). Di peramban/HP bersama, cookie sesi pengguna
    SEBELUMNYA (logout tak pernah mencapai server) mengalahkan Bearer akun yang baru masuk → semua layar tampil sebagai
    akun lama dan `kn_user` ditimpa balik oleh penyegar sesi. Bearer = identitas eksplisit akun yang sedang tampil di
    layar (aplikasi selalu mengirimnya); cookie tetap dipakai bila tidak ada Bearer (unduhan/`<img>` tanpa header).
    Tidak melebarkan apa pun: kedua bentuk sudah sah sebelumnya, hanya urutan yang ditetapkan. Pelengkap: login
    mencabut sesi cookie lama di peramban itu, logout mencabut sesi Bearer & cookie sekaligus (`routers/auth.py`)."""
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token = header.replace("Bearer ", "").strip()
        if token:
            return token
    return request.cookies.get(SESSION_COOKIE) or ""


async def current_user(request: Request) -> Dict[str, Any]:
    token = extract_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Login diperlukan")
    session = await db.sessions.find_one({"token": token}, {"_id": 0})
    if not session:
        raise HTTPException(status_code=401, detail="Session tidak valid")
    now = datetime.now(timezone.utc)
    expires_at = _as_utc(session.get("expires_at"))
    ttl = session_ttl_hours(session)   # KF-T7 — umur sesi ini (dicatat saat login)
    if expires_at is None:
        # sesi pra-TTL: beri masa berlaku agar ikut kebijakan kedaluwarsa
        await db.sessions.update_one({"token": token}, {"$set": {"expires_at": session_expiry(ttl)}})
    elif expires_at <= now:
        await db.sessions.delete_one({"token": token})
        raise HTTPException(status_code=401, detail="Session kedaluwarsa — silakan login ulang")
    elif (expires_at - now) < timedelta(hours=ttl / 2) and not session.get("fixed_expiry"):
        # sliding renewal: perpanjang saat sisa < setengah TTL. AG-T2 — sesi sementara asisten (jadwal laporan,
        # `fixed_expiry`) tidak diperpanjang: umurnya tetap 10 menit dan dihapus pemakainya.
        await db.sessions.update_one({"token": token}, {"$set": {"expires_at": session_expiry(ttl)}})
    user = safe_doc(await db.users.find_one({"id": session["user_id"], "status": "active"}, {"_id": 0, "password_hash": 0}))
    if not user:
        raise HTTPException(status_code=401, detail="User tidak aktif")
    # FASE E-0 (E0.3) — isi ContextVar supaya `audit()` bisa menstempel entitas tanpa
    # mengubah 62 pemanggilnya satu-satu.
    from request_context import resolve_from_user, set_active_entity, set_actor
    set_actor(user)
    # PR-T4 — sifat peran: kategori kerja "sales" dibatasi tahap produk tersembunyi; cakupan "tim" menyiapkan daftar
    # anggota timnya untuk permintaan ini (`services/data_scope.prime`).
    from role_registry import category_of
    if category_of(user.get("role")) == "sales":
        from services.product_exclusivity import refresh_hidden_stages
        await refresh_hidden_stages()
    from services.data_scope import prime as _prime_scope
    await _prime_scope(user)
    # G3-A — peran yang bekerja per gudang: di pintu gudang semua PT aktif boleh dikerjakan (pagarnya gudang, bukan PT).
    from services.lingkup_gudang import siapkan as _lingkup_gudang
    await _lingkup_gudang(request, user)
    # FASE E-1 (E1.5) — konteks entitas yang diminta WAJIB sah untuk SEMUA metode.
    # Dipasang sebelum resolusi supaya tidak ada lagi "jatuh diam-diam ke HOME".
    from services.entity_lifecycle_service import archived_read_target, assert_requested_entity_allowed
    await assert_requested_entity_allowed(request, user)
    active_entity = (await archived_read_target(request, user)
                     or resolve_from_user(user, request.headers.get("X-Entity-Id", "")))
    set_active_entity(active_entity)
    # FASE E-1 (E1.6) — KUNCI-TULIS badan usaha terarsip, dipasang di SATU choke point.
    # Semua endpoint terautentikasi lewat sini, jadi tidak ada jalur tulis yang lupa
    # dipagari. Baca tetap diizinkan supaya data lama bisa diaudit/dilaporkan.
    if request.method in MUTATING_METHODS and active_entity:
        from services.entity_lifecycle_service import assert_entity_writable_cached
        await assert_entity_writable_cached(active_entity)
    # FASE E-1 (E1.10) — PAGAR TULIS LINTAS BADAN USAHA. Body yang menyebut
    # `entity_id`/`owner_entity_id` di luar penugasan user ditolak 403 di sini,
    # sekali untuk semua endpoint (temuan POC E-1: sisi TULIS belum terpagari).
    if request.method in MUTATING_METHODS:
        from services.entity_lifecycle_service import assert_body_entity_allowed
        await assert_body_entity_allowed(request, user)
    return user


# PR-T2 (K-47) — `require_role` (gerbang NAMA peran) dihapus: wewenang hanya dari izin (`require_permission`).


async def permission_matrix() -> Dict[str, Dict[str, List[str]]]:
    record = safe_doc(await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))
    return record.get("matrix", DEFAULT_PERMISSIONS) if record else DEFAULT_PERMISSIONS


def _boleh(role_perms: Dict[str, Any], module: str, action: str) -> bool:
    """Pasangan dipegang peran + syarat kelompok nominalnya (G3-C, M41 b: izin biaya lama butuh `nominal.harga_pokok`)."""
    allowed = (role_perms or {}).get(module, []) or []
    if not (action in allowed or "*" in allowed):
        return False
    from nominal_registry import prasyarat_terpenuhi
    return prasyarat_terpenuhi(role_perms or {}, module, action)


async def has_permission(user: Dict[str, Any], module: str, action: str) -> bool:
    """Cek izin tanpa melempar (untuk cabang "boleh override?")."""
    return _boleh((await permission_matrix()).get(user.get("role"), {}) or {}, module, action)


# ─── PR-T6 (Z6, PR-09) — pesan penolakan untuk manusia ─────────────────────────────────────────────────────────────
#: Frasa kata kerja per aksi baku (`02_STANDAR.md` §3.2); aksi lain: "melakukan “{label aksi}” pada".
DENIED_VERB = {"view": "melihat", "create": "membuat", "update": "mengubah", "delete": "menghapus",
               "approve": "menyetujui", "reject": "menolak", "post": "mencatat ke buku besar", "pay": "membayar",
               "void": "membatalkan", "export": "mengekspor", "configure": "mengatur", "release": "melepas"}
DENIED_HEADER = "X-Permission-Denied"


def denied_message(pairs: List[Tuple[str, str]]) -> str:
    """Kalimat 403 tanpa kode izin: satu izin → "Anda belum punya akses untuk {frasa} {halaman}. Minta Admin
    menambahkan akses '{modul}'."; beberapa izin (salah satu cukup) → "Anda belum punya akses ke layar ini. Minta Admin
    menambahkan salah satu akses: '{modul}', '{modul}'." Label dari kamus server (`access_modules`)."""
    from access_modules import ACTION_LABEL, RESOURCE_LABEL, module_label_of
    pairs = [(str(r), str(a)) for r, a in (pairs or [])]
    if len(pairs) == 1:
        res, act = pairs[0]
        page = RESOURCE_LABEL.get(res) or "layar ini"
        verb = DENIED_VERB.get(act) or (
            f"melakukan “{ACTION_LABEL.get(f'{res}.{act}') or ACTION_LABEL.get(act) or act.replace('_', ' ')}” pada")
        return (f"Anda belum punya akses untuk {verb} {page}. "
                f"Minta Admin menambahkan akses '{module_label_of(res)}'.")
    mods: List[str] = []
    for res, _act in pairs:
        lbl = module_label_of(res)
        if lbl not in mods:
            mods.append(lbl)
    return ("Anda belum punya akses ke layar ini. Minta Admin menambahkan salah satu akses: "
            + ", ".join(f"'{m}'" for m in mods) + ".")


def denied(pairs: List[Tuple[str, str]], detail: str = "", note: str = "") -> HTTPException:
    """403 baku: `detail` (kalimat khusus pemanggil) atau `denied_message` (+ `note`, kalimat penjelas tanpa kode);
    header `X-Permission-Denied: <sumber daya>.<aksi>[,…]` untuk alat uji — isi `detail` tetap teks."""
    text = detail or (denied_message(pairs) + (f" {note.strip()}" if note and note.strip() else ""))
    return HTTPException(status_code=403, detail=text,
                         headers={DENIED_HEADER: ",".join(f"{r}.{a}" for r, a in pairs or [])})


async def require_permission(request: Request, module: str, action: str, detail: str = "") -> Dict[str, Any]:
    """`detail` (PK-17, standar Z6) — kalimat 403 khusus; kosong = `denied_message` (PR-T6)."""
    user = await current_user(request)
    if await has_permission(user, module, action):
        return user
    raise denied([(module, action)], detail)


async def require_any_permission(request: Request,
                                 options: List[tuple], detail: str = "") -> Dict[str, Any]:
    """Izin "SALAH SATU dari" — untuk layar yang menyatukan beberapa domain.

    FASE E-9 (E9.6): satu rantai retur memuat tiga dokumen milik tiga domain
    berbeda (retur pelanggan · retur antar-PT · retur beli). Kalau izinnya dipaksa
    hanya `sales_return.view`, orang gudang/pembelian yang sedang membuka
    **retur belinya sendiri** justru ditolak 403 — layar rantai jadi jalan buntu
    tepat di dokumen miliknya. Aturannya: cukup berhak atas SALAH SATU domain
    dalam rantai; pembatasan isi per badan usaha dikerjakan lapisan scope.
    """
    user = await current_user(request)
    matrix = await permission_matrix()
    role_perms = matrix.get(user.get("role"), {}) or {}
    for module, action in options:
        if _boleh(role_perms, module, action):
            return user
    raise denied([(m, a) for m, a in options], detail)   # PR-T6 — dulu "Permission ditolak: butuh salah satu dari …"


_SECRET_KEY_HINTS = ("password", "passwd", "secret", "token", "api_key", "apikey", "private_key",
                     "hash", "otp", "session", "credential", "pin")
_REDACTED = "[REDACTED]"


def _redact(v: Any) -> Any:
    """GN-14 — jejak audit tidak boleh memuat secret: kunci bernuansa rahasia diganti penanda."""
    if isinstance(v, dict):
        return {k: (_REDACTED if any(h in str(k).lower() for h in _SECRET_KEY_HINTS) and v[k] not in (None, "")
                    else _redact(v[k])) for k in v}
    if isinstance(v, list):
        return [_redact(x) for x in v]
    return v


def audit_diff(before: Any, after: Any) -> List[Dict[str, Any]]:
    """Field yang berubah (level atas) dari before → after; after parsial hanya membandingkan kuncinya."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    skip = {"updated_at", "_id"}
    return [{"field": k, "from": before.get(k), "to": after.get(k)}
            for k in after if k not in skip and before.get(k) != after.get(k)]


async def audit(
    actor: str, action: str, entity_type: str, entity_id: str, after: Any, reason: str = "",
    scope_entity_id: str = "", before: Any = None, source: str = "",
    masked_fields: Optional[List[str]] = None,
) -> None:
    """Tulis satu baris jejak audit.

    CATATAN PENTING: `entity_type`/`entity_id` di sini adalah **sumber daya** yang
    diubah (mis. `sales_orders` / `so_001`) — BUKAN badan usaha. Badan usaha disimpan
    pada `scope_entity_id` (FASE E-0 / L7) supaya jejak bisa disaring per entitas
    tanpa memutus arti kolom lama.

    `scope_entity_id` diisi otomatis dari `request_context` (diset oleh
    `current_user`); parameter eksplisit hanya untuk job/skrip di luar request.
    """
    # Clean after data to remove any MongoDB ObjectIds recursively
    clean_after = _redact(safe_doc(after)) if after is not None else None
    clean_before = _redact(safe_doc(before)) if before is not None else None
    # P14 — field sensitif (gaji, rekening): perubahan dicatat, nilainya disamarkan.
    masked = list(masked_fields or [])
    if masked:
        clean_before = {**(clean_before or {}), **{f: _REDACTED for f in masked}}
        clean_after = {**(clean_after or {}), **{f: _REDACTED for f in masked}}
    scope = scope_entity_id
    if not scope:
        try:
            from request_context import get_active_entity
            scope = get_active_entity() or ""
        except Exception:  # noqa: BLE001 — audit tidak boleh menggagalkan aksi bisnis
            scope = ""
    role, actor_id = "system/demo", ""
    try:
        from request_context import get_actor
        _a = get_actor() or {}
        role = _a.get("role") or role
        actor_id = _a.get("id") or ""
    except Exception:  # noqa: BLE001
        pass
    row = {
        "id": new_id("audit"),
        "actor": actor,
        "actor_id": actor_id,
        "role": role,
        "action": action,
        "source": source or action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "scope_entity_id": scope or None,
        "before": clean_before,
        "after": clean_after,
        "diff": audit_diff(clean_before, clean_after)
        + [{"field": f, "from": _REDACTED, "to": _REDACTED, "masked": True} for f in masked],
        "masked_fields": masked,
        "reason": reason,
        "timestamp": now_iso(),
    }
    # GN-14 — sidik isi (tamper-evident): perubahan baris audit sesudahnya terdeteksi saat verifikasi.
    import hashlib
    import json as _json
    row["content_hash"] = hashlib.sha256(
        _json.dumps(row, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()
    await db.audit_logs.insert_one(row)
    # Notifikasi "giliran Anda" (2026-09): fire-and-forget; tidak pernah menggagalkan aksi bisnis.
    try:
        from services.turn_notification_service import after_audit
        after_audit(entity_type, entity_id)
    except Exception:  # noqa: BLE001
        pass
    # G2-B — jaring catatan kejadian dokumen: dokumen baru + status yang ditulis di luar pintunya (di latar, tidak melempar).
    from services.doc_events import sesudah_audit
    sesudah_audit(entity_type, entity_id, clean_before, clean_after, actor)
