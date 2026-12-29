"""Phase 7.2 — PO Amendment / Version History (logic extracted from router).

Diekstrak dari `routers/purchase_orders.py` untuk menjaga batas ukuran file router
(≤800 baris) dan memisahkan domain logic amandemen.

Keputusan owner:
  - 1.c : boleh ubah item/supplier/gudang/tanggal/catatan.
  - 2.a : SELALU re-approval dari awal (rantai approval dibangun ulang dari nilai baru).
  - 3.b : boleh saat partial receiving — qty tak boleh < qty diterima; item ber-penerimaan
          tak bisa dihapus; gudang tak bisa diganti bila sudah ada penerimaan.
  - 4.a : simpan snapshot penuh sebelum amend + diff tiap versi (version increment).
  - 5.a : alasan WAJIB + audit.

Catatan integrasi (dipertahankan agar tidak regress):
  - Inbound task creation & notifikasi dilakukan oleh ROUTER (hindari circular import
    dengan `_create_inbound_tasks_for_po`). Service mengembalikan `needs_approval` + PO
    terbaru, lalu router memutuskan buat task / kirim notifikasi.
  - Vendor Bill tetap SSOT AP — amandemen TIDAK menyentuh pembayaran/hutang.
"""
from typing import Any, Dict, List

from fastapi import HTTPException

from db import db
from services import line_scope, pintu_status, simpan_usang
from core_utils import now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry
from services import doc_refs_service as _refs   # INV-REF-04 — sapu tautan sebelum hapus
from services import po_persetujuan   # G1-H — penilai yang sama dengan PO baru
from services.config_service import compute_order_pricing
from services.grir_service import po_status_label
from services.supplier_service import pajak_pemasok, payment_due_date, ppn_mode_of   # PB-01 — harga termasuk/belum termasuk PPN

AMENDABLE_STATUSES = {"waiting_approval", "pending", "receiving", "partial"}


def diff_po_items(old_items: List[Dict[str, Any]], new_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Hitung perubahan item PO (tambah/hapus/ubah qty/harga/satuan)."""
    changes: List[Dict[str, Any]] = []
    old_by = {it["product_id"]: it for it in old_items}
    new_by = {it["product_id"]: it for it in new_items}
    for pid, nit in new_by.items():
        nm = nit.get("product_name") or nit.get("sku") or pid
        oit = old_by.get(pid)
        if not oit:
            changes.append({"field": "item_add", "label": f"Tambah item {nm}",
                            "from": "-", "to": f"{float(nit.get('quantity') or 0):g} {nit.get('unit', '')}", "price": nit.get("price", 0)})
            continue
        if abs(float(oit.get("quantity", 0) or 0) - float(nit.get("quantity", 0) or 0)) > 0.001:
            changes.append({"field": "item_qty", "label": f"Qty {nm}", "from": oit.get("quantity"), "to": nit.get("quantity")})
        if abs(float(oit.get("price", 0) or 0) - float(nit.get("price", 0) or 0)) > 0.001:
            changes.append({"field": "item_price", "label": f"Harga {nm}", "from": oit.get("price"), "to": nit.get("price")})
        if abs(float(oit.get("discount_percent") or 0) - float(nit.get("discount_percent") or 0)) > 0.001:
            changes.append({"field": "item_discount", "label": f"Diskon {nm}", "from": f"{float(oit.get('discount_percent') or 0):g}%", "to": f"{float(nit.get('discount_percent') or 0):g}%"})
        if (oit.get("unit") or "") != (nit.get("unit") or ""):
            changes.append({"field": "item_unit", "label": f"Satuan {nm}", "from": oit.get("unit"), "to": nit.get("unit")})
    for pid, oit in old_by.items():
        if pid not in new_by:
            nm = oit.get("product_name") or oit.get("sku") or pid
            changes.append({"field": "item_remove", "label": f"Hapus item {nm}",
                            "from": f"{oit.get('quantity')} {oit.get('unit', '')}", "to": "-"})
    return changes


async def _resolve_supplier(po: Dict[str, Any], payload) -> Dict[str, Any]:
    """Resolve supplier baru (FK master / manual) — default = nilai PO lama."""
    sup = {
        "supplier_id": po.get("supplier_id", ""), "supplier_name": po.get("supplier_name", ""),
        "supplier_contact": po.get("supplier_contact", ""), "supplier_npwp": po.get("supplier_npwp", ""),
    }
    ganti_id = bool(payload.supplier_id) and payload.supplier_id != po.get("supplier_id")
    ganti_nama = not payload.supplier_id and payload.supplier_name is not None and payload.supplier_name.strip() != (po.get("supplier_name") or "")
    if ganti_id or ganti_nama:   # PP-07 — pemasok pengganti melewati pemeriksaan yang sama dengan PO baru (aktif, bukan PT grup, wajib dari daftar)
        from services.po_susun import pemasok_sah
        baru = await pemasok_sah(payload.supplier_id or "", "" if payload.supplier_id else payload.supplier_name, entity_id=po.get("entity_id") or DEFAULT_ENTITY_ID)
        sup.update(supplier_id=baru["id"], supplier_name=baru["name"], supplier_npwp=baru["npwp"], supplier_contact=baru["contact"])
    if payload.supplier_contact is not None:
        sup["supplier_contact"] = payload.supplier_contact
    return sup


async def _resolve_warehouse(po: Dict[str, Any], payload, has_receipt: bool) -> Dict[str, Any]:
    """Resolve gudang baru. Dilarang ganti gudang bila sudah ada penerimaan (3.b)."""
    wh = {"id": po.get("warehouse_id"), "name": po.get("warehouse_name", ""), "city": po.get("warehouse_city", ""),
          "site_id": po.get("ship_to_site_id", ""), "site_name": po.get("ship_to_site_name", "")}
    want_site = (getattr(payload, "ship_to_site_id", None) or "").strip()
    want_wh = (payload.warehouse_id or "").strip()
    if (want_site and want_site != po.get("ship_to_site_id")) or (want_wh and want_wh != po.get("warehouse_id")):
        if has_receipt:
            raise HTTPException(status_code=400, detail="Tidak bisa ganti lokasi/gudang: sudah ada barang diterima.")
        # UAT 24 Okt (P9) — sama dengan pembuatan PO: lokasi → gudang penerimaan aktif yang boleh dipakai PT.
        from services import site_receiving_service as srs
        dest = await srs.resolve_destination(po.get("entity_id"), want_site, want_wh)
        whx = dest["warehouse"]
        wh = {"id": whx["id"], "name": whx.get("name", ""), "city": whx.get("city", ""),
              "site_id": dest["site_id"], "site_name": dest["site_name"]}
    return wh


def _assert_received_line_locked(sku: str, item_in, old_items, rq: float, qty_berlaku: float = 0) -> None:
    """T5 — baris yang barangnya sudah diterima TERKUNCI: qty/satuan/harga/diskon tak boleh berubah. G1-H — `qty_berlaku`:
    penutupan sisa yang belum disetujui boleh dibatalkan, jumlahnya kembali ke yang berlaku."""
    old = next((it for it in old_items if it["product_id"] == item_in.product_id), None)
    if not old:
        return
    changed = []
    new_q, old_q = float(item_in.quantity or 0), float(old.get("quantity") or 0)
    # G3 V3-PO-02 (keputusan user) — qty boleh diamandemen TEPAT ke qty diterima (tutup selisih
    # lewat re-approval); harga/satuan/diskon tetap terkunci.
    if abs(new_q - old_q) > 0.001 and abs(new_q - rq) > 0.001 and abs(new_q - qty_berlaku) > 0.001:
        changed.append(f"qty {old_q:g}→{new_q:g}")
    old_unit = str(old.get("unit") or "").strip().lower()
    new_unit = str(item_in.unit or old.get("unit") or "").strip().lower()
    if new_unit != old_unit:
        changed.append(f"satuan {old.get('unit')}→{item_in.unit}")
    new_price = float(item_in.price or 0)
    if new_price > 0 and abs(new_price - float(old.get("price") or 0)) > 0.001:
        changed.append(f"harga {float(old.get('price') or 0):,.0f}→{new_price:,.0f}".replace(",", "."))
    if abs(float(item_in.discount_percent or 0) - float(old.get("discount_percent") or 0)) > 0.001:
        changed.append(f"diskon {float(old.get('discount_percent') or 0):g}%→{float(item_in.discount_percent or 0):g}%")
    if changed:
        raise HTTPException(status_code=400, detail=(
            f"Baris {sku} sudah diterima {rq:g} — terkunci dari revisi ({', '.join(changed)}). "
            "Barang yang sudah masuk gudang tidak bisa diubah qty/satuan/harga/diskonnya; "
            "buat PO baru untuk tambahan, atau retur beli bila ada selisih."))


def diketik_orang(it: Dict[str, Any]) -> bool:
    """Harga baris ini diketik orang (atau baris lama yang asalnya tidak tercatat), bukan diambil dari catatan pemasoknya."""
    return (it.get("price_source") or "manual") in ("manual", "manual_override")


async def _build_items(payload, old_items, received_map, pemasok: Dict[str, Any], old_supplier_id: str = "",
                       entity_id: str = "", qty_berlaku: Dict[str, float] | None = None, kecuali_po: str = "",
                       termasuk_ppn: bool | None = None, asal_ppn: bool | None = None) -> List[Dict[str, Any]]:
    """Bangun daftar item baru + guard partial receiving (3.b). PP-07 — barang tambahan, dan semua barang bila pemasoknya diganti, disusun
    penyusun yang sama dengan PO baru (`po_susun.susun`): harganya dari kontrak atau harga pemasok, bukan harga jual, dan dihitung ke dasar
    PPN PO ini (`termasuk_ppn`). Harga yang tetap dari PO-nya membawa dasar PPN lamanya (`_ikut`, `asal_ppn`)."""
    ganti_pemasok = pemasok["id"] != old_supplier_id
    if payload.items is None and not ganti_pemasok:
        return [{**it, "_ikut": {"termasuk_ppn": asal_ppn}} for it in old_items]
    from services import harga_beli, po_susun, rnd_gate
    from services import uom_rules_service as uomr
    from services.po_line_guard import duplicate_line_message
    from services.special_order_beli import bebas_rilis

    if payload.items is None:   # hanya pemasoknya yang diganti: harga dan diskon milik pemasok lama dicari ulang, yang diketik orang tetap
        from schemas import POItemAmend
        kolom = ("product_id", "quantity", "unit", "expected_grade", "qty_rolls", "unit_factor", "unit_factor_to", "inspection_requested")
        kiriman = [POItemAmend(**{k: it.get(k) for k in (*kolom, *(("price", "discount_percent") if diketik_orang(it) or received_map.get(it["product_id"], 0) > 0 else ()))
                                   if it.get(k) is not None}) for it in old_items]
    else:
        kiriman = payload.items
    if _dup_msg := duplicate_line_message([it.product_id for it in kiriman]):  # KN-B15 jalur amandemen
        raise HTTPException(status_code=400, detail=_dup_msg)
    _pids = list({it.product_id for it in kiriman})   # KN-E46 — dulu to_list(1000): katalog besar → 404
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": _pids}}, {"_id": 0}).to_list(len(_pids) + 1)}
    old_by = {it["product_id"]: it for it in old_items}
    engine = await uomr.load_engine(entity_id or "")   # KF-T3 — toleransi PT dokumennya
    # Tidak boleh hapus item yang sudah diterima.
    for pid, rq in received_map.items():
        if rq > 0 and pid not in _pids:
            nm = next((it.get("product_name") or it.get("sku") for it in old_items if it["product_id"] == pid), pid)
            raise HTTPException(status_code=400, detail=f"Item '{nm}' sudah diterima {rq:g}, tidak bisa dihapus.")
    tambahan = [it.model_dump() for it in kiriman if it.product_id not in old_by]
    if tambahan:   # KN-E46 — barang baru tunduk aturan barang PO baru, termasuk jalurnya (dulu barang khusus makloon lolos di sini)
        await po_susun.periksa_barang(tambahan, pemasok=pemasok, entity_id=entity_id, sebutan="Amandemen PO", alasan_jalur=payload.route_reason or payload.reason or "")
    raw_items: List[Dict[str, Any]] = []
    for item_in in kiriman:
        product = products.get(item_in.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Produk {item_in.product_id} tidak ditemukan")
        rq, lama = received_map.get(item_in.product_id, 0), old_by.get(item_in.product_id)
        if float(item_in.quantity) < rq - 0.001:
            raise HTTPException(status_code=400, detail=(
                f"Qty {product['sku']} ({item_in.quantity:g}) tak boleh < qty diterima ({rq:g})."))
        if float(item_in.quantity or 0) <= 0:
            raise HTTPException(status_code=400, detail=f"Jumlah {product['sku']} harus lebih dari 0. Untuk membatalkan barangnya, hapus barisnya.")
        if rq > 0:
            _assert_received_line_locked(product["sku"], item_in, old_items, rq, (qty_berlaku or {}).get(product["sku"], 0))
        if lama and float(item_in.quantity) > float(lama.get("quantity") or 0) + 0.001 and not await bebas_rilis([product]):   # barang yang dihentikan tidak ditambah
            await rnd_gate.assert_orderable([product], entity_id=entity_id, where="Amandemen PO")
        if not lama or (ganti_pemasok and rq <= 0):
            isian = {**item_in.model_dump(), "expected_grade": item_in.expected_grade or (lama or {}).get("expected_grade") or "",
                     "unit": item_in.unit or (lama or {}).get("unit") or "", **{k: lama[k] for k in ("qty_rolls", "unit_factor", "unit_factor_to") if lama and lama.get(k)
                                                                               and k not in item_in.model_fields_set}}
            if "price" not in item_in.model_fields_set:
                isian["price"] = 0
            if "discount_percent" not in item_in.model_fields_set:
                isian["discount_percent"] = None
            row = await po_susun.susun(isian, product, pemasok=pemasok, entity_id=entity_id, engine=engine, grade_boleh_turun=True, kecuali_po=kecuali_po,
                                       termasuk_ppn=termasuk_ppn)
            if lama and row["_ikut"]["termasuk_ppn"] is None and not _harga_baru(item_in, lama):   # ketikan orang di PO lamanya, bukan di revisi ini
                row["_ikut"]["termasuk_ppn"] = asal_ppn
        else:
            row = await _baris_lama(item_in, product, dict(lama), rq, engine, harga_beli, uomr)
            row["_ikut"] = {"termasuk_ppn": None if rq <= 0 and _harga_baru(item_in, lama) else asal_ppn}
        raw_items.append({**row, "received_qty": rq, "inspection_requested": bool(item_in.inspection_requested or (lama or {}).get("inspection_requested"))})   # FIX-6
    return raw_items


def _harga_baru(item_in, lama: Dict[str, Any]) -> bool:
    """Harga baris ini diketik di revisi ini (`price_typed`, atau angkanya beda dari PO-nya), bukan harga PO yang ikut terkirim."""
    harga = float(item_in.price or 0) if "price" in item_in.model_fields_set else 0.0
    return harga > 0 and (bool(item_in.price_typed) or abs(harga - float(lama.get("price") or 0)) > 0.005)


async def _baris_lama(item_in, product: Dict[str, Any], lama: Dict[str, Any], rq: float, engine: Dict[str, Any], harga_beli, uomr) -> Dict[str, Any]:
    """Baris yang sudah ada di PO: harga dan diskon yang tidak dikirim (tidak tampil bagi perevisinya, P1-C) atau kosong tetap seperti di PO,
    dihitung ke satuan barunya bila satuannya diganti. Cap pemasok, kontrak, dan gradenya (KN-E46) tetap."""
    satuan = item_in.unit or lama.get("unit") or product.get("base_unit", "meter")
    try:   # U1 — jejak satuannya ikut jumlah baru; satuan tanpa aturan ditolak seperti PO baru, tidak dihitung satu banding satu
        jumlah = await uomr.isian_dasar(product, item_in.quantity, satuan, lama=lama, engine=engine, context="purchase_order",
                                        line=item_in if item_in.unit_factor else None)
        lama_harga = float(lama.get("price") or 0)
        harga = float(item_in.price or 0) if "price" in item_in.model_fields_set and rq <= 0 else 0.0
        diketik = harga > 0 and abs(harga - lama_harga) > 0.005
        harga = harga or await harga_beli.ke_satuan(product, lama_harga, lama.get("unit") or satuan, satuan, engine=engine)
    except uomr.UomRuleError as exc:
        raise HTTPException(status_code=400, detail=f"Barang {product.get('sku', '')}: {exc}") from exc
    row = {**lama, "sku": product["sku"], "product_name": product["name"], "quantity": item_in.quantity, "unit": satuan,
           "base_unit": product.get("base_unit", "meter"), **jumlah, "price": harga,
           "discount_percent": float((lama.get("discount_percent") if "discount_percent" not in item_in.model_fields_set else item_in.discount_percent) or 0)}
    if diketik:
        row.update(price_source="manual", sourcing_explain=[*(lama.get("sourcing_explain") or []), harga_beli.langkah("Harga diubah lewat revisi", lama_harga, lama.get("unit") or satuan, harga, satuan)])
    if lama.get("blanket_id") and lama.get("blanket_qty") is not None and float(lama.get("quantity_base") or 0) > 0:
        kali = float(jumlah["quantity_base"]) / float(lama["quantity_base"])
        row["blanket_qty"] = round(float(lama["blanket_qty"]) * kali, 3)
        if diketik:   # harganya bukan lagi harga kontraknya: nilainya menurut harga di PO
            row.pop("blanket_value", None)
        elif lama.get("blanket_value") is not None:
            row["blanket_value"] = round(float(lama["blanket_value"]) * kali, 2)
    return row


def _lebih_permintaan(row: Dict[str, Any], lama: Dict[str, Any] | None, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Kelebihan dari permintaannya (`over_request`) dihitung ulang dari jumlah barunya, dalam satuan barunya. Turun sampai jatah permintaannya =
    hilang; naik melewatinya = tercatat dengan alasan revisinya."""
    dulu = (lama or {}).get("over_request") or {}
    if not lama or not (lama.get("pr_allocations") or dulu):
        return row
    jumlah, qty = float(lama.get("quantity") or 0), float(row.get("quantity") or 0)
    jatah = sum(float(a.get("qty") or 0) for a in lama.get("pr_allocations") or []) or jumlah - float(dulu.get("qty") or 0)
    if row.get("unit") != lama.get("unit") and jumlah > 0 and float(lama.get("quantity_base") or 0) > 0 and qty > 0:   # satuan lama → satuan baru
        jatah *= (qty / float(row["quantity_base"])) / (jumlah / float(lama["quantity_base"]))
    lebih = round(qty - jatah, 3)
    row = {k: v for k, v in row.items() if k != "over_request"}
    if lebih > 0.001:
        row["over_request"] = {**(dulu or {"reason": alasan, "by": actor.get("name", ""), "at": now_iso()}), "qty": lebih, "unit": row.get("unit") or ""}
    return row


_LABEL = {"tax_mode": "PPN", "payment_term": "Termin bayar", "price_includes_ppn": "Harga termasuk PPN", "supplier": "Pemasok", "warehouse": "Lokasi kirim", "expected_delivery_date": "Perkiraan datang", "notes": "Catatan"}


def _tolak_layar_usang(po: Dict[str, Any], expected: int | None) -> None:
    """P1-C (D1) — PO sudah direvisi sejak layarnya dibuka → 409 menyebut isian, pengubah, dan jamnya. Nilainya tidak disebut: layar
    memuat PO terbaru lewat rute yang menyamarkan harga."""
    versi = int(po.get("version", 1) or 1)
    if expected is None or int(expected) == versi:
        return
    isian = [{"field": c["field"], "label": _LABEL.get(c["field"]) or str(c.get("label") or "Isi PO").replace("Qty ", "Jumlah ", 1),
              **simpan_usang.siapa(a.get("amended_by_id"), a.get("amended_by"), a.get("amended_at"))}
             for a in po.get("amendments") or [] if int(a.get("version") or 0) > int(expected)
             for c in a.get("changes") or [] if c.get("field") not in ("total", "grand_total")]
    raise simpan_usang.galat_usang(isian or [{"field": "version", "label": "Isi PO", "oleh": "orang lain", "pada": ""}], {"version": versi})


def _tolak_tanpa_penanda(po: Dict[str, Any], payload, items: List[Dict[str, Any]]) -> None:
    """Layar lama tidak mengirim versi: sesudah PO pernah direvisi, harga dan potongannya tidak boleh diubah dari sana."""
    if payload.expected_version is not None or int(po.get("version", 1) or 1) == 1:
        return
    lama = {i["product_id"]: i for i in po.get("items") or []}
    kurang = [f"{nama} {i.get('sku')}" for i in items if i["product_id"] in lama for k, nama in (("price", "Harga"), ("discount_percent", "Diskon"))
              if not simpan_usang.sama(lama[i["product_id"]].get(k), i.get(k))]
    if payload.order_discount_percent is not None and not simpan_usang.sama(po.get("order_discount_percent"), payload.order_discount_percent):
        kurang.append("Diskon pesanan")
    if kurang:
        raise simpan_usang.galat_penanda(kurang)


async def amend_po(po_id: str, payload, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Amandemen PO + version history + re-approval penuh.

    Mengembalikan ``{"po": <PO terbaru>, "needs_approval": bool}``.
    Router bertanggung jawab membuat inbound task / mengirim notifikasi berdasar flag.
    """
    reason = (payload.reason or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Alasan amandemen wajib diisi.")
    from services import special_order_perkiraan as _kira
    try:
        sebab_mundur = _kira.kode_sebab("po", payload.sebab_mundur)
    except _kira.PerkiraanError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    po = safe_doc(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}))
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order tidak ditemukan")
    if po.get("status") not in AMENDABLE_STATUSES:
        raise HTTPException(status_code=400, detail=f"{po.get('po_number')} {po_status_label(po.get('status'))}, jadi isinya tidak bisa diubah.")

    _tolak_layar_usang(po, payload.expected_version)

    entity_id = po.get("entity_id") or DEFAULT_ENTITY_ID
    old_items = po.get("items", [])
    received_map = {it["product_id"]: float(it.get("received_qty", 0) or 0) for it in old_items}
    has_receipt = any(v > 0 for v in received_map.values())

    sup = await _resolve_supplier(po, payload)
    wh = await _resolve_warehouse(po, payload, has_receipt)
    from services import po_susun
    produk = [it.product_id for it in payload.items or []] or [it.get("product_id") for it in old_items]
    async with po_susun.kunci_kontrak(sup["supplier_id"], produk, entity_id, actor.get("name", ""), dan=po_susun.kontrak_dipakai(po)):   # PP-07 — sisa kontraknya
        return await _terapkan(po, payload, actor, reason, sebab_mundur, sup, wh, old_items, received_map, has_receipt, entity_id)


async def _terapkan(po: Dict[str, Any], payload, actor: Dict[str, Any], reason: str, sebab_mundur: str, sup: Dict[str, Any], wh: Dict[str, Any],
                    old_items: List[Dict[str, Any]], received_map: Dict[str, float], has_receipt: bool, entity_id: str) -> Dict[str, Any]:
    from services import budget_service, harga_beli, po_susun
    from services.book_date import tanggal_buku
    # PP-07 — satu PO satu dasar PPN: yang dipilih sekarang, atau milik PO-nya (PO lama tanpa tanda dibaca dari hitungan pajaknya).
    if await db.wms_tasks.find_one({"po_id": po["id"], "saga_lock.action": "inbound_complete"}, {"_id": 0, "id": 1}):
        raise HTTPException(status_code=409, detail="Barang PO ini sedang diselesaikan penerimaannya di gudang. Muat ulang sebentar lagi, lalu ulangi revisinya.")
    ganti_pemasok = sup["supplier_id"] != (po.get("supplier_id") or "") or sup["supplier_name"] != (po.get("supplier_name") or "")
    pajak_lama = (po.get("tax_mode") or "").strip().lower()
    tax_mode = pajak_lama if payload.tax_mode is None else payload.tax_mode.strip().lower()
    if ganti_pemasok and payload.tax_mode is None and not has_receipt:   # pilihan "Tanpa PPN" milik pemasok lama tidak menempel
        tax_mode = (await pajak_pemasok(sup["supplier_id"], entity_id, kecuali_po=po["id"]))["tax_mode"]
    if ganti_pemasok and (po.get("supplier_id") or sup["supplier_name"] != (po.get("supplier_name") or "")):   # menautkan nama lama ke data pemasoknya boleh
        if terkunci := await alasan_pemasok_terkunci(po):
            raise HTTPException(status_code=400, detail=terkunci)
    if has_receipt and tax_mode != pajak_lama:
        raise HTTPException(status_code=400, detail="Sebagian barangnya sudah diterima dan dinilai menurut PPN PO ini, jadi pilihan PPN-nya tidak bisa diubah lagi.")
    asal_ppn = harga_beli.dasar_ppn(po)
    asal_ppn = (await harga_beli.aturan(entity_id))["termasuk_ppn"] if asal_ppn is None else asal_ppn
    termasuk_ppn = False if harga_beli.tanpa_ppn(tax_mode) else asal_ppn if payload.price_includes_ppn is None else payload.price_includes_ppn
    if has_receipt and termasuk_ppn != asal_ppn:
        raise HTTPException(status_code=400, detail="Sebagian barangnya sudah diterima dengan harga " + ("sudah" if asal_ppn else "belum")
                            + " termasuk PPN, jadi pilihan PPN PO ini tidak bisa diubah lagi.")
    order_disc = float(po.get("order_discount_percent") or 0) if payload.order_discount_percent is None else float(payload.order_discount_percent)
    if has_receipt and abs(order_disc - float(po.get("order_discount_percent") or 0)) > 0.001:   # PP-12 — sama dengan harga dan diskon barisnya
        raise HTTPException(status_code=400, detail=f"Sebagian barangnya sudah diterima dan dinilai dengan diskon pesanan {float(po.get('order_discount_percent') or 0):g}%, "
                            "jadi diskon pesanan PO ini tidak bisa diubah lagi. Pesan tambahannya dengan PO baru bila diskonnya berbeda.")
    po_id = po["id"]
    tersusun = await _build_items(payload, old_items, received_map, {"id": sup["supplier_id"], "name": sup["supplier_name"]},
                                  old_supplier_id=po.get("supplier_id", ""), entity_id=entity_id,
                                  qty_berlaku=po_persetujuan.jumlah_berlaku(po), kecuali_po=po_id, termasuk_ppn=termasuk_ppn, asal_ppn=asal_ppn)
    _tolak_tanpa_penanda(po, payload, tersusun)
    disamakan = await _lepas_ppn(po, tersusun, entity_id) if harga_beli.tanpa_ppn(tax_mode) else []
    asli = {it.get("product_id"): it for it in old_items}
    raw_items = [_lebih_permintaan({k: v for k, v in it.items() if k != "_ikut"}, asli.get(it["product_id"]), reason, actor) for it in tersusun]

    # Recompute pricing (invariant-safe: total_amount tetap GROSS).
    # TX-T1 — hitung ulang DARI potret pajak PO (aturan saat PO dibuat). Pilihan pajak PO diganti (mis. tanpa PPN →
    # dengan PPN) → potret lama tidak berlaku; dihitung dengan aturan PT hari ini.
    from services.tax_config_service import potret_dokumen
    _snap = potret_dokumen(po) if tax_mode == pajak_lama else None
    pricing = await compute_order_pricing(raw_items, entity_id, order_disc, cfg_section="purchasing", tax_override=tax_mode,
                                          ppn_mode_override=ppn_mode_of(termasuk_ppn), snapshot=_snap, settings=await _diskon_disepakati(po, raw_items, order_disc, entity_id))
    items = pricing["items"]
    total_amount = pricing["total_amount"]
    grand_total = pricing["grand_total"]
    new_eta = payload.expected_delivery_date if payload.expected_delivery_date is not None \
        else po.get("expected_delivery_date", "")
    # PP-07 — termin dan jatuh tempo mengikuti pemasok dan tanggal datang yang baru, bukan milik pemasok lama.
    termin = {k: po[k] for k in po_persetujuan.KOLOM_BAYAR if k in po}
    termin["price_includes_ppn"] = termasuk_ppn
    if ganti_pemasok or payload.payment_term_code is not None:
        satu = await po_susun.termin(payload.payment_term_code or "", entity_id, supplier_id=sup["supplier_id"], baris=tersusun if ganti_pemasok else [])
        termin.update(payment_term_code=satu.get("code", ""), payment_term=satu)
    if ganti_pemasok or payload.payment_term_code is not None or new_eta != (po.get("expected_delivery_date") or ""):
        termin["payment_due_date"] = payment_due_date(termin.get("payment_term") or {}, new_eta or "")
    new_notes = payload.notes if payload.notes is not None else po.get("notes", "")

    appr = await po_persetujuan.nilai_perubahan(po, {**sup, "items": items, "total_amount": total_amount, "grand_total": grand_total, "price_includes_ppn": termasuk_ppn}, entity_id)
    needs_approval = appr["needs_approval"]
    approval_chain = appr["approval_chain"]

    # Diff + snapshot (4.a).
    changes = diff_po_items(old_items, items)

    def _addc(field, label, frm, to):
        if str(frm) != str(to):
            changes.append({"field": field, "label": label, "from": frm, "to": to})

    _addc("supplier", "Supplier", po.get("supplier_name", ""), sup["supplier_name"])
    _addc("warehouse", "Gudang", po.get("warehouse_name", ""), wh.get("name", ""))
    _addc("expected_delivery_date", "Tgl Kirim", po.get("expected_delivery_date", "") or "-", new_eta or "-")
    _addc("payment_term", "Termin bayar", po.get("payment_term_code") or "-", termin.get("payment_term_code") or "-")
    _addc("tax_mode", "PPN", *("tanpa PPN" if harga_beli.tanpa_ppn(x) else "mengikuti pengaturan" for x in (pajak_lama, tax_mode)))
    _addc("price_includes_ppn", "Harga termasuk PPN", "sudah" if asal_ppn else "belum", "sudah" if termasuk_ppn else "belum")
    _addc("notes", "Catatan", po.get("notes", "") or "-", new_notes or "-")
    _addc("total", "Subtotal (sebelum diskon)", po.get("total_amount", 0), total_amount)
    _addc("grand_total", "Grand Total", po.get("grand_total", 0), grand_total)

    new_version = int(po.get("version", 1) or 1) + 1
    amendment = {
        "version": new_version, "reason": reason, "changes": changes, "snapshot_before": po_persetujuan.potret(po),
        # S2 (pelatihan 18 Nov) — nama pengubah = akun yang masuk; `amended_by` kiriman layar (bawaan skema "Admin")
        # hanya cadangan. Dulu setiap amandemen dari layar tercatat "oleh Admin" walau dibuat Manajer (pola C-15).
        "amended_by": actor.get("name") or payload.amended_by or "Admin",
        "amended_by_id": actor.get("id", ""), "amended_at": now_iso(),
    }

    # Hapus inbound task 0-diterima (dibuat ulang saat re-approval/auto oleh router).
    # INV-REF-04 — task inbound adalah dokumen bernomor (`grn`) yang SUDAH bertaut
    # dua arah ke PO-nya di titik lahirnya. Menghapusnya tanpa menyapu tautan balik
    # meninggalkan PO hidup yang memegang ref ke penerimaan yang tak ada lagi, dan
    # layar "Relasi Dokumen" menawarkan tautan menuju 404. Sapu dulu, hapus kemudian.
    # (P20 DOC-03: dijalankan SESUDAH tulisan CAS di bawah berhasil.)

    paid = float(po.get("amount_paid", 0) or 0)
    returned = float(po.get("returned_amount", 0) or 0)
    update = {
        "supplier_id": sup["supplier_id"], "supplier_name": sup["supplier_name"],
        "supplier_contact": sup["supplier_contact"], "supplier_npwp": sup["supplier_npwp"],
        "warehouse_id": wh.get("id"), "warehouse_name": wh.get("name", ""), "warehouse_city": wh.get("city", ""),
        "ship_to_site_id": wh.get("site_id", ""), "ship_to_site_name": wh.get("site_name", ""),
        "items": items, "line_codes": line_scope.codes_from_items(items), "total_amount": total_amount,
        "items_discount_total": pricing["items_discount_total"], "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"], "discount_total": pricing["discount_total"],
        "net_subtotal": pricing["net_subtotal"], "dpp": pricing["dpp"], "ppn_rate": pricing["ppn_rate"],
        "ppn_mode": pricing["ppn_mode"], "is_pkp": pricing["is_pkp"], "ppn_amount": pricing["ppn_amount"],
        "tax_snapshot": pricing["tax_snapshot"],
        "contract_ids": sorted({i["contract_id"] for i in items if i.get("contract_id")}), **termin,
        "grand_total": grand_total, "tax_mode": tax_mode, "expected_delivery_date": new_eta, "notes": new_notes,
        # Bulan anggarannya ikut tanggal datang yang dipilih orang di revisi ini; dikosongkan = hari PO dibuat.
        **({"budget_date": new_eta or tanggal_buku(po.get("created_at"))} if new_eta != (po.get("expected_delivery_date") or "") else {}),
        # G2-B — barangnya sudah ada yang diterima: tetap "Diterima sebagian", tidak singgah di "Menunggu barang".
        "status": "waiting_approval" if needs_approval else "partial" if has_receipt else "pending",
        "approval_required": needs_approval, "required_approval_role": appr["required_role"],
        "approval_status": "pending" if needs_approval else "not_required", "approval_chain": approval_chain,
        "approval_level_current": (approval_chain[0]["level"] if (needs_approval and approval_chain) else 0),
        "approval_levels_total": len(approval_chain), "approval_amount": total_amount,
        "approval_reason": appr["approval_reason"], "price_deviation": appr["price_deviation"],
        "outstanding": round(max(grand_total - paid - returned, 0), 2),
        "version": new_version, "updated_at": now_iso(),
        # G6-A — tanggal kirim resmi yang baru menggantikan perkiraan yang pernah diisi Pembelian.
        **({"perkiraan_selesai": "", "perkiraan_sebab": sebab_mundur or "lain", "perkiraan_alasan": reason, "perkiraan_at": now_iso()}
           if new_eta != (po.get("expected_delivery_date") or "") else {}),
    }
    if float(pricing["dpp"]) > float(po.get("dpp") or 0) + 1:   # K-12 — anggaran mencakup semua PO, juga yang dinaikkan lewat revisi
        try:
            cek = await budget_service.enforce_po_budget({**po, **update}, "po_create", actor)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        update["budget_check"] = cek
    lebih = appr["lebih_kontrak"]
    if lebih:   # G1-H — uraian yang sama dengan call-off baru yang berlebih (`create_call_off`)
        alasan_harga = (po.get("call_off_note") or "").split("over-call:")[0].rstrip("; ")
        update["call_off_note"] = "; ".join(x for x in (alasan_harga, "over-call: " + "; ".join(lebih)) if x)
    note = f"{reason} · {len(changes)} perubahan" + (" · melewati sisa kontrak" if lebih else "")
    tl = timeline_entry("amended", f"PO diamandemen → v{new_version}", amendment["amended_by"],
                        f"{note} · perlu persetujuan ulang" if needs_approval else note)
    # P20 DOC-03 — CAS: amandemen atas PO yang baru saja disetujui/ditolak/diubah pihak lain ditolak 409.
    _cas = {"id": po_id, "status": po.get("status"), "updated_at": po.get("updated_at"), "saga_lock": {"$exists": False}}
    if "approval_level_current" in po:
        _cas["approval_level_current"] = po["approval_level_current"]
    from services import special_order_beli as _odb
    simpan = po_persetujuan.salinan_berlaku(po, needs_approval)   # menolak perubahan = kembali persis ke isi ini
    async with _odb.ditulis_langsung({**po, **update}, lama=po, over_reason=payload.over_reason, supplier_reason=reason, actor=actor) as khusus:
        res = await pintu_status.tulis("purchase_orders", _cas, {"$unset": simpan.pop("$unset"), "$set": {**update, **simpan, **khusus},
                                                                 "$push": {"amendments": amendment, "timeline": tl}},
                                       aktor=actor, catatan=f"PO diubah: {reason}")
        if not res.modified_count:
            from services.atomic_claim import tolak_kalah
            _tolak_layar_usang(await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "version": 1, "amendments": 1}) or {}, payload.expected_version)
            await tolak_kalah("purchase_orders", po_id, detail="PO baru saja disetujui/berubah oleh pihak lain. Muat ulang lalu ulangi amandemen.")
    _dead_tasks = [t["id"] async for t in db.wms_tasks.find(
        {"po_id": po_id, "flow_type": "inbound", "received_qty": {"$lte": 0},
         "status": {"$nin": ["completed", "cancelled"]}}, {"_id": 0, "id": 1})]
    for _tid in _dead_tasks:
        await _refs.safe_unlink_all("grn", _tid)
    await db.wms_tasks.delete_many({"po_id": po_id, "flow_type": "inbound",
                                    "received_qty": {"$lte": 0}, "status": {"$nin": ["completed", "cancelled"]}})

    from dependencies import audit
    await audit(actor["name"], "po_amended", "purchase_order", po_id, {
        "po_number": po.get("po_number"), "version": new_version, "reason": reason,
        "changes": len(changes), "new_total": total_amount, "re_approval": needs_approval})

    updated_full = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    return {"po": updated_full, "needs_approval": needs_approval, "warnings": [*disamakan, *await _peringatan(po, updated_full, ganti_pemasok, payload)]}


async def _diskon_disepakati(po: Dict[str, Any], baris: List[Dict[str, Any]], diskon_pesanan: float, entity_id: str) -> Dict[str, Any] | None:
    """Sakelar "Izinkan diskon" mengatur diskon BARU. Yang sudah disepakati di PO ini tetap dihitung, juga bila sakelarnya dimatikan sesudah itu:
    mengubah catatan tidak menaikkan nilainya. Yang diperbesar ditolak; barang tambahan tanpa diskon, sama dengan PO baru. None = sakelarnya hidup."""
    from services.po_pricing import DISKON_DISEPAKATI, sakelar_diskon
    s = await sakelar_diskon(entity_id)
    if s["barang"] and s["pesanan"]:
        return None
    lama = {it.get("product_id"): float(it.get("discount_percent") or 0) for it in po.get("items") or []}
    for it in [] if s["barang"] else baris:
        diskon, sepakat = float(it.get("discount_percent") or 0), lama.get(it.get("product_id"))
        if sepakat is None:
            it["discount_percent"] = 0.0
        elif diskon > sepakat + 0.001:
            raise HTTPException(status_code=400, detail=f"Diskon barang dimatikan di Pengaturan Pembelian, jadi diskon {it.get('sku') or 'barang ini'} paling besar {sepakat:g}%, "
                                "sebesar yang sudah disepakati di PO ini.")
    sepakat = float(po.get("order_discount_percent") or 0)
    if not s["pesanan"] and diskon_pesanan > sepakat + 0.001:
        raise HTTPException(status_code=400, detail=f"Diskon pesanan dimatikan di Pengaturan Pembelian, jadi paling besar {sepakat:g}%, sebesar yang sudah disepakati di PO ini.")
    return DISKON_DISEPAKATI


async def alasan_pemasok_terkunci(po: Dict[str, Any]) -> str:
    """Mengapa pemasok PO ini tidak bisa diganti ("" = bisa). Terkunci sejak penerimaannya dibuka, bukan sesudah ditutup; yang dibatalkan membukanya lagi.
    PP-12 — juga selama ada tagihan (draf pun), retur, atau pembayaran atas PO ini: semuanya milik pemasok ini. Uang Muka Pemasok tidak menunjuk PO,
    jadi tidak menahan: tetap milik pemasok yang dibayar."""
    from services.grn_state import TERMINAL
    tidak_bisa = "jadi pemasoknya tidak bisa diganti."
    if any(float(it.get("received_qty") or 0) > 0 for it in po.get("items") or []):
        return f"Sebagian barang PO ini sudah diterima, {tidak_bisa} Tutup sisa PO ini, lalu buat PO baru untuk pemasok penggantinya."
    datang = await db.goods_receipts.find_one({"status": {"$nin": list(TERMINAL)}, "$or": [{"source.po_ids": po["id"]}, {"lines.target.po_id": po["id"]}]}, {"_id": 0, "number": 1})
    if datang:
        return f"Kedatangan Barang {datang.get('number') or ''} untuk PO ini sedang dibuka, {tidak_bisa} Batalkan kedatangan itu dulu bila barangnya memang dari pemasok lain."
    tugas = await db.wms_tasks.find({"po_id": po["id"], "flow_type": "inbound", "status": {"$ne": "cancelled"}}, {"_id": 0, "id": 1, "received_qty": 1}).to_list(None)
    if any(float(t.get("received_qty") or 0) > 0 for t in tugas) or await db.inventory_rolls.find_one({"grn_task_id": {"$in": [t["id"] for t in tugas]}, "status": "receiving"}, {"_id": 1}):
        return f"Barang PO ini sedang diterima di gudang, {tidak_bisa} Batalkan penerimaannya di gudang dulu bila barangnya memang dari pemasok lain."
    return await _uang_pemasok(po, tidak_bisa)


async def _uang_pemasok(po: Dict[str, Any], tidak_bisa: str) -> str:
    """Tagihan, retur, dan pembayaran atas PO ini → kalimat dan jalan keluarnya. Yang masih bisa dibatalkan disebut nomornya."""
    from services.isi_tagihan import saringan_po
    po_baru = "Tutup sisa PO ini, lalu buat PO baru untuk pemasok penggantinya."
    bon = await db.vendor_bills.find({**saringan_po([po["id"]]), "status": {"$ne": "cancelled"}}, {"_id": 0, "bill_number": 1, "status": 1}).to_list(None)
    if bon:
        nomor = ", ".join(sorted(b.get("bill_number") or "" for b in bon))
        if all(b.get("status") == "draft" for b in bon):
            return f"Tagihan {nomor} untuk PO ini masih draf atas nama pemasok ini, {tidak_bisa} Batalkan draf itu dulu, ganti pemasoknya, lalu catat tagihan dari pemasok barunya."
        return f"Tagihan {nomor} untuk PO ini atas nama pemasok ini, {tidak_bisa} Tolak atau batalkan tagihan itu dulu. Bila memang harus dibayar: {po_baru[0].lower()}{po_baru[1:]}"
    retur = await db.purchase_returns.find({"po_id": po["id"], "status": {"$nin": ["rejected", "cancelled"]}, "reversed": {"$ne": True}}, {"_id": 0, "number": 1, "status": 1}).to_list(None)
    if retur:
        nomor = ", ".join(sorted(r.get("number") or "" for r in retur))
        berjalan = all(r.get("status") in ("draft", "pending_approval") for r in retur)
        return f"Retur {nomor} ke pemasok ini tercatat atas PO ini, {tidak_bisa} " + ("Tolak atau hapus retur itu dulu bila salah catat." if berjalan else po_baru)
    if float(po.get("amount_paid") or 0) > 0:
        return f"PO ini sudah dibayar ke pemasok ini, {tidak_bisa} {po_baru}"
    return ""


async def _lepas_ppn(po: Dict[str, Any], baris: List[Dict[str, Any]], entity_id: str) -> List[str]:
    """PO ini menjadi tanpa PPN: harga yang tadinya sudah termasuk PPN dihitung ke harga tanpa PPN, dengan penyama yang sama dengan PO baru
    (`po_susun.samakan_ppn`) dan tarif waktu PO ini dihitung. Harga yang diketik di revisi ini tetap angkanya."""
    from services import harga_beli, po_susun
    return po_susun.samakan_ppn(baris, False, (await harga_beli.aturan(entity_id, po))["faktor"])


async def harga_tanpa_ppn(po: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Harga tiap barang PO ini sebelum dan sesudah dijadikan tanpa PPN, untuk dilihat sebelum revisinya disimpan. Tidak menulis apa pun."""
    from services import harga_beli
    entity_id = po.get("entity_id") or DEFAULT_ENTITY_ID
    asal = harga_beli.dasar_ppn(po)
    asal = (await harga_beli.aturan(entity_id))["termasuk_ppn"] if asal is None else asal
    baris = [{**it, "_ikut": {"termasuk_ppn": asal}} for it in po.get("items") or []]
    await _lepas_ppn(po, baris, entity_id)
    return [{"product_id": lama.get("product_id"), "unit": lama.get("unit") or "", "before": lama.get("price"), "after": baru["price"]}
            for lama, baru in zip(po.get("items") or [], baris)]


async def _peringatan(lama: Dict[str, Any], baru: Dict[str, Any], ganti_pemasok: bool, payload) -> List[str]:
    """Yang perlu dibaca perevisinya; tidak ada yang menahan. Barang yang ditambah atau dinaikkan padahal sudah diminta di permintaan lain
    diperingatkan sama dengan PO baru."""
    from services.pr_sourcing_service import peringatan_permintaan
    dulu = {i["product_id"]: float(i.get("quantity_base") or i.get("quantity") or 0) for i in lama.get("items") or []}
    naik = [i["product_id"] for i in baru.get("items") or [] if float(i.get("quantity_base") or i.get("quantity") or 0) > dulu.get(i["product_id"], 0.0) + 0.001]
    milik = {x for x in [*(baru.get("pr_ids") or []), baru.get("pr_id"), baru.get("source_pr_id")] if x}
    out = await peringatan_permintaan(naik, baru.get("entity_id") or "", kecuali=milik) if naik else []
    from services import placement_rules as pr   # ATURAN-GUDANG
    if sebab := await pr.sebab_ditolak(baru.get("warehouse_id"), [{"product_id": i["product_id"], "owner_entity_id": baru.get("entity_id")} for i in baru.get("items") or []],
                                       singgah=pr.DATANG, mutu=False):
        out.append(sebab)
    diskon = float(baru.get("order_discount_percent") or 0)
    if ganti_pemasok and diskon and payload.order_discount_percent is None:
        out.append(f"Diskon pesanan {diskon:g}% masih dari kesepakatan dengan {lama.get('supplier_name')}. Periksa lagi untuk {baru.get('supplier_name')}.")
    return out
