"""G2-B T2 (11-D-26, D-27; keputusan pemilik M28/O0-3, M26 b) — satu daftar jenis "uang dibayar klien" dibaca mesin
komisi, KPI sales, dan Capaian; satu pembaca bulan bayar; bulan komisi yang sudah final tidak berubah (versi aturan).

Fixture (DISISIP langsung): tarif kategori `G2BT2` Rp 500/m tanpa batas margin; tiap uji punya sales + pelanggan sendiri.
Pesanan 200 m @ 50.000 = 10.000.000 → komisi penuh 200 × 500 = 100.000.

Hitung tangan:
  U1 bulan terbuka (Nov 2026). A: kas 9 jt + hapus sisa 1 jt → fraksi 0,9 → 90.000 (mesin lama 100.000).
     B: kas 8,5 jt + nota kredit 1 jt + saldo kredit 0,5 jt → fraksi 0,85 → 85.000 (lama 100.000).
     KPI `total_collected` = 9 jt + 8,5 jt = 17,5 jt (lama 20 jt).
  U2 bulan FINAL (Okt 2026, catatan finalisasi tanpa `versi_aturan` = aturan lama): kas 9 jt + hapus sisa 1 jt → 100.000
     (sama dengan mesin lama; bulan final tidak berubah). KPI Oktober 10 jt.
  U3 pengaturan PT `ent_ksc` memuat `hapus_sisa` → A = 100.000; sales PT `ent_kanda` berpesanan sama tetap 90.000.
  U4 Capaian (uang masuk) membaca pengaturan yang sama: bawaan 9 jt; dengan `hapus_sisa` 10 jt.
  U5 (M26 b) September final (finalized 2 Okt). Bayar 10 jt bertanggal 28 Sep, DICATAT 5 Okt (`recorded_at`) → masuk
     Oktober: Sep 0, Okt 100.000 (mesin lama: Sep 100.000).
  U6 catatan finalisasi: hasil mesin membawa `versi_aturan` 1 → catatan baru versi 1; finalisasi ulang catatan lama yang
     masih berlaku (tanpa versi) tidak menaikkan versi.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
GT = 200 * 50_000
#: Putaran 2 — kunci `bertanggal`: nilai dibaca pada AKHIR bulan komisi. Uji menyimpan pengaturan dengan waktu berlaku
#: TETAP di dalam November (bulan terbuka relatif ke waktu itu), bukan "sekarang" — tidak bergantung jam dinding (dulu
#: merah mulai 1 Des 2026 WIB). Pemulihan memakai waktu berlaku yang sama (baris terbaru menang) supaya uji lain yang
#: membaca November mendapat bawaan lagi.
BERLAKU_NOV = "2026-11-05T00:00:00+07:00"


def _items() -> List[Dict[str, Any]]:
    return [{"product_id": "prd_g2bt2", "sku": "G2BT2", "product_name": "Kain G2BT2", "category": "G2BT2",
             "quantity": 200, "base_quantity": 200, "unit": "meter", "base_unit": "meter", "price": 50_000,
             "line_total": GT, "discount_percent": 0, "unit_cost": 0}]


def _bayar(jumlah: float, kind: str, tgl: str, **lain) -> Dict[str, Any]:
    return {"id": f"pay_{kind}_{jumlah}_{tgl[:10]}", "kind": kind, "amount": jumlah, "date": tgl, "created_at": tgl,
            **lain}


async def _pesanan(db, so_id: str, cust: str, bayar: List[Dict[str, Any]], *, ent: str = KSC,
                   dibuat: str = "2026-11-02T03:00:00+00:00") -> None:
    await db.sales_orders.insert_one({
        "id": so_id, "number": f"SO/G2BT2/{so_id[-4:].upper()}", "entity_id": ent, "customer_id": cust,
        "status": "completed", "items": _items(), "subtotal": GT, "grand_total": GT, "payments": bayar,
        "created_at": dibuat})


@pytest.fixture(scope="module")
async def f(db, akun):
    u: Dict[str, Dict[str, Any]] = {}
    for kode, ent in (("u1", KSC), ("u2", KSC), ("u3k", KANDA), ("u5", KSC), ("u6", KSC)):
        u[kode] = await akun("sales", entitas=(ent,))
        await db.customers.insert_one({"id": f"cus_g2bt2_{kode}", "name": f"Toko G2BT2 {kode}", "entity_id": ent,
                                       "status": "active", "assigned_sales_id": u[kode]["id"]})
    await db.incentive_rates.insert_many([
        {"id": f"rate_g2bt2_{e}", "entity_id": e, "category": "G2BT2", "per_unit_amount": 500.0, "margin_cap_pct": 0.0,
         "status": "active"} for e in (KSC, KANDA)])
    nov = "2026-11-10T03:00:00+00:00"
    await _pesanan(db, "so_g2bt2_u1a", "cus_g2bt2_u1", [_bayar(9_000_000, "kas", nov), _bayar(1_000_000, "hapus_sisa", nov)])
    await _pesanan(db, "so_g2bt2_u1b", "cus_g2bt2_u1", [
        _bayar(8_500_000, "kas", nov), _bayar(1_000_000, "nota_kredit", nov), _bayar(500_000, "saldo_kredit", nov)])
    okt = "2026-10-10T03:00:00+00:00"
    await _pesanan(db, "so_g2bt2_u2", "cus_g2bt2_u2", [_bayar(9_000_000, "kas", okt), _bayar(1_000_000, "hapus_sisa", okt)],
                   dibuat="2026-10-02T03:00:00+00:00")
    await db.commission_carry_balances.insert_one({   # Oktober difinalkan sebelum paket KB-0 (tanpa versi_aturan)
        "id": "cmsb_g2bt2_u2", "entity_id": KSC, "sales_id": u["u2"]["id"], "period": "2026-10", "carry_out": 0.0,
        "carry_in": 0.0, "commission_raw": 100_000.0, "total": 100_000.0, "journal_id": "",
        "finalized_at": "2026-11-01T02:00:00+00:00"})
    await _pesanan(db, "so_g2bt2_u3k", "cus_g2bt2_u3k", [_bayar(9_000_000, "kas", nov), _bayar(1_000_000, "hapus_sisa", nov)],
                   ent=KANDA)
    await _pesanan(db, "so_g2bt2_u5", "cus_g2bt2_u5",
                   [_bayar(GT, "kas", "2026-09-28T03:00:00+00:00", recorded_at="2026-10-05T03:00:00+00:00")],
                   dibuat="2026-09-01T03:00:00+00:00")
    await db.commission_carry_balances.insert_one({
        "id": "cmsb_g2bt2_u5", "entity_id": KSC, "sales_id": u["u5"]["id"], "period": "2026-09", "carry_out": 0.0,
        "total": 0.0, "journal_id": "", "finalized_at": "2026-10-02T02:00:00+00:00"})
    return {"u": u}


async def _komisi(f, kode: str, period: str = "2026-11", ent: str = KSC) -> float:
    from services import sales_force_service as sf
    return (await sf.compute_commission(f["u"][kode]["id"], period, ent))["total_incentive"]


async def test_G2B_T2_U1_bulan_terbuka_hanya_uang_masuk(f):
    from services import sales_force_service as sf
    hasil = await sf.compute_commission(f["u"]["u1"]["id"], "2026-11", KSC)
    assert hasil["total_incentive"] == 90_000 + 85_000
    assert hasil["versi_aturan"] == 1
    kpi = await sf.sales_kpi(f["u"]["u1"]["id"], "2026-11", KSC)
    assert kpi["total_collected"] == 17_500_000


async def test_G2B_T2_U2_bulan_final_aturan_lama(f):
    from services import sales_force_service as sf
    assert await _komisi(f, "u2", "2026-10") == 100_000
    assert (await sf.sales_kpi(f["u"]["u2"]["id"], "2026-10", KSC))["total_collected"] == 10_000_000


async def test_G2B_T2_U3_pengaturan_per_pt(f):
    from services import config_resolver as resolver
    assert await _komisi(f, "u3k", ent=KANDA) == 90_000
    await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank", "hapus_sisa"],
                             scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B T2",
                             effective_from=BERLAKU_NOV)
    try:
        assert await _komisi(f, "u1") == 100_000 + 85_000
        assert await _komisi(f, "u3k", ent=KANDA) == 90_000   # PT lain tidak ikut
    finally:
        await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank"],
                                 scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B T2 pulih",
                                 effective_from=BERLAKU_NOV)


async def test_G2B_T2_U3b_nilai_tak_sah_ditolak():
    from services import config_resolver as resolver
    with pytest.raises(resolver.ConfigWriteError, match="bukan_jenis"):   # putaran 1 (M9) — bukan Exception umum
        await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "bukan_jenis"], scope_type="entity",
                                 scope_id=KSC, actor="uji", reason="uji G2-B T2 tak sah")


async def test_G2B_T2_U4_capaian_membaca_pengaturan_yang_sama(f):
    from services import config_resolver as resolver
    from services import incentive_facts
    from services.incentive_me import capaian_saya
    await incentive_facts.rebuild()   # fakta pencairan dari pesanan yang disisip (pola KM-T2)
    sid = f["u"]["u1"]["id"]
    # Capaian: Σ uang masuk pesanan A (kas 9 jt; hapus sisa tidak) + B (kas 8,5 jt) = 17,5 jt
    assert (await capaian_saya(KSC, sid, "2026-11"))["uang_masuk"] == 17_500_000
    await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank", "hapus_sisa"],
                             scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B T2",
                             effective_from=BERLAKU_NOV)
    try:
        assert (await capaian_saya(KSC, sid, "2026-11"))["uang_masuk"] == 18_500_000
    finally:
        await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank"],
                                 scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B T2 pulih",
                                 effective_from=BERLAKU_NOV)


async def test_G2B_T2_U5_bayar_mundur_ke_bulan_final_masuk_bulan_catat(f):
    assert await _komisi(f, "u5", "2026-09") == 0
    assert await _komisi(f, "u5", "2026-10") == 100_000


async def test_G2B_T2_U6_catatan_finalisasi_menyimpan_versi(db, f):
    from services.commission_rules import catat_saldo_potongan, penilai_versi
    sid = f["u"]["u6"]["id"]
    n = await catat_saldo_potongan(KSC, "2026-08", [{"sales_id": sid, "total": 0, "carry_out": 0.0,
                                                     "versi_aturan": 1}], oleh="uji", sumber="uji")
    assert n == 1
    doc = await db.commission_carry_balances.find_one({"sales_id": sid, "period": "2026-08"})
    assert doc["versi_aturan"] == 1
    assert await penilai_versi(sid, KSC)(KSC, "2026-08") == 1
    # finalisasi ulang catatan lama (u2, Oktober, tanpa versi) yang masih berlaku: versi TIDAK naik
    sid2 = f["u"]["u2"]["id"]
    await catat_saldo_potongan(KSC, "2026-10", [{"sales_id": sid2, "total": 100_000, "carry_out": 0.0,
                                                 "versi_aturan": 1}], oleh="uji", sumber="uji")
    lama = await db.commission_carry_balances.find_one({"sales_id": sid2, "period": "2026-10"})
    assert "versi_aturan" not in lama
    assert await penilai_versi(sid2, KSC)(KSC, "2026-10") == 0
    # bulan tanpa finalisasi = aturan kini
    assert await penilai_versi(sid, KSC)(KSC, "2026-11") == 1


async def test_G2B_T2_U7_akrual_membawa_versi(db, f):
    from services.gl_service import incentive_accrual_rincian
    await db.hr_employees.insert_one({   # akrual hanya untuk penerima yang bisa digaji (T6)
        "id": "emp_g2bt2_u1", "code": "EMP-G2BT2-U1", "name": "u1", "entity_id": KSC, "user_id": f["u"]["u1"]["id"],
        "status": "active", "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0", "bpjs_kes_enabled": False,
        "bpjs_tk_enabled": False, "join_date": "2025-01-01", "created_at": "2025-01-01T00:00:00+00:00"})
    _total, rincian = await incentive_accrual_rincian(KSC, "2026-11")
    baris = next(r for r in rincian if r["sales_id"] == f["u"]["u1"]["id"])
    assert (baris["total"], baris["versi_aturan"]) == (175_000, 1)


async def test_G2B_T2_U8_baris_bayar_baru_mencatat_saat_dicatat(db, akun):
    from services import ar_allocation_service as aas
    sales = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_g2bt2_u8", "name": "Toko G2BT2 u8", "entity_id": KSC,
                                   "status": "active", "assigned_sales_id": sales["id"]})
    await _pesanan(db, "so_g2bt2_u8", "cus_g2bt2_u8", [])
    await db.sales_orders.update_one({"id": "so_g2bt2_u8"}, {"$set": {"status": "confirmed"}})
    hasil = await aas.allocate(kind="kas", order_id="so_g2bt2_u8", amount=1_000_000, source_id="rcp_g2bt2_u8",
                               source_number="KW-U8", customer_id="cus_g2bt2_u8", entity_id=KSC,
                               date="2026-11-03T03:00:00+00:00", actor="uji")
    so = await db.sales_orders.find_one({"id": "so_g2bt2_u8"})
    row = next(p for p in so["payments"] if p["id"] == hasil["payment_id"])
    assert row["date"] == row["created_at"] == "2026-11-03T03:00:00+00:00"
    assert row["recorded_at"] > row["date"]
