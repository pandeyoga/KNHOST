"""L11 lanjutan — dataset tambahan: analitik Finance (LN-111), rapor staf (LN-112), dan pemetaan sisa koleksi bisnis."""
from typing import Any, Dict, List

from services import retur_tanpa_harga
from services.ar_aging_service import IZIN_BACA as IZIN_UMUR_PIUTANG
from services.credit_note_service import SUMBER_RETUR
from services.definisi_penjualan import NILAI_BARIS, NILAI_PESANAN, RASIO_BARIS, saring_pesanan
from services.export_registry import C, CUSTOMER_JOIN, ENTITY_JOIN, J, PRODUCT_JOIN, WAREHOUSE_JOIN

_T = {"s": "string", "n": "number", "m": "money", "d": "date", "t": "datetime", "b": "bool"}


def cols(spec: str) -> List[Dict[str, Any]]:
    """`key:Label:tipe:jalur` dipisah `|`; tipe s/n/m/d/t/b (bawaan s); `jalur` = tempatnya di dokumen bila berbeda dari `key`."""
    out = []
    for part in spec.split("|"):
        k, label, *t = part.strip().split(":")
        out.append(C(k, label, _T[t[0] if t else "s"], path=t[1] if len(t) > 1 else None))
    return out


def S(id: str, label: str, group: str, coll: str, perm: tuple, spec: str, date: str = "created_at:Tanggal dibuat:t",
      joins=None, extra=None, **kw) -> Dict[str, Any]:
    """`extra` (FIX-4) = kolom C() lengkap (jalur bersarang, kolom saringan `default=False`) di belakang `spec`."""
    return {"id": id, "label": label, "group": group, "collection": coll, "grain": kw.pop("grain", f"1 baris = 1 {label.lower()}"),
            "key": kw.pop("key", "id"), "perm": perm, "date_fields": cols(date) if date else [],
            "columns": (cols(spec) if spec else []) + list(extra or []),
            "joins": joins if joins is not None else [ENTITY_JOIN()], **kw}


#: STOK-1 — isi unduhan saldo stok (`papan_stok.isi_unduhan`). Kunci lama dipertahankan supaya templat unduhan yang tersimpan tetap jalan.
KOLOM_SALDO = (
    ("on_hand_rolls", "Ada di gudang (roll)"), ("on_hand_qty", "Ada di gudang"), ("roll_count", "Tersedia (roll)"), ("available_qty", "Tersedia"),
    ("committed_rolls", "Dipesan (roll)"), ("committed_qty", "Dipesan"), ("keep_rolls", "Keep (roll)"), ("keep_qty", "Keep"),
    ("disisihkan_rolls", "Disisihkan (roll)"), ("disisihkan_qty", "Disisihkan"), ("hold_rolls", "Belum bisa dipakai (roll)"), ("hold_qty", "Belum bisa dipakai"),
    ("damaged_qty", "Rusak"), ("in_transit_rolls", "Di jalan ke gudang ini (roll)"), ("in_transit_qty", "Di jalan ke gudang ini"),
    ("ke_transit_rolls", "Dibawa ke Transit (roll)"), ("ke_transit_qty", "Dibawa ke Transit"), ("incoming_rolls", "Akan datang ke gudang ini (roll)"),
    ("incoming_qty", "Akan datang ke gudang ini"), ("atp_qty", "Siap dijanjikan di gudang ini"),
    ("siap_dijanjikan_barang", "Siap dijanjikan, semua gudang PT ini"), ("siap_dijanjikan_rolls", "Siap dijanjikan, semua gudang PT ini (roll)"))


def _sum_lookup(coll: str, local: str, foreign: str, expr: Any, match: Dict[str, Any], out: str,
                unwind: str = "") -> List[Dict[str, Any]]:
    """Agregat anak per dokumen induk (1 angka) — mencegah perkalian baris item × bayar × kirim."""
    pipe: List[Dict[str, Any]] = [{"$match": {"$expr": {"$eq": [f"${foreign}", "$$k"]}, **match}}]
    if unwind:
        pipe = [{"$match": match}, {"$unwind": f"${unwind}"}, {"$match": {"$expr": {"$eq": [f"${foreign}", "$$k"]}}}]
    pipe.append({"$group": {"_id": None, "v": {"$sum": expr}}})
    return [{"$lookup": {"from": coll, "let": {"k": f"${local}"}, "pipeline": pipe, "as": f"_{out}"}},
            {"$addFields": {out: {"$ifNull": [{"$arrayElemAt": [f"$_{out}.v", 0]}, 0]}}}, {"$project": {f"_{out}": 0}}]


_UNIT_NET = {"$let": {"vars": {"it": {"$arrayElemAt": [{"$filter": {"input": "$$ROOT.items", "as": "i",
                                                                       "cond": {"$eq": ["$$i.product_id", "$$s.product_id"]}}}, 0]}},
                      "in": {"$cond": [{"$gt": ["$$it.quantity", 0]}, {"$divide": ["$$it.line_total", "$$it.quantity"]}, 0]}}}
_SHIPPED = [
    {"$lookup": {"from": "shipments", "let": {"k": "$id"}, "as": "_shp", "pipeline": [
        {"$match": {"$expr": {"$eq": ["$order_id", "$$k"]}, "status": {"$nin": ["cancelled", "void"]}}},
        {"$project": {"_id": 0, "product_id": 1, "qty": 1}}]}},
    {"$addFields": {"shipped_qty": {"$sum": "$_shp.qty"},
                    "shipped_value": {"$sum": {"$map": {"input": "$_shp", "as": "s", "in": {"$multiply": ["$$s.qty", _UNIT_NET]}}}}}},
    {"$project": {"_shp": 0}}]
_LIVE = {"status": {"$nin": ["void", "cancelled", "rejected", "draft"]}}
def _sisa_tagihan_stage() -> Dict[str, Any]:
    """G1-C — "Sisa tagihan" = sisa resmi (`credit_note_service.outstanding`: nilai tagihan + tagihan tambahan nota debit
    − semua pembayaran di pesanan, tidak pernah minus); pesanan yang tidak jadi (`DEAD_STATUSES`) tidak punya sisa."""
    from services.customer_service import DEAD_STATUSES
    total = {"$ifNull": ["$grand_total", {"$ifNull": ["$total_amount", 0]}]}
    jumlah = {k: {"$ifNull": [{"$sum": k}, 0]} for k in ("$extra_billing_lines.gross", "$payments.amount")}
    sisa = {"$subtract": [{"$add": [total, jumlah["$extra_billing_lines.gross"]]}, jumlah["$payments.amount"]]}
    return {"$addFields": {"open_amount": {"$cond": [{"$in": ["$status", sorted(DEAD_STATUSES)]}, 0,
                                                     {"$round": [{"$max": [sisa, 0]}, 2]}]}}}


#: PG-463 — nilai retur = nota kredit retur yang sudah terbit, tanpa PPN (dulu menjumlah kolom di dokumen retur yang tidak pernah diisi).
_RETUR = _sum_lookup("credit_notes", "id", "order_id", "$net_amount",
                     {"status": {"$nin": ["void", "pending_finance"]}, "source": {"$in": list(SUMBER_RETUR)}}, "returned_value")
#: PG-1245 — pesanan yang dihitung dan nilainya = "Pesanan" di Dasbor Penjualan (`definisi_penjualan`).
_PESANAN = [{"$match": saring_pesanan()}, {"$addFields": {"net_subtotal": {"$round": [NILAI_PESANAN, 2]}}}]
_BUKAN_PENJUALAN = "tanpa pesanan batal, draf, sample, dan pengganti retur"

FIN_STAGES = (_PESANAN + _SHIPPED
              + [{"$kait": "services.ar_aging_service:tahap_tercatat"}]   # PG-1244 — `invoiced_value`, sumber yang sama dengan layar piutang
              + _RETUR
              + _sum_lookup("ar_receipts", "id", "allocations.order_id", "$allocations.applied", _LIVE, "cash_received",
                            unwind="allocations")
              + [_sisa_tagihan_stage(),
                 {"$addFields": {"net_sales": {"$subtract": ["$net_subtotal", "$returned_value"]}}}])
_FIN_COLS = ("number:No. SO|status:Status|customer_name:Pelanggan|sales_name:Sales (pada transaksi)"
             "|grand_total:Dipesan (dengan PPN):m|net_subtotal:Dipesan (tanpa PPN):m|shipped_qty:Jumlah dikirim:n"
             "|shipped_value:Nilai dikirim (tanpa PPN):m|invoiced_value:Ditagih (dengan PPN):m|returned_value:Retur (tanpa PPN):m"
             "|net_sales:Penjualan bersih (dipesan − retur):m|cash_received:Kas diterima (alokasi AR):m"
             "|open_amount:Sisa tagihan:m|created_at:Tanggal pesanan:t|entity_id:ID badan usaha")

#: Angka tagihan dan kas per pesanan: izin layar umur piutang, atau izin melihat kwitansi (sales untuk pesanannya sendiri).
IZIN_PIUTANG = [*IZIN_UMUR_PIUTANG, ("ar_receipt", "view")]


def _berizin(ds: Dict[str, Any], perm: list, *kolom: str) -> Dict[str, Any]:
    return {**ds, "columns": [{**c, "perm": perm} if c["key"] in kolom else c for c in ds["columns"]]}


FINANCE = [
    _berizin(S("sales_finance", "Analitik Penjualan → Kas per SO", "Analitik Keuangan", "sales_orders", ("order", "view"), _FIN_COLS,
      "created_at:Tanggal pesanan (basis order)|delivered_at:Tanggal terkirim (basis kirim):t",
      [CUSTOMER_JOIN, ENTITY_JOIN()], owner_scope="sales_orders", stages=FIN_STAGES,
      grain=f"1 baris = 1 SO, {_BUKAN_PENJUALAN}; kirim/tagih/retur/kas diagregasi per SO dulu (tidak dikalikan)"),
      IZIN_PIUTANG, "invoiced_value", "cash_received", "open_amount"),
    S("cash_allocations", "Kas Diterima per Alokasi SO", "Analitik Keuangan", "ar_receipts", ("ar_receipt", "view"),
      "number:No. kwitansi|customer_name:Pelanggan|order_number:No. SO|applied:Dialokasikan:m|method:Metode"
      "|receipt_date:Tanggal terima uang:t|entity_id:ID badan usaha",
      "receipt_date:Tanggal terima uang (basis kas):t", [ENTITY_JOIN()], owner_scope="ar_receipts",
      unwind="allocations", stages=[{"$addFields": {"order_number": "$allocations.order_number",
                                                     "applied": "$allocations.applied"}}],
      grain="1 baris = 1 alokasi kwitansi ke SO (basis tanggal uang diterima)"),
]

_SHARE = {"$divide": [{"$ifNull": ["$sales_team.split_pct", 100]}, 100]}
#: LN-112 — jumlah barang per satuan: satuan yang berbeda tidak pernah dijumlahkan.
SATUAN_RAPOR = ("yard", "meter", "kg")
_SATUAN = {"$toLower": {"$ifNull": ["$$i.base_unit", {"$ifNull": ["$$i.unit", ""]}]}}
_PANJANG = {"$ifNull": ["$$i.base_quantity", {"$ifNull": ["$$i.quantity", 0]}]}


def _baris_bersatuan(syarat: Dict[str, Any], isi: Any) -> Dict[str, Any]:
    return {"$map": {"input": {"$filter": {"input": {"$ifNull": ["$items", []]}, "as": "i", "cond": syarat}}, "as": "i", "in": isi}}


_JUMLAH_BARANG = {"$addFields": {
    **{f"qty_{s}": {"$round": [{"$multiply": [{"$sum": _baris_bersatuan({"$eq": [_SATUAN, s]}, _PANJANG)}, _SHARE]}, 2]} for s in SATUAN_RAPOR},
    "qty_lain": _baris_bersatuan({"$not": [{"$in": [_SATUAN, list(SATUAN_RAPOR)]}]},
                                 {"$concat": [{"$toString": {"$round": [{"$multiply": [_PANJANG, _SHARE]}, 2]}}, " ", _SATUAN]})}}
STAFF = [
    _berizin(S("sales_report", "Rapor Sales (atribusi split)", "Rapor Staf", "sales_orders", ("order", "view"),
      "person:Sales:s|role_in_team:Peran di tim|share_pct:Porsi %:n|number:No. SO|status:Status SO|customer_name:Pelanggan"
      "|qty_yard:Jumlah (yard):n|qty_meter:Jumlah (meter):n|qty_kg:Jumlah (kg):n|qty_lain:Jumlah satuan lain"
      "|attributed_net:Penjualan teratribusi:m|attributed_returns:Retur teratribusi:m|attributed_net_after_returns:Bersih teratribusi:m"
      "|attributed_cash:Kas diterima teratribusi:m|so_count:Porsi SO (jumlah):n|created_at:Tanggal pesanan:t",
      "created_at:Tanggal pesanan:t", [ENTITY_JOIN()], owner_scope="sales_orders", unwind="sales_team",
      unwind_preserve=True,
      stages=_PESANAN + _RETUR + [_JUMLAH_BARANG]
      + _sum_lookup("ar_receipts", "id", "allocations.order_id", "$allocations.applied", _LIVE, "cash_received", unwind="allocations")
      + [{"$addFields": {"person": {"$ifNull": ["$sales_team.name", "$sales_name"]},
                         "role_in_team": {"$ifNull": ["$sales_team.role", "pic"]},
                         "share_pct": {"$multiply": [_SHARE, 100]},
                         "attributed_net": {"$multiply": ["$net_subtotal", _SHARE]},
                         "attributed_returns": {"$multiply": ["$returned_value", _SHARE]},
                         "attributed_net_after_returns": {"$multiply": [{"$subtract": ["$net_subtotal", "$returned_value"]}, _SHARE]},
                         "attributed_cash": {"$multiply": ["$cash_received", _SHARE]}, "so_count": _SHARE}}],
      grain=f"1 baris = 1 SO × anggota tim sales (porsi split; tanpa tim = 100% sales SO), {_BUKAN_PENJUALAN}",
      summary_by=["person"], agg={"share_pct": "none"}), IZIN_PIUTANG, "attributed_cash"),
    S("designer_report", "Rapor Designer (per versi)", "Rapor Staf", "design_gallery", ("design_request", "view"),
      "author:Penanggung jawab versi|code:Kode desain|title:Judul|design_type:Tujuan / jenis|status:Status desain"
      "|version_no:Versi:n|version_at:Tanggal versi:t|created_by:Pembuat desain|score:Skor desain (0–2):n"
      "|scored:Sudah dinilai (1/0):n|score_by:Penilai|acc:ACC (1/0):n|is_revision:Ronde revisi (1/0):n|version_count:Versi (hitungan):n",
      "version_at:Tanggal versi:t|created_at:Tanggal desain dibuat:t", [ENTITY_JOIN()], unwind="versions",
      stages=[{"$addFields": {"author": {"$ifNull": ["$versions.by", "$created_by"]}, "version_no": "$versions.version",
                              "version_at": {"$ifNull": ["$versions.at", "$created_at"]}, "score": "$versions.score",
                              "scored": {"$cond": [{"$ne": [{"$ifNull": ["$versions.score", None]}, None]}, 1, 0]},
                              "score_by": "$versions.score_by", "acc": {"$cond": ["$versions.acc", 1, 0]},
                              "is_revision": {"$cond": [{"$gt": [{"$ifNull": ["$versions.version", 1]}, 1]}, 1, 0]},
                              "version_count": 1}}],
      grain="1 baris = 1 versi desain; skor kosong tetap kosong (tidak dihitung nol)", summary_by=["author"],
      agg={"score": "avg", "version_no": "none"}),
]

#: PG-1244 — nomor roll dan nomor PO yang hanya disimpan sebagai rujukan
_NO_ROLL = [{"$lookup": {"from": "inventory_rolls", "localField": "roll_id", "foreignField": "id", "as": "_roll"}},
            {"$addFields": {"roll_no": {"$arrayElemAt": ["$_roll.roll_no", 0]}}}, {"$project": {"_roll": 0}}]
_NO_PO = [{"$addFields": {"po_number": {"$map": {"input": {"$filter": {"input": {"$ifNull": ["$refs", []]}, "as": "r", "cond": {"$eq": ["$$r.doc_type", "purchase_order"]}}},
                                                 "as": "r", "in": "$$r.doc_number"}}}}]

M, H = ("product", "view"), ("hr", "view")
IC = ("interco_finance", "view")
MORE = [
    S("interco_transactions", "Transaksi Antar-PT (per sisi)", "Keuangan", "interco_transactions", IC,
      "number:No.|counterpart_number:No. pasangan|role:Sisi (penjual/pembeli)|seller_entity_name:PT penjual"
      "|buyer_entity_name:PT pembeli|status:Status|grand_total:Total:m|settled_amount:Dibayar:m|returned_amount:Diretur:m"
      "|received_at:Barang diterima:t|invoiced_at:Diinvoice:t|due_date:Jatuh tempo:d|entity_id:ID badan usaha",
      "created_at:Tanggal dibuat:t|received_at:Tanggal diterima:t|invoiced_at:Tanggal invoice:t",
      grain="1 baris = 1 dokumen per sisi (penjual & pembeli terpisah, tidak digabung)"),
    S("interco_settlements", "Pembayaran Antar-PT", "Keuangan", "interco_settlements", IC,
      "number:No.|payer_entity_name:PT pembayar|payee_entity_name:PT penerima|method:Metode|total_applied:Dibayar:m"
      "|settle_date:Tanggal bayar:d|status:Status|entity_id:ID badan usaha", "settle_date:Tanggal bayar:d"),
    S("interco_accounts", "Saldo Antar-PT per Pasangan", "Keuangan", "interco_accounts", IC,
      "from_entity_name:Dari PT|to_entity_name:Ke PT|role:Jenis (piutang/utang)|outstanding:Saldo terbuka:m"
      "|open_count:Transaksi terbuka:n|settled_amount:Sudah dibayar:m|entity_id:ID badan usaha", date=""),
    S("business_entities", "Badan Usaha", "Master", "business_entities", ("entity", "view"),
      "short_name:Nama singkat|legal_name:Nama legal|type:Jenis|npwp:NPWP|city:Kota|doc_prefix:Prefix|status:Status", joins=[]),
    S("color_library", "Pustaka Warna", "Master", "color_library", ("color", "view"),
      "code:Kode|name:Nama|hex:HEX|family:Keluarga|system:Sistem|status:Status", joins=[]),
    S("product_templates", "Template Produk (Artikel)", "Master", "product_templates", M,
      "name:Nama|category:Kategori|fabric_type:Jenis kain|line_code:Lini|stage:Tahap|base_unit:Satuan|base_price:Harga dasar:m"
      "|gramasi:Gramasi:n|lebar:Lebar:n|status:Status", joins=[]),
    S("entity_prices", "Harga Jual per Badan Usaha", "Penjualan", "entity_prices", ("pricelist", "view"),
      "sku:SKU|product_name:Produk|sell_price:Harga jual:m|currency:Mata uang|valid_from:Berlaku dari:d"
      "|valid_until:Berlaku s/d:d|status:Status|entity_id:ID badan usaha"),
    S("credit_overrides", "Izin Kredit", "Penjualan", "credit_overrides", ("credit_override", "view"),   # CR-T3
      "customer_name:Pelanggan|scope:Lingkup|order_number:No. SO|amount:Nilai:m|remaining_amount:Sisa:m"
      "|valid_until:Berlaku sampai:d|reason_label:Alasan|reason:Catatan|status:Status|requested_by:Diminta oleh"
      "|entity_id:ID badan usaha",
      owner_scope="credit_overrides"),
    S("sales_targets", "Target Sales", "Penjualan", "sales_targets", ("order", "view"),
      "sales_name:Sales|period:Periode|period_type:Jenis periode|target_sales_amount:Target penjualan:m"
      "|target_collection_amount:Target tagihan:m|target_new_customers:Target pelanggan baru:n|entity_id:ID badan usaha",
      owner_scope="sales_targets"),
    S("tax_invoices", "Faktur Pajak Keluaran", "Keuangan", "tax_invoices", ("tax_invoice", "view"),
      "number:No. faktur|customer_name:Pelanggan|dpp:DPP:m|ppn_amount:PPN:m|status:Status|entity_id:ID badan usaha"
      "|nsfp:Nomor seri pajak|faktur_date:Tanggal faktur:d",
      stages=[{"$match": {"doc_kind": {"$ne": "retur"}}}], owner_scope="tax_invoices"),
    # G5-D — dokumen pajak retur MENGURANGI PPN keluaran (rekap PPN: `saringan_retur_aktif`); dulu tercampur sebagai baris
    # faktur biasa, jadi jumlah kolom PPN di Excel lebih besar daripada rekapnya.
    S("tax_invoice_returns", "Retur Faktur Pajak Keluaran", "Keuangan", "tax_invoices", ("tax_invoice", "view"),
      "number:No. dokumen|credit_note_number:No. nota kredit|customer_name:Pelanggan|dpp:DPP retur:m|ppn_amount:PPN retur:m"
      "|status:Status|entity_id:ID badan usaha|faktur_date:Tanggal dokumen:d",
      stages=[{"$match": {"doc_kind": "retur"}}], owner_scope="tax_invoices"),
    S("tax_invoices_in", "Faktur Pajak Masukan", "Keuangan", "tax_invoices_in", ("input_tax", "view"),
      "number:No. catatan|nsfp:Nomor seri pajak|faktur_date:Tanggal faktur:d|supplier_name:Pemasok|supplier_npwp:NPWP pemasok"
      "|bill_number:No. tagihan|po_number:No. PO|dpp:DPP:m|ppn_amount:PPN:m|status:Status|entity_id:ID badan usaha"),
    S("credit_notes", "Nota Kredit", "Keuangan", "credit_notes", ("sales_return", "view"),
      "number:No.|kind:Jenis nota|customer_name:Pelanggan|order_number:No. SO|return_number:No. retur|net_amount:DPP:m|ppn_amount:PPN:m"
      "|amount:Nilai (dengan PPN):m:gross_amount|status:Status|created_at:Tanggal:t|entity_id:ID badan usaha",
      owner_scope="credit_notes"),
    S("contra_bons", "Kontrabon", "Keuangan", "contra_bons", ("contra_bon", "view"),
      "number:No.|supplier_name:Pemasok|total_amount:Total tagihan:m:totals.bills_total|deductions_total:Potongan:m:totals.deductions_total"
      "|net_payable:Harus dibayar:m:totals.net_payable|paid_total:Sudah dibayar:m:totals.paid_total|status:Status|entity_id:ID badan usaha",
      nominal_dok="contra_bon", hook_paths=["ap_ledger"]),   # nilainya menurut jenis hutangnya, sama dengan layarnya
    S("landed_cost_vouchers", "Landed Cost", "Keuangan", "landed_cost_vouchers", ("landed_cost", "view"),
      "number:No.:s:voucher_number|provider_name:Penyedia jasa|total_amount:Total biaya:m:total_cost|status:Status|entity_id:ID badan usaha"),
    S("bank_accounts", "Rekening Kas & Bank", "Keuangan", "bank_accounts", ("cash", "view"),
      "name:Nama|account_type:Jenis|cash_type:Jenis kas|bank_name:Bank|account_number:No. rekening|currency:Mata uang"
      "|opening_balance:Saldo awal:m|is_active:Aktif:b|entity_id:ID badan usaha"),
    S("gl_accounts", "Bagan Akun (COA)", "Keuangan", "gl_accounts", ("accounting", "view"),
      "code:Kode|name:Nama|type:Tipe|normal_balance:Saldo normal|parent_code:Induk|is_postable:Bisa diposting:b|is_active:Aktif:b",
      joins=[]),
    S("payment_variance_decisions", "Keputusan Selisih Bayar", "Keuangan", "payment_variance_decisions", ("payment_variance", "view"),
      "number:No.|customer_name:Pelanggan|receipt_number:No. kwitansi|direction:Arah|kind_label:Jenis|expected:Diharapkan:m"
      "|funds:Diterima:m|delta:Selisih:m|reason_label:Alasan|decided_by:Diputus oleh|entity_id:ID badan usaha",
      owner_scope="payment_variance_decisions"),
    # G5-52 — izin `finance_amendment.view` TIDAK ADA di matriks (aksinya propose/approve/admin), jadi dataset ini
    # "tidak tersedia" untuk SEMUA peran termasuk admin. Pakai izin yang sama dengan daftar amandemen (propose).
    S("doc_amendments", "Amandemen Dokumen", "Keuangan", "doc_amendments", ("finance_amendment", "propose"),
      "number:No.|doc_type:Jenis dokumen|doc_number:No. dokumen|reason_label:Alasan|method_label:Metode|status:Status"
      "|proposed_by:Diajukan oleh|entity_id:ID badan usaha",
      owner_scope="doc_amendments"),
    S("purchase_requisitions", "Permintaan Pembelian (PR)", "Pembelian", "purchase_requisitions", ("purchase_requisition", "view"),
      "number:No. PR|status:Status|warehouse_name:Gudang|preferred_supplier_name:Pemasok usulan|total_est_amount:Estimasi:m"
      "|needed_by_date:Dibutuhkan:d|reason:Alasan|entity_id:ID badan usaha"),
    S("rfqs", "RFQ / Penawaran", "Pembelian", "rfqs", ("rfq", "view"), "number:No.:s:rfq_number|title:Judul|status:Status|entity_id:ID badan usaha"),
    S("purchase_returns", "Retur Pembelian", "Pembelian", "purchase_returns", ("purchase_return", "view"),
      "number:No.|supplier_name:Pemasok|po_number:No. PO|warehouse_name:Gudang|total_amount:Nilai:m|harga_belum_diisi:Harga belum diisi:b|status:Status"
      "|created_at:Dibuat:t|entity_id:ID badan usaha",
      extra=[C("warehouse_id", "ID gudang (saringan)", default=False), C("line_codes", "Lini (saringan)", default=False)],
      row_hook="services.retur_tanpa_harga:tandai_ekspor", hook_paths=retur_tanpa_harga.DIBACA,   # PP-07 — menunggu harga = kosong, bukan 0
      search_fields=["number", "supplier_name", "po_number", "debit_note_number"]),   # = routers/purchase_returns.py
    S("supplier_contracts", "Kontrak Mitra & Pemasok", "Pembelian", "supplier_contracts", ("supplier_contract", "view"),
      "contract_number:No. kontrak|contract_type:Jenis|partner_kind:Jenis mitra|partner_name:Mitra|product_sku:SKU"
      "|product_name:Produk|tariff_basis:Basis tarif|tariff_rate:Tarif:m|status:Status|entity_id:ID badan usaha"),
    S("supplier_items", "Barang Pemasok", "Pembelian", "supplier_items", ("supplier_item", "view"),
      "supplier_name:Pemasok|sku:SKU|product_name:Produk|supplier_sku:SKU pemasok|supplier_item_name:Nama di pemasok"
      "|supplier_color:Warna pemasok|last_price:Harga terakhir:m|moq:MOQ:n|lead_time_days:Lead time:n|entity_id:ID badan usaha"),
    S("makloons", "Mitra Makloon", "Pembelian", "makloons", ("makloon", "view"),
      "code:Kode|name:Nama|city:Kota|pic_name:PIC|phone:Telepon|capacity_per_month:Kapasitas/bulan:n|capacity_unit:Satuan"
      "|default_tariff:Tarif bawaan:m|entity_id:ID badan usaha"),
    S("material_reservations", "Komitmen Bahan Makloon", "Pembelian", "material_reservations", ("makloon_order", "view"),
      "mko_number:No. MKO|ref_type:Sumber|required_qty:Dibutuhkan:n|qty:Dicadangkan:n|shortage_qty:Kurang:n|consumed_qty:Terpakai:n"
      "|status:Status|owner_entity_id:ID badan usaha pemilik", joins=[PRODUCT_JOIN, ENTITY_JOIN("owner_entity_id")]),
    # FIX-4 (EXP-01/EXP-04, K-B4-07) — dataset gudang dilengkapi kolom yang tampil di daftar + kolom SARINGAN
    # (`default=False`: id gudang/produk/jenis) supaya tombol "Unduh" di tiap daftar bisa mengikuti saringan & cakupan.
    S("goods_receipts", "Kedatangan Barang (GRN)", "Gudang & Logistik", "goods_receipts", ("goods_receipt", "view"),
      "number:No. GRN|status:Status|partner_name:Pemasok / mitra|po_number:No. PO"
      "|created_at:Dibuat:t|created_by:Dibuat oleh|closed_at:Ditutup:t|entity_id:ID badan usaha",
      joins=[WAREHOUSE_JOIN, ENTITY_JOIN()],
      extra=[C("dn_number", "No. SJ", path="dn.number"), C("warehouse_id", "ID gudang (saringan)", default=False),
             C("partner_id", "ID mitra (saringan)", default=False), C("partner_type", "Jenis mitra", default=False),
             C("supplier_name", "Pemasok (data lama)", default=False)],
      search_fields=["number", "dn.number", "partner_name"], stages=_NO_PO),   # = routers/goods_receipts.py `q`
    S("wms_tasks", "Tugas Gudang", "Gudang & Logistik", "wms_tasks", ("wms", "view"),
      "flow_type:Alur|source_type:Sumber|po_number:No. PO|order_number:No. SO|customer_name:Pelanggan|sku:SKU"
      "|product_name:Produk|expected_qty:Qty rencana:n|received_qty:Qty diterima:n|quantity:Qty:n|qty_rolls:Jumlah roll:n"
      "|unit:Satuan|warehouse_name:Gudang|status:Status|created_at:Dibuat:t|entity_id:ID badan usaha",
      owner_open="Daftar tugas gudang dibatasi lokasi kerja, bukan pemilik toko",
      extra=[C("task_subtype", "Subjenis tugas", default=False), C("warehouse_id", "ID gudang (saringan)", default=False),
             C("supplier_name", "Pemasok", default=False), C("line_code", "Lini", default=False),
             C("picked_qty", "Qty diambil", "number", default=False),
             C("cutting_received_at", "Diterima Admin Cutting", "datetime", path="cutting_handoff.received_at",
               default=False)],
      search_fields=["po_number", "order_number", "product_name", "sku", "customer_name", "supplier_name",
                     "warehouse_name"]),
    S("inventory_balances", "Saldo Stok per Gudang", "Gudang & Logistik", "inventory_balances", ("inventory", "view"),
      "", date="",   # STOK-1 (W11) — angkanya dihitung saat diunduh, rumus yang sama dengan layar Stok; angka simpanan saldo tidak dibaca
      joins=[PRODUCT_JOIN, WAREHOUSE_JOIN, ENTITY_JOIN("owner_entity_id")], grain="1 baris = 1 produk × gudang × pemilik",
      row_hook="services.papan_stok:isi_unduhan", tambahan="services.papan_stok:segmen_tanpa_saldo", hook_paths=("product_id", "warehouse_id", "owner_entity_id"),
      agg=dict.fromkeys((k for k, _ in KOLOM_SALDO), "none"),
      extra=[*(C(k, label, "number", hook=True) for k, label in KOLOM_SALDO), C("owner_entity_id", "ID badan usaha pemilik"),
             C("warehouse_id", "ID gudang (saringan)", default=False), C("product_id", "ID produk (saringan)", default=False)],
      search_product_paths=["product_id"], search_warehouse_paths=["warehouse_id"],
      search_entity_paths=["owner_entity_id"]),
    S("warehouses", "Gudang", "Gudang & Logistik", "warehouses", ("warehouse", "view"),
      "code:Kode|name:Nama|city:Kota|sharing_mode:Mode berbagi|active:Aktif:b", joins=[],
      extra=[C("site_id", "ID lokasi (saringan)", default=False)], search_fields=["code", "name", "city"]),
    S("warehouse_sites", "Lokasi Gudang", "Gudang & Logistik", "warehouse_sites", ("warehouse", "view"), "name:Nama|city:Kota", joins=[]),
    S("cycle_count_sessions", "Sesi Stock Opname", "Gudang & Logistik", "cycle_count_sessions", ("inventory", "view"),
      "number:No.|name:Nama sesi|mode:Mode|status:Status|warehouse_name:Gudang|created_at:Dibuat:t|created_by:Dibuat oleh"
      "|entity_id:ID badan usaha",
      extra=[C("warehouse_id", "ID gudang (saringan)", default=False)], search_fields=["number", "name", "warehouse_name"]),
    S("inspections", "Inspeksi & QC", "Gudang & Logistik", "inspections", ("inspection", "view"),
      "number:No.|kind:Jenis|ref_doc_number:Dokumen sumber|supplier_name:Pemasok|customer_name:Pelanggan|assigned_name:Petugas"
      "|status:Status|decision_label:Keputusan|spk_date:Tanggal SPK:t|entity_id:ID badan usaha",
      owner_open="Daftar pemeriksaan dibatasi lokasi kerja, bukan pemilik toko",
      extra=[C("line_code", "Lini", default=False), C("created_at", "Dibuat", "datetime", default=False)],
      location_clause="inspection",
      search_fields=["number", "ref_doc_number", "supplier_name", "customer_name", "assigned_name"]),
    S("rfid_tags", "Tag RFID", "Gudang & Logistik", "rfid_tags", ("label", "view"),
      "epc:EPC|roll_no:No. roll|sku:SKU|product_name:Produk|lot:LOT|status:Status|last_seen_at:Terakhir terlihat:t"
      "|last_seen_location:Lokasi terakhir|encoded_at:Di-encode:t|owner_entity_id:ID badan usaha pemilik",
      "encoded_at:Tanggal encode:t|last_seen_at:Terakhir terlihat:t",
      joins=[WAREHOUSE_JOIN, ENTITY_JOIN("owner_entity_id")],
      extra=[C("roll_id", "ID roll", default=False), C("warehouse_id", "ID gudang (saringan)", default=False)],
      search_fields=["epc", "roll_no", "sku", "product_name", "lot", "last_seen_location"]),
    S("rfid_reads", "Pembacaan RFID", "Gudang & Logistik", "rfid_reads", ("label", "view"),
      "timestamp:Waktu:t|epc:EPC|roll_no:No. roll|product_name:Produk|read_type:Jenis baca|result:Hasil|movement:Gerak"
      "|location:Lokasi|device_name:Perangkat|reason:Keterangan|owner_entity_id:ID badan usaha pemilik",
      "timestamp:Waktu baca:t", joins=[WAREHOUSE_JOIN, ENTITY_JOIN("owner_entity_id")],
      extra=[C("device_id", "ID perangkat (saringan)", default=False), C("warehouse_id", "ID gudang (saringan)", default=False)],
      location_fields=("warehouse_id",), search_fields=["epc", "roll_no", "product_name", "device_name", "location"]),
    S("mfg_work_orders", "Work Order Produksi", "Produk & Desain", "mfg_work_orders", ("production", "view"),
      "number:No.|status:Status|entity_id:ID badan usaha"),
    S("md_specs", "Spesifikasi Produk R&D", "Produk & Desain", "md_specs", ("rnd", "view"), "number:No.|name:Nama|status:Status|entity_id:ID badan usaha"),
    S("md_samples", "Permintaan Sample R&D", "Produk & Desain", "md_samples", ("rnd", "view"), "number:No.|status:Status|entity_id:ID badan usaha"),
    S("design_gallery", "Galeri Desain", "Produk & Desain", "design_gallery", ("design_request", "view"),
      "code:Kode|title:Judul|design_type:Jenis|status:Status|version:Versi aktif:n|final_score:Skor final:n|approved_by:Disetujui oleh"
      "|designer_code:Kode desainer|created_by:Pembuat|entity_id:ID badan usaha"),
    S("hr_attendance", "Presensi", "SDM", "hr_attendance", H,
      "employee_name:Karyawan|date:Tanggal:d|shift_name:Shift|clock_in:Masuk|clock_out:Pulang|status:Status|late_min:Terlambat (mnt):n"
      "|work_min:Kerja (mnt):n|overtime_min:Lembur (mnt):n|entity_id:ID badan usaha", "date:Tanggal presensi:d"),
    S("hr_leave_requests", "Cuti", "SDM", "hr_leave_requests", H,
      "number:No.|employee_name:Karyawan|leave_label:Jenis|date_from:Dari:d|date_to:Sampai:d|days:Hari:n|status:Status|entity_id:ID badan usaha",
      "date_from:Tanggal mulai cuti:d"),
    S("hr_leave_balances", "Saldo Cuti", "SDM", "hr_leave_balances", H,
      "employee_id:ID karyawan|year:Tahun:n|entitlement:Hak:n|used:Terpakai:n|pending:Menunggu:n|remaining:Sisa:n|entity_id:ID badan usaha",
      date=""),
    S("hr_overtime", "Lembur", "SDM", "hr_overtime", H,
      "number:No.|employee_name:Karyawan|date:Tanggal:d|hours:Jam:n|minutes:Menit:n|status:Status|entity_id:ID badan usaha",
      "date:Tanggal lembur:d"),
    S("hr_kpi", "KPI Karyawan", "SDM", "hr_kpi", H,
      "employee_name:Karyawan|period:Periode|metric:Metrik|target:Target:n|actual:Aktual:n|score:Skor:n|weight:Bobot:n|status:Status"
      "|entity_id:ID badan usaha"),
    S("hr_visits", "Kunjungan Sales", "SDM", "hr_visits", H,
      "employee_name:Karyawan|customer_name:Pelanggan|date:Tanggal:d", "date:Tanggal kunjungan:d",
      extra=[C("outcome", "Hasil", enum="domain:visit_outcome"),
             *cols("linked_so_number:No. pesanan|notes:Catatan|duration_min:Durasi (mnt):n|status:Status|entity_id:ID badan usaha"),
             C("purpose", "Tujuan", enum="domain:visit_purpose"),
             C("distance_m", "Jarak ke toko saat masuk (m)", "number", path="check_in.distance_m"),
             C("far", "Jauh dari toko", "bool", path="check_in.far"),
             *cols("follow_up_date:Tindak lanjut:d|follow_up_note:Isi tindak lanjut")],
      owner_open="Daftar kunjungan karyawan hanya untuk pemegang izin SDM, per PT"),
    S("hr_org_units", "Struktur Organisasi", "SDM", "hr_org_units", H,
      "code:Kode|name:Nama|unit_type:Jenis|status:Status|entity_id:ID badan usaha"),
    S("hr_payroll_runs", "Proses Penggajian", "SDM", "hr_payroll_runs", ("hr", "manage_payroll"),
      "number:No.|period:Periode|status:Status|approved_by:Disetujui oleh|entity_id:ID badan usaha"),
    S("hr_payslips", "Slip Gaji", "SDM", "hr_payslips", ("hr", "manage_payroll"),
      "number:No.|period:Periode|employee_name:Karyawan|position:Jabatan|base_salary:Gaji pokok:m|overtime:Lembur:m"
      "|commission:Komisi:m|status:Status|entity_id:ID badan usaha"),
]

#: Kamus/konfigurasi yang dikelola di layar Master/Pengaturan — dicatat eksplisit, bukan hilang.
EXCLUDED_MORE = {
    "amendment_reasons": "Kamus alasan amandemen (Pengaturan)", "approval_rules": "Konfigurasi aturan persetujuan",
    "complaint_reasons": "Kamus alasan keluhan retur (Master)", "data_hygiene_log": "Log teknis kebersihan data",
    "design_tags": "Kamus tag desain", "document_templates": "Template dokumen (Pengaturan)",
    "expense_categories": "Kamus kategori biaya (Master)", "incentive_rates": "Konfigurasi tarif insentif",
    "md_fabric_types": "Kamus jenis kain (Master)", "md_grades": "Kamus grade (Master Grade)",
    "payment_terms": "Kamus syarat bayar (Master)", "process_stages": "Kamus tahapan proses (Master)",
    "payment_methods": "Kamus cara bayar (Master, PM-T1)",
    "bank_account_changes": "Riwayat & pengajuan perubahan rekening (layar Rekening & Saldo, PM-T1)",
    "payment_codes": "Kode bayar pesanan (tampil di detail pesanan & dokumen; pencocokan mutasi PM-T3)",
    "product_categories": "Kamus kategori produk (Master)", "product_lines": "Kamus lini produk (Master)",
    "sample_types": "Kamus jenis sample (Master)", "uom_conversion_rules": "Kamus konversi satuan (Master)",
    "uoms": "Kamus satuan (Master)", "hr_devices": "Konfigurasi perangkat absensi",
    "hr_geofences": "Konfigurasi geofence absensi", "hr_shifts": "Konfigurasi shift",
    "hr_field_tracks": "Jejak lokasi pribadi karyawan (privasi; layar Live Tracking)",
    "ocr_samples": "Sample uji OCR (teknis)", "ocr_sample_runs": "Hasil uji OCR (teknis)",
    "supplier_dn_profiles": "Profil OCR surat jalan pemasok (teknis)",
    "niat_transaksi": "Catatan teknis proses yang sedang berjalan (layar Posting Gagal)",
    "store_credit_redemptions": "Turunan saldo kredit (lihat Uang Masuk/Retur)",
    "intercompany_eliminations": "Jurnal eliminasi konsolidasi (turunan dari transaksi antar-PT)",
}

# LN-140 (2026-10-18) — koleksi baru sejak registry L11 dipetakan / dikecualikan beralasan.
_RET = ("sales_return", "view")
# UAT 24 Okt (P6.4) — "Penjualan per desain": satu baris per desain → SKU, pelanggan, SO, qty, nilai, REPEAT.
# Sumber sama dengan panel Pemakaian desain (P1.4): SO hidup yang memuat SKU ber-`design_id` desain itu.
_LIVE_SO = saring_pesanan()   # G5-A — pesanan yang dihitung sebagai penjualan (satu definisi)
DESIGN_SALES_STAGES = [
    {"$lookup": {"from": "products", "localField": "id", "foreignField": "design_id", "as": "_p"}},
    {"$lookup": {"from": "sales_orders", "let": {"pids": "$_p.id"}, "as": "_so", "pipeline": [
        {"$match": _LIVE_SO}, {"$addFields": {"_rasio": RASIO_BARIS}}, {"$unwind": "$items"},
        {"$match": {"$expr": {"$in": ["$items.product_id", "$$pids"]}}},
        {"$group": {"_id": "$id", "customer_id": {"$first": "$customer_id"}, "created_at": {"$first": "$created_at"},
                    "qty": {"$sum": {"$ifNull": ["$items.quantity", 0]}},
                    "value": {"$sum": {"$multiply": [NILAI_BARIS, "$_rasio"]}},   # G5-A — angka Pesanan (tanpa PPN)
                    "units": {"$addToSet": "$items.unit"}}}]}},
    {"$addFields": {
        "sku_count": {"$size": "$_p"}, "so_count": {"$size": "$_so"},
        "customer_count": {"$size": {"$setUnion": ["$_so.customer_id", []]}},
        "repeat_customers": {"$size": {"$filter": {
            "input": {"$setUnion": ["$_so.customer_id", []]}, "as": "c",
            "cond": {"$gte": [{"$size": {"$filter": {"input": "$_so", "as": "s",
                                                     "cond": {"$eq": ["$$s.customer_id", "$$c"]}}}}, 2]}}}},
        "qty_total": {"$round": [{"$sum": "$_so.qty"}, 2]}, "value_total": {"$round": [{"$sum": "$_so.value"}, 2]},
        "units": {"$reduce": {"input": {"$setUnion": [{"$reduce": {"input": "$_so.units", "initialValue": [],
                                                                    "in": {"$concatArrays": ["$$value", "$$this"]}}}, []]},
                              "initialValue": "", "in": {"$concat": [
                                  "$$value", {"$cond": [{"$eq": ["$$value", ""]}, "", ", "]}, {"$ifNull": ["$$this", "-"]}]}}},
        "first_order_at": {"$min": "$_so.created_at"}, "last_order_at": {"$max": "$_so.created_at"},
        "ownership_label": {"$cond": [{"$eq": ["$ownership", "customer"]},
                                      {"$concat": ["Customer label · ", {"$ifNull": ["$owner_customer_name", ""]}]},
                                      "White label"]}}},
    {"$project": {"_p": 0, "_so": 0}},
]
MORE += [
    S("design_sales", "Penjualan per Desain", "Penjualan", "design_gallery", ("order", "view"),
      "code:Kode desain|title:Judul|category_name:Kategori pattern|design_category_name:Kategori design"
      "|ownership_label:Kepemilikan|sku_count:Jumlah SKU:n|customer_count:Jumlah pelanggan:n|so_count:Jumlah SO:n"
      "|repeat_customers:Pelanggan repeat (≥2 SO):n|qty_total:Qty terjual:n|units:Satuan|value_total:Nilai terjual:m"
      "|first_order_at:SO pertama:t|last_order_at:SO terakhir:t|entity_id:ID badan usaha",
      owner_open="Angka gabungan per desain tanpa nama toko atau sales, sama dengan panel Pemakaian desain",
      stages=DESIGN_SALES_STAGES,
      grain="1 baris = 1 desain (SO hidup yang memuat SKU ber-desain itu; qty dijumlah apa adanya — lihat kolom Satuan)"),

    S("return_grade_impairments", "Kerugian Turun Grade Retur", "Penjualan", "return_grade_impairments", _RET,
      "return_number:No. retur|roll_no:Roll|grade_before:Grade lama|grade_after:Grade baru|qty:Qty:n|unit:Satuan"
      "|list_price:Harga daftar:m|unit_loss:Rugi/satuan:m|amount:Kerugian:m|je_number:Jurnal|entity_id:ID badan usaha",
      owner_scope="return_grade_impairments",
      grain="1 baris = 1 roll retur yang turun grade (terpisah dari kredit pelanggan)"),
    S("interco_returns", "Retur Antar-PT (per sisi)", "Keuangan", "interco_returns", IC,
      "number:No.|counterpart_number:No. pasangan|role:Sisi|buyer_entity_name:PT pengembali|seller_entity_name:PT penerima"
      "|status:Status|grand_total:Nilai:m|reason:Alasan|source_sales_return_number:Retur pelanggan asal|mandatory_accept:Wajib terima"
      "|created_at:Dibuat:t|entity_id:ID badan usaha", grain="1 baris = 1 dokumen retur antar-PT per sisi",
      search_fields=["number", "counterpart_number", "buyer_entity_name", "seller_entity_name",
                     "source_sales_return_number"]),
    S("roll_cost_history", "Riwayat Nilai Roll", "Gudang", "roll_cost_history", ("inventory", "view"),
      "roll_id:ID roll|reason:Sebab|ref_number:Dokumen|actor:Oleh",
      # Integrasi FIX-4 (temuan reviewer) — nilai satuan roll = HPP: kolom ber-`cost` agar diredaksi untuk peran tanpa
      # hak lihat biaya (Admin Gudang dulu bisa mengunduh nilai roll lewat dataset ini).
      extra=[C("old_unit_cost", "Nilai lama", "money", cost=True), C("new_unit_cost", "Nilai baru", "money", cost=True)],
      joins=[], grain="1 baris = 1 perubahan nilai satuan roll"),
    # G5-52 — modul izin `store_credit` tidak ada; API kredit toko memakai `ar_receipt.view`.
    S("store_credit_ledger", "Mutasi Kredit Toko Pelanggan", "Keuangan", "store_credit_ledger", ("ar_receipt", "view"),
      "customer_name:Pelanggan|type:Jenis|amount:Nilai:m|balance_after:Saldo:m|ref_number:Dokumen|entity_id:ID badan usaha",
      owner_scope="store_credit_ledger"),
    S("mdq_cuts", "Potongan MD Quality", "Gudang", "mdq_cuts", ("inventory", "view"),
      "roll_no:Roll|length:Dipotong:n:qty|unit:Satuan|status:Status|entity_id:ID badan usaha",
      stages=_NO_ROLL),
    S("price_approvals", "Persetujuan Harga", "Penjualan", "price_approvals", ("order", "view"),
      "order_number:Pesanan|status:Status|requested_by:Pengaju|decided_by:Pemutus|entity_id:ID badan usaha",
      owner_scope="price_approvals"),
    S("logistics_deliveries", "Pengiriman Logistik", "Logistik", "logistics_deliveries", ("logistics", "view"),
      "number:No.|status:Status|order_number:No. SO|customer_name:Pelanggan|mode:Moda|courier_name:Kurir|tracking_no:No. resi"
      "|vehicle_plate:Plat kendaraan|driver_name:Sopir|eta:Perkiraan tiba|created_at:Dibuat:t|departed_at:Berangkat:t"
      "|delivered_at:Terkirim:t|entity_id:ID badan usaha",
      "created_at:Tanggal dibuat:t|delivered_at:Tanggal terkirim:t", location_clause="delivery",
      search_fields=["number", "order_number", "customer_name", "tracking_no", "courier_name", "vehicle_plate",
                     "driver_name", "shipment_nos"], search_trip_paths=["perjalanan_id"],   # = logistics_service.history `q`
      joins=[ENTITY_JOIN(), J("perjalanan", "Pengiriman", "perjalanan_kirim", "perjalanan_id", [C("number", "No. pengiriman")])]),
    S("po_variance_tasks", "Tugas Selisih Penerimaan PO", "Pembelian", "po_variance_tasks", ("purchase_order", "view"),
      "po_number:No. PO|supplier_name:Supplier|product_name:Produk|ordered_qty:Dipesan|received_qty:Diterima|short_qty:Kurang|"
      "unit:Satuan|status:Status|assignee_name:Penanggung jawab|entity_id:ID badan usaha"),
]
EXCLUDED_MORE.update({
    "bin_locks": "Kunci transaksi bin (teknis)", "return_create_locks": "Kunci transaksi retur (teknis)",
    "location_migrations": "Catatan migrasi lokasi (teknis)", "custom_roles": "Konfigurasi peran (Pengaturan)",
    "customer_grade_rules": "Konfigurasi rank pelanggan (Pengaturan)", "process_recipes": "Master resep proses (Pengaturan)",
    "design_categories": "Kamus kategori desain", "client_dataset_imports": "Log impor dataset (teknis)",
    "approval_matrix_log": "Jejak audit matriks persetujuan",
})

# KF-T6 — usulan jurnal manual yang menunggu orang kedua (Buku Besar › Jurnal › Menunggu persetujuan).
MORE += [
    S("journal_proposals", "Usulan Jurnal Manual", "Keuangan", "journal_proposals", ("accounting", "view"),
      "total_debit:Nilai:m|status:Status|proposed_by:Diajukan oleh|proposed_at:Tanggal diajukan:t"
      "|decided_by:Diputus oleh|reject_reason:Alasan tolak|journal_number:No. jurnal|entity_id:ID badan usaha",
      date="proposed_at:Tanggal diajukan:t",
      extra=[C("journal_date", "Tanggal jurnal", "date", path="payload.date"),
             C("description", "Keterangan", path="payload.description")]),
]

# G8-A — daftar e-katalog (Pelanggan › E-katalog). Token/tautan dan isi untuk umum sengaja tidak ada di sini.
MORE += [
    S("ekatalog", "E-katalog Pelanggan", "Penjualan", "ekatalog", ("ekatalog", "view"),
      "judul:Judul|customer_name:Pelanggan|sales_name:Sales|dengan_harga:Dengan harga:b|jumlah_artikel:Artikel:n",
      extra=[C("dibuka_kali", "Dibuka (kali)", "number", path="dibuka.kali"),
             C("dibuka_terakhir", "Terakhir dibuka", "datetime", path="dibuka.terakhir"),
             C("created_at", "Dibuat", "datetime"), C("berlaku_sampai", "Berlaku sampai", "datetime"),
             C("dicabut_at", "Dicabut", "datetime"), C("entity_id", "ID badan usaha")],
      search_fields=["judul", "customer_name", "sales_name"], owner_scope="ekatalog"),
]

# G6-D — rencana kunjungan sales (Kunjungan Sales › Minggu ini) dan prospek (CRM › Prospek).
MORE += [
    S("visit_plans", "Rencana Kunjungan Sales", "Penjualan", "visit_plans", ("customer", "view"),
      "sales_name:Sales|date:Tanggal:d|customer_name:Toko atau prospek", "date:Tanggal kunjungan:d",
      extra=[C("purpose", "Tujuan", enum="domain:visit_purpose"),
             *cols("note:Catatan|reason:Alasan usulan|status:Status|entity_id:ID badan usaha")],
      search_fields=["customer_name", "sales_name"], owner_scope="visit_plans"),
    S("sales_visits", "Riwayat Kunjungan Sales", "Penjualan", "hr_visits", ("customer", "view"),
      "date:Tanggal:d|employee_name:Sales|customer_name:Toko atau prospek", "date:Tanggal kunjungan:d",
      extra=[C("check_in_at", "Masuk", "datetime", path="check_in.ts"), C("check_out_at", "Keluar", "datetime", path="check_out.ts"),
             *cols("duration_min:Lama (menit):n"), C("distance_m", "Jarak ke toko (m)", "number", path="check_in.distance_m"),
             C("far", "Jauh dari toko", "bool", path="check_in.far"), C("purpose", "Tujuan", enum="domain:visit_purpose"),
             C("outcome", "Hasil", enum="domain:visit_outcome"),
             *cols("linked_so_number:No. pesanan|notes:Catatan|follow_up_date:Tindak lanjut:d|follow_up_note:Isi tindak lanjut|entity_id:ID badan usaha")],
      search_fields=["customer_name", "employee_name", "notes"], owner_scope="sales_visits"),
    S("crm_leads", "Prospek", "Penjualan", "crm_leads", ("customer", "view"),
      "name:Nama|company:Perusahaan|phone:Telepon|owner_name:Sales",
      extra=[C("stage", "Tahap", enum="domain:lead_stage"), C("est_value", "Nilai perkiraan", "money"),
             C("lost_reason", "Alasan gagal", enum="domain:lead_lost_reason"),
             *cols("source:Sumber|owner_id:ID sales|lost_note:Catatan gagal|created_at:Dibuat:t|updated_at:Terakhir berubah:t|entity_id:ID badan usaha")],
      search_fields=["name", "company", "phone"], owner_scope="crm_leads"),
]
