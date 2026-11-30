"""G2-B perbaikan putaran 1 — uji reproduksi peninjau b2 (b2-C1) dijadikan uji resmi: akrual DIULANG di bulan KB-0 tetap
tidak memasukkan sales yang tidak bisa dibayar (dulu versi turun 1 → 0 sesudah akrual pertama karena final cadangan
PT·bulan, lalu sales itu dihitung aturan lama dan diakru). Merah di `7473c57`. Fixture = `test_G2B_T6_penerima.py`.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
GT = 200 * 50_000


async def _pesanan(db, kode: str, sid: str, bayar: str = "2026-11-10T03:00:00+00:00",
                   dibuat: str = "2026-11-02T03:00:00+00:00") -> None:
    await db.customers.insert_one({"id": f"cus_g2bt6_{kode}", "name": f"Toko G2BT6 {kode}", "entity_id": KSC,
                                   "status": "active", "assigned_sales_id": sid})
    await db.sales_orders.insert_one({
        "id": f"so_g2bt6_{kode}", "number": f"SO/G2BT6/{kode.upper()}", "entity_id": KSC,
        "customer_id": f"cus_g2bt6_{kode}", "status": "completed", "subtotal": GT, "grand_total": GT,
        "items": [{"product_id": "prd_g2bt6", "sku": "G2BT6", "product_name": "Kain G2BT6", "category": "G2BT6",
                   "quantity": 200, "base_quantity": 200, "unit": "meter", "base_unit": "meter", "price": 50_000,
                   "line_total": GT, "discount_percent": 0, "unit_cost": 0}],
        "payments": [{"id": f"pay_g2bt6_{kode}", "kind": "kas", "amount": GT, "date": bayar, "created_at": bayar}],
        "sales_attribution": [{"sales_id": sid, "split": 1.0}], "created_at": dibuat})


async def _karyawan(db, user: Dict[str, Any], kode: str) -> Dict[str, Any]:
    emp = {"id": f"emp_g2bt6_{kode}", "code": f"EMP-G2BT6-{kode.upper()}", "name": user["name"], "entity_id": KSC,
           "user_id": user["id"], "status": "active", "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0",
           "bpjs_kes_enabled": False, "bpjs_tk_enabled": False, "join_date": "2025-01-01",
           "created_at": "2025-01-01T00:00:00+00:00"}
    await db.hr_employees.insert_one(dict(emp))
    return emp


@pytest.fixture(scope="module")
async def f(db, akun, klien, kepala_admin, peran_tanpa_acuan):
    await db.incentive_rates.insert_one({"id": "rate_g2bt6", "entity_id": KSC, "category": "G2BT6",
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
    u: Dict[str, Dict[str, Any]] = {}
    u["kustom"] = await akun(await peran_tanpa_acuan({"commission_earner": ["receive"]}), entitas=(KSC,))
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Sales Tanpa Izin G2BT6", "base_role": "", "permissions": {"order": ["view"]},
        "description": "peran uji", "traits": {"kategori_kerja": "sales"}})
    assert r.status_code == 200, r.text
    u["kategori"] = await akun((r.json().get("role") or r.json())["id"], entitas=(KSC,))
    u["digaji"] = await akun("sales", entitas=(KSC,))
    u["tanpa_karyawan"] = await akun("sales", entitas=(KSC,))
    u["lama"] = await akun("sales", entitas=(KSC,))
    emp = {}
    for k in ("kustom", "kategori", "digaji"):
        emp[k] = await _karyawan(db, u[k], k)
    for k in ("kustom", "kategori", "digaji", "tanpa_karyawan"):
        await _pesanan(db, k, u[k]["id"])
    await _pesanan(db, "lama", u["lama"]["id"], bayar="2026-10-10T03:00:00+00:00", dibuat="2026-10-02T03:00:00+00:00")
    await db.commission_carry_balances.insert_one({
        "id": "cmsb_g2bt6_lama", "entity_id": KSC, "sales_id": u["lama"]["id"], "period": "2026-10", "carry_out": 0.0,
        "total": 100_000.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00"})
    return {"u": u, "emp": emp}


async def test_RV_akrual_ulang_tetap_tanpa_penerima_tak_terbayar(f, db):
    """Tinjauan: akrual pertama Nov (bulan KB-0) melewati sales tanpa karyawan; akrual DIULANG (koreksi) di bulan yang
    sama — apakah sales itu tetap dilewati?"""
    from services import gl_service as gl
    from services.commission_rules import penilai_versi
    sid = f["u"]["tanpa_karyawan"]["id"]
    v0 = await penilai_versi(sid, KSC)(KSC, "2026-11")
    _t1, r1 = await gl.incentive_accrual_rincian(KSC, "2026-11")
    entry = await gl.post_incentive_accrual(KSC, "2026-11", "uji", date="2026-11-30T10:00:00+00:00")
    v1 = await penilai_versi(sid, KSC)(KSC, "2026-11")
    _t2, r2 = await gl.incentive_accrual_rincian(KSC, "2026-11")
    print("versi sebelum", v0, "sesudah akrual", v1, "jurnal", bool(entry))
    print("rincian1", sorted((r["sales_id"][-6:], r["total"]) for r in r1))
    print("rincian2", sorted((r["sales_id"][-6:], r["total"]) for r in r2))
    assert sid not in {r["sales_id"] for r in r1}
    assert sid not in {r["sales_id"] for r in r2}, "akrual ulang memasukkan sales yang tidak bisa dibayar"


# ── b2-I1 — yang dikeluarkan dari akrual tercatat, diberitahukan, dan terlihat sales ─────────────────────────────────
async def test_G2B_R1_b2I1_dikeluarkan_tercatat_dan_terlihat(f, db, klien, sesi):
    """Sales tanpa karyawan berkomisi mesin 100.000 Nov: status akrual & potret bulan menyebutnya (alasan tanpa
    karyawan); pemegang izin akrual diberi tahu; `/sales/commission` sales itu menandai "tidak dibayar"."""
    from services import gl_service as gl
    sid = f["u"]["tanpa_karyawan"]["id"]
    st = await gl.incentive_accrual_status(KSC, "2026-11")
    keluar = {d["sales_id"]: d for d in st["dikeluarkan"]}
    assert keluar[sid]["komisi"] == 100_000 and keluar[sid]["alasan"] == "tanpa_karyawan", st["dikeluarkan"]
    await gl.post_incentive_accrual(KSC, "2026-11", "uji b2-I1", date="2026-11-30T10:00:00+00:00")
    potret = await db.commission_period_rules.find_one({"entity_id": KSC, "period": "2026-11"}, {"_id": 0})
    assert sid in {d["sales_id"] for d in potret.get("dikeluarkan") or []}
    assert await db.notifications.find_one({"type": "komisi_tidak_diakru"}) or await db.notifications.find_one(
        {"notif_type": "komisi_tidak_diakru"})
    r = await klien.get("/api/sales/commission", params={"period": "2026-11"},
                        headers=await sesi(f["u"]["tanpa_karyawan"], entitas=KSC))
    assert r.status_code == 200, r.text
    assert r.json()["penerima"] == {"dibayar": False, "alasan": "tanpa_karyawan",
                                    "pesan": "Akun ini belum ditautkan ke data karyawan, jadi komisinya tidak bisa "
                                             "dibayar lewat gaji."}
    r = await klien.get("/api/sales/commission", params={"period": "2026-11"},
                        headers=await sesi(f["u"]["digaji"], entitas=KSC))
    assert r.json()["penerima"]["dibayar"] is True


# ── b2-I2 — antrean memuat pelanggan yang anggota timnya nonaktif ────────────────────────────────────────────────────
async def test_G2B_R1_b2I2_antrean_cosales_nonaktif(db, akun):
    from services import work_desk_service as wds
    pic, co = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    await db.users.update_one({"id": co["id"]}, {"$set": {"status": "inactive"}})
    await db.customers.insert_one({"id": "cus_r1b2i2", "code": "R1B2I2", "name": "Toko Co Keluar", "entity_id": KSC,
                                   "status": "active", "assigned_sales_id": pic["id"],
                                   "sales_team": [{"sales_id": pic["id"], "role": "pic", "split_pct": 50.0},
                                                  {"sales_id": co["id"], "role": "co", "split_pct": 50.0}],
                                   "created_at": "2026-11-01T00:00:00+00:00"})
    # syarat asal antrean (tanpa pemilik & tanpa tim) tetap terdaftar — minor tinjauan b2 T6
    await db.customers.insert_one({"id": "cus_r1b2i2_kosong", "code": "R1B2I2K", "name": "Toko Tanpa Sales",
                                   "entity_id": KSC, "status": "active", "assigned_sales_id": None, "sales_team": [],
                                   "created_at": "2026-11-01T00:00:00+00:00"})
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    antre = next(q for q in (await wds.sales_admin_desk(adm, {"entity_id": KSC}, [KSC]))["queues"]
                 if q["id"] == "pelanggan_tanpa_sales")
    baris = next(r for r in antre["rows"] if r["ref_id"] == "cus_r1b2i2")
    assert baris["badge"] == "sales nonaktif" and co["name"] in baris["subtitle"]
    assert "cus_r1b2i2_kosong" in {r["ref_id"] for r in antre["rows"]}


# ── b2-I3/I4 — co-sales melihat tanpa tindak lanjut; penanggung jawab menindaklanjuti & membuka kartu bayar ─────────
async def test_G2B_R1_b2I3_I4_penagih_dan_cosales(db, akun, klien, sesi):
    """Pesanan dibuat Admin Sales untuk tim Ani (PIC) + Cici (co) — `sales_id` kosong; pelanggan kini milik Budi.
    Ani (penanggung jawab tagih) boleh mencatat tindak lanjut (dulu 403 — tidak ada `sales_id`/pelanggan); Ani
    nonaktif → Budi penanggung jawab: kartu instruksi bayar & perjalanan pesanan terbuka (dulu 403). Cici (co-sales)
    tidak menindaklanjuti."""
    ani, budi, cici = [await akun("sales", entitas=(KSC,)) for _ in range(3)]
    await db.customers.insert_one({"id": "cus_r1b2i3", "name": "Toko R1B2I3", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": budi["id"],
                                   "sales_team": [{"sales_id": budi["id"], "role": "pic", "split_pct": 100.0}]})
    await db.sales_orders.insert_one({
        "id": "so_r1b2i3", "number": "SO/R1B2I3/1", "entity_id": KSC, "customer_id": "cus_r1b2i3", "status": "shipped",
        "grand_total": 1_000_000.0, "payments": [], "payment_status": "unpaid", "items": [], "sales_id": None,
        "created_by": "user_admin_01", "created_at": "2026-11-02T03:00:00+00:00",
        "sales_team": [{"sales_id": ani["id"], "role": "pic", "split_pct": 70.0},
                       {"sales_id": cici["id"], "role": "co", "split_pct": 30.0}]})
    isi = {"customer_id": "cus_r1b2i3", "order_id": "so_r1b2i3", "note": "Sudah ditelepon", "outcome": "reminded"}
    r = await klien.post("/api/customers/cus_r1b2i3/followups", json=isi, headers=await sesi(ani, entitas=KSC))
    assert r.status_code == 200, r.text
    r = await klien.post("/api/customers/cus_r1b2i3/followups", json=isi, headers=await sesi(cici, entitas=KSC))
    assert r.status_code == 403, r.text
    await db.users.update_one({"id": ani["id"]}, {"$set": {"status": "inactive"}})
    h = await sesi(budi, entitas=KSC)
    for path in ("payment-instruction", "journey"):
        r = await klien.get(f"/api/sales-orders/so_r1b2i3/{path}", headers=h)
        assert r.status_code == 200, (path, r.text)
