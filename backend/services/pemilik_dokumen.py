"""G1-C — SATU penyaring kepemilikan per koleksi, dipakai daftar layar DAN unduhan Pusat Export.

G1-E — aturan koleksi yang juga dibuka per dokumen ditulis di `entity_scope.OWNER_SCOPE` (`services/owner_scope.py`);
berkas ini memakainya apa adanya, jadi daftar, rincian, dan unduhan tidak bisa berselisih. Yang ditulis di sini hanya
koleksi yang belum punya pagar per dokumen (`ATURAN_SENDIRI`).

Kenapa ada: unduhan punya penyaring sendiri (`created_by` = id akun) sementara dokumennya menyimpan nama atau email,
sehingga sales mengunduh berkas kosong. Sekarang aturan "milik saya" ditulis sekali di sini; daftar dan unduhan yang
dibuka orang yang sama berisi baris yang sama.

Aturan "milik" untuk peran yang cakupan datanya bukan "semua" (`services/data_scope.py`; dirinya + anggota timnya):
* pesanan        → `sales_ownership.owner_clause` (pembuat, `sales_id`, tim pesanan);
* pelanggan      → `customer_service.own_customer_clause` (PIC, tim pelanggan, pelanggan umum PT);
* dokumen lain   → dokumen atas PESANAN miliknya (pesanan lama tetap miliknya walau tokonya pindah, O1-6) ATAU atas
                   TOKO miliknya (ia melihat piutang tokonya sendiri, O1-7), ATAU dokumen yang ia ajukan sendiri.
Pemilik selalu dibandingkan dengan ID akun; nama hanya untuk tampilan.

Menambah dataset ekspor: isi `owner_scope` dengan nama koleksi di `ATURAN`, atau `owner_open` dengan ALASAN bila daftar
layarnya memang terbuka untuk semua yang berizin. Dataset yang memuat pelanggan/sales tanpa keduanya ditolak untuk
peran bercakupan terbatas (`export_engine._owner_clause`), dan uji `test_GB_G1-C_cakupan_unduhan` merah.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, FrozenSet, List, Optional, Sequence

from db import db
from entity_scope import OWNER_SCOPE
from services import owner_scope, sales_ownership
from services.data_scope import in_clause, own_scoped, owner_ids

Klausa = Dict[str, Any]


async def _akun(actor: Dict[str, Any]) -> Any:
    return in_clause(await owner_ids(actor) or [str(actor.get("id") or "") or "__tanpa_pemilik__"])


def _atas(*, pesanan: Sequence[str] = (), akun: Sequence[str] = (),
          retur: Sequence[str] = ()) -> Callable[[Dict[str, Any]], Awaitable[Klausa]]:
    """Penyusun aturan: dokumen yang salah satu kolomnya menunjuk pesanan / retur / akun milik pelaku."""
    async def klausa_(actor: Dict[str, Any]) -> Klausa:
        ors: List[Klausa] = []
        if pesanan:
            ids = await owner_scope.pesanan_saya(actor)
            ors += [{f: {"$in": ids}} for f in pesanan]
        if retur:
            rid = await db.sales_returns.distinct("id", await owner_scope.klausa_pemilik(actor, "sales_returns"))
            ors += [{f: {"$in": rid}} for f in retur]
        if akun:
            v = await _akun(actor)
            ors += [{f: v} for f in akun]
        return {"$or": ors}
    return klausa_


async def _kunjungan(actor: Dict[str, Any]) -> Klausa:
    from services.kunjungan_service import klausa_sales
    return await klausa_sales(await owner_ids(actor) or [str(actor.get("id") or "")])


#: Koleksi yang aturannya HANYA dipakai daftar & unduhan (belum punya pagar per dokumen di `OWNER_SCOPE`).
ATURAN_SENDIRI: Dict[str, Callable[[Dict[str, Any]], Awaitable[Klausa]]] = {
    "return_grade_impairments": _atas(retur=("return_id",)),
    "shipments": _atas(pesanan=("order_id",)),
    # Harga khusus dari checkout menyimpan nama di `requested_by` dan id akun di `requested_by_id`.
    "price_approvals": _atas(akun=("requested_by", "requested_by_id")),
    "sales_targets": _atas(akun=("sales_id",)),
    "design_requests": _atas(akun=("assigned_to",)),
    "ekatalog": _atas(akun=("sales_id",)),   # G8-A
    "visit_plans": _atas(akun=("sales_id",)),   # G6-D
    "crm_leads": _atas(akun=("owner_id",)),   # G6-D
    "sales_visits": _kunjungan,   # G6-D: dataset atas `hr_visits`; kunjungan lama dikenali lewat karyawannya
}
#: Semua koleksi yang aturan pemiliknya sudah ditulis (registri bersama + `ATURAN_SENDIRI`).
ATURAN: FrozenSet[str] = frozenset(OWNER_SCOPE) | frozenset(ATURAN_SENDIRI)

#: Koleksi yang DAFTAR LAYARNYA terbuka untuk semua yang berizin di PT itu (belum ada keputusan pemilik yang menutup).
#: Memindahkan nama ke `OWNER_SCOPE` / `ATURAN_SENDIRI` langsung menutup daftar dan unduhannya bersamaan.
TERBUKA: Dict[str, str] = {
    "special_orders": "Daftar Pesanan Khusus terbuka untuk semua sales di PT itu; menunggu keputusan pemilik",
    "logistics_deliveries": "Kirim Barang dibaca semua sales untuk melacak kiriman (FB-02); menunggu keputusan pemilik",
}


async def klausa(koleksi: str, actor: Optional[Dict[str, Any]]) -> Optional[Klausa]:
    """Klausa "milik pelaku" untuk `koleksi`; `None` = tidak disaring (cakupan "semua" atau koleksi terbuka)."""
    if not own_scoped(actor) or koleksi in TERBUKA:
        return None
    if koleksi in OWNER_SCOPE:
        return await owner_scope.klausa_pemilik(actor, koleksi)
    return await ATURAN_SENDIRI[koleksi](actor or {})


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
