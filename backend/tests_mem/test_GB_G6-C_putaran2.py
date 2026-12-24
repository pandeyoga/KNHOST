"""G6-C putaran 2 — perbaikan sesudah peninjauan: alur dua tahap kini bawaan, jadi permintaan toko (jenis dokumen) tidak lagi
sama dengan putusan Finance (hasil per roll), dan uang bisa keluar sebelum barang kembali.

Dunia uji `pembantu_rqc.dunia_rqc`: SO A Toko Sari R1 100 yd + R2 80 yd; SO B B1 + B2 @ 10 yd; harga 50.000/yd, lunas bulan ini.

Hitung tangan (komisi, tarif Rp 500/yd tanpa batas margin; semua pembayaran bulan ini = 200 yd):
  K1  belum ada retur                              → 200 × 500 = 100.000
  K2  toko minta Ganti barang, Finance Refund R1   → (200 − 100) × 500 = 50.000
  K3  toko minta Ganti barang, Store Credit R2     → (100 − 80) × 500 = 10.000
  K4  Finance memutus Tukar B1 → komisi sekali     → tetap 10.000
  K5  bulan sudah final 1.000 m, per roll Refund 200 m dari retur jenis penggantian → bulan retur −100.000 (dibawa)
"""
import base64
from datetime import date, timedelta
from typing import Any, Dict, List

import pytest

from pembantu_rqc import KSC, PNG, ambil, dunia_rqc, larik_bertapis, pindai, proses_uang, setujui
from services.book_date import tanggal_buku

FORM = "/api/sales-returns-form"
FOTO = {"name": "cacat.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}
BAG: Dict[str, Any] = {}


def hari(n: int) -> str:
    return (date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await db.products.update_one({"id": d["produk"]}, {"$set": {"category": "G6C2"}})
    await db.sales_orders.update_many({"id": {"$in": [x["id"] for x in d["so"].values()]}}, {"$set": {"items.0.category": "G6C2"}})
    await db.incentive_rates.insert_one({"id": "rate_g6c2", "entity_id": KSC, "category": "G6C2", "per_unit_amount": 500.0,
                                         "margin_cap_pct": 0.0, "status": "active"})
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def minta(klien, h, dunia, kode: str, qty: float, so: str = "A", **kw) -> Dict[str, Any]:
    """Retur dari form, harus 200."""
    r = await klien.post(FORM, headers=h, json={
        "order_id": dunia["so"][so]["id"], "wish": "ganti_barang", "photos": [FOTO], "return_plan": {"cara": "dikirim_toko"},
        "items": [{"roll_id": dunia["rolls"][kode]["id"], "quantity": qty, "unit": "yard", "reason": "warna_beda"}], **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def antrean(klien, h, url: str, qid: str) -> List[Dict[str, Any]]:
    r = await klien.get(url, headers=h)
    assert r.status_code == 200, r.text
    q = next((x for x in r.json()["queues"] if x["id"] == qid), None)
    assert q is not None, (qid, [x["id"] for x in r.json()["queues"]])
    return q["rows"]


def pesan(r) -> str:
    d = r.json().get("detail")
    return d.get("message") if isinstance(d, dict) else str(d)


# ═══ Komisi mengikuti hasil per roll, bukan permintaan toko ═════════════════════════════════════════════════════════════
async def _komisi(dunia) -> float:
    from services import sales_force_service as sf
    return (await sf.compute_commission(dunia["sales"]["id"], tanggal_buku()[:7], KSC))["total_incentive"]


async def test_G6C2_komisi_dipotong_menurut_putusan_finance(klien, h_sales, kepala_admin, db, dunia):
    assert await _komisi(dunia) == 100_000                                                  # K1
    for kode, qty, putus, sisa in (("R1", 100, "refund", 50_000), ("R2", 80, "store_credit", 10_000)):   # K2, K3
        ret = await minta(klien, h_sales, dunia, kode, qty)
        assert ret["return_type"] == "penggantian"                                          # yang diminta toko
        await setujui(klien, kepala_admin, ret["id"])
        r = await proses_uang(klien, kepala_admin, ret["id"], {dunia["rolls"][kode]["id"]: putus})
        assert r.status_code == 200, r.text
        assert await _komisi(dunia) == sisa, (kode, putus)
        BAG[kode] = ret["id"]
    ret = await minta(klien, h_sales, dunia, "B1", 10, so="B")
    await setujui(klien, kepala_admin, ret["id"])
    r = await proses_uang(klien, kepala_admin, ret["id"], {dunia["rolls"]["B1"]["id"]: "exchange"})
    assert r.status_code == 200, r.text
    BAG["B1"] = ret["id"]
    assert await _komisi(dunia) == 10_000                                                   # K4


async def test_G6C2_komisi_bulan_final_dikoreksi_di_bulan_retur(db, akun):
    """K5 — sampai lembar komisi: baris koreksi retur bulan November, saldo potongan dibawa."""
    from services import sales_force_service as sf
    u = await akun("sales", entitas=(KSC,))
    okt, nov = "2026-10-10T03:00:00+00:00", "2026-11-15T03:00:00+00:00"
    await db.sales_orders.insert_one({
        "id": "so_g6c2_k5", "number": "SO/G6C2/K5", "entity_id": KSC, "customer_id": "cus_g6c2", "status": "completed",
        "items": [{"product_id": "prd_g6c2", "sku": "G6C2", "product_name": "Kain", "category": "G6C2", "quantity": 1000,
                   "base_quantity": 1000, "unit": "meter", "base_unit": "meter", "price": 10_000, "line_total": 10_000_000,
                   "discount_percent": 0, "unit_cost": 0}],
        "subtotal": 10_000_000, "grand_total": 10_000_000, "created_at": "2026-10-02T03:00:00+00:00",
        "payments": [{"id": "pay_g6c2", "kind": "kas", "amount": 10_000_000, "date": okt, "created_at": okt}],
        "sales_team": [{"sales_id": u["id"], "role": "pic", "split_pct": 100.0}],
        "sales_attribution": [{"sales_id": u["id"], "split": 1.0}]})
    await db.commission_carry_balances.insert_one({
        "id": f"cmsb_{u['id']}_2026-10", "entity_id": KSC, "sales_id": u["id"], "period": "2026-10", "carry_out": 0.0,
        "total": 500_000.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00", "versi_aturan": 1})
    await db.sales_returns.insert_one({"id": "ret_g6c2_k5", "number": "RT-K5", "order_id": "so_g6c2_k5", "entity_id": KSC,
                                       "status": "refund_settled", "return_type": "penggantian", "flow": "qc2"})
    await db.credit_notes.insert_one({
        "id": "cn_g6c2_k5", "number": "CN-K5", "order_id": "so_g6c2_k5", "return_id": "ret_g6c2_k5", "entity_id": KSC,
        "status": "posted", "outcome": "per_roll", "created_at": nov, "net_amount": 2_000_000, "gross_amount": 2_000_000,
        "lines": [{"product_id": "prd_g6c2", "quantity": 200, "line_total": 2_000_000, "outcome": "refund"}]})
    lembar = await sf.compute_commission(u["id"], "2026-11", KSC)
    assert (lembar["commission_raw"], lembar["total_incentive"], lembar["carry_out"]) == (-100_000, 0, -100_000), lembar
    [kor] = [r for r in lembar["breakdown"] if r.get("price_reason") == "koreksi_retur"]
    assert kor["commission"] == -100_000


def test_G6C2_retur_tukar_satu_arti():
    """Satu fungsi murni untuk komisi, antrean, dan pesanan pengganti."""
    from services import return_state as st
    lama = {"return_type": "penggantian", "status": "credit_settled"}
    assert st.menunggu_pengganti(lama) and not st.menunggu_pengganti({**lama, "replacement_order_id": "so_x"})
    assert not st.menunggu_pengganti({**lama, "status": "refund_settled"})
    assert not st.menunggu_pengganti({**lama, "return_type": "retur"})
    per_roll = {"return_type": "penggantian", "status": "credit_settled", "items": [{"roll_ids": ["a", "b"]}]}
    assert not st.menunggu_pengganti({**per_roll, "roll_outcomes": {"a": {"outcome": "store_credit"}}})
    tukar = {**per_roll, "return_type": "retur", "roll_outcomes": {"a": {"outcome": "exchange"}}, "exchange_pending": True}
    assert st.menunggu_pengganti(tukar) and not st.menunggu_pengganti({**tukar, "replaced_roll_ids": ["a"]})
    assert not st.menunggu_pengganti({**tukar, "exchange_pending": False})
    assert st.nota_tukar("penggantian", "store_credit") and not st.nota_tukar("penggantian", "refund")
    assert not st.nota_tukar("penggantian", "per_roll") and not st.nota_tukar("retur", "store_credit")


# ═══ Antrean "Retur tukar" = persis yang diterima server ════════════════════════════════════════════════════════════════
async def test_G6C2_antrean_tukar_sama_dengan_server(klien, kepala_admin, db, dunia):
    rows = {x["ref_id"] for x in await antrean(klien, kepala_admin, "/api/sales-admin/desk", "retur_tukar")}
    assert BAG["B1"] in rows and not rows & {BAG["R1"], BAG["R2"]}, rows
    r = await klien.post(f"/api/sales-returns/{BAG['R2']}/replacement-order", headers=kepala_admin,
                         json={"items": [{"product_id": dunia["produk"], "qty_yard": 80}]})
    assert r.status_code == 400, r.text


async def test_G6C2_tukar_bertahap_tidak_terlupa(klien, h_sales, kepala_admin, db, dunia):
    """Finance memutus Tukar satu roll dulu, pengganti dibuat, lalu roll kedua: antrean muncul lagi dan server menerimanya.
    Pengganti pertama dibatalkan → hanya rollnya yang kembali menunggu; pengganti kedua tidak hilang dari retur."""
    from pembantu_rqc_klaim import so_pemasok
    from services import return_replacement_service as rpl
    await so_pemasok(db, dunia, [("T1", 30.0), ("T2", 40.0)])
    from services.roll_service import rebuild_balance
    t1, t2 = dunia["rolls"]["T1"], dunia["rolls"]["T2"]
    asal = await db.inventory_rolls.find_one({"id": t1["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_one({**asal, "id": "roll_g6c2_stok", "roll_no": "RL-G6C2-STOK", "status": "available", "length": 200.0,
                                         "length_initial": 200.0, "length_remaining": 200.0, "warehouse_id": dunia["gdj"]})
    await rebuild_balance(dunia["produk"], dunia["gdj"], KSC)
    r = await klien.post(FORM, headers=h_sales, json={
        "order_id": dunia["so"]["C"]["id"], "wish": "nota_kredit", "photos": [FOTO], "return_plan": {"cara": "dikirim_toko"},
        "items": [{"roll_id": x["id"], "quantity": x["length"], "unit": "yard", "reason": "warna_beda"} for x in (t1, t2)]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    await setujui(klien, kepala_admin, rid)
    pesanan = []
    for x in (t1, t2):
        assert (await proses_uang(klien, kepala_admin, rid, {x["id"]: "exchange"})).status_code == 200
        assert rid in {y["ref_id"] for y in await antrean(klien, kepala_admin, "/api/sales-admin/desk", "retur_tukar")}
        r = await klien.post(f"/api/sales-returns/{rid}/replacement-order", headers=kepala_admin,
                             json={"items": [{"product_id": dunia["produk"], "qty_yard": x["length"]}]})
        assert r.status_code == 200, r.text
        pesanan.append(r.json()["order"])
        assert rid not in {y["ref_id"] for y in await antrean(klien, kepala_admin, "/api/sales-admin/desk", "retur_tukar")}
    r = await klien.post(f"/api/sales-returns/{rid}/replacement-order", headers=kepala_admin,
                         json={"items": [{"product_id": dunia["produk"], "qty_yard": 1}]})
    assert r.status_code in (400, 409), r.text                                  # tidak ada yang menunggu lagi
    so1 = await db.sales_orders.find_one({"id": pesanan[0]["id"]}, {"_id": 0})
    await rpl.on_replacement_cancelled(so1, {"name": "uji"})
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (doc["replaced_roll_ids"], doc["exchange_pending"]) == ([t2["id"]], True), doc
    assert doc["replacement_order_id"] == pesanan[1]["id"]


# ═══ Barang belum kembali: ada yang diingatkan ══════════════════════════════════════════════════════════════════════════
async def test_G6C2_barang_belum_kembali_di_dua_meja(klien, h_sales, kepala_admin, akun, sesi, db, dunia):
    h_adm = await sesi(await akun("sales_admin"))
    toko = await db.customers.find_one({"id": dunia["sari"]["id"]})
    ret = await minta(klien, h_sales, dunia, "B2", 10, so="B",
                      return_plan={"cara": "dijemput", "address_id": toko["addresses"][0]["id"], "date": hari(2)})
    rid = ret["id"]

    async def cari(h, url):
        return [x for x in await antrean(klien, h, url, "retur_belum_kembali") if x["ref_id"] == rid]

    assert not await cari(h_adm, "/api/sales-admin/desk")                   # belum disetujui: belum ada yang ditunggu
    await setujui(klien, kepala_admin, rid)
    for h, url in ((h_adm, "/api/sales-admin/desk"), (h_sales, "/api/desks/me")):
        [x] = await cari(h, url)
        assert (x["ref_type"], x["number"], x["title"], x["badge"]) == ("sales_return", ret["number"], "Toko Sari", "belum kembali"), x
        for kata in ("Dijemput", toko["addresses"][0]["address"]):
            assert kata in x["subtitle"], x["subtitle"]
        assert not x["value"] and x["plan_date"] == hari(2) and x["value_text"].startswith("Dijemput, "), x
    r = await proses_uang(klien, kepala_admin, rid, {dunia["rolls"]["B2"]["id"]: "refund"})   # uang keluar dulu
    assert r.status_code == 200 and (await db.sales_returns.find_one({"id": rid}))["status"] == "refund_settled", r.text
    assert await cari(h_sales, "/api/desks/me") and await cari(h_adm, "/api/sales-admin/desk")
    # Terlambat dihitung dari tanggal rencana (atau tanggal disetujui bila lebih akhir) memakai pengaturan per PT.
    await db.sales_returns.update_one({"id": rid}, {"$set": {"approved_at": f"{hari(-20)}T03:00:00+00:00", "return_plan.date": hari(-7)}})
    assert (await cari(h_sales, "/api/desks/me"))[0]["badge"] == "belum kembali"
    await db.sales_returns.update_one({"id": rid}, {"$set": {"return_plan.date": hari(-8)}})
    assert (await cari(h_sales, "/api/desks/me"))[0]["badge"] == "terlambat"
    from services import config_resolver
    await config_resolver.set_value("returns.barang_kembali_terlambat_hari", 10, scope_type="entity", scope_id=KSC, reason="uji G6-C")
    assert (await cari(h_adm, "/api/sales-admin/desk"))[0]["badge"] == "belum kembali"
    # Beranda HP memakai baris yang sama. Sales lain tidak melihat retur ini.
    lain = await sesi(await akun("sales", entitas=(KSC,)))
    assert not await cari(lain, "/api/desks/me")
    for h, ada in ((h_sales, True), (lain, False)):
        hp = (await klien.get("/api/penjualan-saya/retur-belum-kembali", headers=h)).json()["items"]
        assert (rid in {x["ref_id"] for x in hp}) is ada, hp
    # Dibawa sales = belum tiba; diterima gudang = hilang dari kedua meja.
    no = dunia["rolls"]["B2"]["roll_no"]
    await ambil(klien, h_sales, rid, no)
    [x] = await cari(h_sales, "/api/desks/me")
    assert "Dibawa" in x["subtitle"], x["subtitle"]
    await pindai(klien, kepala_admin, rid, "received", no, dunia["gdj"])
    assert not await cari(h_sales, "/api/desks/me") and not await cari(h_adm, "/api/sales-admin/desk")


async def test_G6C2_daftar_retur_saya_membawa_tahap_barang(klien, h_sales):
    r = await klien.get("/api/penjualan-saya/retur", headers=h_sales)
    assert r.status_code == 200, r.text
    x = next(i for i in r.json()["items"] if i["id"] == BAG["R1"])
    assert (x["status"], x["flow"], x["goods_stage"]) == ("refund_settled", "qc2", "at_customer"), x
