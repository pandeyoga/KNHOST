"""G2-B perbaikan putaran 1 — uji reproduksi peninjau b1 (T1–T5) dijadikan uji resmi, ditambah uji pembukti perbaikan.

Sumber: `scratchpad/g2/b1-review-report.md` (C1, C2, I1, I2, I3). Merah di `7473c57`, hijau sesudah perbaikan.

  C1  akrual manual bulan terbuka (KB-0) → catatan finalisasi BARU `versi_aturan = 1`; hitung ulang bulan final = angka
      diakru (90.000, bukan 100.000 aturan lama); akrual ulang tanpa jurnal koreksi. Sales uji = karyawan (T6).
  C1b posting gaji (mode akrual & mode bayar saat faktur `pay_on_invoice`) → catatan versi 1; hitung ulang = slip.
  C2  migrasi `kb0:izin-penerima-komisi-v2` memberi `commission_earner.receive` ke peran kustom berkategori sales yang
      dimuat lewat jalur boot (dokumen `custom_roles` + sifat tersimpan, BUKAN lewat API; registry belum memuatnya), dan
      ke peran kustom berdasar Sales; sekali jalan.
  I1  walk-in sales S dibayar Okt (Okt final aturan LAMA: S tidak berkomisi), retur 200 m Nov → Nov mentah 0 (koreksi
      memakai bobot versi bulan bayar asal).
  I2  retur per roll: baris Refund 100 m memotong (−50.000 di bulan retur), baris Tukar Barang & Diskon tidak; retur pada
      pesanan tutup sisa ikut dipotong.
  I3  bulan final KB-0 memakai potret jenis uang saat final: pengaturan diubah sesudahnya (memuat hapus sisa) tidak
      mengubah bulan itu.
Hitung tangan per uji di docstring masing-masing.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
GT = 200 * 50_000


def _baris(qty: float, harga: float, kat: str, pid: str) -> List[Dict[str, Any]]:
    return [{"product_id": pid, "sku": pid.upper(), "product_name": f"Kain {pid}", "category": kat, "quantity": qty,
             "base_quantity": qty, "unit": "meter", "base_unit": "meter", "price": harga, "line_total": qty * harga,
             "discount_percent": 0, "unit_cost": 0}]


async def _karyawan(db, user: Dict[str, Any], ent: str = KSC) -> None:
    await db.hr_employees.insert_one({
        "id": f"emp_r1_{uuid.uuid4().hex[:8]}", "code": f"EMP-R1-{uuid.uuid4().hex[:6]}", "name": user["name"],
        "entity_id": ent, "user_id": user["id"], "status": "active", "base_salary": 5_000_000, "allowances": [],
        "ptkp_status": "TK0", "bpjs_kes_enabled": False, "bpjs_tk_enabled": False, "join_date": "2025-01-01",
        "created_at": "2025-01-01T00:00:00+00:00"})


async def _tarif(db, kat: str, ent: str = KSC) -> None:
    await db.incentive_rates.insert_one({"id": f"rate_r1_{kat}_{ent}", "entity_id": ent, "category": kat,
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})


async def test_review_koreksi_retur_walkin_lintas_versi(db, akun):
    """I1 (peninjau) — Okt final LAMA (walk-in: bobot lama S = 0) → retur Nov tidak menarik apa pun dari S."""
    from services import sales_force_service as sf
    s = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_rv3", "name": "Walk-in RV3", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": "", "shared_walk_in": True})
    await _tarif(db, "RV3")
    okt = "2026-10-10T03:00:00+00:00"
    gt = 1000 * 10_000
    await db.sales_orders.insert_one({
        "id": "so_rv3", "number": "SO/RV3/0001", "entity_id": KSC, "customer_id": "cus_rv3", "status": "completed",
        "items": _baris(1000, 10_000, "RV3", "prd_rv3"), "subtotal": gt, "grand_total": gt,
        "created_at": "2026-10-02T03:00:00+00:00", "sales_id": s["id"], "created_by": s["id"], "sales_team": [],
        "sales_attribution": [{"sales_id": s["id"], "split": 1.0}],
        "payments": [{"id": "p_rv3", "kind": "kas", "amount": gt, "date": okt, "created_at": okt}]})
    await db.commission_carry_balances.insert_one({
        "id": "cmsb_rv3", "entity_id": KSC, "sales_id": s["id"], "period": "2026-10", "carry_out": 0.0,
        "total": 0.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00"})   # final sebelum rilis (LAMA)
    await db.sales_returns.insert_one({"id": "ret_rv3", "order_id": "so_rv3", "entity_id": KSC,
                                       "status": "credit_settled", "outcome": "store_credit", "return_type": ""})
    await db.credit_notes.insert_one({"id": "cn_rv3", "order_id": "so_rv3", "return_id": "ret_rv3", "entity_id": KSC,
                                      "status": "posted", "outcome": "store_credit", "settlement": "store_credit",
                                      "lines": [{"product_id": "prd_rv3", "quantity": 200, "line_total": 2_000_000}],
                                      "gross_amount": 2_000_000, "created_at": "2026-11-15T03:00:00+00:00"})
    okt_r = await sf.compute_commission(s["id"], "2026-10", KSC)
    nov_r = await sf.compute_commission(s["id"], "2026-11", KSC)
    assert okt_r["total_incentive"] == 0
    assert nov_r["commission_raw"] == 0


async def test_review_akrual_menulis_versi(db, akun):
    """C1 (peninjau) — kas 9 jt + hapus sisa 1 jt → 0,9 × 200 × 500 = 90.000 sebelum & sesudah akrual."""
    from services import sales_force_service as sf
    from services.gl_service import post_incentive_accrual
    from services.commission_rules import penilai_versi
    s = await akun("sales", entitas=(KSC,))
    await _karyawan(db, s)   # T6 — akrual hanya untuk penerima yang bisa digaji
    await db.customers.insert_one({"id": "cus_rv1", "name": "Toko RV1", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": s["id"]})
    await _tarif(db, "RV1")
    nov = "2026-11-10T03:00:00+00:00"
    await db.sales_orders.insert_one({
        "id": "so_rv1", "number": "SO/RV1/0001", "entity_id": KSC, "customer_id": "cus_rv1", "status": "completed",
        "items": _baris(200, 50_000, "RV1", "prd_rv1"), "subtotal": GT, "grand_total": GT,
        "created_at": "2026-11-02T03:00:00+00:00",
        "payments": [{"id": "p1", "kind": "kas", "amount": 9_000_000, "date": nov, "created_at": nov},
                     {"id": "p2", "kind": "hapus_sisa", "amount": 1_000_000, "date": nov, "created_at": nov}]})
    sebelum = (await sf.compute_commission(s["id"], "2026-11", KSC))["total_incentive"]
    await post_incentive_accrual(KSC, "2026-11", "uji")
    doc = await db.commission_carry_balances.find_one({"sales_id": s["id"], "period": "2026-11"}, {"_id": 0})
    assert doc.get("versi_aturan") == 1, doc
    assert doc.get("jenis_uang") == ["deposit", "kas", "titipan_bank"], doc
    assert await penilai_versi(s["id"], KSC)(KSC, "2026-11") == 1
    sesudah = (await sf.compute_commission(s["id"], "2026-11", KSC))["total_incentive"]
    assert sebelum == sesudah == 90_000
    assert await post_incentive_accrual(KSC, "2026-11", "uji ulang") is None   # tanpa jurnal koreksi


async def test_review_migrasi_tanpa_registry(klien, db, kepala_admin):
    """C2 (peninjau) — peran kustom dikeluarkan dari registry (keadaan saat `run_bootstrap`) → tetap diberi."""
    import role_registry as reg
    from services import custom_role_service as crs
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Sales Lapangan RV", "base_role": "", "permissions": {"order": ["view"]},
        "description": "peran uji", "traits": {"kategori_kerja": "sales"}})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    simpan = reg.ROLES.pop(rid, None)
    try:
        await db.permission_settings.update_one({"id": "default"},
                                                {"$pull": {"migrations_applied": crs.KB0_EARNER_MIGRATION_ID}})
        hasil = await crs.migrate_commission_earner_permission()
    finally:
        if simpan is not None and rid not in reg.ROLES:
            reg.ROLES[rid] = simpan
    assert rid in hasil["diberi"]


async def test_G2B_R1_C2_peran_kustom_dimuat_jalur_boot(db):
    """C2 — dua peran kustom ditulis langsung ke basis data (seperti instalasi lama, tanpa API): A berkategori sales lewat
    sifat tersimpan, B berdasar Sales dengan modul diubah. Registry dikosongkan dari keduanya lalu migrasi dijalankan →
    keduanya diberi; peran kustom berkategori lain tidak; sekali jalan."""
    import role_registry as reg
    from services import custom_role_service as crs
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    peran = {"cr_r1_sifat": ("", {"kategori_kerja": "sales"}), "cr_r1_dasar": ("sales", {}),
             "cr_r1_gudang": ("", {"kategori_kerja": "gudang"})}
    for rid, (dasar, sifat) in peran.items():
        await db.custom_roles.insert_one({"id": rid, "label": f"Peran {rid}", "base_role": dasar, "levels": {},
                                          "description": "peran uji boot", "created_at": "2026-01-01T00:00:00+00:00"})
        upd = {f"matrix.{rid}": {"order": ["view"]}}
        if sifat:
            upd[f"role_traits.{rid}"] = sifat
        await db.permission_settings.update_one({"id": "default"}, {"$set": upd})
        reg.ROLES.pop(rid, None)
    await db.permission_settings.update_one({"id": "default"},
                                            {"$pull": {"migrations_applied": crs.KB0_EARNER_MIGRATION_ID}})
    hasil = await crs.migrate_commission_earner_permission()
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert {"cr_r1_sifat", "cr_r1_dasar"} <= set(hasil["diberi"]) and "cr_r1_gudang" not in hasil["diberi"]
    assert "receive" in m["cr_r1_sifat"]["commission_earner"] and "receive" in m["cr_r1_dasar"]["commission_earner"]
    assert "commission_earner" not in m["cr_r1_gudang"]
    assert (await crs.migrate_commission_earner_permission())["diberi"] == []
    assert rec is not None


async def _final_kb0(db, sid: str, bulan: str, total: float, **lain) -> None:
    await db.commission_carry_balances.insert_one({
        "id": f"cmsb_r1_{sid}_{bulan}", "entity_id": KSC, "sales_id": sid, "period": bulan, "carry_out": 0.0,
        "total": total, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00", "versi_aturan": 1, **lain})


async def test_G2B_R1_I2_retur_per_roll_per_baris(db, akun):
    """I2 — pesanan 1.000 m @ 10.000 lunas Okt (final KB-0, 500.000). Nota per roll 15 Nov: baris Refund 100 m, Tukar
    Barang 100 m, Diskon 100 m → hanya Refund memotong: Nov mentah −(1.000 − 900) × 500 = −50.000 (kode lama
    melewati seluruh retur → 0)."""
    from services import sales_force_service as sf
    s = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_r1i2", "name": "Toko R1I2", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": s["id"]})
    await _tarif(db, "R1I2")
    gt = 1000 * 10_000
    okt = "2026-10-10T03:00:00+00:00"
    await db.sales_orders.insert_one({
        "id": "so_r1i2", "number": "SO/R1I2/1", "entity_id": KSC, "customer_id": "cus_r1i2", "status": "completed",
        "items": _baris(1000, 10_000, "R1I2", "prd_r1i2"), "subtotal": gt, "grand_total": gt,
        "created_at": "2026-10-02T03:00:00+00:00", "sales_attribution": [{"sales_id": s["id"], "split": 1.0}],
        "payments": [{"id": "p_r1i2", "kind": "kas", "amount": gt, "date": okt, "created_at": okt}]})
    await _final_kb0(db, s["id"], "2026-10", 500_000.0)
    await db.sales_returns.insert_one({"id": "ret_r1i2", "order_id": "so_r1i2", "entity_id": KSC, "status": "settled",
                                       "return_type": "retur",
                                       "roll_outcomes": {"r1": {"outcome": "refund"}, "r2": {"outcome": "exchange"},
                                                         "r3": {"outcome": "discount"}}})
    await db.credit_notes.insert_one({"id": "cn_r1i2", "order_id": "so_r1i2", "return_id": "ret_r1i2", "entity_id": KSC,
                                      "status": "posted", "outcome": "per_roll", "settlement": "per_roll",
                                      "settlement_id": "rst_1",
                                      "lines": [{"product_id": "prd_r1i2", "quantity": 100, "line_total": 1_000_000,
                                                 "outcome": "refund", "roll_id": "r1"},
                                                {"product_id": "prd_r1i2", "quantity": 100, "line_total": 1_000_000,
                                                 "outcome": "exchange", "roll_id": "r2"},
                                                {"product_id": "prd_r1i2", "quantity": 100, "line_total": 300_000,
                                                 "outcome": "discount", "roll_id": "r3"}],
                                      "gross_amount": 2_300_000, "created_at": "2026-11-15T03:00:00+00:00"})
    nov = await sf.compute_commission(s["id"], "2026-11", KSC)
    assert nov["commission_raw"] == -50_000
    assert (await sf.compute_commission(s["id"], "2026-10", KSC))["total_incentive"] == 500_000


async def test_G2B_R1_I2b_retur_pesanan_tutup_sisa(db, akun):
    """I2 (c) — pesanan 1.000 m @ 10.000 (10 jt), terkirim 600 m lalu sisa ditutup 5 Nov (6 jt); retur 100 m 10 Nov
    (nota 1 jt, refund tunai); kas 6 jt 20 Nov → dasar sesudah retur 500 m / 5 jt, kapasitas 5 jt → fraksi 1 →
    500 × 500 = 250.000 (kode lama: retur diabaikan → 600 m = 300.000)."""
    from services import sales_force_service as sf
    s = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_r1ts", "name": "Toko R1TS", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": s["id"]})
    await _tarif(db, "R1TS")
    kini = _baris(600, 10_000, "R1TS", "prd_r1ts")
    kini[0].update({"quantity_ordered_original": 1000, "base_quantity_ordered_original": 1000})
    await db.sales_orders.insert_one({
        "id": "so_r1ts", "number": "SO/R1TS/1", "entity_id": KSC, "customer_id": "cus_r1ts", "status": "shipped",
        "items": kini, "subtotal": 6_000_000, "grand_total": 6_000_000, "created_at": "2026-11-01T03:00:00+00:00",
        "sales_attribution": [{"sales_id": s["id"], "split": 1.0}],
        "closed_short": {"at": "2026-11-05T03:00:00+00:00", "by": "uji", "grand_total_before": 10_000_000,
                         "grand_total_after": 6_000_000,
                         "commission_basis": {"grand_total": 10_000_000,
                                              "items": [{"product_id": "prd_r1ts", "base_quantity": 1000, "quantity": 1000,
                                                         "price": 10_000, "line_total": 10_000_000}]}},
        "payments": [{"id": "p_r1ts", "kind": "kas", "amount": 6_000_000, "date": "2026-11-20T03:00:00+00:00",
                      "created_at": "2026-11-20T03:00:00+00:00"}]})
    await db.sales_returns.insert_one({"id": "ret_r1ts", "order_id": "so_r1ts", "entity_id": KSC,
                                       "status": "refund_settled", "outcome": "refund", "return_type": "retur"})
    await db.credit_notes.insert_one({"id": "cn_r1ts", "order_id": "so_r1ts", "return_id": "ret_r1ts", "entity_id": KSC,
                                      "status": "posted", "outcome": "refund", "settlement": "cash",
                                      "lines": [{"product_id": "prd_r1ts", "quantity": 100, "line_total": 1_000_000}],
                                      "gross_amount": 1_000_000, "created_at": "2026-11-10T03:00:00+00:00"})
    assert (await sf.compute_commission(s["id"], "2026-11", KSC))["total_incentive"] == 250_000


async def test_G2B_R1_I3_bulan_final_memakai_potret_jenis_uang(db, akun):
    """I3 — Okt final KB-0 dengan potret jenis uang tiga jenis: kas 9 jt + hapus sisa 1 jt → 90.000. Pengaturan PT diubah
    memuat hapus sisa sesudahnya → Okt tetap 90.000; Nov (terbuka, pola sama) mengikuti pengaturan baru = 100.000.

    Putaran 2 — waktu berlaku TETAP 1 Okt 2026 (bukan "sekarang"): nilai akhir Oktober pun sudah memuat hapus sisa,
    jadi Okt 90.000 hanya karena potret; Nov terbuka memakai nilai akhir November. Tidak bergantung jam dinding."""
    from services import config_resolver as resolver
    from services import sales_force_service as sf
    s = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_r1i3", "name": "Toko R1I3", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": s["id"]})
    await _tarif(db, "R1I3")
    for bulan in ("10", "11"):
        tgl = f"2026-{bulan}-10T03:00:00+00:00"
        await db.sales_orders.insert_one({
            "id": f"so_r1i3_{bulan}", "number": f"SO/R1I3/{bulan}", "entity_id": KSC, "customer_id": "cus_r1i3",
            "status": "completed", "items": _baris(200, 50_000, "R1I3", "prd_r1i3"), "subtotal": GT, "grand_total": GT,
            "created_at": f"2026-{bulan}-02T03:00:00+00:00", "sales_attribution": [{"sales_id": s["id"], "split": 1.0}],
            "payments": [{"id": f"p1_{bulan}", "kind": "kas", "amount": 9_000_000, "date": tgl, "created_at": tgl},
                         {"id": f"p2_{bulan}", "kind": "hapus_sisa", "amount": 1_000_000, "date": tgl,
                          "created_at": tgl}]})
    await _final_kb0(db, s["id"], "2026-10", 90_000.0, jenis_uang=["deposit", "kas", "titipan_bank"])
    berlaku = "2026-10-01T00:00:00+07:00"
    await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank", "hapus_sisa"],
                             scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B R1 I3",
                             effective_from=berlaku)
    try:
        assert (await sf.compute_commission(s["id"], "2026-10", KSC))["total_incentive"] == 90_000
        assert (await sf.compute_commission(s["id"], "2026-11", KSC))["total_incentive"] == 100_000
    finally:
        await resolver.set_value("insentif.jenis_uang_dibayar", ["kas", "deposit", "titipan_bank"],
                                 scope_type="entity", scope_id=KSC, actor="uji", reason="uji G2-B R1 I3 pulih",
                                 effective_from=berlaku)


# ── C1b — finalisasi lewat posting gaji, dua mode ────────────────────────────────────────────────────────────────────
async def _gaji(klien, h, ent: str, bulan: str) -> Dict[str, Any]:
    r = await klien.post("/api/hr/payroll/runs", headers=h, json={"entity_id": ent, "period": bulan,
                                                                  "run_type": "regular"})
    assert r.status_code == 200, r.text
    run = r.json()
    for aksi in ("submit", "approve"):
        r = await klien.post(f"/api/hr/payroll/runs/{run['id']}/{aksi}", headers=h, json={})
        assert r.status_code == 200, r.text
        run = r.json()
    r = await klien.post(f"/api/hr/payroll/runs/{run['id']}/post-gl", headers=h, json={})
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return run


@pytest.mark.parametrize("mode,bulan", [("accrue_then_settle", "2026-11"), ("pay_on_invoice", "2026-10")])
async def test_G2B_R1_C1b_posting_gaji_menulis_versi(klien, db, akun, sesi, mode, bulan):
    """C1 — posting gaji PT Kanda bulan itu: slip 90.000 (kas 9 jt + hapus sisa 1 jt) → catatan versi 1; hitung ulang
    bulan final = 90.000."""
    from services import config_resolver as resolver
    from services import sales_force_service as sf
    await db.hr_employees.update_many({"entity_id": KANDA, "user_id": {"$exists": False}}, {"$set": {"status": "inactive"}})
    await db.hr_employees.update_many({"entity_id": KANDA, "user_id": None}, {"$set": {"status": "inactive"}})
    await resolver.set_value("hr.payroll_commission_mode", mode, scope_type="entity", scope_id=KANDA, actor="uji",
                             reason="uji G2-B R1 C1b")
    try:
        s = await akun("sales", entitas=(KANDA,))
        await _karyawan(db, s, KANDA)
        kode = f"r1g_{mode[:6]}"
        await db.customers.insert_one({"id": f"cus_{kode}", "name": f"Toko {kode}", "entity_id": KANDA,
                                       "status": "active", "assigned_sales_id": s["id"]})
        await _tarif(db, f"R1G{mode[:3].upper()}", KANDA)
        tgl = f"{bulan}-10T03:00:00+00:00"
        await db.sales_orders.insert_one({
            "id": f"so_{kode}", "number": f"SO/{kode.upper()}", "entity_id": KANDA, "customer_id": f"cus_{kode}",
            "status": "completed", "items": _baris(200, 50_000, f"R1G{mode[:3].upper()}", f"prd_{kode}"),
            "subtotal": GT, "grand_total": GT, "created_at": f"{bulan}-02T03:00:00+00:00",
            "sales_attribution": [{"sales_id": s["id"], "split": 1.0}],
            "payments": [{"id": f"p1_{kode}", "kind": "kas", "amount": 9_000_000, "date": tgl, "created_at": tgl},
                         {"id": f"p2_{kode}", "kind": "hapus_sisa", "amount": 1_000_000, "date": tgl,
                          "created_at": tgl}]})
        run = await _gaji(klien, await sesi("admin@kainnusantara.id", entitas=KANDA), KANDA, bulan)
        slip = next(x for x in run["payslips"] if x.get("user_id") == s["id"])
        assert slip["commission"] == 90_000
        doc = await db.commission_carry_balances.find_one({"sales_id": s["id"], "period": bulan}, {"_id": 0})
        assert doc and doc.get("versi_aturan") == 1, doc
        assert (await sf.compute_commission(s["id"], bulan, KANDA))["total_incentive"] == 90_000
    finally:
        await resolver.set_value("hr.payroll_commission_mode", "accrue_then_settle", scope_type="entity",
                                 scope_id=KANDA, actor="uji", reason="uji G2-B R1 C1b pulih")
