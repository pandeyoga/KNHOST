"""RQC-FIX — gelombang perbaikan review akhir retur QC dua tahap (laporan `review-final-rqc.md`, brief
`perbaikan-rqc-brief.md`): I1 tolak sesudah uang diproses, I2 jalur lama "Buat SJ kirim balik" roll Diskon qc2, T4 penerimaan
stok gagal → pindai terima ulang, Minor 3 "Teruskan ke Supplier" lama ditolak untuk qc2, 6a HPP per roll disembunyikan dari
pengguna tanpa `costing.view`, 6b peta giliran qc2 tampil, 6c indeks meja retur qc2.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.2 (`approved → rejected` hanya sebelum
Finance), §5.3/§5.5(2) (roll Diskon yang dipegang KN dikembalikan lewat pindai `returned`), §5.5(5) (pendaratan nilai
transit saat roll tiba), §9 (S-10). Tiap uji membangun dunia segar `pembantu_rqc.dunia_rqc` (ent_ksc; SO lunas PPN 11 %,
harga neto 50.000/yd, potret HPP Surat Jalan 30.000/yd).

Hitung tangan:
  I1  B1 10 yd Store Credit (roll masih di pelanggan) → nota Dr 1-1320 300.000 (baris transit `open` 300.000); tolak → 409
      tanpa tulisan; Pembalikan → transit `reversed`, Δ1-1320 = 0; sesudah itu tolak sah (status `rejected`).
  T4  B1 10 yd Store Credit saat dibawa sales → transit `open` 300.000; pindai diterima di GDJ dengan penerimaan stok gagal →
      tanpa roll karantina, transit tetap `open`; pindai terima ulang di GDJ → roll karantina bernilai 30.000/yd, jurnal
      pendaratan Dr 1-1300 300.000 / Cr 1-1320 300.000, baris `landed`.
"""
from typing import Any, Dict

import pytest

from pembantu import jurnal_dari, saldo_akun
from pembantu_rqc import (KSC, akun_jurnal, ambil, balik, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai,
                          proses_uang, setujui, transit_terbuka, uid, vdi)
from core_utils import now_iso

TRANSIT, PERSEDIAAN = "1-1320", "1-1300"
UANG_DIPROSES = "UANG_RETUR_SUDAH_DIPROSES"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module", autouse=True)
async def _qc2(aplikasi):
    await nyalakan_qc2(KSC)


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def tolak(klien, h, rid: str):
    return await klien.post(f"/api/sales-returns/{rid}/reject", headers=h, json={"notes": "bukan cacat pabrik"})


def kode_galat(r) -> str:
    d = r.json().get("detail")
    return d.get("code", "") if isinstance(d, dict) else ""


# ═══ I1 — retur qc2 yang uangnya sudah diproses sebagian tidak bisa ditolak begitu saja ══════════════════════════════
async def test_RQCFIX_I1_tolak_sesudah_uang_diproses_qc2(klien, sesi, kepala_admin, db):
    d = await dunia_rqc(db)
    b1, b2 = d["rolls"]["B1"], d["rolls"]["B2"]
    [ret] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "B1"}, {"kode": "B2"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    awal_transit = round(await saldo_akun(TRANSIT, KSC), 2)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})   # sebagian: B2 "Belum diputus"
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    sebelum = await retur(db, rid)
    assert round(await saldo_akun(TRANSIT, KSC), 2) - awal_transit == 300_000

    r = await tolak(klien, kepala_admin, rid)
    assert r.status_code == 409 and kode_galat(r) == UANG_DIPROSES, r.text
    assert "Batal / Pembalikan" in r.json()["detail"]["message"], r.text
    sesudah = await retur(db, rid)
    assert sesudah["status"] == "approved" and "saga_lock" not in sesudah, sesudah["status"]
    assert len(sesudah["status_history"]) == len(sebelum["status_history"])   # tanpa tulisan
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert tv["status"] == "open", tv

    # jalan keluar yang ditunjuk pesan: Pembalikan dulu (uang & transit dibalik), lalu tolak sah
    r = await balik(klien, kepala_admin, rid)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    assert not (await retur(db, rid)).get("roll_outcomes")
    r = await tolak(klien, kepala_admin, rid)
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    assert round(await saldo_akun(TRANSIT, KSC), 2) == awal_transit
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    assert await vdi().inv_rqc_02(db) == []


async def test_RQCFIX_I1_tolak_retur_lama_sebagian_dan_penyelesaian_terhenti(klien, kepala_admin, db):
    """Alur lama punya celah yang sama (`inspected` + penyelesaian per roll sebagian + Tolak) → 409 juga. Penyelesaian yang
    terhenti di tengah (`posting`) juga mengunci Tolak."""
    from services import return_service as rs
    d = await dunia_rqc(db)
    b1, b2, so = d["rolls"]["B1"], d["rolls"]["B2"], d["so"]["B"]
    sr = uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/RQCFIX/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
        "order_number": so["number"], "customer_id": d["sari"]["id"], "customer_name": "Toko Sari",
        "attachments": [{"id": "att_fix", "name": "foto.jpg"}], "created_at": now_iso(), "status_history": [],
        "roll_locations": {x["id"]: {"stage": "received", "warehouse_id": d["gdj"]} for x in (b1, b2)},
        "items": [{"product_id": d["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 20, "unit": "yard",
                   "condition": "ok", "reason": "salah warna", "roll_ids": [b1["id"], b2["id"]],
                   "roll_qtys": {b1["id"]: 10, b2["id"]: 10}, "inspection": {"grade": "A", "roll_results": {
                       x["id"]: {"grade": "A", "actual_qty": 10, "condition": "ok"} for x in (b1, b2)}}}]})
    r = await proses_uang(klien, kepala_admin, sr, {b1["id"]: "store_credit"})
    assert r.status_code == 200 and r.json()["status"] == "inspected", r.text
    r = await tolak(klien, kepala_admin, sr)
    assert r.status_code == 409 and kode_galat(r) == UANG_DIPROSES, r.text
    assert (await retur(db, sr))["status"] == "inspected"
    # penyelesaian terhenti (`posting`) — pesan "Lengkapi" dulu
    with pytest.raises(Exception) as e:
        rs.assert_belum_ada_uang({"number": "RJ-X", "settlements": [{"id": "rst", "status": "posting"}]})
    assert e.value.detail["code"] == UANG_DIPROSES and "Lengkapi" in e.value.detail["message"], e.value.detail
    rs.assert_belum_ada_uang({"number": "RJ-Y", "settlements": [{"id": "rst", "status": "failed"}]})   # tanpa uang: lolos


async def test_RQCFIX_I1_cas_kalah_oleh_penyelesaian_bersamaan(kepala_admin, db, monkeypatch):
    """Finance memulai penyelesaian di sela pembacaan dan tulisan penolakan (kunci saga `sales_return_roll_settle` +
    `settlement_seq` naik) → CAS penolakan kalah, dibaca ulang → 409, status tetap."""
    from services import return_service as rs
    sr = uid("sr")
    await db.sales_returns.insert_one({"id": sr, "number": "RJ/CAS", "entity_id": KSC, "status": "approved",
                                       "flow": "qc2", "items": [], "status_history": []})
    asli = rs._srt.transition

    async def finance_menyela(*a, **kw):
        await db.sales_returns.update_one({"id": sr}, {"$set": {
            "saga_lock": {"action": "sales_return_roll_settle"}, "settlement_seq": 1,
            "settlements": [{"id": "rst1", "status": "posting"}]}})
        return await asli(*a, **kw)
    monkeypatch.setattr(rs._srt, "transition", finance_menyela)
    with pytest.raises(Exception) as e:
        await rs.reject_return(sr, "uji", "bukan cacat")
    assert getattr(e.value, "detail", {}).get("code") == UANG_DIPROSES, e.value
    assert (await retur(db, sr))["status"] == "approved"
    await db.sales_returns.delete_one({"id": sr})   # dokumen sintetis: jangan ikut terbaca invarian uji berikutnya


# ═══ I2 — roll Diskon qc2 yang diterima gudang: tanpa "Buat SJ kirim balik"; kembali lewat pindai `returned` ══════════
async def test_RQCFIX_I2_diskon_qc2_tanpa_sj_kirim_balik(klien, sesi, kepala_admin, db):
    from services import return_qc2_flow as qflow
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    h = await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    await ambil(klien, h, rid, b1["roll_no"])
    await pindai(klien, kepala_admin, rid, "received", b1["roll_no"], d["gdj"])   # diterima gudang KN dulu
    foto = ((await retur(db, rid)).get("attachments") or [{}])[0].get("id") or "foto"
    r = await klien.post(f"/api/sales-returns/{rid}/compensation", headers=kepala_admin, json={
        "lines": [{"kind": "discount", "product_id": d["produk"], "qty": 10, "amount": 100_000,
                   "evidence_ids": [foto]}], "note": "diskon dari foto, kain dikembalikan"})
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "discount"}, payout="store_credit")
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    o = doc["roll_outcomes"][b1["id"]]
    assert (o["outcome"], o["qty_back"], o["back_pending"]) == ("discount", 10, False), o   # tanpa penanda SJ
    assert doc["goods_return_pending"] == 1 and qflow.return_pending_rolls(doc) == [b1["id"]], doc   # Meja Gudang
    r = await klien.post(f"/api/sales-returns/{rid}/roll-settlement/back-shipment", headers=kepala_admin,
                         json={"roll_ids": [b1["id"]]})
    assert r.status_code == 409 and kode_galat(r) == "ALUR_QC2_JALUR_LAIN", r.text
    assert "Kembalikan ke pelanggan" in r.json()["detail"]["message"], r.text
    assert await db.shipments.count_documents({"return_id": rid, "kind": "return_back"}) == 0
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/return-to-customer", headers=kepala_admin,
                         json={"codes": [b1["roll_no"]], "note": "diskon — kain diantar balik ke toko"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["roll_locations"][b1["id"]]["stage"] == "returned_to_customer", doc["roll_locations"]
    assert doc["goods_return_pending"] == 0 and qflow.goods_open(doc) is False, doc
    assert await vdi().inv_rqc_01(db) == []
    # satu jalur pulang; sejak G4-B penyerahannya menerbitkan surat jalan kembali, tepat satu per penyerahan
    sj = await db.shipments.find({"return_id": rid, "kind": "return_back"}).to_list(5)
    assert [[x["roll_id"] for x in s["rolls"]] for s in sj] == [[b1["id"]]], sj


# ═══ T4 — penerimaan stok gagal saat pindai diterima → pindai terima ulang memperbaiki ═══════════════════════════════
async def test_RQCFIX_T4_terima_ulang_memperbaiki_penerimaan_stok_gagal(klien, sesi, kepala_admin, db, monkeypatch):
    from services import return_intake_service as ri
    from services import return_journey_service as journey
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    h = await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    await ambil(klien, h, rid, b1["roll_no"])
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200 and r.json()["status"] == "credit_settled", r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["amount"]) == ("open", 300_000), tv

    async def gagal(*a, **kw):
        raise RuntimeError("mongo putus sesaat")
    monkeypatch.setattr(ri, "receive", gagal)
    out = await journey.scan(rid, "received", [b1["roll_no"]], d["gdj"], "uji")
    monkeypatch.undo()
    assert "mongo putus" in out["stock_intake_error"], out
    assert not await ri.has_intake(rid, b1["id"])
    assert (await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0}))["status"] == "open"
    # jalan perbaikan tampil: panel Nasib barang & langkah nasib menunjuk "pindai terima ulang"
    r = await klien.get(f"/api/sales-returns/{rid}/qc2/fates", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [it] = r.json()["items"]
    assert it["blocked"] == "PENERIMAAN_STOK_GAGAL", it
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/rolls/{b1['id']}/fate", headers=kepala_admin, json={})
    assert r.status_code == 409 and kode_galat(r) == "PENERIMAAN_STOK_GAGAL", r.text
    assert "Pindai terima ulang" in r.json()["detail"]["message"], r.text
    # pindai terima ulang di gudang lain tetap ditolak (perbaikan hanya di lokasi tercatat)
    r = await klien.post(f"/api/sales-returns/{rid}/journey/scan", headers=kepala_admin,
                         json={"stage": "received", "codes": [b1["roll_no"]], "warehouse_id": d["rcm"]})
    assert r.status_code == 400 and "sudah diterima" in r.text, r.text

    events0 = len((await retur(db, rid)).get("journey_events") or [])
    out = await pindai(klien, kepala_admin, rid, "received", b1["roll_no"], d["gdj"])   # pindai terima ulang
    assert out["event"]["repair"] is True and [x["source_roll_id"] for x in out["intake_repaired"]] == [b1["id"]], out
    assert "stock_intake_error" not in out, out
    assert len((await retur(db, rid)).get("journey_events") or []) == events0   # jejak & lokasi tidak berubah
    assert "saga_lock" not in await retur(db, rid)   # kunci perbaikan dilepas
    [anak] = await db.inventory_rolls.find({"return_intake.return_id": rid}, {"_id": 0}).to_list(5)
    assert (anak["status"], anak["return_intake"]["state"], anak["unit_cost"]) == ("quarantine", "valued", 30_000), anak
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["value_state"], tv["gl_status"]) == ("landed", "done", "posted"), tv
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert akun_jurnal(je) == {PERSEDIAAN: (300_000, 0), TRANSIT: (0, 300_000)}, je
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()
    assert await vdi().inv_rqc_02(db) == [] and await vdi().inv_rqc_01(db) == []
    # sesudah diperbaiki: pindai ulang lagi = galat lama "sudah diterima"
    r = await klien.post(f"/api/sales-returns/{rid}/journey/scan", headers=kepala_admin,
                         json={"stage": "received", "codes": [b1["roll_no"]], "warehouse_id": d["gdj"]})
    assert r.status_code == 400 and "sudah diterima" in r.text, r.text


# ═══ Minor 3 — "Teruskan ke Supplier" (buat retur beli dari retur jual) ditolak untuk retur qc2 ═════════════════════
async def test_RQCFIX_M3_retur_beli_lama_ditolak_qc2(klien, sesi, kepala_admin, db):
    from pembantu_rqc import retur_lama_diperiksa
    d = await dunia_rqc(db)
    r1 = d["rolls"]["R1"]
    h = await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": "R1"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    await ambil(klien, h, rid, r1["roll_no"])
    await pindai(klien, kepala_admin, rid, "received", r1["roll_no"], d["rcm"])
    r = await proses_uang(klien, kepala_admin, rid, {r1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["status"], roll["return_intake"]["state"]) == ("quarantine", "valued"), roll   # dulu lolos ke pemasok
    n_pr = await db.purchase_returns.count_documents({})
    r = await klien.post(f"/api/sales-returns/{rid}/create-purchase-return", headers=kepala_admin,
                         json={"roll_ids": [r1["id"]], "supplier_id": d["pemasok"], "reason": "cacat"})
    assert r.status_code == 409 and kode_galat(r) == "ALUR_QC2_JALUR_LAIN", r.text
    assert "Klaim Pemasok" in r.json()["detail"]["message"], r.text
    assert await db.purchase_returns.count_documents({}) == n_pr
    doc = await retur(db, rid)
    assert "saga_lock" not in doc and not doc.get("linked_purchase_return_id"), doc
    # retur lama: pintu lama tidak tersentuh penjaga qc2
    sr = await retur_lama_diperiksa(db, d)
    r = await klien.post(f"/api/sales-returns/{sr}/create-purchase-return", headers=kepala_admin,
                         json={"roll_ids": [d["rolls"]["RX"]["id"]], "reason": "cacat"})
    assert kode_galat(r) != "ALUR_QC2_JALUR_LAIN", r.text


# ═══ 6a — GET penyelesaian per roll: HPP per roll hanya untuk `costing.view` (S-10) ══════════════════════════════════
async def test_RQCFIX_6a_hpp_per_roll_tersembunyi(klien, sesi, kepala_admin, db):
    from core_utils import COST_SAFE_ROLES
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    h = await sesi(d["sales"])
    assert "sales" not in COST_SAFE_ROLES
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}])
    rid = ret["id"]
    await setujui(klien, kepala_admin, rid)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/sales-returns/{rid}/roll-settlement", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [baris] = r.json()["settlements"][0]["rolls"]
    assert baris["unit_cost"] == 30_000 and "cogs" in baris and not r.json().get("cost_hidden"), baris
    r = await klien.get(f"/api/sales-returns/{rid}/roll-settlement", headers=h)
    assert r.status_code == 200, r.text
    [baris] = r.json()["settlements"][0]["rolls"]
    assert r.json()["cost_hidden"] is True and not {"unit_cost", "base_unit_cost", "cogs"} & set(baris), baris
    assert baris["credit_amount"] > 0   # nilai ke pelanggan tetap terlihat


# ═══ 6b — peta giliran retur qc2 di pratinjau peran & peta publik ═══════════════════════════════════════════════════
async def test_RQCFIX_6b_peta_giliran_qc2_tampil(aplikasi):
    from services.custom_role_service import _turn_alerts
    from services.turn_notification_service import turn_map_public
    peta = turn_map_public()
    qc2 = [x for x in peta if x.get("flow") == "qc2"]
    assert {(x["collection"], x["status"], x["title"]) for x in qc2} >= {
        ("sales_returns", "approved", "Proses uang pelanggan retur"),
        ("sales_returns", "pending_approval", "Putuskan boleh retur")}, qc2
    assert all("flow" not in x for x in peta if x not in qc2)   # baris lama tidak berubah
    assert "Proses uang pelanggan retur" in _turn_alerts({"sales_return": ["post"]})
    lama = _turn_alerts({"sales_return": ["approve"]})
    assert lama[0] == "Setujui retur penjualan" and "Putuskan boleh retur" in lama, lama


# ═══ 6c — indeks kueri meja retur qc2 (non-unik; hitungan indeks unik wajib tidak berubah) ═══════════════════════════
def test_RQCFIX_6c_indeks_meja_qc2():
    import indexes
    specs = [[f for f, _ in s] for s in indexes.INDEX_SPECS["sales_returns"]]
    for medan in ("ongkir_pelanggan.status", "goods_return_pending", "goods_counts.with_holder",
                  "goods_counts.at_warehouse"):
        assert ["flow", medan, "entity_id"] in specs, (medan, specs)   # hitungan indeks unik wajib: test_PK14
