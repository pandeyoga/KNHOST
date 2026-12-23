"""Integrasi Kode Produk Baru (Task 6 + Task 7 digabung ke `kode-t0`, 22 Des 2026) — dua celah sambungan:

1. Terima hasil makloon langkah TERAKHIR (P-13): roll hasil yang lahir ber-grade non-A (baris BS pada `…-001-A`) pindah ke
   varian grade-nya lewat `grade_variant_service.selaraskan_roll` (pola BMM/GRN Task 7, mode kait) — penerimaan akhir
   (`receive_step`) dan kiriman per kiriman (`makloon_kiriman_service`). Dengan QC kedatangan roll dikarantina dan TIDAK
   dipindah saat terima (diputus keputusan QC).
2. `DELETE /makloons/{id}` (P-11): jawaban lewat `_dengan_pemasok` — peran tanpa visibilitas `supplier` tidak menerima
   `supplier_id` / `pemasok_tertaut`.

    python -m pytest backend/tests_mem/test_KODE_gabung_T6T7.py -n 0 -q

Kerangka SPK: fixture `rantai` (`test_MK0_makloon_cepat`) — satu langkah tenun benang → kain; produk hasil diganti varian
induk berkode baru (kategori `MQ Kain` = `MQ`, pemasok `MQS`, PT KSC = `ST`) bertahap greige (rantai tenun benang→greige).
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List, Tuple

import pytest

from test_G6B_T5_kiriman_sebagian import mode
from test_MK0_makloon_cepat import KSC, _filter_larik, buat_spk, kirim, rantai  # noqa: F401

pytestmark = pytest.mark.anyio

SUP = "sup_kodegab_mqs"
KAT = "MQ Kain"
AKTOR = {"name": "Uji KODE gabung", "id": "u_kodegab"}


@pytest.fixture(scope="module")
async def master(db):
    await db.product_categories.insert_one({"id": "cat_kodegab", "code": "MQ KAIN", "name": KAT, "kode2": "MQ",
                                            "base_unit": "yard", "status": "active", "sort_order": 96})
    await db.suppliers.insert_one({"id": SUP, "code": "SUP-MQ001", "name": "Pemasok MQS Gabung", "kode_singkat": "MQS",
                                   "entity_id": KSC, "status": "active"})
    return True


async def _induk_greige(klien, h) -> Dict[str, Any]:
    """Induk berkode baru bertahap greige (hasil tenun) dengan satu warna → varian `{artikel}-001-A` (grade A)."""
    body = {"name": f"Greige MQ {uuid.uuid4().hex[:4]}", "category": KAT, "fabric_type": "woven", "stage": "grey",
            "gramasi": 120, "lebar": 1.5, "base_unit": "yard", "base_price": 30000, "pt_pendaftar": KSC,
            "asal": "lokal", "supplier_id": SUP,
            "axes": [{"key": "color", "label": "Warna", "options": [{"label": "Mentah"}]}]}
    r = await klien.post("/api/product-templates", headers=h, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=h, json={})
    assert r.status_code == 200, r.text
    varian = {v["sku"]: v for v in r.json()["variants"]}
    a = varian[f"{tpl['sku_prefix']}-001-A"]
    from db import db
    prod = await db.products.find_one({"id": a["id"]}, {"_id": 0, "stage": 1})
    assert prod["stage"] == "grey", prod   # prasyarat rantai tenun (benang → greige)
    return {**tpl, "a": a}


async def _spk(klien, h, d, output: str) -> str:
    """SPK satu langkah tenun (mitra/kontrak fixture `rantai`) ke produk hasil `output`; bahan dikirim ke mitra."""
    steps = [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "contract_id": d["kA"],
              "output_product_id": output}]
    o = await buat_spk(klien, h, d, material=d["y"], qty=1000, steps=steps)
    await kirim(klien, h, d, o["id"], 1)
    return o["id"]


async def _terima(db, mko: str, rolls: List[Tuple[str, float]]) -> Dict[str, Any]:
    """Terima akhir langkah 1 lewat `receive_step` utuh. → jawaban layanan (dokumen SPK + `varian_grade`)."""
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    baris = [{"lot": f"LOT-KG-{mko[-6:]}-{i}", "length": pj, "grade": g} for i, (g, pj) in enumerate(rolls)]
    with _filter_larik():
        return await receive_step(mko, 1, {"actual_output_qty": sum(pj for _, pj in rolls),
                                           "output_warehouse_id": order["target_warehouse_id"], "rolls": baris},
                                  actor_name=AKTOR["name"])


async def _rolls_langkah(db, mko: str) -> List[Dict[str, Any]]:
    s = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    lots = list(s.get("lots") or [])
    return [await db.inventory_rolls.find_one({"id": x["roll_id"]}, {"_id": 0}) for x in lots]


async def _qc_mati(monkeypatch):
    from services import inbound_qc_common as iqc

    async def _mati(_entity_id):
        return False
    monkeypatch.setattr(iqc, "qc_on_receipt_enabled", _mati)


async def _buku_vs_roll(db, pid) -> tuple:
    """Pemeriksaan diri laporan mutasi: Σ efek mutasi produk = Σ sisa roll fisiknya (pola `test_KODE7_grade_varian`)."""
    from services.movement_catalog import status_fisik
    from services.movement_report_service import efek_baris
    movs = await db.inventory_movements.find({"product_id": pid}, {"_id": 0}).to_list(None)
    rolls = await db.inventory_rolls.find({"product_id": pid, "status": {"$in": list(status_fisik())}},
                                          {"_id": 0}).to_list(None)
    return round(sum(efek_baris(m) for m in movs), 4), round(sum(float(r["length_remaining"]) for r in rolls), 4)


# ═══ 1. Terima hasil makloon langkah terakhir ═══════════════════════════════════════════════════════════════════════
async def test_terima_makloon_akhir_roll_bs_pindah_varian(klien, kepala_admin, db, rantai, master, monkeypatch):
    """QC kedatangan mati: [A 300, BS 100] pada `…-001-A` → roll A tetap, roll BS pindah ke `…-001-BS` (varian dibuat);
    jawaban terima memuat `varian_grade`; saldo & buku varian BS = 100, varian A = 300."""
    await _qc_mati(monkeypatch)
    ind = await _induk_greige(klien, kepala_admin)
    art, a = ind["sku_prefix"], ind["a"]
    mko = await _spk(klien, kepala_admin, rantai, a["id"])
    out = await _terima(db, mko, [("A", 300), ("BS", 100)])
    ra, rbs = await _rolls_langkah(db, mko)
    bs = await db.products.find_one({"sku": f"{art}-001-BS"}, {"_id": 0})
    assert bs, "varian grade BS dibuat"
    assert (ra["grade"], ra["product_id"]) == ("A", a["id"]), ra
    assert (rbs["grade"], rbs["product_id"], rbs.get("sku", f"{art}-001-BS")) == ("BS", bs["id"], f"{art}-001-BS"), rbs
    assert "ganti_varian_op" not in rbs, "langkah lanjutan pindah varian selesai"
    assert [v["roll_id"] for v in out["varian_grade"]] == [rbs["id"]], out.get("varian_grade")
    assert out["varian_grade"][0]["kode_baru"] == f"{art}-001-BS" and out["varian_grade_peringatan"] == []
    assert await _buku_vs_roll(db, bs["id"]) == (100, 100)
    assert await _buku_vs_roll(db, a["id"]) == (300, 300)
    assert await db.audit_logs.count_documents({"action": "roll_varian_grade", "entity_id": rbs["id"]}) == 1
    # SPK tetap sah: langkah diterima, roll lahir tercatat di langkah
    s = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    assert s["status"] == "received" and len(s["lots"]) == 2


async def test_terima_makloon_akhir_qc_aktif_tidak_pindah_saat_terima(klien, kepala_admin, db, rantai, master):
    """QC kedatangan aktif (bawaan): roll BS dikarantina dan TIDAK dipindah saat terima (diputus keputusan QC)."""
    from services import inbound_qc_common as iqc
    assert await iqc.qc_on_receipt_enabled(KSC), "prasyarat fixture: QC penerimaan aktif"
    ind = await _induk_greige(klien, kepala_admin)
    a = ind["a"]
    mko = await _spk(klien, kepala_admin, rantai, a["id"])
    out = await _terima(db, mko, [("BS", 100)])
    (rbs,) = await _rolls_langkah(db, mko)
    assert (rbs["grade"], rbs["product_id"], rbs["status"]) == ("BS", a["id"], "quarantine"), rbs
    assert "varian_grade" not in out
    assert not await db.products.find_one({"sku": f"{ind['sku_prefix']}-001-BS"}, {"_id": 1})


async def test_kiriman_per_kiriman_langkah_akhir_roll_bs_pindah_varian(klien, kepala_admin, db, rantai, master,
                                                                      monkeypatch):
    """Kiriman per kiriman (pintu GRN) langkah terakhir, QC mati: roll BS kiriman pindah ke `…-001-BS`, roll A tetap."""
    from services.goods_receipt_close_service import _post_mko
    await _qc_mati(monkeypatch)
    ind = await _induk_greige(klien, kepala_admin)
    art, a = ind["sku_prefix"], ind["a"]
    async with mode("per_kiriman"):
        mko = await _spk(klien, kepala_admin, rantai, a["id"])
        await db.makloon_orders.update_one({"id": mko, "steps.seq": 1},
                                           {"$set": {"steps.$.expected_output_qty": 5_000.0}})
        gid = f"grn_kodegab_{uuid.uuid4().hex[:8]}"
        grn = {"id": gid, "number": f"GRN-{gid[-6:]}", "mko_partial": True, "warehouse_id": rantai["wh"],
               "dn": {"number": f"SJ-{gid[-4:]}"}}
        lines = [{"role": "output", "counted": {"qty": 60, "makloon_rolls": [
            {"lot": f"LOT-{gid[-6:]}-0", "length": 50, "grade": "A"},
            {"lot": f"LOT-{gid[-6:]}-1", "length": 10, "grade": "BS"}]}}]
        with _filter_larik():
            await _post_mko(grn, mko, 1, lines, AKTOR)
    s = (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]
    kir = next(k for k in s["partial_receipts"] if k["grn_id"] == gid)
    assert kir["mode"] == "per_kiriman" and kir["posted"], kir
    ra, rbs = [await db.inventory_rolls.find_one({"id": x["roll_id"]}, {"_id": 0}) for x in kir["lots"]]
    bs = await db.products.find_one({"sku": f"{art}-001-BS"}, {"_id": 0})
    assert bs and (rbs["grade"], rbs["product_id"]) == ("BS", bs["id"]), rbs
    assert (ra["grade"], ra["product_id"]) == ("A", a["id"]), ra
    assert await _buku_vs_roll(db, bs["id"]) == (10, 10)


async def test_selaraskan_hasil_tidak_pernah_melempar(db, monkeypatch):
    """Mode kait: galat pindah varian → peringatan, bukan galat penerimaan; langkah tengah / QC aktif → tanpa panggilan."""
    from services import grade_variant_service as gvs
    from services import makloon_receipt_qc as mqc
    dipanggil = []

    async def rusak(ids, **kw):
        dipanggil.append(list(ids))
        raise RuntimeError("uji rusak")
    monkeypatch.setattr(gvs, "selaraskan_roll", rusak)
    rid = f"roll_kodegab_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({"id": rid, "grade": "BS", "status": "available", "product_id": "x"})
    order = {"id": "mko_kodegab", "mko_number": "MKO-UJI"}
    out = await mqc.selaraskan_grade_hasil(order, 1, [rid], {"final": True, "qc": False}, "uji")
    assert out["pindah"] == [] and len(out["peringatan"]) == 1 and dipanggil == [[rid]]
    for pol in ({"final": False, "qc": False}, {"final": True, "qc": True}):
        assert await mqc.selaraskan_grade_hasil(order, 1, [rid], pol, "uji") == {"pindah": [], "peringatan": []}
    assert dipanggil == [[rid]]


# ═══ 2. DELETE /makloons/{id} tanpa pemasok tertaut bagi peran tanpa visibilitas pemasok ═══════════════════════════
async def test_hapus_mitra_makloon_jawaban_tersaring(klien, kepala_admin, db, master, peran_tanpa_acuan, akun, sesi):
    mids = []
    for nama in ("Mitra Hapus Buta KG", "Mitra Hapus Admin KG"):
        r = await klien.post("/api/makloons", headers=kepala_admin, json={"name": nama, "supplier_id": SUP})
        assert r.status_code == 200, r.text
        mids.append(r.json()["id"])
    buta = await sesi(await akun(await peran_tanpa_acuan({"makloon": ["view", "delete"]})))
    r = await klien.delete(f"/api/makloons/{mids[0]}", headers=buta)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "inactive" and j["tertaut"] is True, j
    assert not {"supplier_id", "pemasok_tertaut"} & set(j), j
    assert SUP not in r.text and "MQS" not in r.text
    r = await klien.delete(f"/api/makloons/{mids[1]}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["supplier_id"] == SUP and j["pemasok_tertaut"] == {"id": SUP, "name": "Pemasok MQS Gabung",
                                                               "kode_singkat": "MQS"}, j
