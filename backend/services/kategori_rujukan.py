"""G1-F (SSOT-09) — rujukan nama kategori produk: SATU tempat yang tahu siapa saja yang menyimpan nama kategori.

Kategori dikenali lewat `product_categories.id`; pemakainya menyimpan NAMA. Mengganti nama dulu hanya menyalin nama baru
ke produk dan induk artikel, sehingga tarif komisi, aturan simpan gudang, dan kebijakan retur berhenti cocok tanpa
peringatan (komisi pesanan berikutnya menjadi nol). Kini:

* nama yang pernah dipakai dicatat di kategori itu (`nama_lama`), jadi pesanan lama yang memotret nama lama tetap menemukan
  tarif, kebijakan retur, dan baris laporannya (`nama_kini`);
* semua data induk yang menyimpan nama ikut diperbarui (`perbarui_rujukan`). Aman diulang: yang diganti selalu semua nama
  lama milik kategori itu, sehingga perbaruan yang terputus selesai saat nama yang sama disimpan sekali lagi;
* bila tidak bisa (tarif komisi untuk nama baru sudah ada) → ditolak lebih dulu dengan pesan (`tolak_bila_bentrok`).

Dokumen transaksi (pesanan, surat jalan) tidak diubah: namanya adalah potret saat dokumen dibuat.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from fastapi import HTTPException

from core_utils import now_iso
from db import db

#: Turunan yang boleh disusun ulang (bukan dokumen): laporan per kategori tidak terbelah nama lama/baru.
FAKTA = ("fact_sales_lines", "fact_shipment_sales")
_ULANG = 5


async def peta_nama_kini() -> Dict[str, str]:
    """`{nama lama: nama sekarang}`. Nama lama yang kini dipakai kategori lain tidak ikut (nama itu milik kategori lain)."""
    rows = await db.product_categories.find({}, {"_id": 0, "name": 1, "nama_lama": 1}).to_list(None)
    kini = {r.get("name") for r in rows}
    return {lama: r["name"] for r in rows for lama in (r.get("nama_lama") or []) if lama not in kini}


async def nama_kini(nama: Iterable[str]) -> List[str]:
    peta = await peta_nama_kini()
    return [peta.get(n, n) for n in nama]


async def samakan_baris(orders: List[Dict[str, Any]]) -> None:
    """Untuk penyusun baris fakta: nama kategori di potret pesanan (di memori) → nama sekarang."""
    peta = await peta_nama_kini()
    for o in orders if peta else []:
        for it in o.get("items") or []:
            if isinstance(it, dict) and it.get("category") in peta:
                it["category"] = peta[it["category"]]


async def tolak_bila_bentrok(lama: str, baru: str) -> None:
    """409 bila satu PT punya tarif komisi untuk nama lama DAN nama baru: tidak jelas mana yang berlaku."""
    pt_lama = set(await db.incentive_rates.distinct("entity_id", {"rate_key": f"kategori:{lama}"}))
    bentrok = [e for e in await db.incentive_rates.distinct("entity_id", {"rate_key": f"kategori:{baru}"}) if e in pt_lama]
    if not bentrok:
        return
    from services.party_card import _nama_pt
    nama = await _nama_pt([e for e in bentrok if e != "all"])
    label = ", ".join("Semua PT" if e == "all" else nama.get(e, e) for e in sorted(bentrok))
    raise HTTPException(status_code=409, detail=(
        f"Nama kategori belum bisa diganti: tarif komisi untuk “{lama}” dan “{baru}” sama-sama ada di {label}. "
        "Hapus salah satunya di Tarif Insentif, lalu ganti namanya."))


def _ganti(daftar: Any, lama: set, baru: str) -> Tuple[Any, bool]:
    if not isinstance(daftar, list) or not any(str(x).strip() in lama for x in daftar):
        return daftar, False
    out: List[Any] = []
    for x in daftar:
        x = baru if str(x).strip() in lama else x
        if x not in out:
            out.append(x)
    return out, True


def _ganti_aturan_node(node: Dict[str, Any], lama: set, baru: str) -> bool:
    """Aturan simpan di zona/lemari/tingkat/bin (di tempat). → ada yang berubah."""
    berubah = False
    aturan = node.get("rules")
    if isinstance(aturan, dict):
        aturan["categories"], kena = _ganti(aturan.get("categories") or [], lama, baru)
        berubah = kena
    for anak in ("racks", "levels", "bins"):
        for n in node.get(anak) or []:
            if isinstance(n, dict):
                berubah = _ganti_aturan_node(n, lama, baru) or berubah
    return berubah


async def _gudang(lama: set, baru: str) -> int:
    n = 0
    for wid in await db.warehouses.distinct("id"):
        for _ in range(_ULANG):   # baca → ganti → tulis bersyarat: ubahan denah yang bersamaan tidak tertimpa
            wh = await db.warehouses.find_one({"id": wid}, {"_id": 0, "storage_rules": 1, "zones": 1, "updated_at": 1})
            if not wh:
                break
            setel: Dict[str, Any] = {}
            sr = wh.get("storage_rules")
            if isinstance(sr, dict):
                daftar, kena = _ganti(sr.get("categories"), lama, baru)
                if kena:
                    setel["storage_rules.categories"] = daftar
            zona = wh.get("zones") or []
            if any([_ganti_aturan_node(z, lama, baru) for z in zona if isinstance(z, dict)]):
                setel["zones"] = zona
            if not setel:
                break
            hasil = await db.warehouses.update_one({"id": wid, "updated_at": wh.get("updated_at")},
                                                   {"$set": {**setel, "updated_at": now_iso()}, **({"$inc": {"zones_rev": 1}} if "zones" in setel else {})})
            if hasil.modified_count:
                n += 1
                break
        else:
            raise RuntimeError(f"Aturan simpan gudang {wid} sedang diubah orang lain")
    return n


async def perbarui_rujukan(kategori: Dict[str, Any]) -> Dict[str, int]:
    """Semua pemakai nama lama kategori ini → nama sekarang. → jumlah per jenis (yang nol tidak disebut)."""
    baru = kategori["name"]
    dipakai_lain = set(await db.product_categories.distinct("name", {"id": {"$ne": kategori["id"]}}))
    lama = {n for n in kategori.get("nama_lama") or [] if n and n != baru and n not in dipakai_lain}
    if not lama:
        return {}
    q, now = {"$in": sorted(lama)}, now_iso()
    out = {"produk": (await db.products.update_many({"category": q}, {"$set": {"category": baru}})).modified_count}
    # KODE perbaikan M-6 — induk (format baru & lama) ikut: varian baru mewarisi nama kategori induk (`warisan_kode`), dan
    # kode artikel tidak berubah (kode2 tetap).
    out["artikel"] = (await db.product_templates.update_many(
        {"category": q}, {"$set": {"category": baru, "updated_at": now}})).modified_count
    out["tarif_komisi"] = (await db.incentive_rates.update_many(
        {"rate_key": {"$in": [f"kategori:{n}" for n in sorted(lama)]}},
        {"$set": {"category": baru, "rate_key": f"kategori:{baru}", "updated_at": now}})).modified_count
    await db.incentive_rates.update_many({"category": q}, {"$set": {"category": baru}})   # tarif artikel/varian: label saja
    out["kebijakan_retur"] = (await db.sales_return_policies.update_many(
        {"scope": "category", "scope_ref": q}, {"$set": {"scope_ref": baru, "updated_at": now}})).modified_count
    out["gudang"] = await _gudang(lama, baru)
    for koleksi in FAKTA:
        for kolom in ("category", "product_category"):   # `product_category` = kategori dasbor penjualan (G5-A)
            await db[koleksi].update_many({kolom: q}, {"$set": {kolom: baru}})
    return {k: v for k, v in out.items() if v}
