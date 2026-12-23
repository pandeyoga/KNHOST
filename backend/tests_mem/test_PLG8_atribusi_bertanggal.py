"""PLG-T8 — atribusi bertanggal: pesanan TANPA potret `sales_attribution` memakai pemilik toko PADA TANGGAL pesanan
(`atribusi_sales.pemilik_tanggal_pesanan` → `customer_ownership.pemilik_pada_banyak`), bukan pemilik kini. Keputusan
pemilik KP-2: sesudah toko pindah sales, angka lama (Capaian, KPI, komisi) tetap milik sales pada waktu itu.
Lingkungan B.

Fixture (DISISIP langsung, `pembantu_plg`; semua pesanan `shipped` tanpa surat jalan → fakta insentif `pesanan_lama`
bertanggal pesanan; satu baris barang 10 yd kategori `PLG8`, tarif komisi Rp 500/yd tanpa batas margin):
  Toko P milik S1 (dibuat 1 Sep), dipindah ke S2 lewat `customer_ownership.pindah_pengelola` pada 15 Nov 10.00 WIB
  (jam pintu dibekukan) → riwayat: isi_awal S1 [1 Sep, 15 Nov) + pindah_sales S2 [15 Nov, —).
    SO-A  5 Nov 1.000.000 — tanpa potret, tanpa tim, tanpa sales_id      → pemilik 5 Nov  = S1; lunas tunai 10 Nov
    SO-B 20 Nov 2.000.000 — tanpa potret, tanpa tim, tanpa sales_id      → pemilik 20 Nov = S2
    SO-C 25 Nov 5.000.000 — potret [(S1, 0,6), (S3, 0,4)], `sales_name` basi "Nama Lama S1"
  Toko Q milik S1 (dibuat 1 Sep), SO-Q 10 Okt 3.000.000 tanpa potret/tim/sales_id; dipindah ke S2 di DALAM uji U6
  (1 Des 10.00 WIB).

Hitung tangan:
  U1 `ai.sales_attribution = customer_owner` → fakta SO-A S1, SO-B S2 (pemilik pada tanggal, bukan S2 kini).
     Mode `team_split` (bawaan): rantai tim → sales_id → pembuat → pemilik PADA TANGGAL → sama (S1, S2).
  U2 Atribusi(S1): lama(SO-A) = 1,0, kb0(SO-A) = 1,0; Atribusi(S2): lama(SO-A) = 0,0, kb0(SO-A) = 0,0; lama(SO-B) S2 =
     1,0. KPI Nov: S1 = SO-A 1.000.000 + 0,6 × SO-C 5.000.000 = 4.000.000 (2 pesanan), uang masuk SO-A 1.000.000;
     S2 = SO-B 2.000.000 (1 pesanan), uang masuk 0. Komisi Nov (hanya SO-A lunas): S1 = 10 yd × 500 = 5.000; S2 = 0.
  U3 `insentif.pemilik_angka = pemilik_pelanggan`, Nov (dasar terkirim): SO-A → S1 1.000.000; SO-B + SO-C → pemilik P
     pada 20 & 25 Nov = S2 → 2.000.000 + 5.000.000 = 7.000.000. Uang masuk 10 Nov (SO-A) → S1 1.000.000; S2 0.
  U4 profitabilitas 25 Nov (SO-C saja): kunci = `sales_utama([(S1, 0,6), (S3, 0,4)])` = S1, label = nama S1 dari
     `users` (bukan "Nama Lama S1"), walau P kini milik S2. 5 Nov (SO-A, cadangan berantai) → S1; 20 Nov (SO-B) → S2.
  U5 bagi_porsi(100.001, [a 0,5, b 0,5]): round(50.000,5) = 50.000 (pembulatan ke genap); sisa 100.001 − 50.000 =
     50.001 ke anggota terakhir.
  U6 Capaian Okt (kedua definisi pemilik angka) dan KPI Okt S1/S2 sebelum = sesudah Q dipindah ke S2 (fakta dibangun
     ulang sesudah pindah): S1 omzet 3.000.000, S2 0. Semua kolom baris Capaian dibandingkan KECUALI piutang & pelanggan
     baru per sales (`sisa_piutang`, `lewat_tempo`, `pelanggan_baru`) — masih per toko × pemilik sekarang sampai Task 9
     (KP-6/KP-3, `test_PLG9_U3`); KPI: omzet, uang masuk, jumlah pesanan (piutang KPI = Task 9).
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from pembantu_plg import pelanggan, pesanan, riwayat

KSC = "ent_ksc"
PRD = "prd_plg8"
AKTOR = {"id": "usr_uji_plg8", "name": "Uji PLG8"}
KOLOM_T9 = ("sisa_piutang", "lewat_tempo", "pelanggan_baru")   # piutang & pelanggan baru per sales = Task 9


def _items(total: float) -> List[Dict[str, Any]]:
    return [{"product_id": PRD, "sku": "PLG8", "product_name": "Kain PLG8", "category": "PLG8", "line_code": "woven",
             "quantity": 10, "base_quantity": 10, "unit": "yard", "base_unit": "yard", "price": total / 10,
             "line_total": total, "unit_cost": 0}]


def _tanpa_potret(total: float) -> Dict[str, Any]:
    """Pesanan lama: tanpa potret, tanpa tim, tanpa sales pesanan → rantai berakhir di pemilik toko."""
    return {"status": "shipped", "total": total, "items": _items(total), "sales_id": "", "sales_name": "",
            "sales_team": []}


async def _pindah(cid: str, sales_id: str, waktu: str) -> Dict[str, Any]:
    """`pindah_pengelola` dengan jam pintu dibekukan pada `waktu` (riwayat bertanggal masa lalu)."""
    from services import customer_ownership as co
    asli = co.now_iso
    co.now_iso = lambda: waktu
    try:
        return await co.pindah_pengelola(cid, to_sales_id=sales_id, reason="wilayah sales berubah",
                                         kind="pindah_sales", actor=AKTOR)
    finally:
        co.now_iso = asli


async def _bangun_fakta() -> None:
    from services import analytics_facts, incentive_facts
    await incentive_facts.rebuild()
    await analytics_facts.rebuild_facts()


@pytest.fixture(scope="module")
async def uji(db, akun):
    s = {}
    for k in ("s1", "s2", "s3"):
        u = await akun("sales", entitas=(KSC,))
        nama = f"Sales {k.upper()} PLG8"
        await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
        s[k] = {**u, "name": nama}
    await db.incentive_rates.insert_one({"id": "rate_plg8", "entity_id": KSC, "category": "PLG8",
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
    p = await pelanggan(db, nama="Toko P PLG8", sales_id=s["s1"]["id"], created_at="2026-09-01")
    q = await pelanggan(db, nama="Toko Q PLG8", sales_id=s["s1"]["id"], created_at="2026-09-01")
    bayar = "2026-11-10T03:00:00+00:00"
    so_a = await pesanan(db, p, created_at="2026-11-05", **_tanpa_potret(1_000_000), paid_total=1_000_000.0,
                         payment_status="paid", payments=[{"id": "pay_plg8_a", "kind": "kas", "method": "transfer",
                                                           "amount": 1_000_000, "date": bayar, "created_at": bayar}])
    so_b = await pesanan(db, p, created_at="2026-11-20", **_tanpa_potret(2_000_000))
    so_c = await pesanan(db, p, created_at="2026-11-25", status="shipped", total=5_000_000, items=_items(5_000_000),
                         attribution=[(s["s1"]["id"], 0.6), (s["s3"]["id"], 0.4)], sales_id=s["s1"]["id"],
                         sales_name="Nama Lama S1",
                         sales_team=[{"sales_id": s["s1"]["id"], "role": "pic", "split_pct": 60.0},
                                     {"sales_id": s["s3"]["id"], "role": "co", "split_pct": 40.0}])
    so_q = await pesanan(db, q, created_at="2026-10-10", **_tanpa_potret(3_000_000))
    await _pindah(p["id"], s["s2"]["id"], "2026-11-15T03:00:00+00:00")
    rows = await riwayat(db, p["id"])
    assert [(b["kind"], b["sales_id"]) for b in rows] == [("isi_awal", s["s1"]["id"]), ("pindah_sales", s["s2"]["id"])]
    await _bangun_fakta()
    return {**s, "p": p, "q": q, "so_a": so_a, "so_b": so_b, "so_c": so_c, "so_q": so_q}


async def _fakta_sales(db, so_id: str) -> List[str]:
    return sorted({r["sales_id"] async for r in db.fact_sales_lines.find({"so_id": so_id}, {"_id": 0, "sales_id": 1})})


# ═══ U1 — fakta Tanya KN: mode pemilik pelanggan = pemilik pada tanggal pesanan ═══════════════════════════════════════
async def test_PLG8_U1_fakta_mode_pemilik(db, uji):
    from services import analytics_facts
    from services import config_resolver as resolver
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    # bawaan team_split: rantai berakhir di pemilik PADA TANGGAL pesanan
    assert await _fakta_sales(db, uji["so_a"]["id"]) == [s1]
    assert await _fakta_sales(db, uji["so_b"]["id"]) == [s2]
    await resolver.set_value("ai.sales_attribution", "customer_owner", scope_type="global", actor="uji",
                             reason="uji PLG8 U1")
    try:
        await analytics_facts.rebuild_facts()
        assert await _fakta_sales(db, uji["so_a"]["id"]) == [s1]
        assert await _fakta_sales(db, uji["so_b"]["id"]) == [s2]
        r = await db.fact_sales_lines.find_one({"so_id": uji["so_a"]["id"]}, {"_id": 0})
        assert (r["sales_name"], r["net_alloc"]) == (uji["s1"]["name"], 1_000_000), r
    finally:
        await resolver.set_value("ai.sales_attribution", "team_split", scope_type="global", actor="uji",
                                 reason="uji PLG8 U1 selesai")
        await analytics_facts.rebuild_facts()


# ═══ U2 — komisi & KPI: pesanan lama tidak pindah ke pemilik baru ═════════════════════════════════════════════════
async def test_PLG8_U2_komisi_lama_tidak_pindah(db, uji):
    from services import komisi_kb0 as kb0
    from services.sales_force_service import compute_commission, sales_kpi
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    so_a, so_b = uji["so_a"], uji["so_b"]
    # pelanggan yang KINI dipegang (seperti pemanggil): P sudah milik S2
    milik_s1 = [c["id"] async for c in db.customers.find({"assigned_sales_id": s1}, {"_id": 0, "id": 1})]
    milik_s2 = [c["id"] async for c in db.customers.find({"assigned_sales_id": s2}, {"_id": 0, "id": 1})]
    assert uji["p"]["id"] not in milik_s1 and uji["p"]["id"] in milik_s2
    a1 = kb0.Atribusi(s1, milik_s1)
    await a1.muat([so_a, so_b])
    assert (a1.lama(so_a), await a1.kb0(so_a)) == (1.0, 1.0)
    assert (a1.lama(so_b), await a1.kb0(so_b)) == (0.0, 0.0)
    a2 = kb0.Atribusi(s2, milik_s2)
    await a2.muat([so_a, so_b])
    assert (a2.lama(so_a), await a2.kb0(so_a)) == (0.0, 0.0)
    assert (a2.lama(so_b), await a2.kb0(so_b)) == (1.0, 1.0)
    assert await a2.bobot(so_a) == {kb0.VERSI_LAMA: 0.0, kb0.VERSI_KB0: 0.0}
    # kueri pesanan sales lama tetap memuat pesanan toko yang sudah pindah (riwayat pemilik)
    q = await kb0.kueri_pesanan_sales(s1, milik_s1)
    ids = {o["id"] async for o in db.sales_orders.find(q, {"_id": 0, "id": 1})}
    assert so_a["id"] in ids
    k1 = await sales_kpi(s1, "2026-11", KSC)
    k2 = await sales_kpi(s2, "2026-11", KSC)
    assert (k1["total_sales"], k1["total_collected"], k1["orders_count"]) == (4_000_000, 1_000_000, 2), k1
    assert (k2["total_sales"], k2["total_collected"], k2["orders_count"]) == (2_000_000, 0, 1), k2
    # mesin komisi (`_compute_commission_per_sku`): SO-A lunas Nov tetap berkomisi untuk S1, bukan S2
    assert (await compute_commission(s1, "2026-11", KSC))["total_incentive"] == 5_000
    assert (await compute_commission(s2, "2026-11", KSC))["total_incentive"] == 0


# ═══ U3 — Capaian mode pemilik pelanggan: pemilik pada tanggal baris ══════════════════════════════════════════════
async def _capaian(per_key: str, sales_ids) -> Dict[str, Dict[str, Any]]:
    from services import incentive_achievement as ia
    from services import incentive_definitions as idef
    per = await ia.resolve_period(KSC, "month", per_key)
    defn = await idef.current_definition(KSC)
    res = await ia.achievement(KSC, per, defn, ia.saringan(), "sales")
    return {r["key"]: r for r in res["rows"] if r["key"] in set(sales_ids)}


async def test_PLG8_U3_capaian_pemilik_pelanggan(db, uji):
    from services import config_resolver as resolver
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    await resolver.set_value("insentif.pemilik_angka", "pemilik_pelanggan", scope_type="entity", scope_id=KSC,
                             actor="uji", reason="uji PLG8 U3")
    try:
        rows = await _capaian("2026-11", (s1, s2))
        assert (rows[s1]["omzet"], rows[s1]["uang_masuk"]) == (1_000_000, 1_000_000), rows[s1]
        assert (rows[s2]["omzet"], rows[s2]["uang_masuk"]) == (7_000_000, 0), rows[s2]
    finally:
        await resolver.clear_layer("insentif.pemilik_angka", scope_type="entity", scope_id=KSC, actor="uji",
                                   reason="uji PLG8 U3 selesai")


# ═══ U4 — profitabilitas: kunci & label dari potret, cadangan pemilik pada tanggal ═══════════════════════════════
async def test_PLG8_U4_profitabilitas_kunci_potret(db, uji):
    from services.profitability_service import profitability
    s1, s2 = uji["s1"], uji["s2"]
    res = await profitability("2026-11-25", "2026-11-25")
    assert [(r["key"], r["name"], r["revenue"]) for r in res["by_sales"]] == [(s1["id"], s1["name"], 5_000_000)], \
        res["by_sales"]
    assert [(r["key"], r["name"]) for r in res["estimate"]["by_sales"]] == [(s1["id"], s1["name"])]
    res = await profitability("2026-11-05", "2026-11-05")
    assert [(r["key"], r["name"]) for r in res["by_sales"]] == [(s1["id"], s1["name"])], res["by_sales"]
    res = await profitability("2026-11-20", "2026-11-20")
    assert [(r["key"], r["name"]) for r in res["by_sales"]] == [(s2["id"], s2["name"])], res["by_sales"]


# ═══ U5 — bagi porsi: Σ = jumlah, selisih pembulatan di anggota terakhir ═════════════════════════════════════════
def test_PLG8_U5_bagi_porsi():
    from services.atribusi_sales import bagi_porsi, sales_utama
    assert bagi_porsi(100_001, [("a", 0.5), ("b", 0.5)]) == {"a": 50_000, "b": 50_001}
    # 0,6 × 1.000.001 = 600.000,6 → 600.001; sisa 1.000.001 − 600.001 = 400.000
    assert bagi_porsi(1_000_001, [("a", 0.6), ("b", 0.4)]) == {"a": 600_001, "b": 400_000}
    assert bagi_porsi(500, [("a", 1.0)]) == {"a": 500}
    assert sales_utama([("a", 0.4), ("b", 0.6)]) == "b"
    assert sales_utama([("a", 0.5), ("b", 0.5)]) == "a"   # seri → yang pertama
    assert sales_utama([]) == ""


# ═══ U6 — anti-sasaran: pindah toko tidak mengubah angka bulan lalu ══════════════════════════════════════════════
async def _potret_okt(sales_ids) -> Dict[str, Any]:
    from services import config_resolver as resolver
    from services.sales_force_service import sales_kpi
    out: Dict[str, Any] = {"sales_pesanan": await _capaian("2026-10", sales_ids)}
    await resolver.set_value("insentif.pemilik_angka", "pemilik_pelanggan", scope_type="entity", scope_id=KSC,
                             actor="uji", reason="uji PLG8 U6")
    try:
        out["pemilik_pelanggan"] = await _capaian("2026-10", sales_ids)
    finally:
        await resolver.clear_layer("insentif.pemilik_angka", scope_type="entity", scope_id=KSC, actor="uji",
                                   reason="uji PLG8 U6 selesai")
    for sid in sales_ids:
        k = await sales_kpi(sid, "2026-10", KSC)
        out[f"kpi:{sid}"] = (k["total_sales"], k["total_collected"], k["orders_count"])
    return out


async def test_PLG8_U6_angka_bulan_lalu_tetap(db, uji):
    s1, s2 = uji["s1"]["id"], uji["s2"]["id"]
    sebelum = await _potret_okt((s1, s2))
    assert sebelum["sales_pesanan"][s1]["omzet"] == 3_000_000 and sebelum["sales_pesanan"][s2]["omzet"] == 0
    assert sebelum["pemilik_pelanggan"][s1]["omzet"] == 3_000_000
    assert sebelum[f"kpi:{s1}"] == (3_000_000, 0, 1) and sebelum[f"kpi:{s2}"] == (0, 0, 0)
    await _pindah(uji["q"]["id"], s2, "2026-12-01T03:00:00+00:00")
    await _bangun_fakta()
    sesudah = await _potret_okt((s1, s2))
    for definisi in ("sales_pesanan", "pemilik_pelanggan"):
        for sid in (s1, s2):
            a = {k: v for k, v in sebelum[definisi][sid].items() if k not in KOLOM_T9}
            b = {k: v for k, v in sesudah[definisi][sid].items() if k not in KOLOM_T9}
            assert b == a and len(a) > 10, (definisi, sid, a, b)
    assert sesudah["sales_pesanan"][s1]["omzet"] == 3_000_000 and sesudah["sales_pesanan"][s2]["omzet"] == 0
    assert sesudah[f"kpi:{s1}"] == sebelum[f"kpi:{s1}"] and sesudah[f"kpi:{s2}"] == sebelum[f"kpi:{s2}"]
