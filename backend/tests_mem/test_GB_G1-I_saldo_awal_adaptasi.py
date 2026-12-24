"""G1-I putaran 3 butir 1, 2, 4, 5 — keluar dari mode adaptasi: pembatalan, saldo awal pertama, dan penjelas selisih.

* Butir 1  pembatalan dokumen tanpa jurnal melihat BUKU (`adaptasi_service.pembatalan_tanpa_jurnal`): saldo awal sudah
           dicatat sesudah dokumennya → berjurnal; belum → tetap tanpa jurnal.
* Butir 2  saldo awal PERTAMA boleh dicatat walaupun sudah ada jurnal penyesuaian; sesudahnya aturan lama berlaku penuh.
* Butir 4  roll scrap mode adaptasi bukan "roll berbiaya 0".
* Butir 5  keputusan berjurnal disimpan saat dokumen diputus; mengulang sesudah mode berubah memakai keputusan itu.

Tiap uji memakai PT sendiri. Roll uji 50 yd × Rp20.000 = 1.000.000.
"""
from __future__ import annotations

import importlib.util
import itertools
import pathlib
from typing import Any, Dict, List

import pytest

from pembantu import pt_uji, tutup_periode
from pembantu_bsk import gudang, produk, roll, uid

pytestmark = pytest.mark.anyio
_sp = importlib.util.spec_from_file_location(
    "kejadian_adaptasi", pathlib.Path(__file__).with_name("test_GB_G1-I_adaptasi_penyesuaian.py"))
kej = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(kej)
AKTOR, LAIN = kej.AKTOR, kej.LAIN
_no = itertools.count(1)


async def _pt() -> str:
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"G1IP3{next(_no)}")
    invalidate_status_cache()
    return e


async def _mode(ent: str, nyala: bool) -> None:
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", nyala, scope_type="entity", scope_id=ent,
                                    reason="uji G1-I putaran 3", actor="uji")


async def _saldo_awal(ent: str) -> Dict[str, Any]:
    from services import gl_service as gl
    await gl.assert_trueup_allowed(ent)
    return await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[ent])


async def _rekon(ent: str) -> Dict[str, Any]:
    from services import gl_service as gl
    return (await gl.inventory_reconciliation([ent]))["rows"][0]


async def _jurnal(db, ent: str, jenis: str) -> List[Dict[str, Any]]:
    return await db.journal_entries.find({"entity_id": ent, "source_type": jenis}, {"_id": 0}).to_list(None)


async def _opname(db, ent: str, r: Dict[str, Any], selisih: float) -> Dict[str, Any]:
    from services import stock_count_service as sc
    return await sc.apply_line(
        {"id": uid("cc"), "name": "Opname", "warehouse_id": await gudang(db, ent)},
        {"id": "l1", "product_id": r["product_id"], "owner_entity_id": ent, "sku": "x", "bin_id": ""}, selisih, "uji")


def _putus(monkeypatch):
    """Jurnal gagal disimpan sampai `kembali()` dipanggil."""
    from services import gl_service as gl
    asli = gl._insert_entry

    async def putus(*a, **k):
        raise RuntimeError("basis data putus")
    monkeypatch.setattr(gl, "_insert_entry", putus)
    return lambda: monkeypatch.setattr(gl, "_insert_entry", asli)


# ── Butir 1 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("matikan", [True, False], ids=["mode_mati", "mode_masih_nyala"])
async def test_G1I_P3_1_U1_batal_scrap_sesudah_saldo_awal_berjurnal(db, matikan):
    from services import return_service as rs
    ent = await _pt()
    await _mode(ent, True)
    await roll(db, ent, length=50)
    o = await kej._scrap_retur(db, ent)
    await _saldo_awal(ent)
    await _mode(ent, not matikan)
    assert (await _rekon(ent))["reconciled"]
    await rs.reverse_writeoff(o["retur"], "uji", reason="salah pilih roll")
    (j,) = await _jurnal(db, ent, "inventory_writeoff_reversal")
    assert [(ln["account_code"], ln["debit"], ln["credit"]) for ln in j["lines"]] == [
        ("1-1300", 1_000_000.0, 0.0), ("5-9500", 0.0, 1_000_000.0)]
    r = await _rekon(ent)
    assert (r["subledger_value"], r["gl_balance"], r["reconciled"]) == (2_000_000.0, 2_000_000.0, True)
    d = await db.inventory_rolls.find_one({"id": o["roll"]}, {"_id": 0})
    assert (d["status"], d["writeoff_reversal_je_id"], d["writeoff_reversal_je_number"]) == ("available", j["id"], j["number"])
    m = await db.inventory_movements.find_one({"roll_id": o["roll"], "movement_type": "writeoff_reversal"})
    assert not m.get("adaptasi")


@pytest.mark.parametrize("saldo_awal_dulu", [False, True], ids=["belum_saldo_awal", "saldo_awal_sebelum_scrap"])
async def test_G1I_P3_1_U2_batal_scrap_tetap_tanpa_jurnal(db, saldo_awal_dulu):
    """Belum ada saldo awal, atau saldo awalnya dicatat SEBELUM scrap: buku tidak pernah melihat scrap itu."""
    from services import return_service as rs
    ent = await _pt()
    await roll(db, ent, length=50)
    ret = await kej._retur(db, ent)
    r = await kej._roll_retur(db, ent, ret)
    await _mode(ent, True)
    if saldo_awal_dulu:         # putaran 4: dicatat selagi mode menyala (sesudahnya mode tidak bisa dinyalakan lagi)
        await _saldo_awal(ent)
    await rs.release_quarantine(ret["id"], "uji", [{"roll_id": r["id"], "action": "scrap"}], "kain sobek")
    await _mode(ent, False)
    n = await db.journal_entries.count_documents({"entity_id": ent})
    await rs.reverse_writeoff(ret["id"], "uji", reason="salah pilih roll")
    assert await db.journal_entries.count_documents({"entity_id": ent}) == n
    m = await db.inventory_movements.find_one({"roll_id": r["id"], "movement_type": "writeoff_reversal"})
    assert m["adaptasi"] is True and (await _rekon(ent))["reconciled"] is saldo_awal_dulu


async def test_G1I_P3_1_U3_scrap_berjurnal_batal_saat_mode_nyala(db):
    from services import return_service as rs
    ent = await _pt()
    o = await kej._scrap_retur(db, ent)
    await _mode(ent, True)
    await rs.reverse_writeoff(o["retur"], "uji", reason="salah pilih roll")
    assert len(await _jurnal(db, ent, "inventory_writeoff_reversal")) == 1


async def test_G1I_P3_1_U4_periode_tertutup_ditolak_sebelum_menulis(db):
    from services import return_service as rs
    from services.book_date import periode_buku
    ent = await _pt()
    await _mode(ent, True)
    o = await kej._scrap_retur(db, ent)
    await roll(db, ent, length=50)
    await _saldo_awal(ent)
    await tutup_periode(ent, periode_buku())
    with pytest.raises(Exception) as e:
        await rs.reverse_writeoff(o["retur"], "uji", reason="salah pilih roll")
    assert "eriode" in str(getattr(e.value, "detail", e.value))
    assert (await db.inventory_rolls.find_one({"id": o["roll"]}))["status"] == "damaged"
    assert "saga_lock" not in await db.sales_returns.find_one({"id": o["retur"]})


# ── Butir 2 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1I_P3_2_U1_saldo_awal_pertama_boleh_lalu_terkunci(db):
    """Stok 2 roll = 2.000.000 dicatat saat adaptasi; mode mati; opname −1 yd berjurnal (−20.000). Saldo awal pertama =
    1.980.000 − (−20.000) = 2.000.000; opname berikutnya mengunci saldo awal seperti biasa."""
    from services import gl_service as gl
    ent = await _pt()
    await _mode(ent, True)
    r = await roll(db, ent, length=50)
    await roll(db, ent, length=50)
    await _opname(db, ent, r, -1)   # tanpa jurnal, mutasinya bertanda
    await _mode(ent, False)
    await _opname(db, ent, r, -1)
    baris = await _rekon(ent)
    assert (baris["difference"], baris["trueup_allowed"], baris["saldo_awal_pertama"]) == (1_980_000.0, True, True)
    p = await _saldo_awal(ent)
    assert [x["amount"] for x in p["posted"]] == [1_980_000.0]
    baris = await _rekon(ent)
    assert baris["reconciled"] and not baris["saldo_awal_pertama"]
    await _opname(db, ent, r, -1)
    with pytest.raises(gl.TrueupNotAllowed):
        await gl.assert_trueup_allowed(ent)


async def test_G1I_P3_2_U2_biaya_perbaikan_tidak_mengunci(db):
    from services import repair_order_service as ro
    from services.roll_service import create_inbound_roll
    ent = await _pt()
    await _mode(ent, True)
    r = await create_inbound_roll(await produk(db, "Kain BMM"), await gudang(db, ent), ent, 40, acquired_via="manual_receipt",
                                  ref_id="uji", created_by="uji", unit_cost=10_000, movement_meta={"adaptasi": True})
    d = await ro.create({"kind": "perbaikan", "partner_type": "internal", "roll_ids": [r["id"]], "reason": "noda",
                         "cost": {"basis": "lumpsum", "rate": 50_000}}, AKTOR, ent)
    await ro.send(d["id"], AKTOR)
    d = await ro.receive(d["id"], {"lines": [{"roll_id": r["id"], "qty_out": 40}]}, AKTOR)
    assert d["journal_id"]   # biaya perbaikan tetap berjurnal
    p = await _saldo_awal(ent)
    assert [x["amount"] for x in p["posted"]] == [400_000.0] and (await _rekon(ent))["reconciled"]


async def test_G1I_P3_2_U3_pt_biasa_tetap_terkunci(db):
    from services import gl_service as gl
    ent = await _pt()
    r = await roll(db, ent, length=50)
    await _opname(db, ent, r, -1)
    baris = await _rekon(ent)
    assert (baris["trueup_allowed"], baris["saldo_awal_pertama"]) == (False, False)
    with pytest.raises(gl.TrueupNotAllowed):
        await gl.assert_trueup_allowed(ent)


async def test_G1I_P3_2_U4_penjelas_dan_pemantau_menyebut_mode_adaptasi(db):
    from services import gl_service as gl, inventory_drift_watch as dw
    from services.roll_service import create_inbound_roll
    ent = await _pt()
    await _mode(ent, True)
    await create_inbound_roll(await produk(db, "Kain BMM"), await gudang(db, ent), ent, 40, acquired_via="manual_receipt",
                              ref_id="uji", created_by="uji", unit_cost=10_000, movement_meta={"adaptasi": True})
    await _mode(ent, False)
    e = await gl.inventory_drift_explain(ent)
    (s,) = [x for x in e["suspects"] if x["kind"] == "mode_adaptasi"]
    assert e["suspects"][0] is s and "mode adaptasi" in s["label"].lower() and "saldo awal" in s["hint"].lower()
    assert not {x["kind"] for x in e["suspects"]} & {"asal_tak_dikenal", "selisih_belum_terjelaskan"}, e["suspects"]
    assert e["physical_by_origin"][0]["origin_label"] == "Barang Masuk Manual"
    assert any(x["entity_id"] == ent for x in (await dw.scan())["rows"])
    isi = dw._body(await _rekon(ent), 1_000, {}).lower()   # PT uji tanpa pemegang akuntansi: isi pemberitahuannya saja
    assert "mode adaptasi" in isi and "saldo awal" in isi and "sebelum memposting true-up" not in isi
    await _saldo_awal(ent)
    e = await gl.inventory_drift_explain(ent)
    assert not any(x["kind"] == "mode_adaptasi" for x in e["suspects"])


async def test_G1I_P3_2_U5_peringatan_saat_mematikan_mode(klien, db, sesi):
    """Kartu pengaturan: selama saldo awal belum dicatat, mematikan mode diberi peringatan + layar pencatatannya (tidak
    ditahan). Sesudah saldo awal dicatat peringatan itu hilang; yang tinggal alasan mode tidak bisa dinyalakan lagi."""
    ent = await _pt()

    async def butir():
        h = await sesi("admin@kainnusantara.id", entitas=ent)
        r = await klien.get("/api/config/effective", params={"group": "stok", "entity_id": ent}, headers=h)
        assert r.status_code == 200, r.text
        return next(i for i in r.json()["items"] if i["key"] == "inventory.mode_adaptasi")
    assert not (await butir()).get("peringatan_ubah")   # mode mati, tidak ada yang dicatat
    await _mode(ent, True)
    r = await roll(db, ent, length=50)
    await _opname(db, ent, r, -1)
    b = await butir()
    assert b["peringatan_ubah"]["nilai"] is False and "saldo awal" in b["peringatan_ubah"]["teks"].lower()
    assert (b["catatan_aksi"]["view"], b["catatan_aksi"]["preset"]) == ("closing", {"seksi": "persediaan"})
    await _mode(ent, False)
    assert "saldo awal" in (await butir())["catatan"].lower()   # sudah dimatikan: kartunya tetap mengingatkan
    await _saldo_awal(ent)
    b = await butir()
    assert b["peringatan_ubah"]["nilai"] is True and not b.get("catatan")   # putaran 4 butir 2


# ── Butir 4 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1I_P3_4_U1_scrap_adaptasi_bukan_roll_berbiaya_nol(db):
    from services import gl_service as gl
    ent = await _pt()
    await _mode(ent, True)
    await kej._scrap_retur(db, ent)
    nol = await roll(db, ent, length=10, unit_cost=0)
    z = await gl.zero_cost_rolls([ent])
    assert [x["roll_id"] for x in z["in_stock"]["items"]] == [nol["id"]] and z["in_stock"]["total"] == 1
    assert (await gl.inventory_drift_explain(ent))["zero_cost_rolls"]["count"] == 1


# ── Butir 5 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _hapus_bs(db, ent, putus):
    from services import bs_penghapusan as bp
    r = await roll(db, ent, "BS", 50)
    d = await bp.ajukan(entity_id=ent, roll_ids=[r["id"]], alasan="Rusak kena air di gudang", kunci=uid("k"), actor=AKTOR)
    kembali = putus()
    d = await bp.putuskan(d["id"], setuju=True, alasan="Setuju dihapus", actor=LAIN)
    assert d["gl_status"] == "failed"

    async def ulang():
        kembali()
        await bp._selesaikan(d["id"], ulang=True)
    return ulang, "bs_penghapusan", 1_000_000.0


async def _susut_potong(db, ent, putus):
    from services import posting_registry as pr
    kembali = putus()
    o = await kej._susut_potong(db, ent)
    assert o["status"] == "failed"

    async def ulang():
        kembali()
        await pr._retry_cut_waste(await db.inventory_movements.find_one(
            {"roll_id": o["roll"], "movement_type": "cut_waste"}, {"_id": 0}), AKTOR)
    return ulang, "inventory_writeoff", 20_000.0


async def _buang_retur(db, ent, putus):
    """Rencana buang dikunci bersama klaim; jurnalnya gagal, lalu dilanjutkan sesudah mode dinyalakan."""
    from services import return_disposition_service as rds
    ret = await kej._retur(db, ent)
    r = await kej._roll_retur(db, ent, ret, status="available", grade="BS")
    await rds._claim_dispose(ret, [r["id"]], {"decision": "dispose", "status": "processing", "reason": "tidak laku"})
    kembali = putus()
    with pytest.raises(RuntimeError):
        await rds._dispose(ret, await rds._rolls(ret["id"], [r["id"]]), "tidak laku", "uji")

    async def ulang():
        kembali()
        await rds._dispose(ret, await rds._rolls(ret["id"], [r["id"]]), "tidak laku", "uji")
    return ulang, "inventory_writeoff", 1_000_000.0


async def _opname_ditemukan(db, ent, putus):
    from services import stock_count_roll_service as rcs
    r = await roll(db, ent, length=50)
    sesi_, scan = {"id": uid("cc"), "name": "Opname", "warehouse_id": r["warehouse_id"]}, {
        "id": "s1", "code": uid("EPC"), "bin_id": "", "measured_qty": 5}
    spec = {"product_id": r["product_id"], "owner_entity_id": ent}
    kembali = putus()
    with pytest.raises(RuntimeError):
        await rcs.create_found_roll(sesi_, scan, spec, "uji", "")

    async def ulang():
        kembali()
        await rcs.create_found_roll(sesi_, scan, spec, "uji", "")
    return ulang, "cycle_count_variance", 100_000.0


@pytest.mark.parametrize("siapkan", [_hapus_bs, _susut_potong, _buang_retur, _opname_ditemukan],
                         ids=lambda f: f.__name__.strip("_"))
async def test_G1I_P3_5_U1_jurnal_gagal_diulang_sesudah_mode_nyala(db, monkeypatch, siapkan):
    ent = await _pt()
    await _mode(ent, False)
    ulang, jenis, nominal = await siapkan(db, ent, lambda: _putus(monkeypatch))
    await _mode(ent, True)
    await ulang()
    assert [j["total_debit"] for j in await _jurnal(db, ent, jenis)] == [nominal]


async def test_G1I_P3_5_U2_tanpa_jurnal_diulang_sesudah_mode_mati(db):
    """Kebalikannya: diputus tanpa jurnal (mode menyala), langkahnya diulang sesudah mode dimatikan → tetap tanpa jurnal."""
    from services import return_disposition_service as rds, stock_count_roll_service as rcs
    ent = await _pt()
    await _mode(ent, True)
    ret = await kej._retur(db, ent)
    r = await kej._roll_retur(db, ent, ret, status="available", grade="BS")
    await rds._claim_dispose(ret, [r["id"]], {"decision": "dispose", "status": "processing", "reason": "tidak laku"})
    asal = await roll(db, ent, length=50)
    sesi_ = {"id": uid("cc"), "name": "Opname", "warehouse_id": asal["warehouse_id"]}
    scan = {"id": "s1", "code": uid("EPC"), "bin_id": "", "measured_qty": 5}
    for nyala in (True, False):
        await _mode(ent, nyala)
        await rds._dispose(ret, await rds._rolls(ret["id"], [r["id"]]), "tidak laku", "uji")
        o = await rcs.create_found_roll(sesi_, scan, {"product_id": asal["product_id"], "owner_entity_id": ent}, "uji", "")
        assert o["tanpa_jurnal"] is True
    assert await db.journal_entries.count_documents({"entity_id": ent}) == 0
