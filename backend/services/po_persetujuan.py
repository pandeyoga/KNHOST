"""G1-H — kebutuhan persetujuan PO, dinilai dari isi PO yang AKHIRNYA dipakai: jenjang Aturan Persetujuan menurut nilainya, dan
penyimpangan harga terhadap daftar harga pemasok.

Satu penilai untuk PO dari PR, PO dari penawaran, dan revisi PO. Harga atau jumlah yang berubah sesudah dinilai membuat PO
bernilai besar lahir tanpa persetujuan; karena itu semua harga harus sudah final sebelum `nilai` dipanggil."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from services.config_service import build_approval_chain, get_effective_settings

MENUNGGU = "waiting_approval"
#: PP-07 — ikut berubah saat pemasok atau tanggal datangnya diganti. Potret PO yang mulai menunggu sebelum aturan ini tidak memuatnya:
#: yang tidak ada di potret berarti tidak pernah diubah, jadi dibiarkan (`po_penolakan._kembalikan`).
KOLOM_BAYAR = ("payment_term_code", "payment_term", "payment_due_date", "price_includes_ppn")
#: Semua yang ditimpa saat PO diubah. Selama perubahannya menunggu persetujuan, isi sebelumnya disimpan utuh di `isi_berlaku`
#: supaya menolak perubahan mengembalikan PO persis seperti yang disetujui.
KOLOM_ISI = ("supplier_id", "supplier_name", "supplier_contact", "supplier_npwp", "warehouse_id", "warehouse_name", "warehouse_city",
             "ship_to_site_id", "ship_to_site_name", "items", "total_amount", "items_discount_total", "order_discount_percent",
             "order_discount_amount", "discount_total", "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "is_pkp", "ppn_amount", "tax_snapshot",
             "grand_total", "tax_mode", "expected_delivery_date", "budget_date", "notes", "approval_required", "required_approval_role", "approval_status",
             "approval_chain", "approval_level_current", "approval_levels_total", "approval_amount", "approval_reason", "price_deviation",
             "perkiraan_selesai", "perkiraan_sebab", "perkiraan_alasan", "perkiraan_at", "call_off_note",
             *KOLOM_BAYAR, "over_need", "supplier_reason")   # G7-T3 — izin membeli lebih dan alasan pemasok perubahan yang ditolak ikut gugur


async def batas_penyimpangan(entity_id: str) -> float:
    """Kenaikan harga (persen) yang masih berlaku tanpa persetujuan. Isi 0 dibaca sebagai bawaannya, sesuai penjelasan pengaturannya."""
    from config_registry import default_of
    isi = (await get_effective_settings(entity_id)).get("purchasing") or {}
    return float(isi.get("price_deviation_approval_percent") or default_of("purchasing.price_deviation_approval_percent"))


async def _po_lain_hari_ini(entity_id: str, supplier_id: str, kecuali: str = "") -> float:
    """PP-14 (PG-836) — nilai PO lain ke pemasok ini yang dibuat hari ini, bila PT menghitung batasnya per pemasok per hari; selain itu 0."""
    from datetime import datetime, timedelta, timezone

    from db import db
    from services.book_date import tanggal_buku
    from services.uang_keluar import dihitung_per_hari
    if not supplier_id or not await dihitung_per_hari(entity_id):
        return 0.0
    sejak = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()   # `created_at` jam UTC, tanggal bukunya WIB
    return sum([float(p.get("total_amount") or 0) async for p in db.purchase_orders.find(
        {"entity_id": entity_id, "supplier_id": supplier_id, "id": {"$ne": kecuali}, "status": {"$nin": ["draft", "cancelled", "rejected"]},
         "created_at": {"$gte": sejak}}, {"_id": 0, "total_amount": 1, "created_at": 1}) if tanggal_buku(p.get("created_at")) == tanggal_buku()])


async def nilai(entity_id: str, total_amount: float, supplier_id: str, items: List[Dict[str, Any]], *,
                periksa_harga: bool = True, paksa: str = "", termasuk_ppn: Optional[bool] = None, jumlah_hari: bool = True, kecuali: str = "") -> Dict[str, Any]:
    """`{approval_chain, needs_approval, required_role, approval_reason, price_deviation}`. `periksa_harga=False`: harganya hasil
    penawaran yang dimenangkan, jadi tidak dibandingkan dengan daftar harga. `paksa` = sebab persetujuan yang berlaku berapa pun
    nilainya (mis. tarikan yang melewati sisa kontraknya). `termasuk_ppn` = dasar PPN harga di `items`."""
    from services.supplier_service import assess_price_deviation

    lain = await _po_lain_hari_ini(entity_id, supplier_id, kecuali) if jumlah_hari else 0.0
    appr = await build_approval_chain("purchase_order", total_amount, entity_id)
    alasan = "amount_threshold" if appr["requires_approval"] else ""
    if lain and not alasan:
        appr = await build_approval_chain("purchase_order", total_amount + lain, entity_id)
        alasan = "jumlah_hari" if appr["requires_approval"] else ""
    chain, perlu = appr["approval_chain"], appr["requires_approval"]
    batas = await batas_penyimpangan(entity_id)
    deviasi = await assess_price_deviation(supplier_id, items, batas, entity_id=entity_id, termasuk_ppn=termasuk_ppn) if supplier_id and periksa_harga else \
        {"flagged": False, "threshold_pct": batas, "max_deviation_pct": 0.0, "items": []}
    for sebab in (["price_deviation"] if deviasi["flagged"] else []) + ([paksa] if paksa else []):
        if not chain:
            chain = (await build_approval_chain("purchase_order", total_amount, entity_id, force_level1_role="manager"))["approval_chain"]
        perlu, alasan = True, "+".join(x for x in (alasan, sebab) if x)
    return {"approval_chain": chain, "needs_approval": perlu, "approval_reason": alasan, "price_deviation": deviasi,
            "required_role": (chain[0]["required_role"] if chain else "manager") if perlu else appr["required_role"]}


def potret(po: Dict[str, Any]) -> Dict[str, Any]:
    """Isi PO sebelum diubah, disimpan di riwayat amandemennya."""
    return {"version": int(po.get("version", 1) or 1), "supplier_id": po.get("supplier_id", ""), "supplier_name": po.get("supplier_name", ""),
            "warehouse_name": po.get("warehouse_name", ""), "expected_delivery_date": po.get("expected_delivery_date", ""), "notes": po.get("notes", ""),
            "items": [{"sku": it.get("sku"), "product_name": it.get("product_name"), "quantity": it.get("quantity"), "unit": it.get("unit"),
                       "price": it.get("price"), "discount_percent": it.get("discount_percent", 0), "received_qty": it.get("received_qty", 0)} for it in po.get("items") or []],
            **{k: po[k] for k in ("price_includes_ppn", "ppn_mode", "order_discount_percent") if k in po},
            "total_amount": po.get("total_amount", 0), "grand_total": po.get("grand_total", 0), "status_before": po.get("status")}


def yang_berlaku(po: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isi terakhir yang sudah disetujui, atau yang memang berlaku tanpa persetujuan. None = PO ini belum pernah berlaku. Selama PO
    menunggu persetujuan, isinya sekarang belum berlaku: yang berlaku adalah potret sebelum perubahan yang membuatnya menunggu."""
    return potret(po) if po.get("status") != MENUNGGU else potret_berlaku(po)


def potret_berlaku(po: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Potret terakhir di riwayat revisi yang bukan isi yang sedang menunggu persetujuan."""
    lama = next((p for p in ((a.get("snapshot_before") or {}) for a in reversed(po.get("amendments") or []))
                 if p.get("status_before") != MENUNGGU), {})
    return lama if lama.get("status_before") else None


#: Dicatat dari kenyataan (penerimaan, retur) atau penanda baris, jadi tidak ikut mundur bersama isi PO-nya.
KENYATAAN = ("received_qty", "received_rolls", "returned_qty", "replaced_qty", "line_id")


def po_berlaku(po: Dict[str, Any]) -> Dict[str, Any]:
    """PP-11 — PO dengan isi yang SAH: harga, diskon, PPN, dan isi satuannya yang terakhir disetujui, bersama jumlah diterima dan diretur
    sampai sekarang. Dipakai menilai barang masuk, tagihan, dan retur; perubahan yang masih menunggu persetujuan belum berlaku. PO yang
    belum pernah berlaku (persetujuan pertamanya) dibaca apa adanya."""
    if not po or po.get("status") != MENUNGGU or po.get("isi_sah"):
        return po
    kini = {i.get("product_id"): i for i in po.get("items") or []}
    isi = po.get("isi_berlaku")
    if not isi:   # perubahan dari sebelum isinya disimpan utuh: harga dan diskonnya dari potret ringkas di riwayat revisinya
        lama = potret_berlaku(po)
        if not lama:
            return po
        per_sku = {i.get("sku"): i for i in po.get("items") or []}
        isi = {**{k: lama[k] for k in ("supplier_id", "supplier_name", "price_includes_ppn", "ppn_mode", "order_discount_percent") if k in lama},
               "items": [{**{k: v for k, v in per_sku[b["sku"]].items() if k != "line_total"}, **{k: b[k] for k in ("quantity", "unit", "price", "discount_percent")
                                                                                                  if b.get(k) is not None}}
                         for b in lama.get("items") or [] if b.get("sku") in per_sku]}
    items = [{**{k: v for k, v in i.items() if k not in KENYATAAN or k == "line_id"},
              **{k: kini[i["product_id"]][k] for k in KENYATAAN if k in kini.get(i.get("product_id"), {})}} for i in isi.get("items") or []]
    ada = {i.get("product_id") for i in items}
    # Barang yang hanya ada di perubahannya tetapi telanjur datang tetap terbaca, sama dengan sesudah perubahannya ditolak.
    items += [i for p, i in kini.items() if p not in ada and float(i.get("received_qty") or 0) > 0]
    return {**{k: v for k, v in po.items() if k != "isi_berlaku"}, **{k: v for k, v in isi.items() if k != "items"}, "items": items, "isi_sah": True}


def harga_berganti_sesudah_datang(po: Dict[str, Any]) -> str:
    """PP-11 — perubahan yang menunggu mengganti harga bersih barang yang SUDAH DITERIMA → sebabnya, atau "". Barang yang sudah masuk gudang
    terkunci harganya (`po_amendment_service._assert_received_line_locked`); menyetujui perubahannya membuat nilai barang dan tagihannya
    berbeda, karena barangnya sudah dinilai dengan harga yang berlaku."""
    from core_utils import rupiah
    from services.po_pricing import po_line_net_unit_price
    if po.get("status") != MENUNGGU:
        return ""
    sah, ajuan = po_berlaku(po), {**po, "status": ""}
    if sah is po:
        return ""
    ada = {i.get("product_id") for i in ((po.get("isi_berlaku") or {}).get("items") or sah["items"])}
    out = []
    for i in ajuan.get("items") or []:
        pid, qty = i.get("product_id"), float(i.get("received_qty") or 0)
        lama, baru = po_line_net_unit_price(sah, product_id=pid), po_line_net_unit_price(ajuan, product_id=pid)
        if qty > 0 and pid in ada and abs(lama - baru) > 0.005:
            out.append(f"{i.get('product_name') or i.get('sku')} sudah diterima {qty:g} {i.get('unit') or ''}".strip()
                       + f" dan dinilai {rupiah(lama)}, perubahan ini meminta {rupiah(baru)}")
    if not out:
        return ""
    return ("; ".join(out) + ". Harga barang yang sudah masuk gudang tidak bisa diganti lagi. Tolak perubahan ini supaya PO kembali ke harga lamanya; "
            "sisa barang dengan harga baru dipesan lewat PO baru. Bila pemasok tetap menagih harga baru untuk yang sudah datang, selisihnya disetujui di tagihannya.")


def salinan_berlaku(po: Dict[str, Any], menunggu: bool) -> Dict[str, Any]:
    """Isian `isi_berlaku` untuk tulisan perubahan PO: disalin saat perubahannya mulai menunggu, tetap selama masih menunggu, dan
    dihapus begitu isinya berlaku. Catatan penolakan perubahan sebelumnya selesai di sini."""
    if not menunggu:
        return {"$unset": {"isi_berlaku": "", "perubahan_ditolak": ""}}
    return {"$unset": {"perubahan_ditolak": ""}, **({"isi_berlaku": {k: po[k] for k in KOLOM_ISI if k in po}} if po.get("status") != MENUNGGU else {})}


def jumlah_berlaku(po: Dict[str, Any]) -> Dict[str, float]:
    """SKU → jumlah di isi yang berlaku."""
    return {i.get("sku"): float(i.get("quantity") or 0) for i in (yang_berlaku(po) or po).get("items") or []}


def _isi(dok: Dict[str, Any]) -> tuple:
    """Yang disetujui orang: barang, jumlah, satuan, harga, dan nilainya. Tanggal, gudang, dan catatan tidak termasuk."""
    return (sorted((str(i.get("sku") or ""), round(float(i.get("quantity") or 0), 3), str(i.get("unit") or "").strip().lower(),
                    round(float(i.get("price") or 0), 2)) for i in dok.get("items") or []),
            round(float(dok.get("total_amount") or 0), 2), round(float(dok.get("grand_total") or 0), 2))


def _dikembalikan(baru: Dict[str, Any], berlaku: Optional[Dict[str, Any]]) -> bool:
    if not berlaku:
        return False
    pemasok = "supplier_id" if "supplier_id" in berlaku else "supplier_name"   # potret lama hanya menyimpan namanya
    return (baru.get(pemasok) or "") == (berlaku.get(pemasok) or "") and _isi(baru) == _isi(berlaku)


async def nilai_perubahan(po: Dict[str, Any], baru: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """`nilai` untuk PO yang diubah menjadi `baru` {supplier_id, supplier_name, items, total_amount, grand_total, price_includes_ppn}.

    * Baris yang barangnya sudah diterima lalu jumlahnya diturunkan ke yang diterima selalu butuh persetujuan, berapa pun nilainya
      (G3 V3-PO-02), dibandingkan dengan isi yang berlaku.
    * Call-off yang dinaikkan melewati sisa kontraknya selalu butuh persetujuan (`lebih_kontrak` = uraiannya).
    * PO yang masih menunggu persetujuan tetap menunggu apa pun perubahan susulannya, kecuali isinya dikembalikan ke yang berlaku.
      Dulu pembandingnya versi terakhir, jadi mengubah catatan saja menghapus persetujuan yang belum diberikan."""
    from services.book_date import tanggal_buku
    naik_hari_ini = float(baru["total_amount"] or 0) > float(po.get("total_amount") or 0) + 0.005 and tanggal_buku(po.get("created_at")) == tanggal_buku()
    appr = await nilai(entity_id, baru["total_amount"], baru["supplier_id"], baru["items"], termasuk_ppn=baru.get("price_includes_ppn"),
                       jumlah_hari=naik_hari_ini, kecuali=po.get("id") or "")
    alasan = [x for x in appr["approval_reason"].split("+") if x]
    dulu = jumlah_berlaku(po)
    for i in baru["items"]:
        terima, jumlah = float(i.get("received_qty") or 0), float(i.get("quantity") or 0)
        if terima > 0 and abs(jumlah - terima) <= 0.001 and abs(jumlah - dulu.get(i.get("sku"), 0)) > 0.001:
            alasan.append("qty_to_received")
    # Kenaikan melewati sisa kontrak wajib disetujui, sama dengan tarikan baru yang berlebih; juga untuk PO biasa yang memakai kontraknya.
    from services.blanket_po_service import lebih_dari_kontrak
    lebih: List[str] = await lebih_dari_kontrak(po, baru, dulu, float((yang_berlaku(po) or po).get("total_amount") or 0))
    alasan += ["blanket_overcall"] if lebih else []
    tertunda = po.get("status") == MENUNGGU and not _dikembalikan(baru, yang_berlaku(po))
    if tertunda:
        alasan += str(po.get("approval_reason") or "").split("+")
    alasan = list(dict.fromkeys(x for x in alasan if x))
    if (alasan or tertunda) and not appr["needs_approval"]:
        paksa = await build_approval_chain("purchase_order", baru["total_amount"], entity_id, force_level1_role="manager")
        appr.update(needs_approval=True, approval_chain=paksa["approval_chain"], required_role=paksa["required_role"] or "manager")
    return {**appr, "approval_reason": "+".join(alasan), "lebih_kontrak": lebih}


def kolom(appr: Dict[str, Any], total_amount: float) -> Dict[str, Any]:
    """Isian persetujuan PO yang baru lahir."""
    perlu, chain = appr["needs_approval"], appr["approval_chain"]
    return {"status": "waiting_approval" if perlu else "pending", "approval_required": perlu, "required_approval_role": appr["required_role"],
            "approval_status": "pending" if perlu else "not_required", "approval_chain": chain,
            "approval_level_current": chain[0]["level"] if perlu and chain else 0, "approval_levels_total": len(chain),
            "approval_amount": total_amount, "approval_reason": appr["approval_reason"], "price_deviation": appr["price_deviation"]}
