"""G1-H — barang pesanan khusus yang dipenuhi lewat PEMBELIAN, dari pintu mana pun PR dan PO-nya dibuat.

* PR yang dibuat dari pesanannya, dan PR manual yang barangnya SKU khusus pesanan itu, tercatat di barangnya. PO dari halaman
  Permintaan Pembelian langsung tertaut seperti PO dari tombol realisasi. Dulu pesanannya tetap "Terkonfirmasi" selamanya.
* Barang yang jalurnya diputus beli tidak menunggu rilis R&D (`bebas_rilis`): rilis itu syarat memproduksi/menjual umum.
* Memilih pemasok yang bukan pemenang sample = menyimpang: wajib beralasan dan diperingatkan, sama dengan mengganti jalur.
* Biaya barang mengikuti harga beli di PO-nya (`samakan_biaya`), bukan lagi perkiraan jalur sebelumnya.

Satu PO bisa memuat barang beberapa pesanan khusus: `special_order_ids` menyebut semuanya, `special_order_id` yang pertama."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core_utils import now_iso
from db import db
from services import special_order_fulfillment as ful

BERJALAN = ("confirmed", "in_production", "ready")
#: Tahap R&D yang masih berjalan; "dihentikan" tetap tidak boleh dibeli.
BELUM_RILIS = ("konsep", "labdip", "proofing", "disetujui")
ALASAN_MINIMAL = 5
Barang = Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], Dict[str, Any]]   # (pesanan khusus, kebutuhan barangnya, baris PR, PR-nya)


async def _dibeli(od_id: str, product_id: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    od = await db.special_orders.find_one({"id": od_id, "status": {"$in": list(BERJALAN)}}, {"_id": 0}) if od_id and product_id else None
    return [(od, n) for n in await ful.needs(od) if n["product_id"] == product_id and n["effective_route"] == "purchase"] if od else []


async def _pesanan_sku(product_id: str) -> str:
    return ((await db.products.find_one({"id": product_id}, {"_id": 0, "special_order_id": 1})) or {}).get("special_order_id") or ""


async def barang_dari_pr(pr: Dict[str, Any], line_nos: Optional[Iterable[int]] = None) -> List[Barang]:
    """Barang pesanan khusus yang DIBELI di balik baris PR ini (kosong = PR biasa)."""
    from services.pr_sourcing_service import normalize_mode
    pilih = set(line_nos or [])
    baris = [it for it in pr.get("items") or [] if normalize_mode(it.get("fulfillment_mode")) == "purchase" and (not pilih or it.get("line_no") in pilih)]
    if pr.get("source") == "special_order":
        od, key = await ful._pesanan_dari_pr(pr)   # noqa: SLF001
        if od:
            n = next((r for r in await ful.needs(od) if r["key"] == key), None)
            return [(od, n, baris[0], pr)] if n and baris else []
        if pr.get("source_item_key"):   # PR jalur lama yang sudah dilepas dari pesanannya
            return []
    out: List[Barang] = []
    for it in baris:
        asal = pr.get("source_ref_id") if pr.get("source") == "special_order" else await _pesanan_sku(it.get("product_id") or "-")
        out += [(od, n, it, pr) for od, n in await _dibeli(asal or "", it.get("product_id") or "")]
    return out


async def bebas_rilis(produk: List[Dict[str, Any]], od_id: str = "") -> Set[str]:
    """Id produk belum rilis yang tetap boleh dibeli karena jalurnya di pesanan khususnya diputus beli."""
    return {p["id"] for p in produk if (p.get("lifecycle") or "") in BELUM_RILIS
            and await _dibeli(od_id or p.get("special_order_id") or "", p["id"])}


async def tautkan_pr(pr: Dict[str, Any]) -> None:
    """PR manual yang barangnya SKU khusus sebuah pesanan → tercatat di barangnya dan membawa isi pesanannya."""
    from services import special_order_brief as brief_svc
    barang, isi = await barang_dari_pr(pr), []
    for od, n, _it, _pr in barang:
        item = next((i for i in od.get("items") or [] if i.get("id") == n["item_id"]), None) if n["item_id"] else None
        isi.append(await brief_svc.susun_brief(od, item))
        if await ful._find_pr(od["id"], n["key"], n["state"]):   # noqa: SLF001 — PR pertamanya masih berlaku
            continue
        kunci_pr = f"fulfillment.{n['key']}.pr_id"   # hanya bila catatannya belum berubah sejak dibaca (dua PR bersamaan)
        await db.special_orders.update_one({"id": od["id"], kunci_pr: n["state"].get("pr_id")}, {
            "$set": {kunci_pr: pr["id"], f"fulfillment.{n['key']}.pr_number": pr["number"],
                     f"fulfillment.{n['key']}.route": "purchase", "updated_at": now_iso(),
                     **({} if od.get("linked_pr_id") else {"linked_pr_id": pr["id"], "linked_pr_number": pr["number"]})},
            "$push": {"status_history": {"status": od.get("status"), "timestamp": now_iso(), "user": pr.get("created_by", ""),
                                         "note": f"Item {n['line_no']}: PR {pr['number']} dibuat di Permintaan Pembelian."}}})
    if barang:
        kepala = {"special_order_ids": list(dict.fromkeys(b[0]["id"] for b in barang)), "order_briefs": pr.get("order_briefs") or isi}
        pr.update(kepala)
        await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": kepala})


# ─── Pemasok yang bukan pemenang sample ──────────────────────────────────────
def _bukan_pemenang(n: Dict[str, Any], supplier_id: str) -> bool:
    """Pemenang mitra makloon: alasannya sudah ditulis saat jalurnya diganti ke beli."""
    return bool(n.get("supplier_id")) and n.get("partner_kind") != "makloon" and n["supplier_id"] != supplier_id


def periksa_pemasok(barang: List[Barang], supplier: Dict[str, Any], alasan: str) -> None:
    """Dipanggil SEBELUM PO dibuat."""
    from services.pr_sourcing_service import SourcingError
    lain = [n for _od, n, _it, _pr in barang if _bukan_pemenang(n, supplier["id"])]
    if lain and len((alasan or "").strip()) < ALASAN_MINIMAL:
        nama = ", ".join(dict.fromkeys(n["description"] or n["product_name"] or n["product_sku"] for n in lain))
        raise SourcingError(f"{supplier.get('name') or 'Pemasok ini'} bukan pemenang sample {nama}. Tulis alasan memilih pemasok lain "
                            f"(minimal {ALASAN_MINIMAL} huruf).")


async def tautkan_po(po: Dict[str, Any], alasan: str, actor: Dict[str, Any], *, prs: Iterable[Dict[str, Any]] = (),
                     harga_pemenang: bool = False) -> List[str]:
    """PO dari PR → tertaut ke barang pesanan khususnya; mengembalikan peringatan yang perlu dibaca pembuatnya. Satu-satunya
    jalan menautkan PO, dan aman diulang (G7-T: proses yang mati diteruskan dari awal).

    `prs` = PR yang sedang dicatat, sudah memuat realisasi PO ini; PR lain di PO gabungan dibaca dari database supaya kepala PO
    menyebut semua pesanannya. Jumlah yang terbeli milik `ful.catat_po_dari_pr` (catatan realisasi PR): PR yang belum
    mencatatnya diteruskan bersama kuncinya sendiri. `harga_pemenang` = PO lahir dari tombol di pesanannya: harganya harga
    kontrak pemenang yang dikunci."""
    from services import rnd_revalidation_service as rv
    from services.pr_sourcing_service import jumlah_tercatat
    produk, dipegang = {i.get("product_id") for i in po.get("items") or []}, {p["id"]: p for p in prs}
    barang: List[Barang] = []
    for pr_id in dict.fromkeys(x for x in [*(po.get("pr_ids") or []), po.get("pr_id"), po.get("source_pr_id")] if x):
        pr = dipegang.get(pr_id) or await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
        barang += [b for b in await barang_dari_pr(pr, (po.get("source_pr_lines") or {}).get(pr_id)) if b[1]["product_id"] in produk] if pr else []
    if not barang:
        return []
    supplier = await db.suppliers.find_one({"id": po.get("supplier_id")}, {"_id": 0}) or {"id": po.get("supplier_id"), "name": po.get("supplier_name")}
    ids = list(dict.fromkeys(b[0]["id"] for b in barang))
    od0, n0 = barang[0][:2]
    unik = list({(b[0]["id"], b[1]["key"]): b[1] for b in barang}.values())
    kunci, item = [n["key"] for n in unik], [n["item_id"] for n in unik]
    # Bentuknya sama dengan `ful.tautan_po_dari_pr` (PO dari PR pesanan khusus sudah membawanya sejak dibuat); di sini PR manual
    # ikut. Pelanggan eksklusif hanya bila SEMUA barang PO itu miliknya.
    pelanggan = {(b[0].get("customer_id", ""), b[0].get("customer_name", "")) for b in barang}
    satu = produk <= {b[1]["product_id"] for b in barang} and len(pelanggan) == 1
    cid, cnama = next(iter(pelanggan)) if satu else ("", "")
    tautan = {"special_order_id": od0["id"], "special_order_number": od0.get("number", ""), "special_order_ids": ids,
              "special_order_item_key": n0["key"], "special_order_item_id": n0["item_id"], "exclusive_customer_id": cid, "exclusive_customer_name": cnama,
              **({"special_order_item_keys": kunci, "special_order_item_ids": item} if len(kunci) > 1 else {})}
    po.update(tautan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": tautan})
    if harga_pemenang and not po.get("amendments"):   # PO yang keburu direvisi memakai harga revisinya
        for od, n, _it, _pr in barang:
            await ful._fix_po_price(po["id"], n, od)   # noqa: SLF001
    peringatan: List[str] = []
    for od, n, _it, pr in barang:
        if not jumlah_tercatat(pr, po["id"]):
            continue
        uji = await rv.latest_for(n["product_id"], supplier["id"])
        _, telat = await ful._po_eta(od, {**n, "supplier_id": supplier["id"],   # noqa: SLF001
                                          "contract_id": n["contract_id"] if supplier["id"] == n["supplier_id"] else ""})
        await ful._save(od["id"], n["key"], {"eta_warning": telat, "route": "purchase",   # noqa: SLF001
                                             **({} if n["state"].get("pr_id") else {"pr_id": pr["id"], "pr_number": pr.get("number", "")})})
        lain = {"supplier_id": supplier["id"], "supplier_name": supplier.get("name", ""), "winner_name": n["supplier_name"],
                "reason": alasan.strip(), "at": now_iso(), "by": actor.get("name", "")} if _bukan_pemenang(n, supplier["id"]) else None
        doc = await ful.catat_po_dari_pr(od, n, pr, po, actor, revalidation_ref=uji, **({"supplier_deviation": lain} if lain else {}))
        if lain:
            catatan = f"Item {n['line_no']}: {po['po_number']} memakai pemasok yang bukan pemenang sample. Alasan: {lain['reason']}"
            await db.special_orders.update_one({"id": od["id"], "status_history.note": {"$ne": catatan}}, {"$push": {"status_history": {
                "status": od.get("status"), "timestamp": now_iso(), "user": actor.get("email", ""), "note": catatan}}})
        sebutan = n["description"] or n["product_sku"]
        peringatan += [f"{sebutan}: {w}" for w in ful._warnings(   # noqa: SLF001 — kalimat yang sama dengan panel pemenuhan
            {**n, "supplier_name": supplier.get("name", ""), "revalidation": uji, "active_docs": [doc], "state": {"eta_warning": telat}})]
    await sesudah_po_berubah(ids, actor)
    return peringatan


async def sesudah_po_berubah(od_ids: Iterable[str], actor: Dict[str, Any]) -> None:
    """PO sebuah pesanan khusus lahir, berkurang, atau batal → biayanya mengikuti, dan barang yang ditunggu pesanan
    penjualannya terikat ke kedatangan yang berlaku (G5-C: dulu tetap "perkiraan" sampai pesanannya disimpan lagi)."""
    from services import alokasi_pesanan as ap
    for od_id in dict.fromkeys(od_ids):
        await samakan_biaya(od_id, actor)
        od = await db.special_orders.find_one({"id": od_id}, {"_id": 0, "linked_sales_order_id": 1}) or {}
        so = await db.sales_orders.find_one({"id": od["linked_sales_order_id"]}, {"_id": 0}) if od.get("linked_sales_order_id") else None
        if so:
            await ap.ikat_kedatangan(so)


# ─── Biaya beli ──────────────────────────────────────────────────────────────
async def _harga_beli(od_id: str, n: Dict[str, Any]) -> Tuple[Optional[float], List[Dict[str, Any]], bool]:
    """(harga neto per satuan dasar, PO-nya, sudah ada yang diterima). Beberapa PO → rata-rata tertimbang jumlah yang diterima
    dan tidak dikembalikan (belum ada yang diterima: jumlah yang masih berlaku). Hitungan harganya sama dengan nilai persediaan
    saat diterima."""
    from services.po_pricing import po_line_net_unit_price
    from services.pr_sourcing_service import jumlah_berlaku
    baris: List[Tuple[Dict[str, Any], float, float, float]] = []
    async for po in db.purchase_orders.find({**ful.milik_pesanan(od_id), "status": {"$nin": list(ful.PO_DEAD)}, "items.product_id": n["product_id"]}, {"_id": 0}):
        it = next(i for i in po["items"] if i.get("product_id") == n["product_id"])
        qty = float(it.get("quantity") or 0)
        per = float(it.get("quantity_base") or 0) / qty if qty and it.get("quantity_base") else 1.0
        harga = po_line_net_unit_price(po, product_id=n["product_id"]) / per
        berlaku = jumlah_berlaku(po, it)
        if berlaku and harga > 0:
            baris.append((po, harga, berlaku * per, max(float(it.get("received_qty") or 0) - float(it.get("returned_qty") or 0), 0.0) * per))
    diterima = any(b[3] > 0 for b in baris)
    bobot = [(b[1], b[3] if diterima else b[2]) for b in baris]
    total = sum(q for _h, q in bobot)
    return (round(sum(h * q for h, q in bobot) / total, 2) if total else None), [b[0] for b in baris], diterima


async def samakan_biaya(od_id: str, actor: Dict[str, Any]) -> None:
    """Barang yang dibeli: biaya, laba/rugi, harga pokok SKU, dan biaya di baris pesanan penjualan = harga beli PO-nya."""
    from services import od_biaya_service as biaya
    od = await db.special_orders.find_one({"id": od_id}, {"_id": 0}) or {}
    if not (od.get("pricing") or {}).get("locked"):
        return
    for n in await ful.needs(od):
        if n["effective_route"] != "purchase" or not n["product_id"]:
            continue
        harga, po, diterima = await _harga_beli(od_id, n)
        if harga:
            await biaya.pakai_harga_beli(od_id, n["key"], harga, [p["po_number"] for p in po], actor,
                                         diterima=[p["id"] for p in po] if diterima else [])
