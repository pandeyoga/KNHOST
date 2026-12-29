"""PG-463, PG-1244, PG-1245, LN-112 — kolom uang di Pusat Export = angka di layarnya.

`sales_finance` dan `sales_report` memakai `$lookup` yang tidak dikenal database tiruan, jadi diuji lewat HTTP terhadap server yang sedang berjalan
(`REACT_APP_BACKEND_URL`) di database uji lokal (`MONGO_URL`/`DB_NAME`). Hanya membaca. Tidak untuk data nyata.
"""
import os
import re
from collections import defaultdict
from pathlib import Path

import pytest
import requests
from pymongo import MongoClient

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
DB = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("DB_NAME", "test_database")]
SANDI = re.search(r"admin@kainnusantara\.id` / `([^`]+)`", (Path(__file__).resolve().parents[2] / "AGENTS.md").read_text(encoding="utf-8")).group(1)
MATI = ("cancelled", "draft", "expired", "rejected")


def masuk(nama, pt="all"):
    r = requests.post(f"{BASE}/auth/login", json={"email": f"{nama}@kainnusantara.id", "password": SANDI}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": pt}


@pytest.fixture(scope="module")
def h():
    return masuk("admin")


def baris(h, dataset, **isi):
    out, skip = [], 0
    while True:
        r = requests.post(f"{BASE}/export-center/preview", headers=h, timeout=120,
                          json={"dataset": dataset, "limit": 200, "skip": skip, "entity_scope": "all", **isi})
        assert r.status_code == 200, r.text
        out += r.json()["rows"]
        skip += 200
        if skip >= r.json()["total"] or not r.json()["rows"]:
            return out


def _pesanan():
    return {o["number"]: o for o in DB.sales_orders.find({}, {"_id": 0}) if o["status"] not in MATI and o.get("order_type") != "sample"
            and not o.get("replacement_for_return")}


def _dekat(a, b):
    return abs(float(a or 0) - float(b or 0)) < 1


def test_ditagih_sama_dengan_layar_piutang(h):
    per, so = {r["number"]: r for r in baris(h, "sales_finance")}, _pesanan()
    assert set(per) == set(so)   # batal, draf, sample, dan pengganti retur bukan penjualan
    if not DB.journal_entries.count_documents({"source_type": "shipment_revenue", "status": {"$ne": "void"}}):
        pytest.skip("data contoh ini belum punya surat jalan yang dijurnal")
    assert sum(r["invoiced_value"] for r in per.values()) > 0, "Ditagih nol di semua baris"
    dicek = 0
    for cid in sorted({o["customer_id"] for o in so.values()}):
        r = requests.get(f"{BASE}/ar/aging/{cid}", headers=h, timeout=60)
        assert r.status_code == 200, r.text
        for x in r.json()["items"]:
            if x["order_number"] not in per:
                continue
            b, bayar = per[x["order_number"]], sum(float(p.get("amount") or 0) for p in so[x["order_number"]].get("payments") or [])
            assert _dekat(b["open_amount"], x["outstanding"]), (x["order_number"], b["open_amount"], x["outstanding"])
            assert _dekat(min(b["open_amount"], max(0.0, b["invoiced_value"] - bayar)), x["ar_ledger"]), (x["order_number"], b, x)
            dicek += 1
    assert dicek


def test_retur_kas_dan_dipesan_sama_dengan_sumbernya(h):
    so, retur, kas = _pesanan(), defaultdict(float), defaultdict(float)
    for n in DB.credit_notes.find({"status": {"$nin": ["void", "pending_finance"]}, "source": {"$in": ["sales_return", "sales_return_roll"]}}):
        retur[n["order_number"]] += n["net_amount"]
    for k in DB.ar_receipts.find({"status": {"$nin": ["void", "cancelled", "rejected", "draft"]}}):
        for a in k.get("allocations") or []:
            kas[a["order_number"]] += float(a.get("applied") or 0)
    if not (retur and kas):
        pytest.skip("data contoh ini belum punya nota retur dan kwitansi")
    for r in baris(h, "sales_finance"):
        o = so[r["number"]]
        dipesan = float(o["grand_total"]) - float(o.get("ppn_amount") or 0)
        assert _dekat(r["net_subtotal"], dipesan) and _dekat(r["returned_value"], retur[r["number"]]) and _dekat(r["cash_received"], kas[r["number"]]), r
        assert _dekat(r["net_sales"], dipesan - retur[r["number"]]), r


def test_rapor_sales_sama_dengan_pesanan_dan_jumlahnya_per_satuan(h):
    so, rows = _pesanan(), baris(h, "sales_report")
    assert _dekat(sum(r["attributed_net"] for r in rows), sum(float(o["grand_total"]) - float(o.get("ppn_amount") or 0) for o in so.values()))
    assert bool(sum(r["attributed_returns"] for r in rows)) == bool(DB.credit_notes.count_documents({"source": {"$in": ["sales_return", "sales_return_roll"]}, "status": "posted"}))
    assert _dekat(sum(r["so_count"] for r in rows), len(so))
    pesan = defaultdict(float)
    for o in so.values():
        for i in o["items"]:
            pesan[(i.get("base_unit") or i.get("unit") or "").lower()] += float(i.get("base_quantity") or i.get("quantity") or 0)
    for satuan in ("yard", "meter", "kg"):
        assert _dekat(sum(r[f"qty_{satuan}"] or 0 for r in rows), pesan[satuan]), satuan
    assert not any(r["qty_lain"] for r in rows) or set(pesan) - {"yard", "meter", "kg"}


def test_nilai_retur_dan_nota_terisi(h):
    asli = {r["number"]: r.get("credit_note_amount") for r in DB.sales_returns.find({}) if r.get("credit_note_amount")}
    per = {r["number"]: r["total_amount"] for r in baris(h, "sales_returns")}
    assert all(_dekat(per[k], v) for k, v in asli.items())


#: dataset → (kolom ekspor, kolom dokumen): yang dulu selalu kosong karena membaca isian yang tidak pernah disimpan
KOLOM = {"credit_notes": ("amount", "credit_notes"), "contra_bons": ("total_amount", "contra_bons"), "landed_cost_vouchers": ("total_amount", "landed_cost_vouchers"),
         "rfqs": ("number", "rfqs"), "goods_receipts": ("po_number", "goods_receipts")}


@pytest.mark.parametrize("dataset", sorted(KOLOM))
def test_kolom_nilai_dan_nomor_tidak_kosong(h, dataset):
    kolom, koleksi = KOLOM[dataset]
    if not DB[koleksi].count_documents({}):
        pytest.skip("belum ada dokumennya di data contoh")
    rows = baris(h, dataset)
    assert rows and all(r[kolom] not in (None, "", 0) for r in rows), rows[:2]


def test_berkas_kontrabon_mengikuti_izin_layarnya(h):
    """Berkasnya ditulis dari salinan sementara: samarannya harus sama dengan pratinjau dan layarnya."""
    kolom = ["number", "total_amount", "net_payable"]

    def berkas(kepala):
        r = requests.post(f"{BASE}/export-center/quick", headers=kepala, timeout=120, json={"dataset": "contra_bons", "columns": kolom, "format": "csv", "entity_scope": "active"})
        assert r.status_code == 200, r.text
        return [b for b in r.content.decode("utf-8-sig").splitlines() if "/CB-" in b]
    if not DB.contra_bons.count_documents({"entity_id": "ent_ksc", "totals.net_payable": {"$gt": 0}}):
        pytest.skip("data contoh ini belum punya kontrabon")
    gudang, admin = berkas(masuk("wh.admin", "ent_ksc")), berkas({**h, "X-Entity-Id": "ent_ksc"})
    assert len(gudang) == len(admin) > 0 and all(b.count("••••") == 2 for b in gudang) and not any("••••" in b for b in admin), gudang[:2]


def test_angka_piutang_tidak_ikut_untuk_yang_tidak_membuka_layarnya():
    md = masuk("md", "ent_ksc")
    assert requests.get(f"{BASE}/ar/aging", headers=md, timeout=60).status_code == 403
    r = requests.post(f"{BASE}/export-center/preview", headers=md, timeout=60, json={"dataset": "sales_finance", "limit": 5})
    assert r.status_code == 200 and not {"invoiced_value", "cash_received", "open_amount"} & set(r.json()["rows"][0]), r.text[:300]
    r = requests.post(f"{BASE}/export-center/preview", headers=md, timeout=60, json={"dataset": "sales_finance", "columns": ["number", "open_amount"], "limit": 5})
    assert r.status_code == 403, r.text[:300]
