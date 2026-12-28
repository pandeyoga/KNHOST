"""RQC-T2 — putusan boleh retur qc2 (tanda hangtag/label, perkiraan disetujui) + jalur lama ditutup untuk qc2.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(2), §6.1, §11 (M1, M3, M6), §12.
Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar `returns.alur_dua_tahap` nyala): Toko Sari — SO A: R1 100 yd,
R2 80 yd; SO B: B1 10 yd, B2 10 yd. Retur lama (U7) dibangun di PT uji lain yang sakelarnya mati.

Hitung tangan:
  U2  R2 panjang Surat Jalan 80 yd, perkiraan sales 50 → pemutus 45 (0 < 45 ≤ 80) → klaim roll 45, baris 45 (satu
      roll), riwayat {from 50, to 45}. 81 > 80 dan 0 ≤ 0 → di luar batas; dokumen tetap 50.
  U3  R1 utuh (panjang SJ 100, tanpa perkiraan) → override 90 ditolak walau 90 ≤ 100: hanya roll dipotong yang
      perkiraannya bisa diubah. Setujui tanpa override → klaim tetap 100.
  U7  retur lama R1 100 yd: override 90 diabaikan (kode qc2 tidak tersentuh) → klaim tetap 100.
"""
import json
from typing import Any, Dict

import pytest

from pembantu import pt_uji
from pembantu_rqc import KSC, buat_qc2, dunia_rqc, matikan_qc2, nyalakan_qc2, setujui
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

#: id retur yang dipakai uji lanjutan (U5, U6, U8 ← U1, U4)
BAG: Dict[str, str] = {}
PESAN_TANDA = ('Ada roll tanpa hangtag atau label ({rolls}). Centang "Sudah saya periksa" dan tulis catatan sebelum '
               'menyetujui.')
PESAN_PERKIRAAN = ("Perkiraan panjang {roll} harus lebih dari 0 dan tidak lebih dari {maks} yard "
                   "(panjang di Surat Jalan).")
JALUR_LAIN = "Retur {nomor} memakai alur pemeriksaan dua tahap: {petunjuk}"


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


def galat(r) -> Dict[str, Any]:
    d = r.json().get("detail")
    assert isinstance(d, dict), r.text
    return d


def setuju(rid: str) -> str:
    return f"/api/sales-returns/{rid}/approve"


# ═══ U1 — roll bertanda wajib diperiksa pemutus ═════════════════════════════════════════════════════════════════════
async def test_RQC2_U1_tanda_wajib_diperiksa(klien, h_sales, kepala_admin, db, dunia):
    r1 = dunia["rolls"]["R1"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R1", "hangtag_ok": False}])
    assert ret["status"] == "pending_approval" and ret["flow"] == "qc2", ret
    tolak = {"code": "TANDA_BELUM_DIPERIKSA", "message": PESAN_TANDA.format(rolls=r1["roll_no"])}
    for badan in ({"notes": "uji"},                                                      # tanpa centang
                  {"notes": "uji", "ack_flags": False, "ack_note": "hangtag lepas, kain baik"},
                  {"notes": "uji", "ack_flags": True, "ack_note": "  ok  "},              # catatan < 5 huruf
                  {"notes": "uji", "ack_flags": True, "ack_note": "    "}):
        r = await klien.post(setuju(ret["id"]), headers=kepala_admin, json=badan)
        assert r.status_code == 400 and galat(r) == tolak, (badan, r.text)
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    assert doc["status"] == "pending_approval" and "approval_ack" not in doc, doc
    assert "ongkir_bearer_locked" not in doc, doc
    out = await setujui(klien, kepala_admin, ret["id"], ack_flags=True, ack_note="  hangtag lepas, kain baik ")
    assert out["status"] == "approved", out
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    ack = doc["approval_ack"]
    assert ack["flags"] == [{"roll_id": r1["id"], "roll_no": r1["roll_no"], "hangtag_missing": True,
                             "label_missing": False}], ack
    assert ack["flags"][0]["hangtag_missing"] is True
    assert ack["note"] == "hangtag lepas, kain baik" and ack["by_id"] and ack["by"] and ack["at"], ack
    assert "estimate_history" not in doc and doc["items"][0]["roll_qtys"][r1["id"]] == 100, doc
    BAG["ret_U1"] = ret["id"]


# ═══ U2 — perkiraan roll dipotong diubah pemutus ════════════════════════════════════════════════════════════════════
async def test_RQC2_U2_perkiraan_diubah_pemutus(klien, h_sales, kepala_admin, db, dunia):
    r2 = dunia["rolls"]["R2"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "R2", "cut": True, "est": 50}])
    batas = {"code": "PERKIRAAN_DI_LUAR_BATAS", "message": PESAN_PERKIRAAN.format(roll=r2["roll_no"], maks=80)}
    for x in (81, 0, -5):
        r = await klien.post(setuju(ret["id"]), headers=kepala_admin,
                             json={"notes": "uji", "roll_qty_overrides": {r2["id"]: x}})
        assert r.status_code == 400 and galat(r) == batas, (x, r.text)
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    assert doc["status"] == "pending_approval" and doc["items"][0]["roll_qtys"][r2["id"]] == 50, doc
    assert "estimate_history" not in doc, doc
    await setujui(klien, kepala_admin, ret["id"], roll_qty_overrides={r2["id"]: 45})
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    it = doc["items"][0]
    assert doc["status"] == "approved", doc
    assert it["roll_qtys"][r2["id"]] == 45 and it["quantity_returned"] == 45, it
    assert it["roll_details"][r2["id"]]["est_length"] == 45 and it["roll_details"][r2["id"]]["shipped_qty"] == 80, it
    hist = doc["estimate_history"]
    assert [{k: h[k] for k in ("roll_id", "from", "to")} for h in hist] == [{"roll_id": r2["id"], "from": 50, "to": 45}]
    assert hist[0]["by"] and hist[0]["at"] and "note" in hist[0], hist
    assert "approval_ack" not in doc, doc   # tanpa tanda hangtag/label → tidak ada centang


# ═══ U3 — override roll utuh ditolak ════════════════════════════════════════════════════════════════════════════════
async def test_RQC2_U3_override_roll_utuh_ditolak(klien, sesi, kepala_admin, db):
    d3 = await dunia_rqc(db)   # dunia segar: R1 dunia modul sudah diklaim U1
    r1, r2 = d3["rolls"]["R1"], d3["rolls"]["R2"]
    [ret] = await buat_qc2(klien, await sesi(d3["sales"]), d3, [{"kode": "R1"}])
    r = await klien.post(setuju(ret["id"]), headers=kepala_admin,
                         json={"notes": "uji", "roll_qty_overrides": {r1["id"]: 90}})
    assert r.status_code == 400 and galat(r) == {
        "code": "PERKIRAAN_DI_LUAR_BATAS", "message": PESAN_PERKIRAAN.format(roll=r1["roll_no"], maks=100)}, r.text
    # Roll yang bukan klaim retur ini juga ditolak (teks biasa, sama dengan keputusan per roll).
    r = await klien.post(setuju(ret["id"]), headers=kepala_admin,
                         json={"notes": "uji", "roll_qty_overrides": {r2["id"]: 40}})
    assert r.status_code == 400 and "tidak termasuk klaim retur ini" in r.json()["detail"], r.text
    doc = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0})
    assert doc["status"] == "pending_approval" and doc["items"][0]["roll_qtys"][r1["id"]] == 100, doc
    assert "ongkir_bearer_locked" not in doc and "estimate_history" not in doc, doc
    out = await setujui(klien, kepala_admin, ret["id"])
    assert out["status"] == "approved" and out["items"][0]["roll_qtys"][r1["id"]] == 100, out


# ═══ U4 — sales tidak bisa memutus; peran kustom pemegang approve bisa ═════════════════════════════════════════════
async def test_RQC2_U4_sales_tidak_bisa_memutus(klien, h_sales, akun, sesi, peran_tanpa_acuan, db, dunia):
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "B1"}])
    r = await klien.post(setuju(ret["id"]), headers=h_sales, json={"notes": "uji"})
    assert r.status_code == 403, r.text
    assert (await db.sales_returns.find_one({"id": ret["id"]}))["status"] == "pending_approval"
    peran = await peran_tanpa_acuan({"sales_return": ["view", "approve"]})
    out = await setujui(klien, await sesi(await akun(peran)), ret["id"])
    assert out["status"] == "approved", out
    BAG["ret_U4"] = ret["id"]


# ═══ U5 — penanggung ongkir terkunci sejak disetujui ════════════════════════════════════════════════════════════════
async def test_RQC2_U5_penanggung_ongkir_terkunci(db):
    for kunci in ("ret_U1", "ret_U4"):
        doc = await db.sales_returns.find_one({"id": BAG[kunci]}, {"_id": 0})
        assert doc["status"] == "approved" and doc["ongkir_bearer_locked"] is True, doc


# ═══ U6 — endpoint alur lama menolak retur qc2 ══════════════════════════════════════════════════════════════════════
async def test_RQC2_U6_jalur_lama_tertutup_untuk_qc2(klien, kepala_admin, db):
    rid = BAG["ret_U1"]
    nomor = (await db.sales_returns.find_one({"id": rid}))["number"]
    uang = "uang diproses di Penyelesaian per roll (Finance)"
    kirim = "pengiriman lewat Kiriman ke Rancamalang"
    nasib = "lepas karantina lewat Terapkan nasib di panel Nasib barang sesudah QC Rancamalang"
    kasus = [("post", "settle", {"outcome": "refund"}, uang), ("post", "settle-preview", {"outcome": "refund"}, uang),
             ("post", "quarantine/release", {}, nasib), ("put", "return-shipment", {"method": "pickup_fleet"}, kirim),
             ("post", "milestone", {"milestone": "goods_arrived"}, kirim)]
    for cara, jalur, badan, petunjuk in kasus:
        r = await getattr(klien, cara)(f"/api/sales-returns/{rid}/{jalur}", headers=kepala_admin,
                                        **({"json": badan} if badan is not None else {}))
        assert r.status_code == 409 and galat(r) == {
            "code": "ALUR_QC2_JALUR_LAIN", "message": JALUR_LAIN.format(nomor=nomor, petunjuk=petunjuk)}, (jalur, r.text)
    for jalur in ("inspect/start", "inspect/complete"):   # PP-02 — QC di dokumen retur ditutup untuk semua retur; hanya SPK Inspeksi
        r = await klien.post(f"/api/sales-returns/{rid}/{jalur}", headers=kepala_admin, json={})
        assert r.status_code == 410 and "SPK Inspeksi" in r.json()["detail"], r.text
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert doc["status"] == "approved" and not doc.get("goods_arrived_at") and not doc.get("return_shipment"), doc


# ═══ U7 — retur lama tidak berubah (M1, M6) ═════════════════════════════════════════════════════════════════════════
async def test_RQC2_U7_retur_lama_tidak_berubah(klien, kepala_admin, db, dunia):
    from services import return_logistics_service as rl
    from services import return_qc2_flow as qflow
    eid = await pt_uji("RQC2L")
    await matikan_qc2(eid)
    dl = await dunia_rqc(db, entity_id=eid)   # sakelar PT ini mati → alur lama
    r1 = dl["rolls"]["R1"]
    r = await klien.post("/api/sales-returns", headers=kepala_admin, json={
        "order_id": dl["so"]["A"]["id"], "return_type": "retur", "submit_now": True,
        "items": [{"product_id": dl["produk"], "quantity_returned": 100, "unit": "yard", "roll_ids": [r1["id"]]}]})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    out = await setujui(klien, kepala_admin, rid, roll_qty_overrides={r1["id"]: 90})   # diabaikan untuk retur lama
    assert out["status"] == "approved", out
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert "flow" not in doc and doc["items"][0]["roll_qtys"][r1["id"]] == 100, doc
    assert not {"approval_ack", "estimate_history", "ongkir_bearer_locked"} & set(doc), doc
    r = await klien.post(f"/api/sales-returns/{rid}/settle", headers=kepala_admin, json={"outcome": "refund"})
    assert r.status_code == 400 and r.json()["detail"] == (
        "Keputusan akhir (refund / saldo pelanggan / nego) baru bisa diambil sesudah QC selesai. "
        "Status retur sekarang: approved."), r.text
    r = await klien.post(f"/api/sales-returns/{rid}/inspect/start", headers=kepala_admin)
    assert r.status_code == 410, r.text   # PP-02 — diperiksa lewat SPK; SPK-nya menolak selama barangnya belum diterima
    spk = await spk_retur(rid)
    from services.entity_lifecycle_service import invalidate_status_cache
    invalidate_status_cache()   # PT uji baru lahir; daftar status PT di memori belum mengenalnya
    di_pt = {**kepala_admin, "X-Entity-Id": eid}
    await tugaskan(klien, di_pt, spk["id"])
    r = await isi_baris(klien, di_pt, spk["id"], r1["id"], grade="A")
    assert r.status_code == 400 and "terima" in r.text, r.text
    assert qflow.tolak_jalur_lama(doc, qflow.PETUNJUK_UANG) is None
    biaya = await rl.save(doc, [{"type": "qc_trip", "mode": "own_fleet", "bearer": "company", "amount": 0}],
                          {"name": "uji"}, True)
    assert [c["type"] for c in biaya["costs"]] == ["qc_trip"], biaya


# ═══ U8 — biaya logistik per retur untuk qc2 ════════════════════════════════════════════════════════════════════════
async def test_RQC2_U8_logistik_per_retur_qc2(klien, kepala_admin, db):
    from services import return_logistics_service as rl
    rid = BAG["ret_U4"]
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    for jenis in ("qc_trip", "customer_return"):
        with pytest.raises(ValueError) as e:
            await rl.save(ret, [{"type": jenis, "mode": "third_party", "bearer": "company", "amount": 150_000}],
                          {"name": "uji"}, True)
        assert "Kiriman ke Rancamalang" in str(e.value) and ret["number"] in str(e.value), str(e.value)
    assert not (await db.sales_returns.find_one({"id": rid}, {"_id": 0})).get("logistics_costs")
    assert await db.journal_entries.count_documents({"source_type": "return_logistics", "ref.return_id": rid}) == 0
    r = await klien.put(f"/api/sales-returns/{rid}/logistics", headers=kepala_admin, json={"costs": [
        {"type": "qc_trip", "mode": "third_party", "bearer": "company", "amount": 150_000}]})
    assert r.status_code == 400 and "Kiriman ke Rancamalang" in json.dumps(r.json()), r.text
    # Kirim barang pengganti tetap dicatat per retur.
    biaya = await rl.save(ret, [{"type": "replacement_shipping", "mode": "own_fleet", "bearer": "company",
                                 "amount": 0}], {"name": "uji"}, True)
    assert [c["type"] for c in biaya["costs"]] == ["replacement_shipping"], biaya
