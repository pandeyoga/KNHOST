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
from services import pintu_status, simpan_usang
from core_utils import now_iso, safe_doc, DEFAULT_ENTITY_ID, timeline_entry
from services import doc_refs_service as _refs   # INV-REF-04 — sapu tautan sebelum hapus
from services import po_persetujuan   # G1-H — penilai yang sama dengan PO baru
from services.config_service import compute_order_pricing
from services.grir_service import po_status_label
from services.supplier_service import ppn_mode_of   # PB-01 — harga termasuk/belum termasuk PPN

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
                            "from": "-", "to": f"{nit.get('quantity')} {nit.get('unit', '')} @ {nit.get('price', 0)}"})
            continue
        if abs(float(oit.get("quantity", 0) or 0) - float(nit.get("quantity", 0) or 0)) > 0.001:
            changes.append({"field": "item_qty", "label": f"Qty {nm}", "from": oit.get("quantity"), "to": nit.get("quantity")})
        if abs(float(oit.get("price", 0) or 0) - float(nit.get("price", 0) or 0)) > 0.001:
            changes.append({"field": "item_price", "label": f"Harga {nm}", "from": oit.get("price"), "to": nit.get("price")})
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
    if payload.supplier_id:
        doc = safe_doc(await db.suppliers.find_one({"id": payload.supplier_id}, {"_id": 0}))
        if not doc:
            raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
        if doc["id"] != po.get("supplier_id"):   # KN-E46 — pemasok grup tidak boleh lewat amandemen
            from services import vendor_kind as _vk   # G4-C (VB-1) — + vendor non-produk
            await _vk.assert_pemasok_produk(doc, doc_label="Pesanan Pembelian (PO)")
        sup["supplier_id"] = doc["id"]
        sup["supplier_name"] = doc.get("name", "")
        sup["supplier_npwp"] = doc.get("npwp", "")
        sup["supplier_contact"] = " | ".join([x for x in [doc.get("pic_name", ""), doc.get("phone", "")] if x])
    elif payload.supplier_name is not None:
        sup["supplier_id"] = ""
        sup["supplier_name"] = payload.supplier_name.strip()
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


async def _build_items(payload, old_items, received_map, supplier_id, old_supplier_id: str = "",
                       entity_id: str = "", qty_berlaku: Dict[str, float] | None = None) -> List[Dict[str, Any]]:
    """Bangun daftar item baru + guard partial receiving (3.b)."""
    if payload.items is None:
        return [dict(it) for it in old_items]

    from services import uom_rules_service as uomr
    from services.supplier_service import resolve_price

    from services.po_line_guard import duplicate_line_message
    _dup_msg = duplicate_line_message([it.product_id for it in payload.items])  # KN-B15 jalur amandemen
    if _dup_msg:
        raise HTTPException(status_code=400, detail=_dup_msg)
    _pids = list({it.product_id for it in payload.items})   # KN-E46 — dulu to_list(1000): katalog besar → 404
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": _pids}}, {"_id": 0}).to_list(len(_pids) + 1)}
    old_by = {it["product_id"]: it for it in old_items}
    _new = [products[pid] for pid in _pids if pid in products and pid not in old_by]
    if _new:   # KN-E46 — baris baru tunduk gerbang produk sah (rnd_gate) seperti PO baru
        from services import rnd_gate
        from services.special_order_beli import bebas_rilis
        _bebas = await bebas_rilis(_new)   # G7-T3
        await rnd_gate.assert_orderable([p for p in _new if p["id"] not in _bebas], entity_id=entity_id or "", where="Amandemen PO")
    engine = await uomr.load_engine(entity_id or "")   # KF-T3 — toleransi PT dokumennya
    new_pids = {it.product_id for it in payload.items}
    # Tidak boleh hapus item yang sudah diterima.
    for pid, rq in received_map.items():
        if rq > 0 and pid not in new_pids:
            nm = next((it.get("product_name") or it.get("sku") for it in old_items if it["product_id"] == pid), pid)
            raise HTTPException(status_code=400, detail=f"Item '{nm}' sudah diterima {rq:g}, tidak bisa dihapus.")
    raw_items: List[Dict[str, Any]] = []
    for item_in in payload.items:
        product = products.get(item_in.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Produk {item_in.product_id} tidak ditemukan")
        rq = received_map.get(item_in.product_id, 0)
        if float(item_in.quantity) < rq - 0.001:
            raise HTTPException(status_code=400, detail=(
                f"Qty {product['sku']} ({item_in.quantity:g}) tak boleh < qty diterima ({rq:g})."))
        if rq > 0:
            _assert_received_line_locked(product["sku"], item_in, old_items, rq, (qty_berlaku or {}).get(product["sku"], 0))
        lama = old_by.get(item_in.product_id)
        # P1-C — harga atau diskon yang tidak dikirim (tidak tampil bagi perevisinya) tetap seperti di PO, bukan diganti daftar harga.
        harga_lama = bool(lama) and "price" not in item_in.model_fields_set and supplier_id == old_supplier_id
        price = float((lama if harga_lama else {"price": item_in.price}).get("price") or 0)
        diskon = (lama or {}).get("discount_percent") if "discount_percent" not in item_in.model_fields_set else item_in.discount_percent
        if rq > 0:
            price = float(next((it.get("price") for it in old_items if it["product_id"] == item_in.product_id), price) or price)
        if price <= 0:
            resolved = await resolve_price(supplier_id, item_in.product_id, item_in.quantity)
            price = float(resolved.get("price", 0) or 0) or float(product.get("price", 0) or 0)
        base_unit = product.get("base_unit", "meter")
        order_unit = item_in.unit or base_unit
        try:   # U1 — jejak satuannya ikut jumlah baru; satuan tanpa aturan ditolak seperti PO baru, tidak dihitung satu banding satu
            jumlah = await uomr.isian_dasar(product, item_in.quantity, order_unit, lama=lama, engine=engine, context="purchase_order",
                                            line=item_in if item_in.unit_factor else None)
        except uomr.UomRuleError as exc:
            raise HTTPException(status_code=400, detail=f"Barang {product.get('sku', '')}: {exc}") from exc
        # KN-E46 — cap supplier (supplier_sku/uom/conv_factor, kontrak, grade, unit_factor) TIDAK boleh hilang.
        old = old_by.get(item_in.product_id)
        keep = dict(old) if old and supplier_id == old_supplier_id else {}
        if not keep:
            from services.pr_sourcing_service import resolve_line_sourcing
            src = await resolve_line_sourcing(supplier_id=supplier_id, product_id=product["id"],
                                              qty=float(item_in.quantity or 0), entity_id=entity_id,
                                              est_price=price, unit=order_unit)
            keep = {k: src.get(k, d) for k, d in (
                ("supplier_item_id", ""), ("supplier_sku", ""), ("supplier_item_name", ""), ("supplier_uom", ""),
                ("supplier_conv_factor", 0), ("contract_id", ""), ("contract_number", ""))}
            keep["expected_grade"] = (old or {}).get("expected_grade") or src.get("expected_grade", "")
            if old:
                keep.update({k: old.get(k) for k in ("unit_factor", "unit_factor_to") if k in old})
        raw_items.append({
            **keep,
            "product_id": product["id"], "sku": product["sku"], "product_name": product["name"],
            "quantity": item_in.quantity, "unit": item_in.unit, "base_unit": base_unit,
            **jumlah, "price": price,
            "discount_percent": float(diskon or 0), "received_qty": rq,
            # FIX-6 — penanda "minta inspeksi" per baris tetap terbawa amandemen.
            "inspection_requested": bool(getattr(item_in, "inspection_requested", False)
                                         or (old or {}).get("inspection_requested")),
        })
    return raw_items


_LABEL = {"supplier": "Pemasok", "warehouse": "Lokasi kirim", "expected_delivery_date": "Perkiraan datang", "notes": "Catatan"}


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
    raw_items = await _build_items(payload, old_items, received_map, sup["supplier_id"],
                                   old_supplier_id=po.get("supplier_id", ""), entity_id=entity_id,
                                   qty_berlaku=po_persetujuan.jumlah_berlaku(po))
    _tolak_tanpa_penanda(po, payload, raw_items)

    # Recompute pricing (invariant-safe: total_amount tetap GROSS).
    order_disc = payload.order_discount_percent if payload.order_discount_percent is not None \
        else po.get("order_discount_percent", 0)
    tax_mode = payload.tax_mode if payload.tax_mode is not None else po.get("tax_mode", "")
    # TX-T1 — hitung ulang DARI potret pajak PO (aturan saat PO dibuat). Pilihan pajak PO diganti (mis. tanpa PPN →
    # dengan PPN) → potret lama tidak berlaku; dihitung dengan aturan PT hari ini.
    from services.tax_config_service import potret_dokumen
    _snap = potret_dokumen(po) if (tax_mode or "") == (po.get("tax_mode") or "") else None
    pricing = await compute_order_pricing(raw_items, entity_id, order_disc, cfg_section="purchasing", tax_override=tax_mode,
                                          ppn_mode_override=ppn_mode_of(po.get("price_includes_ppn")), snapshot=_snap)
    items = pricing["items"]
    total_amount = pricing["total_amount"]
    grand_total = pricing["grand_total"]
    new_eta = payload.expected_delivery_date if payload.expected_delivery_date is not None \
        else po.get("expected_delivery_date", "")
    new_notes = payload.notes if payload.notes is not None else po.get("notes", "")

    appr = await po_persetujuan.nilai_perubahan(po, {**sup, "items": items, "total_amount": total_amount, "grand_total": grand_total}, entity_id)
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
        "items": items, "total_amount": total_amount,
        "items_discount_total": pricing["items_discount_total"], "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"], "discount_total": pricing["discount_total"],
        "net_subtotal": pricing["net_subtotal"], "dpp": pricing["dpp"], "ppn_rate": pricing["ppn_rate"],
        "ppn_mode": pricing["ppn_mode"], "is_pkp": pricing["is_pkp"], "ppn_amount": pricing["ppn_amount"],
        "tax_snapshot": pricing["tax_snapshot"],
        "grand_total": grand_total, "tax_mode": tax_mode, "expected_delivery_date": new_eta, "notes": new_notes,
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
    return {"po": updated_full, "needs_approval": needs_approval}
