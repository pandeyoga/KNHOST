"""BSK-T10 (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.5, §9, §10, §11, §14) —
penghapusan barang BS yang tidak laku: ajukan, putuskan (setujui / tolak), beban penghapusan bila barangnya masih
bernilai.

`ajukan` (izin `bs.create`):
  PERIKSA  semua barang ada dan milik PT itu (404), grade BS (`BUKAN_BS`), tidak dipesan / dipindah (`ROLL_DIPESAN`),
           status `available`/`damaged` dengan sisa > 0 dan tidak menunggu hapus / diklaim ke pemasok / menunggu QC
           (`BARANG_BERUBAH`). Satu barang ditolak = tanpa tulisan apa pun.
  NIAT     dokumen `bs_penghapusan` ber-id tetap `hbs_{kunci}` (nomor `HBS-`, `menunggu`): per barang
           `status_sebelum` dan nilai buku (`roll_service.roll_value_cents`), `total_nilai`, potret kontrol dua orang
           `hapus_bs`.
  EFEK     tiap barang `→ hold` + `bs_hapus_id` (CAS status asal, sisa, nilai, tidak dipesan / dipindah) — tidak bisa
           dijual. Kalah CAS (barang berubah di sela) → barang yang sudah ditahan dilepas lagi, niat yang lahir di
           panggilan ini dicabut, 409 `BARANG_BERUBAH`.
  Kirim ulang `kunci` sama = dokumen yang sama (barang yang belum ditahan diteruskan; kalah CAS = 409 tanpa melepas atau
  menghapus apa pun — dokumennya sudah bernomor dan mungkin sudah di antrean); `kunci` sama untuk PT/barang lain → 409
  `KUNCI_BENTROK`.
`putuskan` (izin `bs.approve`; pengaju ≠ pemutus menurut potret `kontrol.hapus_bs.*` saat diajukan):
  setujui  PERIKSA (baca saja) semua barang masih `hold` dengan id ini, sisa dan nilai sama (`BARANG_BERUBAH`); bila
           bernilai, baris jurnal lolos `gl_service.preflight_entry` (`PERIODE_ATAU_AKUN`) → CAS dokumen
           `menunggu → disetujui` (satu pemenang; kalah = `PENGHAPUSAN_SUDAH_DIPUTUS`) → `_selesaikan`.
  tolak    alasan wajib (`ALASAN_WAJIB`) → CAS `menunggu → ditolak` → barang kembali ke `status_sebelum`.
`_selesaikan` (juga jalur ulang Posting Gagal: `lanjutkan`) bisa diteruskan dari langkah mana pun: per barang mutasi
`bs_dihapus` ber-id tetap → `hold → consumed` (sisa 0, CAS `bs_hapus_id`/sisa/nilai) → tag RFID hidup dipensiunkan
(`bs_dihapus`); hasil per barang dicatat (`items[].hasil` = dihapus | berubah) → JURNAL `post_durable` →
`post_bs_penghapusan` (Dr `persediaan.penghapusan` / Cr persediaan = Σ nilai barang yang dihapus; 0 → tanpa jurnal,
`not_required`; PT mode adaptasi saat disetujui: `tanpa_jurnal`, mutasi bertanda `adaptasi`) → SELESAI. Dokumen
`disetujui` yang belum `selesai` (jurnal gagal, proses mati di langkah mana pun — juga sesudah jurnal terbit) tampil di
panel Posting Gagal. Akun hanya lewat pemetaan; modul ini tidak menulis kode akun.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import next_doc_number, now_iso, to_cents
from db import db
from pagination import envelope
from services import bs_nilai, roll_state
from services.adaptasi_service import penyesuaian_tanpa_jurnal
from services.book_date import tanggal_buku

COLL = "bs_penghapusan"
SOURCE_TYPE = "bs_penghapusan"
MUTASI = "bs_dihapus"
ALASAN_TAG = "bs_dihapus"
STATUS = ("menunggu", "disetujui", "ditolak", "selesai")
#: Status barang yang boleh diajukan hapus (§9.1).
ASAL_SAH = ("available", "damaged")
#: Status "sedang dipesan atau dipindah" (selain `length_reserved > 0` / `active_movement`) → `ROLL_DIPESAN`.
DIPESAN = ("reserved", "committed", "picked", "packed", "in_transit_transfer")
#: Kode §14 + kode pintu ini (`PENGHAPUSAN_TIDAK_DITEMUKAN`, `BARANG_WAJIB`, `KUNCI_*`; `ROLL_TIDAK_DITEMUKAN` dan
#: `PERIODE_ATAU_AKUN` sama dengan `bs_nilai`).
PESAN = {
    "BUKAN_BS": bs_nilai.PESAN["BUKAN_BS"],
    "BARANG_BERUBAH": bs_nilai.PESAN["BARANG_BERUBAH"],
    "ROLL_TIDAK_DITEMUKAN": bs_nilai.PESAN["ROLL_TIDAK_DITEMUKAN"],
    "ROLL_DIPESAN": "Roll {nomor} sedang dipesan atau dipindah — lepas dulu sebelum diproses.",
    "PENGHAPUSAN_SUDAH_DIPUTUS": "Pengajuan ini sudah diputus oleh {nama}. Muat ulang daftar.",
    "PENGHAPUSAN_TIDAK_DITEMUKAN": "Pengajuan penghapusan tidak ditemukan.",
    "BARANG_WAJIB": "Pilih barang yang dihapus.",
    "ROLL_DISISIHKAN": "{nomor} disisihkan untuk {nama}. Kabari dulu, lalu buka lagi pengajuan ini dan setujui. Kalau disetujui, sisihannya hilang.",
    "KUNCI_WAJIB": "Kunci kirim wajib diisi.",
    "KUNCI_BENTROK": "Permintaan ini sudah dipakai untuk barang lain — muat ulang layar lalu simpan lagi.",
}


def galat(status: int, kode: str, nomor: str = "", *, nama: str = "", pesan: str = "") -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": kode, "message": pesan or PESAN[kode].format(nomor=nomor, nama=nama)})


def _nomor(roll: Dict[str, Any]) -> str:
    return roll.get("roll_no") or roll["id"]


def _orang(actor: Dict[str, Any]) -> Dict[str, str]:
    return {"id": str((actor or {}).get("id") or ""), "name": str((actor or {}).get("name") or "")}


def _alasan_wajib(alasan: Any) -> str:
    from input_rules import reason_problem
    masalah = reason_problem(alasan)
    if masalah:
        raise galat(400, "ALASAN_WAJIB", pesan=masalah)
    return str(alasan).strip()


def _sen(roll: Dict[str, Any]) -> int:
    """Nilai buku dalam sen — aturan yang sama dengan rekonsiliasi persediaan (`roll_service.roll_value_cents`)."""
    from services.roll_service import roll_value_cents
    return roll_value_cents(roll)


async def _ambil(did: str) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one({"id": did}, {"_id": 0})


async def _boleh(actor: Dict[str, Any], entity_id: str) -> bool:
    from entity_scope import allowed_entities_for
    return bool(entity_id) and entity_id in await allowed_entities_for(actor or {})


# ── Ajukan ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tolak_ajukan(roll: Dict[str, Any]) -> str:
    """Kode galat PERIKSA ajukan satu barang ("" = lolos)."""
    if not bs_nilai.adalah_bs(roll.get("grade")):
        return "BUKAN_BS"
    if (roll.get("status") in DIPESAN or float(roll.get("length_reserved") or 0) > 0
            or (roll.get("active_movement") or {}).get("id")):
        return "ROLL_DIPESAN"
    if (roll.get("bs_hapus_id") or (roll.get("bs_po") or {}).get("keputusan") == "klaim" or roll.get("qc_task_id")
            or roll.get("status") not in ASAL_SAH or float(roll.get("length_remaining") or 0) <= 0):
        return "BARANG_BERUBAH"
    return ""


def _barang(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Satu baris `items[]`: potret barang saat diajukan (nilai, sisa, harga per satuan untuk CAS, status asal)."""
    return {"roll_id": roll["id"], "roll_no": _nomor(roll), "bentuk": roll.get("bentuk") or "roll",
            "product_id": roll.get("product_id") or "", "qty": roll.get("length_remaining"),
            "unit": roll.get("unit") or "",
            "nilai": _sen(roll) / 100, "unit_cost": roll.get("unit_cost"), "base_unit_cost": roll.get("base_unit_cost"),
            "status_sebelum": roll.get("status"), "hasil": ""}


async def _lepas_satu(doc: Dict[str, Any], it: Dict[str, Any], nama: str, alasan: str) -> None:
    """Barang yang masih ditahan dokumen ini → kembali ke `status_sebelum`; barang yang sudah lepas lewat jalur lain
    hanya dibersihkan penandanya (supaya bisa diproses lagi). Idempoten."""
    for _ in range(3):      # penandanya dibuang hanya dari roll yang tidak ditahan: `hold` tanpa rujukan = tidak ada yang bisa melepasnya
        if await roll_state.transition(
                it["roll_id"], it["status_sebelum"], from_="hold", reason=alasan, actor=nama, action="bs_hapus_dilepas",
                ref={"type": COLL, "id": doc["id"]}, extra_filter={"bs_hapus_id": doc["id"]}, unset=["bs_hapus_id"]):
            return
        await db.inventory_rolls.update_one({"id": it["roll_id"], "bs_hapus_id": doc["id"],
                                             "status": {"$nin": ["consumed", "hold"]}}, {"$unset": {"bs_hapus_id": ""}})
        if not await db.inventory_rolls.count_documents({"id": it["roll_id"], "bs_hapus_id": doc["id"], "status": "hold"}):
            return


async def _tahan(doc: Dict[str, Any], nama: str, *, baru: bool) -> None:
    """EFEK ajukan: tiap barang `→ hold` + `bs_hapus_id`. Kalah CAS → 409; hanya dokumen yang lahir di panggilan ini
    (`baru`) yang dilepas semua barangnya dan dicabut — kirim ulang tidak menghapus dokumen bernomor yang sudah ada."""
    for it in doc["items"]:
        ok = await roll_state.transition(
            it["roll_id"], "hold", from_=it["status_sebelum"],
            reason=f"Diajukan hapus {doc['number']} — {doc['alasan']}", actor=nama, action="bs_hapus_diajukan",
            ref={"type": COLL, "id": doc["id"]},
            extra_filter={"length_remaining": it["qty"], "unit_cost": it["unit_cost"],
                          "base_unit_cost": it["base_unit_cost"], "bs_hapus_id": {"$exists": False},
                          "grade": bs_nilai.GRADE_BS,      # PP-17 — mutunya dikoreksi naik di sela PERIKSA: bukan barang BS lagi
                          # tidak dipesan / dipindah di sela PERIKSA (sama dengan `_tolak_ajukan`)
                          "length_reserved": {"$not": {"$gt": 0}}, "active_movement.id": {"$in": [None, ""]}},
            extra_set={"bs_hapus_id": doc["id"]})
        if ok:
            continue
        kini = await db.inventory_rolls.find_one({"id": it["roll_id"]}, {"_id": 0, "status": 1, "bs_hapus_id": 1}) or {}
        if kini.get("status") == "hold" and kini.get("bs_hapus_id") == doc["id"]:
            continue   # sudah ditahan dokumen ini (kirim ulang / panggilan bersamaan)
        if not baru:   # kirim ulang: dokumen tetap; yang sudah ditahan ikut dokumennya (Tolak melepas semua)
            raise galat(409, "BARANG_BERUBAH", it["roll_no"])
        for lain in doc["items"]:
            await _lepas_satu(doc, lain, nama, f"Pengajuan hapus {doc['number']} dibatalkan: barang berubah")
        from services import doc_refs_service as _refs
        await _refs.safe_unlink_all("bs_penghapusan", doc["id"])   # INV-REF-04 — tautan balik sebelum niat dicabut
        await db[COLL].delete_one({"id": doc["id"], "status": "menunggu"})
        from services import pemegang_roll
        raise galat(409, "BARANG_BERUBAH", it["roll_no"], pesan=await pemegang_roll.alasan([await db.inventory_rolls.find_one({"id": it["roll_id"]}, {"_id": 0}) or {"id": it["roll_id"]}]))


async def _kirim_ulang(lama: Dict[str, Any], entity_id: str, ids: List[str], nama: str) -> Dict[str, Any]:
    if lama.get("entity_id") != entity_id or sorted(i["roll_id"] for i in lama.get("items") or []) != sorted(ids):
        raise galat(409, "KUNCI_BENTROK")
    if lama.get("status") == "menunggu":
        await _tahan(lama, nama, baru=False)
    return await _ambil(lama["id"]) or lama


async def ajukan(*, entity_id: str, roll_ids: List[str], alasan: str, actor: Dict[str, Any], kunci: str,
                 hari_ini: Optional[str] = None) -> Dict[str, Any]:
    """Ajukan hapus barang BS satu PT (lihat docstring modul). → dokumen `bs_penghapusan` (`menunggu`). `hari_ini`
    None = `tanggal_buku()` (tanggal pengajuan)."""
    from services import dual_control
    kunci = str(kunci or "").strip()
    if not kunci:
        raise galat(400, "KUNCI_WAJIB")
    alasan = _alasan_wajib(alasan)
    ids = list(dict.fromkeys(str(r) for r in (roll_ids or []) if r))
    if not ids:
        raise galat(400, "BARANG_WAJIB")
    if not await _boleh(actor, entity_id):
        raise galat(404, "ROLL_TIDAK_DITEMUKAN")
    nama = _orang(actor)["name"] or "Sistem"
    did = f"hbs_{kunci}"
    lama = await _ambil(did)
    if lama:
        return await _kirim_ulang(lama, entity_id, ids, nama)
    rolls = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)}
    from services import pemegang_roll
    for rid in ids:
        if rid not in rolls or rolls[rid].get("owner_entity_id") != entity_id:
            raise galat(404, "ROLL_TIDAK_DITEMUKAN")
    for rid in ids:
        kode = _tolak_ajukan(rolls[rid])
        # PP-06 — di bengkel, dipegang retur, disisihkan: ditolak dengan kalimat yang sama dengan layar lain
        sebab = "" if kode == "BUKAN_BS" else await pemegang_roll.alasan([rolls[rid]], abaikan=() if kode else ("tahanan", "hapus_bs", "klaim_bs", "qc_datang"))
        if kode or sebab:
            raise galat(409, kode or "ROLL_DIPEGANG", _nomor(rolls[rid]), pesan=sebab)
    items = [_barang(rolls[rid]) for rid in ids]
    total = sum(to_cents(it["nilai"]) for it in items) / 100
    potret = await dual_control.potret_keputusan("hapus_bs", entity_id, total)
    number = await next_doc_number("bs_penghapusan", "number", "HBS-", entity_id=entity_id)
    sekarang = now_iso()
    doc = {"id": did, "kunci": kunci, "number": number, "entity_id": entity_id, "status": "menunggu", "alasan": alasan,
           "items": items, "total_nilai": total, "kontrol_potret": potret, "diajukan_oleh": _orang(actor),
           "diajukan_pada": sekarang, "tanggal_ajukan": (hari_ini or "")[:10] or tanggal_buku(), "diputus_oleh": {},
           "diputus_pada": "", "alasan_putusan": "", "tanggal": "", "gl_status": "pending", "gl_error": "",
           "journal_entry_id": "", "journal_entry_ids": [], "created_at": sekarang, "updated_at": sekarang}
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError:   # panggilan bersamaan dengan kunci sama sudah mencatat niatnya
        lama = await _ambil(did)
        if not lama:
            raise
        return await _kirim_ulang(lama, entity_id, ids, nama)
    await _tahan(doc, nama, baru=True)
    return await _ambil(did) or doc


# ── Putuskan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _sudah_diputus(doc: Dict[str, Any]) -> HTTPException:
    return galat(409, "PENGHAPUSAN_SUDAH_DIPUTUS", nama=(doc.get("diputus_oleh") or {}).get("name") or "orang lain")


def _masih_sama(roll: Optional[Dict[str, Any]], it: Dict[str, Any], did: str) -> bool:
    """Barang masih seperti saat diajukan: ditahan dokumen ini, sisa dan nilai buku sama."""
    return bool(roll) and roll.get("status") == "hold" and roll.get("bs_hapus_id") == did \
        and roll.get("length_remaining") == it["qty"] and _sen(roll) == to_cents(it["nilai"])


async def _periksa_jurnal(doc: Dict[str, Any], nilai: float, tanggal: str) -> str:
    """PERIKSA jurnal (baris yang sama dengan poster) → "" bila lolos, selain itu teks galatnya."""
    from services import gl_service as gl
    try:
        await gl.preflight_entry(lines=gl.baris_bs_penghapusan(nilai, doc["number"]), entity_id=doc["entity_id"],
                                 date=tanggal, source_type=SOURCE_TYPE)
    except ValueError as exc:   # JournalValidationError / ClosedPeriodError
        return str(exc)[:300] or exc.__class__.__name__
    return ""


async def disisihkan(doc: Dict[str, Any]) -> Dict[str, str]:
    """PP-06 — {id roll: untuk siapa} barang di pengajuan ini yang masih disisihkan untuk pelanggan atau pesanan."""
    return {r["id"]: r["earmarked_for"].get("name") or "pelanggan" async for r in db.inventory_rolls.find(
        {"id": {"$in": [it["roll_id"] for it in doc.get("items") or []]}, "bs_hapus_id": doc["id"], "status": "hold", "earmarked_for.id": {"$gt": ""}},
        {"_id": 0, "id": 1, "earmarked_for": 1})}


async def putuskan(doc_id: str, *, setuju: bool, alasan: str, actor: Dict[str, Any],
                   hari_ini: Optional[str] = None, sisihan_dilihat: Iterable[str] = ()) -> Dict[str, Any]:
    """Setujui / tolak pengajuan yang `menunggu` (lihat docstring modul). Sudah diputus → 409
    `PENGHAPUSAN_SUDAH_DIPUTUS` (pengajuan ditolak yang barangnya belum sempat dilepas — proses mati — dilepas dulu,
    idempoten). `hari_ini` None = `tanggal_buku()` (tanggal buku jurnal). → dokumen sesudah putusan."""
    from services import approval_policy_service, dual_control
    actor = actor or {}
    doc = await _ambil(doc_id)
    if not doc or not await _boleh(actor, doc.get("entity_id") or ""):
        raise galat(404, "PENGHAPUSAN_TIDAK_DITEMUKAN")
    if doc.get("status") != "menunggu":
        if doc.get("status") == "ditolak":
            await _lepas_semua(doc)
        raise _sudah_diputus(doc)
    alasan = str(alasan or "").strip() if setuju else _alasan_wajib(alasan)
    pt, total = doc["entity_id"], float(doc.get("total_nilai") or 0)
    tindakan = "approve" if setuju else "reject"
    await approval_policy_service.guard_door("bs_penghapusan", actor, doc=doc, amount=total, action=tindakan)
    await dual_control.tolak_bila_pelaku_sama("hapus_bs", doc, actor, pt, nominal=total,
                                              pengaju=[(doc.get("diajukan_oleh") or {}).get("id") or ""],
                                              dua_orang=dual_control.dua_orang_dari(doc.get("kontrol_potret")),
                                              tindakan=tindakan)
    if setuju:
        for rid, untuk in (await disisihkan(doc)).items():      # penyetuju melihat dulu untuk siapa barangnya disisihkan
            if rid not in set(sisihan_dilihat):
                raise galat(409, "ROLL_DISISIHKAN", next(it["roll_no"] for it in doc["items"] if it["roll_id"] == rid), nama=untuk)
        return await _setujui(doc, alasan, actor, hari_ini)
    return await _tolak(doc, alasan, actor)


async def _setujui(doc: Dict[str, Any], alasan: str, actor: Dict[str, Any], hari_ini: Optional[str]) -> Dict[str, Any]:
    from services import gl_service as gl
    tanggal = (hari_ini or "")[:10] or tanggal_buku()
    ids = [it["roll_id"] for it in doc["items"]]
    rolls = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)}
    # ── PERIKSA semua barang dan jurnal dulu (baca saja): satu gagal = tanpa tulisan apa pun ──
    habis = [it for it in doc["items"] if (rolls.get(it["roll_id"]) or {}).get("status") == "consumed"]   # PP-06 (PG-956) — keburu keluar lewat opname
    for it in doc["items"]:
        if it not in habis and not _masih_sama(rolls.get(it["roll_id"]), it, doc["id"]):
            raise galat(409, "BARANG_BERUBAH", it["roll_no"])
    if len(habis) == len(doc["items"]):
        raise galat(409, "BARANG_BERUBAH", pesan=f"Semua barang di {doc['number']} sudah keluar dari stok lewat opname. Tolak pengajuan ini, tidak ada lagi yang dihapus.")
    total = round(sum(float(it.get("nilai") or 0) for it in doc["items"] if it not in habis), 2) if habis else float(doc.get("total_nilai") or 0)
    tanpa = await penyesuaian_tanpa_jurnal(doc["entity_id"])   # G1-I — PT mode adaptasi: dihapus tanpa jurnal
    if total > gl.EPS and not tanpa:
        masalah = await _periksa_jurnal(doc, total, tanggal)
        if masalah:
            raise galat(409, bs_nilai.KODE_JURNAL, pesan=masalah)
    sekarang = now_iso()
    res = await db[COLL].update_one({"id": doc["id"], "status": "menunggu"}, {"$set": {
        "status": "disetujui", "diputus_oleh": _orang(actor), "diputus_pada": sekarang, "alasan_putusan": alasan,
        "tanggal": tanggal, "gl_status": "pending", "gl_error": "", "updated_at": sekarang,
        **({"items": [{**it, "hasil": "berubah", "catatan": "sudah keluar dari stok lewat opname sebelum disetujui"} if it in habis else it
                      for it in doc["items"]]} if habis else {}),
        **({"tanpa_jurnal": True} if tanpa else {})}})
    if not res.modified_count:   # kalah dari putusan bersamaan
        raise _sudah_diputus(await _ambil(doc["id"]) or doc)
    return await _selesaikan(doc["id"], ulang=False)


async def _tolak(doc: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    sekarang = now_iso()
    res = await db[COLL].update_one({"id": doc["id"], "status": "menunggu"}, {"$set": {
        "status": "ditolak", "diputus_oleh": _orang(actor), "diputus_pada": sekarang, "alasan_putusan": alasan,
        "gl_status": "not_required", "gl_error": "", "updated_at": sekarang}})
    if not res.modified_count:
        raise _sudah_diputus(await _ambil(doc["id"]) or doc)
    await _lepas_semua(await _ambil(doc["id"]) or doc)
    return await _ambil(doc["id"]) or doc


async def _lepas_semua(doc: Dict[str, Any]) -> None:
    nama = (doc.get("diputus_oleh") or {}).get("name") or "Sistem"
    for it in doc.get("items") or []:
        await _lepas_satu(doc, it, nama, f"Pengajuan hapus {doc['number']} ditolak — {doc.get('alasan_putusan') or ''}")


async def sapu(sejak: str, basi: str) -> int:
    """PP-06 — penyapu berkala (`niat.sapu`): server mati selagi barang satu pengajuan ditahan atau dilepas satu per satu; sisanya dituntaskan. Yang
    disetujui diteruskan jalur Posting Gagal. Barang yang keburu berubah tetap dinilai saat pengajuannya diputus. → jumlah pengajuan."""
    n = 0
    async for doc in db[COLL].find({"status": {"$in": ["menunggu", "ditolak"]}, "updated_at": {"$gt": sejak, "$lt": basi}}, {"_id": 0}):
        ids = [it["roll_id"] for it in doc["items"]]
        if doc["status"] == "ditolak":
            if await db.inventory_rolls.count_documents({"id": {"$in": ids}, "bs_hapus_id": doc["id"], "status": "hold"}):
                await _lepas_semua(doc)
                n += 1
        elif await db.inventory_rolls.count_documents({"id": {"$in": ids}, "bs_hapus_id": {"$exists": False}, "status": {"$in": list(ASAL_SAH)}}):
            try:
                await _tahan(doc, (doc.get("diajukan_oleh") or {}).get("name") or "Sistem", baru=False)
                n += 1
            except HTTPException:
                pass
            kini = await _ambil(doc["id"]) or {}
            if kini.get("status") == "ditolak":      # ditolak orang selagi penyapu menahan sisanya: yang baru saja ditahan ikut dilepas
                await _lepas_semua(kini)
    return n


# ── Selesaikan (setujui & jalur ulang) ───────────────────────────────────────────────────────────────────────────────
async def _hapus_satu(doc: Dict[str, Any], it: Dict[str, Any], nama: str) -> str:
    """Satu barang → `consumed` (sisa 0) + mutasi `bs_dihapus` ber-id tetap. → "dihapus" | "berubah" (kalah CAS dari
    perubahan lain sesudah PERIKSA: mutasi dicabut, barang dikembalikan / penandanya dibersihkan)."""
    did, rid = doc["id"], it["roll_id"]
    kini = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "status": 1, "bs_hapus_id": 1,
                                                           "warehouse_id": 1, "lot": 1, "lot_id": 1, "roll_no": 1, "product_id": 1,
                                                           "owner_entity_id": 1, "earmarked_for": 1}) or {}
    if kini.get("status") == "consumed" and kini.get("bs_hapus_id") == did:
        return "dihapus"   # sudah dikonsumsi dokumen ini (proses sebelumnya mati sebelum mencatat hasilnya)
    mid = f"mov_{did}_{rid}"
    await db.inventory_movements.update_one({"id": mid}, {"$setOnInsert": {
        "id": mid, "product_id": it.get("product_id"), "warehouse_id": kini.get("warehouse_id") or "",
        "owner_entity_id": doc["entity_id"], "movement_type": MUTASI, "direction": "out",
        "quantity": round(float(it.get("qty") or 0), 2), "unit": it.get("unit") or "", "roll_id": rid, "qty_rolls": 1,
        "lot": kini.get("lot") or "", "lot_id": kini.get("lot_id") or "",
        "ref_type": COLL, "ref_id": did, "source_document": doc["number"], "note": doc.get("alasan") or "",
        "created_by": nama, "timestamp": now_iso(), **({"adaptasi": True} if doc.get("tanpa_jurnal") else {})}},
        upsert=True)
    ok = await roll_state.transition(
        rid, "consumed", from_="hold", reason=f"Penghapusan BS {doc['number']} disetujui — {doc.get('alasan') or ''}",
        actor=nama, action=MUTASI, ref={"type": COLL, "id": did},
        extra_filter={"bs_hapus_id": did, "length_remaining": it["qty"], "unit_cost": it["unit_cost"],
                      "base_unit_cost": it["base_unit_cost"]},
        extra_set={"length_remaining": 0, "earmarked_for": None})
    if ok:
        if (kini.get("earmarked_for") or {}).get("id"):
            from services.roll_ditolak_pesanan import kabari_sisihan_habis
            await kabari_sisihan_habis({**kini, "id": rid}, f"dihapus dari stok ({doc['number']})")
        return "dihapus"
    kini = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "status": 1, "bs_hapus_id": 1}) or {}
    if kini.get("status") == "consumed" and kini.get("bs_hapus_id") == did:
        return "dihapus"   # panggilan bersamaan dengan dokumen yang sama
    await db.inventory_movements.delete_one({"id": mid})
    await _lepas_satu(doc, it, nama, f"Penghapusan BS {doc['number']}: barang berubah sebelum dihapus")
    return "berubah"


async def _selesaikan(did: str, *, ulang: bool) -> Dict[str, Any]:
    """Teruskan dokumen `disetujui` dari langkah tercatat (lihat docstring modul). `ulang` = jalur Posting Gagal: jurnal
    yang masih gagal melempar."""
    from services import gl_service as gl
    from services.rfid_print_service import retire_roll_identity   # PRN-ERP P8 — tag hidup + item cetak antre roll itu
    doc = await _ambil(did)
    if not doc or doc.get("status") != "disetujui":
        return doc or {}
    nama = (doc.get("diputus_oleh") or {}).get("name") or "Sistem"
    for i, it in enumerate(doc["items"]):
        if it.get("hasil") == "berubah":
            continue
        hasil = it.get("hasil") or await _hapus_satu(doc, it, nama)
        if hasil == "dihapus":   # tag hidup (active + pending_print); tanpa tag tidak apa-apa (idempoten)
            await retire_roll_identity(it["roll_id"], ALASAN_TAG, nama,
                                       note=f"Penghapusan BS {doc.get('number') or did} disetujui")
        if it.get("hasil") != hasil:
            await db[COLL].update_one({"id": did}, {"$set": {f"items.{i}.hasil": hasil, "updated_at": now_iso()}})
    doc = await _ambil(did) or doc
    nilai = sum(to_cents(it.get("nilai")) for it in doc["items"] if it.get("hasil") == "dihapus") / 100
    # Penanda jurnal hanya ditulis selama dokumen masih `disetujui` (`match`): putaran bersamaan (ulang dari panel
    # sementara Setujui masih berjalan) yang kalah sisip jurnal tidak menandai gagal dokumen yang sudah `selesai`.
    try:
        res = await gl.post_durable(
            COLL, did, lambda: gl.post_bs_penghapusan(doc_id=did, entity_id=doc["entity_id"], amount=nilai,
                                                      label=doc["number"], date=doc.get("tanggal") or ""),
            source_type=SOURCE_TYPE, source_id=did, match={"status": "disetujui"}, raise_on_fail=ulang,
            tanpa_jurnal=bool(doc.get("tanpa_jurnal")))
    except Exception:   # noqa: BLE001 — jalur ulang: gagal sungguhan dilempar; kalah balapan (jurnal sudah ada) tidak
        if not await _jurnal(did):
            raise
        res = {"gl_status": "failed"}
    if res["gl_status"] == "failed":
        je = await _jurnal(did)   # jurnalnya sudah terbit lewat putaran lain (kalah sisip `uq_je_source_active`)
        if not je:
            return await _ambil(did) or doc
        res = {"gl_status": "posted", "journal_entry_id": je["id"]}
    jid = res.get("journal_entry_id") or ""
    await db[COLL].update_one({"id": did, "status": "disetujui"}, {"$set": {
        "status": "selesai", "gl_status": res["gl_status"], "gl_error": "", "journal_entry_id": jid,
        "journal_entry_ids": [jid] if jid else [], "nilai_dihapus": nilai, "selesai_pada": now_iso(),
        "updated_at": now_iso()}})
    return await _ambil(did) or doc


async def _jurnal(did: str) -> Optional[Dict[str, Any]]:
    """Jurnal hidup dokumen ini (satu per dokumen, `uq_je_source_active`)."""
    return await db.journal_entries.find_one({"source_type": SOURCE_TYPE, "source_id": did, "status": {"$ne": "void"}},
                                             {"_id": 0, "id": 1})


async def lanjutkan(doc_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jalur ulang panel Posting Gagal: dokumen `disetujui` yang belum selesai (jurnal gagal / proses mati) diteruskan;
    tidak ada konsumsi atau jurnal ganda. Masih gagal → melempar."""
    doc = await _ambil(doc_id)
    if doc and doc.get("status") == "disetujui":
        return await _selesaikan(doc_id, ulang=True)
    return doc or {}


# ── Baca ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def daftar(flt: Dict[str, Any], *, status: str = "", page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    """Halaman pengajuan (amplop `pagination.envelope`, `page_size` ≤ 200, terbaru dulu). `flt` = saringan PT."""
    page, page_size = max(1, int(page or 1)), min(200, max(1, int(page_size or 50)))
    q = dict(flt)
    if status:
        q["status"] = status if status in STATUS else "__tidak_dikenal__"
    total = await db[COLL].count_documents(q)
    rows = await db[COLL].find(q, {"_id": 0}).sort([("created_at", -1), ("id", -1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope(rows, total, page, page_size)


async def ambil(doc_id: str) -> Optional[Dict[str, Any]]:
    return await _ambil(doc_id)
