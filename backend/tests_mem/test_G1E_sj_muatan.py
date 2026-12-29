"""G1-E — Surat Jalan per muatan (paket SJ-1 + SJ-2). Rencana `docs/superpowers/plans/2026-11-29-g1-e-sj-muatan.md`.

Sumber: `docs/audit/permintaan-pemilik-2026-11-29/16_dokumen_pengiriman_sj_packing.md` §4/§6.1; keputusan pemilik §O13
(T1 satu SJ = SO × truk, T2 dua gudang = dua SJ, T3 nomor mandiri + "Pengiriman ke-n · SO", T4 packing list = lampiran,
T8 Rekap Pengiriman, T11 cetakan HTML lama dipensiunkan).

Alur dibangun nyata: pesanan + tugas + roll disisipkan sebagai FIXTURE; "ambil" = entri pindai `pick` di tugas (fixture,
setara `scan-pick`); "kirim satu muatan" = ALUR Buat pengiriman dan Berangkat, lalu dilepas dari pengirimannya: surat jalan versi lama (roll pindah lewat
`ship_order_rolls` asli, nomor SJ dari penomoran yang bisa diatur).

Hitung tangan pesanan utama (SO-A, satu gudang, Soreang):
  Satin 300 yard (roll A1, A2, A3 @100) · Katun 300 yard (roll K1 @100, K2 @100 berat 21,5 kg, K3 @100).
  Muatan 1 = A1 + A2 + K1 → 3 roll · 300 yard  (Pengiriman ke-1)
  Muatan 2 = A3 + K2      → 2 roll · 200 yard  (Pengiriman ke-2)
  K3 tetap di gudang (teralokasi, belum dikirim) → Rekap: dipesan 600 · terkirim 500 · belum dikirim 100.

    python -m pytest backend/tests_mem/test_G1E_sj_muatan.py -n 0 -q
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Sequence, Tuple

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
WH1, WH2 = "wh_g1e_soreang", "wh_g1e_ranca"
SATIN, KATUN = "prd_g1e_satin", "prd_g1e_katun"
PRODUK = {SATIN: ("Kain Satin", "SAT-01", "Merah"), KATUN: ("Kain Katun", "KAT-01", "Biru")}


# ── pembantu fixture ────────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan(db, kode: str, baris: Sequence[Tuple[str, str, float, List[Dict[str, Any]]]]) -> Dict[str, Any]:
    """Fixture: SO + satu tugas keluar per (produk, gudang) + roll `committed` teralokasi untuk SO.
    `baris` = [(produk, gudang, jumlah_pesan, [roll{no, panjang, …}])]."""
    so_id = f"so_g1e_{kode}"
    items, roll_ids = [], {}
    for i, (pid, wid, qty, rolls) in enumerate(baris):
        nama, sku, _ = PRODUK[pid]
        items.append({"product_id": pid, "product_name": nama, "sku": sku, "quantity": qty, "unit": "yard",
                      "base_quantity": qty, "base_unit": "yard", "price": 25_000})
        await db.wms_tasks.insert_one({
            "id": f"wt_g1e_{kode}_{i}", "flow_type": "outbound", "source_type": "sales_order", "status": "picking",
            "quantity": qty, "picked_qty": 0.0, "shipped_qty": 0.0, "order_id": so_id,
            "order_number": f"KSC/SO-G1E-{kode}", "product_id": pid, "product_name": nama, "sku": sku,
            "warehouse_id": wid, "warehouse_name": "Gudang Soreang" if wid == WH1 else "Gudang Rancamalang",
            "entity_id": KSC, "unit": "yard", "scan_log": [], "created_at": now_iso()})
        for r in rolls:
            rid = f"roll_g1e_{kode}_{r['no']}"
            roll_ids[r["no"]] = rid
            await db.inventory_rolls.insert_one({
                "id": rid, "roll_no": f"RL-{kode}-{r['no']}", "product_id": pid, "warehouse_id": wid,
                "owner_entity_id": KSC, "status": "committed", "length": r["panjang"],
                "length_remaining": r["panjang"], "unit": "yard", "lot": r.get("lot", "LOT-7"),
                **({"grade": r["grade"]} if r.get("grade") else {}),
                **({"weight_kg": r["kg"]} if r.get("kg") else {}),
                "reserved_ref": {"type": "sales_order", "id": so_id}, "unit_cost": 14_000,
                "created_at": now_iso()})
    await db.sales_orders.insert_one({
        "id": so_id, "number": f"KSC/SO-G1E-{kode}", "entity_id": KSC, "customer_id": "cus_g1e",
        "customer_name": "Toko Kain Sejahtera", "status": "confirmed", "items": items, "sales_name": "Sari",
        "shipping_address": {"recipient_name": "Bu Ani", "address": "Jl. Cibaduyut 12", "city": "Bandung",
                             "phone": "0812-1111-2222"}, "created_at": now_iso()})
    return {"id": so_id, "number": f"KSC/SO-G1E-{kode}", "rolls": roll_ids}


async def _ambil(db, so: Dict[str, Any], nos: Sequence[str]) -> None:
    """Fixture: pindai ambil (setara `scan-pick`) untuk roll bernomor `nos`."""
    for no in nos:
        rid = so["rolls"][no]
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        t = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": roll["product_id"],
                                         "warehouse_id": roll["warehouse_id"]}, {"_id": 0})
        await db.wms_tasks.update_one({"id": t["id"]}, {
            "$inc": {"picked_qty": float(roll["length_remaining"])},
            "$push": {"scan_log": {"id": f"scan_{rid}", "scan_type": "pick", "roll_id": rid, "lot": roll.get("lot"),
                                   "actual_qty": float(roll["length_remaining"]), "timestamp": now_iso()}}})
        await db.inventory_rolls.update_one({"id": rid}, {"$set": {"status": "picked"}})


async def _kirim_muatan(klien, h, so: Dict[str, Any], gudang: str = WH1) -> Dict[str, Any]:
    from tests_mem.pembantu_kirim import surat_lama
    return await surat_lama(klien, {"h_log": h, "wid": gudang}, so["id"], wid=gudang, izin=True)


@pytest.fixture(scope="module")
async def siap(db, klien, kepala_admin):
    for pid, (nama, sku, warna) in PRODUK.items():
        await db.products.insert_one({"id": pid, "name": nama, "sku": sku, "color": warna, "base_unit": "yard",
                                      "price": 25_000, "is_active": True})
    for wid, nama in ((WH1, "Gudang Soreang"), (WH2, "Gudang Rancamalang")):
        await db.warehouses.insert_one({"id": wid, "name": nama, "entity_id": KSC, "is_active": True})
    await db.customers.insert_one({"id": "cus_g1e", "name": "Toko Kain Sejahtera", "entity_id": KSC, "status": "active", "addresses": [
        {"id": "adr_g1e", "label": "Toko", "recipient_name": "Bu Ani", "phone": "6281211112222", "address": "Jl. Cibaduyut 12", "city": "Bandung", "is_primary": True}]})
    so = await _pesanan(db, "A", [
        (SATIN, WH1, 300.0, [{"no": "A1", "panjang": 100.0, "grade": "A"}, {"no": "A2", "panjang": 100.0, "grade": "A"},
                             {"no": "A3", "panjang": 100.0, "grade": "B"}]),
        (KATUN, WH1, 300.0, [{"no": "K1", "panjang": 100.0}, {"no": "K2", "panjang": 100.0, "kg": 21.5},
                             {"no": "K3", "panjang": 100.0}])])
    await _ambil(db, so, ["A1", "A2", "K1"])
    m1 = await _kirim_muatan(klien, kepala_admin, so)
    await _ambil(db, so, ["A3", "K2"])
    m2 = await _kirim_muatan(klien, kepala_admin, so)
    return {"so": so, "m1": m1, "m2": m2}


def _rolls_of(load: Dict[str, Any]) -> set:
    return {r for s in load["shipments"] for r in [x["roll_id"] for x in s.get("rolls") or []]}


# ── Tugas 1 — modul muatan + pintu baca ─────────────────────────────────────────────────────────────────────────────
async def test_G1E_U1_dua_muatan_roll_tidak_bertumpang(siap, db):
    from services import shipment_load_service as sls
    m1, m2, so = siap["m1"], siap["m2"], siap["so"]
    assert m1["shipment_no"] != m2["shipment_no"] and m1["lines"] == 2 and m2["lines"] == 2
    r1, r2 = _rolls_of(m1), _rolls_of(m2)
    assert r1 == {so["rolls"][n] for n in ("A1", "A2", "K1")} and r2 == {so["rolls"][n] for n in ("A3", "K2")}
    assert not (r1 & r2)
    loads = await sls.loads_for_order(so["id"])
    assert [ld["shipment_no"] for ld in loads] == [m1["shipment_no"], m2["shipment_no"]]
    assert [ld["seq"] for ld in loads] == [1, 2]
    a, b = loads
    assert a["qty_rolls"] == 3 and a["qty"] == 300 and a["unit"] == "yard" and a["lines"] == 2
    assert b["qty_rolls"] == 2 and b["qty"] == 200 and b["qty_text"] == "200 yard"
    # kepala = dokumen pertama bernomor itu (urut terbit) dan `id` baris = kepala
    assert a["id"] == a["head_id"] == m1["shipments"][0]["id"]
    assert set(a["shipment_ids"]) == {s["id"] for s in m1["shipments"]}
    assert {p["product_name"] for p in a["products"]} == {"Kain Satin", "Kain Katun"}
    assert a["product_name"] == "Kain Satin + 1 barang lain"
    sib = await sls.siblings(m2["shipments"][1])
    assert [s["id"] for s in sib] == [s["id"] for s in m2["shipments"]]
    assert await sls.seq_of(m2["shipments"][1]) == 2


async def test_G1E_U2_pintu_muatan_tanpa_biaya_dan_berizin(siap, klien, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                                          peran_manajer_kosong):
    so = siap["so"]
    r = await klien.get("/api/shipments/loads", headers=kepala_admin, params={"order_id": so["id"]})
    assert r.status_code == 200, r.text
    rows = r.json()
    assert [x["seq"] for x in rows] == [1, 2] and rows[0]["shipment_no"] == siap["m1"]["shipment_no"]
    teks = json.dumps(rows)
    assert "unit_cost" not in teks and "extended_cost" not in teks and "14000" not in teks
    tanpa = await akun(await peran_tanpa_acuan({"wms": ["view"]}))
    assert (await klien.get("/api/shipments/loads", headers=await sesi(tanpa),
                            params={"order_id": so["id"]})).status_code == 200
    kosong = await akun(await peran_manajer_kosong())
    assert (await klien.get("/api/shipments/loads", headers=await sesi(kosong),
                            params={"order_id": so["id"]})).status_code == 403


# ── Tugas 2 — cetakan Surat Jalan per muatan + lampiran ─────────────────────────────────────────────────────────────
_ADA_RUPIAH = re.compile(r"Rp\s?\d")


def _isi(html: str) -> str:
    """Isi dokumen tanpa CSS templat (komentarnya menyebut "Rp") dan tanpa gambar data-URI (QR base64 bisa memuat
    huruf "Rp" kebetulan)."""
    return re.sub(r'src="data:[^"]*"', 'src=""', html.split("</style>", 1)[1])


def _meta(ctx: Dict[str, Any]) -> Dict[str, str]:
    return {m["label"]: m["value"] for m in ctx["meta"]}


async def test_G1E_U3_cetak_sj_per_muatan(siap, db, klien, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                         peran_manajer_kosong):
    from services import pdf_resolvers as pr
    so, m2 = siap["so"], siap["m2"]
    # dokumen anggota mana pun (di sini baris ke-2) menghasilkan cetakan muatan yang sama
    ctx = await pr.resolve_shipment(m2["shipments"][1], db)
    assert ctx["title"] == "Surat Jalan" and ctx["number"] == m2["shipment_no"]
    meta = _meta(ctx)
    assert meta["Pengiriman"] == f"Pengiriman ke-2 · {so['number']}"
    assert meta["Gudang Asal"] == "Gudang Soreang" and meta["Kendaraan / Pengangkut"] == "-"
    assert meta["Lampiran"] == "1 lembar daftar kemasan · 2 roll"
    assert [(i["nama"], i["warna"], i["rolls"], i["jumlah"]) for i in ctx["items"]] == [
        ("Kain Satin", "Merah", "1", "100 yard"), ("Kain Katun", "Biru", "1", "100 yard")]
    assert {t["label"]: t["value"] for t in ctx["totals"]} == {"Total Roll": "2", "Total Kuantitas": "200 yard"}
    (lamp,) = ctx["appendix"]
    assert lamp["title"] == f"Lampiran 1/1 · Daftar Kemasan {m2['shipment_no']}"
    assert [r["roll"] for r in lamp["items"]] == ["RL-A-A3", "RL-A-K2"]
    assert ctx["status"] is None and ctx["party_to"]["name"] == "Bu Ani"
    assert [s["label"] for s in ctx["signatures"]] == ["Dikirim Oleh", "Pengemudi / Ekspedisi", "Diterima Oleh"]
    assert ctx["signatures"][0]["name"] == "Budi Santoso", "yang memberangkatkannya"
    # lewat pintu cetak: HTML tanpa harga, roll muatan lain tidak ikut
    head = m2["shipments"][0]["id"]
    r = await klien.get(f"/api/pdf/render/shipment/{head}", headers=kepala_admin, params={"format": "html"})
    assert r.status_code == 200, r.text[:300]
    html = _isi(r.text)
    assert not _ADA_RUPIAH.search(html) and "14.000" not in html and "25.000" not in html
    assert "Lampiran 1/1" in html and "RL-A-A3" in html and "RL-A-K2" in html
    assert "RL-A-A1" not in html and "RL-A-K1" not in html and "Pengiriman ke-2" in html
    # wewenang cetak = izin `document.print` + izin lihat modul dokumen (07-G3, G1-C `assert_may_print`)
    cetak_saja = await akun(await peran_tanpa_acuan({"document": ["print"]}))
    assert (await klien.get(f"/api/pdf/render/shipment/{head}", headers=await sesi(cetak_saja),
                            params={"format": "html"})).status_code == 403
    tanpa = await akun(await peran_tanpa_acuan({"document": ["print"], "wms": ["view"]}))
    assert (await klien.get(f"/api/pdf/render/shipment/{head}", headers=await sesi(tanpa),
                            params={"format": "html"})).status_code == 200
    kosong = await akun(await peran_manajer_kosong())
    assert (await klien.get(f"/api/pdf/render/shipment/{head}", headers=await sesi(kosong),
                            params={"format": "html"})).status_code == 403


async def test_G1E_U4_lampiran_berlembar_dan_kolom_bersyarat(siap, db, klien, kepala_admin):
    from services import pdf_resolvers as pr
    from services.field_visibility import redact
    # 45 roll tanpa grade, satu roll berberat → 2 lembar (30 + 15), kolom Grade tidak ada, kolom Berat ada
    so = await _pesanan(db, "B", [(KATUN, WH1, 4500.0, [{"no": f"R{i:02d}", "panjang": 100.0,
                                                         **({"kg": 19.25} if i == 7 else {})} for i in range(1, 46)])])
    await _ambil(db, so, [f"R{i:02d}" for i in range(1, 46)])
    m = await _kirim_muatan(klien, kepala_admin, so)
    ctx = await pr.resolve_shipment(m["shipments"][0], db)
    a, b = ctx["appendix"]
    assert a["title"].startswith("Lampiran 1/2 ·") and b["title"].startswith("Lampiran 2/2 ·")
    assert len(a["items"]) == 30 and len(b["items"]) == 15
    assert a["subtitle"].startswith("Roll 1–30 dari 45") and b["subtitle"].startswith("Roll 31–45 dari 45")
    keys = [c["key"] for c in a["columns"]]
    assert "grade" not in keys and "kg" in keys
    assert a["items"][6]["kg"] == "19,25" and a["items"][0]["kg"] == "-"
    assert _meta(ctx)["Lampiran"] == "2 lembar daftar kemasan · 45 roll"
    # muatan 1 SO-A: grade ada (A1/A2), berat tidak (roll berberat K2 ada di muatan 2)
    c1 = await pr.resolve_shipment(siap["m1"]["shipments"][0], db)
    k1 = [c["key"] for c in c1["appendix"][0]["columns"]]
    assert "grade" in k1 and "kg" not in k1
    assert [r["grade"] for r in c1["appendix"][0]["items"]] == ["A", "A", "-"]
    # peran tanpa hak lihat grade: nilai grade disamarkan, lot tetap
    red = redact(c1, {"grade"}, placeholder="—")
    assert {r["grade"] for r in red["appendix"][0]["items"]} == {"—"}
    assert red["appendix"][0]["items"][0]["lot"] == "LOT-7"


async def test_G1E_U5_tanda_tangan_sj1_tidak_gugur_oleh_sj2(siap, db, klien, kepala_admin):
    from services import pdf_service
    so = await _pesanan(db, "C", [(SATIN, WH1, 200.0, [{"no": "C1", "panjang": 100.0}, {"no": "C2", "panjang": 100.0}])])
    await _ambil(db, so, ["C1"])
    m1 = await _kirim_muatan(klien, kepala_admin, so)
    head1 = m1["shipments"][0]["id"]
    sebelum = (await pdf_service.build_document("shipment", head1, KSC))["content_hash"]
    await _ambil(db, so, ["C2"])
    m2 = await _kirim_muatan(klien, kepala_admin, so)
    sesudah = (await pdf_service.build_document("shipment", head1, KSC))["content_hash"]
    assert sebelum == sesudah          # dulu SJ per SO: hash berubah begitu muatan ke-2 dipindai/dikirim
    sj2 = await pdf_service.build_document("shipment", m2["shipments"][0]["id"], KSC)
    assert sj2["content_hash"] != sesudah and sj2["doc"]["number"] == m2["shipment_no"]


async def test_G1E_U11_pusat_dokumen_satu_baris_per_nomor(siap, klien, kepala_admin):
    r = await klien.get("/api/pdf/documents/shipment", headers=kepala_admin, params={"limit": 150})
    assert r.status_code == 200, r.text
    docs = r.json()["documents"]
    nos = [d["number"] for d in docs]
    assert len(nos) == len(set(nos))
    a = next(d for d in docs if d["number"] == siap["m1"]["shipment_no"])
    assert a["source_id"] == siap["m1"]["shipments"][0]["id"] and a["party"] == "Toko Kain Sejahtera"
    assert a["amount"] == 0 and a["esignable"] is True and a["trace_type"] == "shipment"


# ── Tugas 3 — Rekap Pengiriman per SO ───────────────────────────────────────────────────────────────────────────────
def _tot(ctx: Dict[str, Any]) -> Dict[str, str]:
    return {t["label"]: t["value"] for t in ctx["totals"]}


async def test_G1E_U6_rekap_cocok_dengan_sj(siap, db):
    from services import pdf_resolvers as pr
    so, m1, m2 = siap["so"], siap["m1"], siap["m2"]
    doc = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    ctx = await pr.resolve_delivery_note(doc, db)
    assert ctx["title"] == "Rekap Pengiriman" and ctx["number"] == so["number"] and ctx["signatures"] == []
    assert [(i["sj"], i["ke"], i["rolls"], i["jumlah"], i["status"]) for i in ctx["items"]] == [
        (m1["shipment_no"], "ke-1", "3", "300 yard", "Belum diangkut"),
        (m2["shipment_no"], "ke-2", "2", "200 yard", "Belum diangkut")]
    # hitung tangan (docstring): dipesan 600 · terkirim 300 + 200 = 500 (= Σ SJ) · belum dikirim 100
    assert _tot(ctx) == {"Surat Jalan": "2", "Roll terkirim": "5", "Dipesan": "600 yard", "Terkirim": "500 yard",
                         "Diterima pelanggan": "0 yard", "Belum dikirim": "100 yard"}
    per, roll = ctx["extra_tables"]
    assert [(p["nama"], p["dipesan"], p["terkirim"], p["sisa"]) for p in per["items"]] == [
        ("Kain Satin", "300 yard", "300 yard", "0 yard"), ("Kain Katun", "300 yard", "200 yard", "100 yard")]
    st = {r["roll"]: (r["status"], r["sj"]) for r in roll["items"]}
    assert st["RL-A-A1"] == ("Belum diangkut", m1["shipment_no"]) and st["RL-A-K2"][1] == m2["shipment_no"]
    assert st["RL-A-K3"] == ("Di gudang · belum diambil", "-") and len(st) == 6
    # Σ cetakan SJ = rekap terkirim
    sj = [await pr.resolve_shipment(m["shipments"][0], db) for m in (m1, m2)]
    assert sum(int(_tot(c)["Total Roll"]) for c in sj) == int(_tot(ctx)["Roll terkirim"]) == 5
    # muatan 1 diterima pelanggan (POD) → rekap ikut
    ids = [s["id"] for s in m1["shipments"]]
    await db.shipments.update_many({"id": {"$in": ids}}, {"$set": {"logistics_status": "delivered"}})   # fixture POD
    try:
        ctx = await pr.resolve_delivery_note(doc, db)
        assert _tot(ctx)["Diterima pelanggan"] == "300 yard" and ctx["items"][0]["status"] == "Diterima"
        assert {r["roll"]: r["status"] for r in ctx["extra_tables"][1]["items"]}["RL-A-A1"] == "Diterima"
    finally:
        await db.shipments.update_many({"id": {"$in": ids}}, {"$unset": {"logistics_status": ""}})


async def test_G1E_U7_cetakan_tingkat_so_bukan_sj(siap, klien, kepala_admin):
    types = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=kepala_admin)).json()}
    assert types["shipment"]["label"] == "Surat Jalan" and types["shipment"]["esignable"] is True
    assert types["delivery_note"]["label"] == "Rekap Pengiriman" and types["delivery_note"]["esignable"] is False
    assert "packing_list" not in types
    so = siap["so"]
    r = await klien.get(f"/api/pdf/render/delivery_note/{so['id']}", headers=kepala_admin, params={"format": "html"})
    assert r.status_code == 200 and "Rekap Pengiriman" in r.text and "Status per roll" in r.text
    assert not _ADA_RUPIAH.search(_isi(r.text))
    assert (await klien.get(f"/api/pdf/render/packing_list/{so['id']}", headers=kepala_admin)).status_code == 404


# ── Tugas 4 — muatan sebagai satuan: satu nomor SJ satu truk, manifest resmi, Perjalanan Pesanan ───────────────────
async def _buat_lg(klien, h, ids, **lain) -> Dict[str, Any]:
    """FIXTURE: pengiriman yang tidak lahir dari Buat pengiriman (data dari versi sebelumnya). Pintunya sudah ditutup (ALUR-KIRIM)."""
    from services import logistics_service as lg
    return await lg.create_delivery({"shipment_ids": ids, "mode": "expedition", "courier_name": "JNE Cargo", "tracking_no": "RESI-77", **lain}, {"id": "u_g1e", "name": "Eko Gudang"}, KSC)


async def test_G1E_U14_meja_gudang_satu_baris_per_nomor(siap, klien, kepala_admin):
    """G13 Meja Gudang — TIDAK BERLAKU (bukti): antrean "SJ belum diangkut" sudah satu baris per nomor SJ sejak
    Trial 22 Okt (A2) — `work_desk_service.warehouse_admin_desk`."""
    r = await klien.get("/api/warehouse-admin/desk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    q = next(x for x in r.json()["queues"] if x["id"] == "sj_belum_diangkut")
    nos = [row["number"] for row in q["rows"]]
    assert len(nos) == len(set(nos)) and nos.count(siap["m1"]["shipment_no"]) == 1
    row = next(x for x in q["rows"] if x["number"] == siap["m1"]["shipment_no"])
    assert row["ref_id"] == siap["m1"]["shipments"][0]["id"] and row["value"] == 3      # ALUR-KIRIM: antreannya "Barang siap dimuat", jumlahnya roll


async def test_G1E_U15_perjalanan_pesanan_satu_baris_per_nomor(siap, klien, kepala_admin):
    so, m1, m2 = siap["so"], siap["m1"], siap["m2"]
    j = (await klien.get(f"/api/sales-orders/{so['id']}/journey", headers=kepala_admin)).json()
    assert [(s["shipment_no"], s["seq"], s["qty_rolls"], s["qty"]) for s in j["shipments"]] == [
        (m1["shipment_no"], 1, 3, 300), (m2["shipment_no"], 2, 2, 200)]
    assert j["shipments"][0]["product_name"] == "Kain Satin + 1 barang lain"
    langkah = next(s for s in j["steps"] if s["key"] == "dikirim")
    assert langkah["detail"] == f"{m1['shipment_no']} · {m2['shipment_no']}. Terkirim 5 roll, sisa 100 yard"   # C6 menambah jumlahnya; dulu "SJ-a · SJ-a · SJ-b"


async def test_G1E_U8_dua_gudang_dua_sj_satu_truk(siap, db, klien, kepala_admin):
    so = await _pesanan(db, "D", [(SATIN, WH1, 100.0, [{"no": "D1", "panjang": 100.0}]),
                                  (KATUN, WH2, 100.0, [{"no": "D2", "panjang": 100.0}])])
    await _ambil(db, so, ["D1", "D2"])
    a, b = await _kirim_muatan(klien, kepala_admin, so, WH1), await _kirim_muatan(klien, kepala_admin, so, WH2)
    assert a["shipment_no"] != b["shipment_no"]            # T2: gudang asal berbeda = dua SJ
    lg = await _buat_lg(klien, kepala_admin, [a["shipments"][0]["id"], b["shipments"][0]["id"]])
    m = (await klien.get(f"/api/logistics/deliveries/{lg['id']}/manifest", headers=kepala_admin)).json()
    assert m["totals"] == {"orders": 1, "shipments": 2, "rolls": 2}
    (o,) = m["orders"]
    assert [(s["shipment_no"], s["warehouse_name"]) for s in o["shipments"]] == [
        (a["shipment_no"], "Gudang Soreang"), (b["shipment_no"], "Gudang Rancamalang")]


async def test_G1E_U9_satu_nomor_satu_truk(siap, db, klien, kepala_admin):
    from services import pdf_resolvers as pr
    m2 = siap["m2"]
    rows = (await klien.get("/api/logistics/shipments/unassigned", headers=kepala_admin)).json()
    nos = [r["shipment_no"] for r in rows]
    assert len(nos) == len(set(nos))                      # satu baris per nomor SJ
    row = next(r for r in rows if r["shipment_no"] == m2["shipment_no"])
    assert row["id"] == m2["shipments"][0]["id"] and sorted(row["shipment_ids"]) == sorted(
        s["id"] for s in m2["shipments"]) and row["lines"] == 2 and row["qty"] == 200
    assert row["customer_name"] == "Toko Kain Sejahtera" and "rolls" not in row
    # memilih satu baris (kepala saja) → seluruh baris bernomor itu ikut naik truk yang sama
    lg = await _buat_lg(klien, kepala_admin, [m2["shipments"][0]["id"]])
    assert sorted(lg["shipment_ids"]) == sorted(s["id"] for s in m2["shipments"])
    assert lg["shipment_nos"] == [m2["shipment_no"]]
    assert await db.shipments.count_documents({"shipment_no": m2["shipment_no"], "logistics_id": lg["id"]}) == 2
    siap["lg"] = lg
    # SJ menyebut pengangkutnya
    ctx = await pr.resolve_shipment(m2["shipments"][1], db)
    assert _meta(ctx)["Kendaraan / Pengangkut"] == f"{lg['number']} · JNE Cargo · resi RESI-77"
    assert ctx["signatures"][1]["name"] == "JNE Cargo"
    # SJ lama yang terlanjur terbelah (satu baris sudah di pengiriman lain): sisanya tetap bisa diangkut sendiri
    await db.shipments.insert_many([   # fixture: data lama
        {"id": "shp_g1e_lama_1", "shipment_no": "KSC/SJ-LAMA-01", "entity_id": KSC, "order_id": siap["so"]["id"],
         "product_id": SATIN, "qty": 10.0, "unit": "yard", "status": "dispatched", "created_at": "2026-11-01T01:00:00",
         "logistics_id": "lgs_lama", "logistics_number": "LG-LAMA", "logistics_status": "in_transit"},
        {"id": "shp_g1e_lama_2", "shipment_no": "KSC/SJ-LAMA-01", "entity_id": KSC, "order_id": siap["so"]["id"],
         "product_id": KATUN, "qty": 10.0, "unit": "yard", "status": "dispatched", "created_at": "2026-11-01T01:00:01"}])
    sisa = await _buat_lg(klien, kepala_admin, ["shp_g1e_lama_2"])
    assert sisa["shipment_ids"] == ["shp_g1e_lama_2"]
    await db.shipments.delete_many({"id": {"$in": ["shp_g1e_lama_1", "shp_g1e_lama_2"]}})
    await db.logistics_deliveries.delete_one({"id": sisa["id"]})


async def test_G1E_U10_nomor_sj_unik_di_pengiriman(siap, db, klien, kepala_admin):
    lg = siap["lg"]
    d = (await klien.get(f"/api/logistics/deliveries/{lg['id']}", headers=kepala_admin)).json()
    assert d["shipment_nos"] == [siap["m2"]["shipment_no"]]
    # pengiriman lama yang menyimpan nomor berulang (satu per baris barang) tampil unik
    await db.logistics_deliveries.insert_one({   # fixture: data lama
        "id": "lgs_g1e_lama", "number": "KSC/LG-LAMA", "entity_id": KSC, "status": "prepared", "mode": "expedition",
        "shipment_ids": ["x1", "x2", "x3"], "shipment_nos": ["SJ-9", "SJ-9", "SJ-10"], "created_at": now_iso()})
    d = (await klien.get("/api/logistics/deliveries/lgs_g1e_lama", headers=kepala_admin)).json()
    assert d["shipment_nos"] == ["SJ-9", "SJ-10"]
    rows = (await klien.get("/api/logistics/deliveries", headers=kepala_admin, params={"q": "LG-LAMA"})).json()
    assert rows[0]["shipment_nos"] == ["SJ-9", "SJ-10"]
    await db.logistics_deliveries.delete_one({"id": "lgs_g1e_lama"})


async def test_G1E_U13_manifest_kendaraan_dokumen_resmi(siap, db, klien, kepala_admin):
    from services import pdf_resolvers as pr
    from services.doc_refs_service import pdf_type_of
    lg, m2 = siap["lg"], siap["m2"]
    doc = await db.logistics_deliveries.find_one({"id": lg["id"]}, {"_id": 0})
    ctx = await pr.resolve_delivery_manifest(doc, db)
    assert ctx["title"] == "Manifest Kendaraan" and ctx["number"] == lg["number"] and ctx["status"] is None
    assert [(i["sj"], i["pesanan"], i["rolls"], i["jumlah"]) for i in ctx["items"]] == [
        (m2["shipment_no"], siap["so"]["number"], "2", "200 yard")]
    assert _tot(ctx) == {"Pesanan": "1", "Surat Jalan": "1", "Total Roll": "2"}
    assert [s["label"] for s in ctx["signatures"]] == ["Petugas Gudang", "Sopir / Pengangkut"]
    assert ctx["extra_tables"][0]["items"][0]["roll"] == "RL-A-A3, RL-A-K2"
    r = await klien.get(f"/api/pdf/render/delivery_manifest/{lg['id']}", headers=kepala_admin,
                        params={"format": "html"})
    assert r.status_code == 200 and lg["number"] in r.text and not _ADA_RUPIAH.search(_isi(r.text))
    types = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=kepala_admin)).json()}
    assert types["delivery_manifest"]["label"] == "Manifest Kendaraan" and types["delivery_manifest"]["esignable"]
    assert pdf_type_of("shipment") == "shipment"          # kartu Jejak Dokumen SJ kini bisa dicetak


# ── Tugas 5 — pensiun tiga cetakan SJ HTML lama (T11) ───────────────────────────────────────────────────────────────
async def test_G1E_U12_jalur_sj_lama_dialihkan_ke_cetakan_baru(siap, db, klien, kepala_admin):
    so, m2 = siap["so"], siap["m2"]
    # 1) SJ HTML per dokumen barang (kop tertanam, tanggal cetak) → SJ per muatan nomor itu (kepala)
    r = await klien.get(f"/api/shipments/{m2['shipments'][1]['id']}/surat-jalan", headers=kepala_admin)
    assert r.status_code == 307, r.text[:200]
    assert r.headers["location"] == f"/api/pdf/render/shipment/{m2['shipments'][0]['id']}?format=html&download=false"
    assert (await klien.get("/api/shipments/shp_tidak_ada/surat-jalan", headers=kepala_admin)).status_code == 404
    # 2) SJ HTML per SO × gudang (qty pesanan + "Total keseluruhan order: Rp") → Rekap Pengiriman
    for params in ({}, {"warehouse_id": WH1}):
        r = await klien.get(f"/api/outbound/so/{so['id']}/surat-jalan", headers=kepala_admin, params=params)
        assert r.status_code == 307, r.text[:200]
        assert r.headers["location"] == f"/api/pdf/render/delivery_note/{so['id']}?format=html&download=false"
    # 3) mesin dokumen lama (berharga & bersubtotal) → 410 berpenjelasan; PP-02: untuk semua jenis dokumennya
    r = await klien.post("/api/documents/generate", headers=kepala_admin,
                         json={"document_type": "surat_jalan", "source_id": so["id"]})
    assert r.status_code == 410 and "Pusat Dokumen" in r.json()["detail"]
    for params in ({"document_type": "surat_jalan"}, {}, {"document_type": "invoice"}):
        assert (await klien.get(f"/api/documents/preview/{so['id']}", headers=kepala_admin,
                                params=params)).status_code == 410
    assert await db.generated_documents.count_documents({"document_type": "surat_jalan"}) == 0


# ── MEJA-PERAN (tinjauan 28 Des, temuan 5) — rincian "Surat jalan belum diangkut" di Meja Gudang ────────────────────
async def test_muatan_satu_surat_jalan_menyebut_barang_dan_tujuannya(siap, klien, kepala_admin, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    m1 = siap["m1"]
    for s in m1["shipments"]:   # baris mana pun dari nomor yang sama = muatan yang sama, utuh
        r = await klien.get("/api/shipments/loads", headers=kepala_admin, params={"shipment_id": s["id"]})
        assert r.status_code == 200, r.text
        (x,) = r.json()
        assert x["shipment_no"] == m1["shipment_no"] and {p["product_name"]: (p["qty"], p["rolls"]) for p in x["products"]} == {
            "Kain Satin": (200, 2), "Kain Katun": (100, 1)}
        assert x["customer_name"] == "Toko Kain Sejahtera" and "Jl. Cibaduyut 12" in x["shipping_address"]
        assert x["order_number"] == siap["so"]["number"]
        assert "unit_cost" not in json.dumps(x)
    assert (await klien.get("/api/shipments/loads", headers=kepala_admin, params={"shipment_id": "tidak_ada"})).status_code == 404
    lihat, kosong = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view"]}))), await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/shipments/loads", headers=lihat, params={"shipment_id": m1["shipments"][0]["id"]})).status_code == 200
    assert (await klien.get("/api/shipments/loads", headers=kosong, params={"shipment_id": m1["shipments"][0]["id"]})).status_code == 403
