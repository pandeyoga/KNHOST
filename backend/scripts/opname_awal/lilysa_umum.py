"""OPNAME-LILYSA (18 Des 2026) — bagian bersama `daftar_lilysa.py` dan `cetak_sesudah_setuju.py`.

Perintah pemilik 18 Des 2026: "Deploy sekarang lalu daftar 48" + "pakai kode random dulu saja karena kode akan dibuat
lagi revisi". Data: 48 roll LILYSA LOKAL warna 2/HITAM milik PT Kanda dari berkas opname pemilik (lihat
`opname_lilysa.json`), didaftarkan lewat alur resmi "Pendaftaran awal gedung (RFID)" di gudang RCM-WOVEN bin A1-01.

Aturan keselamatan (keputusan pengendali):
  * Semua AKSI lewat ENDPOINT RESMI backend yang sedang berjalan (HTTP; bawaan http://localhost:8001/api dari dalam
    kontainer backend), sebagai akun yang sudah ada lewat dokumen `sessions` SEMENTARA (bertanda `opname_lilysa_sesi`,
    umur tetap 60 menit, dihapus per token di akhir) — tidak ada login dengan sandi.
  * Satu-satunya tulisan langsung ke database: membuat/menghapus sesi sementara itu. Selain itu hanya BACA (memeriksa
    keadaan sebelum/sesudah aksi).
  * Kontrol dua orang tidak diakali: skrip berhenti sesudah langkah 1 ("Setujui hitungan"); langkah 2 (Finance)
    dikerjakan ORANG LAIN di layar.
  * Kunci perangkat dan token sesi tidak pernah dicetak.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]                       # backend/
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

# Hanya lingkungan dev yang punya backend/.env; variabel yang sudah ada (docker exec -e / compose) TIDAK ditimpa.
load_dotenv(ROOT / ".env")

from core_utils import new_id, now_iso  # noqa: E402
from db import db  # noqa: E402

TANDA = "OPNAME-LILYSA-2026-12-18"           # penanda di catatan sesi, deskripsi induk produk, catatan baris
DATA = HERE / "opname_lilysa.json"
API_BAWAAN = os.environ.get("KN_OPNAME_API") or "http://localhost:8001/api"
GUDANG_KODE = "RCM-WOVEN"
BIN_KODE = "A1-01"
PT = "ent_kanda"
PRINTER_KODE = "CP30EN-RCM-WOVEN-1"
PRINTER_NAMA = "CP30EN Rancamalang Gudang Woven 1"
NAMA_INDUK = "LILYSA LOKAL"
WARNA, KODE_WARNA, KODE_OPSI_WARNA = "HITAM", "2", "2HITAM"
GRADE = "A"
SATUAN = "yard"
JUMLAH_ROLL = 48
TOTAL_PANJANG = 2531.0
SESI_FIELD = "opname_lilysa_sesi"            # penanda dokumen `sessions` sementara (nilai = nama skrip)
WIB = timezone(timedelta(hours=7))
EPS = 0.001


def jam() -> str:
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")


class Pencatat:
    """Cetak ke layar (dan berkas bila diberi) dengan cap waktu WIB."""

    def __init__(self, berkas: str = "") -> None:
        self.berkas = berkas
        if berkas:
            Path(berkas).parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, msg: str = "") -> None:
        line = f"[{jam()}] {msg}" if msg else ""
        print(line, flush=True)
        if self.berkas:
            with open(self.berkas, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


# ─── Data opname pemilik ─────────────────────────────────────────────────────────────────────────────────────────────
def catatan_baris(r: Dict[str, Any]) -> str:
    """Catatan baris pendaftaran = rujukan baris berkas opname + penanda (kunci idempotensi per roll)."""
    return (f"Opname 18 Des 2026 · Excel baris {r['baris_excel']} · {r['lot']} roll ke-{r['urut_di_lot']} · "
            f"{r['panjang']:g} {r['satuan']} · {TANDA}")


def muat_data() -> Dict[str, Any]:
    """Baca & periksa `opname_lilysa.json` (48 roll, satu produk, total 2.531 yard). Salah → berhenti."""
    d = json.loads(DATA.read_text(encoding="utf-8"))
    rows: List[Dict[str, Any]] = d.get("roll") or []
    salah = []
    if len(rows) != JUMLAH_ROLL:
        salah.append(f"jumlah roll {len(rows)} ≠ {JUMLAH_ROLL}")
    sig = {(r.get("pt"), r.get("kelompok"), r.get("grade"), r.get("nama"), r.get("warna"), r.get("satuan"))
           for r in rows}
    if sig != {("Kanda", "WOVEN", GRADE, NAMA_INDUK, f"{KODE_WARNA}/{WARNA}", SATUAN)}:
        salah.append(f"isi produk/PT/satuan tidak seragam: {sorted(sig)}")
    total = round(sum(float(r.get("panjang") or 0) for r in rows), 3)
    if abs(total - TOTAL_PANJANG) > EPS:
        salah.append(f"total panjang {total:g} ≠ {TOTAL_PANJANG:g}")
    if any(not (0 < float(r.get("panjang") or 0) <= 1000) for r in rows):
        salah.append("ada panjang ≤ 0 atau > 1.000")
    keys = [catatan_baris(r) for r in rows]
    if len(set(keys)) != len(keys):
        salah.append("baris ganda (Excel baris + lot + urutan)")
    if salah:
        raise SystemExit("Data opname tidak sah: " + "; ".join(salah))
    for r, k in zip(rows, keys):
        r["catatan"] = k
    return d


def ringkas_lot(rows: List[Dict[str, Any]]) -> str:
    per: Dict[str, List[float]] = {}
    for r in rows:
        per.setdefault(r["lot"], []).append(float(r["panjang"]))
    urut = sorted(per, key=lambda x: int("".join(c for c in x if c.isdigit()) or 0))
    return ", ".join(f"{lot}: {len(per[lot])} roll {sum(per[lot]):g} yd" for lot in urut)


# ─── Klien HTTP endpoint resmi + sesi sementara ──────────────────────────────────────────────────────────────────────
class ApiError(RuntimeError):
    def __init__(self, method: str, path: str, status: int, detail: Any):
        super().__init__(f"{method} {path} → {status}: {str(detail)[:700]}")
        self.status, self.detail = status, detail


class Klien:
    """Satu klien HTTP ke backend yang sedang berjalan; identitas tiap akun = Bearer sesi sementara."""

    def __init__(self, api: str, nama_skrip: str, menit: int = 60) -> None:
        import httpx
        self.api = api.rstrip("/")
        self.nama = nama_skrip
        self.menit = menit
        self.http = httpx.AsyncClient(base_url=self.api, timeout=180)
        self._token: Dict[str, str] = {}          # user_id → token (TIDAK pernah dicetak)
        self.akun: Dict[str, Dict[str, Any]] = {}

    async def bersihkan_basi(self) -> int:
        """Sesi sementara skrip ini yang tertinggal dari jalan sebelumnya (sudah kedaluwarsa) dihapus."""
        res = await db.sessions.delete_many({SESI_FIELD: self.nama, "expires_at": {"$lt": datetime.now(timezone.utc)}})
        return res.deleted_count

    async def masuk(self, user: Dict[str, Any]) -> None:
        if user["id"] in self._token:
            return
        token = secrets.token_urlsafe(32)
        await db.sessions.insert_one({
            "id": new_id("session"), "token": token, "user_id": user["id"], "created_at": now_iso(),
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=self.menit), "fixed_expiry": True,
            SESI_FIELD: self.nama, "purpose": f"{TANDA} {self.nama} (sesi sementara skrip, tanpa sandi)"})
        self._token[user["id"]] = token
        self.akun[user["id"]] = user
        try:
            me = await self.call("GET", "/auth/me", user=user, entity=PT)
        except ApiError as exc:
            raise SystemExit(
                f"Backend {self.api} tidak mengenali sesi sementara ({exc.status}). Pastikan skrip berjalan DI DALAM "
                f"kontainer backend yang sama (DB_NAME={os.environ.get('DB_NAME')}) dan --api menunjuk backend itu.")
        if me.get("id") != user["id"]:
            raise SystemExit("Backend menjawab akun lain untuk sesi sementara — berhenti.")
        user["_perms"] = me.get("permissions") or {}

    def boleh(self, user: Dict[str, Any], modul: str, aksi: str) -> bool:
        p = (user.get("_perms") or {}).get(modul)
        if isinstance(p, dict):
            return bool(p.get(aksi))
        return bool(p) and (aksi in p or "*" in p)

    async def call(self, method: str, path: str, *, user: Dict[str, Any], json: Any = None, entity: str = PT,
                   params: Optional[Dict[str, Any]] = None, idem: str = "") -> Any:
        headers = {"Authorization": f"Bearer {self._token[user['id']]}"}
        if entity:
            headers["X-Entity-Id"] = entity
        if idem:
            headers["Idempotency-Key"] = idem
        self.http.cookies.clear()
        r = await self.http.request(method, path, json=json, params=params, headers=headers)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except Exception:  # noqa: BLE001
                detail = r.text
            raise ApiError(method, path, r.status_code, detail)
        return r.json() if r.content else {}

    async def hapus_sesi(self) -> None:
        toks = list(self._token.values())
        self._token.clear()
        if toks:
            await db.sessions.delete_many({"token": {"$in": toks}})

    async def tutup(self) -> None:
        try:
            await self.hapus_sesi()
        finally:
            await self.http.aclose()


async def cari_akun(email: str = "") -> Dict[str, Any]:
    """Akun aktif yang SUDAH ADA (email tertentu, atau admin aktif pertama seperti `demo_api.system_admin`)."""
    proj = {"_id": 0, "password_hash": 0}
    if email:
        u = await db.users.find_one({"email": email.strip().lower(), "status": "active"}, proj)
        if not u:
            raise SystemExit(f"Akun aktif {email} tidak ditemukan.")
        return u
    u = await db.users.find_one({"role": "admin", "status": "active", "training_batch": {"$exists": False}}, proj,
                                sort=[("created_at", 1)])
    if not u:
        raise SystemExit("Tidak ada akun admin aktif.")
    return u


# ─── Bacaan keadaan (hanya baca) ─────────────────────────────────────────────────────────────────────────────────────
async def gudang() -> Dict[str, Any]:
    wh = await db.warehouses.find_one({"code": GUDANG_KODE}, {"_id": 0})
    if not wh:
        raise SystemExit(f"Gudang {GUDANG_KODE} tidak ditemukan.")
    return wh


def bin_gudang(wh: Dict[str, Any]) -> Dict[str, Any]:
    """Bin A1-01 lewat penelusur struktur gudang yang sama dengan cakupan sesi (`location_service.flatten_bins`)."""
    from services.location_service import flatten_bins
    hits = [b for b in flatten_bins(wh) if b.get("code") == BIN_KODE]
    if len(hits) != 1:
        raise SystemExit(f"Bin {BIN_KODE} di {GUDANG_KODE}: ditemukan {len(hits)} (harus tepat 1).")
    return hits[0]


async def roll_di_bin(wh_id: str, bin_id: str) -> int:
    """Roll fisik bersisa yang SEKARANG tercatat di bin (pendaftaran akan menganggapnya 'hilang' bila tak terdaftar)."""
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    return await db.inventory_rolls.count_documents({"warehouse_id": wh_id, "bin_id": bin_id,
                                                     "length_remaining": {"$gt": 0},
                                                     "status": {"$in": list(PHYSICAL_ROLL_STATUSES)}})


async def cari_printer() -> Optional[Dict[str, Any]]:
    return await db.rfid_devices.find_one({"code": PRINTER_KODE}, {"_id": 0, "api_key": 0})


async def cari_induk() -> Optional[Dict[str, Any]]:
    return await db.product_templates.find_one({"name": NAMA_INDUK, "description": {"$regex": TANDA}}, {"_id": 0},
                                               sort=[("created_at", 1)])


async def cari_produk(tpl: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not tpl:
        return None
    return await db.products.find_one({"template_id": tpl["id"], "status": "active"}, {"_id": 0},
                                      sort=[("created_at", 1)])


async def lilysa_lain() -> List[Dict[str, Any]]:
    """Induk/produk LILYSA yang BUKAN buatan skrip ini (dibuat orang di layar) — skrip tidak membuat kembarannya."""
    rx = {"$regex": "LILYSA", "$options": "i"}
    out = [{"jenis": "induk", "id": t["id"], "nama": t.get("name"), "kode": t.get("sku_prefix")}
           async for t in db.product_templates.find({"name": rx, "description": {"$not": {"$regex": TANDA}}},
                                                    {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1})]
    mine = await cari_induk()
    q: Dict[str, Any] = {"name": rx}
    if mine:
        q["template_id"] = {"$ne": mine["id"]}
    out += [{"jenis": "produk", "id": p["id"], "nama": p.get("name"), "kode": p.get("sku")}
            async for p in db.products.find(q, {"_id": 0, "id": 1, "name": 1, "sku": 1})]
    return out


async def cari_sesi() -> Optional[Dict[str, Any]]:
    """Sesi pendaftaran bertanda yang TERBARU (status apa pun)."""
    return await db.cycle_count_sessions.find_one({"mode": "registration", "notes": {"$regex": TANDA}},
                                                  {"_id": 0, "roll_count": 0}, sort=[("created_at", -1)])


async def baris_sesi(sid: str) -> List[Dict[str, Any]]:
    return await db.initial_registration_lines.find({"session_id": sid, "status": {"$in": ["draft", "applied"]}},
                                                    {"_id": 0}).sort("created_at", 1).to_list(5000)


def label_status(s: Optional[Dict[str, Any]]) -> str:
    if not s:
        return "belum ada"
    st = s.get("status")
    if st == "pending_approval":
        return ("menunggu langkah 2 (Finance)" if (s.get("registration") or {}).get("count_approval")
                else "menunggu langkah 1 (Setujui hitungan)")
    return {"draft": "draf", "running": "berjalan", "approved": "DISETUJUI", "rejected": "DITOLAK",
            "approved_with_exceptions": "disetujui dengan pengecualian"}.get(st, st or "?")
