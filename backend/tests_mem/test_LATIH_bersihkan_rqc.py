"""RQC-FIX I3 — skrip pembersih data latihan sales (`backend/scripts/latih_sales/bersihkan_penjualan.py`) mengenal retur
QC dua tahap: koleksi turunan retur qc2 dan jurnalnya ikut dihapus berpasangan, roll anak karantina retur dihapus (bukan
"dipulihkan" sebagai stok bernilai), keadaan yang tidak aman dibersihkan otomatis = PERIKSA MANUAL (terapkan ditolak), dan
selisih akun per PT (nilai roll − saldo persediaan; Σ dalam perjalanan − saldo 1-1320) tidak bergeser.

Dunia (`pembantu_rqc.dunia_rqc`, ent_ksc, harga pokok 30.000/yd; sakelar qc2 nyala) — retur qc2 di berbagai tahap:
  A  R1 utuh (diterima GDJ sebelum Finance → nota Dr 1-1300) + R2 dipotong pelanggan, perkiraan 50 yd (di sales → nota
     Dr 1-1320 1.500.000); Store Credit. R1 lewat kiriman KRT GDJ → RCM berbiaya 300.000 (jurnal `return_manifest`), QC
     grade B penyebab pemasok → nasib `stok` (penurunan nilai 1.500.000) + draf klaim pemasok; R2 diterima RCM → roll anak
     50 yd, pendaratan Dr 1-1300 / Cr 1-1320 1.500.000.
  B  B1 dibawa ekspedisi, Store Credit (transit 300.000) → Tandai hilang (Dr 5-9500 / Cr 1-1320 300.000).
  C  B2 diterima RCM, Store Credit, QC 9 yd BS penyebab pelanggan → nasib `buang` (koreksi panjang 30.000 + hapus-buku
     270.000) + temuan pelanggan.
  D  RX (Toko Lain) Store Credit saat masih di pelanggan → transit `open` 1.500.000.
Sesudah `--terapkan`: semua dokumen & jurnal di atas hilang, saldo 1-1320 kembali ke awal modul (0), roll kembali
`available` 30.000/yd dengan panjang & grade sebelum dijual, roll anak R2 terhapus, selisih rekonsiliasi persediaan sama.
"""
import importlib.util
import os
from pathlib import Path
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu import saldo_akun
from pembantu_rqc import (KIRIMAN, KSC, ambil, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          pindai, proses_uang, setujui, tandai_hilang, uid, vdi)
from pembantu_rqc_nasib import terapkan
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

TRANSIT = "1-1320"
STOK_B = {"grade": "B", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}
BUANG_9 = {"grade": "BS", "actual_qty": 9, "fate": "buang", "cause": "pelanggan",
           "finding": "Kain disimpan pelanggan di gudang lembap sampai berjamur."}
KOLEKSI_RQC = ("return_transit_values", "return_manifests", "return_roll_fates", "customer_return_findings",
               "return_supplier_claims", "return_grade_impairments")
JURNAL_RQC = ("return_transit_landing", "return_transit_loss", "return_manifest", "return_grade_impairment",
              "inventory_writeoff", "return_qc_qty_adjust")
BAG: Dict[str, Any] = {}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # `_apply` penyelesaian per roll & baris SPK: `array_filters` (tidak didukung mongomock)
        yield


def skrip():
    """Modul skrip sebagai pustaka (impor mengubah cwd ke backend — dikembalikan)."""
    cwd = os.getcwd()
    p = Path(__file__).resolve().parents[1] / "scripts" / "latih_sales" / "bersihkan_penjualan.py"
    spec = importlib.util.spec_from_file_location("bersihkan_penjualan_uji", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    os.chdir(cwd)
    return mod


@pytest.fixture(scope="module")
async def dunia(klien, sesi, kepala_admin, db):
    from services import return_logistics_service as rl
    BAG["transit0"] = round(await saldo_akun(TRANSIT, KSC), 2)
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    h = await sesi(d["sales"])
    r1, r2, b1, b2, rx = (d["rolls"][k] for k in ("R1", "R2", "B1", "B2", "RX"))
    # A — R1 + R2
    [a] = await buat_qc2(klien, h, d, [{"kode": "R1"}, {"kode": "R2", "cut": True, "est": 50}])
    await setujui(klien, kepala_admin, a["id"])
    spk_a = (await tugaskan(klien, kepala_admin, (await spk_retur(a["id"]))["id"]))["id"]
    await ambil(klien, h, a["id"], [r1["roll_no"], r2["roll_no"]])
    await pindai(klien, kepala_admin, a["id"], "received", r1["roll_no"], d["gdj"])
    r = await proses_uang(klien, kepala_admin, a["id"], {r1["id"]: "store_credit", r2["id"]: "store_credit"})
    assert r.status_code == 200 and r.json()["status"] == "credit_settled", r.text
    m = await buat_kiriman(klien, kepala_admin, d, ["R1"])
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [r1["roll_no"]], "warehouse_id": d["rcm"]})
    assert r.status_code == 200, r.text
    kk = next(x["code"] for x in await rl.pay_accounts(KSC) if "kecil" in x["name"].lower())
    r = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=kepala_admin,
                        json={"amount": 300_000, "vat_amount": 0, "pay_account_code": kk})
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    await pindai(klien, kepala_admin, a["id"], "received", r2["roll_no"], d["rcm"])   # transit R2 mendarat
    r = await isi_baris(klien, kepala_admin, spk_a, r1["id"], **STOK_B)
    assert r.status_code == 200, r.text
    r = await terapkan(klien, kepala_admin, a["id"], r1["id"])
    assert r.status_code == 200, r.text
    # B — B1 hilang di ekspedisi
    [b] = await buat_qc2(klien, h, d, [{"kode": "B1"}])
    await setujui(klien, kepala_admin, b["id"])
    await ambil(klien, h, b["id"], b1["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    r = await proses_uang(klien, kepala_admin, b["id"], {b1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await tandai_hilang(klien, kepala_admin, b["id"], b1["id"])
    assert r.status_code == 200, r.text
    # C — B2 dibuang (QC 9 yd, penyebab pelanggan)
    [c] = await buat_qc2(klien, h, d, [{"kode": "B2"}])
    await setujui(klien, kepala_admin, c["id"])
    spk_c = (await tugaskan(klien, kepala_admin, (await spk_retur(c["id"]))["id"]))["id"]
    await ambil(klien, h, c["id"], b2["roll_no"])
    await pindai(klien, kepala_admin, c["id"], "received", b2["roll_no"], d["rcm"])
    r = await proses_uang(klien, kepala_admin, c["id"], {b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    r = await isi_baris(klien, kepala_admin, spk_c, b2["id"], **BUANG_9)
    assert r.status_code == 200, r.text
    r = await terapkan(klien, kepala_admin, c["id"], b2["id"])
    assert r.status_code == 200, r.text
    # D — RX masih di pelanggan, transit terbuka
    [dd] = await buat_qc2(klien, kepala_admin, d, [{"kode": "RX"}], toko="lain")   # Toko Lain tanpa pemilik sales
    await setujui(klien, kepala_admin, dd["id"])
    r = await proses_uang(klien, kepala_admin, dd["id"], {rx["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    d["retur"] = {"A": a["id"], "B": b["id"], "C": c["id"], "D": dd["id"], "kiriman": m["id"]}
    return d


async def test_LATIH_RQC_cek_mengenal_retur_qc2_dan_periksa_manual(db, dunia):
    m = skrip()
    jenis = {j["source_type"] async for j in db.journal_entries.find({"source_type": {"$in": list(JURNAL_RQC)}},
                                                                    {"_id": 0, "source_type": 1})}
    assert jenis == set(JURNAL_RQC), jenis   # dunia memang memuat semua jenis jurnal RQC
    r = await m.susun("")
    assert r.periksa == [], r.periksa
    total = await m.hitung(r)
    assert total > 0
    for coll in KOLEKSI_RQC:
        assert r.hitung.get(coll, 0) == await db[coll].count_documents({}) > 0, (coll, r.hitung.get(coll))
    assert {j["source_type"] for j in r.je_hapus} >= set(JURNAL_RQC) | {"sales_return"}
    assert r.je_lewati == [], [(j["source_type"], j["source_id"]) for j in r.je_lewati]
    anak = [x for x in r.roll_hapus]
    assert [(x["return_intake"]["mode"], x["parent_roll_id"]) for x in anak] == [
        ("child", dunia["rolls"]["R2"]["id"])], anak
    assert all(x["id"] not in {y["id"] for y in anak} for x in r.roll_pulih)

    # PERIKSA MANUAL: retur beli dari retur jual, kiriman campuran → --terapkan DITOLAK (kode 2), tanpa perubahan
    pr, km = uid("pr"), uid("rmf")
    await db.purchase_returns.insert_one({"id": pr, "number": "PR-UJI-RQC", "status": "draft", "entity_id": KSC,
                                          "origin_sales_return_id": dunia["retur"]["A"], "created_at": now_iso()})
    await db.return_manifests.insert_one({"id": km, "number": "KRT-UJI-CAMPUR", "entity_id": KSC, "status": "draft",
                                          "rolls": [{"return_id": dunia["retur"]["A"]}, {"return_id": "sr_tetap"}]})
    r = await m.susun("")
    assert any("PR-UJI-RQC" in p for p in r.periksa) and any("KRT-UJI-CAMPUR" in p for p in r.periksa), r.periksa
    n = await db.sales_returns.count_documents({})
    assert await m.main(["--terapkan"]) == 2
    assert await db.sales_returns.count_documents({}) == n
    await db.purchase_returns.delete_one({"id": pr})
    await db.return_manifests.delete_one({"id": km})


async def test_LATIH_RQC_terapkan_konsisten_1320_dan_persediaan(db, dunia):
    from services import gl_service as gl
    m = skrip()
    rekon0 = (await gl.inventory_reconciliation([KSC]))["rows"][0]["difference"]
    assert round(await saldo_akun(TRANSIT, KSC), 2) != BAG["transit0"]   # transit RX masih terbuka sebelum dibersihkan
    assert await m.main(["--terapkan"]) == 0   # selisih akun per PT tidak bergeser (pembanding skrip sendiri)
    for coll in KOLEKSI_RQC + ("sales_returns", "credit_notes"):
        assert await db[coll].count_documents({}) == 0, coll
    assert await db.journal_entries.count_documents({"source_type": {"$regex": "^(return_|inventory_writeoff)"}}) == 0
    assert round(await saldo_akun(TRANSIT, KSC), 2) == BAG["transit0"]
    assert await vdi().inv_rqc_02(db) == []
    assert (await gl.inventory_reconciliation([KSC]))["rows"][0]["difference"] == rekon0
    rolls = dunia["rolls"]
    for kode, panjang in (("R1", 100), ("R2", 80), ("B1", 10), ("B2", 10), ("RX", 50)):
        x = await db.inventory_rolls.find_one({"id": rolls[kode]["id"]}, {"_id": 0})
        assert (x["status"], x["length_remaining"], x["unit_cost"], x["grade"]) == ("available", panjang, 30_000, "A"), x
        assert not {"return_intake", "return_id", "grade_impairment_amount", "writeoff_amount", "return_fate_id"} & set(x)
    assert await db.inventory_rolls.count_documents({"return_intake.mode": "child"}) == 0   # roll anak R2 terhapus
    assert await m.hitung(await m.susun("")) == 0   # cek ulang: tidak ada yang perlu diubah
