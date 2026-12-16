"""RQC-T6 (perbaikan review 1) — kiriman tuntas untuk roll yang tidak akan tiba, ongkir pelanggan mengikuti penanggung
terkini, ulang jurnal biaya tanpa revisi basi.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §3 (anti-sasaran "ongkir dipotong dua
kali"), §5.5(3)–(5), §6.1, §6.2, §7, §12. Tiap uji memakai dunia segar `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar nyala;
SO lunas PPN 11 %, harga neto 50.000/yd, HPP 30.000/yd); kiriman dari Toko Sari (roll masih di pelanggan → berangkat =
pindah pemegang ke ekspedisi JNE).

Hitung tangan:
  U15 B1 + B2 Store Credit 1.110.000 (transit 2 × 300.000). B1 ditandai hilang di JNE → kiriman menerima B2 saja → baris
      B1 ditutup ("Ditandai hilang di perjalanan.") → kiriman `arrived`, kunci kedua roll lepas.
  U16 retur R1 ditolak selagi R1 dipegang JNE → terima di RCM: baris ditutup tanpa pindai (retur berakhir) → `arrived`;
      R1 tetap dipegang JNE dan bisa dikembalikan ke pelanggan.
  U17 retur P (B1 + B2) menunggu persetujuan, satu-satunya retur di kiriman berbiaya 200.000: `salah_pesan` → entri 200.000
      `terbuka`; alasan → `warna_beda` (KN) → entri hilang; → `salah_pesan` → entri 200.000 kembali; penanggung di dokumen
      dibalik ke KN lalu biaya SAMA disimpan ulang → alokasi dihitung ulang (KN), entri hilang. Akhir: `salah_pesan`,
      disetujui (dikunci), Finance Store Credit → dipotong 200.000 sekali (saldo 910.000).
  U18 biaya 300.000 dipaksa gagal (rev 1, panel) → salinan panel basi; biaya diubah 330.000 (rev 2 terbit) → ulang panel
      dengan salinan basi TIDAK menerbitkan rev 1 (satu jurnal aktif 330.000); ulang saat kiriman dikunci `set_cost` → 409.
"""
from typing import Any, Dict

import pytest

from pembantu import jurnal_dari
from pembantu_rqc import (KIRIMAN, KSC, akun_jurnal, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          proses_uang, setujui, tandai_hilang)


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module", autouse=True)
async def _sakelar(aplikasi):
    await nyalakan_qc2(KSC)


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def kirim(klien, h, d, kode) -> Dict[str, Any]:
    m = await buat_kiriman(klien, h, d, kode, asal="toko")
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=h, json={})
    assert r.status_code == 200 and r.json()["status"] == "dispatched", r.text
    return r.json()


def aktif(jes):
    return [j for j in jes if not j.get("reversed_by_entry_id")]


# ═══ U15 — roll hilang di ekspedisi: kiriman tetap tuntas, kunci lepas ═════════════════════════════════════════════
async def test_RQC6_U15_roll_hilang_kiriman_tuntas(klien, sesi, kepala_admin, db):
    d = await dunia_rqc(db)
    b1, b2 = d["rolls"]["B1"], d["rolls"]["B2"]
    [ret] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "B1"}, {"kode": "B2"}])
    await setujui(klien, kepala_admin, ret["id"])
    m = await kirim(klien, kepala_admin, d, ["B1", "B2"])
    r = await proses_uang(klien, kepala_admin, ret["id"], {b1["id"]: "store_credit", b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await tandai_hilang(klien, kepala_admin, ret["id"], b1["id"])
    assert r.status_code == 200, r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [b2["roll_no"]], "warehouse_id": d["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "arrived", r.text
    rows = {x["roll_id"]: x for x in r.json()["rolls"]}
    assert rows[b1["id"]]["arrived_at"] and rows[b1["id"]]["closed_reason"] == "Ditandai hilang di perjalanan."
    assert rows[b2["id"]]["arrived_at"] and not rows[b2["id"]].get("closed_reason"), rows
    doc = await retur(db, ret["id"])
    assert not doc.get("manifest_rolls"), doc.get("manifest_rolls")
    assert (doc["roll_locations"][b1["id"]]["stage"], doc["roll_locations"][b2["id"]]["stage"]) == ("lost", "received")


# ═══ U16 — retur ditolak selagi roll dipegang ekspedisi: kiriman tuntas, roll tetap bisa dikembalikan ═══════════════
async def test_RQC6_U16_retur_ditolak_di_ekspedisi(klien, sesi, kepala_admin, db):
    d = await dunia_rqc(db)
    r1 = d["rolls"]["R1"]
    [ret] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "R1"}])
    await setujui(klien, kepala_admin, ret["id"])
    m = await kirim(klien, kepala_admin, d, ["R1"])
    r = await klien.post(f"/api/sales-returns/{ret['id']}/reject", headers=kepala_admin, json={"notes": "bukan cacat"})
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "warehouse_id": d["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "arrived", r.text
    [row] = r.json()["rolls"]
    assert row["closed_reason"] == "Retur ditolak/dibatalkan — barang dikembalikan ke pelanggan dari pemegang.", row
    doc = await retur(db, ret["id"])
    assert not doc.get("manifest_rolls") and doc["roll_locations"][r1["id"]]["stage"] == "with_holder", doc
    r = await klien.post(f"/api/sales-returns/{ret['id']}/qc2/return-to-customer", headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "note": "dikembalikan ekspedisi ke toko"})
    assert r.status_code == 200, r.text
    assert (await retur(db, ret["id"]))["roll_locations"][r1["id"]]["stage"] == "returned_to_customer"


# ═══ U17 — penanggung berubah sesudah biaya: entri mengikuti penanggung terkini (dua arah) ═════════════════════════
async def test_RQC6_U17_ongkir_ikut_penanggung_terkini(klien, sesi, kepala_admin, db):
    from services import return_qc2_ongkir as ong
    from services import store_credit_service as sc
    tanpa = await ong.plan_deduction({"entity_id": KSC, "ongkir_bearer": "kn", "ongkir_pelanggan": [
        {"id": "x", "amount": 100_000, "status": "terbuka"}]}, 500_000, 0, 0)
    assert tanpa == (500_000, 0, 0, {}), tanpa   # entri tersisa milik retur KN tidak pernah dipotong
    d = await dunia_rqc(db)
    b1, b2 = d["rolls"]["B1"]["id"], d["rolls"]["B2"]["id"]
    [p] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "B1"}, {"kode": "B2"}], complaint_code="salah_pesan")
    rid = p["id"]
    m = await kirim(klien, kepala_admin, d, ["B1", "B2"])
    r = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=kepala_admin, json={"amount": 200_000})
    assert r.status_code == 200, r.text
    base = f"{m['id']}:{rid}"

    async def entri():
        return [(e["id"], e["amount"], e["status"]) for e in (await retur(db, rid)).get("ongkir_pelanggan") or []]

    async def alasan(kode):
        r = await klien.post(f"/api/sales-returns/{rid}/complaint", headers=kepala_admin, json={"complaint_code": kode})
        assert r.status_code == 200, r.text
        alok = (await db.return_manifests.find_one({"id": m["id"]}, {"_id": 0}))["allocations"]
        return [a["bearer"] for a in alok]

    assert await entri() == [(base, 200_000, "terbuka")]
    assert await alasan("warna_beda") == ["kn"] and await entri() == []   # pelanggan → KN: entri dihapus
    assert await alasan("salah_pesan") == ["pelanggan"]   # KN → pelanggan: entri muncul lagi
    assert await entri() == [(base, 200_000, "terbuka")]
    await db.sales_returns.update_one({"id": rid}, {"$set": {"ongkir_bearer": "kn"}})   # penanggung berubah di luar biaya
    r = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=kepala_admin, json={"amount": 200_000})
    assert r.status_code == 200 and r.json()["cost"]["rev"] == 1, r.text   # biaya sama: tanpa revisi baru
    assert [a["bearer"] for a in r.json()["allocations"]] == ["kn"] and await entri() == []   # alokasi dihitung ulang
    assert await alasan("salah_pesan") == ["pelanggan"] and await entri() == [(base, 200_000, "terbuka")]
    await setujui(klien, kepala_admin, rid)
    assert await alasan("warna_beda") == ["pelanggan"]   # sudah disetujui → penanggung terkunci
    saldo0 = await sc.balance(d["sari"]["id"], KSC)
    r = await proses_uang(klien, kepala_admin, rid, {b1: "store_credit", b2: "store_credit"})
    assert r.status_code == 200, r.text
    assert round(await sc.balance(d["sari"]["id"], KSC) - saldo0, 2) == 910_000
    assert await entri() == [(base, 200_000, "dipotong")]


# ═══ U18 — ulang jurnal biaya dari salinan panel basi tidak menerbitkan revisi lama ═══════════════════════════════
async def test_RQC6_U18_ulang_biaya_tanpa_revisi_basi(klien, sesi, kepala_admin, db, paksa_jurnal_gagal):
    from services import gl_service as gl
    from services import posting_registry as reg
    d = await dunia_rqc(db)
    [ret] = await buat_qc2(klien, await sesi(d["sales"]), d, [{"kode": "R1"}])
    await setujui(klien, kepala_admin, ret["id"])
    m = await kirim(klien, kepala_admin, d, ["R1"])
    url = f"{KIRIMAN}/{m['id']}/cost"
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_manifest") as gagal:
        r = await klien.put(url, headers=kepala_admin, json={"amount": 300_000})
        assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
    assert len(gagal) == 1
    basi = await db.return_manifests.find_one({"id": m["id"]}, {"_id": 0})   # yang dibaca panel (rev 1, gagal)
    r = await klien.put(url, headers=kepala_admin, json={"amount": 330_000})
    assert r.status_code == 200 and (r.json()["cost"]["rev"], r.json()["gl_status"]) == (2, "posted"), r.text
    with pytest.raises(ValueError):   # penjaga di fungsi jurnal: revisi bukan revisi terkini di basis data
        await gl.post_return_manifest_cost(manifest=basi, rev=1)
    await reg.KINDS["return_manifest"]["retry"](basi, {"name": "uji"})   # ulang panel dengan salinan basi
    assert await jurnal_dari("return_manifest", f"{m['id']}:1") == []
    [je] = aktif(await jurnal_dari("return_manifest", m["id"]))
    assert je["source_id"] == f"{m['id']}:2" and akun_jurnal(je)["6-4500"] == (330_000, 0), je
    # ulang panel saat `set_cost` memegang kunci kiriman → 409 tanpa jurnal
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_manifest"):
        r = await klien.put(url, headers=kepala_admin, json={"amount": 360_000})
        assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
    await db.return_manifests.update_one({"id": m["id"]}, {"$set": {"saga_lock": {"action": "return_manifest_cost",
                                                                                  "by": "uji", "started_at": "x"}}})
    r = await klien.post(f"/api/finance/posting-failures/return_manifest/{m['id']}/retry", headers=kepala_admin)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_IN_PROGRESS", r.text
    assert await jurnal_dari("return_manifest", f"{m['id']}:3") == []
    await db.return_manifests.update_one({"id": m["id"]}, {"$unset": {"saga_lock": ""}})
    r = await klien.post(f"/api/finance/posting-failures/return_manifest/{m['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [je] = aktif(await jurnal_dari("return_manifest", m["id"]))
    assert je["source_id"] == f"{m['id']}:3" and "saga_lock" not in await db.return_manifests.find_one({"id": m["id"]})
