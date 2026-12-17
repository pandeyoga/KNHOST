"""RQC-T4 (perbaikan review) — penilaian nilai dalam perjalanan SEKALI, roll Diskon yang dipegang KN bisa dikembalikan,
akun Persediaan Retur Dalam Perjalanan terpisah dari persediaan.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §3 (anti-sasaran: buku besar persediaan ≠
nilai roll), §5.3, §5.5(3), §6.2, §6.3, §7. Tiap uji membangun dunia segar `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar
`returns.alur_dua_tahap` nyala; SO lunas PPN 11 %, harga 50.000/yd, potret HPP Surat Jalan 30.000/yd).

Hitung tangan:
  U11 R2 dipotong, perkiraan 50 yd, dinota-kredit saat masih di pelanggan → transit 50 × 30.000 = 1.500.000; tiba →
      satu roll anak 50 yd bernilai 30.000/yd; jurnal pendaratan Dr 1-1300 1.500.000 / Cr 1-1320 1.500.000 (sekali).
  U12 B1 10 yd Diskon 100.000 (bukti foto) jadi saldo: tanpa nilai persediaan (tidak ada baris transit).
"""
import asyncio

import pytest

from pembantu import jurnal_dari, saldo_akun
from pembantu_rqc import (KSC, akun_jurnal, ambil, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang,
                          setujui, transit_terbuka, vdi)

TRANSIT = "1-1320"
JAM = "2026-12-17T03:00:00+00:00"   # waktu tersuntik (`sekarang=`)


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module", autouse=True)
async def _qc2(aplikasi):
    await nyalakan_qc2(KSC)


async def retur(db, rid: str):
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


# ═══ U11 — penilaian transit sekali: penilai yang kalah tidak membuat roll kedua ═════════════════════════════════════
async def test_RQC4_U11_penilaian_transit_sekali(klien, sesi, kepala_admin, db, monkeypatch):
    """R2 dinota-kredit saat masih di pelanggan, lalu dipindai diterima → roll anak karantina 50 yd. (a) CAS `finalize`
    pendaratan pertama (kait pindai terima, RQC-T5) kalah (penilai lain menang) → TIDAK ada roll anak cadangan, tanpa
    jurnal; baris transit `landed` + `value_state failed` (panel Posting Gagal). (b) dua pengulang bersamaan → satu klaim
    `failed → valuing` menilai roll `landed_roll_id`: satu roll bernilai, satu jurnal pendaratan; ulang lagi → tetap
    satu."""
    from services import return_intake_service as ri
    from services import return_journey_service as journey
    from services import return_qc2_stock as rq2
    d = await dunia_rqc(db)
    r2 = d["rolls"]["R2"]
    [ret] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, ret["id"])
    rid = ret["id"]
    r = await proses_uang(klien, kepala_admin, rid, {r2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    [tv] = await db.return_transit_values.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (tv["status"], tv["amount"]) == ("open", 1_500_000), tv

    async def kalah(*a, **kw):   # penilai lain memenangkan CAS `received → valued` lebih dulu
        return None
    monkeypatch.setattr(ri, "finalize", kalah)
    out = await journey.scan(rid, "received", [r2["roll_no"]], d["gdj"], "uji", sekarang=JAM)   # kait pendaratan
    monkeypatch.undo()
    [anak] = await db.inventory_rolls.find({"return_id": rid, "origin_type": "return"}, {"_id": 0}).to_list(5)
    assert (anak["return_intake"]["state"], anak["length_remaining"], anak["unit_cost"]) == ("received", 50, 0), anak
    assert await db.inventory_rolls.count_documents({"return_id": rid, "origin_type": "return"}) == 1   # tanpa cadangan
    assert out["transit_landed"] == [] and await jurnal_dari("return_transit_landing", tv["id"]) == []
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["status"], tv["value_state"], tv["gl_status"], tv["landed_roll_id"], tv["landed_at"]) == (
        "landed", "failed", "failed", anak["id"], JAM), tv
    docs = [await retur(db, rid) for _ in range(2)]
    await asyncio.gather(*(rq2.land_transit(x, tv, f"pengulang {i}", sekarang=JAM) for i, x in enumerate(docs)))
    for _ in range(2):
        await rq2.land_transit(await retur(db, rid), tv, "uji")
    assert await db.inventory_rolls.count_documents({"return_id": rid, "origin_type": "return"}) == 1
    anak = await db.inventory_rolls.find_one({"id": anak["id"]}, {"_id": 0})
    assert (anak["return_intake"]["state"], anak["unit_cost"], anak["length_remaining"]) == ("valued", 30_000, 50), anak
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert akun_jurnal(je) == {"1-1300": (1_500_000, 0), TRANSIT: (0, 1_500_000)}, je
    tv = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (tv["value_state"], tv["gl_status"], tv["journal_entry_id"], tv["valued_at"]) == (
        "done", "posted", je["id"], JAM), tv
    assert round(await saldo_akun(TRANSIT, KSC), 2) == await transit_terbuka()


# ═══ U12 — roll Diskon yang sudah dipegang KN bisa dikembalikan ════════════════════════════════════════════════════
async def test_RQC4_U12_diskon_dipegang_dikembalikan(klien, sesi, kepala_admin, db):
    """B1 diambil sales, lalu Finance memutus Diskon (nominal 100.000 dari foto, jadi saldo) → retur `nego_settled`,
    roll tidak ditunggu (`not_returning`) tetapi masih dipegang KN → dikembalikan ke pelanggan → `returned_to_customer`."""
    from services import return_qc2_flow as qflow
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    h = await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}])
    await setujui(klien, kepala_admin, ret["id"])
    rid = ret["id"]
    await ambil(klien, h, rid, b1["roll_no"])
    foto = ((await retur(db, rid)).get("attachments") or [{}])[0].get("id") or "foto"
    r = await klien.post(f"/api/sales-returns/{rid}/compensation", headers=kepala_admin, json={
        "lines": [{"kind": "discount", "product_id": d["produk"], "qty": 10, "amount": 100_000,
                   "evidence_ids": [foto]}], "note": "diskon dari foto, kain tetap di toko"})
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "discount"}, payout="store_credit")
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["status"] == "nego_settled" and doc["roll_outcomes"][b1["id"]]["outcome"] == "discount", doc["status"]
    assert doc["goods_stage"] == "not_returning" and qflow.goods_open(doc) is True, doc   # masih dipegang sales
    assert await db.return_transit_values.count_documents({"return_id": rid}) == 0
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/return-to-customer", headers=h,
                         json={"codes": [b1["roll_no"]], "note": "diskon — kain diantar balik ke toko"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    assert doc["roll_locations"][b1["id"]]["stage"] == "returned_to_customer", doc["roll_locations"]
    assert doc["goods_stage"] == "not_returning" and qflow.goods_open(doc) is False, doc
    assert await vdi().inv_rqc_01(db) == []


# ═══ U13 — akun transit terpisah dari persediaan ═══════════════════════════════════════════════════════════════════
async def test_RQC4_U13_akun_transit_terpisah(db):
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    e = reg.BY_KEY["retur.persediaan_perjalanan"]
    assert (e["default"], e["allowed_types"], e["remap"], e["control"]) == (
        "1-1320", ["asset"], False, "persediaan_retur_perjalanan"), e
    assert ("persediaan.persediaan", "retur.persediaan_perjalanan") in reg.AKUN_TERPISAH
    with pytest.raises(ValueError) as gagal:
        await glm.set_mapping("retur.persediaan_perjalanan", KSC, "1-1300", "uji pemisahan akun", {"name": "uji"})
    assert "harus di akun berbeda" in str(gagal.value), str(gagal.value)
    with pytest.raises(ValueError):
        await glm.set_mapping("persediaan.persediaan", KSC, "1-1320", "uji pemisahan akun", {"name": "uji"})
    assert await glm.account_for("retur.persediaan_perjalanan", KSC) == "1-1320"
