"""G6-C — retur ringkas satu alur: satu permintaan dari form (komputer & HP) = satu retur yang langsung diajukan.

Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc): Toko Sari milik sales uji — SO A: R1 100 yd, R2 80 yd; SO B: B1, B2 @ 10 yd.
Toko Lain (bukan milik sales itu) — RX 50 yd. Pengaturan `returns.alur_dua_tahap` SENGAJA tidak disetel: alur ringkas =
bawaan (keputusan 8 gelombang besar).

Hitung tangan
  A1  R1 utuh 100 yd + R2 sebagian 30 yd dari 80 yd → satu baris barang 130 yd; R2 = sudah dipotong, sisa 30 yd.
  A2  alasan tersering menurut jumlah: warna_beda 100 yd > salah_pesan 30 yd → alasan dokumen warna_beda (ongkir KN).
"""
import base64
from datetime import date, timedelta
from typing import Any, Dict

import pytest

from pembantu_rqc import KSC, PNG, dunia_rqc
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan
from services.book_date import tanggal_buku

FORM = "/api/sales-returns-form"
FOTO = {"name": "cacat.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}
BAG: Dict[str, Any] = {}


def hari(n: int) -> str:
    return (date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
async def dunia(db):
    return await dunia_rqc(db)


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


def baris(dunia, kode: str, qty: float, alasan: str = "warna_beda", **kw) -> Dict[str, Any]:
    return {"roll_id": dunia["rolls"][kode]["id"], "quantity": qty, "unit": "yard", "reason": alasan, **kw}


def badan(dunia, items, so: str = "A", **kw) -> Dict[str, Any]:
    return {"order_id": dunia["so"][so]["id"], "items": items, "wish": "ganti_barang", "photos": [FOTO],
            "return_plan": {"cara": "dikirim_toko"}, "notes": "", **kw}


def pesan(r) -> str:
    d = r.json().get("detail")
    return d.get("message") if isinstance(d, dict) else str(d)


# ═══ Isi form dalam sekali ambil ════════════════════════════════════════════════════════════════════════════════════
async def test_G6C_form_sekali_ambil(klien, h_sales, dunia):
    r = await klien.get(f"{FORM}/pesanan/{dunia['so']['A']['id']}", headers=h_sales)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["order"]["number"] == dunia["so"]["A"]["number"] and j["order"]["customer_name"] == "Toko Sari"
    assert j["customer"]["id"] == dunia["sari"]["id"] and j["customer"]["addresses"][0]["city"] == "Bandung"
    assert {x["roll_no"]: x["remaining"] for x in j["rolls"]} == {
        dunia["rolls"]["R1"]["roll_no"]: 100, dunia["rolls"]["R2"]["roll_no"]: 80}
    assert {"warna_beda", "salah_pesan"} <= {a["value"] for a in j["reasons"]}
    assert [a["value"] for a in j["reasons"] if a["butuh_catatan"]] == ["lain"]
    assert [w["value"] for w in j["wishes"]] == ["ganti_barang", "nota_kredit"]   # "Perbaikan" belum punya jalur
    assert [c["value"] for c in j["methods"]] == ["dijemput", "dikirim_toko", "diantar_sales"]
    assert {c["value"]: c["date"] for c in j["methods"]} == {
        "dijemput": hari(1), "dikirim_toko": hari(0), "diantar_sales": hari(0)}
    assert j["photo_min"] == 1 and j["window"]["within"] is True, j["window"]


async def test_G6C_pesanan_orang_lain_ditolak_tanpa_nama(klien, h_sales, dunia):
    r = await klien.get(f"{FORM}/pesanan/{dunia['so']['lain']['id']}", headers=h_sales)
    assert r.status_code == 403 and "Toko Lain" not in r.text, r.text
    r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [baris(dunia, "RX", 50)], so="lain"))
    assert r.status_code == 403 and "Toko Lain" not in r.text, r.text


async def test_G6C_pindai_roll_menemukan_pesanannya(klien, h_sales, dunia):
    r2 = dunia["rolls"]["R2"]
    r = await klien.get(f"{FORM}/roll", headers=h_sales, params={"code": f"Roll {r2['roll_no'].lower()}"})
    assert r.status_code == 200, r.text
    assert (r.json()["roll_id"], r.json()["order_id"]) == (r2["id"], dunia["so"]["A"]["id"]), r.text
    r = await klien.get(f"{FORM}/roll", headers=h_sales, params={"code": dunia["rolls"]["RX"]["roll_no"]})
    assert r.status_code == 409, r.text
    assert "Toko Lain" not in r.text and dunia["so"]["lain"]["number"] not in r.text, r.text
    r = await klien.get(f"{FORM}/roll", headers=h_sales, params={"code": "ZZ-0000"})
    assert r.status_code == 404, r.text


# ═══ Yang salah ditolak SEBELUM ada yang tersimpan ══════════════════════════════════════════════════════════════════
async def test_G6C_isian_kurang_tidak_menyimpan_apa_pun(klien, h_sales, db, dunia):
    r1 = [baris(dunia, "R1", 100)]
    kurang = [
        (badan(dunia, []), "Centang"),
        (badan(dunia, r1, photos=[]), "Foto"),
        (badan(dunia, [baris(dunia, "R1", 100, alasan="")]), "alasan"),
        (badan(dunia, [baris(dunia, "R1", 100, alasan="tidak_ada")]), "alasan"),
        (badan(dunia, [baris(dunia, "R1", 100, alasan="lain")]), "catatan"),   # "Lain-lain (tulis di catatan)"
        (badan(dunia, [baris(dunia, "R1", 101)]), "100"),
        (badan(dunia, [baris(dunia, "R1", 0)]), dunia["rolls"]["R1"]["roll_no"]),
        (badan(dunia, [baris(dunia, "R1", 100), baris(dunia, "R1", 100)]), "dua kali"),
        (badan(dunia, [baris(dunia, "B1", 10)]), "pesanan ini"),
        (badan(dunia, r1, wish=""), "diminta toko"),
        (badan(dunia, r1, return_plan={"cara": ""}), "kembali"),
        (badan(dunia, r1, return_plan={"cara": "dikirim_toko", "date": hari(-30)}), "Tanggal"),
        (badan(dunia, r1, photos=[{**FOTO, "data": base64.b64encode(b"bukan gambar").decode()}]), "Foto"),
        (badan(dunia, r1, photos=[{**FOTO, "data": "!!!"}]), "Foto"),
    ]
    for isi, kata in kurang:
        r = await klien.post(FORM, headers=h_sales, json=isi)
        assert r.status_code == 400, (kata, r.status_code, r.text)
        assert kata.lower() in pesan(r).lower(), (kata, r.text)
    assert await db.sales_returns.count_documents({"order_id": dunia["so"]["A"]["id"]}) == 0


async def test_G6C_dijemput_butuh_alamat_lengkap(klien, h_sales, db, dunia):
    cid = dunia["sari"]["id"]
    await db.customers.update_one({"id": cid}, {"$push": {"addresses": {"$each": [
        {"id": "addr_kurang", "label": "Kios", "address": "", "city": "Cimahi"},
        {"id": "addr_arsip", "label": "Lama", "address": "Jl. Lama 1", "city": "Cimahi", "archived_at": "2026-01-01"},
        {"id": "addr_gudang", "label": "Gudang toko", "address": "Jl. Gudang 9", "city": "Cimahi",
         "recipient_name": "Pak Asep", "phone": "6281300000000"}]}}})
    for aid in ("addr_kurang", "addr_arsip"):
        r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [baris(dunia, "R1", 100)],
                             return_plan={"cara": "dijemput", "address_id": aid}))
        assert r.status_code == 409 and r.json()["detail"]["code"].startswith("ALAMAT_"), r.text
    assert await db.sales_returns.count_documents({"order_id": dunia["so"]["A"]["id"]}) == 0


# ═══ Satu permintaan = satu retur yang sudah diajukan ═══════════════════════════════════════════════════════════════
async def test_G6C_sekali_kirim_langsung_diajukan(klien, h_sales, db, dunia):
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    isi = badan(dunia, [baris(dunia, "R1", 100, scan_method="qr"),
                        baris(dunia, "R2", 30, alasan="salah_pesan", label_missing=True)],
                return_plan={"cara": "dijemput", "address_id": "addr_gudang", "date": hari(2)}, notes="Warna beda jauh")
    h = {**h_sales, "Idempotency-Key": "g6c-retur-1"}
    r = await klien.post(FORM, headers=h, json=isi)
    assert r.status_code == 200, r.text
    ret = r.json()
    ulang = await klien.post(FORM, headers=h, json=isi)      # sinyal lemah: dikirim ulang dengan kunci yang sama
    assert ulang.status_code == 200 and ulang.json()["id"] == ret["id"]
    assert await db.sales_returns.count_documents({"order_id": dunia["so"]["A"]["id"]}) == 1
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    BAG["ret"] = ret["id"]
    assert (doc["status"], doc["flow"], doc["goods_stage"]) == ("pending_approval", "qc2", "at_customer")
    assert doc["submitted_at"] and doc["submitted_by"] == dunia["sales"]["name"]
    assert doc["created_by_id"] == dunia["sales"]["id"]
    # Barang: satu baris, dua roll; yang sebagian dicatat sudah dipotong dengan sisa yang ditulis sales.
    [it] = doc["items"]
    assert it["quantity_returned"] == 130 and it["roll_qtys"] == {r1["id"]: 100, r2["id"]: 30}
    d1, d2 = it["roll_details"][r1["id"]], it["roll_details"][r2["id"]]
    assert (d1["scan_method"], d1["cut_by_customer"], d1["est_length"], d1["label_missing"]) == ("qr", False, None, False)
    assert (d2["scan_method"], d2["cut_by_customer"], d2["est_length"], d2["shipped_qty"]) == ("pilih", True, 30, 80)
    assert d2["label_missing"] and d2["hangtag_missing"], d2
    # Alasan ditanya sekali per barang: kode + kalimatnya tersimpan, alasan dokumen diturunkan.
    assert (d1["reason_code"], d2["reason_code"]) == ("warna_beda", "salah_pesan")
    assert d1["reason"] == "Warna tidak sesuai"
    assert (doc["complaint_code"], doc["ongkir_bearer"]) == ("warna_beda", "kn")
    # Keinginan toko tersimpan sendiri; jenis retur diturunkan sistem.
    assert (doc["customer_wish"], doc["customer_wish_label"], doc["return_type"]) == (
        "ganti_barang", "Ganti barang", "penggantian")
    # Cara kembali tersimpan rapi untuk linimasa perjalanan.
    p = doc["return_plan"]
    assert (p["cara"], p["cara_label"], p["date"], p["address_id"]) == ("dijemput", "Dijemput", hari(2), "addr_gudang")
    assert (p["address"]["address"], p["address"]["recipient_name"]) == ("Jl. Gudang 9", "Pak Asep"), p
    # Foto sekali untuk seluruh retur dan bisa dibuka lagi.
    [att] = doc["attachments"]
    assert att["roll_id"] == "" and att["uploaded_by"] == dunia["sales"]["name"]
    f = await klien.get(f"/api/sales-returns/{ret['id']}/attachments/{att['id']}/download", headers=h_sales)
    assert f.status_code == 200 and f.content == PNG
    assert "data" not in att


async def test_G6C_roll_yang_sudah_diklaim(klien, h_sales, dunia):
    r = await klien.get(f"{FORM}/roll", headers=h_sales, params={"code": dunia["rolls"]["R1"]["roll_no"]})
    assert r.status_code == 409 and "sudah diklaim" in pesan(r), r.text
    j = (await klien.get(f"{FORM}/pesanan/{dunia['so']['A']['id']}", headers=h_sales)).json()
    assert [(x["roll_no"], x["remaining"]) for x in j["rolls"]] == [(dunia["rolls"]["R2"]["roll_no"], 50)]
    r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [baris(dunia, "R1", 100)]))
    assert r.status_code == 400, r.text


async def test_G6C_bawaan_diisi_sistem(klien, h_sales, db, dunia):
    r = await klien.post(FORM, headers=h_sales, json=badan(
        dunia, [baris(dunia, "B1", 10)], so="B", wish="nota_kredit", return_plan={"cara": "diantar_sales"}))
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert doc["return_type"] == "retur" and doc["return_plan"]["date"] == hari(0)
    assert doc["return_plan"]["address"] == {} and doc["items"][0]["roll_details"][dunia["rolls"]["B1"]["id"]][
        "label_missing"] is False      # memilih dari daftar bukan berarti labelnya hilang


async def test_G6C_putusan_dan_uang_jalan_terus(klien, h_sales, kepala_admin, dunia):
    """Retur dari form baru melewati putusan (roll tanpa label butuh tanda periksa) tanpa pertanyaan tambahan ke sales."""
    r = await klien.post(f"/api/sales-returns/{BAG['ret']}/approve", headers=kepala_admin, json={"notes": "uji"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "TANDA_BELUM_DIPERIKSA", r.text
    r = await klien.post(f"/api/sales-returns/{BAG['ret']}/approve", headers=kepala_admin,
                         json={"notes": "uji", "ack_flags": True, "ack_note": "sudah dicek lewat foto"})
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text


# ═══ Alur lama ══════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_G6C_katup_per_pt_alur_lama(klien, h_sales, db, dunia):
    """Pengaturan dimatikan untuk satu PT → form yang sama tetap jalan, returnya menempuh alur lama."""
    from services import config_resolver
    await config_resolver.set_value("returns.alur_dua_tahap", False, scope_type="entity", scope_id=KSC, reason="uji G6-C")
    try:
        r = await klien.post(FORM, headers=h_sales, json=badan(dunia, [baris(dunia, "B2", 4)], so="B", wish="nota_kredit"))
        assert r.status_code == 200, r.text
        doc = await db.sales_returns.find_one({"id": r.json()["id"]}, {"_id": 0})
        assert "flow" not in doc and doc["status"] == "pending_approval" and doc["return_type"] == "retur"
        det = doc["items"][0]["roll_details"][dunia["rolls"]["B2"]["id"]]
        assert det["cut_by_customer"] and "scan_method" not in det and det["reason"] == "Warna tidak sesuai"
    finally:
        await config_resolver.set_value("returns.alur_dua_tahap", True, scope_type="entity", scope_id=KSC, reason="uji G6-C")


async def test_G6C_retur_lama_tetap_bisa_diselesaikan(klien, kepala_admin, db, dunia):
    """Retur tanpa penanda alur (dibuat sebelum rilis) tidak berpindah alur dan masih menerima langkah lamanya."""
    from core_utils import now_iso
    rx = dunia["rolls"]["RX"]
    await db.sales_returns.insert_one({
        "id": "sr_g6c_lama", "number": "RJ/G6C/LAMA", "entity_id": KSC, "status": "pending_approval", "return_type": "retur",
        "order_id": dunia["so"]["lain"]["id"], "order_number": dunia["so"]["lain"]["number"],
        "customer_id": dunia["lain"]["id"], "customer_name": "Toko Lain", "attachments": [], "created_at": now_iso(),
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 50, "unit": "yard",
                   "condition": "ok", "reason": "salah warna", "roll_ids": [rx["id"]], "roll_qtys": {rx["id"]: 50}}]})
    r = await klien.post("/api/sales-returns/sr_g6c_lama/approve", headers=kepala_admin, json={"notes": "uji"})
    assert r.status_code == 200 and r.json()["status"] == "approved" and not r.json().get("flow"), r.text
    r = await klien.put("/api/sales-returns/sr_g6c_lama/return-shipment", headers=kepala_admin,
                        json={"method": "customer_dropoff", "shipped": True})
    assert r.status_code == 200, r.text                       # langkah khusus alur lama
    r = await klien.post("/api/sales-returns/sr_g6c_lama/journey/scan", headers=kepala_admin,
                         json={"stage": "received", "codes": [rx["roll_no"]], "warehouse_id": dunia["gdj"]})
    assert r.status_code == 200, r.text
    r = await klien.post("/api/sales-returns/sr_g6c_lama/inspect/start", headers=kepala_admin, json={})
    assert r.status_code == 410 and "SPK Inspeksi" in r.json()["detail"], r.text   # PP-02: diperiksa lewat SPK yang lahir saat disetujui
    spk = await spk_retur("sr_g6c_lama")
    await tugaskan(klien, kepala_admin, spk["id"])
    r = await isi_baris(klien, kepala_admin, spk["id"], rx["id"], grade="A")
    assert r.status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": "sr_g6c_lama"}))["status"] == "inspecting"
