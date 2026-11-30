"""G5-B (E7 + VB-4 + O9-3) — PEMAKAIAN uang muka pemasok: satu catatan per pemakaian baru (`uang_muka_pemakaian`).

Pintu: `bayar_tagihan` (potongan saat membayar tagihan, `ap_payment_service`), `faktur_makloon` (potongan saat faktur jasa
mitra makloon dicocokkan, `makloon_ap_service.match_invoice`), `kembali` (pemasok mengembalikan uang muka/jaminan — kas
masuk, `supplier_prepayment_service.kembalikan`), `hangus` (jaminan hangus ke beban pilihan,
`supplier_prepayment_service.hanguskan`). Potongan kontrabon tetap di `contra_bons.deductions` (rujukan dokumen sumber).

Bentuk: `{id (tetap, dari niat/dokumen pemanggil), entity_id, pihak_id, pihak_nama, ledger, pintu, dokumen_jenis,
dokumen_id, dokumen_nomor, nominal, sumber: [{jenis, id, nomor, nominal}] (atribusi FIFO), tanggal, akun_beban (hangus),
kas_id (kembali), alasan, status: dipesan → diterapkan | batal, gl_status, gl_error, journal_entry_id}`.

**Kunci kolam (pelajaran jalur uang: menilai-lalu-menulis atas satu tulisan bersyarat berversi).** Pemanggil membaca
`supplier_advance_service.uang_muka_tersedia` (versi kunci kolam dibaca LEBIH DULU), lalu `pesan(...)`: sisip catatan
`dipesan` (id tetap; sudah ada = dipakai ulang), lalu naikkan versi kolam BERSYARAT versi yang dibaca. Gagal (penulis
pengurang lain di sela) → catatan dibatalkan, `UangMukaBerubah` (409), tanpa uang bergerak. Catatan `dipesan` sudah
terhitung "dipakai" oleh pembaca lain sejak disisipkan, jadi dua penulis bersamaan tidak pernah memakai uang yang sama.

Jurnal (`02` §1 langkah 4) lewat pintu tahan-gagal `gl_service.post_durable` → `gl_service.post_uang_muka_pemakaian`:
potongan Dr akun hutang tagihan (potret `ap_ledger`) / Cr akun uang muka kolam; hangus Dr akun beban pilihan / Cr akun
uang muka kolam; `source_type="uang_muka_pemakaian"`, `source_id` = id pemakaian (unik per pemakaian, P4). Kembali dijurnal
kasnya (`create_cash`, kas masuk Cr akun uang muka). Gagal → `gl_status: failed`, panel Posting Gagal (jenis
`uang_muka_pemakaian`), ulang = satu jurnal.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db

COLL = "uang_muka_pemakaian"
PINTU = ("bayar_tagihan", "faktur_makloon", "kembali", "hangus")
PESAN_BERUBAH = ("Uang muka pemasok ini baru saja dipakai pembayaran lain (atau berubah) sejak dihitung. Muat ulang lalu "
                 "ulangi — tidak ada uang yang bergerak.")


class UangMukaBerubah(HTTPException):
    def __init__(self, detail: str = PESAN_BERUBAH) -> None:
        super().__init__(status_code=409, detail=detail)


async def ambil(pid: str) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one({"id": pid or "__none__"}, {"_id": 0})


async def pesan(*, pid: str, entity_id: str, pihak_id: str, pihak_nama: str, ledger: str, pintu: str,
                dokumen_jenis: str, dokumen_id: str, dokumen_nomor: str, nominal: float,
                sumber: List[Dict[str, Any]], versi: int, actor: Dict[str, Any], tanggal: str = "",
                extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """NIAT pemakaian ber-id tetap `pid` + kunci kolam bersyarat versi `versi` (lihat docstring modul). Catatan yang
    sudah ada (kiriman ulang) dipakai apa adanya tanpa menaikkan versi lagi. → catatan."""
    from services import supplier_advance_service as sas
    assert pintu in PINTU, pintu
    lama = await ambil(pid)
    if lama and lama.get("status") != "batal":
        return lama
    if lama:   # batal sebelumnya (kalah balapan) → kejadian baru tidak boleh memakai id yang sama
        raise UangMukaBerubah()
    now = now_iso()
    doc = {"id": pid, "entity_id": entity_id, "pihak_id": pihak_id, "pihak_nama": pihak_nama,
           "ledger": "biaya" if ledger == "biaya" else "usaha", "pintu": pintu, "dokumen_jenis": dokumen_jenis,
           "dokumen_id": dokumen_id, "dokumen_nomor": dokumen_nomor, "nominal": round(float(nominal or 0), 2),
           "sumber": list(sumber or []), "tanggal": tanggal or now, "kunci_versi": int(versi or 0),
           "status": "dipesan", "gl_status": "pending", "gl_error": "", "journal_entry_id": "",
           "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""), "created_at": now,
           "updated_at": now, **(extra or {})}
    try:
        await db[COLL].insert_one(dict(doc))
    except Exception as exc:  # noqa: BLE001 — sisip bersamaan ber-id sama: yang kalah membaca pemenang
        if "E11000" not in str(exc) and "duplicate" not in str(exc).lower():
            raise
        lama = await ambil(pid)
        if lama and lama.get("status") != "batal":
            return lama
        raise UangMukaBerubah() from exc
    if not await sas.naikkan_versi(entity_id, pihak_id, doc["ledger"], int(versi or 0)):
        await batal(pid, "kunci kolam berubah sebelum dipesan (penulis lain lebih dulu)")
        raise UangMukaBerubah()
    return doc


async def batal(pid: str, why: str) -> None:
    """Batalkan pemakaian yang BELUM diterapkan (niat dibatalkan / kalah balapan). Yang sudah diterapkan tidak berubah."""
    await db[COLL].update_one({"id": pid, "status": "dipesan"}, {"$set": {
        "status": "batal", "batal_alasan": why[:300], "gl_status": "not_required", "updated_at": now_iso()}})


async def terapkan(pid: str, **tambahan: Any) -> None:
    """Efek dokumen sasaran sudah tertulis → `diterapkan` (idempoten, bersyarat status `dipesan`)."""
    await db[COLL].update_one({"id": pid, "status": "dipesan"}, {"$set": {
        "status": "diterapkan", "diterapkan_at": now_iso(), "updated_at": now_iso(), **tambahan}})


async def jurnal(pid: str) -> Dict[str, Any]:
    """Langkah JURNAL (tahan-gagal): potongan/hangus → `post_uang_muka_pemakaian`. Kembali dijurnal kasnya (tidak
    lewat sini). Hasil ditulis ke `gl_status` catatan. → hasil `post_durable`."""
    from services import gl_service as gl
    p = await ambil(pid)
    if not p or p.get("status") != "diterapkan" or p.get("pintu") == "kembali":
        return {"gl_status": (p or {}).get("gl_status", ""), "gl_error": "", "journal_entry_id": ""}
    return await gl.post_durable(COLL, pid, lambda: gl.post_uang_muka_pemakaian(p),
                                 source_type="uang_muka_pemakaian", source_id=pid)


async def retry(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Panel Posting Gagal (`posting_registry` jenis `uang_muka_pemakaian`): ulang jurnal yang kurang — satu jurnal."""
    res = await jurnal(doc["id"])
    if res.get("gl_status") == "failed":
        raise RuntimeError(res.get("gl_error") or "jurnal pemakaian uang muka masih gagal")
