"""RQC-T1 — penanda alur `flow="qc2"`, tabel transisi qc2, pemeriksaan awal retur di HP sales (lookup, buat, ajukan).

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.2, §5.5(1), §6.1, §8, §12.
Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar `returns.alur_dua_tahap` dinyalakan `nyalakan_qc2`):
Toko Sari (milik sales uji) — SO A: R1 100 yd, R2 80 yd; SO B: B1 10 yd, B2 10 yd. Toko Lain — SO: RX 50 yd.

Hitung tangan:
  U4  R1 utuh → klaim = panjang Surat Jalan 100 yd; B1 utuh → 10 yd. R1 di SO A, B1 di SO B → dua retur, satu sesi.
  U5  R2 panjang Surat Jalan 80 yd → perkiraan 90 > 80 → 400; perkiraan 50 (0 < 50 ≤ 80) → klaim 50 yd.
  U6  foto minimal bawaan 1; roll R1 punya 0 foto → "foto kurang (ada 0, minimal 1)"; sesudah 1 foto → diajukan.
  U9  foto minimal 0 → retur B1 (0 foto) lulus diajukan.
"""
import json
from typing import Any, Dict

import pytest

from pembantu import pt_uji
from pembantu_rqc import KSC, PNG, PRECHECK, dunia_rqc, matikan_qc2, nyalakan_qc2, roll_pemeriksaan

LOOKUP = f"{PRECHECK}/lookup"
#: id retur yang dipakai uji lanjutan (U6, U9 ← U4)
BAG: Dict[str, str] = {}


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


def badan(dunia: Dict[str, Any], rolls, *, toko: str = "sari", place: str = "toko", warehouse_id: str = "",
          complaint_code: str = "warna_beda") -> Dict[str, Any]:
    return {"customer_id": dunia[toko]["id"], "place": place, "warehouse_id": warehouse_id,
            "complaint_code": complaint_code, "notes": "uji RQC-T1", "rolls": list(rolls)}


def galat(r) -> Dict[str, Any]:
    d = r.json().get("detail")
    assert isinstance(d, dict), r.text
    return d


# ═══ U1 — tabel transisi qc2 terpisah dari tabel lama ═══════════════════════════════════════════════════════════════
async def test_RQC1_U1_transisi_qc2_terpisah(db):
    from core_utils import now_iso
    from services import return_state as st
    from services import sales_return_transition as srt
    st.assert_transition("approved", "credit_settled", flow="qc2")
    with pytest.raises(ValueError):
        st.assert_transition("approved", "credit_settled")              # tabel lama: approved → inspecting dulu
    st.assert_transition("credit_settled", "approved", flow="qc2")      # pembalikan → kembali disetujui
    with pytest.raises(ValueError):
        st.assert_transition("inspected", "settled", flow="qc2")        # inspecting/inspected tidak dipakai qc2
    assert st.transitions_for() is st.TRANSITIONS and st.transitions_for("qc2") is st.TRANSITIONS_QC2
    assert st.can_transition("inspected", "settled") and not st.can_transition("credit_settled", "approved")
    # Penulis status meneruskan `flow` ke tabel yang benar.
    await db.sales_returns.insert_one({"id": "sr_rqc1_u1", "number": "RJ/RQC1/U1", "status": "approved",
                                       "flow": "qc2", "entity_id": KSC, "items": [], "created_at": now_iso()})
    with pytest.raises(ValueError):
        await srt.transition("sr_rqc1_u1", "approved", "credit_settled", actor_name="uji")
    doc = await srt.transition("sr_rqc1_u1", "approved", "credit_settled", actor_name="uji", flow="qc2")
    assert doc["status"] == "credit_settled" and doc["status_history"][-1]["status"] == "credit_settled"


# ═══ U2–U3 — lookup roll ════════════════════════════════════════════════════════════════════════════════════════════
async def test_RQC1_U2_lookup_roll_toko_benar(klien, h_sales, kepala_admin, dunia):
    r1, sari = dunia["rolls"]["R1"], dunia["sari"]["id"]
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": f"Roll {r1['roll_no']}", "customer_id": sari})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["roll_id"], j["roll_no"], j["shipped_qty"], j["remaining"]) == (r1["id"], r1["roll_no"], 100, 100), j
    assert j["order_number"] == dunia["so"]["A"]["number"] and j["order_id"] == dunia["so"]["A"]["id"], j
    assert (j["product_id"], j["product_name"], j["unit"]) == (dunia["produk"], "Kain Uji RQC", "yard"), j
    assert j["shipment_no"] == dunia["so"]["A"]["shipment_no"], j
    # Grade ikut jawaban; disaring penyaring respons menurut izin `field_visibility.grade` (bawaan Sales tidak melihat).
    r = await klien.get(LOOKUP, headers=kepala_admin, params={"code": r1["roll_no"], "customer_id": sari})
    assert r.status_code == 200 and r.json()["grade"] == "A", r.text
    # Diketik: huruf kecil + spasi berlebih → kode yang sama.
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": f"  roll  {r1['roll_no'].lower()} ", "customer_id": sari})
    assert r.status_code == 200 and r.json()["roll_id"] == r1["id"], r.text
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": "Roll zz-0000", "customer_id": sari})
    assert r.status_code == 404 and galat(r) == {
        "code": "ROLL_TIDAK_DIKENAL",
        "message": 'Kode ZZ-0000 bukan nomor roll yang dikenal. Ketik nomor yang tercetak sesudah kata "Roll" di label.'}


async def test_RQC1_U3_lookup_roll_toko_lain_tanpa_bocor(klien, h_sales, dunia):
    rx = dunia["rolls"]["RX"]
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": rx["roll_no"], "customer_id": dunia["sari"]["id"]})
    assert r.status_code == 409, r.text
    assert galat(r) == {"code": "ROLL_BUKAN_PELANGGAN_INI",
                        "message": f"Roll {rx['roll_no']} tidak pernah dikirim ke Toko Sari. Periksa labelnya atau "
                                   "pilih toko yang benar."}
    assert "Toko Lain" not in json.dumps(r.json())
    # Toko yang bukan milik sales ini tidak bisa dipakai untuk mencari roll — namanya pun tidak disebut (spec §3).
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": rx["roll_no"], "customer_id": dunia["lain"]["id"]})
    assert r.status_code == 403, r.text
    assert "Toko Lain" not in r.text and "Toko ini bukan toko Anda" in r.text, r.text


# ═══ U4–U7 — buat dari pemeriksaan awal, ajukan ═════════════════════════════════════════════════════════════════════
async def test_RQC1_U4_buat_kelompok_per_so(klien, h_sales, db, dunia):
    r1, b1 = dunia["rolls"]["R1"], dunia["rolls"]["B1"]
    r = await klien.post(PRECHECK, headers=h_sales, json=badan(dunia, [
        roll_pemeriksaan(dunia, "R1"), roll_pemeriksaan(dunia, "B1", scan_method="ketik", hangtag_ok=False)]))
    assert r.status_code == 200, r.text
    out = r.json()["returns"]
    assert len(out) == 2, out
    ringkas = {x["order_number"]: x for x in out}
    assert ringkas[dunia["so"]["A"]["number"]]["roll_nos"] == [r1["roll_no"]], out
    assert ringkas[dunia["so"]["B"]["number"]]["roll_nos"] == [b1["roll_no"]], out
    docs = {d["order_id"]: d for d in await db.sales_returns.find({"id": {"$in": [x["id"] for x in out]}},
                                                                   {"_id": 0}).to_list(5)}
    assert all(d["flow"] == "qc2" and d["status"] == "draft" for d in docs.values()), docs
    assert len({d["precheck"]["session_id"] for d in docs.values()}) == 1
    ra, rb = docs[dunia["so"]["A"]["id"]], docs[dunia["so"]["B"]["id"]]
    pc = ra["precheck"]
    assert (pc["place"], pc["warehouse_id"], pc["by_id"], pc["by_name"]) == (
        "toko", "", dunia["sales"]["id"], dunia["sales"]["name"]), pc
    assert ra["created_by_id"] == dunia["sales"]["id"] and ra["complaint_code"] == "warna_beda"
    it = ra["items"][0]
    assert it["roll_ids"] == [r1["id"]] and it["roll_qtys"][r1["id"]] == 100 and it["quantity_returned"] == 100
    det = it["roll_details"][r1["id"]]
    assert (det["scan_method"], det["shipped_qty"], det["est_length"]) == ("qr", 100, None), det
    assert (det["hangtag_missing"], det["label_missing"], det["cut_by_customer"]) == (False, False, False), det
    detb = rb["items"][0]["roll_details"][b1["id"]]
    assert (detb["scan_method"], detb["hangtag_missing"], rb["items"][0]["roll_qtys"][b1["id"]]) == ("ketik", True, 10)
    BAG.update(ret_R1=ra["id"], ret_B1=rb["id"])
    # Roll yang sudah diklaim retur aktif tidak bisa dipindai lagi.
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": r1["roll_no"], "customer_id": dunia["sari"]["id"]})
    assert r.status_code == 409 and galat(r) == {
        "code": "ROLL_SUDAH_DIKLAIM", "message": f"Roll {r1['roll_no']} sudah diklaim di retur {ra['number']}."}, r.text


async def test_RQC1_U5_dipotong_butuh_perkiraan_dalam_batas(klien, h_sales, db, dunia):
    r2 = dunia["rolls"]["R2"]
    r = await klien.post(PRECHECK, headers=h_sales,
                         json=badan(dunia, [roll_pemeriksaan(dunia, "R2", cut=True, est=90)]))
    assert r.status_code == 400, r.text
    assert galat(r) == {"code": "PERKIRAAN_DI_LUAR_BATAS",
                        "message": f"Perkiraan panjang {r2['roll_no']} harus lebih dari 0 dan tidak lebih dari 80 "
                                   "yard (panjang di Surat Jalan)."}
    assert await db.sales_returns.count_documents({"items.roll_ids": r2["id"]}) == 0
    r = await klien.post(PRECHECK, headers=h_sales,
                         json=badan(dunia, [roll_pemeriksaan(dunia, "R2", cut=True, est=50)]))
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": r.json()["returns"][0]["id"]}, {"_id": 0})
    it = doc["items"][0]
    det = it["roll_details"][r2["id"]]
    assert it["roll_qtys"][r2["id"]] == 50 and it["quantity_returned"] == 50, it
    assert (det["est_length"], det["shipped_qty"], det["cut_by_customer"]) == (50, 80, True), det


async def test_RQC1_U6_ajukan_tanpa_foto_ditolak(klien, h_sales, db, dunia):
    rid, r1 = BAG["ret_R1"], dunia["rolls"]["R1"]
    r = await klien.post(f"/api/sales-returns/{rid}/submit", headers=h_sales)
    assert r.status_code == 400, r.text
    d = galat(r)
    assert d["code"] == "PERIKSA_AWAL_BELUM_LENGKAP" and "foto kurang (ada 0, minimal 1)" in d["message"], d
    assert d["message"] == f"Roll {r1['roll_no']}: foto kurang (ada 0, minimal 1). Lengkapi pemeriksaan awal dulu."
    assert (await db.sales_returns.find_one({"id": rid}))["status"] == "draft"
    f = await klien.post(f"/api/sales-returns/{rid}/attachments", headers=h_sales,
                         files={"file": ("r1.png", PNG, "image/png")}, data={"roll_id": r1["id"]})
    assert f.status_code == 200, f.text
    r = await klien.post(f"/api/sales-returns/{rid}/submit", headers=h_sales)
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text


async def test_RQC1_U7_dipilih_manual_bertanda_label_hilang(klien, h_sales, db, dunia):
    b2 = dunia["rolls"]["B2"]
    r = await klien.post(PRECHECK, headers=h_sales,
                         json=badan(dunia, [roll_pemeriksaan(dunia, "B2", scan_method="pilih", label_ok=True)]))
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": r.json()["returns"][0]["id"]}, {"_id": 0})
    det = doc["items"][0]["roll_details"][b2["id"]]
    assert det["scan_method"] == "pilih" and det["label_missing"] is True, det


# ═══ U8 — sakelar mati di PT lain = alur lama ═══════════════════════════════════════════════════════════════════════
async def test_RQC1_U8_sakelar_mati_alur_lama(klien, kepala_admin, db, dunia):
    eid = await pt_uji("RQC8")
    await matikan_qc2(eid)
    d8 = await dunia_rqc(db, entity_id=eid)
    r1 = d8["rolls"]["R1"]
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": d8["so"]["A"]["id"], "return_type": "retur",
        "items": [{"product_id": d8["produk"], "quantity_returned": 100, "unit": "yard", "roll_ids": [r1["id"]]}]})
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert doc["entity_id"] == eid and "flow" not in doc and "precheck" not in doc, doc
    assert set(doc["items"][0]["roll_details"][r1["id"]]) == {
        "reason", "condition", "hangtag_missing", "cut_by_customer", "note", "decision", "decision_reason"}
    r = await klien.post(PRECHECK, headers=kepala_admin, json=badan(d8, [roll_pemeriksaan(d8, "R2")]))
    assert r.status_code == 409, r.text
    assert galat(r) == {"code": "ALUR_QC2_MATI",
                        "message": "Pemeriksaan dua tahap belum dinyalakan untuk PT ini. Pakai form retur biasa."}
    assert await db.sales_returns.count_documents({"items.roll_ids": d8["rolls"]["R2"]["id"]}) == 0


# ═══ U9 — foto minimal 0 ════════════════════════════════════════════════════════════════════════════════════════════
async def test_RQC1_U9_pengaturan_foto_nol(klien, h_sales, db, dunia):
    from services import config_resolver as resolver
    key = "returns.pemeriksaan_foto_min_per_roll"
    m = await klien.get(f"{PRECHECK}/meta", headers=h_sales)
    assert m.status_code == 200 and (m.json()["aktif"], m.json()["foto_min"]) == (True, 1), m.text
    assert "warna_beda" in {a["value"] for a in m.json()["alasan"]}, m.json()
    await resolver.set_value(key, 0, scope_type="entity", scope_id=KSC, reason="uji RQC")
    try:
        r = await klien.post(f"/api/sales-returns/{BAG['ret_B1']}/submit", headers=h_sales)
        assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    finally:
        await resolver.clear_layer(key, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji RQC")


# ═══ U10 — tanpa izin buat retur ════════════════════════════════════════════════════════════════════════════════════
async def test_RQC1_U10_sales_tanpa_create_403(klien, akun, sesi, peran_tanpa_acuan, dunia):
    peran = await peran_tanpa_acuan({"sales_return": ["view", "update"]})
    h = await sesi(await akun(peran))
    rx = dunia["rolls"]["RX"]
    r = await klien.get(LOOKUP, headers=h, params={"code": rx["roll_no"], "customer_id": dunia["lain"]["id"]})
    assert r.status_code == 403, r.text
    r = await klien.post(PRECHECK, headers=h, json=badan(dunia, [roll_pemeriksaan(dunia, "RX")], toko="lain"))
    assert r.status_code == 403, r.text
    r = await klien.get(f"{PRECHECK}/meta", headers=h)
    assert r.status_code == 403, r.text


# ═══ U11 — form web saat sakelar nyala = qc2 bertanda "dipilih manual" ══════════════════════════════════════════════
async def test_RQC1_U11_form_web_qc2_bertanda(klien, kepala_admin, db, dunia):
    dw = await dunia_rqc(db)   # dunia segar di ent_ksc (sakelar sudah nyala lewat fixture `dunia`)
    r1 = dw["rolls"]["R1"]
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": dw["so"]["A"]["id"], "return_type": "retur",
        "items": [{"product_id": dw["produk"], "quantity_returned": 100, "unit": "yard", "roll_ids": [r1["id"]]}]})
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": r.json()["id"]}, {"_id": 0})
    det = doc["items"][0]["roll_details"][r1["id"]]
    assert doc["flow"] == "qc2" and "precheck" not in doc, doc
    assert (det["scan_method"], det["label_missing"], det["shipped_qty"], det["est_length"]) == ("pilih", True, 100,
                                                                                                None), det
    # Baris tanpa roll ditolak untuk alur baru.
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": dw["so"]["B"]["id"], "return_type": "retur",
        "items": [{"product_id": dw["produk"], "quantity_returned": 10, "unit": "yard"}]})
    assert r.status_code == 400 and galat(r) == {
        "code": "QC2_BUTUH_ROLL",
        "message": "Retur alur baru harus menunjuk roll yang dikirim. Pilih roll dari Surat Jalan."}, r.text
    # Langsung diajukan tanpa foto → gerbang pemeriksaan awal yang sama.
    b1 = dw["rolls"]["B1"]
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": dw["so"]["B"]["id"], "return_type": "retur", "submit_now": True,
        "items": [{"product_id": dw["produk"], "quantity_returned": 10, "unit": "yard", "roll_ids": [b1["id"]]}]})
    assert r.status_code == 400 and galat(r)["code"] == "PERIKSA_AWAL_BELUM_LENGKAP", r.text
    assert await db.sales_returns.count_documents({"items.roll_ids": b1["id"]}) == 0


# ═══ U12–U13 — gerbang PT & status pesanan sama dengan form web (`POST /sales-returns`) ══════════════════════════════
async def test_RQC1_U12_pesanan_pt_lain_tidak_bocor(klien, h_sales, db, dunia):
    """Toko pindah PT (PLG-T10): kini dikelola ent_ksc dan dipegang sales uji (bertugas di ent_ksc saja), pesanan
    lamanya di PT lain → roll pesanan itu terbaca "tidak pernah dikirim ke toko ini"; nomor pesanan & Surat Jalan PT
    lain tidak bocor; tidak ada retur yang ditulis."""
    from fastapi import HTTPException
    from services import return_qc2_precheck as rqp
    ey = await pt_uji("RQC12")
    dy = await dunia_rqc(db, entity_id=ey)
    await nyalakan_qc2(ey)   # penolakan bukan karena sakelar PT pesanan
    sales = dunia["sales"]
    await db.customers.update_one({"id": dy["sari"]["id"]}, {"$set": {
        "entity_id": KSC, "assigned_sales_id": sales["id"], "assigned_sales_name": sales["name"],
        "sales_team": [{"sales_id": sales["id"], "name": sales["name"], "role": "pic", "split_pct": 100.0}]}})
    r1, so = dy["rolls"]["R1"], dy["so"]["A"]
    pesan = {"code": "ROLL_BUKAN_PELANGGAN_INI",
             "message": f"Roll {r1['roll_no']} tidak pernah dikirim ke Toko Sari. Periksa labelnya atau pilih toko "
                        "yang benar."}
    r = await klien.get(LOOKUP, headers=h_sales, params={"code": r1["roll_no"], "customer_id": dy["sari"]["id"]})
    assert r.status_code == 409 and galat(r) == pesan, r.text
    assert so["number"] not in r.text and so["shipment_no"] not in r.text, r.text
    r = await klien.post(PRECHECK, headers=h_sales, json=badan(dy, [roll_pemeriksaan(dy, "R1")]))
    assert r.status_code == 409 and galat(r) == pesan, r.text
    assert await db.sales_returns.count_documents({"items.roll_ids": r1["id"]}) == 0
    # Pemanggil layanan langsung (tanpa konteks router) dipagari PT penugasan akunnya.
    with pytest.raises(HTTPException) as e:
        await rqp.lookup_roll(r1["roll_no"], dy["sari"]["id"], sales)
    assert e.value.status_code == 409 and e.value.detail == pesan


async def test_RQC1_U13_status_pesanan_belum_boleh_retur(klien, kepala_admin, db, dunia):
    so, rx = dunia["so"]["lain"], dunia["rolls"]["RX"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "cancelled"}})
    try:
        r = await klien.post(PRECHECK, headers=kepala_admin,
                             json=badan(dunia, [roll_pemeriksaan(dunia, "RX")], toko="lain"))
        assert r.status_code == 400 and r.json()["detail"] == (
            f"Retur hanya bisa dibuat dari pesanan yang sudah dikonfirmasi. Pesanan {so['number']} berstatus "
            "cancelled."), r.text
        assert await db.sales_returns.count_documents({"items.roll_ids": rx["id"]}) == 0
    finally:
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped"}})
