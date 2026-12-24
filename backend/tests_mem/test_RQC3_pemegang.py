"""RQC-T3 — pemegang barang retur qc2, perjalanan qc2, tahap barang (`goods_stage`), tanda terima.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3, §5.4, §5.5(4), §6.1, §12.
Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar `returns.alur_dua_tahap` nyala): Toko Sari — SO A: R1 100 yd,
R2 80 yd; SO B: B1, B2 10 yd. Toko Lain — RX 50 yd. Retur lama (U7) di PT uji lain yang sakelarnya mati.

Alur bersambung (BAG): U1 retur A (R1 utuh, R2 dipotong perkiraan 50) diambil sales → U3 diterima di GDJ → U4 tanda
terima → U5 ditolak lalu dikembalikan ke pelanggan → U8 invarian.

Hitung tangan:
  U1  dua roll klaim di pemegang → goods_counts {with_holder: 2}; tahap dokumen = tahap paling belakang = with_holder.
  U3  R1 klaim 100 = panjang SJ 100 → roll yang SAMA masuk karantina retur (nilai 0); R2 klaim 50 < 80 → roll anak 50 yd.
      Dua roll di GDJ (peran `storage`, bukan area QC) → at_warehouse.
  U4  R1 qty 100 (utuh); R2 qty 50 = perkiraan sisa (dipotong pelanggan).
  U5  ditolak: R1 kembali `delivered`, roll anak R2 dihapus (jalur lama); lokasi dua roll masih GDJ → barang dipegang KN →
      goods_open. Dua roll dikembalikan → semua roll akhir `returned_to_customer` → goods_open False.
  U9  retur C (R1, R2 lagi — retur A sudah ditolak): R2 ditolak per roll → roll yang ditunggu tinggal R1 (with_holder);
      R2 tertolak masih dipegang sales → boleh dikembalikan; R1 (tidak ditolak) tidak boleh.
"""
import asyncio
import importlib
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

from pembantu import pt_uji
from pembantu_rqc import KSC, PRECHECK, ambil, buat_qc2, dunia_rqc, matikan_qc2, nyalakan_qc2, pindai, \
    roll_pemeriksaan

#: id retur yang dipakai uji lanjutan (U3–U5, U8 ← U1; U8 ← U6)
BAG: Dict[str, str] = {}
TIDAK_DI_TEMPAT = "Roll {roll} tidak berada di {tempat} — pindai di lokasi asal."
BUKAN_QC2 = "Retur {nomor} memakai alur lama — langkah ini hanya untuk retur pemeriksaan dua tahap."


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


def url(rid: str, aksi: str) -> str:
    return f"/api/sales-returns/{rid}/qc2/{aksi}"


def galat(r) -> Dict[str, Any]:
    d = r.json().get("detail")
    assert isinstance(d, dict), r.text
    return d


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


def vdi():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("verify_data_integrity")


# ═══ U1 — ambil dari pelanggan ══════════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U1_ambil_dari_pelanggan(klien, h_sales, db, dunia):
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    assert ret["status"] == "pending_approval" and ret["flow"] == "qc2", ret
    doc = await retur(db, ret["id"])
    assert (doc["goods_stage"], doc["goods_counts"]) == ("at_customer", {"at_customer": 2}), doc   # tahap sejak dibuat
    out = await ambil(klien, h_sales, ret["id"], [r1["roll_no"], r2["roll_no"]])
    ev = out["event"]
    assert (ev["stage"], ev["label"], ev["warehouse_id"]) == ("picked_up", "Diambil dari pelanggan", ""), ev
    assert ev["doc_no"] == f"{doc['number']}/AMB-1" and ev["roll_ids"] == [r1["id"], r2["id"]], ev
    pegang = {"type": "sales", "name": dunia["sales"]["name"], "user_id": dunia["sales"]["id"], "manifest_id": ""}
    assert ev["holder"] == pegang, ev
    doc = await retur(db, ret["id"])
    loc = doc["roll_locations"][r1["id"]]
    assert loc["stage"] == "with_holder" and loc["holder"] == pegang and "warehouse_id" not in loc, loc
    assert loc["doc_no"] == ev["doc_no"], loc
    assert (doc["goods_stage"], doc["goods_counts"]) == ("with_holder", {"with_holder": 2}), doc
    assert out["goods_stage"] == "with_holder", out
    assert not doc.get("goods_arrived_at"), doc   # belum di gudang KN
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "delivered" and "return_intake" not in roll, roll   # belum masuk stok
    BAG["A"], BAG["amb"] = ret["id"], ev["doc_no"]


# ═══ U2 — draf belum bisa diambil ═══════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U2_draft_tidak_bisa_diambil(klien, kepala_admin, db, dunia):
    rx = dunia["rolls"]["RX"]
    r = await klien.post(PRECHECK, headers=kepala_admin, json={
        "customer_id": dunia["lain"]["id"], "place": "toko", "warehouse_id": "", "complaint_code": "warna_beda",
        "notes": "uji RQC-T3", "rolls": [roll_pemeriksaan(dunia, "RX")]})
    assert r.status_code == 200, r.text
    rid = r.json()["returns"][0]["id"]
    r = await klien.post(url(rid, "pickup"), headers=kepala_admin, json={"codes": [rx["roll_no"]], "holder_type": "sales"})
    assert r.status_code == 400 and "draf" in r.text, r.text
    doc = await retur(db, rid)
    assert doc["status"] == "draft" and not doc.get("roll_locations") and not doc.get("journey_events"), doc
    assert doc["goods_stage"] == "at_customer", doc


# ═══ U3 — dari pemegang diterima di gudang terdekat ═════════════════════════════════════════════════════════════════
async def test_RQC3_U3_dari_pemegang_ke_gudang(klien, kepala_admin, db, dunia):
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    rid = BAG["A"]
    out = await pindai(klien, kepala_admin, rid, "received", [r1["roll_no"], r2["roll_no"]], dunia["gdj"])
    assert out["event"]["doc_no"].endswith("/TRM-1") and out["goods_stage"] == "at_warehouse", out
    doc = await retur(db, rid)
    loc = doc["roll_locations"][r1["id"]]
    assert (loc["stage"], loc["warehouse_id"], loc["is_qc_area"]) == ("received", dunia["gdj"], False), loc
    assert "holder" not in loc, loc
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "quarantine" and roll["return_intake"]["state"] == "received", roll
    assert roll["unit_cost"] == 0 and roll["warehouse_id"] == dunia["gdj"], roll
    anak = await db.inventory_rolls.find_one({"return_intake.return_id": rid, "return_intake.source_roll_id": r2["id"]},
                                             {"_id": 0})
    assert anak["status"] == "quarantine" and anak["length_remaining"] == 50 and anak["unit_cost"] == 0, anak
    assert (doc["goods_stage"], doc["goods_counts"]) == ("at_warehouse", {"at_warehouse": 2}), doc


# ═══ U4 — tanda terima (cetak / WA) ═════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U4_tanda_terima(klien, h_sales, db, dunia):
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    rid = BAG["A"]
    r = await klien.get(url(rid, "receipt"), headers=h_sales)
    assert r.status_code == 200, r.text
    t = r.json()
    doc = await retur(db, rid)
    assert (t["receipt_no"], t["return_number"]) == (BAG["amb"], doc["number"]), t
    assert (t["customer_name"], t["customer_phone"]) == ("Toko Sari", "6281234567890"), t
    assert t["holder_label"] == f"Sales · {dunia['sales']['name']}" and t["sales_name"] == dunia["sales"]["name"], t
    amb = next(e for e in doc["journey_events"] if e["stage"] == "picked_up")
    assert t["taken_at"] == amb["at"], t
    rows = {x["roll_no"]: x for x in t["rolls"]}
    assert rows[r1["roll_no"]] == {"roll_no": r1["roll_no"], "product_name": "Kain Uji RQC", "qty": 100, "unit": "yard",
                                   "cut": False, "est_length": None, "hangtag_missing": False,
                                   "label_missing": False}, rows
    x2 = rows[r2["roll_no"]]
    assert x2["cut"] is True and x2["est_length"] == 50 and x2["qty"] == 50, x2
    r = await klien.post(url(rid, "receipt-log"), headers=h_sales, json={"channel": "wa"})
    assert r.status_code == 200, r.text
    log = (await retur(db, rid))["receipt_log"]
    assert (log[-1]["channel"], log[-1]["receipt_no"], log[-1]["by"]) == ("wa", BAG["amb"], dunia["sales"]["name"]), log
    assert log[-1]["at"], log
    r = await klien.post(url(rid, "receipt-log"), headers=h_sales, json={"channel": "sms"})
    assert r.status_code in (400, 422), r.text
    assert len((await retur(db, rid))["receipt_log"]) == 1


# ═══ U5 — ditolak → kembalikan ke pelanggan ═════════════════════════════════════════════════════════════════════════
async def test_RQC3_U5_ditolak_kembalikan(klien, kepala_admin, db, dunia):
    from services import return_qc2_flow as qflow
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    rid = BAG["A"]
    kode = [r1["roll_no"], r2["roll_no"]]
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": kode, "note": "tidak jadi diretur"})
    assert r.status_code == 400 and "ditolak" in r.text, r.text   # retur belum ditolak, roll tidak ditolak
    r = await klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "bukan cacat pabrik"})
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "delivered" and roll["return_intake"]["state"] == "reversed", roll   # jalur lama
    assert not await db.inventory_rolls.find_one({"return_intake.return_id": rid, "return_intake.source_roll_id": r2["id"]})
    doc = await retur(db, rid)
    assert doc["goods_stage"] == "at_warehouse" and qflow.goods_open(doc) is True, doc   # barang masih dipegang KN
    r = await klien.post(f"/api/sales-returns/{rid}/journey/scan", headers=kepala_admin, json={
        "stage": "dispatched", "codes": kode, "warehouse_id": dunia["gdj"], "to_warehouse_id": dunia["rcm"]})
    assert r.status_code == 400 and "dikembalikan ke pelanggan" in r.text, r.text   # retur ditolak: hanya kembalikan
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin, json={"codes": kode, "note": " ok "})
    assert r.status_code == 400 and galat(r)["code"] == "ALASAN_WAJIB", r.text
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": kode, "note": "retur ditolak, kain diantar balik ke toko"})
    assert r.status_code == 200, r.text
    ev = r.json()["event"]
    assert (ev["stage"], ev["label"], ev["doc_no"]) == ("returned", "Dikembalikan ke pelanggan",
                                                       f"{doc['number']}/KMB-1"), ev
    doc = await retur(db, rid)
    assert doc["roll_locations"][r1["id"]]["stage"] == "returned_to_customer", doc["roll_locations"]
    assert (doc["goods_stage"], doc["goods_counts"]) == ("returned_to_customer", {"returned_to_customer": 2}), doc
    assert qflow.goods_open(doc) is False
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": kode, "note": "kirim ulang sekali lagi"})
    assert r.status_code == 400, r.text   # barang tuntas → gerbang pindai tertutup
    assert [e["stage"] for e in (await retur(db, rid))["journey_events"]].count("returned") == 1


# ═══ U6 — dua pengambilan serentak ══════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U6_pindai_ganda_bersamaan(klien, h_sales, kepala_admin, db, dunia):
    b1 = dunia["rolls"]["B1"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1"}])
    a, b = await asyncio.gather(
        klien.post(url(ret["id"], "pickup"), headers=h_sales, json={"codes": [b1["roll_no"]], "holder_type": "sales"}),
        klien.post(url(ret["id"], "pickup"), headers=kepala_admin,
                   json={"codes": [b1["roll_no"]], "holder_type": "armada", "holder_name": "Pak Udin"}))
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    kalah = (a if a.status_code == 409 else b).json()["detail"]
    assert (isinstance(kalah, dict) and kalah["code"] == "BARANG_TIDAK_DI_TEMPAT") or "pengguna lain" in str(kalah), kalah
    doc = await retur(db, ret["id"])
    assert [e["stage"] for e in doc["journey_events"]].count("picked_up") == 1, doc["journey_events"]
    assert doc["goods_stage"] == "with_holder", doc
    r = await klien.post(url(ret["id"], "pickup"), headers=kepala_admin,
                         json={"codes": [b1["roll_no"]], "holder_type": "ekspedisi", "holder_name": "JNE"})
    assert r.status_code == 409 and galat(r) == {
        "code": "BARANG_TIDAK_DI_TEMPAT", "message": TIDAK_DI_TEMPAT.format(roll=b1["roll_no"], tempat="Toko Sari")}, r.text
    assert len((await retur(db, ret["id"]))["journey_events"]) == 1
    BAG["B"] = ret["id"]


async def test_RQC3_U6b_balapan_baca_sebelum_tulis(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Database tiruan menjalankan dua permintaan U6 berurutan; di sini tulisan CAS ditunda supaya KEDUANYA membaca
    dokumen (roll masih di pelanggan) sebelum salah satu menulis → yang kalah ditolak CAS `journey_rev` (409)."""
    b2 = dunia["rolls"]["B2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B2"}])
    kelas = type(db.sales_returns)
    asli = kelas.find_one_and_update

    async def lambat(self, *a, **kw):
        await asyncio.sleep(0.05)
        return await asli(self, *a, **kw)
    monkeypatch.setattr(kelas, "find_one_and_update", lambat)
    a, b = await asyncio.gather(
        klien.post(url(ret["id"], "pickup"), headers=h_sales, json={"codes": [b2["roll_no"]], "holder_type": "sales"}),
        klien.post(url(ret["id"], "pickup"), headers=kepala_admin,
                   json={"codes": [b2["roll_no"]], "holder_type": "ekspedisi", "holder_name": "JNE"}))
    monkeypatch.setattr(kelas, "find_one_and_update", asli)
    assert sorted([a.status_code, b.status_code]) == [200, 409], (a.text, b.text)
    assert "pengguna lain" in (a if a.status_code == 409 else b).text
    doc = await retur(db, ret["id"])
    assert [e["stage"] for e in doc["journey_events"]].count("picked_up") == 1, doc["journey_events"]
    assert doc["goods_stage"] == "with_holder", doc


# ═══ U7 — retur lama tidak tersentuh ════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U7_retur_lama_tidak_boleh_ambil(klien, kepala_admin, db):
    eid = await pt_uji("RQC3L")
    await matikan_qc2(eid)
    dl = await dunia_rqc(db, entity_id=eid)   # sakelar PT ini mati → alur lama
    r1 = dl["rolls"]["R1"]
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": dl["so"]["A"]["id"], "return_type": "retur", "submit_now": True,
        "items": [{"product_id": dl["produk"], "quantity_returned": 100, "unit": "yard", "roll_ids": [r1["id"]]}]})
    assert r.status_code == 200, r.text
    rid, nomor = r.json()["id"], r.json()["number"]
    tolak = {"code": "BUKAN_ALUR_QC2", "message": BUKAN_QC2.format(nomor=nomor)}
    r = await klien.post(url(rid, "pickup"), headers=kepala_admin, json={"codes": [r1["roll_no"]], "holder_type": "sales"})
    assert r.status_code == 409 and galat(r) == tolak, r.text
    for aksi, badan in (("return-to-customer", {"codes": [r1["roll_no"]], "note": "uji retur lama"}),
                        ("receipt-log", {"channel": "cetak"})):
        r = await klien.post(url(rid, aksi), headers=kepala_admin, json=badan)
        assert r.status_code == 409 and galat(r) == tolak, (aksi, r.text)
    r = await klien.get(url(rid, "receipt"), headers=kepala_admin)
    assert r.status_code == 409 and galat(r) == tolak, r.text
    r = await klien.post(f"/api/sales-returns/{rid}/journey/scan", headers=kepala_admin,
                         json={"stage": "picked_up", "codes": [r1["roll_no"]], "warehouse_id": dl["gdj"]})
    assert r.status_code == 400, r.text   # tahap qc2 tidak berlaku untuk retur lama
    out = await pindai(klien, kepala_admin, rid, "received", r1["roll_no"], dl["gdj"])   # pindai lama tetap jalan
    ev = out["event"]
    assert ev["doc_no"] == f"{nomor}/TRM-1" and not {"holder", "doc_ref"} & set(ev) and "goods_stage" not in out, out
    doc = await retur(db, rid)
    assert "flow" not in doc and not {"goods_stage", "goods_counts", "goods_rev"} & set(doc), doc
    assert doc["roll_locations"][r1["id"]]["stage"] == "received" and doc["goods_arrived_at"], doc
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "quarantine" and roll["return_intake"]["state"] == "received", roll   # D5 lama


# ═══ U8 — invarian INV-RQC-01 ═══════════════════════════════════════════════════════════════════════════════════════
async def test_RQC3_U8_invarian_tahap_barang(db):
    from services import return_qc2_flow as qflow
    v = vdi()
    assert await v.inv_rqc_01(db) == []
    await db.sales_returns.update_one({"id": BAG["B"]}, {"$set": {"goods_stage": "at_qc"}})
    langgar = await v.inv_rqc_01(db)
    nomor = (await retur(db, BAG["B"]))["number"]
    assert len(langgar) == 1 and nomor in langgar[0], langgar
    assert await qflow.refresh_goods_stage(BAG["B"]) == "with_holder"   # penulis tunggal memperbaiki simpanan
    assert await v.inv_rqc_01(db) == []


# ═══ U9 — roll tertolak dikembalikan, pindah pemegang ═══════════════════════════════════════════════════════════════
async def test_RQC3_U9_roll_tertolak_dan_pindah_pemegang(klien, h_sales, kepala_admin, db, dunia):
    from services import return_journey_service as journey
    from services import return_qc2_flow as qflow
    r1, r2 = dunia["rolls"]["R1"], dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    rid = ret["id"]
    await ambil(klien, h_sales, rid, [r1["roll_no"], r2["roll_no"]])
    r = await klien.post(f"/api/sales-returns/{rid}/roll-decisions", headers=kepala_admin, json={
        "decisions": [{"roll_id": r2["id"], "decision": "reject", "reason": "potongan bukan dari SJ ini"}]})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert qflow.expected_rolls(doc) == [r1["id"]], doc["items"]
    assert (doc["goods_stage"], doc["goods_counts"]) == ("with_holder", {"with_holder": 1}), doc
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "note": "kembalikan roll utuh"})
    assert r.status_code == 400, r.text   # R1 masih diklaim, retur tidak ditolak
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": [r2["roll_no"]], "note": "roll ditolak diantar balik"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["roll_locations"][r2["id"]]["stage"] == "returned_to_customer" and qflow.goods_open(doc), doc
    # Pindah pemegang (dipakai kiriman Task 6): sales → ekspedisi, berdokumen SRH.
    pegang = {"type": "ekspedisi", "name": "JNE", "user_id": "", "manifest_id": "krt_uji"}
    out = await journey.scan(rid, "handover", [r1["roll_no"]], "", "uji", holder=pegang, doc_ref="KRT-UJI-1",
                             sekarang="2026-12-17T03:00:00+00:00")
    ev = out["event"]
    assert (ev["doc_no"], ev["doc_ref"], ev["at"]) == (f"{doc['number']}/SRH-1", "KRT-UJI-1",
                                                      "2026-12-17T03:00:00+00:00"), ev
    doc = await retur(db, rid)
    assert doc["roll_locations"][r1["id"]]["holder"] == pegang and doc["goods_stage"] == "with_holder", doc
    with pytest.raises(ValueError):
        await journey.scan(rid, "handover", [r1["roll_no"]], "", "uji")   # pemegang wajib
    assert await vdi().inv_rqc_01(db) == []


# ═══ U10 — aturan tahap barang (fungsi murni, spec §5.3) ════════════════════════════════════════════════════════════
def test_RQC3_U10_aturan_tahap_barang():
    from services import return_qc2_flow as q

    def ret(status="approved", locs=None, outcomes=None, rejected=(), extra_ids=()):
        ids = ["a", "b", "c", *extra_ids]
        return {"flow": "qc2", "status": status, "roll_locations": locs or {}, "roll_outcomes": outcomes or {},
                "items": [{"roll_ids": ids, "rejected_rolls": [{"roll_id": x} for x in rejected]}]}

    gdj = {"stage": "received", "is_qc_area": False}
    rcm = {"stage": "arrived", "is_qc_area": True}
    dis = {"c": {"outcome": "discount"}}
    # Diskon dikecualikan: a di pemegang, b di area QC → paling belakang = with_holder.
    x = ret(locs={"a": {"stage": "with_holder"}, "b": rcm}, outcomes=dis)
    assert q.expected_rolls(x) == ["a", "b"]
    assert q.compute_goods_stage(x, {}) == ("with_holder", {"with_holder": 1, "at_qc": 1})
    assert q.roll_goods_stage(x, "c", {}) == "not_returning"
    # Nasib diterapkan (done) + hilang → semua akhir, ada done → done.
    x = ret(locs={"a": rcm, "b": {"stage": "lost"}}, outcomes=dis)
    assert q.compute_goods_stage(x, {"a": {"status": "done"}}) == ("done", {"done": 1, "lost": 1})
    assert q.roll_goods_stage(x, "a", {"a": {"status": "pending"}}) == "qc_done"
    # Semua akhir tanpa done → jenis akhir pertama menurut GOODS_TERMINAL (lost sebelum returned_to_customer).
    x = ret(locs={"a": {"stage": "lost"}, "b": {"stage": "returned_to_customer"}}, outcomes=dis)
    assert q.compute_goods_stage(x, {})[0] == "lost"
    # Semua roll Diskon → barang tidak kembali.
    x = ret(outcomes={k: {"outcome": "discount"} for k in "abc"})
    assert q.compute_goods_stage(x, {}) == ("not_returning", {})
    # Retur ditolak tanpa barang dipegang KN = selesai (done); dengan barang di gudang = at_warehouse & terbuka.
    x = ret(status="rejected")
    assert q.compute_goods_stage(x, {}) == ("done", {})
    x = ret(status="cancelled", locs={"b": gdj})
    st, n = q.compute_goods_stage(x, {})
    assert (st, n) == ("at_warehouse", {"at_warehouse": 1})
    assert q.goods_open({**x, "goods_stage": st}) is True
    # Roll tertolak yang masih dipegang KN membuka gerbang walau roll yang ditunggu sudah tuntas.
    x = ret(locs={"a": rcm, "b": rcm, "d": {"stage": "with_holder"}}, outcomes=dis, rejected=("d",))
    assert q.compute_goods_stage(x, {"a": {"status": "done"}, "b": {"status": "done"}}) == ("done", {"done": 2})
    assert q.goods_open({**x, "goods_stage": "done"}) is True
    x["roll_locations"]["d"] = {"stage": "returned_to_customer"}
    assert q.goods_open({**x, "goods_stage": "done"}) is False
    # Draf dan retur lama tidak pernah "terbuka" lewat tahap barang.
    assert q.goods_open({**ret(status="draft"), "goods_stage": "at_customer"}) is False
    assert q.goods_open({"status": "rejected", "items": [], "goods_stage": "at_warehouse"}) is False
    assert q.GOODS_ORDER == ("at_customer", "with_holder", "at_warehouse", "in_transit", "at_qc", "qc_done", "done")
    assert q.GOODS_TERMINAL == ("done", "lost", "returned_to_customer", "not_returning")


# ═══ U11 — roll dalam kiriman saat retur / roll ditolak: dicatat tiba lalu dikembalikan (perbaikan review) ══════════
async def test_RQC3_U11_ditolak_saat_dalam_kiriman(klien, sesi, kepala_admin, db):
    from services import return_qc2_flow as qflow
    d = await dunia_rqc(db)   # dunia baru: roll dunia modul sudah diklaim U9/U6
    h = await sesi(d["sales"])
    r1, b1, b2 = d["rolls"]["R1"], d["rolls"]["B1"], d["rolls"]["B2"]
    kirim = {"to_warehouse_id": d["rcm"], "carrier": "Armada KN"}
    # (a) retur DITOLAK saat R1 dalam kiriman GDJ → RCM.
    [ret] = await buat_qc2(klien, h, d, [{"kode": "R1"}])
    rid = ret["id"]
    await pindai(klien, kepala_admin, rid, "received", r1["roll_no"], d["gdj"])
    await pindai(klien, kepala_admin, rid, "dispatched", r1["roll_no"], d["gdj"], **kirim)
    r = await klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "bukan cacat pabrik"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["goods_stage"] == "in_transit" and qflow.goods_open(doc) is True, doc
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "note": "kembalikan ke toko"})
    assert r.status_code == 409 and galat(r)["code"] == "BARANG_TIDAK_DI_TEMPAT", r.text   # masih di jalan
    out = await pindai(klien, kepala_admin, rid, "arrived", r1["roll_no"], d["rcm"])   # mendarat dulu
    assert out["event"]["doc_no"].endswith("/TBA-1") and out["goods_stage"] == "at_qc", out
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "delivered", roll   # karantina sudah dibalik saat ditolak — tidak ikut dipindah
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "note": "retur ditolak, kain diantar balik"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert (doc["goods_stage"], doc["goods_counts"]) == ("returned_to_customer", {"returned_to_customer": 1}), doc
    assert qflow.goods_open(doc) is False
    # (b) roll DITOLAK PER ROLL saat dalam kiriman (B2); B1 tetap diklaim.
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}, {"kode": "B2"}])
    rid = ret["id"]
    kode = [b1["roll_no"], b2["roll_no"]]
    await pindai(klien, kepala_admin, rid, "received", kode, d["gdj"])
    await pindai(klien, kepala_admin, rid, "dispatched", kode, d["gdj"], **kirim)
    r = await klien.post(f"/api/sales-returns/{rid}/roll-decisions", headers=kepala_admin, json={
        "decisions": [{"roll_id": b2["id"], "decision": "reject", "reason": "bukan roll dari SJ ini"}]})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["goods_stage"] == "in_transit" and qflow.goods_open(doc) is True, doc
    out = await pindai(klien, kepala_admin, rid, "arrived", b2["roll_no"], d["rcm"])   # kode roll tertolak dikenali
    assert out["event"]["roll_ids"] == [b2["id"]], out
    r = await klien.post(url(rid, "return-to-customer"), headers=kepala_admin,
                         json={"codes": [b2["roll_no"]], "note": "roll ditolak diantar balik"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["roll_locations"][b2["id"]]["stage"] == "returned_to_customer", doc["roll_locations"]
    assert (doc["goods_stage"], doc["goods_counts"]) == ("in_transit", {"in_transit": 1}), doc   # B1 masih di jalan
    await pindai(klien, kepala_admin, rid, "arrived", b1["roll_no"], d["rcm"])
    doc = await retur(db, rid)
    assert doc["goods_stage"] == "at_qc" and qflow.goods_open(doc) is True, doc
    assert await vdi().inv_rqc_01(db) == []


# ═══ U12 — pagar pemilik retur di endpoint /qc2 (perbaikan review) ══════════════════════════════════════════════════
async def test_RQC3_U12_sales_lain_tidak_bisa(klien, akun, sesi, db, dunia):
    rid = BAG["A"]   # retur Toko Sari (milik sales uji), sudah punya kejadian AMB
    lain = await sesi(await akun("sales"))   # sales lain di PT yang sama, bukan pemilik pesanan
    nomor = (await retur(db, rid))["number"]
    langkah = [("get", "receipt", None), ("post", "receipt-log", {"channel": "wa"}),
               ("post", "pickup", {"codes": [dunia["rolls"]["R1"]["roll_no"]], "holder_type": "sales"}),
               ("post", "return-to-customer", {"codes": [dunia["rolls"]["R1"]["roll_no"]], "note": "uji sales lain"})]
    sebelum = await retur(db, rid)
    for cara, aksi, badan in langkah:
        r = await (klien.get(url(rid, aksi), headers=lain) if cara == "get"
                   else klien.post(url(rid, aksi), headers=lain, json=badan))
        assert r.status_code == 403, (aksi, r.text)
        assert r.json()["detail"] == f"Retur {nomor} bukan atas pesanan Anda.", (aksi, r.text)
        assert "Toko Sari" not in r.text and "6281234567890" not in r.text, (aksi, r.text)
    sesudah = await retur(db, rid)
    assert sesudah["receipt_log"] == sebelum["receipt_log"] and sesudah["journey_events"] == sebelum["journey_events"]
    gudang = await sesi(await akun("warehouse"))   # peran gudang: wms.scan, cakupan "semua"
    r = await klien.get(url(rid, "receipt"), headers=gudang)
    assert r.status_code == 200 and r.json()["customer_name"] == "Toko Sari", r.text
    r = await klien.post(url(rid, "receipt-log"), headers=gudang, json={"channel": "cetak"})
    assert r.status_code == 200, r.text
    assert (await retur(db, rid))["receipt_log"][-1]["channel"] == "cetak"
