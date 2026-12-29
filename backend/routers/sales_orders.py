"""Sales orders router: create + get/update SO.

Endpoint read/preview/stats & lifecycle-action (submit/approve/confirm/cancel/…)
dipindah ke `routers/sales_orders_extra.py` agar file di bawah batas guardrail.
`create_order` sengaja tetap di sini karena di-import oleh `routers/special_orders.py`.
"""
from datetime import datetime
import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from db import db
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from dependencies import require_permission, has_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID, next_doc_number, strip_cost_fields, rupiah
from schemas import SalesOrderCreate, SalesOrderItemIn
from services.roll_service import (
    release_order_rolls, _release_rolls_by_ref_id,
)
from services.config_service import (
    compute_order_pricing, evaluate_approval, get_allocation_policy, get_effective_settings,
)
from services import baca_sekali, baris_pesanan, so_approvals, so_special_price_service as _sps
from services import alokasi_pesanan as ap, lot_checkout   # G1-D — satu pintu pencadangan roll + aturan lot toko
from routers.price_approvals import get_effective_special_price
from services.uom_service import to_base, load_fixed_factors
from services import credit_gate as _cg   # CR-T3 — satu mesin gerbang kredit
from entity_scope import assert_entity_access, entity_ctx, pastikan_akses
from services import costing_service
from services import commission_rules   # KA-4 — potret aturan komisi per baris
from services import pricelist_service
from services import customer_price_service  # F1b — harga langganan per pelanggan
from services import product_exclusivity as pexcl
from services import line_scope
from services import customer_balance_service   # PLG-T6 — aktivitas belanja tersimpan
from services import sales_order_niat as _so_niat   # G7-T — pesanan yang terputus di tengah
from services import sales_ownership          # FASE E-8 (E8.4/US11) — "Pesanan Saya"
from services.sales_order_helpers import (
    reserve_roll_mode_item as _reserve_roll_mode_item,
    assert_roll_rounding as _assert_roll_rounding,
    norm_backorder as _norm_backorder,
)
from services.serempak import serempak, serempak_per   # G5-D — bacaan & pencadangan tiap barang bersamaan
from services.so_status import stage_fields
from request_context import active_entity_or
from role_registry import category_of  # PR-T4 — kategori kerja dari sifat peran

router = APIRouter(prefix="/api")


async def _rollback_created_transfers(transfer_ids: List[str]) -> None:
    """Batalkan transfer antar-gudang yang lahir dari SO yang GAGAL di tengah jalan.

    INV-REF-04 — transfer sudah bisa bertaut dua arah ke SO/permintaannya sejak
    lahir. Menghapusnya tanpa menyapu tautan balik meninggalkan dokumen hidup yang
    menunjuk transfer hantu. Satu tempat untuk dua jalur `except` di `create_order`
    supaya sapuannya tidak mungkin lupa disalin ke salah satunya.
    """
    if not transfer_ids:
        return
    from services import doc_refs_service as _refs
    for _tid in transfer_ids:
        await _refs.safe_unlink_all("warehouse_transfer", _tid)
    await db.warehouse_transfers.delete_many({"id": {"$in": transfer_ids}})


async def _validate_min_cut(items: List[Dict[str, Any]], entity_id: str) -> None:
    """FASE G-0 — tegakkan `inventory.min_cut_qty` (dulu tombol palsu tanpa consumer).

    Aturan bisnis: kain tidak boleh dipotong lebih pendek dari batas minimum, karena
    sisa roll yang terlalu pendek praktis tidak terjual. Batas ini CONFIGURABLE per
    entitas dari Pusat Pengaturan → Stok, Satuan & Alokasi.
    """
    from services.config_resolver import value_of
    try:
        min_cut = float(await value_of("inventory.min_cut_qty", {"entity_id": entity_id}) or 0)
    except (TypeError, ValueError):
        min_cut = 0.0
    if min_cut <= 0:
        return
    for it in items:
        qty = float(it.get("base_quantity") or it.get("quantity") or 0)
        if 0 < qty < min_cut:
            raise HTTPException(
                status_code=400,
                detail=(f"{it.get('product_name') or it.get('product_id')}: qty {qty:g} "
                        f"{it.get('base_unit', '')} di bawah minimum potong {min_cut:g}. "
                        f"Naikkan qty atau ubah 'Minimum panjang potong kain' di Pengaturan."))


async def _tempat_pesanan(payload, actor: Dict[str, Any], entity_id: str) -> Dict[str, str]:
    """G1-D — {"city", "site_id"}: kota pilihan sales; klien lama hanya mengirim lokasi (kotanya diturunkan); tanpa
    keduanya = tempat roll yang dipilih (ambil sendiri, mis. Jual BS), lalu lokasi akun, lalu lokasi bawaan PT."""
    from services import kota as _kota, site_receiving_service as srs
    city, sid = (payload.fulfillment_city or "").strip(), (payload.fulfillment_site_id or "").strip()
    ambil = (payload.fulfillment_method or "").strip().lower() == "ambil"
    if sid and not await db.warehouse_sites.find_one({"id": sid}, {"_id": 1}):
        sid = ""
    if not (city or sid) and ambil:
        sid = await _kota.lokasi_roll([rl.roll_id for it in payload.items for rl in it.roll_lines or []])
    if not (city or sid):
        sid = srs.default_site_for_user(actor) or await srs.default_site_for_entity(entity_id)
    try:
        return await _kota.tempat_pesanan(city, sid, ambil=ambil)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


#: PK-45 (K-33) — panjang minimal alasan pesanan tanpa PPN (huruf, bukan karakter; spesifikasi unit PK-45).
NON_PPN_MIN_REASON_LETTERS = 10


async def _periksa_tax_override(actor: Dict[str, Any], payload: SalesOrderCreate) -> "tuple[str, str]":
    """PK-45 (TX-04, K-33) — pilihan pajak pesanan penjualan: "" (ikut kartu toko, lalu PT), "non_ppn" (butuh izin + alasan), atau "ppn" (toko
    bertanda tanpa PPN, tetapi pesanan ini memakai PPN; butuh izin yang sama).

    Satu pintu untuk semua pemakaian `tax_override` pesanan penjualan (perhitungan harga & dokumen pesanan).
    Mengembalikan `(mode, alasan)`; alasan hanya terisi bila mode "non_ppn"."""
    from input_rules import count_letters
    mode = (payload.tax_override or "").strip().lower()
    if mode not in ("", "non_ppn", "ppn"):
        raise HTTPException(status_code=400, detail="Pilihan pajak pesanan tidak dikenal.")
    if not mode:
        return "", ""
    if not await has_permission(actor, "order", "tax_override"):
        raise HTTPException(status_code=403, detail=(
            "Anda belum punya akses untuk membuat pesanan tanpa PPN. "
            "Minta Admin menambahkan akses 'Pesanan Penjualan'."))
    if mode == "ppn":
        return mode, ""
    reason = (payload.tax_override_reason or "").strip()
    if count_letters(reason) < NON_PPN_MIN_REASON_LETTERS:
        raise HTTPException(status_code=400, detail=(
            f"Alasan pesanan tanpa PPN wajib diisi (minimal {NON_PPN_MIN_REASON_LETTERS} huruf)."))
    return mode, reason[:1000]


async def _price_refs(entity_id: str, product: Dict[str, Any], ref: Dict[str, Any], sell_factor: float) -> Dict[str, Any]:
    """KM-T1 — harga pembanding satu baris pesanan per satuan jual: `list_price` (harga daftar PT; tanpa harga PT = harga
    umum) + `list_price_source` (`entity` · `global`), `global_price`, `floor_price` + `floor_from` (batas bawah
    `price_guard_service.floor_for`; kosong bila tidak ada batas atau galat)."""
    glob = float(ref.get("global_price", product.get("price")) or 0)
    ent = ref.get("entity_price")
    out: Dict[str, Any] = {
        "list_price": round(float(ent if ent is not None else glob) * sell_factor, 2),
        "list_price_source": "entity" if ent is not None else "global",
        "global_price": round(glob * sell_factor, 2), "floor_price": None, "floor_from": ""}
    try:
        from services.price_guard_service import floor_for
        fl = await floor_for(entity_id, product)
        if float(fl.get("floor") or 0) > 0:
            out.update(floor_price=round(float(fl["floor"]) * sell_factor, 2), floor_from=fl.get("floor_from") or "")
    except Exception as exc:  # noqa: BLE001 — batas bawah pembanding saja; pesanan tidak boleh gagal karenanya
        logging.getLogger(__name__).warning("[create_order] batas bawah %s tidak terbaca: %s", product.get("id"), exc)
    return out


def _sudah_berubah(baris: List[Dict[str, Any]], syarat: Optional[Dict[str, Any]]) -> HTTPException:
    """Harga, termin, atau PPN sudah lain dari yang dilihat pemesannya: semuanya ditanyakan dalam satu jawaban."""
    pesan = []
    if baris:
        satu = baris[0]
        nama = satu["nama"] + (f" dan {len(baris) - 1} barang lain" if len(baris) > 1 else "")
        pesan.append(f"Harga {nama} sudah berubah sejak keranjang ini dibuka: dulu {rupiah(satu['lama'])}, sekarang {rupiah(satu['baru'])} per {satu['unit']}.")
    if syarat:
        pesan.append(syarat["kalimat"])
    return HTTPException(status_code=409, detail={
        "code": "HARGA_BERUBAH" if baris else "SYARAT_BERUBAH", "items": baris, **({"syarat": syarat} if syarat else {}),
        "message": f"{' '.join(pesan)} Pesanan belum dibuat; setujui yang baru dulu."})


@router.post("/sales-orders")
@baca_sekali.selama_jalan   # G5-D — pengaturan & gudang yang sama tidak dibaca ulang untuk setiap barang
async def create_order(payload: SalesOrderCreate, request: Request) -> Dict[str, Any]:
    # L06 — Pesanan Sample cukup izin sample_order.create (Admin Sample tidak membuat SO roll biasa).
    is_sample_order = (payload.order_type or "").strip().lower() == "sample"
    actor = await require_permission(request, *(("sample_order", "create") if is_sample_order else ("order", "create")))
    from services import niat as _niat   # G7-T (UANG-08) — kirim ulang sesudah server mati: pesanan pertama, bukan yang kedua
    _kunci = _niat.kunci_niat("sales_order", payload.model_dump())
    _lahir = await _so_niat.pesanan_dari_kiriman_sama(_kunci)
    if _lahir:
        return strip_cost_fields(safe_doc(_lahir), actor.get("role"))
    from services.customer_order_guard import warisan_pesanan
    _warisan = warisan_pesanan()   # G6-C — pengganti retur: pajaknya sama dengan pesanan asal (kosong untuk pesanan biasa)
    _pajak = _warisan.get("pajak") or {}
    tax_mode, tax_reason = (_pajak["tax_override"], _pajak["tax_override_reason"]) if _pajak else \
        await _periksa_tax_override(actor, payload)   # PK-45 — sebelum apa pun dihitung/dinomori
    from services.komisi_kb0 import penerima_komisi as _cek_penerima
    _penerima_komisi = await _cek_penerima(actor)   # G2-B (KB-0) — satu penentu "berkomisi" (izin penanda)
    # Diskon manual DIHAPUS untuk SEMUA role — potongan harga HANYA via "Ajukan Harga
    # Khusus" (special-price) yang disetujui manager/admin. Payload discount diabaikan.
    customer = safe_doc(await db.customers.find_one({"id": payload.customer_id}, {"_id": 0}))
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    from services.customer_order_guard import lanjutan_berjalan, periksa_pelanggan_pesanan   # PLG-T10 (KP-5)
    await periksa_pelanggan_pesanan(customer, actor, payload.entity_id or customer.get("entity_id") or "",
                                    pengganti_retur=lanjutan_berjalan())   # gabung/nonaktif, PT pengelola, pemegang
    # GRG-BSK-FIX (review akhir, M5) — `required_grade` (LN-090) hanya disetel server untuk pesanan pengganti retur;
    # isian klien dibuang, supaya `required_grade: "BS"` tidak melompati aturan R8 (roll BS hanya lewat Pesanan BS).
    from services.customer_order_guard import pengganti_retur_berjalan
    if not pengganti_retur_berjalan():
        for _it in payload.items:
            _it.required_grade = ""
    # FASE E-7 (E7.2/E7.7) — badan usaha grup diperlakukan sebagai PEMASOK di sisi
    # pembeli, BUKAN pelanggan. SO biasa ke badan usaha grup melewati dokumen kembar &
    # eliminasi margin, jadi laba grup akan terlihat lebih besar dari kenyataan.
    from services import group_partner_service as _grp
    await _grp.assert_customer_not_group_entity(customer, doc_label="Pesanan Penjualan (SO)")
    # S-3 (Gelombang 2) — validasi Order Pengambilan di API (bukan hanya FE):
    # method 'ambil' WAJIB punya pickup_date valid (ISO, tidak di masa lalu).
    from services.analytics_time import now_wib
    from services import rencana_kirim as _rk   # G4-A — kepala pesanan mengikuti rencana kirim (pesanan bisa dipecah)
    _rk.isi_checkout(payload)
    fulfillment_method = (getattr(payload, "fulfillment_method", "kirim") or "kirim").strip().lower()
    # G2-A — alamat lengkap baru diminta di sini, saat barangnya dikirim; "ambil sendiri" tidak butuh alamat.
    from services.customer_identity import alamat_pesanan
    address = alamat_pesanan(customer, payload.shipping_address_id, metode=fulfillment_method, lanjutan=lanjutan_berjalan())
    if fulfillment_method == "ambil":
        pd = (getattr(payload, "pickup_date", "") or "").strip()
        if not pd:
            raise HTTPException(status_code=400,
                                detail="Order Pengambilan membutuhkan tanggal ambil (pickup_date).")
        try:
            pickup_dt = datetime.fromisoformat(pd).date()
        except ValueError:
            raise HTTPException(status_code=400,
                                detail="Format tanggal ambil tidak valid (gunakan YYYY-MM-DD).")
        if pickup_dt < now_wib().date():   # Trial 22 Okt (E1) — "hari ini" = tanggal WIB, bukan UTC
            raise HTTPException(status_code=400, detail="Tanggal ambil tidak boleh di masa lalu.")
    # F-SHIP (Gelombang 2+) — metode 'kirim' boleh punya request tanggal pengiriman OPSIONAL.
    # Bila diisi: format ISO valid & tidak di masa lalu (hanya hari ini ke depan).
    delivery_date = (getattr(payload, "delivery_date", "") or "").strip()
    if fulfillment_method == "kirim" and delivery_date:
        try:
            delivery_dt = datetime.fromisoformat(delivery_date).date()
        except ValueError:
            raise HTTPException(status_code=400,
                                detail="Format tanggal pengiriman tidak valid (gunakan YYYY-MM-DD).")
        if delivery_dt < now_wib().date():
            raise HTTPException(status_code=400, detail="Tanggal pengiriman tidak boleh di masa lalu.")
    # L06 LN-060 — catalogue: baris disusun SERVER dari komponen (1 yd/warna tersedia + 2 yd soft).
    catalogue_doc = None
    if payload.catalogue:
        from services import sample_sale_service as _smpc
        if (payload.order_type or "").strip().lower() != "sample":
            raise HTTPException(status_code=400, detail="Catalogue hanya untuk Pesanan Sample.")
        if not (payload.catalogue.soft_product_id or "").strip():
            raise HTTPException(status_code=400, detail="Pilih satu warna soft (+2 yd) untuk catalogue.")
        catalogue_doc = await _smpc.build_catalogue(
            payload.catalogue.template_id, payload.entity_id or customer.get("entity_id") or active_entity_or(DEFAULT_ENTITY_ID),
            payload.catalogue.soft_product_id)
        payload.items = [SalesOrderItemIn(product_id=pid, quantity=q, unit="yard", base_quantity=q, is_sample=True,
                                          sample_kind="catalogue")
                         for pid, q in _smpc.catalogue_items(catalogue_doc).items()]
    elif any((it.sample_kind or "").strip().lower() == "catalogue" for it in payload.items):
        raise HTTPException(status_code=400, detail="Sample catalogue dibuat lewat komposisi catalogue (template + warna soft).")
    # VP-3 — versi warna diputus sebelum barangnya dibaca dan harganya dihitung: pilihannya bisa menyusun ulang barisnya. Warna yang
    # pemasoknya hanya satu tidak tersentuh.
    from services import versi_warna
    versi = await versi_warna.gerbang(payload, customer=customer, actor=actor, tetap=lanjutan_berjalan(), asal=_warisan.get("versi"),
                                      entity_id=payload.entity_id or customer.get("entity_id") or active_entity_or(DEFAULT_ENTITY_ID))
    # S-5 (Gelombang 2) — lookup produk TERARAH by id (bukan cap 100 pertama katalog).
    prod_ids = list({it.product_id for it in payload.items})
    products = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": prod_ids}}, {"_id": 0}).to_list(len(prod_ids) + 1)}
    # FASE F (PS-12) — produk yang belum dirilis ke produksi tidak boleh dijual.
    # Produk lama tanpa `lifecycle` dianggap `produksi` → transaksi existing aman.
    from services import rnd_gate
    # UAT 24 Okt (P2.1) — SO pesanan khusus lahir saat harga dikunci (sebelum PO): SKU eksklusif OD itu sendiri
    # sudah lolos R&D (sample & spesifikasi ACC) dan dirilis ke produksi saat pengadaan direalisasi.
    _od_own = (getattr(payload, "source_special_order_id", "") or "").strip()
    await rnd_gate.assert_orderable([{**p, "lifecycle": "produksi"} if _od_own and p.get("special_order_id") == _od_own else p
                                     for p in products.values()],   # hanya tahap R&D yang dikecualikan; nonaktif tetap ditolak
                                    entity_id=payload.entity_id or customer.get("entity_id") or active_entity_or(DEFAULT_ENTITY_ID), where="Pesanan Penjualan")
    fixed_factors = await load_fixed_factors()   # Sub-fase 1.13 — peta faktor UOM (FIXED)
    # REVISI SAMPEL — jenis pesanan diputus di POS sebelum checkout. Sample & roll biasa
    # TIDAK boleh bercampur dalam satu dokumen: nomor, penyetuju, dan meja kerjanya berbeda.
    from services import sample_sale_service as _smp
    order_type = (getattr(payload, "order_type", "regular") or "regular").strip().lower()
    if order_type not in ("regular", "sample"):
        raise HTTPException(status_code=400, detail="order_type harus 'regular' atau 'sample'.")
    is_sample_order = order_type == "sample"
    sample_billing = (getattr(payload, "sample_billing", "") or "").strip().lower()
    if is_sample_order:
        if sample_billing not in _smp.SAMPLE_BILLINGS:
            raise HTTPException(status_code=400, detail="Pesanan sample wajib memilih: sample gratis (free) atau berbayar (paid).")
        for it in payload.items:
            it.is_sample = True
    elif any(getattr(it, "is_sample", False) for it in payload.items):
        raise HTTPException(status_code=400, detail={
            "code": "SAMPLE_MIXED", "message": "Baris sample tidak boleh digabung dengan pembelian roll/yard biasa. "
                                               "Buat Pesanan Sample terpisah dari menu Order Sample di POS."})
    # Resolusi entitas penjual lebih awal (dibutuhkan untuk validasi harga khusus)
    # FASE E-1 (E1.10) — badan usaha penjual: payload → pelanggan → KONTEKS AKTIF.
    # `DEFAULT_ENTITY_ID` hanya cadangan terakhir (skrip/seed di luar request).
    entity_id = (payload.entity_id or customer.get("entity_id")
                 or active_entity_or(DEFAULT_ENTITY_ID))
    # PP-10 — pajak pesanan: pilihan di pesanannya, lalu kartu tokonya, lalu PT; tersimpan di pesanan dan tidak berubah lagi bersama kartunya.
    from services import cara_bayar_toko as _cbt
    pajak = {**{k: _pajak.get(k) or "" for k in ("tax_override", "tax_override_reason", "tax_override_by", "tax_source")}} if _pajak else \
        await _cbt.pajak_pesanan(customer, entity_id, tax_mode, tax_reason, actor.get("name") or "")
    tax_mode = pajak["tax_override"]
    from services import bs_penjualan as _bsp   # BSK — Pesanan BS / pesanan reguler diperiksa sebelum nomor & reservasi
    _pesanan_bs = await _bsp.periksa_pesanan(payload, customer, entity_id, products)   # BSK
    # PM-T2 — cara bayar & rekening tujuan (daftar induk PM-T1): diperiksa SEBELUM harga dihitung, nomor diambil, dan roll
    # direservasi — rekening PT lain / bukan penerimaan pelanggan → 400 tanpa pesanan dan tanpa reservasi. "Wajib cara
    # bayar" hanya untuk pesanan lewat checkout (`POST /api/sales-orders`); pesanan buatan sistem yang memanggil fungsi ini
    # dari rute lain (konversi pesanan khusus, pengganti retur) tidak membawa cara bayar dan tidak ikut ditolak.
    from services import payment_code_service as _pcs
    from services.config_resolver import value_of as _nilai_pengaturan
    dari_checkout = request.url.path.rstrip("/").endswith("/api/sales-orders")
    # G2-B (KB-0, 11-D-01/D-08, M31) — tim sales pesanan diperiksa SEBELUM harga, nomor, dan reservasi: tanpa izin
    # `order.set_sales_team` = tim pelanggan; anggota pilihan wajib penerima komisi aktif di PT ini; checkout menolak
    # anggota nonaktif (juga tim warisan pelanggan).
    from services.sales_order_helpers import tim_pesanan as _tim_pesanan
    _tim_sales = await _tim_pesanan(payload.sales_team, customer, actor, entity_id, dari_checkout=dari_checkout)
    tujuan_bayar = await _pcs.resolve_destination(
        entity_id, payload.payment_method_code, payload.receiving_account_id,
        wajib=dari_checkout and bool(await _nilai_pengaturan("payment.wajib_cara_bayar_di_pesanan",
                                                             {"entity_id": entity_id})))
    # F1a/F1b — harga jual: harga khusus yang masih berlaku → harga PELANGGAN → harga per-entitas (PT) → harga global `products.price`.
    # PP-08 — urutan penuh diputus server untuk semua pintu; dulu harga khusus hanya dipakai bila kliennya mengirim id-nya.
    jumlah_pesan = customer_price_service.jumlah_dasar([(it.product_id, it.quantity, it.unit) for it in payload.items], products, fixed_factors,
                                                       versi.kelompok.values())
    entity_price_map = await customer_price_service.untuk_pesanan(entity_id, customer["id"], jumlah_pesan, products)
    raw_items = []
    special_count = 0
    berubah: List[Dict[str, Any]] = []   # PG-770 — harga yang tidak lagi sama dengan yang dilihat pemesannya
    stock_only_pids: set = set()
    acuan: List[tuple] = []   # G5-D — (barang, harga, faktor, isian khusus) tiap baris; harga pembandingnya dibaca bersamaan
    for item_in in payload.items:
        product = products.get(item_in.product_id)
        if not product:
            raise HTTPException(status_code=404, detail=f"Produk {item_in.product_id} tidak ditemukan")
        # PS-20 — SO dari item eksklusif hanya boleh dibuat pemiliknya (atau role non-sales).
        pexcl.assert_can_order(actor, product)
        # Fase 2 OD — SKU hasil pesanan khusus hanya boleh dijual ke pelanggan pemiliknya.
        from services import special_order_phase2 as _p2
        if _p2.assert_customer_allowed(product, customer["id"], where="Pesanan Penjualan") == "grandfathered":
            stock_only_pids.add(product["id"])   # UAT 24 Okt (P1-K1) — pembeli lama: repeat dari stok saja
        # FASE L — pagar lini: staf printing tidak boleh menjual kain woven. Ditolak 403
        # ber-kalimat Indonesia (bukan 500, bukan daftar kosong tanpa sebab — user story L.G #3).
        line_scope.assert_can_order(actor, product)
        # Sub-fase 1.13 — harga per BASE unit; saat jual di unit lain harga di-skala faktor.
        # (mis. price/meter × (meter per 1 yard) = price/yard) → subtotal konsisten ke base.
        # Faktor dihitung presisi tinggi (precision=6) agar harga tidak kehilangan akurasi;
        # base_quantity (inventori) tetap dibulatkan ke precision 2.
        sell_factor = customer_price_service.faktor_jual(product, item_in.unit, fixed_factors)
        harga_toko = entity_price_map.get(product["id"]) or {}
        base_sell_price = customer_price_service.harga_biasa(harga_toko)   # tanpa harga khusus
        unit_price = round(float(harga_toko.get("price") or 0) * sell_factor, 2)
        special_meta: Dict[str, Any] = {}
        appr_id = (getattr(item_in, "price_approval_id", "") or "").strip()
        # Fase 3 OD — SO dari pesanan khusus memakai HARGA FINAL TERKUNCI (bukan pricelist); margin & cost tercatat.
        _od_src = (getattr(payload, "source_special_order_id", "") or "").strip()
        if _od_src:
            _od = await db.special_orders.find_one({"id": _od_src}, {"_id": 0, "pricing": 1, "number": 1})
            _pr = (_od or {}).get("pricing") or {}
            _sid = (getattr(item_in, "special_order_item_id", "") or "").strip()
            if _pr.get("locked") and _pr.get("mode") == "items":
                # FE-01 — OD multi-item: harga dari rincian item terkunci yang SAMA (item + produk), bukan header.
                _ln = next((ln for ln in _pr.get("items") or []
                            if ln.get("item_id") == _sid and ln.get("product_id") == product["id"]), None)
                if not _ln:
                    raise HTTPException(status_code=400, detail=(
                        f"Baris {product.get('sku') or product['id']} tidak cocok dengan rincian harga terkunci "
                        f"Pesanan Khusus {(_od or {}).get('number', '')}."))
                unit_price = round(float(_ln["final_unit_price"]) * sell_factor, 2)
                special_meta = {"special_order_price": True, "special_order_number": _od.get("number", ""),
                                "special_order_item_id": _sid, "special_order_line_no": _ln.get("line_no"),
                                "cost_price": _ln.get("cost_price"), "margin_pct": _ln.get("margin_pct"),
                                "normal_price": round(base_sell_price * sell_factor, 2), "price_source": "special_order"}
            elif _pr.get("locked") and (_pr.get("product_id") or "") == product["id"]:
                unit_price = round(float(_pr["final_unit_price"]) * sell_factor, 2)
                special_meta = {"special_order_price": True, "special_order_number": _od.get("number", ""),
                                "cost_price": _pr.get("cost_price"), "margin_pct": _pr.get("margin_pct"),
                                "normal_price": round(base_sell_price * sell_factor, 2)}
        # §3-C — baris SAMPEL: harga master sample per induk (atau manual sales); harga
        # khusus/langganan tidak berlaku, dan unit dipaksa satuan dasar (panjang potongan).
        if getattr(item_in, "is_sample", False):
            if str(product.get("stage") or "").lower() in _smp.SAMPLE_BLOCKED_STAGES:
                raise HTTPException(status_code=400, detail={
                    "code": "SAMPLE_NOT_ALLOWED", "product_id": product.get("id"),
                    "message": f"'{product.get('name') or product.get('sku')}' adalah benang \u2014 tidak bisa dipesan sebagai sample."})
            sp = await _smp.resolve_sample_price(product, getattr(item_in, "sample_price", None), entity_id, customer["id"], item_in.quantity)
            if is_sample_order and sample_billing == "free":
                sp = {"price_per_unit": 0.0, "source": "sampel_gratis", "unit": product.get("base_unit") or "yard"}
            unit_price = round(float(sp["price_per_unit"]) * sell_factor, 2)
            appr_id = ""
            _kind = _smp.norm_kind(getattr(item_in, "sample_kind", "standard"))
            special_meta = {"is_sample": True, "sample_price_source": sp["source"], "sample_price_per_unit": sp["price_per_unit"],
                            "sample_kind": _kind, "cut_warehouse_id": (getattr(item_in, "cut_warehouse_id", "") or "").strip(),
                            "sample_limit": _smp.sample_limit_for(product, _kind)}
        if appr_id and appr_id != harga_toko.get("price_approval_id") and not special_meta and item_in.harga_dilihat is None:
            # Klien yang tidak mengirim harga yang dilihatnya: id harga khusus yang tidak berlaku lagi ditolak seperti dulu.
            if not await get_effective_special_price(entity_id, customer["id"], product["id"], jumlah_pesan.get(product["id"], 0.0), approval_id=appr_id):
                raise HTTPException(
                    status_code=400,
                    detail=f"Harga khusus untuk {product['name']} tidak berlaku (belum disetujui / kadaluarsa / qty di bawah minimum)",
                )
        if harga_toko.get("price_approval_id") and not special_meta:
            special_count += 1
            special_meta = {"price_approval_id": harga_toko["price_approval_id"], "special_price": True,
                            "normal_price": round(base_sell_price * sell_factor, 2)}
        if item_in.harga_dilihat is not None and not special_meta.get("special_order_number") and not (
                is_sample_order and sample_billing == "free") and rupiah(unit_price) != rupiah(item_in.harga_dilihat):   # hanya beda yang terlihat di layar
            berubah.append({"product_id": product["id"], "nama": product["name"], "sku": product["sku"], "unit": item_in.unit,
                            "lama": round(float(item_in.harga_dilihat), 2), "baru": unit_price,
                            "khusus_berakhir": bool(appr_id) and not harga_toko.get("price_approval_id")})
        raw_items.append({
            "product_id": product["id"], "sku": product["sku"], "product_name": product["name"],
            "quantity": item_in.quantity, "unit": item_in.unit, "price": unit_price,
            "discount_percent": 0,  # diskon manual dihapus — potongan hanya via Harga Khusus
            # FASE U — dua satuan. Mode "beli per roll" sudah memilih roll secara eksplisit,
            # jadi jumlah rollnya DIHITUNG dari pilihan itu (bukan diketik dua kali).
            **(await _dual.stamp(
                item_in,
                rolls=(len(item_in.roll_lines) if getattr(item_in, "purchase_mode", "qty") == "roll"
                       and getattr(item_in, "roll_lines", None) else None))),
            # F1b — SNAPSHOT asal harga (pelanggan / PT / global) supaya laporan & audit
            # bisa menjawab "harga ini dari mana" tanpa menebak.
            "price_source": ((entity_price_map.get(product["id"]) or {}).get("source", "global")
                             if not special_meta else ("special_approval" if special_meta.get("special_price") else special_meta.get("sample_price_source", "global"))),
            "price_record_id": (entity_price_map.get(product["id"]) or {}).get("record_id") or "",
            **({"required_grade": item_in.required_grade.strip()} if item_in.required_grade.strip() else {}),
        })
        acuan.append((product, entity_price_map.get(product["id"]) or {}, sell_factor, special_meta))
    # Term pembayaran: pilihan user → cara bayar tokonya → bawaan PT (PP-10, `cara_bayar_toko.bawaan`)
    term_code, termin_asal = (payload.payment_term_code or "").strip(), {"sumber": "dipilih", "catatan": ""}
    if not term_code:
        termin_asal = await _cbt.bawaan(customer, entity_id, khusus=bool(_od_own))
        term_code = termin_asal["code"]
    # Kiriman antrean luring dan checkout yang lama terbuka: termin atau PPN tokonya bisa sudah lain dari yang dilihat pemesannya.
    syarat_baru = None if payload.syarat_dilihat is None or (is_sample_order and sample_billing == "free") else await _cbt.beda_dilihat(
        payload.syarat_dilihat.model_dump(), entity_id, term_code, tax_mode == "non_ppn")
    if berubah or syarat_baru:   # sebelum nomor dan roll diambil: pesanan yang sama dikirim lagi sesudah yang baru disetujui pemesannya
        raise _sudah_berubah(berubah, syarat_baru)
    # KM-T1 (KM-01, K-23) — potret HARGA PEMBANDING di SEMUA baris (dulu `normal_price` hanya di baris harga khusus dan
    # berisi harga langganan): harga daftar PT (bila PT belum punya harga: harga umum), harga umum, dan batas bawah
    # `price_guard_service.floor_for` — per satuan jual, saat pesanan dibuat. Isian khusus baris menang.
    for baris, refs, a in zip(raw_items, await serempak(acuan, lambda a: _price_refs(entity_id, *a[:3])), acuan):
        baris.update({**refs, **a[3]})
    if _pesanan_bs:   # BSK — harga 0 pada Pesanan BS ditolak sebelum nomor diambil
        _bsp.periksa_harga(raw_items, products, await _bsp.nama_pt(entity_id))
    elif not is_sample_order:   # G1-I (X1-18) — barang tanpa harga jual tidak masuk pesanan
        from services import harga_pesanan
        await harga_pesanan.periksa(raw_items, entity_id)
    elif sample_billing == "paid":
        from services import harga_pesanan
        harga_pesanan.periksa_sample_berbayar(raw_items)
    number = await next_doc_number("sales_orders", "number", "SOS-" if is_sample_order else "SO-", entity_id=entity_id)
    customer_city = address.get("city") or customer.get("city") or ""
    from services.alamat_cetak import potret_tagih   # G2-A — alamat faktur saat pesanan dibuat
    # Fase 1B — pricing engine (diskon item/order + PPN, ikut PKP entitas). INVARIAN-SAFE.
    pricing = await compute_order_pricing(raw_items, entity_id, 0, tax_override=tax_mode or None,
                                          snapshot=_pajak.get("tax_snapshot"))
    items = pricing["items"]
    # Sub-fase 1.8 (UOM-safe, forward-compat 1.13): simpan base_unit + base_quantity per item.

    async def _wac(it: Dict[str, Any]) -> float:
        try:
            return float((await costing_service.wac_for_product(it["product_id"], entity_id=entity_id,
                                                                product=products.get(it["product_id"], {}))).get("wac") or 0)
        except Exception:  # noqa: BLE001 — tanpa WAC dipakai harga pokok barangnya
            return 0.0
    for it, cost in zip(items, await serempak(items, _wac)):
        prod = products.get(it.get("product_id"), {})
        it["base_unit"] = prod.get("base_unit", "meter")
        # Sub-fase 1.13 — base_quantity = qty dikonversi ke base unit (meter).
        it["base_quantity"] = to_base(prod, float(it.get("quantity", 0) or 0), it.get("unit", "meter"), fixed_factors)
        # EPIC2 — snapshot kategori produk ke SO line (basis laporan & insentif per kategori).
        it["category"] = prod.get("category", "")
        # FASE L — SNAPSHOT lini kerja. Sengaja disimpan di baris, bukan di-join ke
        # master saat dibaca: kalau lini produk dipindah besok, riwayat pesanan hari
        # ini tidak boleh ikut berpindah (POC L5).
        it["line_code"] = str(prod.get("line_code") or "").strip().lower()
        if _pesanan_bs:   # BSK — penanda mutu di setiap baris Pesanan BS (spec §6.6)
            it["quality_class"] = "bs"
        # P2-3 — snapshot cost-at-sale (per base unit) agar margin insentif STABIL
        # walau WAC/stok berubah kemudian. Prioritas: WAC saat ini → harga_pokok.
        if cost <= 0:
            cost = float(prod.get("harga_pokok") or 0)
        it["unit_cost"] = round(cost, 2)
    # KA-4 — potret aturan komisi (tarif artikel/varian/kategori + aturan harga PT) saat pesanan dibuat.
    await commission_rules.potret_pesanan(entity_id, items, products)
    # FASE G-0 — `inventory.min_cut_qty` DULU tombol palsu (0 consumer di kode). Sekarang
    # benar-benar menjaga: panjang potong di bawah minimum ditolak agar tidak lahir sisa
    # roll yang terlalu pendek untuk dijual.
    await _validate_min_cut([it for it in items if not it.get("is_sample")], entity_id)
    # REVISI SAMPEL — batas per baris: woven maks 5 yard, knitting maks 2 kg (pagar SERVER, bukan hanya UI).
    for it in items:
        if it.get("is_sample"):
            _smp.assert_sample_qty(products.get(it["product_id"], {}), float(it.get("base_quantity") or 0),
                                   it.get("sample_kind") or "standard")
    # FASE G-0 — `sales.allow_partial_shipment` DULU tidak dibaca kode mana pun (hanya muncul
    # sebagai NILAI string `shipment_policy`). Sekarang benar-benar mengikat: bila kebijakan
    # kirim-sebagian dimatikan, pesanan dipaksa berkebijakan kirim penuh.
    from services.config_resolver import value_of as _cfg_value
    _qc_mode = (payload.qc_request or "none").strip().lower()
    if _qc_mode not in ("none", "full", "sampling"):
        raise HTTPException(status_code=400, detail="Request QC harus: none, full, atau sampling.")
    _shipment_policy = (payload.shipment_policy or "allow_partial_shipment").strip()
    if not bool(await _cfg_value("sales.allow_partial_shipment", {"entity_id": entity_id})):
        _shipment_policy = "require_full_shipment"
    total_amount = pricing["total_amount"]            # GROSS = Σ subtotal (invarian)
    # FASE E-4 (E4.3) — syarat bayar BERLAPIS: override badan usaha menang atas global.
    # Tanpa ini pesanan CV Kanda Suka bisa memakai net_days milik baris global.
    from services import entity_master_service as _ems
    term = await _ems.resolve_row("payment-terms", term_code, entity_id)
    if not term:
        term = await _ems.resolve_row("payment-terms", term_code, entity_id, include_inactive=True)
        # G2-D — termin nonaktif tidak dipilih lagi untuk pesanan baru; pesanan lanjutan memakai termin pesanan asalnya.
        if term and (payload.payment_term_code or "").strip() and not lanjutan_berjalan():
            raise HTTPException(status_code=400, detail=(f"Termin “{term.get('name') or term_code}” sudah tidak dipakai. Pilih "
                                                         "termin lain."))
    if not term:   # G1-F (SSOT-10) — sama dengan PO: kode yang tidak dikenal dulu diam-diam menjadi tempo 30 hari
        raise HTTPException(status_code=400, detail=f"Termin pembayaran '{term_code}' tidak ada di master Syarat Bayar.")
    # Fase 1B — kebutuhan approval dinamis dari approval_rules (basis grand_total)
    appr = await evaluate_approval("sales_order", pricing["grand_total"], entity_id)
    # CR-T3 — titik periksa `pesanan_dibuat` (`ar.periksa_kredit_pesanan_dibuat`, bawaan menyala): satu mesin gerbang kredit
    # untuk PT pesanan (K-29), termin pesanan ikut dinilai (`allowed_term_codes`), izin kredit dan K-27 dihitung di sana.
    credit_gate = (_cg._kosong(_cg.PESANAN_DIBUAT, customer["id"], entity_id, term_code) if is_sample_order else
                   await _cg.evaluate(customer_id=customer["id"], entity_id=entity_id, checkpoint=_cg.PESANAN_DIBUAT,
                                      order_amount=pricing["grand_total"], term_code=term_code, actor=actor))
    if is_sample_order:
        # Sample: bukan persetujuan nilai/kredit manajer — gerbangnya PEMBAYARAN (bila berbayar),
        # diputus Finance/Admin Sample, lalu Admin Sample meneruskan ke gudang.
        appr = {"requires_approval": False, "required_role": ""}
    elif credit_gate["result"] == _cg.TOLAK:
        raise HTTPException(status_code=400, detail={
            "code": "TERM_NOT_ALLOWED", "reasons": _cg.ringkas(credit_gate)["reasons"],
            "message": _cg.alasan_utama(credit_gate)})
    elif credit_gate["result"] == _cg.TAHAN:
        # Trial 22 Okt (E3, keputusan pemilik "Blokir, kecuali ACC Manajer") — pelanggan lewat batas / diblokir karena
        # belum bayar TIDAK bisa membeli; jalan keluarnya izin kredit yang disetujui SEBELUM checkout. CR-T3 — satu
        # dokumen `credit_gate_rejections` (isi permintaan + potret eksposur) per penolakan.
        rej = await _cg.record_rejection(result=credit_gate, customer=customer, entity_id=entity_id, actor=actor,
                                         amount=pricing["grand_total"], term_code=term_code,
                                         payload_snapshot=payload.model_dump())
        raise HTTPException(status_code=409, detail={
            "code": "CREDIT_BLOCKED", "reasons": [{"code": r["code"], "message": r["message"]}
                                                  for r in credit_gate["reasons"] if r["result"] in ("tahan", "tolak")],
            "rejection_id": rej["id"],
            "message": (f"Kredit {customer.get('name', 'pelanggan')} tertahan — pesanan tidak bisa dibuat. Ajukan izin "
                        "kredit dulu; setelah disetujui, ulangi checkout.")})
    # Trial 22 Okt (E10) — harga khusus per baris dari checkout wajib beralasan (diputus Manajer).
    from services.harga_pesanan import harga_khusus
    for _it in payload.items:
        if _it.requested_price and not _it.is_sample and not (_it.special_price_reason or "").strip():
            raise HTTPException(status_code=400, detail="Alasan wajib diisi untuk setiap permintaan harga khusus.")
        if _it.requested_price and not _it.is_sample:   # G1-I — diperiksa sebelum pesanannya jadi
            harga_khusus(_it.requested_price)
    # G3-C (M39 a) — mengetik harga (harga khusus, harga sample) butuh izin LIHAT harga jual: tanpa harga pembanding
    # orang tidak bisa menawar. Membuat pesanan dengan harga otomatis tetap boleh (07 §4.3).
    if any((_it.requested_price and not _it.is_sample) or getattr(_it, "sample_price", None) is not None
           for _it in payload.items):
        from services.nominal import wajib_lihat
        await wajib_lihat(actor, "harga_jual", "mengajukan harga khusus atau mengetik harga sample")
    order_id = _warisan.get("id") or new_id("so")
    # Sub-fase 1.7 — resolve allocation policy (system→customer→order override)
    alloc_policy = await get_allocation_policy(entity_id, customer)
    # UAT 24 Okt (P9.6) + G1-D — alokasi roll: KOTA pesanan dulu (ambil sendiri: hanya kota itu), lalu kota cadangan;
    # umur lot menentukan di dalam satu kota.
    tempat = await _tempat_pesanan(payload, actor, entity_id)
    rencana = await _rk.susun([m.model_dump() for m in payload.rencana_kirim], customer=customer, items=items,
                              entity_id=entity_id, kota=tempat["city"], site_id=tempat["site_id"], actor=actor,
                              lanjutan=lanjutan_berjalan()) if payload.rencana_kirim else []   # G4-A — sebelum roll dipegang
    alloc_policy = {**(alloc_policy or {}), **ap.tempat(tempat["city"], tempat["site_id"], fulfillment_method,
                                                        _rk.tempat_barang(rencana))}
    # SALES REVAMP V2 — peta item mode "Beli per Roll" (pilihan roll eksplisit) per produk.
    roll_mode_map: Dict[str, List[Dict[str, Any]]] = {}
    rounding_map: Dict[str, Dict[str, Any]] = {}
    for it_in in payload.items:
        if getattr(it_in, "purchase_mode", "qty") == "roll" and getattr(it_in, "roll_lines", None):
            roll_mode_map[it_in.product_id] = [rl.model_dump() for rl in it_in.roll_lines]
            rounding_map[it_in.product_id] = await _assert_roll_rounding(it_in, actor)
    # KONFIG `allocation.roll_pick_sales` — bila dimatikan, role SALES tidak boleh memilih
    # roll saat checkout (mode qty tetap jalan, FEFO otomatis); pemilihan roll menjadi hak
    # Admin Sales lewat "Ganti Roll" di detail pesanan. Pagar SERVER, bukan hanya UI.
    if (roll_mode_map and not _pesanan_bs   # BSK — Pesanan BS: karung wajib dipilih, pengaturan ini tidak berlaku
            and category_of(actor.get("role")) == "sales" and not alloc_policy.get("roll_pick_sales", True)):
        raise HTTPException(
            status_code=400,
            detail="Pemilihan roll saat checkout sedang dinonaktifkan untuk sales. "
                   "Pesan per jumlah (yard) — roll dipilih otomatis (FEFO), dan Admin Sales "
                   "dapat menggantinya bila perlu.")
    # G1-D — satu gerbang lot: toko "wajib satu lot" → 409 berpilihan bila tidak ada satu lot yang cukup; "utamakan satu
    # lot" → 409 konfirmasi campur (perilaku lama). Pencadangan di bawah memakai konteks yang sama.
    lot_ctx = ap.dari_checkout(
        order_id=order_id, entity_id=entity_id, customer_id=payload.customer_id, kota_pelanggan=customer_city,
        kebijakan=alloc_policy,
        grade_wajib={it["product_id"]: ("BS" if _pesanan_bs else it.get("required_grade", "")) for it in items})   # BSK
    lot_pilihan = await lot_checkout.gerbang(lot_ctx, items, payload, per_roll=roll_mode_map, hanya_stok=stock_only_pids)
    # CR-T3 — izin kredit yang melepas tahan dipakai SEKARANG (pembaruan bersyarat sisa + masa berlaku): dua pesanan
    # bersamaan atas satu izin pelanggan → satu lolos, satu 409. Gagal sesudah ini → pemakaian dikembalikan.
    izin_dipakai = ""
    # G7-T (UANG-08) — niat ditulis sebelum izin kredit & roll dipegang. Mati sebelum pesanan tersimpan → pelanjut melepas
    # keduanya; mati sesudahnya → pelanjut menyusulkan pengajuan harga khususnya.
    _n = await _niat.mulai("sales_order", order_id, entity_id=entity_id, number=number, actor=actor, kunci=_kunci,
                           amount=float(pricing["grand_total"]), isi={
                               **(_warisan.get("niat") or {}),
                               "izin": (credit_gate.get("override") or {}).get("id") or "",
                               "harga_khusus": _sps.diminta(payload.items)})
    if (credit_gate.get("override") or {}).get("id") and not credit_gate.get("override_used_before"):
        if not await _cg.use_override(credit_gate["override"]["id"], order_id, pricing["grand_total"], number):
            rej = await _cg.record_rejection(result={**credit_gate, "result": _cg.TAHAN}, customer=customer,
                                             entity_id=entity_id, actor=actor, amount=pricing["grand_total"],
                                             term_code=term_code, payload_snapshot=payload.model_dump())
            await _niat.tutup(_n, batal=True)
            raise HTTPException(status_code=409, detail={
                "code": "CREDIT_BLOCKED", "rejection_id": rej["id"],
                "reasons": [{"code": "IZIN_HABIS", "message": "Izin kredit pelanggan ini baru saja habis dipakai pesanan lain."}],
                "message": f"Kredit {customer.get('name', 'pelanggan')} tertahan — izin kredit sudah habis dipakai."})
        izin_dipakai = credit_gate["override"]["id"]
    # Multi-item reservation di LEVEL ROLL (owner-scoped = entitas penjual; KN_15)
    # Sub-fase 1.6 — bila allow_backorder: reservasi parsial + sisa jadi backorder.
    all_allocations: List[Dict[str, Any]] = []
    backorders: List[Dict[str, Any]] = []
    created_transfer_ids: List[str] = []   # SALES REVAMP V2 — transfer antar-entitas auto (1.b)
    total_pending_ic = 0.0                  # qty menunggu transfer antar-entitas (cross)
    is_split = False
    has_backorder = False
    has_mixed_lot = False
    has_sample = False
    makloon_overlaps: List[Dict[str, Any]] = []   # W2-REQ-07 — baris yang memakai stok cadangan makloon
    warehouses_map = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(200)}
    # ── Mode "qty" (per yard, FEFO auto) — roll tiap barang dicadangkan bersamaan (G5-D); dua baris barang yang sama tetap
    # bergiliran. Pembagian antar-barang tidak saling memengaruhi, jadi hasilnya sama dengan satu per satu. ──
    otomatis = [it for it in items if not it.get("is_sample") and it["product_id"] not in roll_mode_map]

    async def _cadangkan_otomatis(it: Dict[str, Any]):
        pid = it["product_id"]
        return await ap.cadangkan(
            lot_ctx, pid, it["base_quantity"], campur=lot_pilihan.campur, tunggu=ap.PENUH if versi.tunggu(pid) else lot_pilihan.tunggu(pid),
            sebagian=(payload.allow_backorder or lot_pilihan.sisa_menunggu(pid) or versi.sisa_menunggu(pid)) and pid not in stock_only_pids,
            makloon_override=payload.confirm_makloon_override, makloon_prompt=True)
    di_roll = ""   # VP-3 — yang ditolak roll pilihan orang: sebabnya sendiri yang tampil, bukan pertanyaan versi
    try:
        dicadangkan = iter(await serempak_per(otomatis, lambda it: it["product_id"], _cadangkan_otomatis))
        for item in items:
            # ── §3-C Sample — TANPA reservasi FEFO: gudang memotong dari roll yang dipindai ──
            if item.get("is_sample"):
                from services import sample_sale_service as _smp
                await _smp.annotate_sample_line(item, entity_id)
                has_sample = True
                continue
            # ── SALES REVAMP V2 — Mode "Beli per Roll" (pilihan roll eksplisit) ──
            if item["product_id"] in roll_mode_map:
                di_roll = item["product_id"]
                rr = await _reserve_roll_mode_item(
                    order_id, item["product_id"], roll_mode_map[item["product_id"]],
                    entity_id, actor["name"], warehouses_map, products,
                    policy=alloc_policy, makloon_override=payload.confirm_makloon_override,
                    ctx=lot_ctx, campur=lot_pilihan.campur,
                )
                di_roll = ""
                allocs = rr["allocations"]
                if rr.get("makloon_overlap_qty", 0) > 0.01:
                    item["makloon_overlap_qty"] = rr["makloon_overlap_qty"]
                    makloon_overlaps.append(item)
                created_transfer_ids.extend(rr["transfer_ids"])
                reserved_qty = round(float(rr["reserved_qty"]), 2)
                pending_ic = round(float(rr["pending_qty"]), 2)
                total_pending_ic += pending_ic
                item["reserved_qty"] = reserved_qty
                item["purchase_mode"] = "roll"
                item["roll_lines"] = roll_mode_map[item["product_id"]]
                item["roll_rounding"] = rounding_map[item["product_id"]]
                item["intercompany"] = rr["intercompany"]
                item["intercompany_pending_qty"] = pending_ic
                item["linked_transfer_ids"] = rr["transfer_ids"]
                if rr.get("proposals"):
                    item["fulfillment_proposal"] = rr["proposals"]
                backorder_qty = round(float(item["base_quantity"]) - reserved_qty - pending_ic, 2)
                if backorder_qty < 0.01:
                    backorder_qty = 0.0
                item["backorder_qty"] = backorder_qty
                if len(allocs) > 1:
                    is_split = True
                item_lots = {l for a in allocs for l in (a.get("lots") or []) if l}
                if len(item_lots) > 1:
                    has_mixed_lot = True
                ikat = baris_pesanan.tanda(items, item)
                all_allocations.extend({**a, **ikat} for a in allocs)
                if backorder_qty > 0.01:
                    has_backorder = True
                    backorders.append(ap.baris_kekurangan(item, entity_id, customer_city, reserved_qty, backorder_qty, ikat))
                continue
            pid = item["product_id"]
            allocs, lot_info = next(dicadangkan)
            reserved_qty = round(sum(float(a.get("quantity", 0) or 0) for a in allocs), 2)
            mk_overlap = round(sum(float(a.get("makloon_overlap_qty", 0) or 0) for a in allocs), 2)
            if mk_overlap > 0.01:
                item["makloon_overlap_qty"] = mk_overlap
                makloon_overlaps.append(item)
            backorder_qty = round(float(item["base_quantity"]) - reserved_qty, 2)
            if backorder_qty < 0.01:
                backorder_qty = 0.0
            # Anotasi fulfillment per baris (Sub-fase 1.6)
            item["reserved_qty"] = reserved_qty
            item["backorder_qty"] = backorder_qty
            if len(allocs) > 1:
                is_split = True
            item_lots = {l for a in allocs for l in (a.get("lots") or []) if l}
            if len(item_lots) > 1:
                has_mixed_lot = True
            ikat = baris_pesanan.tanda(items, item)   # P1-G — barang yang sama di beberapa baris
            all_allocations.extend({**a, **ikat} for a in allocs)
            if backorder_qty > 0.01:
                has_backorder = True
                tahan = ap.tahanan_lot(lot_info)
                penanda = ({"lot_wait": True, "versi_wait": True} if versi.tunggu(pid) else {"lot_wait": True} if lot_pilihan.tunggu(pid)
                           else {"lot_hold": tahan} if tahan else {})
                backorders.append(ap.baris_kekurangan(item, entity_id, customer_city, reserved_qty, backorder_qty, {**penanda, **ikat}))
        await versi.periksa_hasil(items)   # didahului orang di antara pemeriksaan dan pencadangan → tanya lagi
        await versi_warna.tandai_baris(items, versi.setuju)
        lot_approvals = await lot_checkout.catat_persetujuan(lot_ctx, lot_pilihan, items, roll_mode_map, actor)
    except HTTPException as sebab:
        await release_order_rolls(order_id)
        for _tid in created_transfer_ids:
            await _release_rolls_by_ref_id(_tid)
        await _rollback_created_transfers(created_transfer_ids)
        if izin_dipakai:
            await _cg.release_use(izin_dipakai, order_id)   # CR-T3 — pesanan tidak lahir: izin dikembalikan
        await _niat.tutup(_n, batal=True)
        await versi.tanya_lagi(items, sebab, di_roll)   # VP-3 — versi warna ini baru saja habis diambil pesanan lain
        raise
    except Exception as e:
        await release_order_rolls(order_id)
        for _tid in created_transfer_ids:
            await _release_rolls_by_ref_id(_tid)
        await _rollback_created_transfers(created_transfer_ids)
        if izin_dipakai:
            await _cg.release_use(izin_dipakai, order_id)
        await _niat.tutup(_n, batal=True)
        raise HTTPException(status_code=500, detail=str(e))
    from services.inventory_service import reservation_expires_at   # KF-T7 — masa reservasi PT pesanan (pengaturan)
    expires = (await reservation_expires_at(entity_id)).isoformat()
    # Status awal (Sub-fase 1.6.1 — decouple status & backorder):
    #   - reserved      : ada porsi ter-reservasi / menunggu transfer antar-entitas
    #   - waiting_stock : 0 reserved (pure backorder — menunggu stok masuk)
    #   - draft         : tidak ada apa-apa
    total_reserved = round(sum(float(it.get("reserved_qty", 0) or 0) for it in items), 2)
    # §3-C — baris sample menunggu potong gudang (bukan backorder): pesanan boleh lanjut
    # ke persetujuan/konfirmasi seperti pesanan ter-reservasi.
    if total_reserved > 0.01 or total_pending_ic > 0.01 or has_sample:
        initial_status = "reserved"
    elif has_backorder:
        initial_status = "waiting_stock"
    else:
        initial_status = "draft"
    if is_sample_order:
        # Gratis → langsung ke meja Admin Sample (siap diteruskan ke gudang);
        # berbayar → menunggu persetujuan pembayaran Finance/Admin Sample.
        initial_status = "waiting_approval" if sample_billing == "paid" else "approved"
    # F5 — Unified Approval SSOT: kumpulkan pending_approvals (nilai + kredit) saat create.
    settings_eff = await get_effective_settings(entity_id)
    require_val = so_approvals.require_validation_default(settings_eff) and not is_sample_order
    pending_approvals: List[Dict[str, Any]] = []
    if is_sample_order and sample_billing == "paid":
        pending_approvals.append(so_approvals.make_approval(
            "pembayaran_sampel", required_role="finance",
            reason=f"Sample berbayar {rupiah(pricing['grand_total'])} — pembayaran perlu disetujui Finance/Admin Sample.",
            requested_by=actor["name"], requested_by_id=actor["id"], amount=pricing["grand_total"],
        ))
    if appr["requires_approval"]:
        pending_approvals.append(so_approvals.make_approval(
            "nilai", required_role=appr["required_role"] or "manager",
            reason=f"Nilai order {rupiah(pricing['grand_total'])} memerlukan persetujuan.",
            requested_by=actor["name"], requested_by_id=actor["id"],
            amount=pricing["grand_total"],
        ))
    if makloon_overlaps:
        pending_approvals.append(so_approvals.make_approval(
            "makloon", required_role="manager",
            reason="Memakai stok yang dicadangkan untuk makloon: " + "; ".join(
                f"{it.get('product_name') or it.get('sku') or it['product_id']} {it['makloon_overlap_qty']:g}"
                for it in makloon_overlaps),
            requested_by=actor["name"], requested_by_id=actor["id"], amount=pricing["grand_total"],
        ))
    _afields = so_approvals.approval_fields(
        {"pending_approvals": pending_approvals, "required_approval_role": appr["required_role"]},
        require_validation=require_val,
    )
    order = {
        "id": order_id, "number": number, "status": initial_status,
        "entity_id": entity_id,
        "customer_id": customer["id"], "customer_name": customer["name"],
        "customer_city": customer.get("city") or address.get("city"),
        "shipping_address": address, "shipping_address_id": address.get("id") or payload.shipping_address_id,
        "shipping_city": address.get("city") or customer.get("city"), "billing_address": potret_tagih(customer),
        "items": items, "allocations": all_allocations, "total_amount": total_amount,
        # FASE L — turunan dari baris (bukan diketik): dipakai chip penyaring lini &
        # papan PO. Dihitung sekali di sini supaya daftar tidak perlu membongkar items.
        "line_codes": sorted({str(it.get("line_code") or "").strip().lower()
                              for it in items if (it.get("line_code") or "").strip()}),
        # Fase 1B — breakdown diskon + pajak (field terpisah; invarian total_amount tetap GROSS)
        "items_discount_total": pricing["items_discount_total"],
        "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"],
        "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"], "dpp_nilai_lain": pricing.get("dpp_nilai_lain", False),
        "effective_rate": pricing.get("effective_rate", pricing["ppn_rate"]),
        "ppn_rate": pricing["ppn_rate"], "ppn_mode": pricing["ppn_mode"],
        "is_pkp": pricing["is_pkp"], "ppn_amount": pricing["ppn_amount"],
        "grand_total": pricing["grand_total"],
        # F6 — Faktur Pajak per-order + mode pajak efektif (ikut entitas atau override)
        "needs_tax_invoice": bool(getattr(payload, "needs_tax_invoice", False)),
        "tax_override": tax_mode,
        "tax_override_reason": pajak["tax_override_reason"],   # PK-45 (K-33) — terisi hanya bila tax_override == "non_ppn"
        # TX-T1 — pembuat pesanan tanpa PPN (melengkapi alasan PK-45) + potret aturan pajak saat pesanan dibuat (D3;
        # tidak pernah dihitung ulang — override/amandemen menghitung ulang DARI potret ini).
        "tax_override_by": pajak["tax_override_by"], "tax_source": pajak.get("tax_source") or "",   # PP-10 — kartu_toko · pesanan · pt
        "tax_snapshot": pricing["tax_snapshot"],
        "tax_mode": "non_ppn" if not pricing["is_pkp"] else "ppn",
        # Term pembayaran
        "payment_term_code": term_code,
        "payment_term_name": term.get("name", term_code),
        # G1-F (SSOT-10) — potret hari termin saat pesanan dibuat: jatuh tempo tidak bergeser bila master berubah
        "payment_term_days": _ems.hari_termin_dari(term),
        "payment_term_source": termin_asal["sumber"], "payment_term_note": termin_asal["catatan"],   # PP-10 — dari mana terminnya
        "payment_status": "pending",
        # PM-T2 — cara bayar, rekening tujuan + potretnya (D3); kode bayar lahir saat pesanan bayar-dulu dikonfirmasi.
        **tujuan_bayar, "payment_code": "",
        # KN_17 — snapshot kredit saat order + flag warning + izin kredit yang dipakai. CR-T3 — potret hasil gerbang
        # (`credit_gate_at_order`, D3), `pay_before_ship` (K-27: termin bayar dulu untuk pelanggan yang sedang ditahan).
        "credit_status_at_order": {"tahan": "blocked", "tolak": "blocked", "peringatan": "warning"}.get(
            credit_gate.get("raw_result") or "", "active"),
        "credit_warning": credit_gate.get("raw_result") == _cg.PERINGATAN,
        "credit_hold": False,   # Trial 22 Okt (E3) — kredit tertahan ditolak sebelum SO lahir; "Tahan kredit" = titik lain
        "credit_override_id": izin_dipakai,
        "credit_override_used": ({"id": izin_dipakai, "amount": round(float(pricing["grand_total"]), 2),
                                  "reason_label": (credit_gate.get("override") or {}).get("reason_label", ""),
                                  "decided_by": (credit_gate.get("override") or {}).get("decided_by", "")}
                                 if izin_dipakai else None),
        "pay_before_ship": bool(credit_gate.get("pay_before_ship")),
        "credit_gate_at_order": _cg.ringkas(credit_gate) if credit_gate.get("checked") else None,
        "credit_hold_history": [],
        # F5 — Unified Approval SSOT (nilai | kredit | special_price)
        "pending_approvals": pending_approvals,
        # Approval (dinamis dari approval_rules + validasi admin wajib)
        "approval_required": _afields["approval_required"],
        "required_approval_role": _afields["required_approval_role"],
        "approval_amount": pricing["grand_total"],
        "is_split_warehouse": is_split, "sales_name": payload.sales_name,
        # SALES REVAMP V2 → REVISI: tim sales (PIC + co-sales + split) di-set PER ORDER dari
        # checkout (payload.sales_team, tervalidasi). Bila kosong → fallback WARISAN customer.
        "sales_team": _tim_sales,   # KF-T7 — batas anggota tim per PT pesanan; G2-B — berizin & anggota diperiksa
        # EPIC6 — link eksplisit asal Special Order (bila order dikonversi dari OD).
        "source_special_order_id": (getattr(payload, "source_special_order_id", "") or "").strip() or None,
        "shipment_policy": _shipment_policy,
        # L05 LN-050-T01 — permintaan QC dari checkout; dispatch menunggu QC lulus bila diminta.
        "qc_request": ({"mode": _qc_mode, "sample_pct": float(payload.qc_sample_pct or 10), "status": "required",
                        "requested_by": actor.get("name", ""), "requested_at": now_iso()}
                       if _qc_mode != "none" else {"mode": "none", "status": "not_required"}),
        # Order Pengambilan (pickup) — metode pemenuhan + tanggal ambil (hold picking s/d tgl).
        "fulfillment_method": (getattr(payload, "fulfillment_method", "kirim") or "kirim").strip().lower(),
        # G1-D — kota pilihan sales + satu lokasi bila sudah pasti (tempat ambil / kota berlokasi tunggal / klien lama).
        "fulfillment_city": tempat["city"], "fulfillment_site_id": tempat["site_id"],
        "pickup_date": (getattr(payload, "pickup_date", "") or "").strip(),
        # F-SHIP — request tanggal pengiriman (opsional; hanya relevan utk metode 'kirim').
        "delivery_date": delivery_date if fulfillment_method == "kirim" else "",
        "rencana_kirim": rencana, "rencana_versi": 1 if rencana else 0,   # G4-A — kosong = satu kiriman dari kepala pesanan
        "reservation_expires_at": expires,
        # Sub-fase 1.6 — backorder lifecycle
        "allow_backorder": payload.allow_backorder,
        "has_backorder": has_backorder,
        "backorders": backorders,
        # Sub-fase 1.7 — allocation policy snapshot + mixed-lot flag (CLARITY/audit)
        "allocation_policy": {
            "mode": alloc_policy.get("mode"),
            "lot_mode": alloc_policy.get("lot_mode"),
            "lot_selection": alloc_policy.get("lot_selection"),
            "location_pref": alloc_policy.get("location_pref"),
        },
        "has_mixed_lot": has_mixed_lot,
        "lot_approvals": lot_approvals,   # G1-D — toko setuju lot berbeda: siapa di toko, siapa yang mencatat, kapan
        **versi.isi_pesanan(),   # VP-3 — toko setuju campur versi warna
        # §3-C — ada baris "Jual sebagai sample" (permintaan potong ke gudang saat confirmed)
        "has_sample": has_sample,
        "catalogue": catalogue_doc,   # L06 LN-060 — komponen dasar & soft disimpan TERPISAH
        # REVISI SAMPEL — jenis pesanan & skema bayar sample (nomor SMP-, meja Admin Sample).
        "order_type": order_type,
        "sample_billing": sample_billing if is_sample_order else "",
        "sample_payment_status": ("awaiting_approval" if sample_billing == "paid" else "not_required") if is_sample_order else "",
        # PR-T4 — kategori kerja "sales": pesanan buatannya memakai dirinya sebagai sales. G2-B (KB-0, D-09/M33) — kini
        # penerima komisi (izin `commission_earner.receive`), bukan kategori peran: walk-in oleh penerima komisi = miliknya.
        "created_by": actor.get("id"), "sales_id": actor.get("id") if _penerima_komisi else None,
        # SALES REVAMP V2 — transfer antar-entitas auto (Beli per Roll lintas-entitas, 1.b)
        "linked_transfer_ids": created_transfer_ids,
        "intercompany_pending_qty": round(total_pending_ic, 2),
        "created_at": now_iso(), "updated_at": now_iso()
    }
    # F4 — derive stage + sub_status (SSOT 2-level) dari status awal + konteks backorder/approval.
    order.update(stage_fields(order))
    from services import masa_tahan
    order.update(await masa_tahan.ubahan({}, order))   # PP-28 (C32) — yang lahir menunggu keputusan manajer ditahan lebih lama
    # KN-E01 — nama sales diisi SERVER (PIC tim → user login), bukan dari payload.
    _pic = next((m for m in (order.get("sales_team") or []) if m.get("role") == "pic"), None)
    order["sales_name"] = ((_pic or {}).get("name") or actor.get("name") or "").strip()
    # KM-T1 (KM-03, K-21) — pemilik angka penjualan DIPOTRET saat pesanan dibuat (satu aturan atribusi: tim → sales
    # pesanan → pembuat ber-kategori sales → penanggung jawab pelanggan). Fakta insentif & analitik membaca potret ini,
    # jadi serah-terima pelanggan sesudahnya tidak memindahkan pesanan lama.
    from services.analytics_facts import attribute_sales as _attribute_sales
    # G2-B (KB-0, D-09/M33) — pembuat hanya ikut atribusi bila penerima komisi; selain itu pesanan tanpa tim dan tanpa
    # sales pelanggan = "Tanpa sales" (house account: tidak berkomisi, tidak masuk omzet siapa pun).
    order["sales_attribution"] = [{"sales_id": sid, "split": round(sp, 6)} for sid, sp in _attribute_sales(
        order, customer, {actor.get("id") or "": actor} if _penerima_komisi else {}, "team_split")]
    if _pesanan_bs:   # BSK — penanda Pesanan BS (spec §6.6); tanpa field = pesanan reguler
        order["quality_class"] = "bs"
    order.update(_warisan.get("isi") or {})
    await db.sales_orders.insert_one(order)
    from services import roll_ditolak_pesanan as _rdt   # G3-C — roll yang ditolak tepat sebelum pesanannya tersimpan
    await _rdt.susulkan([order_id])
    pasokan = await ap.ikat_kedatangan(order)   # G5-B — yang benar-benar terikat; sisanya Pending "belum ada pasokan"
    await customer_balance_service.refresh_safe(order["customer_id"], order["entity_id"])   # PLG-T6
    if any(it.get("sample_cut_status") == "awaiting_internal" for it in order["items"]):
        from services import sample_sale_service as _smpi   # L06 LN-061-T01 — ownership dulu
        await _smpi.request_internal_supply(order, actor)
    # FASE G-4 — pesanan yang lahir dari Special Order menaut ke sumbernya (dua arah).
    if order.get("source_special_order_id"):
        from services import doc_refs_service as _refs
        await _refs.safe_link(("sales_order", order_id),
                              ("special_order", order["source_special_order_id"]),
                              "parent", note="berasal dari Special Order")
    # CR-T3 — izin kredit sudah dipakai SEBELUM reservasi (`credit_gate.use_override`, bersyarat); jalur "consumed" lama
    # (sekali pakai tanpa syarat sisa) dihapus.
    # Trial 22 Okt (E10) — harga khusus dari checkout = lingkup PESANAN INI: terikat SO sejak lahir.
    sp_lines = _sps.diminta(payload.items)
    if sp_lines:
        order = await _sps.attach_checkout_requests(order_id, sp_lines, actor) or order
    await _niat.tutup(_n)
    await audit(actor["name"], "order_created", "sales_order", order["id"], {
        "number": order["number"], "customer": customer["name"], "total_amount": total_amount,
        "grand_total": pricing["grand_total"], "ppn_amount": pricing["ppn_amount"],
        "discount_total": pricing["discount_total"], "payment_term": term_code,
        "payment_method": tujuan_bayar["payment_method_code"],
        "receiving_account_id": tujuan_bayar["receiving_account_id"],
        "approval_required": appr["requires_approval"], "required_role": appr["required_role"],
        "has_backorder": has_backorder,
        "backorder_lines": len(backorders),
        "special_price_lines": special_count,
        **({"tax_override": tax_mode, "tax_override_reason": pajak["tax_override_reason"],
            "tax_override_by": order["tax_override_by"]} if tax_mode else {}),
    })
    return {**strip_cost_fields(safe_doc(order), actor.get("role")), "pasokan": pasokan}


@router.get("/sales-orders/{order_id}")
async def get_order(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    await pastikan_akses(order, "sales_orders", await entity_ctx(request))  # S#074 IDOR
    # FASE E-8 (E8.4 · US11) — pagar PEMILIK. Tanpa ini pembatasan daftar hanya kosmetik:
    # nomor pesanan mudah diterka (`SO-0009`) dan detail pesanan rekan (termasuk harga
    # negosiasinya) tetap bisa dibuka langsung lewat URL/API. G2-B (O1-6) — + penanggung jawab tagih.
    await sales_ownership.assert_may_open_tagih(order, actor)
    doc = strip_cost_fields(_norm_backorder(order), actor.get("role"))
    # FASE E-9 (E9.2 · US24) — kalau kekurangannya diurus lewat pembelian internal,
    # layar pesanan HARUS menyebut dari PT mana & lewat dokumen apa. Sebelum ini
    # tidak ada jejaknya sama sekali, jadi Admin Sales tidak tahu barangnya sedang
    # di jalan dan bisa menerbitkan permintaan beli kedua.
    try:
        from services import interco_service as _ics
        doc["interco_supply"] = await _ics.supply_for_order(
            order_id, order.get("entity_id", ""))
    except Exception as exc:  # noqa: BLE001 — pelengkap jejak, bukan syarat buka pesanan
        logging.getLogger(__name__).warning(
            "E9.2 janji pasokan antar-PT gagal dimuat utk order %s: %s", order_id, exc)
        doc["interco_supply"] = []
    from services.pasokan_bebas import pasokan_pesanan
    from services.masa_tahan import tercatat
    doc["tahan"] = tercatat(order)   # PP-28 — sudah berapa kali dan sejak kapan stoknya ditahan pesanan ini
    doc["pasokan"] = await pasokan_pesanan(order)   # G5-B — Pending: dari kedatangan mana, dan yang belum ada pasokannya
    return doc


@router.post("/sales-orders/{order_id}/credit-recheck")
async def credit_recheck(order_id: str, request: Request) -> Dict[str, Any]:
    """CR-T3 — "Periksa ulang kredit": pesanan yang ditahan diperiksa ulang (sakelar titik diabaikan); lolos → tahanan
    dilepas (izin kredit yang melepas dipakai). Pesanan tidak ditahan → hasil penilaian saja."""
    actor = await require_permission(request, "order", "update")
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    assert_entity_access(order, "sales_orders", await entity_ctx(request))
    sales_ownership.assert_may_open(order, actor)
    if order.get("credit_hold"):
        res = await _cg.recheck_order(order, actor, f"Periksa ulang kredit oleh {actor.get('name', '')}")
    else:
        res = {**await _cg.evaluate(customer_id=order.get("customer_id", ""), entity_id=order.get("entity_id", ""),
                                    checkpoint=_cg.PERIKSA_ULANG, order=order, actor=actor), "released": False}
    return {"released": bool(res.get("released")), "result": res["result"], "message": _cg.alasan_utama(res),
            "gate": _cg.ringkas(res),
            "order": strip_cost_fields(safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0})),
                                       actor.get("role"))}
