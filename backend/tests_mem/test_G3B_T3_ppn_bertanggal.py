"""G3-B T3 — tarif PPN bertanggal (jalur uang; rencana `docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`;
audit 29 Nov 05 §D, 08-NL-06).

Kunci `tax.ppn_rate`, `tax.dpp_nilai_lain`, `tax.ppn_mode`, `tax.dpp_nilai_lain_pembilang`, `_penyebut` menjadi bertanggal
(nilai lama = nilai awal). Tarif TIDAK diubah (H4): uji memakai 13 % sebagai tarif SINTETIS, bukan tarif nyata.

Fixture (disisipkan langsung): nilai lama PT `ent_ksc` di `system_settings`, PO pemasok ber-PPN. Alur (API): tagihan
pemasok `POST /api/vendor-bills` (draf, `bill_date` sebelum tanggal berlaku tarif sintetis).

Hitungan tangan (harga belum termasuk PPN, DPP nilai lain 11/12):
- Rp 1.000.000 · 12 % × 11/12 = 11 % → PPN Rp 110.000 · total Rp 1.110.000 (bawaan, sama dengan hari ini)
- PT dengan nilai lama 10 % tanpa DPP nilai lain → PPN Rp 100.000
- PT bukan PKP (`ent_kanda`) → PPN 0
- tarif sintetis 13 % × 11/12 = 11,9166…% → Rp 100.000 → PPN Rp 11.916,67; tarif lama → Rp 11.000
"""
from __future__ import annotations

import datetime as _dt
import uuid
from datetime import timedelta, timezone

import pytest

import config_registry as registry
from core_utils import now_iso
from services import config_resolver as resolver
from services import tax_config_service as tcs
from services.config_service import compute_tax

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
PPN_KUNCI = ("tax.ppn_rate", "tax.dpp_nilai_lain", "tax.ppn_mode", "tax.dpp_nilai_lain_pembilang",
             "tax.dpp_nilai_lain_penyebut")


def _hari(delta: int) -> str:
    return (_dt.datetime.now(timezone(timedelta(hours=7))) + timedelta(days=delta)).date().isoformat()


async def _bersihkan(db) -> None:
    await db.config_values.delete_many({"key": {"$in": list(PPN_KUNCI)}})
    await db.system_settings.update_one({"scope": KSC}, {"$unset": {"tax.ppn_rate": "", "tax.dpp_nilai_lain": ""}})
    await db.system_settings.update_one({"scope": "global"}, {"$set": {"tax.ppn_rate": 12.0}})


def test_G3B_T3_U0_kunci_ppn_bertanggal_nilai_lama_awal():
    for k in PPN_KUNCI:
        e = registry.require(k)
        assert e["bertanggal"] is True and e["awal_dari_lama"] is True, k
        assert {"permission", "scopes", "bertanggal"} <= registry.eksplisit(k), k
    # tarif tidak berubah (H4)
    assert registry.default_of("tax.ppn_rate") == 12.0
    assert (registry.default_of("tax.dpp_nilai_lain_pembilang"), registry.default_of("tax.dpp_nilai_lain_penyebut")) \
        == (11, 12)


async def test_G3B_T3_U1_angka_hari_ini_sama_persis(aplikasi, db):
    await _bersihkan(db)
    try:
        bawaan = await compute_tax(1_000_000, KSC)
        assert (bawaan["ppn_rate"], bawaan["ppn_amount"], bawaan["grand_total"]) == (12.0, 110_000.0, 1_110_000.0)
        assert (await compute_tax(1_000_000, ""))["ppn_amount"] == 110_000.0
        # nilai lama khusus PT di penyimpanan lama (sebelum kunci bertanggal) tetap dipakai
        await db.system_settings.update_one({"scope": KSC}, {"$set": {"tax.ppn_rate": 10.0,
                                                                     "tax.dpp_nilai_lain": False}}, upsert=True)
        lama = await compute_tax(1_000_000, KSC)
        assert (lama["ppn_rate"], lama["ppn_amount"]) == (10.0, 100_000.0)
        # PT bukan PKP: penimpa terdaftar → 0
        assert (await compute_tax(1_000_000, KANDA))["ppn_amount"] == 0.0
        # layar umum (`/settings/effective` → bagian pajak) membaca nilai yang sama
        assert (await tcs.bagian_pajak_layar(KSC))["ppn_rate"] == 10.0
    finally:
        await _bersihkan(db)


async def test_G3B_T3_U2_tanggal_sebelum_perubahan_tetap_tarif_lama(aplikasi, db, monkeypatch):
    await _bersihkan(db)
    try:
        await resolver.set_value("tax.ppn_rate", 13.0, reason="uji G3-B tarif sintetis", effective_from="2027-01-01")
        assert (await tcs.tax_settings(KSC, resolver.saat_tanggal("2026-12-31")))["ppn_rate"] == 12.0
        assert (await tcs.tax_settings(KSC, resolver.saat_tanggal("2027-01-01")))["ppn_rate"] == 13.0

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return _dt.datetime(2027, 2, 1, tzinfo=timezone.utc)

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        # sesudah jadwal diterapkan: tanggal lampau tetap tarif lama (kode lama: proyeksi → 13 terbaca untuk Desember)
        assert (await tcs.tax_settings(KSC, resolver.saat_tanggal("2026-12-31")))["ppn_rate"] == 12.0
        assert (await tcs.tax_settings("", resolver.saat_tanggal("2026-12-31")))["ppn_rate"] == 12.0
        doc = await db.system_settings.find_one({"scope": "global"}, {"_id": 0})
        assert doc["tax"]["ppn_rate"] == 12.0
        hasil = await compute_tax(1_000_000, KSC, at=resolver.saat_tanggal("2026-12-31"))
        assert hasil["ppn_amount"] == 110_000.0
    finally:
        await _bersihkan(db)


@pytest.fixture(scope="module")
async def po_ppn(db):
    pid, sid, wid = (f"{a}_g3b_{uuid.uuid4().hex[:8]}" for a in ("prd", "sup", "wh"))
    await db.products.insert_one({"id": pid, "name": "Kain Uji G3-B", "sku": f"SKU-{pid}", "base_unit": "meter",
                                  "harga_pokok": 10_000, "price": 15_000, "is_active": True})
    await db.suppliers.insert_one({"id": sid, "name": "Pemasok Uji G3-B", "is_active": True, "entity_id": KSC})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji G3-B", "entity_id": KSC, "is_active": True})
    po = {"id": f"po_g3b_{uuid.uuid4().hex[:8]}", "po_number": "PO/G3B/1", "entity_id": KSC, "status": "approved",
          "supplier_id": sid, "supplier_name": "Pemasok Uji G3-B", "warehouse_id": wid, "tax_mode": "ppn",
          "items": [{"line_id": "L1", "product_id": pid, "sku": f"SKU-{pid}", "product_name": "Kain Uji G3-B",
                     "unit": "meter", "quantity": 100.0, "price": 10_000.0, "discount_percent": 0.0,
                     "subtotal": 1_000_000.0, "line_total": 1_000_000.0, "received_qty": 100.0}],
          "total_amount": 1_000_000.0, "net_subtotal": 1_000_000.0, "dpp": 916_666.67, "ppn_amount": 110_000.0,
          "grand_total": 1_110_000.0, "timeline": [], "created_at": now_iso()}
    await db.purchase_orders.insert_one(dict(po))
    return {"po": po, "pid": pid}


async def test_G3B_T3_U3_tagihan_pemasok_memakai_tarif_pada_tanggal_tagihan(klien, kepala_admin, db, po_ppn):
    await _bersihkan(db)
    try:
        # tarif sintetis 13 % berlaku sejak 30 hari lalu (sudah berlaku hari ini)
        await resolver.set_value("tax.ppn_rate", 13.0, reason="uji G3-B tarif sintetis", effective_from=_hari(-30))

        async def _tagih(bill_date: str) -> dict:
            r = await klien.post("/api/vendor-bills", headers=kepala_admin, json={
                "po_id": po_ppn["po"]["id"], "supplier_invoice_no": f"INV-{uuid.uuid4().hex[:6]}",
                "submit_now": False, "bill_date": bill_date,
                "items": [{"product_id": po_ppn["pid"], "po_line_id": "L1", "billed_qty": 10, "price": 10_000}]})
            assert r.status_code == 200, r.text
            return r.json()

        lama = await _tagih(_hari(-60))     # sebelum tarif sintetis berlaku → 12 % × 11/12 × Rp 100.000
        assert (lama["ppn_rate"], lama["ppn_amount"]) == (12.0, 11_000.0)
        baru = await _tagih(_hari(0))       # sesudahnya → 13 % × 11/12 × Rp 100.000 = Rp 11.916,67
        assert (baru["ppn_rate"], baru["ppn_amount"]) == (13.0, 11_916.67)
        r = await klien.post("/api/vendor-bills", headers=kepala_admin, json={
            "po_id": po_ppn["po"]["id"], "supplier_invoice_no": "INV-SALAH", "submit_now": False,
            "bill_date": "bukan tanggal",
            "items": [{"product_id": po_ppn["pid"], "po_line_id": "L1", "billed_qty": 1, "price": 10_000}]})
        assert r.status_code == 400 and "Tanggal tagihan" in r.text
    finally:
        await _bersihkan(db)


# ── U4 (rencana T3; perbaikan putaran 1, I2) — pesanan baru = tarif hari ini + potret; hitung ulang = potret ─────────
# Pembuatan pesanan memakai `compute_order_pricing(items, PT)` (sama dengan `routers/sales_orders.py`); hitung ulang
# (amandemen, tutup sisa, potong, persetujuan) memakai `snapshot=potret_dokumen(order)` (sama dengan
# `services/amendment_service.py`). Tarif sintetis 13 % dijadwalkan BESOK.
# Hitungan (Rp 1.000.000, harga belum termasuk PPN, DPP nilai lain 11/12):
#   hari ini 12 % × 11/12 = 11 % → PPN 110.000 · potret 12 %
#   lusa (13 % sudah diterapkan): pesanan BARU 13 % × 11/12 → PPN 119.166,67; pesanan LAMA dihitung ulang → tetap 110.000
async def test_G3B_T3_U4_pesanan_baru_dan_hitung_ulang_pesanan_lama(aplikasi, db, monkeypatch):
    from services.config_service import compute_order_pricing
    await _bersihkan(db)
    baris = [{"product_id": "prd_g3b_u4", "price": 1_000_000, "quantity": 1}]
    try:
        await resolver.set_value("tax.ppn_rate", 13.0, reason="uji G3-B tarif sintetis", effective_from=_hari(1))
        hari_ini = await compute_order_pricing([dict(b) for b in baris], KSC)
        assert (hari_ini["ppn_rate"], hari_ini["ppn_amount"], hari_ini["tax_snapshot"]["ppn_rate"]) \
            == (12.0, 110_000.0, 12.0)
        pesanan = {"id": "so_g3b_u4", "entity_id": KSC, **hari_ini}

        lusa = _dt.datetime.now(timezone.utc) + timedelta(days=2)

        class _Jam(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return lusa

        monkeypatch.setattr(resolver, "datetime", _Jam)
        await resolver.apply_due_values()
        baru = await compute_order_pricing([dict(b) for b in baris], KSC)
        ulang = await compute_order_pricing([dict(b) for b in baris], KSC,
                                            snapshot=tcs.potret_dokumen(pesanan))
        monkeypatch.setattr(resolver, "datetime", _dt.datetime)
        assert (baru["ppn_rate"], baru["ppn_amount"], baru["tax_snapshot"]["ppn_rate"]) == (13.0, 119_166.67, 13.0)
        assert (ulang["ppn_rate"], ulang["ppn_amount"], ulang["grand_total"]) == (12.0, 110_000.0, 1_110_000.0)
    finally:
        await _bersihkan(db)
