"""BSK (BS kiloan; spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §6.3, §7.1, §7.5, §14) — jenis BS
kiloan dan karung.

Karung = dokumen `inventory_rolls` ber-`bentuk: "karung"` (satuan kg, grade BS, nilai 0 dengan sengaja), sehingga label,
pindai, stok, alokasi, surat jalan, dan HPP yang ada langsung berlaku. Menerima karung tidak menulis jurnal: nilainya 0
(nilai hasil makloon sudah dipikul roll non-BS, spec §7.1) dan stok lama dicatat tanpa nilai (§7.5).

Idempotensi (02_STANDAR §1): id karung `krg_{kunci}_{i}`. Karung yang sudah ada tidak membakar nomor lagi (nomor
`KRG-nnnnn` tidak bolong bila kirim ulang). Kirim ulang sesudah proses mati di tengah pembuatan karung diteruskan:
karung yang sudah ada harus berupa awalan `krg_{kunci}_0..k-1` yang cocok dengan isian (`karung_kunci`); karung utuh
dikembalikan apa adanya, karung setengah jadi (tanpa `bentuk`) disembuhkan sekali, sisanya dibuat.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db

JENIS_CAMPUR_SKU = "BSK-CAMPUR"
NAMA_CAMPUR = "BS Kiloan Campur"
KATEGORI = "BS Kiloan"
BENTUK_KARUNG = "karung"
SUMBER_TERIMA = ("makloon", "stok_awal", "regrade")
PREFIKS_KARUNG = "KRG-"
#: Sequence nomor karung sendiri: indeks unik `uq_entity_doctype` (entity_id, doc_type) hanya mengizinkan SATU dokumen
#: sequence per `doc_type`, sedangkan `roll_service.next_roll_no(prefix=…)` memakai `doc_type="ROLL"` untuk semua awalan
#: (awalan kedua bertabrakan dengan sequence `RL-`) — karung memakai `doc_type` sendiri.
_SEQ_KARUNG = {"entity_id": "_global", "doc_type": "ROLL_KARUNG", "prefix": PREFIKS_KARUNG}
PESAN = {
    "SPK_BATAL": "SPK {nomor} sudah dibatalkan — BS kiloan tidak bisa dicatat ke SPK ini.",
    "BERAT_WAJIB": "Isi berat setiap karung (kg, lebih dari 0).",
    "JENIS_BS_TIDAK_DIKENAL": "Jenis BS kiloan tidak dikenal. Pilih dari daftar jenis.",
    "JENIS_BS_ADA": "Jenis BS kiloan {nama} sudah ada.",
}


def galat(status: int, kode: str, pesan: str = "", **isi: Any) -> HTTPException:
    """Galat spec §14: `detail={"code", "message"}`; `isi` mengisi `{nomor}`/`{nama}` pada teks baku."""
    return HTTPException(status_code=status, detail={"code": kode, "message": pesan or PESAN[kode].format(**isi)})


def _dok_jenis(nama: str, sku: str, fabric_type: str = "", source: str = "system") -> Dict[str, Any]:
    import domain_registry as dr
    doc: Dict[str, Any] = {
        "id": new_id("prod"), "name": nama, "sku": sku, "bs_kiloan": True, "base_unit": "kg", "grade": "BS",
        "stage": "remnant", "lifecycle": "produksi", "category": KATEGORI, "status": "active", "is_active": True,
        "harga_pokok": 0, "price": 0, "reorder_point": 0, "reorder_qty": 0,   # BS tidak pernah dipesan ulang (X1-12)
        "created_at": now_iso(), "updated_at": now_iso()}
    if fabric_type:
        doc["fabric_type"] = fabric_type
    return dr.stamp_domain_defaults(doc, strict=True, source=source)


async def pastikan_jenis_bawaan() -> Dict[str, Any]:
    """Upsert per SKU: "BS Kiloan Campur" (`BSK-CAMPUR`). Aman dipanggil tiap start; tidak menimpa produk yang ada."""
    ada = await db.products.find_one({"sku": JENIS_CAMPUR_SKU}, {"_id": 0})
    if ada:
        return {"dibuat": False, "id": ada["id"]}
    doc = _dok_jenis(NAMA_CAMPUR, JENIS_CAMPUR_SKU)
    await db.products.update_one({"sku": JENIS_CAMPUR_SKU}, {"$setOnInsert": doc}, upsert=True)
    now = await db.products.find_one({"sku": JENIS_CAMPUR_SKU}, {"_id": 0, "id": 1})
    return {"dibuat": now["id"] == doc["id"], "id": now["id"]}


async def daftar_jenis() -> List[Dict[str, Any]]:
    rows = await db.products.find({"bs_kiloan": True}, {"_id": 0}).to_list(500)
    rows.sort(key=lambda p: (p.get("sku") != JENIS_CAMPUR_SKU, str(p.get("name") or "").casefold()))
    return rows


async def _sku_unik(nama: str) -> str:
    dasar = "BSK-" + (re.sub(r"[^A-Z0-9]+", "-", nama.upper()).strip("-")[:24] or "JENIS")
    sku, n = dasar, 1
    while await db.products.find_one({"sku": sku}, {"_id": 1}):
        n += 1
        sku = f"{dasar}-{n}"
    return sku


async def buat_jenis(nama: str, fabric_type: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jenis BS kiloan baru (produk `bs_kiloan`, satuan kg). Nama kembar (tanpa beda huruf besar) → 409 `JENIS_BS_ADA`."""
    import domain_registry as dr
    nama = " ".join(str(nama or "").split())
    if not nama:
        raise HTTPException(status_code=400, detail={"code": "NAMA_WAJIB", "message": "Isi nama jenis BS kiloan."})
    if any(str(p.get("name") or "").casefold() == nama.casefold() for p in await daftar_jenis()):
        raise galat(409, "JENIS_BS_ADA", nama=nama)
    try:
        doc = _dok_jenis(nama, await _sku_unik(nama), str(fabric_type or "").strip(), source="bs_jenis")
    except dr.DomainValidationError as exc:
        raise HTTPException(status_code=400, detail={"code": "DATA_JENIS_TIDAK_VALID", "message": str(exc)})
    doc["created_by"] = (actor or {}).get("name", "")
    await db.products.insert_one(dict(doc))
    return doc


async def nomor_karung() -> str:
    """Nomor karung berikutnya `KRG-00001` (sequence atomik `number_sequences`, deletion-safe; awal dari nomor tertinggi
    yang sudah ada). Dipanggil hanya untuk karung yang benar-benar baru (kirim ulang tidak membakar nomor)."""
    q = dict(_SEQ_KARUNG)
    if not await db.number_sequences.find_one(q, {"_id": 1}):
        top = 0
        async for d in db.inventory_rolls.find({"roll_no": {"$regex": rf"^{PREFIKS_KARUNG}[0-9]+$"}},
                                               {"_id": 0, "roll_no": 1}):
            top = max(top, int(str(d["roll_no"])[len(PREFIKS_KARUNG):]))
        try:
            await db.number_sequences.update_one(
                q, {"$setOnInsert": {**q, "last_no": top, "created_at": now_iso()}}, upsert=True)
        except DuplicateKeyError:
            pass   # inisialisasi paralel: dokumen sequence sudah dibuat pemanggil lain
    seq = await db.number_sequences.find_one_and_update(
        q, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}}, return_document=ReturnDocument.AFTER)
    return f"{PREFIKS_KARUNG}{seq['last_no']:05d}"


def _bulat_berat(nilai: Any) -> float:
    try:
        v = float(nilai or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(v, 2) if math.isfinite(v) else 0.0


async def periksa_isian(karung: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Isian karung `[{"berat_kg", "product_id"}]` → baris `[{berat, product_id}]` (berat dibulatkan 2 desimal), tanpa
    menulis apa pun. Berat kosong/≤ 0/tidak wajar → 400 `BERAT_WAJIB`; produk bukan jenis BS kiloan → 400
    `JENIS_BS_TIDAK_DIKENAL`. Dipakai juga `bs_regrade` di langkah PERIKSA (sebelum roll dikonsumsi)."""
    baris = [{"berat": _bulat_berat(k.get("berat_kg")), "product_id": str(k.get("product_id") or "")}
             for k in (karung or [])]
    if not baris or any(b["berat"] <= 0 for b in baris):
        raise galat(400, "BERAT_WAJIB")
    pids = {b["product_id"] for b in baris}
    jenis = {p["id"] for p in await db.products.find({"id": {"$in": list(pids)}, "bs_kiloan": True},
                                                      {"_id": 0, "id": 1}).to_list(len(pids) + 1)}
    if pids - jenis:
        raise galat(400, "JENIS_BS_TIDAK_DIKENAL")
    return baris


async def karung_kunci(kunci: str, entity_id: str, baris: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Karung yang sudah ada untuk `kunci` (kirim ulang / lanjutan sesudah proses mati), tanpa menulis apa pun. Id
    turunan `kunci` tidak memuat PT, jadi karung yang ada hanya dikenali bila berupa awalan `krg_{kunci}_0..k-1`
    (k ≤ jumlah isian) dengan PT, jenis, dan berat awal sama per indeks — utuh maupun setengah jadi. Selain itu 409
    `KUNCI_BENTROK`. `baris` = keluaran `periksa_isian`."""
    ada = {r["id"]: r for r in await db.inventory_rolls.find(
        {"id": {"$regex": f"^krg_{re.escape(kunci)}_[0-9]+$"}}, {"_id": 0}).to_list(len(baris) + 1)}
    awalan = [f"krg_{kunci}_{i}" for i in range(len(ada))]
    if len(ada) > len(baris) or set(ada) != set(awalan) or any(
            ada[rid].get("owner_entity_id") != entity_id or ada[rid].get("product_id") != baris[i]["product_id"]
            or round(float(ada[rid].get("length_initial") or 0), 2) != baris[i]["berat"]
            for i, rid in enumerate(awalan)):
        raise galat(409, "KUNCI_BENTROK", "Permintaan ini sudah dipakai untuk karung lain — muat ulang layar lalu "
                                          "simpan lagi.")
    return ada


async def terima_karung(*, entity_id: str, sumber: str, karung: List[Dict[str, Any]], warehouse_id: str,
                        bin_id: str = "", mko_id: str = "", step_seq: Optional[int] = None,
                        roll_asal: Optional[List[str]] = None, catatan: str = "", actor: Dict[str, Any],
                        kunci: str) -> List[Dict[str, Any]]:
    """Catat karung BS (nilai 0, tanpa jurnal). `karung=[{"berat_kg", "product_id"}]`; `sumber` ∈ makloon | stok_awal |
    regrade (`regrade` hanya dari `bs_regrade`, `roll_asal` = nomor roll). Semua isian diperiksa SEBELUM satu pun karung
    ditulis. Kirim ulang dengan `kunci` yang sama → karung yang sama (tanpa nomor baru)."""
    from services.bs_nilai import penanda_bs
    from services.roll_service import create_inbound_roll
    if sumber not in SUMBER_TERIMA:
        raise HTTPException(status_code=400, detail={"code": "SUMBER_TIDAK_DIKENAL",
                                                     "message": "Asal karung tidak dikenal."})
    kunci = str(kunci or "").strip()
    if not kunci:
        raise HTTPException(status_code=400, detail={"code": "KUNCI_WAJIB", "message": "Kunci kirim wajib diisi."})
    baris = await periksa_isian(karung)
    spk = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "mko_number": 1}) if mko_id else None
    asal = {"sumber": sumber, "ref_type": "makloon_order" if mko_id else "", "ref_id": mko_id or "",
            "ref_number": (spk or {}).get("mko_number", ""), "step_seq": step_seq,
            "roll_asal": list(roll_asal or [])}
    nama = (actor or {}).get("name") or "System"
    ada = await karung_kunci(kunci, entity_id, baris)   # diperiksa SEBELUM satu karung pun dibuat/ditulis
    if sumber != "regrade" and not ada:   # ATURAN-GUDANG — karung dari roll yang sudah di gudang ini tidak dinilai lagi
        from services.placement_rules import tolak_bila_melanggar
        await tolak_bila_melanggar(warehouse_id, [{"product_id": b["product_id"], "grade": "BS", "owner_entity_id": entity_id} for b in baris], saran="Pilih gudang lain.")
    out: List[Dict[str, Any]] = []
    for i, b in enumerate(baris):
        rid = f"krg_{kunci}_{i}"
        if rid in ada and ada[rid].get("bentuk") == BENTUK_KARUNG:   # kirim ulang: tidak ada yang ditulis
            out.append(ada[rid])
            continue
        if rid not in ada:   # cek ada dulu — nomor tidak bolong
            await create_inbound_roll(
                b["product_id"], warehouse_id, entity_id, b["berat"], unit="kg", grade="BS", grade_paksa=True,
                unit_cost=0.0, acquired_via="bs_karung", ref_id=mko_id or kunci, roll_id=rid,
                roll_no=await nomor_karung(), bin_id=bin_id or None, created_by=nama)
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {   # baru, atau sembuh dari henti di tengah
            "bentuk": BENTUK_KARUNG, "bs_asal": dict(asal), "bs_nilai": penanda_bs("karung"),
            "weight_kg": b["berat"], "secondary_measures": {"kg": b["berat"]}, "catatan": catatan or "",
            "updated_at": now_iso()}})
        out.append(await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}))
    return out


async def karung_per_spk(mko_id: str, scope_ids: List[str], gudang: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Karung BS yang dicatat ke SPK `mko_id` (hanya PT dalam `scope_ids` dan, bila diisi, gudang dalam `gudang`), berurut
    nomor."""
    rows = await db.inventory_rolls.find(
        {"bs_asal.ref_id": mko_id, "bentuk": BENTUK_KARUNG, "owner_entity_id": {"$in": list(scope_ids)},
         **({} if gudang is None else {"warehouse_id": {"$in": list(gudang)}})},
        {"_id": 0}).to_list(2000)
    pids = list({r.get("product_id") for r in rows})
    nama = {p["id"]: p.get("name", "") for p in await db.products.find(
        {"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(pids) + 1)}
    rows.sort(key=lambda r: str(r.get("roll_no") or ""))
    return [{"id": r["id"], "nomor": r.get("roll_no", ""), "product_id": r.get("product_id"),
             "produk": nama.get(r.get("product_id"), ""), "berat_kg": float(r.get("weight_kg") or 0),
             "status": r.get("status"), "warehouse_id": r.get("warehouse_id"),
             "owner_entity_id": r.get("owner_entity_id"), "asal": r.get("bs_asal") or {},
             "catatan": r.get("catatan", ""), "created_at": r.get("created_at")} for r in rows]
