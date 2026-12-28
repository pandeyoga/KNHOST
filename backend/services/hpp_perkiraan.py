"""G1-H (tinjauan 7) — harga satu barang untuk PENILAIAN: nilai order yang butuh persetujuan dan perkiraan laba.

Urutannya: harga pokok nyata (rata-rata stok, atau harga pokok barang) → harga PO atau kontrak pembelian terakhir barang itu →
HPP perkiraan yang diisi di Master Produk → belum ada (data kurang, bukan nol).

`products.hpp_perkiraan` bukan harga pokok (S#096): tidak dijurnal, tidak masuk biaya roll, tidak disalin ke `harga_pokok`, dan
berhenti dipakai begitu ada sumber di atasnya. Yang boleh mengisinya memegang izin mengubah produk DAN melihat harga pokok; di
bawaan peran pembuat order makloon tidak memegang keduanya, jadi tidak bisa menurunkan nilai ordernya sendiri."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, parse_decimal, rupiah
from db import db

IZIN = (("product", "update"), ("nominal", "harga_pokok"))
SUMBER = {"hpp": "harga pokok nyata", "po": "harga PO terakhir", "kontrak": "harga kontrak pembelian", "perkiraan": "HPP perkiraan", "": "belum ada"}
HPP_OTOMATIS = ("Harga pokok (HPP) tidak bisa diisi langsung: terbentuk dari harga PO saat penerimaan barang. Untuk barang yang belum "
                "punya harga pokok, isi HPP perkiraan.")


async def _baris_berlaku(po: Dict[str, Any], prod: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris barang ini di isi PO yang berlaku. Perubahan yang belum disetujui belum berlaku: yang dibaca isi sebelum perubahannya."""
    from services.po_persetujuan import MENUNGGU, potret_berlaku
    from services.uom_service import load_fixed_factors, to_base
    isi = po if po.get("status") != MENUNGGU else po.get("isi_berlaku")
    if isi:
        return [i for i in isi.get("items") or [] if i.get("product_id") == prod["id"]]
    out = []
    for i in (potret_berlaku(po) or {}).get("items") or []:   # potret ringkas: tanpa id barang dan tanpa jumlah satuan dasar
        if i.get("sku") and i.get("sku") == prod.get("sku"):
            try:
                out.append({**i, "quantity_base": to_base(prod, float(i.get("quantity") or 0), i.get("unit") or prod.get("base_unit") or "", await load_fixed_factors())})
            except HTTPException:
                continue
    return out


#: PO yang isinya bisa menjadi "harga terakhir", dan urutannya.
SARING_PO: Dict[str, Any] = {"status": {"$nin": ["cancelled", "rejected", "draft"]}, "po_type": {"$ne": "blanket"}}
URUT_PO = [("created_at", -1), ("id", 1)]


def _berharga(it: Dict[str, Any]) -> bool:
    return float(it.get("quantity") or 0) > 0 and float(it.get("price", it.get("unit_price")) or 0) > 0


async def baris_po_terakhir(prod: Dict[str, Any], entity_id: str, *, supplier_id: str = "", kecuali_po: str = "",
                            pos: Optional[List[Dict[str, Any]]] = None) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(PO, barisnya) terakhir yang memesan barang ini di PT itu dan isinya berlaku; `supplier_id` = hanya ke pemasok itu. Pembaca
    tunggal "harga terakhir": penilaian order, isian form PO (`harga_beli`), dan kartu pemasok. `pos` = PO-nya yang sudah dibaca
    pemanggil massal dengan `SARING_PO`, yang terbaru dulu (`harga_beli.muat`)."""
    if pos is not None:
        for po in pos:
            if it := next((i for i in await _baris_berlaku(po, prod) if _berharga(i)), None):
                return po, it
        return None
    saring: Dict[str, Any] = {"items.product_id": prod["id"], **SARING_PO}
    if entity_id:
        saring["entity_id"] = entity_id
    if supplier_id:
        saring["supplier_id"] = supplier_id
    if kecuali_po:
        saring["id"] = {"$ne": kecuali_po}
    async for po in db.purchase_orders.find(saring, {"_id": 0}).sort(URUT_PO):
        for it in await _baris_berlaku(po, prod):
            if _berharga(it):
                return po, it
    return None


async def _harga_po(prod: Dict[str, Any], entity_id: str) -> Optional[Dict[str, Any]]:
    """Harga PO terakhir barang ini di PT itu yang isinya berlaku, per satuan dasar barangnya: sesudah diskon dan tanpa PPN, seperti nilai
    barangnya nanti saat diterima."""
    from services.po_persetujuan import MENUNGGU
    from services.po_pricing import po_line_net_unit_price
    ketemu = await baris_po_terakhir(prod, entity_id)
    if not ketemu:
        return None
    po, it = ketemu
    jumlah = float(it.get("quantity") or 0)
    dasar = float(it.get("quantity_base") or 0) or jumlah
    isi = {**po, **((po.get("isi_berlaku") or {}) if po.get("status") == MENUNGGU else {}), "items": [{"product_id": prod["id"], "price": it.get("unit_price"), **it}]}
    harga = po_line_net_unit_price({**isi, "nilai_tanpa_ppn": True}, product_id=prod["id"])
    return {"harga": round(harga * jumlah / dasar, 2), "sumber": "po", "rujukan": po.get("po_number") or "", "tanggal": str(po.get("created_at") or "")}


async def _harga_kontrak(prod: Dict[str, Any], entity_id: str) -> Optional[Dict[str, Any]]:
    from services import contract_service as cs
    from services import harga_beli as hb
    from services.od_biaya_service import harga_beli
    for k in await cs.milik_produk(prod["id"], entity_id=entity_id, contract_type="purchase"):
        if (k.get("currency") or "IDR") != "IDR":
            continue
        harga, alasan = await harga_beli({"cost_price": k.get("tariff_rate"), "contract_id": k["id"]}, prod, "")
        if harga and not alasan:
            at = await hb.aturan(entity_id)   # nilai barang = tanpa PPN, sama dengan saat diterima
            harga = hb.ubah_ppn(harga, at["termasuk_ppn"] if hb.dasar_ppn(k) is None else hb.dasar_ppn(k), False, at["faktor"])
            return {"harga": round(harga, 2), "sumber": "kontrak", "rujukan": k.get("contract_number") or "", "tanggal": str(k.get("created_at") or "")}
    return None


async def biaya(product_id: str, entity_id: str, prod: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{harga, sumber, rujukan}` per satuan dasar barang; `sumber` "" = belum ada harga sama sekali."""
    from services import costing_service as cost
    prod = prod or await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    nyata = float((await cost.wac_for_product(product_id, entity_id)).get("wac") or 0)
    if nyata > 0:
        return {"harga": nyata, "sumber": "hpp", "rujukan": ""}
    beli = [x for x in (await _harga_po(prod, entity_id), await _harga_kontrak(prod, entity_id)) if x] if prod else []
    if beli:
        akhir = max(beli, key=lambda x: x["tanggal"])
        return {k: akhir[k] for k in ("harga", "sumber", "rujukan")}
    kira = float(prod.get("hpp_perkiraan") or 0)
    return {"harga": kira, "sumber": "perkiraan" if kira > 0 else "", "rujukan": ""}


# ─── Belum ada harga sama sekali ──────────────────────────────────────────────
async def pengisi() -> str:
    """Nama peran yang bisa mengisi HPP perkiraan, untuk kalimat di layar."""
    from role_registry import role_label
    from services.notification_audience import roles_with_permission
    boleh = [set(await roles_with_permission(*x)) for x in IZIN]
    nama = sorted({role_label(r) for r in set.intersection(*boleh)})
    return " atau ".join(filter(None, [", ".join(nama[:-1]), *nama[-1:]])) or "pemegang izin mengubah produk dan melihat harga pokok"


async def tanpa_harga(product_id: str, entity_id: str) -> Optional[Dict[str, Any]]:
    """Barang yang belum punya sumber harga apa pun: isian tombol "Isi HPP perkiraan" di layar. None = harganya ada."""
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    if not prod or (await biaya(product_id, entity_id, prod))["harga"] > 0:
        return None
    return {"product_id": product_id, "template_id": prod.get("template_id") or "", "sku": prod.get("sku") or "", "name": prod.get("name") or "",
            "pengisi": await pengisi()}


def sebutan(prod: Dict[str, Any]) -> str:
    return " ".join(filter(None, [prod.get("name"), f"({prod['sku']})" if prod.get("sku") else ""])) or "order ini"


# ─── Mengisi di Master Produk ─────────────────────────────────────────────────
async def boleh_isi(actor: Dict[str, Any]) -> bool:
    import dependencies
    return all([await dependencies.has_permission(actor, *x) for x in IZIN])


async def info(prod: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Isi kotak HPP di formulir barang: harga pokok nyata, perkiraannya, dan sumber yang sekarang dipakai menilai."""
    from services import costing_service as cost
    nyata, pakai = await cost.wac_for_product(prod["id"], entity_id, prod), await biaya(prod["id"], entity_id, prod)
    kira = float(prod.get("hpp_perkiraan") or 0)
    dasar = f"{SUMBER[pakai['sumber']]}{' ' + pakai['rujukan'] if pakai['rujukan'] else ''} {rupiah(pakai['harga'])}" if pakai["harga"] > 0 else ""
    if pakai["sumber"] == "hpp":
        ket = "Barang ini sudah punya harga pokok nyata, jadi perkiraan tidak dipakai."
    elif dasar and pakai["sumber"] != "perkiraan":
        ket = f"Penilaian memakai {dasar}; perkiraan {'belum dipakai' if kira else 'belum perlu diisi'}."
    elif kira:
        ket = "Dipakai menilai order dan memperkirakan laba sampai ada harga PO, kontrak, atau penerimaan."
    else:
        ket = "Belum ada harga apa pun: order makloon berbahan ini belum bisa dinilai sampai perkiraannya diisi."
    return {"hpp": float(nyata.get("wac") or 0), "hpp_source": nyata.get("source") or "", "hpp_perkiraan": kira,
            "oleh": prod.get("hpp_perkiraan_oleh") or "", "pada": prod.get("hpp_perkiraan_at") or "", "satuan": prod.get("base_unit") or "",
            **pakai, "boleh_isi": pakai["sumber"] != "hpp", "keterangan": ket}


async def isian(actor: Dict[str, Any], prod: Dict[str, Any], nilai: Any, entity_id: str) -> Dict[str, Any]:
    """Isian produk untuk HPP perkiraan yang baru; kosong atau nol = dihapus. Ditolak bila harga pokok nyatanya sudah ada."""
    from dependencies import denied
    from services import costing_service as cost
    if not await boleh_isi(actor):
        raise denied([IZIN[1]], "HPP perkiraan hanya bisa diisi pemegang izin mengubah produk yang juga boleh melihat harga pokok.")
    try:
        angka = float(parse_decimal(nilai, 2)) if nilai not in (None, "") else 0.0
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, f"HPP perkiraan: {exc}") from None
    if not 0 <= angka < math.inf:
        raise HTTPException(400, "HPP perkiraan harus angka nol atau lebih.")
    nyata = float((await cost.wac_for_product(prod["id"], entity_id, prod, use_cache=False)).get("wac") or 0)
    if angka > 0 and nyata > 0:
        raise HTTPException(409, f"{sebutan(prod)} sudah punya harga pokok nyata {rupiah(nyata)}, jadi perkiraan tidak dipakai.")
    return {"hpp_perkiraan": angka, "hpp_perkiraan_oleh": actor.get("name", "") if angka else "", "hpp_perkiraan_at": now_iso() if angka else ""}


def tolak_yang_tidak_disimpan(data: Dict[str, Any], dikenal: List[str], prod: Dict[str, Any]) -> None:
    """Isian yang tidak akan disimpan ditolak bersama sebabnya, bukan dijawab berhasil. Nilai yang sama dengan yang tersimpan
    (layar mengirim balik barisnya) bukan perubahan."""
    asing = sorted(k for k, v in data.items() if k not in dikenal and (v or None) != (prod.get(k) or None))
    if not asing:
        return
    if {"harga_pokok", "hpp"} & set(asing):
        raise HTTPException(400, HPP_OTOMATIS)
    raise HTTPException(400, f"Isian {', '.join(asing)} tidak bisa diubah lewat formulir produk, jadi tidak ada yang disimpan.")
