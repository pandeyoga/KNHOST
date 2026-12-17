"""RQC-T6 — kiriman retur ke Rancamalang (manifes `KRT-`), biaya dibagi per roll, penanggung ongkir dari alasan keluhan,
ongkir tanggungan pelanggan dipotong dari pengembalian.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §2 (RQ-3c, RQ-3d, RQ-3f), §5.5(3)–(4), §6.1,
§6.2, §6.3, §7, §8, §12, §14 P9–P12. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar `returns.alur_dua_tahap` nyala;
SO lunas PPN 11 %, harga neto 50.000/yd, potret HPP Surat Jalan 30.000/yd).

Keadaan bersambung (fixture `gudang`): retur A (R1 utuh 100 yd, alasan `warna_beda` → KN) dan retur B (B1 + B2 @ 10 yd,
alasan `salah_pesan` → pelanggan) disetujui, diambil sales, dan diterima di GDJ; uang keduanya BELUM diproses. Urutan:
U1, U2, U9, U10, U3, U4, U5.

Hitung tangan (spec §7):
  U1  300.000 × 1/3 = 100.000 (A) dan × 2/3 = 200.000 (B). 100.000 / 3 = 33.333,33 × 3 = 99.999,99 → sisa 0,01 ke retur
      roll terbanyak, seri → id terkecil (A) → 33.333,34 · 33.333,33 · 33.333,33. 10 / 6 roll = 1,6667 → 1,67 × 3 + 5,00
      = 10,01 → kelebihan 0,01 dikurangkan dari retur roll terbanyak (D 3 roll) → 4,99.
  U5  biaya 300.000 tanpa PPN → Dr 6-4500 300.000 / Cr kas kecil 300.000; per roll 100.000 → A 100.000 (KN),
      B 200.000 (pelanggan, `terbuka`). Finance retur B Store Credit: DPP 20 × 50.000 = 1.000.000; PPN 110.000; nota
      1.110.000; SO lunas → seluruhnya saldo, dipotong ongkir 200.000 → Cr 2-1450 910.000 + Cr 4-9000 200.000 /
      Dr 4-1000 1.000.000 + Dr 2-1200 110.000; HPP balik 20 × 30.000 = 600.000 (B1, B2 sudah di karantina RCM) Dr 1-1300 /
      Cr 5-1000. Saldo pelanggan +910.000.
Biaya sesudah uang diproses, ubah biaya, ongkir melebihi pengembalian, pembalikan, migrasi alasan, kontrak posting & izin:
`test_RQC6_kiriman_ongkir_b.py`.
"""
import asyncio
from typing import Any, Dict

import pytest

from pembantu import jurnal_dari
from pembantu_rqc import (KIRIMAN, KSC, akun_jurnal, ambil, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis,
                          nyalakan_qc2, pindai, proses_uang, retur_lama_diperiksa, setujui, uid, vdi)

#: id yang dipakai uji lanjutan
BAG: Dict[str, Any] = {}
BUKAN_QC2 = "Retur {nomor} memakai alur lama — langkah ini hanya untuk retur pemeriksaan dua tahap."
TUJUAN = {"code": "TUJUAN_BUKAN_AREA_QC", "message": "Gudang tujuan harus area QC retur (Gedung Retur Rancamalang)."}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture(scope="module")
async def gudang(klien, h_sales, kepala_admin, dunia):
    """Retur A (R1, `warna_beda`) dan retur B (B1 + B2, `salah_pesan`) disetujui, diambil sales, diterima di GDJ."""
    out: Dict[str, str] = {}
    for nama, kode, alasan in (("A", ["R1"], "warna_beda"), ("B", ["B1", "B2"], "salah_pesan")):
        [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode], complaint_code=alasan)
        await setujui(klien, kepala_admin, ret["id"])
        nos = [dunia["rolls"][k]["roll_no"] for k in kode]
        await ambil(klien, h_sales, ret["id"], nos)
        await pindai(klien, kepala_admin, ret["id"], "received", nos, dunia["gdj"])
        out[nama] = ret["id"]
    return out


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def kiriman_db(db, mid: str) -> Dict[str, Any]:
    return await db.return_manifests.find_one({"id": mid}, {"_id": 0})


# ═══ U1 — biaya dibagi per roll, sisa sen ke retur roll terbanyak (P11) ═════════════════════════════════════════════
def test_RQC6_U1_bagi_per_roll():
    from services.return_manifest_service import split_by_rolls
    assert split_by_rolls(300_000, {"A": 1, "B": 2}) == {"A": 100_000, "B": 200_000}
    bagi = split_by_rolls(100_000, {"A": 1, "B": 1, "C": 1})
    assert bagi == {"A": 33_333.34, "B": 33_333.33, "C": 33_333.33} and round(sum(bagi.values()), 2) == 100_000
    assert split_by_rolls(100_000, {"C": 1, "B": 1, "A": 1}) == bagi   # urutan masukan tidak berpengaruh
    bagi = split_by_rolls(10, {"A": 1, "B": 1, "C": 1, "D": 3})
    assert bagi == {"A": 1.67, "B": 1.67, "C": 1.67, "D": 4.99} and round(sum(bagi.values()), 2) == 10
    assert split_by_rolls(0, {"A": 2}) == {"A": 0} and split_by_rolls(500, {}) == {}


# ═══ U2 — penanggung ongkir dipotret dari master alasan keluhan, dikunci saat disetujui (RQ-3c, D3) ════════════════
async def test_RQC6_U2_penanggung_dari_alasan(klien, h_sales, kepala_admin, db, dunia, gudang):
    from services import master_registry as mr
    from services import return_qc2_ongkir as ong
    a, b = await retur(db, gudang["A"]), await retur(db, gudang["B"])
    assert (b["complaint_code"], b["ongkir_bearer"], b["ongkir_bearer_locked"]) == ("salah_pesan", "pelanggan", True), b
    assert (a["complaint_code"], a["ongkir_bearer"]) == ("warna_beda", "kn"), a
    meta = await mr.complaint_reason_meta("salah_pesan", KSC)
    assert (meta["label"], meta["ongkir_ditanggung"], meta["claimable"], meta["needs_inspection"]) == (
        "Salah pesan (alasan pelanggan)", "pelanggan", False, False), meta
    opsi = {o["value"]: o for o in await mr.complaint_reason_options(KSC)}
    assert (opsi["salah_pesan"]["ongkir_ditanggung"], opsi["warna_beda"]["ongkir_ditanggung"]) == ("pelanggan", "kn")
    # baris master tanpa field `ongkir_ditanggung` → KN (lapisan PT lain: master ent_ksc tetap benih)
    pt = "ent_rqc6_master"
    await db.complaint_reasons.insert_one({"id": uid("creas"), "code": "bau_apek", "name": "Bau apek", "entity_id": pt,
                                           "active": True, "seq": 95})
    mr.invalidate("complaint-reasons")
    try:
        assert await ong.bearer_for("bau_apek", pt) == "kn"
        assert await ong.bearer_for("", KSC) == "kn" and await ong.bearer_for("tidak_ada", KSC) == "kn"
    finally:
        await db.complaint_reasons.delete_many({"entity_id": pt})
        mr.invalidate("complaint-reasons")
    # retur terkunci (sudah disetujui) → alasan diubah ke `salah_pesan` → penanggung tetap KN
    r = await klien.post(f"/api/sales-returns/{gudang['A']}/complaint", headers=kepala_admin,
                         json={"complaint_code": "salah_pesan", "complaint_note": "uji RQC6"})
    assert r.status_code == 200, r.text
    a = await retur(db, gudang["A"])
    assert (a["complaint_code"], a["ongkir_bearer"]) == ("salah_pesan", "kn"), a
    # CARRY T2: kunci tertulis tetapi persetujuan gagal (masih `pending_approval`) → kunci belum berlaku → dipotret ulang
    [c] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R2"}])
    assert (await retur(db, c["id"]))["ongkir_bearer"] == "kn"
    await db.sales_returns.update_one({"id": c["id"]}, {"$set": {"ongkir_bearer_locked": True}})
    r = await klien.post(f"/api/sales-returns/{c['id']}/complaint", headers=kepala_admin,
                         json={"complaint_code": "salah_pesan", "complaint_note": "uji RQC6"})
    assert r.status_code == 200, r.text
    assert (await retur(db, c["id"]))["ongkir_bearer"] == "pelanggan"


# ═══ U9 — tujuan kiriman wajib area QC retur ════════════════════════════════════════════════════════════════════════
async def test_RQC6_U9_tujuan_bukan_area_qc(klien, kepala_admin, db, dunia):
    n = await db.return_manifests.count_documents({})
    r = await klien.post(KIRIMAN, headers=kepala_admin, json={
        "origin": {"kind": "gudang", "warehouse_id": dunia["gdj"]}, "destination_warehouse_id": dunia["gdj"],
        "mode": "third_party", "carrier": "JNE"})
    assert r.status_code == 400 and r.json()["detail"] == TUJUAN, r.text
    assert await db.return_manifests.count_documents({}) == n


# ═══ U10 — roll retur alur lama tidak bisa masuk kiriman ════════════════════════════════════════════════════════════
async def test_RQC6_U10_retur_lama_tidak_bisa_masuk(klien, kepala_admin, db, dunia):
    sr = await retur_lama_diperiksa(db, dunia)   # RX (Toko Lain) diterima di GDJ, alur lama
    m = await buat_kiriman(klien, kepala_admin, dunia, [])
    assert (m["status"], m["rolls"], m["origin"]["kind"]) == ("draft", [], "gudang"), m
    r = await klien.post(f"{KIRIMAN}/{m['id']}/rolls", headers=kepala_admin,
                         json={"codes": [dunia["rolls"]["RX"]["roll_no"]]})
    lama = await retur(db, sr)
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "BUKAN_ALUR_QC2", "message": BUKAN_QC2.format(nomor=lama["number"])}, r.text
    assert not lama.get("manifest_rolls") and (await kiriman_db(db, m["id"]))["rolls"] == []


# ═══ U3 — satu roll hanya di satu kiriman terbuka (CAS `manifest_rolls.<roll>`) ═════════════════════════════════════
async def test_RQC6_U3_satu_roll_satu_kiriman(klien, kepala_admin, db, dunia, gudang, monkeypatch):
    from services import return_manifest_service as rms
    r1 = dunia["rolls"]["R1"]
    m1 = await buat_kiriman(klien, kepala_admin, dunia, [])
    m2 = await buat_kiriman(klien, kepala_admin, dunia, [])
    asli, tiba, lepas = rms._kunci_roll, [], asyncio.Event()

    async def _sela(*a, **kw):   # kedua permintaan lolos pemeriksaan dulu, baru sama-sama mencoba kunci roll
        tiba.append(1)
        if len(tiba) == 2:
            lepas.set()
        await asyncio.wait_for(lepas.wait(), 5)
        return await asli(*a, **kw)

    monkeypatch.setattr(rms, "_kunci_roll", _sela)
    hasil = await asyncio.gather(*(klien.post(f"{KIRIMAN}/{m['id']}/rolls", headers=kepala_admin,
                                              json={"codes": [r1["roll_no"]]}) for m in (m1, m2)))
    assert sorted(x.status_code for x in hasil) == [200, 409], [x.text for x in hasil]
    menang, kalah = (m1, m2) if hasil[0].status_code == 200 else (m2, m1)
    galat = next(x for x in hasil if x.status_code == 409).json()["detail"]
    assert galat == {"code": "ROLL_SUDAH_DI_KIRIMAN",
                     "message": f"Roll {r1['roll_no']} sudah masuk kiriman {menang['number']}."}, galat
    assert (await retur(db, gudang["A"]))["manifest_rolls"] == {
        r1["id"]: {"manifest_id": menang["id"], "number": menang["number"]}}
    dm, dk = await kiriman_db(db, menang["id"]), await kiriman_db(db, kalah["id"])
    assert [x["roll_id"] for x in dm["rolls"]] == [r1["id"]] and dk["rolls"] == [], (dm, dk)
    assert "saga_lock" not in dm and "saga_lock" not in dk
    monkeypatch.setattr(rms, "_kunci_roll", asli)
    r = await klien.post(f"{KIRIMAN}/{kalah['id']}/rolls", headers=kepala_admin, json={"codes": [r1["roll_no"]]})
    assert r.status_code == 409 and r.json()["detail"] == galat, r.text   # sesudahnya: pemeriksaan biasa
    # pembatalan kiriman draf melepas kunci roll
    r = await klien.post(f"{KIRIMAN}/{menang['id']}/cancel", headers=kepala_admin, json={"reason": "uji"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    r = await klien.post(f"{KIRIMAN}/{menang['id']}/cancel", headers=kepala_admin, json={"reason": "uji serentak"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert not (await retur(db, gudang["A"])).get("manifest_rolls")


# ═══ U4 — berangkat (SJ dari gudang) dan tiba bertahap di Rancamalang ═══════════════════════════════════════════════
async def test_RQC6_U4_berangkat_dan_tiba(klien, kepala_admin, db, dunia, gudang):
    r1, b1, b2 = (dunia["rolls"][k] for k in ("R1", "B1", "B2"))
    m = await buat_kiriman(klien, kepala_admin, dunia, ["R1", "B1", "B2"], tracking_no="JNE-RQC6")
    assert m["number"].startswith("KSC/KRT-") and m["status"] == "draft", m
    assert [(x["roll_id"], x["return_id"]) for x in m["rolls"]] == [
        (r1["id"], gudang["A"]), (b1["id"], gudang["B"]), (b2["id"], gudang["B"])], m["rolls"]
    kunci = {"manifest_id": m["id"], "number": m["number"]}
    assert (await retur(db, gudang["B"]))["manifest_rolls"] == {b1["id"]: kunci, b2["id"]: kunci}
    # roll di kiriman terbuka tidak bisa berangkat lewat pindai lepas (hanya lewat kirimannya)
    r = await klien.post(f"/api/sales-returns/{gudang['A']}/journey/scan", headers=kepala_admin, json={
        "stage": "dispatched", "codes": [r1["roll_no"]], "warehouse_id": dunia["gdj"], "to_warehouse_id": dunia["rcm"]})
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "ROLL_SUDAH_DI_KIRIMAN", "message": f"Roll {r1['roll_no']} sudah masuk kiriman {m['number']}."}, r.text
    # hapus roll dari draf → kuncinya lepas → isi lagi
    r = await klien.delete(f"{KIRIMAN}/{m['id']}/rolls/{b2['id']}", headers=kepala_admin)
    assert r.status_code == 200 and [x["roll_id"] for x in r.json()["rolls"]] == [r1["id"], b1["id"]], r.text
    assert (await retur(db, gudang["B"]))["manifest_rolls"] == {b1["id"]: kunci}
    r = await klien.post(f"{KIRIMAN}/{m['id']}/rolls", headers=kepala_admin, json={"codes": [f"Roll {b2['roll_no']}"]})
    assert r.status_code == 200 and len(r.json()["rolls"]) == 3, r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200 and r.json()["status"] == "dispatched", r.text
    a = await retur(db, gudang["A"])
    loc, ev = a["roll_locations"][r1["id"]], a["journey_events"][-1]
    assert (loc["stage"], loc["from_warehouse_id"], loc["to_warehouse_id"], loc["doc_ref"]) == (
        "in_transit", dunia["gdj"], dunia["rcm"], m["number"]), loc
    assert (ev["stage"], ev["carrier"], ev["doc_ref"], a["goods_stage"]) == (
        "dispatched", "JNE", m["number"], "in_transit"), ev
    r = await klien.delete(f"{KIRIMAN}/{m['id']}/rolls/{r1['id']}", headers=kepala_admin)
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "KIRIMAN_TIDAK_BISA_DIUBAH",
        "message": f"Kiriman {m['number']} sudah berangkat — roll tidak bisa ditambah/dihapus."}, r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "warehouse_id": dunia["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "partially_arrived", r.text
    a = await retur(db, gudang["A"])
    loc = a["roll_locations"][r1["id"]]
    assert (loc["stage"], loc["warehouse_id"], loc["is_qc_area"], loc["doc_ref"]) == (
        "arrived", dunia["rcm"], True, m["number"]), loc
    assert a["goods_stage"] == "at_qc" and not a.get("manifest_rolls"), a
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert (roll["status"], roll["warehouse_id"]) == ("quarantine", dunia["rcm"]), roll   # karantina ikut pindah
    b = await retur(db, gudang["B"])
    assert set(b["manifest_rolls"]) == {b1["id"], b2["id"]} and b["goods_stage"] == "in_transit", b
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [b1["roll_no"], b2["roll_no"]], "warehouse_id": dunia["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "arrived", r.text
    b = await retur(db, gudang["B"])
    assert b["goods_stage"] == "at_qc" and not b.get("manifest_rolls"), b
    assert all(x["arrived_at"] for x in (await kiriman_db(db, m["id"]))["rolls"])
    assert await vdi().inv_rqc_01(db) == []
    BAG["m"] = m["id"]


# ═══ U5 — biaya kiriman dijurnal sekali, dibagi per roll; ongkir pelanggan dipotong dari pengembalian ═══════════════
async def test_RQC6_U5_biaya_dan_potong(klien, kepala_admin, db, dunia, gudang):
    from services import return_logistics_service as rl
    from services import return_qc2_ongkir as ong
    from services import store_credit_service as sc
    b1, b2 = dunia["rolls"]["B1"]["id"], dunia["rolls"]["B2"]["id"]
    kk = next(a["code"] for a in await rl.pay_accounts(KSC) if "kecil" in a["name"].lower())
    mid = BAG["m"]
    r = await klien.put(f"{KIRIMAN}/{mid}/cost", headers=kepala_admin,
                        json={"amount": 300_000, "vat_amount": 0, "pay_account_code": kk})
    assert r.status_code == 200, r.text
    m = r.json()
    assert (m["cost"]["amount"], m["cost"]["rev"], m["cost"]["pay_account_code"], m["gl_status"]) == (
        300_000, 1, kk, "posted"), m
    assert sorted((x["return_id"], x["rolls"], x["amount"], x["bearer"]) for x in m["allocations"]) == sorted([
        (gudang["A"], 1, 100_000, "kn"), (gudang["B"], 2, 200_000, "pelanggan")]), m["allocations"]
    [je] = await jurnal_dari("return_manifest", f"{mid}:1")
    assert akun_jurnal(je) == {"6-4500": (300_000, 0), kk: (0, 300_000)}, je
    assert m["journal_entry_id"] == je["id"] and "saga_lock" not in m
    assert not (await retur(db, gudang["A"])).get("ongkir_pelanggan")   # bagian KN: bahan draf klaim (Task 9)
    [e] = (await retur(db, gudang["B"]))["ongkir_pelanggan"]
    assert (e["id"], e["manifest_id"], e["manifest_number"], e["amount"], e["status"]) == (
        f"{mid}:{gudang['B']}", mid, m["number"], 200_000, "terbuka"), e
    keputusan = [{"roll_id": b1, "outcome": "store_credit"}, {"roll_id": b2, "outcome": "store_credit"}]
    r = await klien.post(f"/api/sales-returns/{gudang['B']}/roll-settlement/preview", headers=kepala_admin,
                         json={"rolls": keputusan})
    assert r.status_code == 200, r.text
    bagian = {x["kind"]: x for x in r.json()["split"]}
    assert bagian["ongkir"] == {"kind": "ongkir", "label": "Dipotong ongkir retur (ditanggung pelanggan)",
                                "amount": 200_000}, bagian
    assert bagian["store_credit"]["amount"] == 910_000 and "cash" not in bagian, bagian
    saldo0 = await sc.balance(dunia["sari"]["id"], KSC)
    r = await proses_uang(klien, kepala_admin, gudang["B"], {b1: "store_credit", b2: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, gudang["B"])
    sid = doc["settlements"][0]["id"]
    [je] = await jurnal_dari("sales_return", f"{gudang['B']}:{sid}")
    assert akun_jurnal(je) == {"4-1000": (1_000_000, 0), "2-1200": (110_000, 0), "2-1450": (0, 910_000),
                               "4-9000": (0, 200_000), "1-1300": (600_000, 0), "5-1000": (0, 600_000)}, je
    [cn] = await db.credit_notes.find({"return_id": gudang["B"]}, {"_id": 0}).to_list(5)
    assert (cn["gross_amount"], cn["excess_amount"], cn["gl_status"]) == (1_110_000, 910_000, "posted"), cn
    assert round(await sc.balance(dunia["sari"]["id"], KSC) - saldo0, 2) == 910_000
    [e] = doc["ongkir_pelanggan"]
    assert (e["status"], e["amount"], e["settlement_id"]) == ("dipotong", 200_000, sid), e
    assert ong.open_amount(doc) == 0 and doc["status"] == "credit_settled", doc["status"]   # tidak dipotong dua kali
