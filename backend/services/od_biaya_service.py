"""G1-H (X1-04) — biaya satu barang pesanan khusus per SATUAN DASAR barangnya: dasar laba, lantai nego, harga pokok SKU,
dan estimasi permintaan. Satu pintu; tidak ada rumus kedua.

* Jalurnya: yang dipilih di pemenuhan; belum dipilih → pemenang sample barang itu (mitra makloon → makloon, pemasok barang
  jadi → beli). Jalur bawaan artikel hanya dipakai bila pemenangnya belum diketahui: satu artikel bisa punya warna yang
  dimenangkan pemasok dan warna yang dimenangkan pencelup.
* Jalur makloon: bahan + jasa dari rencana makloon yang sama dengan order-nya (rute, kontrak pemenang, susut) — tarif
  borongan dibagi jumlah pesanan. Dulu hanya ongkos jasanya yang dibaca sebagai biaya barang, tanpa melihat satuan tarif.
* Jalur beli: harga kontrak pemenang, dikonversi dari satuan kontraknya.
* Jalur yang dipakai sesudah harga dikunci berbeda dari jalur saat dikunci → biaya dihitung ulang (`samakan_dengan_jalur`);
  harga jual ke pelanggan tidak berubah.
* Barangnya jadi dibeli → biaya mengikuti harga di PO-nya (`pakai_harga_beli`, `cost_kind` "beli").

Bagian yang belum diketahui tidak ditebak: `cost_incomplete` = True dan `cost_note` menyebut yang kurang. `cost_price` lalu
berisi bagian yang sudah pasti (batas bawah: cukup untuk peringatan rugi dan lantai nego, bukan untuk menghitung laba)."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

from core_utils import now_iso, parse_decimal
from db import db
from services import contract_service as cs
from services import uom_rules_service as uomr

logger = logging.getLogger(__name__)

#: Keterangan biaya yang ikut disimpan saat harga dikunci (disamarkan bersama `cost_price`, `nominal_registry`).
#: `cost_estimated` = bahannya dinilai dengan HPP perkiraan: laba tampil bertanda perkiraan, tetapi biayanya bukan harga pokok.
KUNCI = ("cost_kind", "material_cost_unit", "service_cost_unit", "cost_incomplete", "cost_note", "cost_estimated", "cost_missing_product_id")
#: Pemenang sample → jalur pemenuhannya.
JALUR_PEMENANG = {"makloon": "makloon", "supplier": "purchase"}
BORONGAN = ("lot", "lumpsum", "custom")


def lewat_makloon(n: Dict[str, Any]) -> bool:
    """Jalur yang dipilih di pemenuhan; belum dipilih → menurut pemenang sample barang ini, baru bawaan artikelnya."""
    return (n.get("route") or JALUR_PEMENANG.get(n.get("partner_kind") or "") or n.get("default_route")) == "makloon"


async def jenis_pemenang(keputusan: Dict[str, Any]) -> str:
    """'makloon' / 'supplier' / '' — keputusan lama yang belum mencatat jenis mitranya dibaca dari kontraknya."""
    if keputusan.get("partner_kind") or not keputusan.get("contract_id"):
        return keputusan.get("partner_kind") or ""
    k = await cs.get_contract(keputusan["contract_id"]) or {}
    return {"makloon": "makloon", "purchase": "supplier"}.get(k.get("contract_type") or "", "")


async def harga_beli(n: Dict[str, Any], prod: Dict[str, Any], satuan: str) -> Tuple[Optional[float], str]:
    """(harga kontrak pemenang per `satuan`, alasan bila belum diketahui). Satuan sama dengan kontraknya → angka kontrak apa
    adanya: dulu lewat satuan dasar dulu, sehingga Rp45.250/kg menjadi Rp45.250,02 di PO."""
    if n.get("partner_kind") == "makloon":
        return None, "pemenang sample-nya mitra makloon (kontraknya ongkos jasa), harga beli barang jadinya belum ada"
    harga = float(n.get("cost_price") or 0)
    dasar = uomr.normalize_unit(prod.get("base_unit") or "")
    satuan = uomr.normalize_unit(satuan or "") or dasar
    kontrak = await cs.get_contract(n["contract_id"]) if n.get("contract_id") else None
    per = uomr.normalize_unit(cs.BASIS_UNIT_MAP.get(str((kontrak or {}).get("tariff_basis") or "").lower())
                              or (kontrak or {}).get("tariff_basis") or "") or dasar
    if per in BORONGAN and dasar not in cs.BASIS_UNIT_MAP:   # barang bersatuan lain (mis. pcs): kontrak hasil sample-nya
        per = dasar                                          # tercatat "borongan", harganya per satuan barang
    if harga <= 0 or not per or not satuan or per == satuan:
        return harga, ""
    from services.pr_sourcing_service import price_in_unit
    try:
        return round(await price_in_unit(prod, harga, per, satuan), 2), ""
    except uomr.UomRuleError:
        return None, f"harga kontraknya per {per}, sedangkan aturan 1 {per} = berapa {satuan} belum ada"


def pasti(biaya: Dict[str, Any]) -> bool:
    """Biaya yang boleh menjadi harga pokok SKU: lengkap, dan tidak memakai HPP perkiraan."""
    return not biaya.get("cost_incomplete") and not biaya.get("cost_estimated")


def _belum_lengkap(jenis: str, kurang: List[str], bahan: Optional[float] = None, jasa: Optional[float] = None, *,
                   perkiraan: str = "", tanpa_harga: str = "") -> Dict[str, Any]:
    alasan = "; ".join(dict.fromkeys(k for k in kurang if k))
    return {"cost_price": round((bahan or 0) + (jasa or 0), 2), "cost_kind": jenis, "material_cost_unit": bahan,
            "service_cost_unit": jasa, "cost_incomplete": bool(alasan),
            "cost_estimated": bool(perkiraan), "cost_missing_product_id": tanpa_harga,
            "cost_note": f"Biaya belum lengkap: {alasan}" if alasan else
            f"Bahan {perkiraan} dihitung dengan HPP perkiraan, belum harga pokok nyata" if perkiraan else ""}


async def biaya_barang(n: Dict[str, Any], prod: Optional[Dict[str, Any]], entity_id: str) -> Dict[str, Any]:
    """`n` = baris kebutuhan (`special_order_fulfillment.needs`): barang, jumlah, jalur, kontrak & harga pemenang."""
    harga = float(n.get("cost_price") or 0)
    if not lewat_makloon(n):
        beli, alasan = await harga_beli(n, prod, "") if prod else (harga, "")
        return {**_belum_lengkap("kontrak", [alasan]), "cost_price": beli or 0.0}
    if prod and n.get("quantity") and "quantity_base" in n and not n["quantity_base"]:
        return _belum_lengkap("makloon", [f"jumlah pesanan ({float(n['quantity']):g} {n.get('unit')}) belum bisa diubah ke "
                                          f"{prod.get('base_unit')}, aturan satuannya belum ada"])
    qty = float((n.get("quantity_base") if prod else None) or n.get("quantity") or 0)
    r: Dict[str, Any] = {"bahan": None, "jasa": None, "kurang": ["barang hasilnya belum lahir"]}
    if prod and qty > 0:
        from services import makloon_perkiraan_service as mper
        r = await mper.biaya_per_satuan(prod["id"], qty, entity_id=entity_id, kontrak_pilihan=n.get("contract_id") or "")
    if r["jasa"] is None and n.get("partner_kind") != "supplier":   # harga pemasok barang jadi bukan ongkos jasa
        kontrak = await cs.get_contract(n["contract_id"]) if n.get("contract_id") else None
        r["jasa"] = await _jasa_pemenang(harga, qty, prod, kontrak)
    return _belum_lengkap("makloon", r["kurang"], r["bahan"], r["jasa"], perkiraan=r.get("perkiraan", ""), tanpa_harga=r.get("tanpa_harga", ""))


async def _jasa_pemenang(harga: float, qty: float, prod: Optional[Dict[str, Any]],
                         kontrak: Optional[Dict[str, Any]]) -> float:
    """Jasa per satuan bila rencana makloon belum bisa dihitung: tarif kontrak pemenang untuk jumlah pesanan ÷ jumlah."""
    basis = str((kontrak or {}).get("tariff_basis") or "").lower()
    if qty > 0 and kontrak and prod:
        try:
            plan = await cs.compute_tariff(product=prod, qty_base=qty, contract=kontrak, label="biaya pesanan khusus")
            return round(parse_decimal(plan.get("amount"), 2) / qty, 2)
        except (cs.ContractError, uomr.UomRuleError):
            pass
    if qty > 0 and basis in BORONGAN:
        return round(harga / qty, 2)
    return round(harga, 2)


# ─── Jalur berganti sesudah harga dikunci ────────────────────────────────────
async def samakan_dengan_jalur(od_id: str, key: str, jalur: str, actor: Dict[str, Any]) -> None:
    """Barang `key` dipenuhi lewat `jalur` yang bukan jalur saat harganya dikunci → biaya, laba, harga pokok SKU, dan biaya
    di baris pesanan penjualan dihitung ulang; harga jual ke pelanggan tetap. Menjadi rugi → pemberitahuan rugi terkirim.

    `cost_at_lock` menyimpan biaya saat dikunci: kembali ke jalur itu = kembali ke angka itu. Biaya yang belum lengkap saat
    dikunci, atau yang memakai HPP perkiraan, bukan patokan: dihitung lagi begitu datanya ada, walau jalurnya sama. Yang sudah
    lengkap tidak bergeser."""
    from services import special_order_fulfillment as ful
    k = await _harga_terkunci(od_id, key, jalur)
    tuju = "makloon" if k and lewat_makloon(k["n"]) else "kontrak"
    sama = bool(k) and tuju == ("kontrak" if k["jenis"] == "beli" else k["jenis"])
    if not k or (sama and pasti(k["lama"])):
        return
    prod = await db.products.find_one({"id": k["n"]["product_id"]}, {"_id": 0})
    biaya = {**{x: None for x in KUNCI}, **k["awal"]} if k["awal"]["cost_kind"] == tuju and pasti(k["awal"]) else \
        await biaya_barang(k["n"], prod, k["od"].get("entity_id") or "")
    if sama:
        if all((biaya.get(x) or None) == (k["lama"].get(x) or None) for x in ("cost_price", "cost_incomplete", "cost_note")):
            return
        await _terapkan(k, biaya, actor, sebab="Biaya dilengkapi", catatan=(
            f"Item {k['n'].get('line_no') or 1}: biaya barang yang belum pasti saat harga dikunci dihitung ulang, harga jual ke pelanggan tetap."))
        return
    await _terapkan(k, biaya, actor, sebab="Jalur diganti", catatan=(
        f"Item {k['n'].get('line_no') or 1} dipenuhi lewat {ful.ROUTE_LABEL['makloon' if lewat_makloon(k['n']) else 'purchase']}, "
        "berbeda dari saat harga dikunci: biaya barang dihitung ulang, harga jual ke pelanggan tetap."))


async def pakai_harga_beli(od_id: str, key: str, harga: float, nomor_po: List[str], actor: Dict[str, Any], *,
                           diterima: List[str]) -> None:
    """Barang `key` dibeli seharga `harga` per satuan dasar: menggantikan biaya yang dipakai saat harga dikunci. `diterima` =
    id PO yang barangnya sudah masuk gudang: sejak itu dasar margin di pesanan penjualan pasti biaya beli ini."""
    k = await _harga_terkunci(od_id, key, "purchase")
    if not k:
        return
    tercatat = float(k["lama"].get("cost_price") or 0)
    if k["jenis"] != "makloon" and pasti(k["lama"]) and abs(tercatat - harga) < 0.5:   # beda pembulatan satuan
        harga = tercatat
    else:
        await _terapkan(k, {**{x: None for x in KUNCI}, "cost_price": harga, "cost_kind": "beli", "cost_incomplete": False, "cost_note": ""},
                        actor, sebab="Harga beli", catatan=(
                            f"Item {k['n'].get('line_no') or 1} dibeli lewat {', '.join(nomor_po)}: biaya barang mengikuti harga beli itu, "
                            "harga jual ke pelanggan tetap."))
    lain = {"product_id": k["n"]["product_id"], "po_id": {"$nin": diterima}, "unit_cost": {"$gt": 0}}
    if diterima and not await db.inventory_rolls.find_one(lain, {"_id": 1}):   # tidak tercampur stok berbiaya lain
        await _samakan_baris_so(k["od"], k["n"], k["idx"] is not None, awal=0.0, biaya=harga, lengkap=True, pasti=True)


async def laba_nyata(od: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """Nilai pesanan penjualannya (tanpa PPN) dikurangi HPP yang SUDAH dijurnal saat barangnya keluar gudang dan ongkir yang
    ditanggung KN (`ongkir_service.per_pesanan`); bukan hitungan baru. Ongkir yang ditanggung pelanggan ikut mengurangi sampai
    ditagihkan (`ongkir_belum_ditagih`); sesudah itu biayanya diganti tagihannya, dan tagihan itu bukan bagian nilai pesanan. None
    selama belum seluruh barang terkirim atau masih ada surat jalan yang HPP-nya belum dijurnal. Di luar retur."""
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    from services import ongkir_service
    so = await db.sales_orders.find_one({"id": od.get("linked_sales_order_id") or "-", "status": {"$in": ["shipped", "done"]}},
                                        {"_id": 0, "id": 1, "entity_id": 1, "grand_total": 1, "ppn_amount": 1})
    if not so:
        return None
    jurnal = await db.journal_entries.find({"status": {"$ne": "void"}, "reversed_by_entry_id": {"$exists": False}, "$or": [
        {"source_type": "sales_cogs", "source_id": so["id"]}, {"source_type": "shipment_cogs", "ref.order_id": so["id"]}]},
        {"_id": 0, "source_type": 1, "source_id": 1, "entity_id": 1, "lines": 1}).to_list(500)
    kirim = {s["id"] async for s in db.shipments.find({"order_id": so["id"], "status": {"$nin": list(gl.SHIPMENT_DEAD)}}, {"_id": 0, "id": 1})}
    if not jurnal or (kirim - {j["source_id"] for j in jurnal} and not any(j["source_type"] == "sales_cogs" for j in jurnal)):
        return None
    # Akun HPP menurut Pemetaan Akun PT jurnalnya, termasuk akun yang dipakai sebelum pemetaannya diganti (G1-F, SSOT-11).
    akun = {e: set(await glm.known_codes("persediaan.hpp", e)) for e in {j.get("entity_id") or so.get("entity_id") for j in jurnal}}
    hpp = round(sum(float(ln.get("debit") or 0) - float(ln.get("credit") or 0) for j in jurnal for ln in j["lines"]
                    if ln.get("account_code") in akun[j.get("entity_id") or so.get("entity_id")]), 2)
    nilai = round(float(so.get("grand_total") or 0) - float(so.get("ppn_amount") or 0), 2)
    if hpp <= 0:
        return None
    o = (await ongkir_service.per_pesanan([so["id"]])).get(so["id"]) or {"ongkir": 0.0, "belum_ditagih": 0.0}
    laba = round(nilai - hpp - o["ongkir"], 2)
    return {"revenue": nilai, "cogs": hpp, **({"ongkir": o["ongkir"]} if o["ongkir"] else {}),
            **({"ongkir_belum_ditagih": o["belum_ditagih"]} if o["belum_ditagih"] else {}), "profit": laba, "pct": round(laba / hpp * 100, 2)}


async def _harga_terkunci(od_id: str, key: str, jalur: str) -> Optional[Dict[str, Any]]:
    """Harga terkunci satu barang beserta kebutuhannya di `jalur`; None bila belum dikunci atau barangnya bukan yang dikunci."""
    from services import special_order_fulfillment as ful
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0}) or {}
    pr = od.get("pricing") or {}
    if not pr.get("locked"):
        return None
    n = next((r for r in await ful.needs(od) if r["key"] == key), None)
    if not n or not n.get("product_id"):
        return None
    n = {**n, "route": jalur or n.get("route")}
    per_barang = pr.get("mode") == "items"
    idx = next((i for i, x in enumerate(pr.get("items") or []) if x.get("item_id") == n["item_id"]), None) if per_barang else None
    lama = pr["items"][idx] if idx is not None else pr
    if (per_barang and idx is None) or (lama.get("product_id") or n["product_id"]) != n["product_id"]:
        return None
    jenis = lama.get("cost_kind") or "kontrak"   # terkunci sebelum X1-04: selalu harga kontrak
    awal = lama.get("cost_at_lock") or {"cost_kind": jenis, "cost_price": lama.get("cost_price") or 0,
                                        **{k: lama.get(k) for k in KUNCI if k != "cost_kind"}}
    return {"od": od, "n": n, "idx": idx, "lama": lama, "jenis": jenis, "awal": awal}


async def _terapkan(k: Dict[str, Any], biaya: Dict[str, Any], actor: Dict[str, Any], *, sebab: str, catatan: str) -> None:
    from services import od_pricing_service as odp
    od, n, idx, lama = k["od"], k["n"], k["idx"], k["lama"]
    per_barang = idx is not None
    lengkap = not biaya.get("cost_incomplete")
    baru = {**biaya, "cost_at_lock": k["awal"],
            **odp.laba(float(lama.get("final_unit_price") or 0), biaya["cost_price"], not lengkap),
            "comparator_unit_price": round(biaya["cost_price"] * (1 + float(lama.get("margin_pct") or 0) / 100), 2) if lengkap else 0.0}
    awalan = f"pricing.items.{idx}." if per_barang else "pricing."
    syarat = {f"{awalan}cost_kind": lama.get("cost_kind"), f"{awalan}cost_price": lama.get("cost_price"),
              **({f"{awalan}item_id": n["item_id"]} if per_barang else {})}
    baris = {**lama, **baru, "description": lama.get("description") or n.get("description")}
    # Turunannya dulu, harga terkunci paling akhir: proses yang mati di tengah meninggalkan biaya lama di pesanannya, sehingga
    # pengulangannya menjalankan semuanya lagi. Dulu urutannya terbalik dan harga pokok serta baris pesanan penjualan tertinggal.
    await _turunkan(k, baris, awal=float(lama.get("cost_price") or 0))
    if baru["loss"]:
        await odp.warn_loss(od, {"mode": "items", "items": [baris]}, actor, sebab=sebab, ref=f"{n['key']}:{biaya['cost_price']:g}")
    res = await db.special_orders.update_one({"id": od["id"], "pricing.locked": True, **syarat}, {
        "$set": {**{f"{awalan}{x}": v for x, v in baru.items()}, "updated_at": now_iso()},
        "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""), "note": catatan}}})
    kini = await _harga_terkunci(od["id"], n["key"], n.get("route") or "") if res.matched_count == 0 else None
    if kini:   # proses lain lebih dulu mengubahnya: turunannya mengikuti yang tercatat di pesanan
        await _turunkan(kini, kini["lama"], awal=float(biaya["cost_price"] or 0))


async def _turunkan(k: Dict[str, Any], baris: Dict[str, Any], *, awal: float) -> None:
    """Harga pokok SKU dan biaya baris pesanan penjualan mengikuti `baris` (harga terkunci satu barang)."""
    od, n, idx, per_barang = k["od"], k["n"], k["idx"], k["idx"] is not None
    lengkap, biaya = pasti(baris), float(baris.get("cost_price") or 0)
    kembar = [baris if i == idx else x for i, x in enumerate(od["pricing"]["items"])] if per_barang else [baris]
    pokok = {x.get("cost_price") for x in kembar if (x.get("product_id") or n["product_id"]) == n["product_id"]}
    if lengkap and biaya > 0 and len(pokok) == 1:   # sama dengan kunci harga: biaya separuh atau dua biaya berbeda bukan harga pokok
        await db.products.update_one({"id": n["product_id"]}, {"$set": {"harga_pokok": biaya, "updated_at": now_iso()}})
    await _samakan_baris_so(od, n, per_barang, awal=awal, biaya=biaya, lengkap=lengkap)


async def _samakan_baris_so(od: Dict[str, Any], n: Dict[str, Any], per_barang: bool, *, awal: float, biaya: float,
                            lengkap: bool, pasti: bool = False) -> None:
    """Baris pesanan penjualan memotret biaya saat dibuat: `cost_price` (lantai nego) dan `unit_cost` (dasar margin komisi,
    yang untuk barang belum berstok = harga pokok SKU). `unit_cost` dari biaya rata-rata stok nyata tidak disentuh, kecuali
    `pasti`: barangnya sudah diterima dan seluruh stoknya berbiaya itu."""
    so_id = od.get("linked_sales_order_id") or ""
    if not so_id:
        return
    baris = {"special_order_price": True, "product_id": n["product_id"],
             **({"special_order_item_id": n["item_id"]} if per_barang else {})}
    aktif = {"id": so_id, "status": {"$nin": ["cancelled", "done", "shipped"]}}
    await db.sales_orders.update_one({**aktif, "items": {"$elemMatch": baris}}, {"$set": {"items.$.cost_price": biaya}})
    if lengkap and (awal > 0 or pasti):
        lama = {"$ne": round(biaya, 2)} if pasti else round(awal, 2)
        await db.sales_orders.update_one({**aktif, "items": {"$elemMatch": {**baris, "unit_cost": lama}}},
                                         {"$set": {"items.$.unit_cost": round(biaya, 2), "updated_at": now_iso()}})   # analitik membaca ulang
