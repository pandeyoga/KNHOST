"""PP-27 (PG-722) — barang yang dibeli per roll: mengurangi, menambah, dan menggantinya memilih ROLL, dan jumlah serta nilainya mengikuti panjang
roll yang dipegang sesudahnya. Dulu Ubah pesanan menyuruh Ganti roll, sedangkan Ganti roll tidak mengubah jumlah pesanannya.

Pengganti barang per roll (warna lain): jumlah rollnya sama dan utuh, selisih panjangnya ikut ke nilai pesanan (keputusan pemilik C04)."""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from fastapi import HTTPException

from db import db
from services import alokasi_pesanan as ap
from services.baris_pesanan import dasar
from services.rencana_kirim import faktor_dasar, nama_baris
from services.ubah_sebagian import pesan_kendala

EPS = 0.01
KOLOM = {"_id": 0, "id": 1, "roll_no": 1, "lot": 1, "dye_lot": 1, "grade": 1, "status": 1, "length_remaining": 1, "length_reserved": 1,
         "warehouse_id": 1, "owner_entity_id": 1, "product_id": 1}


def tolak(pesan: str, kode: str = "roll", status: int = 409, **isi: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan, **isi})


def _jumlah(it: Dict[str, Any], nb: float) -> float:
    return round(nb / faktor_dasar(it), 4)


async def _tersedia(order: Dict[str, Any], pid: str) -> List[Dict[str, Any]]:
    """Roll utuh barang itu yang boleh dipegang pesanan ini sekarang, menurut aturan yang sama dengan Ganti roll; yang lama dulu."""
    from services import sales_p04_service as p04
    from services import hak_roll
    from services.roll_service import free_length
    calon = [r for r in (await p04.candidates(order, pid))["items"] if r.get("eligible") and not r.get("current") and r.get("status") == "available"]
    penuh = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [r["id"] for r in calon]}}, KOLOM)}
    utuh = [r for r in calon if r["id"] in penuh and abs(free_length(penuh[r["id"]]) - float(penuh[r["id"]]["length_remaining"])) <= EPS]
    hak = await hak_roll.hitung([pid], order.get("entity_id") or "") if utuh else None   # yang sudah dijanjikan ke pesanan lain tidak ditawarkan
    return [{**r, "dye_lot": penuh[r["id"]].get("dye_lot")} for r in utuh if hak.lain(r["id"], order["id"]) <= EPS]


async def pilihan(order: Dict[str, Any], siap: Any) -> Dict[str, Dict[str, Any]]:
    """Untuk layar: {barang per roll: roll yang dipegang (`terkunci` = sudah diambil gudang, atau masih di jalan antar gudang) dan roll utuh yang bisa ditambah}."""
    from services import so_override_service as mesin
    out: Dict[str, Dict[str, Any]] = {}
    for it in order.get("items") or []:
        if it.get("purchase_mode") != "roll":
            continue
        pid = it["product_id"]
        out[pid] = {
            "dipegang": [{"id": r["id"], "roll_no": r.get("roll_no") or r["id"], "lot": r.get("lot") or "", "length": round(float(r.get("length_remaining") or 0), 2),
                          "terkunci": siap.tidak_dilepas(r["id"]), "di_jalan": r["id"] in siap.jalan and r["id"] not in siap.tetap, "kendala": r["id"] in siap.dikunci - siap.tetap} for r in await mesin._held(order["id"], pid)],
            "tersedia": [{"id": r["id"], "roll_no": r.get("roll_no") or r["id"], "lot": r.get("lot") or "", "length": round(float(r.get("length_remaining") or 0), 2),
                          "warehouse_name": r.get("warehouse_name") or "", "other_lot": bool(r.get("other_lot"))} for r in await _tersedia(order, pid)],
            "unit": it.get("base_unit") or it.get("unit") or "", "ditunggu": round(float(it.get("backorder_qty") or 0), 2)}
    return out


async def _periksa_tambahan(order: Dict[str, Any], it: Dict[str, Any], ids: List[str], tetap: List[str], tersimpan: bool) -> List[Dict[str, Any]]:
    from services import sales_p04_service as p04
    from services.roll_service import free_length
    pid, nama = it["product_id"], nama_baris(it) or it["product_id"]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}, "product_id": pid}, KOLOM)}
    lagi = "Tolak permintaan ini, lalu minta pengusulnya memilih roll lain." if tersimpan else "Muat ulang lalu pilih roll lain."
    for x in ids:
        r = rolls.get(x)
        if not r or r.get("owner_entity_id") != order.get("entity_id"):
            raise tolak(f"Roll yang dipilih untuk {nama} tidak ada di stok PT ini. {lagi}")
        if r["status"] != "available" or abs(free_length(r) - float(r["length_remaining"])) > EPS:
            raise tolak(f"Roll {r.get('roll_no') or x} sudah dipakai pesanan lain. {lagi}")
    ctx = await ap.dari_pesanan(order)
    await ap.periksa_mutu(ctx, pid, ids)
    try:
        await p04.assert_rolls_allowed(order, pid, ids)
    except ValueError as exc:
        raise tolak(str(exc)) from exc
    await ap.periksa_roll(ctx, pid, ids, acuan=await ap.kelompok_roll(ctx, tetap) if tetap else None)
    return [rolls[x] for x in ids]


async def hitung(order: Dict[str, Any], lines: List[Dict[str, Any]], siap: Any, actor: Dict[str, Any], tersimpan: bool = False) -> Dict[str, Tuple[float, float]]:
    """Baris yang menyebut roll: `quantity`-nya diisi dari panjang roll yang dipegang sesudahnya. `tersimpan` = permintaan yang sedang diterapkan.
    → {barang: (panjang yang dilepas, panjang yang ditambah)}."""
    from services import so_override_service as mesin
    hasil: Dict[str, Tuple[float, float]] = {}
    by_pid = {i["product_id"]: i for i in order.get("items") or []}
    for ln in lines:
        lepas, tambah = (list(dict.fromkeys(ln.get(k) or [])) for k in ("roll_lepas", "roll_tambah"))
        it = by_pid.get(ln["product_id"]) or {}
        if ln.get("remove") or not (lepas or tambah or ln.get("tanpa_tunggu")):
            continue
        nama = nama_baris(it) or ln["product_id"]
        if it.get("purchase_mode") != "roll":
            raise tolak(f"{nama} dipesan menurut jumlah, bukan per roll. Isi jumlahnya saja.", status=400)
        held = {r["id"]: r for r in await mesin._held(order["id"], it["product_id"])}
        if hilang := [x for x in lepas if x not in held]:
            raise tolak(f"{len(hilang)} roll {nama} yang dilepas sudah tidak dipegang pesanan ini. "
                        + ("Tolak permintaan ini, lalu ajukan lagi." if tersimpan else "Muat ulang lalu pilih lagi."))
        if kunci := [held[x] for x in lepas if x in siap.tetap]:
            raise tolak(f"Roll {', '.join(str(r.get('roll_no') or r['id']) for r in kunci[:5])} sudah disiapkan gudang, jadi tidak bisa dilepas. "
                        "Pilih roll lain, atau kembalikan lewat retur sesudah diterima toko.", "sudah_disiapkan")
        if any(x in siap.dikunci for x in lepas):
            raise tolak(pesan_kendala(nama), "kendala_ambil", sementara=True)
        if jalan := [held[x] for x in lepas if x in siap.jalan]:
            raise tolak(f"Roll {', '.join(str(r.get('roll_no') or r['id']) for r in jalan[:5])} masih di jalan antar gudang. Tunggu sampai diterima, lalu lepas "
                        "rollnya.", "roll_di_jalan", sementara=True)
        if tambah and (order.get("quality_class") == "bs" or it.get("required_grade") == "BS"):
            raise tolak("Barang BS dipilih per roll atau per karung. Buat Pesanan BS baru untuk tambahannya.", "pesanan_bs", 400)
        if lepas and len(lepas) == len(tambah) and not tersimpan:
            from dependencies import has_permission
            if not await has_permission(actor, "inventory", "pegging"):   # menukar roll = keputusan pemenuhan, sama dengan Ganti roll
                raise tolak(f"Menukar roll {nama} tanpa mengubah jumlah rollnya dilakukan Admin Sales. Minta Admin Sales menukarnya.", status=403)
        baru = await _periksa_tambahan(order, it, tambah, [x for x in held if x not in lepas], tersimpan) if tambah else []
        turun, naik = sum(float(held[x]["length_remaining"]) for x in lepas), sum(float(r["length_remaining"]) for r in baru)
        hasil[it["product_id"]] = (round(turun, 2), round(naik, 2))
        nb = dasar(it) - turun + naik
        if ln.get("tanpa_tunggu"):
            nb -= float(it.get("backorder_qty") or 0)
        if nb <= EPS:
            raise tolak(f"Semua roll {nama} dilepas. Pakai Hapus bila barangnya tidak jadi.", status=400)
        ln["quantity"] = _jumlah(it, round(nb, 2))
    return hasil


async def pengganti(order: Dict[str, Any], add: Dict[str, Any], siap: Any) -> None:
    """Barang per roll diganti barang atau warna lain: rollnya sebanyak semula dan utuh, dipilih orangnya atau yang paling lama di gudang."""
    if "per_roll" not in add:
        return
    from services import so_override_service as mesin
    n = int(add["per_roll"] or 0) or len(await mesin._held(order["id"], add["ganti_dari"]))   # pesanan lama tidak mencatat jumlah rollnya
    from services.roll_service import kelompok_lot
    p = await db.products.find_one({"id": add["product_id"]}, {"_id": 0}) or {}
    nama = p.get("name") or add["product_id"]
    nanti = {**order, "items": [i for i in order.get("items") or [] if i["product_id"] != add["ganti_dari"]] + [{"product_id": add["product_id"], "product_name": nama}]}
    ids = list(dict.fromkeys(add.get("roll_ids") or []))
    if not ids:
        ada = await _tersedia(nanti, add["product_id"])
        ctx = await ap.dari_pesanan(nanti)
        if ctx.wajib_satu:   # satu lot yang cukup; yang paling lama di gudang dulu
            lot = [kelompok_lot(r, ctx.kebijakan) for r in ada]
            cukup = next((x for x in lot if lot.count(x) >= n), None)
            ada = [r for r, x in zip(ada, lot) if x == cukup]
        if len(ada) < n or not n:
            raise tolak(f"Roll utuh {nama} yang tersedia {len(ada)}, sedangkan yang diganti {n} roll. Kurangi dulu jumlah rollnya, atau pilih warna lain.", "roll_kurang")
        ids = [r["id"] for r in ada[:n]]
    rolls = await _periksa_tambahan(nanti, nanti["items"][-1], ids, [], False)
    total = round(sum(float(r["length_remaining"]) for r in rolls), 2)
    add["quantity"] = total
    add["rolls"] = [{"roll_id": r["id"], "take_qty": round(float(r["length_remaining"]), 2), "roll_no": r.get("roll_no") or ""} for r in rolls]
