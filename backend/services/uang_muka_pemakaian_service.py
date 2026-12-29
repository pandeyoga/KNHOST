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

**Batal potongan** (G5-B putaran 1, butir 2; ruling pemimpin): pelunasan `uang_muka:deduction` satu tagihan (bayar
tagihan T5 atau faktur jasa makloon T8) boleh dibatalkan lewat pintu batal pembayaran tagihan dan membalik SEMUANYA —
`batalkan_potongan`: PERIKSA (periode & baris jurnal pembalik) → klaim tagihan → jurnal pembalik `post_durable`
(`balik_gl_status`, gagal = kunci dilepas, 409, tidak ada yang berubah) → pemakaian `batal` (bersyarat `diterapkan`) +
versi kunci kolam naik → pelunasan tagihan dibatalkan, tagihan terbuka lagi. Pemakaian yang jurnalnya belum pernah terbit
tidak dibalik (`gl_status=not_required`, keluar dari Posting Gagal).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db

COLL = "uang_muka_pemakaian"
PINTU = ("bayar_tagihan", "faktur_makloon", "kembali", "hangus", "batal_bayar")   # batal_bayar = PP-41, dipesan hanya selama pembatalannya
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
    hasil = await gl.post_durable(COLL, pid, lambda: gl.post_uang_muka_pemakaian(p),
                                  source_type="uang_muka_pemakaian", source_id=pid)
    # G5-B putaran 2 (NB-R2a) — potongan dibatalkan SELAGI jurnal ini diulang (batal melihat "belum berjurnal"): jurnal
    # yang baru terbit dibalik di sini. Batal memeriksa ulang SESUDAH menulis `batal`, jurnal ini memeriksa SESUDAH
    # menyisip — penulis yang belakangan selalu melihat tulisan yang lain.
    if (await ambil(pid) or {}).get("status") == "batal":
        await balik_bila_terbit(pid, "potongan dibatalkan saat jurnalnya diulang", "sistem")
    return hasil


async def _jurnal_asal(pid: str) -> Optional[Dict[str, Any]]:
    return await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": pid or "__none__",
                                              "status": {"$ne": "void"}}, {"_id": 0})


async def balik_bila_terbit(pid: str, alasan: str, nama: str) -> Dict[str, Any]:
    """Pemakaian `batal` yang jurnal potongannya hidup TANPA pembalik → balik lewat pintu tahan-gagal (`balik_gl_status`,
    tanpa lempar). Idempoten. → hasil `post_durable` atau {} (tidak ada yang perlu dibalik)."""
    from services import gl_service as gl
    p = await ambil(pid)
    if not p or p.get("status") != "batal":
        return {}
    je = await _jurnal_asal(pid)
    if not je or await gl.reversal_of(je):
        return {}
    hasil = await gl.post_durable(COLL, pid, lambda: gl.reverse_uang_muka_pemakaian(p, reason=alasan, actor_name=nama),
                                  source_type="uang_muka_pemakaian_reversal", source_id=pid, field="balik_gl_status")
    return await _pastikan_terbalik(pid, hasil)


PESAN_BELUM_TERBALIK = ("jurnal potongan sedang dibalik proses lain atau prosesnya terhenti (penanda pembalik tertinggal) — "
                        "pembaliknya belum terbit")


async def _pastikan_terbalik(pid: str, hasil: Dict[str, Any]) -> Dict[str, Any]:
    """G5-B putaran 2 (NB-R2b) — hasil pintu tahan-gagal pembalik DIPERIKSA: jurnal potongan masih hidup tanpa pembalik
    (mis. `_reverse_once_ex` tidak membalik karena penanda `reversed_by_entry_id: "pending"` tertinggal → `post_durable`
    menulis `not_required`) = BELUM terbalik → `balik_gl_status=failed` berkalimat (Posting Gagal jenis
    `uang_muka_pemakaian_balik` bila pemakaiannya sudah batal). → hasil (status terkini)."""
    from services import gl_service as gl
    je = await _jurnal_asal(pid)
    if not je or await gl.reversal_of(je):
        return hasil
    await db[COLL].update_one({"id": pid}, {"$set": {"balik_gl_status": "failed", "balik_gl_error": PESAN_BELUM_TERBALIK,
                                                     "balik_gl_failed_at": now_iso(), "updated_at": now_iso()}})
    return {**(hasil or {}), "gl_status": "failed", "gl_error": PESAN_BELUM_TERBALIK}


async def retry_balik(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Panel Posting Gagal (`posting_registry` jenis `uang_muka_pemakaian_balik`): ulang pembalik jurnal potongan yang
    dibatalkan — satu pembalik."""
    nama = (actor or {}).get("name", "") or "sistem"
    res = await balik_bila_terbit(doc["id"], doc.get("batal_alasan") or "potongan uang muka dibatalkan", nama)
    if (res or {}).get("gl_status") == "failed":
        raise RuntimeError(res.get("gl_error") or "pembalik potongan uang muka masih gagal")
    if not res:
        await _rapikan_balik(doc["id"])


async def _rapikan_balik(pid: str) -> None:
    """G5 perbaikan akhir (retry_balik, ledger G5-B) — tidak ada yang perlu dibalik lagi: jurnal potongan sudah terbalik
    lewat jalur lain (`posted`, pembaliknya dicatat) atau tidak pernah terbit (`not_required`). Penanda gagal dibersihkan
    (bersyarat masih `failed`) supaya baris Posting Gagal & butir tutup buku `posting_gagal` tidak tinggal selamanya."""
    from services import gl_service as gl
    p = await ambil(pid)
    if not p or p.get("status") != "batal" or p.get("balik_gl_status") != "failed":
        return
    je = await _jurnal_asal(pid)
    rev = await gl.reversal_of(je) if je else None
    if je and not rev:
        return   # masih hidup tanpa pembalik — bukan urusan perapian ini
    await db[COLL].update_one({"id": pid, "balik_gl_status": "failed"}, {"$set": {
        "balik_gl_status": "posted" if rev else "not_required", "balik_gl_error": "",
        **({"balik_journal_entry_id": rev.get("id", "")} if rev else {}), "updated_at": now_iso()}})


METODE_POTONGAN = "uang_muka:deduction"


async def _periksa_balik(p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PERIKSA (tanpa tulisan): jurnal asal potongan + periode & baris jurnal pembaliknya. → jurnal asal atau None
    (jurnal potongan belum pernah terbit — tidak ada yang dibalik)."""
    from services import gl_service as gl
    from services.book_date import periksa_periode_dokumen_409
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"],
                                            "status": {"$ne": "void"}}, {"_id": 0})
    tgl = gl.tanggal_pembalik_tagihan(je)
    await periksa_periode_dokumen_409(p.get("entity_id") or "", tgl, jenis="pembatalan potongan uang muka")
    if not je:
        return None
    lines = [{"account_code": ln.get("account_code"), "debit": float(ln.get("credit") or 0),
              "credit": float(ln.get("debit") or 0), "description": ln.get("description", "")}
             for ln in je.get("lines") or []]
    try:
        await gl.preflight_entry(lines=lines, entity_id=p.get("entity_id") or "", date=tgl,
                                 source_type="uang_muka_pemakaian_reversal")
    except gl.ClosedPeriodError as exc:
        raise HTTPException(status_code=409, detail=f"{exc} Tidak ada yang berubah.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=(f"Jurnal pembalik potongan uang muka {p.get('dokumen_nomor') or ''} "
                                                     f"belum bisa diterbitkan: {exc}. Tidak ada yang berubah.")) from exc
    return je


async def batalkan_potongan(bill: Dict[str, Any], pay: Dict[str, Any], alasan: str,
                            actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan SATU pelunasan potongan uang muka tagihan dan balik semuanya (lihat docstring modul). Pemanggil (pintu
    `POST /vendor-bills/{id}/payments/{pid}/void`) sudah memeriksa izin, kontrabon (X-1), alasan, dan pembayaran belum
    batal. → tagihan sesudah dibatalkan."""
    from pymongo import ReturnDocument

    from core_utils import rupiah, timeline_entry
    from dependencies import audit
    from services import atomic_claim as saga
    from services import bill_payment_void_service as bpv
    from services import gl_service as gl
    from services import supplier_advance_service as sas
    from services import uang_muka_mundur as umm
    nama = actor.get("name", "")
    p = await ambil(pay.get("pemakaian_id") or "")
    lanjut = bool(p) and p.get("status") == "batal" and p.get("batal_pembayaran_id") == pay.get("id")
    if not p or p.get("dokumen_id") != bill.get("id") or (p.get("status") != "diterapkan" and not lanjut):
        raise HTTPException(status_code=409, detail=("Potongan uang muka ini tidak bisa dibatalkan: catatan pemakaiannya "
                                                     "tidak ditemukan atau belum selesai diterapkan. Muat ulang."))
    je = await _periksa_balik(p)   # PERIKSA (periode & baris pembalik) sebelum klaim
    klaim = await saga.claim("vendor_bills", bill["id"], "uang_muka_potongan_batal",
                             precondition={"payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}},
                             actor=nama, niat=bpv.niat_batal(pay, alasan, actor))
    token = ((klaim or {}).get("saga_lock") or {}).get("token", "")
    amount = round(float(pay.get("amount") or 0), 2)
    try:   # P1-F — uang muka dari kelebihan pelunasan ini ditahan sebelum potongannya dibalik; sudah dipakai → ditolak
        mundur = await umm.tahan({bill["id"]: amount}, pemilik=pay["id"], alasan=alasan, oleh=nama)
    except HTTPException:
        await saga.release("vendor_bills", bill["id"], token)
        raise

    async def urung() -> None:
        await umm.lepas(mundur)
        await saga.release("vendor_bills", bill["id"], token)

    if not je and await _jurnal_asal(p["id"]):
        # G5-B putaran 2 (NB-R2a) — "tanpa jurnal" diputuskan SESUDAH klaim: jurnal potongan terbit di sela PERIKSA dan
        # klaim (ulang Posting Gagal) → PERIKSA pembaliknya di bawah klaim, lalu dibalik seperti biasa.
        try:
            je = await _periksa_balik(p)
        except HTTPException:
            await urung()
            raise
    if je:
        try:
            hasil = await gl.post_durable(
                COLL, p["id"], lambda: gl.reverse_uang_muka_pemakaian(p, reason=alasan, actor_name=nama),
                source_type="uang_muka_pemakaian_reversal", source_id=p["id"], field="balik_gl_status",
                raise_on_fail=True)
        except Exception as exc:  # noqa: BLE001 — `balik_gl_status=failed` tercatat; kunci dilepas, batal bisa diulang
            await urung()
            raise HTTPException(status_code=409, detail=(
                f"Jurnal pembalik potongan uang muka {bill.get('bill_number') or ''} gagal diterbitkan: {str(exc)[:200]}. "
                "Tidak ada yang berubah; perbaiki penyebabnya lalu batalkan lagi.")) from exc
        # G5-B putaran 2 (NB-R2b) — hasil pembalik diperiksa: belum terbalik → batal tidak selesai diam-diam.
        if (await _pastikan_terbalik(p["id"], hasil)).get("gl_status") == "failed":
            await urung()
            raise HTTPException(status_code=409, detail=(
                f"Pembatalan potongan uang muka {bill.get('bill_number') or ''} belum bisa: {PESAN_BELUM_TERBALIK}. "
                f"Tidak ada yang berubah. Coba lagi sebentar lagi; bila tetap, laporkan jurnal {je.get('number', '')} ke "
                "Admin."))
    now = now_iso()
    versi = await sas.versi_kolam(p["entity_id"], p["pihak_id"], p["ledger"])
    # Tanpa jurnal: `gl_status` tidak boleh sudah `posted` (jurnal terbit sesudah pemeriksaan di atas) — 409, muat ulang.
    res = await db[COLL].update_one(
        {"id": p["id"], "status": "diterapkan", **({} if je else {"gl_status": {"$ne": "posted"}})},
        {"$set": {"status": "batal", "batal_alasan": alasan[:300], "batal_pembayaran_id": pay["id"],
                  "dibatalkan_oleh": nama, "dibatalkan_at": now, "updated_at": now,
                  **({} if je else {"gl_status": "not_required", "gl_error": ""})}})
    if not res.modified_count and not lanjut:
        await urung()
        raise HTTPException(status_code=409, detail=(
            f"Jurnal potongan uang muka {bill.get('bill_number') or ''} baru saja terbit. Tidak ada yang berubah — muat "
            "ulang lalu batalkan lagi."))
    if not je:   # jurnal yang terbit SESUDAH pemeriksaan ulang (ulang Posting Gagal sedang menyisip) — dibalik di sini
        await balik_bila_terbit(p["id"], alasan, nama)
    # Uang muka kembali ke kolam: versi naik supaya penilai yang sedang berjalan membaca ulang (bertambah, tidak pernah
    # melebihi). Kalah balapan versi = penulis lain baru saja menaikkannya → baca ulang lalu coba lagi. Sesudah 5 kali
    # kalah, berhenti tanpa galat: pengembalian hanya MENAMBAH tersedia, dan penulis lain itu sudah menaikkan versi
    # (penilai yang berjalan tetap membaca ulang) — keselamatan kolam tidak bergantung pada kenaikan ini.
    for _ in range(5):
        if await sas.naikkan_versi(p["entity_id"], p["pihak_id"], p["ledger"], versi):
            break
        versi = await sas.versi_kolam(p["entity_id"], p["pihak_id"], p["ledger"])
    ikut = await umm.tuntaskan(mundur, alasan=alasan, oleh=nama)
    baru = await db.vendor_bills.find_one_and_update(
        {"id": bill["id"], "saga_lock.token": token,
         "payments": {"$elemMatch": {"id": pay["id"], "voided": {"$ne": True}}}},
        {"$set": {"payments.$.voided": True, "payments.$.voided_at": now, "payments.$.voided_by": nama,
                  "payments.$.void_reason": alasan, "status": "posted", "updated_at": now},
         "$inc": {"amount_paid": -amount}, "$unset": umm.LEPAS_TAGIHAN,
         "$push": {"timeline": timeline_entry("payment_voided", "Potongan uang muka dibatalkan", nama,
                                              f"{rupiah(amount)} · uang muka kembali tersedia · {alasan}{ikut}")}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:   # kunci diambil alih (Kunci Saga) — pemakaian sudah batal; ulangi batal untuk menuntaskan tagihan
        raise HTTPException(status_code=409, detail="Tagihan baru saja berubah. Muat ulang lalu batalkan lagi.")
    await bpv.turunan(baru, pay, alasan, nama)
    await saga.release("vendor_bills", bill["id"], token)
    baru.pop(saga.LOCK, None)
    await audit(nama, "vendor_bill_payment_voided", "vendor_bill", bill["id"],
                {"payment_id": pay["id"], "amount": amount, "pemakaian": p["id"], "metode": METODE_POTONGAN,
                 "reversal_je": (await ambil(p["id"]) or {}).get("balik_journal_entry_id", "")}, reason=alasan)
    return baru


async def retry(doc: Dict[str, Any], actor: Optional[Dict[str, Any]] = None) -> None:
    """Panel Posting Gagal (`posting_registry` jenis `uang_muka_pemakaian`): ulang jurnal yang kurang — satu jurnal."""
    res = await jurnal(doc["id"])
    if res.get("gl_status") == "failed":
        raise RuntimeError(res.get("gl_error") or "jurnal pemakaian uang muka masih gagal")
