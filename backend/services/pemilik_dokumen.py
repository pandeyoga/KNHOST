"""G1-C — SATU penyaring kepemilikan per koleksi, dipakai daftar layar DAN unduhan Pusat Export.

Kenapa ada: unduhan punya penyaring sendiri (`created_by` = id akun) sementara dokumennya menyimpan nama atau email,
sehingga sales mengunduh berkas kosong. Sekarang aturan "milik saya" ditulis sekali di sini; daftar dan unduhan yang
dibuka orang yang sama berisi baris yang sama.

Aturan "milik" untuk peran yang cakupan datanya bukan "semua" (`services/data_scope.py`; dirinya + anggota timnya):
* pesanan        → `sales_ownership.owner_clause` (pembuat, `sales_id`, tim pesanan);
* pelanggan      → `customer_service.own_customer_clause` (PIC, tim pelanggan, pelanggan umum PT);
* dokumen lain   → dokumen atas PESANAN miliknya (pesanan lama tetap miliknya walau tokonya pindah, O1-6) ATAU atas
                   TOKO miliknya (ia melihat piutang tokonya sendiri, O1-7), ATAU dokumen yang ia ajukan sendiri.
Pemilik selalu dibandingkan dengan ID akun; nama hanya untuk tampilan.

Menambah dataset ekspor: isi `owner_scope` dengan nama aturan di `ATURAN`, atau `owner_open` dengan ALASAN bila daftar
layarnya memang terbuka untuk semua yang berizin. Dataset yang memuat pelanggan/sales tanpa keduanya ditolak untuk
peran bercakupan terbatas (`export_engine._owner_clause`), dan uji `test_GB_G1-C_cakupan_unduhan` merah.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from db import db
from services import sales_ownership
from services.data_scope import in_clause, own_scoped, owner_ids

Klausa = Dict[str, Any]


async def _pesanan_saya(actor: Dict[str, Any]) -> List[str]:
    return await db.sales_orders.distinct("id", sales_ownership.owner_clause(actor))


async def _toko_saya(actor: Dict[str, Any]) -> List[str]:
    from services.customer_service import own_customer_clause
    return await db.customers.distinct("id", own_customer_clause(actor))


async def _akun(actor: Dict[str, Any]) -> Any:
    return in_clause(await owner_ids(actor) or [str(actor.get("id") or "") or "__tanpa_pemilik__"])


def _atas(*, pesanan: Sequence[str] = (), toko: Sequence[str] = (), akun: Sequence[str] = (),
          retur: Sequence[str] = ()) -> Callable[[Dict[str, Any]], Awaitable[Klausa]]:
    """Penyusun aturan: dokumen yang salah satu kolomnya menunjuk pesanan / toko / retur / akun milik pelaku."""
    async def klausa_(actor: Dict[str, Any]) -> Klausa:
        ors: List[Klausa] = []
        if pesanan or retur:
            ids = await _pesanan_saya(actor)
            ors += [{f: {"$in": ids}} for f in pesanan]
        if retur:
            rid = await db.sales_returns.distinct("id", await sales_ownership.return_clause(actor, mine=True))
            ors += [{f: {"$in": rid}} for f in retur]
        if toko:
            ids = await _toko_saya(actor)
            ors += [{f: {"$in": ids}} for f in toko]
        if akun:
            v = await _akun(actor)
            ors += [{f: v} for f in akun]
        return {"$or": ors}
    return klausa_


async def _pesanan(actor: Dict[str, Any]) -> Klausa:
    return sales_ownership.owner_clause(actor)


async def _pelanggan(actor: Dict[str, Any]) -> Klausa:
    from services.customer_service import own_customer_clause
    return own_customer_clause(actor)


async def _retur(actor: Dict[str, Any]) -> Klausa:
    return await sales_ownership.return_clause(actor, mine=True)


async def _kunjungan(actor: Dict[str, Any]) -> Klausa:
    from services.kunjungan_service import klausa_sales
    return await klausa_sales(await owner_ids(actor) or [str(actor.get("id") or "")])


#: nama koleksi → aturan pemiliknya (satu-satunya tempat).
ATURAN: Dict[str, Callable[[Dict[str, Any]], Awaitable[Klausa]]] = {
    "sales_orders": _pesanan,
    "customers": _pelanggan,
    "sales_returns": _retur,
    "return_grade_impairments": _atas(retur=("return_id",)),
    "shipments": _atas(pesanan=("order_id",)),
    "ar_receipts": _atas(pesanan=("allocations.order_id",), toko=("customer_id",), akun=("created_by",)),
    "tax_invoices": _atas(pesanan=("order_id",), toko=("customer_id",)),
    "credit_notes": _atas(pesanan=("order_id",), toko=("customer_id",)),
    "credit_overrides": _atas(toko=("customer_id",), akun=("requested_by_id",)),
    "store_credit_ledger": _atas(toko=("customer_id",)),
    "payment_variance_decisions": _atas(toko=("customer_id",)),
    # Harga khusus dari checkout menyimpan nama di `requested_by` dan id akun di `requested_by_id`.
    "price_approvals": _atas(akun=("requested_by", "requested_by_id")),
    "doc_amendments": _atas(pesanan=("doc_id",), akun=("proposed_by_id",)),
    "sales_targets": _atas(akun=("sales_id",)),
    "design_requests": _atas(akun=("assigned_to",)),
    "ekatalog": _atas(akun=("sales_id",)),   # G8-A
    "visit_plans": _atas(akun=("sales_id",)),   # G6-D
    "crm_leads": _atas(akun=("owner_id",)),   # G6-D
    "sales_visits": _kunjungan,   # G6-D: dataset atas `hr_visits`; kunjungan lama dikenali lewat karyawannya
}

#: Koleksi yang DAFTAR LAYARNYA terbuka untuk semua yang berizin di PT itu (belum ada keputusan pemilik yang menutup).
#: Memindahkan nama ke `ATURAN` langsung menutup daftar dan unduhannya bersamaan.
TERBUKA: Dict[str, str] = {
    "special_orders": "Daftar Pesanan Khusus terbuka untuk semua sales di PT itu; menunggu keputusan pemilik",
    "logistics_deliveries": "Kirim Barang dibaca semua sales untuk melacak kiriman (FB-02); menunggu keputusan pemilik",
}


async def klausa(koleksi: str, actor: Optional[Dict[str, Any]]) -> Optional[Klausa]:
    """Klausa "milik pelaku" untuk `koleksi`; `None` = tidak disaring (cakupan "semua" atau koleksi terbuka)."""
    if not own_scoped(actor) or koleksi in TERBUKA:
        return None
    return await ATURAN[koleksi](actor or {})


async def saring(koleksi: str, query: Dict[str, Any], actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Tempelkan aturan pemilik ke kueri daftar (lewat `$and`, tidak menimpa `$or` yang sudah ada)."""
    return sales_ownership.merge(query, await klausa(koleksi, actor) or {})


def perlu_pemilik(ds: Dict[str, Any]) -> bool:
    """Dataset ekspor yang barisnya menunjuk pelanggan atau sales → wajib menyatakan pemilik atau alasan terbuka."""
    jalur = [str(c.get("path") or "") for c in ds.get("columns") or []]
    return (ds.get("collection") in ATURAN or ds.get("collection") in TERBUKA
            or any(j.get("id") == "customer" for j in ds.get("joins") or [])
            or any("customer" in p or p in ("sales_name", "sales_id") for p in jalur))


def aturan_dataset(ds: Dict[str, Any]) -> str:
    """Pernyataan pemilik sebuah dataset: nama aturan (`owner_scope`) atau alasan terbuka; "" = lupa dinyatakan."""
    return str(ds.get("owner_scope") or ds.get("owner_open") or TERBUKA.get(ds.get("collection") or "") or "")


async def klausa_dataset(ds: Dict[str, Any], actor: Optional[Dict[str, Any]]) -> Optional[Klausa]:
    """Aturan pemilik sebuah dataset ekspor. Dataset ber-pelanggan yang lupa menyatakannya → `LookupError`."""
    if not own_scoped(actor):
        return None
    if ds.get("owner_scope"):
        return await klausa(ds["owner_scope"], actor)
    if perlu_pemilik(ds) and not aturan_dataset(ds):
        raise LookupError(ds.get("id") or "")
    return None


# ─── Lini & barang eksklusif ────────────────────────────────────────────────────────────────────────────────────────
#: koleksi → kolom lini yang dipakai pagar `line_scope` DAFTARNYA (dokumen tanpa lini tetap terlihat).
LINI: Dict[str, str] = {
    **{k: "line_codes" for k in ("sales_orders", "sales_returns", "purchase_orders", "purchase_requisitions",
                                 "purchase_returns", "warehouse_transfers")},
    **{k: "line_code" for k in ("products", "product_templates", "inventory_rolls", "inventory_lots", "wms_tasks",
                                "inspections", "makloon_orders", "design_requests", "design_gallery", "md_specs",
                                "md_samples")},
}
#: Katalog: barang eksklusif sales lain dan tahap bahan yang tidak dijual tidak tampil bagi Sales (PS-20, IMP-12).
KATALOG = ("products", "product_templates")


async def klausa_barang(koleksi: str, actor: Optional[Dict[str, Any]]) -> Klausa:
    """Pagar lini akun + barang eksklusif yang sama dengan daftar layarnya; `{}` = tidak dibatasi."""
    from services import line_scope, product_exclusivity
    q: Klausa = {}
    if koleksi in KATALOG:
        await product_exclusivity.refresh_hidden_stages()
        q = product_exclusivity.visibility_query(actor)
    return line_scope.narrow(q, actor, field=LINI[koleksi]) if koleksi in LINI else q
