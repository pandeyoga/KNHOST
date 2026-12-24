"""G1-H putaran 3 — nilai pesanan khusus yang tampil & tercetak = pesanan penjualan dan tagihannya, di semua tempat.

Dulu layar, daftar, pratinjau, cetakan (dan terbilangnya), unduhan, dan meja kerja menulis `special_orders.total_amount`: nilai
sebelum PPN yang tidak ikut turun saat sisanya ditutup, dan nilai tiap baris di kertas menjadi "-"."""
import html as _html
import re

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from test_BTP4_tutup_sisa import HARGA, _setujui, _so, _tutup, siap  # noqa: F401
from test_GB_G1H_tutup_sisa import _batal, _dua, _od, _satu

pytestmark = pytest.mark.anyio


def _teks(r):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", "", r.text, flags=re.S))))


async def _di_semua_tempat(klien, h, od, nilai, *, di_kertas=(), tidak=()):
    """Rincian, daftar, angka per keadaan, cetakan + terbilang, daftar Pusat Dokumen, unduhan, rantai dokumen."""
    from services.pdf_engine import fmt_rp, terbilang
    oid = od["id"]
    d = (await klien.get(f"/api/special-orders/{oid}", headers=h)).json()
    assert d["nilai"]["grand_total"] == nilai, d["nilai"]
    r = (await klien.get("/api/special-orders", headers=h, params={"entity_id": KSC})).json()
    baris = next(x for x in r["items"] if x["id"] == oid)
    assert baris["nilai"]["grand_total"] == nilai
    assert round(sum(v["total_amount"] for v in r["by_status"].values()), 2) == round(sum(x["nilai"]["grand_total"] for x in r["items"]), 2)
    kertas = _teks(await klien.get(f"/api/pdf/render/special_order/{oid}", headers=h, params={"format": "html"}))
    assert fmt_rp(nilai) in kertas and terbilang(nilai) in kertas, kertas
    for t in di_kertas:
        assert t in kertas, (t, kertas)
    for t in tidak:
        assert t not in kertas, (t, kertas)
    r = (await klien.get("/api/pdf/documents/special_order", headers=h, params={"q": od["number"]})).json()
    assert [x["amount"] for x in r["documents"]] == [nilai], r
    from services import doc_refs_service as refs   # Jejak Dokumen & pencarian dokumen
    assert refs.node_of("special_order", await refs.load_doc("special_order", oid))["amount"] == nilai
    assert [x["amount"] for x in await refs.search(od["number"]) if x["doc_type"] == "special_order"] == [nilai]
    r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": "special_orders", "columns": ["number", "total_amount"]})
    assert r.status_code == 200, r.text
    assert any(od["number"] in map(str, x.values() if isinstance(x, dict) else x) and nilai in (x.values() if isinstance(x, dict) else x)
               for x in r.json()["rows"]), r.json()["rows"]
    if d.get("linked_sales_order_id"):
        r = (await klien.get(f"/api/documents/relations/sales_order/{d['linked_sales_order_id']}", headers=h)).json()
        assert [n["amount"] for s in r["stages"] for n in s["docs"] if n["type"] == "special_order"] == [nilai], r["stages"][0]
    return d["nilai"], kertas


async def test_sisa_ditutup_sama_dengan_pesanan_penjualan(klien, db, siap, monkeypatch, kepala_admin):
    od, k = await _satu(klien, db, siap, monkeypatch)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"total_amount": 10_936_000.0}})
    awal, _ = await _di_semua_tempat(klien, kepala_admin, od, 12_138_960)   # 109,36 × 100.000 + PPN 11 %
    assert awal["grand_total_before"] is None
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    assert (await _so(db, k["so"]))["grand_total"] == 10_656_000
    n, kertas = await _di_semua_tempat(klien, kepala_admin, od, 10_656_000, di_kertas=[
        "96 meter", "Rp 9.600.000", "Sisa ditutup, semula 109,36 meter", "Total (termasuk PPN)", "Semula Rp 12.138.960"])
    b, = n["baris"]
    assert (b["status"], b["quantity"], b["line_total"], b["unit_price"]) == ("ditutup", 96, 9_600_000, 100_000)
    assert n["grand_total_before"] == 12_138_960 and n["ppn_amount"] == 1_056_000 and n["adjustment_amount"] == 0


async def test_barang_batal_tetap_disebut_dan_tidak_dijumlah(klien, db, siap, monkeypatch, kepala_admin):
    od, k, _a, b, _r, _t = await _dua(klien, db, siap, monkeypatch)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"items.0.description": "Voile Merah", "items.1.description": "Voile Biru"}})
    assert (await _batal(klien, siap["h"], od, b)).status_code == 200
    berlaku = (await _so(db, k["so"]))["grand_total"]
    assert berlaku == 12_138_960
    n, kertas = await _di_semua_tempat(klien, kepala_admin, od, berlaku, di_kertas=[
        "Voile Biru (Batal)", "Batal, semula 54,68 meter senilai Rp 5.468.000", "Rp 10.936.000", "Voile Merah"], tidak=["Voile Merah (Batal)"])
    batal = next(x for x in n["baris"] if x["item_id"] == b)
    assert (batal["status"], batal["quantity"], batal["line_total"], batal["line_total_before"]) == ("batal", 0, 0, 5_468_000)
    assert batal["unit_price"] is None
    assert n["subtotal"] == 10_936_000 == sum(x["line_total"] for x in n["baris"])
    # Lalu sisa barang pertama ditutup: 40 m terkirim.
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    n, _ = await _di_semua_tempat(klien, kepala_admin, od, 4_440_000, di_kertas=["40 meter", "Sisa ditutup, semula 109,36 meter"])
    assert n["grand_total_before"] == 18_208_440   # (109,36 + 54,68) × 100.000 × 1,11: sebelum kejadian pertama


async def test_batal_sebelum_ada_pesanan_penjualan(klien, db, siap, monkeypatch, kepala_admin):
    a, b, c = uid("it"), uid("it"), uid("it")
    od = {"id": uid("od"), "number": f"KSC/SORD-{uid('x')[-6:]}", "entity_id": KSC, "status": "confirmed", "customer_name": "Toko Uji",
          "customer_id": siap.get("cus") or "", "title": "Tiga barang", "price_locked": True, "total_amount": 6_000_000.0,
          "pricing": {"locked": True, "mode": "items", "total": 6_000_000.0, "items": [
              {"item_id": i, "line_no": n, "quantity": 10.0 * n, "unit": "yard", "total": 1_000_000.0 * n, "product_id": f"p{n}"}
              for n, i in enumerate((a, b, c), 1)]},
          "items": [{"id": i, "line_no": n, "description": f"Barang {n}", "quantity": 10.0 * n, "unit": "yard", "status": "active", "subtotal": 1.0}
                    for n, i in enumerate((a, b, c), 1)], "status_history": [], "created_at": now_iso()}
    await db.special_orders.insert_one(dict(od))
    await _di_semua_tempat(klien, kepala_admin, od, 6_000_000, di_kertas=["Rp 1.000.000", "Rp 2.000.000", "Rp 3.000.000"])
    assert (await _batal(klien, siap["h"], od, b)).status_code == 200
    n, _ = await _di_semua_tempat(klien, kepala_admin, od, 4_000_000, di_kertas=[
        "Barang 2 (Batal)", "Batal, semula 20 yard senilai Rp 2.000.000", "Semula Rp 6.000.000"])
    assert [x["line_total"] for x in n["baris"]] == [1_000_000, 0, 3_000_000] and n["grand_total_before"] == 6_000_000


# ── Aturan hitungnya (tanpa layar) + rumus basis data yang sama ─────────────────────────────────────────────────────
def _contoh():
    so = {"id": "S", "status": "confirmed", "ppn_mode": "excluded"}
    satu = {"items": [{"id": "i1", "line_no": 1, "quantity": 100, "unit": "yard", "subtotal": 6e6}], "total_amount": 2_500_000.0,
            "pricing": {"locked": True, "total": 2_500_000.0}, "status": "confirmed"}
    dua = {"items": [{"id": "i1", "quantity": 10, "unit": "yard", "subtotal": 5e5}, {"id": "i2", "quantity": 20, "unit": "yard", "subtotal": 9e5}],
           "total_amount": 1.4e6, "status": "confirmed"}
    b = {"product_id": "p1", "quantity": 100.0, "unit": "yard", "line_total": 2_500_000.0}
    return {
        "belum SO, satu barang memakai harga yang dikunci": (satu, None, 2_500_000, [2_500_000], 0),
        "belum SO, belum dikunci: harga target": (dua, None, 1_400_000, [500_000, 900_000], 0),
        "dikunci cara lama (satu harga untuk dua barang): selisihnya disebut": ({**dua, "total_amount": 1_000_000.0}, None, 1_000_000, [500_000, 900_000], -400_000),
        "tanpa daftar barang (data lama)": ({"custom_item": {"description": "X", "quantity": 5, "unit": "m"}, "total_amount": 7.0, "status": "done"}, None, 7, [7], 0),
        "SO: PPN di luar harga dan diskon pesanan": (satu, {**so, "items": [b], "ppn_amount": 247_500.0, "grand_total": 2_497_500.0}, 2_497_500, [2_500_000], -250_000),
        "SO: harga sudah termasuk PPN": (satu, {**so, "ppn_mode": "included", "items": [b], "ppn_amount": 247_747.75, "grand_total": 2_500_000.0}, 2_500_000, [2_500_000], 0),
        "SO: baris tambahan dari koreksi ikut disebut": (satu, {**so, "items": [b, {**b, "product_id": "p9", "line_total": 1000.0}], "ppn_amount": 0, "grand_total": 2_501_000.0},
                                                         2_501_000, [2_500_000, 1000], 0),
        "SO cara lama: satu baris untuk dua barang": (dua, {**so, "items": [{**b, "product_id": "p9", "line_total": 1e6}], "ppn_amount": 0, "grand_total": 1_000_000.0},
                                                      1_000_000, [0, 0, 1_000_000], 0),
        "SO batal, pesanan khususnya masih jalan": (satu, {**so, "status": "cancelled", "items": [b], "grand_total": 9.0}, 2_500_000, [2_500_000], 0),
        "keduanya batal: sama dengan SO-nya": ({**satu, "status": "cancelled"}, {**so, "status": "cancelled", "items": [b], "ppn_amount": 0, "grand_total": 2_500_000.0},
                                               2_500_000, [2_500_000], 0)}


@pytest.mark.parametrize("nama", list(_contoh()))
async def test_aturan_hitung_dan_rumus_basis_data(db, nama):
    from services import special_order_nilai as sn
    od, so, total, baris, selisih = _contoh()[nama]
    n = sn.hitung(od, so)
    assert (n["grand_total"], [b["line_total"] for b in n["baris"]], n["adjustment_amount"]) == (total, baris, selisih), n
    oid, sid = uid("od"), uid("so")
    if so:
        await db.sales_orders.insert_one({**so, "id": sid})
    await db.special_orders.insert_one({**od, "id": oid, **({"linked_sales_order_id": sid} if so else {})})
    x = [d async for d in db.special_orders.aggregate([{"$match": {"id": oid}}, *sn.TAHAP])]
    assert x[0]["nilai_tampil"] == total and "_so" not in x[0]
    assert await sn.total(await _od(db, {"id": oid})) == total


async def test_meja_kerja_memakai_nilai_yang_sama(db, siap):
    """Antrean "barang siap, pengiriman belum disiapkan": pesanan penjualannya sudah ada, nilainya = nilai pesanan itu."""
    oid, sid = uid("od"), uid("so")
    await db.sales_orders.insert_one({"id": sid, "status": "confirmed", "entity_id": KSC, "items": [], "ppn_amount": 11.0, "grand_total": 111.0, "created_at": now_iso()})
    await db.special_orders.insert_one({"id": oid, "number": uid("N"), "entity_id": KSC, "status": "ready", "linked_sales_order_id": sid, "customer_name": "T", "request_types": ["labdip"],
                                        "total_amount": 100.0, "shipping_error": "belum", "created_at": now_iso(), "updated_at": now_iso()})
    from services import special_order_phase2 as p2
    baris = [o for o in (await p2.desk_rows({"entity_id": KSC}))["siap_kirim"] if o["id"] == oid]
    assert [o["nilai"]["grand_total"] for o in baris] == [111]


def test_jumlah_yang_diubah_di_pesanan_penjualan_menyebut_semulanya():
    """Jumlahnya diubah lewat Ubah pesanan (naik atau turun): nilai mengikuti pesanan penjualannya, jumlah semula tetap disebut."""
    from services.special_order_nilai import hitung
    od = {"status": "in_production", "total_amount": 1000000, "items": [{"id": "a", "line_no": 1, "quantity": 100, "unit": "yard"}]}
    for jumlah in (120, 80):
        so = {"status": "confirmed", "grand_total": jumlah * 10000,
              "items": [{"special_order_item_id": "a", "quantity": jumlah, "unit": "yard", "line_total": jumlah * 10000}]}
        n = hitung(od, so)
        assert (n["baris"][0]["quantity"], n["baris"][0]["status"], n["baris"][0]["keterangan"]) == (jumlah, "berubah", "Semula 100 yard")
        assert n["grand_total"] == n["baris"][0]["line_total"] == jumlah * 10000
