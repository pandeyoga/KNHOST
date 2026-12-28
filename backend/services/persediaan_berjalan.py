"""G7-T3 — saldo awal persediaan tidak dihitung selagi ada barang yang stoknya sudah berubah tetapi jurnalnya belum terbit.

Sebabnya: penerimaan (juga terima makloon, retur, transfer, …) menulis rollnya dulu, jurnalnya belakangan. Saldo awal
dicatat dari "nilai roll dikurangi buku besar", jadi yang jatuh tepat di antaranya ikut masuk saldo awal, lalu dijurnal lagi
oleh penerimaannya: nilainya dua kali di buku.

Dua sisi saling melihat, jadi salah satunya pasti mundur:
* pengubah stok memasang `saga_lock` di dokumennya dulu, lalu `atomic_claim.claim` memanggil `tunggu_saldo_awal`;
* pencatat saldo awal memegang kunci PT-nya dulu (`gl_service.kunci_saldo_awal_persediaan`), lalu `pastikan_tuntas`.
Yang terhenti (server mati) atau jurnalnya gagal menahan saldo awal sampai dituntaskan, karena jurnalnya masih akan terbit.
"""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import now_iso
from db import db

#: Koleksi yang pemegang `saga_lock`-nya bisa mengubah nilai persediaan → sebutannya di layar.
KOLEKSI: Dict[str, str] = {
    "wms_tasks": "Tugas gudang", "goods_receipts": "Penerimaan barang", "makloon_orders": "Order makloon",
    "purchase_returns": "Retur pembelian", "sales_returns": "Retur penjualan", "warehouse_transfers": "Transfer gudang",
    "interco_transactions": "Transaksi antar-PT", "interco_returns": "Retur antar-PT",
    "mfg_work_orders": "Perintah produksi", "repair_orders": "Order perbaikan", "landed_cost_vouchers": "Biaya masuk barang",
    "cycle_count_sessions": "Stok opname", "return_manifests": "Surat jalan retur",
}
_PIHAK = ("entity_id", "seller_entity_id", "buyer_entity_id", "from_entity_id", "to_entity_id")
#: Jenis di `posting_registry.KINDS` yang jurnalnya menyentuh persediaan dan bisa gagal atau tertunda.
JENIS = ("goods_receipt", "shipment", "makloon_step", "purchase_return", "landed_cost", "cut_waste", "bs_penurunan_nilai",
         "roll_correction", "pengisian_harga_pokok", "pengisian_harga_pokok_batal")
JEDA, COBA = 0.2, 10          # pengubah stok yang sedang berjalan ditunggu ±2 detik
TUNGGU = 6.0                  # pengubah stok menunggu pencatat saldo awal lebih lama daripada itu: yang mundur pencatatnya


def _kunci(entity_id: str) -> str:
    return f"saldo_awal_persediaan:{entity_id}"


async def tunggu_saldo_awal(koleksi: str, doc: Dict[str, Any]) -> None:
    """Dipanggil `atomic_claim.claim` sesudah kuncinya terpasang, sebelum stok berubah. Lewat begitu saja kecuali saldo awal
    PT itu sedang dicatat; masih dicatat sesudah `TUNGGU` detik → 409."""
    if koleksi not in KOLEKSI:
        return
    pt = {doc.get(f) for f in ("entity_id", "seller_entity_id", "buyer_entity_id", "from_entity_id", "to_entity_id")} - {None, ""}
    from services.kunci_pesanan import KOLEKSI as COLL, dipegang
    kunci = [_kunci(e) for e in pt if not dipegang(_kunci(e))]
    batas = asyncio.get_running_loop().time() + TUNGGU
    while kunci and await db[COLL].find_one({"_id": {"$in": kunci}, "sampai": {"$gt": now_iso()}}, {"_id": 1}):
        if asyncio.get_running_loop().time() >= batas:
            raise HTTPException(status_code=409, detail={
                "code": "SAGA_IN_PROGRESS",
                "message": "Saldo awal persediaan PT ini sedang dicatat. Tunggu sebentar lalu coba lagi."})
        await asyncio.sleep(JEDA)


async def tunggu_pengubah_stok(entity_id: str) -> None:
    """GUDANG-1 — sisi pengisi harga pokok: sesudah memegang kunci PT-nya, tunggu pengubah stok yang sedang berjalan (barang yang sedang
    dikirim sudah membaca harga lamanya). Masih berjalan sesudah ±2 detik → 409. Yang terhenti karena server mati → 409 yang menyebut
    dokumennya: rencananya memuat harga lama, dan pelanjutnya akan menulis harga itu lagi."""
    from services.atomic_claim import LOCK, terhenti
    for ke in range(COBA + 1):
        jalan = ""
        for koleksi, label in KOLEKSI.items():
            # contoh: satu dokumen saja sudah menahan; sisanya terbaca di putaran berikutnya
            async for d in db[koleksi].find({LOCK: {"$exists": True}, "$or": [{f: entity_id} for f in _PIHAK]},
                                            {"_id": 0, "id": 1, LOCK: 1, **{f: 1 for f in _NOMOR}}).limit(20):
                if terhenti(d[LOCK]):
                    raise HTTPException(status_code=409, detail={"code": "SAGA_TERHENTI", "message": (
                        f"{label} {_nomor(d)} terhenti di tengah jalan, jadi harga pokok PT ini belum bisa disimpan. Minta Admin "
                        "menuntaskannya di Pengaturan › Kunci Saga, lalu simpan lagi.")})
                jalan = jalan or f"{label} {_nomor(d)}"
            if jalan:
                break
        if not jalan:
            return
        if ke == COBA:
            raise HTTPException(status_code=409, detail={"code": "SAGA_IN_PROGRESS", "message": (
                f"{jalan} sedang disimpan, dan rollnya bisa ikut berubah. Tunggu sebentar lalu simpan lagi.")})
        await asyncio.sleep(JEDA)


async def _belum_tuntas(entity_id: str) -> List[Dict[str, Any]]:
    """Dokumen PT ini yang stoknya bisa mendahului jurnalnya: `{label, nomor, terhenti}`."""
    from services import posting_registry as reg
    from services.atomic_claim import LOCK, terhenti
    out: List[Dict[str, Any]] = []
    for koleksi, label in KOLEKSI.items():
        async for d in db[koleksi].find(
                {LOCK: {"$exists": True}, "$or": [{f: entity_id} for f in _PIHAK]},
                {"_id": 0, "id": 1, LOCK: 1, **{f: 1 for f in _NOMOR}}).limit(20):
            out.append({"label": label, "nomor": _nomor(d), "terhenti": terhenti(d[LOCK]), "id": d["id"]})
    for jenis in JENIS:
        spec = reg.KINDS[jenis]
        for saring, terhenti_ in ((reg.panel_query(jenis), True), (reg.menunggu(jenis), False)):
            q = {"$and": [saring, {spec["entity_field"]: entity_id}, {"id": {"$nin": [x["id"] for x in out]}}]}
            async for d in db[spec["collection"]].find(q, {"_id": 0}).limit(20):
                out.append({"label": spec["label"], "nomor": reg.pick(d, spec["number_field"]) or _nomor(d), "id": d["id"],
                            "terhenti": terhenti_})
    return out


_NOMOR = ("number", "grn_number", "mko_number", "task_number", "po_number", "transfer_number", "return_number", "wo_number",
          "session_number", "voucher_number")


def _nomor(d: Dict[str, Any]) -> str:
    return next((str(d[f]) for f in _NOMOR if d.get(f)), d["id"])


async def pastikan_tuntas(entity_id: str) -> None:
    """Dipanggil pencatat saldo awal, di dalam kunci PT-nya dan sebelum selisihnya dibaca. Masih ada yang belum tuntas →
    `TrueupNotAllowed` (router: 409) yang menyebut dokumennya."""
    from services.gl_service import TrueupNotAllowed
    for ke in range(COBA + 1):
        sisa = await _belum_tuntas(entity_id)
        if not sisa:
            return
        if any(x["terhenti"] for x in sisa) or ke == COBA:
            break
        await asyncio.sleep(JEDA)
    macet = [x for x in sisa if x["terhenti"]] or sisa
    sebut = ", ".join(f"{x['label']} {x['nomor']}" for x in macet[:3]) + (f", dan {len(macet) - 3} lagi" if len(macet) > 3 else "")
    raise TrueupNotAllowed(
        f"Stoknya sudah berubah tetapi jurnalnya belum terbit: {sebut}. Bila saldo awal dicatat sekarang, nilainya masuk "
        "buku dua kali. " + ("Tuntaskan dulu di Posting Gagal atau Kunci Saga, lalu ulangi." if macet[0]["terhenti"]
                             else "Tunggu sebentar, lalu ulangi."))
