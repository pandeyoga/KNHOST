"""G1-B (keputusan pemilik 23 Des) — PRINTER TUJUAN label, terpisah dari gudang roll.

Tidak semua gudang punya printer, dan printer tidak dibatasi per gudang: printer aktif mana pun boleh dipakai semua akun
gudang. Yang dipisah di sini:

* **gudang job** (`warehouse_id`) = gudang ROLL — isi label, cakupan lokasi tugas, dan tugas verifikasi tetap ikut roll;
* **printer tujuan** (`target_device_id`, `target_device_name`, `target_warehouse_id`, `target_warehouse_name`) = printer
  yang akan mencetaknya, boleh di gudang lain.

Job tanpa printer tujuan (job lama, pemanggil tanpa pilihan) berperilaku seperti dulu: diambil printer mana pun di gudang
roll. Kontrak ke connector printer (`kn-printer-1`) tidak berubah — yang berubah hanya job mana yang diberikan ERP.
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from db import db

#: field printer tujuan di `rfid_print_jobs`
FIELDS = ("target_device_id", "target_device_name", "target_warehouse_id", "target_warehouse_name")
_KOSONG = {"$in": [None, ""]}
JENIS_LABEL = {"rfid_tag": "Label RFID", "qr_label": "Label QR"}


# ─── Job mana milik printer mana ─────────────────────────────────────────────
def job_untuk_q(device: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan kueri: job yang boleh diambil printer ini — ditujukan kepadanya, atau tanpa printer tujuan di gudangnya."""
    return {"$or": [{"target_device_id": device["id"]},
                    {"target_device_id": _KOSONG, "warehouse_id": device.get("warehouse_id")}]}


def job_milik_printer(job: Dict[str, Any], device: Dict[str, Any]) -> bool:
    """Job boleh DIBUKA printer ini lewat jalur perangkat: satu gudang (perilaku lama), ditujukan kepadanya, atau pernah
    dikerjakannya (job yang sudah dipindah ke printer lain: hasil label yang sempat dicetaknya tidak boleh hilang)."""
    did = device["id"]
    if job.get("target_device_id") == did or (job.get("lease") or {}).get("device_id") == did:
        return True
    if not job.get("target_device_id") and job.get("warehouse_id") == device.get("warehouse_id"):
        return True
    return any(a.get("device_id") == did for a in job.get("attempts") or []) \
        or any(i.get("start_device_id") == did for i in job.get("items") or [])


def antrean_q(warehouse_id: Any, device_id: Optional[str] = None,
              device_warehouse_id: Optional[str] = None) -> Dict[str, Any]:
    """Job yang mengantre di printer yang sama: printer tujuan `device_id`, atau (tanpa tujuan) printer gudang itu."""
    if device_id:
        return job_untuk_q({"id": device_id, "warehouse_id": device_warehouse_id})
    return {"$or": [{"target_device_id": _KOSONG, "warehouse_id": warehouse_id}, {"target_warehouse_id": warehouse_id}]}


def gudang_q(warehouse_filter: Any) -> Dict[str, Any]:
    """Saringan daftar job per gudang: gudang ROLL atau gudang PRINTER tujuannya (petugas di tempat printer melihat label
    yang akan keluar di sana). Saringan "selain gudang uji" (`$nin`) hanya menilai gudang roll."""
    if not warehouse_filter:
        return {}
    if isinstance(warehouse_filter, dict) and "$in" not in warehouse_filter:
        return {"warehouse_id": warehouse_filter}
    return {"$or": [{"warehouse_id": warehouse_filter}, {"target_warehouse_id": warehouse_filter}]}


def tujuan_job(job: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Field printer tujuan sebuah job (untuk job pengganti: cetak ulang mengikuti printer yang sama)."""
    return {k: job.get(k) for k in FIELDS} if job.get("target_device_id") else None


# ─── Pilihan printer ─────────────────────────────────────────────────────────
async def _nama_gudang(ids: List[str]) -> Dict[str, str]:
    from services.warehouse_scope_service import wh_label
    return {w["id"]: wh_label(w) async for w in db.warehouses.find(
        {"id": {"$in": [i for i in ids if i]}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}


def jenis_bisa(caps: List[str]) -> List[str]:
    from services.rfid_printer_protocol import KIND_CAPABILITY
    return [k for k in JENIS_LABEL if KIND_CAPABILITY[k] in caps]


def keadaan(p: Dict[str, Any]) -> Dict[str, Any]:
    """Keadaan printer untuk manusia dari `rfid_print_plan.printer_row`: siap | periksa | mati."""
    from services.rfid_print_plan import PRINTER_STATE_LABEL, waktu_wib
    if not p["online"]:
        sejak = waktu_wib(p.get("last_heartbeat"))
        return {"status": "mati", "siap": False, "status_label": "Mati" + (f" — terakhir hidup {sejak}" if sejak else "")}
    if p["printer_ready"]:
        return {"status": "siap", "siap": True,
                "status_label": "Sedang mencetak" if p.get("printer_state") == "printing" else "Siap"}
    st = p.get("printer_state") or "unknown"
    return {"status": "periksa", "siap": False,
            "status_label": "Hidup, belum melapor siap" if st == "unknown" else PRINTER_STATE_LABEL.get(st, st)}


async def _printer_aktif() -> List[Dict[str, Any]]:
    from services import location_scope
    from services.rfid_service import DEVICE_SECRET_PROJECTION
    q: Dict[str, Any] = {"type": "printer", "enabled": {"$ne": False}}
    uji = await location_scope.test_warehouse_ids()
    if uji:
        q["warehouse_id"] = {"$nin": uji}
    return await db.rfid_devices.find(q, DEVICE_SECRET_PROJECTION).to_list(500)


async def daftar_printer(user_id: str = "", gudang: Optional[List[str]] = None,
                         kind: Optional[str] = None) -> Dict[str, Any]:
    """Semua printer AKTIF (gudang mana pun) untuk pemilih "Printer tujuan": yang di gudang sendiri dan yang siap di atas.
    `gudang` = gudang roll / lokasi kerja; `kind` = hanya printer yang bisa mencetak jenis label itu. Printer yang
    terakhir dipilih pengguna ditandai (`dipilih`)."""
    from services.rfid_print_plan import printer_row
    devs = await _printer_aktif()
    nama = await _nama_gudang([d.get("warehouse_id") for d in devs])
    sendiri = set(gudang or [])
    ingat = (await _ingatan(user_id)) if user_id else {}
    rows = []
    for d in devs:
        p = printer_row(d)
        bisa = jenis_bisa(p["capabilities"])
        if kind and kind not in bisa:
            continue
        rows.append({"id": d["id"], "nama": d.get("name") or d.get("code") or "Printer", "kode": d.get("code"),
                     "warehouse_id": d.get("warehouse_id"),
                     "lokasi": " · ".join(x for x in (nama.get(d.get("warehouse_id")) or "", d.get("location") or "") if x)
                     or "Lokasi belum diisi",
                     "gudang_sendiri": d.get("warehouse_id") in sendiri, "bisa": bisa, "antrean_label": 0,
                     **keadaan(p)})
    antre = await _antrean_per_printer([r["id"] for r in rows])
    for r in rows:
        r["antrean_label"] = antre.get(r["id"], 0)
    rows.sort(key=lambda r: (0 if r["gudang_sendiri"] and r["siap"] else 1 if r["siap"] else
                             2 if r["gudang_sendiri"] else 3, r["nama"].lower(), r["id"]))
    ids = {r["id"] for r in rows}
    terakhir = ingat.get(kind or "terakhir") or ingat.get("terakhir")
    return {"count": len(rows), "printers": rows, "dipilih": terakhir if terakhir in ids else None}


async def _antrean_per_printer(ids: List[str]) -> Dict[str, int]:
    """Label yang menunggu dan memang ditujukan ke tiap printer."""
    out: Dict[str, int] = {}
    if not ids:
        return out
    async for j in db.rfid_print_jobs.find(
            {"target_device_id": {"$in": ids}, "status": {"$in": ["queued", "printing"]}},
            {"_id": 0, "target_device_id": 1, "counts.pending": 1, "item_count": 1}):
        out[j["target_device_id"]] = out.get(j["target_device_id"], 0) \
            + int((j.get("counts") or {}).get("pending", j.get("item_count")) or 0)
    return out


async def ambil_printer(printer_id: str, kind: Optional[str] = None) -> Dict[str, Any]:
    """Printer tujuan yang dipilih pengguna: harus ada, aktif, dan (bila `kind` diberi) bisa mencetak jenis label itu.
    Printer yang MATI tetap boleh dipilih — labelnya menunggu di antrean printer itu."""
    from services.rfid_printer_protocol import _caps
    from services.rfid_service import DEVICE_SECRET_PROJECTION
    d = await db.rfid_devices.find_one({"id": printer_id, "type": "printer"}, DEVICE_SECRET_PROJECTION)
    if not d:
        raise HTTPException(status_code=404, detail="Printer tujuan tidak ditemukan — muat ulang daftar printer.")
    nama = d.get("name") or d.get("code") or "Printer ini"
    if d.get("enabled") is False:
        raise HTTPException(status_code=400, detail=f"{nama} sudah dinonaktifkan — pilih printer lain.")
    if kind and kind not in jenis_bisa(_caps(d)):
        bisa = " dan ".join(JENIS_LABEL[k] for k in jenis_bisa(_caps(d))) or "jenis label lain"
        raise HTTPException(status_code=400, detail=(
            f"{nama} hanya mencetak {bisa} — pilih printer yang bisa mencetak {JENIS_LABEL.get(kind, kind)}."))
    return d


async def tujuan_dari(device: Dict[str, Any]) -> Dict[str, Any]:
    nama = await _nama_gudang([device.get("warehouse_id")])
    return {"target_device_id": device["id"], "target_device_name": device.get("name") or device.get("code") or "Printer",
            "target_warehouse_id": device.get("warehouse_id") or "",
            "target_warehouse_name": nama.get(device.get("warehouse_id")) or ""}


async def tujuan_pilihan(printer_id: Optional[str], kind: str) -> Optional[Dict[str, Any]]:
    """Field printer tujuan job dari pilihan pengguna; tanpa pilihan → None (printer mana pun di gudang roll)."""
    pid = (printer_id or "").strip()
    return await tujuan_dari(await ambil_printer(pid, kind)) if pid else None


async def _ingatan(user_id: str) -> Dict[str, Any]:
    u = await db.users.find_one({"id": user_id}, {"_id": 0, "printer_tujuan": 1}) or {}
    return u.get("printer_tujuan") or {}


async def ingat_printer(user_id: str, kind: str, printer_id: Optional[str]) -> None:
    """Pilihan terakhir pengguna (per jenis label), dipakai komputer dan HP."""
    if user_id and printer_id:
        await db.users.update_one({"id": user_id}, {"$set": {f"printer_tujuan.{kind}": printer_id,
                                                             "printer_tujuan.terakhir": printer_id}})


# ─── Pindah printer ──────────────────────────────────────────────────────────
async def pindah_printer(job_id: str, printer_id: str, scope_ids: List[str], actor: str) -> Dict[str, Any]:
    """Pindahkan label yang BELUM mulai dicetak ke printer lain. Atomik terhadap printer yang sedang mengambilnya: hanya
    menang bila tidak ada label berstatus sedang dicetak; klaim printer lama dilepas dan nomor revisi naik, jadi printer
    lama tidak bisa lagi memulai label mana pun dari job ini (satu label tidak pernah keluar di dua printer)."""
    from core_utils import now_iso
    from services import rfid_print_service as rps
    job = await rps.get_print_job(job_id, scope_ids)
    job = await rps.ensure_item_ids(job)
    kind = job.get("kind") or "rfid_tag"
    if job.get("status") not in rps.OPEN_PRINT_PHASE or not any(i.get("status") == "pending" for i in job.get("items") or []):
        raise HTTPException(status_code=409, detail="Tidak ada label yang masih menunggu di antrean ini — muat ulang.")
    dev = await ambil_printer(printer_id, "rfid_tag" if kind == "text_reprint" else kind)
    if job.get("target_device_id") == dev["id"]:
        raise HTTPException(status_code=400, detail="Label ini sudah menunggu di printer itu.")
    baru = await tujuan_dari(dev)
    won = await db.rfid_print_jobs.find_one_and_update(
        {"id": job_id, "status": {"$in": list(rps.OPEN_PRINT_PHASE)}, "items.status": {"$nin": ["started"]},
         "revision": job.get("revision") or 1},
        {"$set": {**baru, "updated_at": now_iso()}, "$unset": {"lease": ""}, "$inc": {"revision": 1},
         "$push": {"pindah_printer": {"$each": [{"at": now_iso(), "by": actor, "dari": job.get("target_device_name") or "",
                                                 "dari_id": job.get("target_device_id") or "",
                                                 "ke": baru["target_device_name"], "ke_id": dev["id"]}], "$slice": -20}}},
        projection={"_id": 0, "id": 1})
    if not won:
        raise HTTPException(status_code=409, detail=(
            "Printer sudah mulai mencetak label ini, jadi tidak bisa dipindah. Tunggu selesai, atau putuskan label yang "
            "macet lewat Tinjau."))
    await rps.refresh_job(job_id)
    return await rps.get_print_job(job_id, scope_ids)
