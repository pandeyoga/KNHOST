"""BSK Task 2 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §7.1, keputusan pemilik 1, R4, R14) — hasil
makloon: roll BS lahir bernilai 0 dan seluruh nilai langkah ditanggung roll non-BS; grade BS baris terima dihormati.

Kerangka SPK dari `test_MK0_makloon_cepat` (`rantai`): satu langkah tenun, benang 1.000 kg @ Rp 40.000 = Rp 40.000.000 di
mitra, kontrak tenun Rp 1.000/yd dari hasil. Terima akhir lewat `receive_step` utuh; kiriman per kiriman lewat pintu GRN
(`goods_receipt_close_service._post_mko`, kerangka `test_G6B_T5_kiriman_sebagian`, perkiraan hasil 5.000 yd).

Hitungan tangan — terima akhir 5.000 yd (tanpa barang sisa → nilai hasil = WIP):
  WIP = bahan 40.000.000 + jasa 5.000 yd × 1.000 = 45.000.000.
  U1  [A 3.000, A 1.000, BS 1.000], pengaturan aktif → basis = roll non-BS 4.000 yd → 45.000.000 ÷ 4.000 = 11.250/yd;
      3.000 × 11.250 = 33.750.000 + 1.000 × 11.250 = 11.250.000 → Σ A = 45.000.000; BS 0. HPP/yd langkah = 11.250.
  U2  pengaturan mati → 45.000.000 ÷ 5.000 = 9.000/yd untuk ketiga roll, tanpa penanda.
  U3  [BS 5.000] → tidak ada roll non-BS → cara lama 45.000.000 ÷ 5.000 = 9.000/yd, tanpa penanda ("Masih bernilai").
  U4  produk hasil ber-grade master A, [B 4.000, BS 1.000] → baris B tersimpan A (master, perilaku lama) dan menanggung
      45.000.000 ÷ 4.000 = 11.250/yd; baris BS tersimpan BS, 0.
  U8  sama dengan U1, tetapi proses mati sesudah kemajuan terima tersimpan dan pengaturan dimatikan di sela → ulang
      memakai potret (aktif) → angka U1.
Kiriman per kiriman (perkiraan hasil 5.000 yd):
  U5  [A 50, BS 10] = 60 yd → bagian bahan f = 60 ÷ 5.000 = 0,012 → 12 kg × 40.000 = 480.000; jasa 60 × 1.000 = 60.000
      → nilai kiriman N = 540.000 → A = 540.000 ÷ 50 = 10.800/yd, BS 0. Jurnal kiriman Dr 1-1300 / Cr 1-1350 540.000.
  U6  [BS 20] → f = 0,004 → 4 kg × 40.000 = 160.000 + jasa 20.000 = 180.000 → BS memikul 180.000 ÷ 20 = 9.000/yd.
  U7  sesudah U5, tutup langkah: nilai penutup P = sisa bahan 988 kg × 40.000 = 39.520.000 + jasa (tarif 60 yd 60.000 −
      jasa kiriman 60.000 = 0) = 39.520.000 → hanya roll A: 39.520.000 ÷ 50 = 790.400/yd → 10.800 + 790.400 = 801.200;
      BS tetap 0. Langkah: nilai 540.000 + 39.520.000 = 40.060.000; HPP/yd = 40.060.000 ÷ 50 (non-BS) = 801.200.
"""
from __future__ import annotations

import pytest

from pembantu_bsk import uid
from test_G6B_T5_kiriman_sebagian import jumlah, jurnal, langkah, mode, satu_langkah, spk, tutup
from test_MK0_makloon_cepat import KSC, _filter_larik, buat_spk, kirim, rantai  # noqa: F401

pytestmark = pytest.mark.anyio
K_NOL = "inventory.bs_makloon_nilai_nol"
AKTOR = {"name": "Uji BSK2", "id": "u_bsk2"}
ROLL_U1 = [("A", 3_000), ("A", 1_000), ("BS", 1_000)]


async def _spk(klien, h, d, *, output: str = "") -> str:
    """SPK satu langkah tenun lewat API, bahan dikirim ke mitra."""
    steps = satu_langkah(d)
    if output:
        steps[0]["output_product_id"] = output
    o = await buat_spk(klien, h, d, material=d["y"], qty=1000, steps=steps)
    await kirim(klien, h, d, o["id"], 1)
    return o["id"]


async def _terima(db, mko: str, rolls) -> dict:
    """Terima akhir langkah 1 lewat `receive_step` utuh; `rolls` = [(grade, panjang)] berurutan."""
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    baris = [{"lot": f"LOT-BSK2-{mko[-6:]}-{i}", "length": pj, "grade": g} for i, (g, pj) in enumerate(rolls)]
    with _filter_larik():
        await receive_step(mko, 1, {"actual_output_qty": sum(pj for _, pj in rolls),
                                    "output_warehouse_id": order["target_warehouse_id"], "rolls": baris},
                           actor_name=AKTOR["name"])
    return await langkah(db, mko)


async def _kiriman(db, d, mko: str, rolls) -> dict:
    """Kiriman sebagian lewat pintu GRN; `rolls` = [(grade, panjang)]. → entri kiriman di langkah."""
    from services.goods_receipt_close_service import _post_mko
    gid = uid("grn")
    grn = {"id": gid, "number": f"GRN-{gid[-6:]}", "mko_partial": True, "warehouse_id": d["wh"],
           "dn": {"number": f"SJ-{gid[-4:]}"}}
    lines = [{"role": "output", "counted": {"qty": sum(pj for _, pj in rolls), "makloon_rolls": [
        {"lot": f"LOT-{gid[-6:]}-{i}", "length": pj, "grade": g} for i, (g, pj) in enumerate(rolls)]}}]
    with _filter_larik():
        await _post_mko(grn, mko, 1, lines, AKTOR)
    return next(k for k in (await langkah(db, mko))["partial_receipts"] if k["grn_id"] == gid)


async def _roll(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _rolls(db, lots) -> list:
    return [await _roll(db, x["roll_id"]) for x in lots]


def _nilai(r: dict) -> float:
    """Nilai buku roll (sisa × biaya) — satu sumber dengan rekonsiliasi persediaan."""
    from services.roll_service import roll_value_cents
    return roll_value_cents(r) / 100


async def _bernilai(db, rid: str) -> bool:
    from services.bs_nilai import saringan_bs_bernilai
    return await db.inventory_rolls.count_documents({**saringan_bs_bernilai([KSC]), "id": rid}) == 1


async def _global_nol(nilai: bool) -> None:
    from services import config_resolver as resolver
    await resolver.set_value(K_NOL, nilai, scope_type="global", reason=f"uji BSK2 nilai nol {nilai}", actor="uji")


def _nol_makloon(r: dict, mko: str) -> bool:
    """Roll BS lahir 0 (spec F5: `unit_cost` None, `base_unit_cost` 0) bertanda `bs_nilai` makloon langkah 1."""
    tanda = r.get("bs_nilai") or {}
    return (r["grade"] == "BS" and r.get("unit_cost") in (None, 0) and r["base_unit_cost"] == 0
            and tanda.get("alasan") == "makloon" and tanda.get("ref") == {"type": "makloon_order", "id": mko, "seq": 1})


async def _cek_u1(db, mko: str, s: dict) -> None:
    a1, a2, bs = await _rolls(db, s["lots"])
    assert (a1["unit_cost"], a2["unit_cost"]) == (11_250.0, 11_250.0)
    assert round(_nilai(a1) + _nilai(a2), 2) == 45_000_000.0 and _nilai(bs) == 0
    assert "bs_nilai" not in a1 and "bs_nilai" not in a2
    assert _nol_makloon(bs, mko), bs
    assert not await _bernilai(db, bs["id"])
    je = await jurnal(db, "subcon_receipt", f"{mko}:1")   # jurnal terima tidak berubah: = WIP
    assert jumlah(je, "1-1300") == 45_000_000.0 and jumlah(je, "1-1350") == -45_000_000.0
    assert await db.journal_entries.count_documents({"source_type": "subcon_receipt", "source_id": f"{mko}:1",
                                                     "status": {"$ne": "void"}}) == 1
    assert (s["output_value"], s["output_unit_cost"]) == (45_000_000.0, 11_250.0)
    assert s["bs_nilai_nol"] == {"roll_ids": [bs["id"]], "panjang": 1_000.0}


# ═══ Terima akhir ════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_BSK2_U1_bs_nol(klien, kepala_admin, db, rantai):
    mko = await _spk(klien, kepala_admin, rantai)
    await _cek_u1(db, mko, await _terima(db, mko, ROLL_U1))


async def test_BSK2_U2_pengaturan_mati(klien, kepala_admin, db, rantai):
    mko = await _spk(klien, kepala_admin, rantai)
    await _global_nol(False)
    try:
        s = await _terima(db, mko, ROLL_U1)
    finally:
        await _global_nol(True)
    rolls = await _rolls(db, s["lots"])
    assert [r["unit_cost"] for r in rolls] == [9_000.0] * 3
    assert round(sum(_nilai(r) for r in rolls), 2) == 45_000_000.0
    assert all("bs_nilai" not in r for r in rolls) and rolls[2]["grade"] == "BS"
    assert s["output_unit_cost"] == 9_000.0 and s["bs_nilai_nol"] == {"roll_ids": [], "panjang": 0.0}


async def test_BSK2_U3_semua_bs(klien, kepala_admin, db, rantai):
    mko = await _spk(klien, kepala_admin, rantai)
    s = await _terima(db, mko, [("BS", 5_000)])
    (bs,) = await _rolls(db, s["lots"])
    assert (bs["grade"], bs["unit_cost"], _nilai(bs)) == ("BS", 9_000.0, 45_000_000.0)
    assert "bs_nilai" not in bs and await _bernilai(db, bs["id"])   # Finance menurunkannya lewat daftar "Masih bernilai"
    assert s["output_unit_cost"] == 9_000.0 and s["bs_nilai_nol"] == {"roll_ids": [], "panjang": 0.0}


async def test_BSK2_U4_grade_bs_dihormati(klien, kepala_admin, db, rantai):
    d = rantai
    g = await db.products.find_one({"id": d["g"]}, {"_id": 0})
    pid = uid("prd")   # fixture: greige yang sama dengan grade master A
    await db.products.insert_one({**g, "id": pid, "sku": f"BSK2-A-{pid[-8:]}", "grade": "A"})
    mko = await _spk(klien, kepala_admin, d, output=pid)
    s = await _terima(db, mko, [("B", 4_000), ("BS", 1_000)])
    b, bs = await _rolls(db, s["lots"])
    assert (b["grade"], b["unit_cost"]) == ("B", 11_250.0)   # PP-17 (PG-1023) — dulu baris B diam-diam tersimpan A
    assert _nol_makloon(bs, mko), bs                          # baris BS tersimpan BS walau master A
    assert s["bs_nilai_nol"] == {"roll_ids": [bs["id"]], "panjang": 1_000.0}


async def test_BSK2_U8_ulang_terima(klien, kepala_admin, db, rantai, monkeypatch):
    from services import atomic_claim as saga
    from services import makloon_order_service as mos
    mko = await _spk(klien, kepala_admin, rantai)

    async def mati(*a, **k):
        raise RuntimeError("proses mati sebelum roll hasil lahir (uji BSK2)")

    asli = mos.create_inbound_roll
    monkeypatch.setattr(mos, "create_inbound_roll", mati)
    with pytest.raises(RuntimeError):
        await _terima(db, mko, ROLL_U1)
    monkeypatch.setattr(mos, "create_inbound_roll", asli)
    prog = (await langkah(db, mko))["receive_progress"]
    assert prog["bs_nilai_nol"] is True and prog.get("consumed") and not prog.get("lots")
    await _global_nol(False)   # pengaturan diubah di sela
    try:
        await saga.release("makloon_orders", mko, (await db.makloon_orders.find_one({"id": mko}))["saga_lock"]["token"])   # admin melepas kunci (Pengaturan › Kunci Saga)
        s = await _terima(db, mko, ROLL_U1)
    finally:
        await _global_nol(True)
    await _cek_u1(db, mko, s)


# ═══ Kiriman per kiriman ═════════════════════════════════════════════════════════════════════════════════════════════
async def _cek_u5(db, mko: str, k: dict) -> tuple:
    assert (k["material_value"], k["service_value"], k["value"]) == (480_000.0, 60_000.0, 540_000.0)
    a, bs = await _rolls(db, k["lots"])
    assert a["unit_cost"] == round(k["value"] / 50, 4) == 10_800.0 and _nilai(a) == k["value"]
    assert _nol_makloon(bs, mko), bs
    assert k["bs_nilai_nol"] == {"roll_ids": [bs["id"]], "panjang": 10.0}
    je = await jurnal(db, "subcon_receipt", f"{mko}:1:k1")
    assert jumlah(je, "1-1300") == 540_000.0 and jumlah(je, "1-1350") == -540_000.0
    return a, bs


async def test_BSK2_U5_per_kiriman(klien, kepala_admin, db, rantai):
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, rantai)
        k = await _kiriman(db, rantai, mko, [("A", 50), ("BS", 10)])
    await _cek_u5(db, mko, k)


async def test_BSK2_U6_kiriman_bs_saja(klien, kepala_admin, db, rantai):
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, rantai)
        k = await _kiriman(db, rantai, mko, [("BS", 20)])
    assert (k["material_value"], k["service_value"], k["value"]) == (160_000.0, 20_000.0, 180_000.0)
    (bs,) = await _rolls(db, k["lots"])
    assert (bs["grade"], bs["unit_cost"], _nilai(bs)) == ("BS", 9_000.0, 180_000.0)
    assert "bs_nilai" not in bs and await _bernilai(db, bs["id"])
    assert k["bs_nilai_nol"] == {"roll_ids": [], "panjang": 0.0}


async def test_BSK2_U7_tutup_kiriman_lewati_bs(klien, kepala_admin, db, rantai):
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, rantai)
        a, bs = await _cek_u5(db, mko, await _kiriman(db, rantai, mko, [("A", 50), ("BS", 10)]))
        s = await tutup(db, mko)
    tk = s["tutup_kiriman"]
    assert tk["nilai"] == 39_520_000.0 and [x["roll_id"] for x in tk["per_roll"]] == [a["id"]]
    a, bs = await _rolls(db, [{"roll_id": a["id"]}, {"roll_id": bs["id"]}])
    assert a["unit_cost"] == 801_200.0 and _nilai(a) == 40_060_000.0
    assert _nol_makloon(bs, mko) and _nilai(bs) == 0, bs
    je = await jurnal(db, "subcon_tutup_kiriman", f"{mko}:1")
    assert jumlah(je, "1-1300") == 39_520_000.0 and jumlah(je, "1-1350") == -39_520_000.0
    assert (s["status"], s["output_value"], s["output_unit_cost"]) == ("received", 40_060_000.0, 801_200.0)
    assert s["bs_nilai_nol"] == {"roll_ids": [bs["id"]], "panjang": 10.0}
