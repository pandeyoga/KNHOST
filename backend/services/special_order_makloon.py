"""G1-H (tinjauan 5) — kesiapan order makloon satu barang pesanan khusus.

* `pastikan_siap` dijalankan tombol Realisasi SEBELUM jalur dicatat, SKU dirilis, atau PR dibuat: rute atau resep, jumlah bahan,
  lalu semua pemeriksaan pembuatan order makloon dijalankan tanpa menyimpan apa pun. Dulu yang kurang baru diketahui sesudah SKU
  dan PR lahir.
* `kurang` = pemeriksaan ringannya untuk panel pesanan, supaya yang kurang tampak sebelum tombolnya ditekan; `halangan_pr`
  menahan "Buat PR" selama datanya kurang, karena nilai PR-nya belum bisa dihitung.
* `usulan` dan `buat_rute`: artikel yang belum punya rute makloon dibuatkan dari pesanannya. Aturannya tetap di
  `product_route_service`; rute utama yang sudah ada (misalnya beli jadi) tidak diganti."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException

from db import db
from services import product_route_service as rute
from services import special_order_fulfillment as ful
from services.pr_nilai_makloon import harga_bahan


class DataKurang(ful.FulfillmentError):
    """Rute, resep, ukuran kain, atau harga bahan belum cukup untuk menghitung order makloon; belum ada yang dibuat.
    `bahan` = barang yang belum punya harga."""

    def __init__(self, pesan: str, *, bahan: str = ""):
        super().__init__(pesan)
        self.bahan = bahan


def _sudah_ada_order(n: Dict[str, Any]) -> bool:
    """Order makloon barang ini sudah lahir dari PR-nya (catatannya di pesanan bisa hilang): tinggal ditautkan."""
    return any((r.get("type") or r.get("kind")) == "makloon_order" and not r.get("voided")
               for _pr, baris in n.get("prs_dok") or [] for it in baris for r in it.get("realizations") or [])


def _rencana(od: Dict[str, Any], n: Dict[str, Any]) -> tuple:
    """PR dan barisnya seperti yang akan dibuat, belum disimpan."""
    baris = {"line_no": 1, "product_id": n["product_id"], "product_name": n["product_name"], "sku": n["product_sku"],
             "quantity": n["quantity"], "unit": n["unit"], "fulfillment_mode": "makloon"}
    return {"id": "rencana", "number": ful._label(od), "source": "special_order", "source_ref_id": od["id"],   # noqa: SLF001
            "source_item_key": n["key"], "entity_id": od.get("entity_id") or "",
            "warehouse_id": od.get("procurement_warehouse_id") or "", "items": [baris]}, baris


async def _punya_jalan(n: Dict[str, Any], entity_id: str) -> bool:
    """Artikelnya punya rute makloon, atau barangnya punya resep proses."""
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0, "template_id": 1}) or {}
    return bool(await rute.rute_makloon(n["product_id"], prod.get("template_id") or "", entity_id)
                or await db.process_recipes.find_one({"output_product_id": n["product_id"]}, {"_id": 1}))


async def _isian(od: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    from services import pr_sourcing_service as srcg
    if not await _punya_jalan(n, od.get("entity_id") or ""):
        raise DataKurang(f"Artikel {n['product_sku'] or n['product_name']} belum punya rute makloon atau Resep Proses, jadi order "
                         "makloonnya belum bisa dibuat. Buat rute makloonnya dulu, lalu realisasi.")
    pr, baris = _rencana(od, n)
    try:
        isian = srcg.isian_order(await srcg.rencana_makloon(pr, baris, float(baris["quantity"])))
    except srcg.SourcingError as exc:
        raise DataKurang(str(exc)) from exc
    try:
        await harga_bahan(isian["material_product_id"], pr["entity_id"])   # kosong = data kurang
    except srcg.SourcingError as exc:
        raise DataKurang(str(exc), bahan=isian["material_product_id"]) from exc
    return isian


def _diperiksa(n: Dict[str, Any]) -> bool:
    return n["effective_route"] == "makloon" and bool(n["product_id"]) and not n["active_docs"] and not _sudah_ada_order(n)


async def kurang(od: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """`data_kurang` = yang masih kurang ("" = cukup, atau bukan jalur makloon); `tawarkan_rute` = yang kurang adalah rutenya;
    `bahan_tanpa_hpp` = barang yang harga pokoknya kosong, tujuan tombol "Isi HPP perkiraan"."""
    from services.hpp_perkiraan import tanpa_harga
    if _diperiksa(n):
        try:
            await _isian(od, n)
        except DataKurang as exc:
            ent = od.get("entity_id") or ""
            return {"data_kurang": str(exc), "tawarkan_rute": not await _punya_jalan(n, ent),
                    "bahan_tanpa_hpp": await tanpa_harga(exc.bahan, ent) if exc.bahan else None}
    return {"data_kurang": "", "tawarkan_rute": False, "bahan_tanpa_hpp": None}


async def halangan_pr(od: Dict[str, Any], n: Dict[str, Any]) -> str:
    """Yang harus dilengkapi sebelum "Buat PR" jalur makloon ("" = lengkap), juga untuk PR susulan: PR yang dibuat selama datanya
    kurang hanya bernilai jasanya, jadi disetujui dengan nilai yang keliru."""
    try:
        if n["effective_route"] == "makloon" and n["product_id"]:
            await _isian(od, n)
    except DataKurang as exc:
        return str(exc)
    return ""


async def pastikan_siap(od: Dict[str, Any], n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    if not _diperiksa(n):
        return
    from dependencies import has_permission
    from services.makloon_order_service import create_makloon_order
    isian = await _isian(od, n)
    try:
        await create_makloon_order({**isian, "pr_id": "rencana", "pr_line_no": 1}, entity_id=od.get("entity_id") or "",
                                   actor_name=actor.get("name", ""), periksa_saja=True,
                                   can_deviate=await has_permission(actor, "makloon_order", "deviate_route"))
    except HTTPException as exc:
        if exc.status_code == 403:
            raise
        raise ful.FulfillmentError(f"Order makloon belum bisa dibuat. {exc.detail}") from exc


async def bahan_di_mitra(od: Dict[str, Any]) -> Dict[str, List[str]]:
    """Per barang pesanan: kalimat tentang bahan order makloon yang sudah batal tetapi belum kembali dari mitranya."""
    from services.special_order_status import angka
    from services.stock_bucket_service import subcon_qty_by_ref
    out: Dict[str, List[str]] = {}
    async for mk in db.makloon_orders.find({"special_order_id": od["id"], "status": {"$in": list(ful.MKO_DEAD)}, "material_at_partner": True},
                                           {"_id": 0, "mko_number": 1, "steps": 1, "special_order_item_key": 1}):
        for s in mk.get("steps") or []:
            sisa = await subcon_qty_by_ref(s.get("issue_ref") or "-") if s.get("awaiting_return") else 0.0
            if sisa > 0.01:
                out.setdefault(mk.get("special_order_item_key") or "", []).append(
                    f"{angka(sisa)} {s.get('input_unit') or ''} bahan {s.get('input_sku') or s.get('input_name') or ''} dari {mk.get('mko_number')} "
                    f"(sudah batal) masih di {s.get('makloon_name') or 'mitra'}. Catat pengembaliannya di Order Makloon.")
    return out


async def usulan(od: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Isian awal formulir rute: tahap, mitra, dan kontrak pemenang sample bila pemenangnya mitra makloon."""
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0}) or {}
    tpl = await db.product_templates.find_one({"id": prod.get("template_id") or ""}, {"_id": 0, "id": 1, "name": 1, "stage": 1})
    if not tpl:
        raise ful.FulfillmentError("Barang ini belum terhubung ke artikel di Master Produk, jadi rutenya belum bisa dibuat.")
    ent, menang = od.get("entity_id") or "", n.get("partner_kind") == "makloon"
    kontrak = await db.supplier_contracts.find_one({"id": n.get("contract_id") or ""}, {"_id": 0, "process_type": 1}) or {}
    proses = kontrak.get("process_type") or n.get("process_type") or ""
    body = await rute.usulan_makloon(prod, n["supplier_id"] if menang else "", n.get("contract_id", "") if menang else "",
                                     proses if menang else "", ent)
    return {"family": {**tpl, "variants": []}, "initial": body, "opts": await rute.step_options(ent)}


async def buat_rute(od: Dict[str, Any], n: Dict[str, Any], body: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    if rute.route_mode({"steps": body.get("steps") or []}) != "makloon":
        raise ful.FulfillmentError("Rute ini belum punya langkah makloon. Pilih tahap dan mitranya dulu.")
    prod = await db.products.find_one({"id": n["product_id"]}, {"_id": 0, "template_id": 1}) or {}
    return await rute.create(prod.get("template_id") or "", {"name": body.get("name"), "steps": body["steps"]}, actor, od.get("entity_id") or "",
                             origin_ref={"kind": "special_order", "id": od["id"], "number": od.get("number", "")})
