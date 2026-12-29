"""GRG-T2 — saran roll UTUH untuk kirim bahan ke mitra makloon
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §5).

Greige tidak dipotong: dari roll yang layak dipilih himpunan roll utuh yang jumlah panjangnya PALING DEKAT jumlah SPK
(subset-sum bitset, seri → yang ≥ target, lalu roll cadangan sendiri/tertua).

* `pilah_roll` — SATU-SATUNYA pemilah roll layak/ditolak (saran dan validasi simpan daftar kirim memakainya).
* `pilih_roll_utuh` — hitungan murni tanpa I/O.
* `saran_untuk_langkah` — jawaban `GET /makloon-orders/{id}/steps/{seq}/roll-suggestion`.
* `bs_lanjut_langkah` — GRG-BSK-FIX (I1): pengaturan PT `makloon.bs_lanjut_langkah` (bawaan mati = roll grade BS tidak
  disarankan dan tidak dihitung ke bahan langkah berikutnya; dijual lewat Pesanan BS).
"""
import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import hak_roll
from services import makloon_kirim_toleransi as _tol
from services import makloon_roll_lock as _mlk
from services.makloon_issue_rolls import EPS, block_reason

MAKS_KANDIDAT = 400
BIT_MAKS = 200_000
MAKS_TIDAK_DISARANKAN = 50
MAKS_BACA_ROLL = 5_000
STATUS_TAK_TAMPIL = ["consumed", "delivered", "returned_supplier", "subcon"]

#: Teks persis spec §5.1. `SATUAN_BERBEDA` berisi tempat `{unit}` dan `{base}`.
ALASAN = {
    "TANPA_TAG": "tanpa tag RFID aktif — cetak atau tulis tag dulu",
    "PANJANG_BELUM_TERVERIFIKASI": "panjang belum terverifikasi — ukur dulu",
    "PANJANG_KOSONG": "panjang kosong — ukur dulu",
    "SATUAN_BERBEDA": "satuan roll {unit} berbeda dari satuan bahan {base}",
    # GRG-BSK-FIX (I1) — bukan penolakan: roll BS tidak disarankan, tetapi boleh ditambahkan manual ke daftar kirim.
    "GRADE_BS": "Grade BS (barang sortir) — dijual lewat Pesanan BS",
}
# GRG-BSK-FIX (I1) — pengaturan per PT: roll BS ikut ke langkah makloon berikutnya (bawaan mati).
K_BS_LANJUT = "makloon.bs_lanjut_langkah"


async def bs_lanjut_langkah(entity_id: str) -> bool:
    """`makloon.bs_lanjut_langkah` PT `entity_id`, dibaca SAAT AKSI. Galat baca → bawaan registri (mati)."""
    from services.nilai_pengaturan import nilai
    return bool(await nilai(K_BS_LANJUT, entity_id or ""))


def _kosong(kandidat: List[Dict[str, Any]], target: float, bawah: float, atas: float, status: str,
            dipakai: int, dibatasi: bool) -> Dict[str, Any]:
    sel, pct = _tol.selisih(0.0, target)
    return {"roll_ids": [], "total": 0.0, "status": status, "bawah": bawah, "atas": atas, "selisih": sel,
            "selisih_pct": pct, "grid": 0.01, "kandidat_dipakai": dipakai, "kandidat_dibatasi": dibatasi}


def pilih_roll_utuh(kandidat: List[Dict[str, Any]], target: float, toleransi_pct: float, *,
                    maks_kandidat: int = MAKS_KANDIDAT, terpotong: bool = False) -> Dict[str, Any]:
    """Himpunan roll utuh berjumlah paling dekat `target` (spec §5.2). `kandidat` sudah urut preferensi, item
    `{id, length, …}`. `roll_ids` mengikuti urutan KANDIDAT (bukan urutan tampil). `terpotong` = bacaan roll sudah
    dipotong sebelum sampai sini (GRG-T3) → ikut `kandidat_dibatasi` (dan tidak pernah `stok_kurang`)."""
    bawah, atas = _tol.batas(target, toleransi_pct)
    dipakai = list(kandidat[:maks_kandidat])
    dibatasi = len(kandidat) > maks_kandidat or bool(terpotong)
    if not dipakai:
        return _kosong(kandidat, target, bawah, atas, "tanpa_kandidat", 0, dibatasi)
    skala = 100.0                                    # grid = 1/skala: 0,01 → 0,1 → 1 → 10
    terbesar = max(float(r["length"]) for r in dipakai)
    while (atas + terbesar) * skala > BIT_MAKS:
        skala /= 10
    w = [max(1, round(float(r["length"]) * skala)) for r in dipakai]
    cap = math.ceil(atas * skala) + max(w)
    mask = (1 << (cap + 1)) - 1
    reach = [1]
    for wi in w:
        reach.append((reach[-1] | (reach[-1] << wi)) & mask)
    t = round(target * skala)
    s = next(v for d in range(cap + 1) for v in (t + d, t - d) if 0 < v <= cap and (reach[-1] >> v) & 1)
    pilih: List[int] = []
    for i in range(len(dipakai), 0, -1):             # lewati roll paling tidak disukai bila jumlah tetap tercapai
        if not (reach[i - 1] >> s) & 1:
            pilih.append(i - 1)
            s -= w[i - 1]
    pilih.sort()
    total = round(sum(float(dipakai[i]["length"]) for i in pilih), 2)
    sel, pct = _tol.selisih(total, target)
    total_semua = sum(float(r["length"]) for r in dipakai)
    if total_semua < bawah - EPS and not dibatasi:
        status = "stok_kurang"
    elif _tol.dalam_batas(total, bawah, atas):
        status = "pas"
    else:
        status = "di_luar_toleransi"
    return {"roll_ids": [dipakai[i]["id"] for i in pilih], "total": total, "status": status, "bawah": bawah,
            "atas": atas, "selisih": sel, "selisih_pct": pct, "grid": round(1 / skala, 2),
            "kandidat_dipakai": len(dipakai), "kandidat_dibatasi": dibatasi}


def _urut_preferensi(rolls: List[Dict[str, Any]], own_ids: List[str]) -> List[Dict[str, Any]]:
    """Cadangan SPK ini dulu, lalu FIFO (`makloon_roll_lock._fifo_key`)."""
    return sorted(rolls, key=lambda r: (0 if own_ids and _mlk.roll_locks(r, own_ids) else 1, _mlk._fifo_key(r)))


async def pilah_roll(order: Dict[str, Any], step: Dict[str, Any], warehouse_id: str, rolls: List[Dict[str, Any]],
                     own_ids: List[str], *, kecualikan_bs: bool = False
                     ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """`(layak, ditolak)` — dokumen roll mentah → daftar urut preferensi. Pemeriksaan pertama yang gagal menentukan
    `kode`: PANJANG_KOSONG, PANJANG_BELUM_TERVERIFIKASI, SATUAN_BERBEDA, TANPA_TAG, TERTAHAN (`block_reason`).
    GRG-BSK-FIX (I1) — `kecualikan_bs` (saran, pengaturan `makloon.bs_lanjut_langkah` mati): roll grade BS yang lolos
    semua pemeriksaan di atas → `GRADE_BS` (tidak disarankan). Validasi simpan daftar kirim memanggil tanpa
    `kecualikan_bs`: roll BS tetap boleh ditambahkan manual.

    `layak` item = `{id, roll_no, length, unit, epc, lot, dye_lot, grade, bin_code, cadangan_spk_ini}`;
    `ditolak` item = `{roll_id, roll_no, length, kode, alasan, http}`."""
    from services.bs_nilai import adalah_bs
    from services.handheld_tasks import epc_map
    rolls = _urut_preferensi(list(rolls), own_ids)
    await hak_roll.tandai(rolls)   # G5-B — yang sudah dijanjikan ke pesanan tidak disarankan
    epc = await epc_map([r["id"] for r in rolls])
    base = str(step.get("input_unit") or "")
    from services import pemegang_roll
    sebab = await pemegang_roll.kalimat(rolls, milik=own_ids)   # PP-06 — dengan nomor dokumen pemegangnya
    layak: List[Dict[str, Any]] = []
    ditolak: List[Dict[str, Any]] = []
    for r in rolls:
        panjang = round(float(r.get("length_remaining") or 0), 2)
        kode, alasan, http = "", "", 400
        if float(r.get("length_remaining") or 0) <= EPS:
            kode, alasan = "PANJANG_KOSONG", ALASAN["PANJANG_KOSONG"]
        elif r.get("length_verified") is False:
            kode, alasan = "PANJANG_BELUM_TERVERIFIKASI", ALASAN["PANJANG_BELUM_TERVERIFIKASI"]
        elif base and str(r.get("unit") or "") != base:
            kode = "SATUAN_BERBEDA"
            alasan = ALASAN["SATUAN_BERBEDA"].format(unit=r.get("unit") or "—", base=base)
        elif not epc.get(r["id"]):
            kode, alasan = "TANPA_TAG", ALASAN["TANPA_TAG"]
        else:
            bad = block_reason(r, product_id=step.get("input_product_id"), warehouse_id=warehouse_id,
                               owner_entity_id=order.get("entity_id"), own_lock_ids=own_ids)
            if bad:
                kode, alasan, http = "TERTAHAN", (sebab.get(r["id"]) if bad[0] == 409 else "") or bad[1], bad[0]
            elif kecualikan_bs and adalah_bs(r.get("grade")):   # GRG-BSK-FIX (I1)
                kode, alasan, http = "GRADE_BS", ALASAN["GRADE_BS"], 409
        if kode:
            ditolak.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "length": panjang, "kode": kode,
                            "alasan": alasan, "http": http})
            continue
        layak.append({"id": r["id"], "roll_no": r.get("roll_no", ""), "length": panjang, "unit": r.get("unit", ""),
                      "epc": epc[r["id"]], "lot": r.get("lot", ""), "dye_lot": r.get("dye_lot", ""),
                      "grade": r.get("grade", ""), "bin_code": r.get("bin_code", ""),
                      "cadangan_spk_ini": bool(own_ids and _mlk.roll_locks(r, own_ids))})
    return layak, ditolak


async def saran_untuk_langkah(mko_id: str, seq: int, warehouse_id: str = "") -> Dict[str, Any]:
    """Jawaban `GET /makloon-orders/{id}/steps/{seq}/roll-suggestion`. Gudang kosong = gudang sumber langkah/SPK."""
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    step = next((s for s in order.get("steps") or [] if int(s.get("seq") or 0) == int(seq)), None)
    if not step:
        raise HTTPException(status_code=404, detail=f"Step {seq} tidak ada pada order")
    wh = (warehouse_id or "").strip() or step.get("from_warehouse_id") or order.get("from_warehouse_id") or ""
    if not wh:
        raise HTTPException(status_code=400, detail="Pilih gudang sumber bahan dulu.")
    target = round(float(step.get("input_qty") or 0), 3)
    if target <= 0:
        raise HTTPException(status_code=400, detail={
            "code": "JUMLAH_SPK_KOSONG",
            "message": f"Jumlah bahan langkah {int(seq)} belum diisi — saran roll butuh jumlah SPK."})
    pid = step.get("input_product_id") or ""
    from services import material_reservation_service as _mres
    own = await _mres.own_lock_ids(order["id"], pid) if int(step.get("seq") or 0) == 1 else []
    # GRG-T3 — bacaan dibatasi MAKS_BACA_ROLL: urut FIFO (`_fifo_key`) SEBELUM dipotong, supaya yang terpotong roll
    # termuda (bukan acak); terpotong → `kandidat_dibatasi` (saran tidak pernah mengaku `stok_kurang`).
    rows = await db.inventory_rolls.find(
        {"product_id": pid, "warehouse_id": wh, "owner_entity_id": order.get("entity_id"),
         "status": {"$nin": STATUS_TAK_TAMPIL}}, {"_id": 0}).sort(
        [("received_date", 1), ("created_at", 1), ("roll_no", 1)]).to_list(MAKS_BACA_ROLL + 1)
    terpotong = len(rows) > MAKS_BACA_ROLL
    # GRG-BSK-FIX (I1) — pengaturan mati: roll BS tidak disarankan (kotak "Tidak disarankan", kode GRADE_BS).
    kecualikan_bs = not await bs_lanjut_langkah(order.get("entity_id") or "")
    layak, ditolak = await pilah_roll(order, step, wh, rows[:MAKS_BACA_ROLL], own, kecualikan_bs=kecualikan_bs)
    pct = await _tol.toleransi_pct(order.get("entity_id") or "")
    h = pilih_roll_utuh(layak, target, pct, terpotong=terpotong)
    pilih = set(h["roll_ids"])
    tampil = sorted((x for x in layak if x["id"] in pilih), key=lambda x: (x["bin_code"] or "", x["roll_no"] or ""))
    return {"mko_id": order["id"], "seq": int(step.get("seq") or 0), "warehouse_id": wh, "product_id": pid,
            "unit": step.get("input_unit") or "", "target_qty": target, "toleransi_pct": pct, "bawah": h["bawah"],
            "atas": h["atas"], "status": h["status"], "rolls": tampil, "total_qty": h["total"],
            "roll_count": len(tampil), "selisih_qty": h["selisih"], "selisih_pct": h["selisih_pct"],
            "tidak_disarankan": [{k: v for k, v in x.items() if k != "http"}
                                 for x in ditolak[:MAKS_TIDAK_DISARANKAN]],
            "tidak_disarankan_total": len(ditolak), "kandidat_total": len(layak),
            "kandidat_dipakai": h["kandidat_dipakai"], "kandidat_dibatasi": h["kandidat_dibatasi"], "grid": h["grid"]}
