"""G2-B perbaikan putaran 2 — D-26 satu daftar: mesin komisi, KPI sales, dan uang masuk Capaian membaca daftar jenis
"uang dibayar klien" yang SAMA per bulan sesudah pengaturan diubah. Kunci `insentif.jenis_uang_dibayar` `bertanggal`:
bulan terbuka = nilai pada akhir bulan itu; bulan final = potret di catatan finalisasi (`komisi_kb0.jenis_bulan`).

Fixture (DISISIP langsung): tarif kategori `G2BR2` Rp 500/m tanpa batas margin. Tiap pesanan 200 m @ 50.000 = 10 jt,
dibayar kas 9 jt + hapus sisa 1 jt bertanggal 10 bulan itu. Hapus sisa dihitung → komisi 100.000 & uang 10 jt; tidak →
90.000 & 9 jt.

Hitung tangan:
  U1 PT `ent_ksc`, Okt & Nov terbuka. Pengaturan PT memuat hapus sisa, berlaku 1 Nov 00.00 WIB (sesudah akhir Oktober).
     Okt: mesin 90.000 · KPI terkumpul 9 jt · Capaian uang masuk 9 jt. Nov: 100.000 · 10 jt · 10 jt.
     (Dulu: mesin & KPI membaca nilai akhir bulan tetapi kunci tidak bertanggal → nilai diproyeksikan ke penyimpanan
     lama dan terbaca untuk Oktober; Capaian membaca nilai SAAT INI.)
  U2 PT `ent_kanda`. Okt FINAL KB-0 dengan potret [kas, deposit, titipan_bank]; pengaturan PT memuat hapus sisa, berlaku
     1 Sep (nilai akhir Oktober pun memuatnya). Okt (potret): 90.000 · 9 jt · 9 jt. Nov terbuka: 100.000 · 10 jt · 10 jt.
Semua waktu berlaku TETAP di masa lalu → tidak bergantung jam dinding (diuji juga dengan jam disimulasikan Desember).
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
GT = 200 * 50_000
BAWAAN = ["kas", "deposit", "titipan_bank"]
DENGAN_HAPUS_SISA = ["kas", "deposit", "titipan_bank", "hapus_sisa"]


def _items() -> List[Dict[str, Any]]:
    return [{"product_id": "prd_g2br2", "sku": "G2BR2", "product_name": "Kain G2BR2", "category": "G2BR2",
             "quantity": 200, "base_quantity": 200, "unit": "meter", "base_unit": "meter", "price": 50_000,
             "line_total": GT, "discount_percent": 0, "unit_cost": 0}]


async def _pesanan(db, ent: str, sid: str, cus: str, bulan: str) -> None:
    tgl = f"2026-{bulan}-10T03:00:00+00:00"
    await db.sales_orders.insert_one({
        "id": f"so_g2br2_{ent}_{bulan}", "number": f"SO/G2BR2/{ent[-3:].upper()}{bulan}", "entity_id": ent,
        "customer_id": cus, "status": "completed", "items": _items(), "subtotal": GT, "grand_total": GT,
        "created_at": f"2026-{bulan}-02T03:00:00+00:00", "sales_attribution": [{"sales_id": sid, "split": 1.0}],
        "payments": [{"id": f"p1_g2br2_{ent}_{bulan}", "kind": "kas", "amount": 9_000_000, "date": tgl, "created_at": tgl},
                     {"id": f"p2_g2br2_{ent}_{bulan}", "kind": "hapus_sisa", "amount": 1_000_000, "date": tgl,
                      "created_at": tgl}]})


@pytest.fixture(scope="module")
async def f(db, akun):
    u: Dict[str, Dict[str, Any]] = {}
    for ent in (KSC, KANDA):
        u[ent] = await akun("sales", entitas=(ent,))
        cus = f"cus_g2br2_{ent}"
        await db.customers.insert_one({"id": cus, "name": f"Toko G2BR2 {ent}", "entity_id": ent, "status": "active",
                                       "assigned_sales_id": u[ent]["id"]})
        await db.incentive_rates.insert_one({"id": f"rate_g2br2_{ent}", "entity_id": ent, "category": "G2BR2",
                                             "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
        for bulan in ("10", "11"):
            await _pesanan(db, ent, u[ent]["id"], cus, bulan)
    await db.commission_carry_balances.insert_one({   # Okt Kanda difinalkan kode KB-0 dengan potret tiga jenis
        "id": "cmsb_g2br2_kanda_okt", "entity_id": KANDA, "sales_id": u[KANDA]["id"], "period": "2026-10",
        "carry_out": 0.0, "carry_in": 0.0, "commission_raw": 90_000.0, "total": 90_000.0, "journal_id": "",
        "finalized_at": "2026-11-01T02:00:00+00:00", "versi_aturan": 1, "jenis_uang": BAWAAN})
    return {"u": u}


async def _tiga(ent: str, sid: str, bulan: str) -> tuple:
    """(komisi mesin, KPI terkumpul, uang masuk Capaian) satu sales·bulan."""
    from services import sales_force_service as sf
    from services.incentive_me import capaian_saya
    komisi = (await sf.compute_commission(sid, bulan, ent))["total_incentive"]
    kpi = (await sf.sales_kpi(sid, bulan, ent))["total_collected"]
    uang = (await capaian_saya(ent, sid, bulan))["uang_masuk"]
    return komisi, kpi, uang


async def _ubah(ent: str, nilai: List[str], berlaku: str, alasan: str) -> None:
    from services import config_resolver as resolver
    await resolver.set_value("insentif.jenis_uang_dibayar", nilai, scope_type="entity", scope_id=ent, actor="uji",
                             reason=alasan, effective_from=berlaku)


async def test_G2B_R2_U1_perubahan_sesudah_akhir_bulan_tidak_menjangkau_bulan_itu(f):
    from services import incentive_facts
    await incentive_facts.rebuild()
    sid = f["u"][KSC]["id"]
    berlaku = "2026-11-01T00:00:00+07:00"
    assert await _tiga(KSC, sid, "2026-10") == (90_000, 9_000_000, 9_000_000)   # sebelum diubah: bawaan
    await _ubah(KSC, DENGAN_HAPUS_SISA, berlaku, "uji G2-B R2 U1")
    try:
        assert await _tiga(KSC, sid, "2026-10") == (90_000, 9_000_000, 9_000_000)
        assert await _tiga(KSC, sid, "2026-11") == (100_000, 10_000_000, 10_000_000)
    finally:
        await _ubah(KSC, BAWAAN, berlaku, "uji G2-B R2 U1 pulih")
    assert await _tiga(KSC, sid, "2026-11") == (90_000, 9_000_000, 9_000_000)   # pulih


async def test_G2B_R2_U2_bulan_final_memakai_potret_di_ketiganya(f):
    from services import incentive_facts
    await incentive_facts.rebuild()
    sid = f["u"][KANDA]["id"]
    berlaku = "2026-09-01T00:00:00+07:00"
    await _ubah(KANDA, DENGAN_HAPUS_SISA, berlaku, "uji G2-B R2 U2")
    try:
        assert await _tiga(KANDA, sid, "2026-10") == (90_000, 9_000_000, 9_000_000)
        assert await _tiga(KANDA, sid, "2026-11") == (100_000, 10_000_000, 10_000_000)
    finally:
        await _ubah(KANDA, BAWAAN, berlaku, "uji G2-B R2 U2 pulih")


async def test_G2B_R2_minor_peringatan_tidak_diakru_hanya_sesudah_jurnal_berhasil(db, monkeypatch):
    """Minor putaran 2 — jurnal akrual ditolak → tidak ada peringatan "komisi tidak diakru" (dulu dikirim sebelum
    jurnal dibuat)."""
    from services import gl_service as gl
    keluar = [{"sales_id": "usr_g2br2_x", "nama": "Sales X", "komisi": 50_000.0, "alasan": "tanpa_karyawan",
               "pesan": "Akun ini belum ditautkan ke data karyawan, jadi komisinya tidak bisa dibayar lewat gaji."}]
    rincian = [{"sales_id": "usr_g2br2_y", "total": 100_000.0, "breakdown": [], "commission_raw": 100_000.0,
                "carry_in": 0.0, "carry_out": 0.0, "computed_at": "2026-07-31T10:00:00+00:00", "versi_aturan": 1,
                "jenis_uang_dibayar": BAWAAN}]

    async def rincian_uji(entity_id, period):
        return 100_000.0, rincian, keluar

    async def tolak(**kw):
        raise gl.ClosedPeriodError("uji: periode tertutup")
    monkeypatch.setattr(gl, "incentive_accrual_rincian_lengkap", rincian_uji)
    monkeypatch.setattr(gl, "_insert_entry", tolak)
    with pytest.raises(gl.ClosedPeriodError):
        await gl.post_incentive_accrual(KSC, "2026-07", "uji", date="2026-07-31T10:00:00+00:00")
    assert not await db.notifications.find_one({"$or": [{"type": "komisi_tidak_diakru"},
                                                        {"notif_type": "komisi_tidak_diakru"}]})
