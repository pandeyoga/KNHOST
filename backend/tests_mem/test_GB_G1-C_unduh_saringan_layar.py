"""G1-C — unduhan dari sebuah layar berisi baris yang SAMA dengan daftar di layar itu (`screen_filter`): kelompok status
"Penjualan Saya", dan daftar kwitansi "belum dicocokkan dengan mutasi bank"."""
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T = "2026-11-28T00:00:00+00:00"


@pytest.fixture(scope="module")
async def data(db, akun, sesi, kepala_admin):
    s1, s2 = await akun("sales"), await akun("sales")

    def so(owner, status, **kw):
        n = uuid.uuid4().hex[:7]
        return {"id": f"so_{n}", "number": f"SL-{n}", "entity_id": KSC, "customer_id": "g1c_sl", "customer_name": "Toko Saring",
                "order_type": "regular", "status": status, "grand_total": 100.0, "sales_id": owner["id"],
                "created_by": owner["id"], "created_at": T, "updated_at": T, **kw}
    v = {"verification": {"status": "verified"}}
    await db.sales_orders.insert_many([
        so(s1, "reserved"), so(s1, "waiting_stock", has_backorder=True), so(s1, "delivered", **v), so(s1, "cancelled"),
        so(s1, "reserved", order_type="sample"), so(s2, "reserved"),
        so(s2, "waiting_approval", sub_status=["menunggu_approval_nilai"],
           sales_team=[{"sales_id": s1["id"], "sales_name": "x", "share_pct": 30}])])
    return {"s1": s1, "h1": await sesi(s1), "adm": {**kepala_admin, "X-Entity-Id": KSC}}


async def _pratinjau(klien, h, **spec):
    return await klien.post("/api/export-center/preview", headers=h, json={"limit": 200, **spec})


async def test_unduhan_penjualan_saya_mengikuti_kelompok_status(klien, db, data):
    r = (await klien.get("/api/penjualan-saya/ringkasan", headers=data["h1"])).json()
    # G5-C (keputusan pemilik) — Keep = barangnya ada dan ditahan: pesanan yang masih menunggu barang pindah ke Pending (dulu 3).
    n = {k: r["kelompok"][k]["count"] for k in ("semua", "keep", "pending_stok", "belum_verifikasi")}
    assert n == {"semua": 5, "keep": 2, "pending_stok": 1, "belum_verifikasi": 3}
    for k in r["urutan"]:
        layar = (await klien.get("/api/penjualan-saya/pesanan", headers=data["h1"],
                                 params={"kelompok": k, "page": 1, "page_size": 100})).json()
        u = await _pratinjau(klien, data["h1"], dataset="sales_orders", columns=["number"],
                             screen_filter=f"penjualan_saya:{k}", sort=[{"key": "created_at", "dir": "desc"}])
        assert u.status_code == 200, u.text
        assert {x["number"] for x in u.json()["rows"]} == {x["number"] for x in layar["items"]}, k
        assert u.json()["total"] == layar["total"] == r["kelompok"][k]["count"], k
        assert r["kelompok"][k]["label"] in u.json()["filter_text"]      # tertulis di lembar Ringkasan berkas
    # peran yang melihat semua pun: berkas dari layar "Saya" tetap hanya miliknya
    u = await _pratinjau(klien, data["adm"], dataset="sales_orders", columns=["number"], screen_filter="penjualan_saya:semua")
    layar = (await klien.get("/api/penjualan-saya/pesanan", headers=data["adm"], params={"page": 1, "page_size": 20})).json()
    assert u.json()["total"] == layar["total"]
    # cari mengikuti layar ini juga
    u = await _pratinjau(klien, data["h1"], dataset="sales_orders", columns=["number"], screen_filter="penjualan_saya:semua",
                         search="Toko Saring")
    assert u.json()["total"] == 5


async def test_unduhan_retur_saya(klien, db, data):
    so = await db.sales_orders.find_one({"sales_id": data["s1"]["id"], "status": "delivered"})
    lain = {"id": "g1c_rt2", "number": "RTS-2", "entity_id": KSC, "order_id": "so_lain", "customer_id": "x", "status": "requested",
            "created_at": T}
    await db.sales_returns.insert_many([{**lain, "id": "g1c_rt1", "number": "RTS-1", "order_id": so["id"]}, lain])
    layar = (await klien.get("/api/penjualan-saya/retur", headers=data["h1"], params={"page": 1, "page_size": 50})).json()
    u = await _pratinjau(klien, data["h1"], dataset="sales_returns", columns=["number"], screen_filter="penjualan_saya")
    assert u.status_code == 200, u.text
    assert {x["number"] for x in u.json()["rows"]} == {x["number"] for x in layar["items"]} == {"RTS-1"}


async def test_unduhan_kwitansi_belum_dicocokkan(klien, db, data):
    k = {"entity_id": KSC, "customer_id": "g1c_sl", "customer_name": "Toko Saring", "status": "posted", "amount": 10.0,
         "receipt_date": "2026-01-02T00:00:00+00:00", "created_at": T, "method": "transfer"}
    await db.ar_receipts.insert_many([
        {**k, "id": "g1c_k1", "number": "KWS-1"}, {**k, "id": "g1c_k2", "number": "KWS-2", "bank_verified": True},
        {**k, "id": "g1c_k3", "number": "KWS-3", "status": "void"}, {**k, "id": "g1c_k4", "number": "KWS-4", "method": "cash"}])
    layar = (await klien.get("/api/ar-receipts", headers=data["adm"], params={
        "bank_verified": "false", "older_than_days": "", "page": 1, "page_size": 200, "entity_id": KSC})).json()
    u = await _pratinjau(klien, data["adm"], dataset="ar_receipts", columns=["number"], screen_filter="belum_cocok_bank")
    assert u.status_code == 200, u.text
    nomor = {x["number"] for x in u.json()["rows"]}
    assert nomor == {x["number"] for x in layar["items"]}
    assert "KWS-1" in nomor and not nomor & {"KWS-2", "KWS-3", "KWS-4"}


async def test_saringan_asing_ditolak(klien, data):
    for nama, ds in (("penjualan_saya:ngawur", "sales_orders"), ("penjualan_saya", "customers"), ("tidak_ada", "sales_orders")):
        r = await _pratinjau(klien, data["h1"], dataset=ds, columns=["entity_id"], screen_filter=nama)
        assert r.status_code == 422, (nama, r.text)


async def test_label_kode_di_berkas_memakai_bahasa_layar(klien, db, data):
    await db.hr_visits.insert_one({"id": "g1c_hv", "entity_id": KSC, "employee_name": "Uji Hasil", "customer_name": "T",
                                   "date": "2026-12-20", "outcome": "followup", "status": "done", "created_at": T})
    r = await _pratinjau(klien, data["adm"], dataset="hr_visits", columns=["outcome"],
                         filter={"op": "and", "items": [{"field": "employee_name", "cmp": "eq", "value": "Uji Hasil"}]})
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["outcome"] == "Perlu ditindaklanjuti"
    # catatan lama menulis kode yang sama dengan garis bawah: tetap terbaca di berkas dan ikut tersaring lewat labelnya
    await db.hr_visits.update_one({"id": "g1c_hv"}, {"$set": {"outcome": "follow_up"}})
    r = await _pratinjau(klien, data["adm"], dataset="hr_visits", columns=["outcome"], filter={"op": "and", "items": [
        {"field": "employee_name", "cmp": "eq", "value": "Uji Hasil"},
        {"field": "outcome", "cmp": "eq", "value": "Perlu ditindaklanjuti"}]})
    assert [x["outcome"] for x in r.json()["rows"]] == ["Perlu ditindaklanjuti"], r.text
