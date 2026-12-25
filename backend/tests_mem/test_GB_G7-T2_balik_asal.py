"""G7-T2 (temuan pemeriksa B1 dan M2) — retur beli yang dibalik mengembalikan roll ke status ASALNYA, dan Diskon retur jual dua tahap
boleh diputus tanpa foto sesudah roll itu selesai diperiksa.

B1: roll yang masih menunggu QC kedatangan, diretur, diterima pemasok, lalu returnya dibalik, dulu langsung "tersedia" dan bisa
dijual. Yang dikunci karantina hanya selama retur berjalan (asalnya tersedia) tetap harus kembali tersedia."""
from __future__ import annotations

import importlib

import pytest

from pembantu_rqc import ambil, buat_qc2, dunia_rqc, pindai, proses_uang, setujui
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

_rb = importlib.import_module("tests_mem.test_GB_G7-T2_retur_beli")
rekening, mesin = _rb.rekening, _rb.mesin
pytestmark = pytest.mark.anyio
PELAKU = {"id": "u_mdq", "name": "Uji MD Quality"}


async def _retur(db, asal, qty=70.0):
    """Dua roll 50 yd berstatus `asal`; retur ke pemasok 70 yd = roll pertama utuh + potongan 20 dari roll kedua."""
    from services import roll_state
    c = await _rb._benih(db, ret={**_rb.RMA, "qty": qty})
    if asal == "quarantine":
        await roll_state.transition(c["rolls"], "quarantine", from_="available", reason="diterima, menunggu QC", action="grn",
                                    extra_set={"qc_task_id": f"in_{c['t']}"})
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"items.0.roll_ids": c["rolls"]}})
    return c


async def _tekan(klien, h, c, *langkah):
    for jalur, isi in langkah:
        r = await klien.post(f"/api/purchase-returns/{c['ret']}/{jalur}", headers=h, json=isi)
        assert r.status_code == 200, (jalur, r.text)


SAMPAI_DITERIMA = (("approve", {}), ("ship-to-supplier", {}), ("supplier-accept", {"outcome": "ap_credit"}))
BALIK = ("reverse", {"notes": "uji balik"})


async def _keadaan(db, c):
    rolls = await db.inventory_rolls.find({"$or": [{"id": {"$in": c["rolls"]}}, {"parent_roll_id": {"$in": c["rolls"]}}]}, {"_id": 0}).to_list(10)
    b = await db.inventory_balances.find_one({"product_id": c["pid"], "warehouse_id": c["wid"]}) or {}
    return rolls, sorted((r["length_remaining"], r["status"]) for r in rolls), (b.get("available_qty") or 0, b.get("on_hand_qty") or 0)


@pytest.mark.parametrize("asal", ["quarantine", "available"])
@pytest.mark.parametrize("data_lama", [False, True])
async def test_balik_retur_beli_kembali_ke_status_asal(klien, kepala_admin, db, asal, data_lama):
    c = await _retur(db, asal)
    await _tekan(klien, kepala_admin, c, *SAMPAI_DITERIMA)
    if data_lama:   # roll yang keluar sebelum status asalnya dicatat di rollnya: dibaca dari riwayat statusnya
        await db.inventory_rolls.update_many({"id": {"$in": c["rolls"]}}, {"$unset": {"returned_from_status": 1}})
    await _tekan(klien, kepala_admin, c, BALIK)
    rolls, status, saldo = await _keadaan(db, c)
    assert status == [(20, asal), (30, asal), (50, asal)], status
    assert saldo == ((100, 100) if asal == "available" else (0, 100)), saldo
    assert not [r for r in rolls if r.get("supplier_return_ref") or r.get("returned_ref")], rolls


@pytest.mark.parametrize("asal", ["quarantine", "available"])
async def test_balik_roll_yang_ditahan_md_quality(klien, kepala_admin, db, asal):
    """MD Quality menahan warnanya selagi rollnya di pemasok: sesudah dibalik tetap ditahan, dan begitu lepas kembali ke asalnya."""
    from services import roll_hold_service as rh
    c = await _retur(db, asal, qty=100.0)
    await _tekan(klien, kepala_admin, c, *SAMPAI_DITERIMA)
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {
        "inspection": {"hold": {"held": True, "reason": "warna beda", "by": PELAKU["name"], "at": "2026-12-25T00:00:00+00:00"}}}})
    await _tekan(klien, kepala_admin, c, BALIK)
    satu, dua = [await db.inventory_rolls.find_one({"id": r}, {"_id": 0}) for r in c["rolls"]]
    assert (satu["status"], dua["status"]) == ("blocked", asal), (satu["status"], dua["status"])
    assert (await _keadaan(db, c))[2] == ((50, 100) if asal == "available" else (0, 100))
    await rh.lepas(satu["id"], [rh.MD], "warnanya diterima", PELAKU)
    assert (await db.inventory_rolls.find_one({"id": satu["id"]}))["status"] == asal


@pytest.mark.parametrize("asal,dinilai,jadi", [("quarantine", False, "quarantine"), ("quarantine", True, "available"), ("available", False, "available")])
async def test_barang_yang_ditolak_pemasok_dan_belum_qc_tetap_menunggu_qc(klien, kepala_admin, db, asal, dinilai, jadi):
    """Aturan yang sama saat pemasok menolak dan barangnya kembali: yang belum diperiksa menunggu QC lagi, kecuali gudang menilai
    mutunya saat barang kembali."""
    c = await _retur(db, asal, qty=100.0)
    nilai = {"regrade": [{"roll_id": r, "grade": "B"} for r in c["rolls"]]} if dinilai else {}
    await _tekan(klien, kepala_admin, c, ("approve", {}), ("ship-to-supplier", {}), ("supplier-reject", {"reason": "uji"}), ("goods-back", nilai))
    assert [s for _, s in (await _keadaan(db, c))[1]] == [jadi, jadi]


async def test_diskon_sesudah_qc_tidak_minta_foto(klien, sesi, kepala_admin, db):
    """Dua roll di QC Rancamalang; hanya B1 yang selesai diperiksa. Diskon tanpa foto sah untuk B1, belum untuk B2."""
    d = await dunia_rqc(db)
    b1, b2, h = d["rolls"]["B1"], d["rolls"]["B2"], await sesi(d["sales"])
    [ret] = await buat_qc2(klien, h, d, [{"kode": "B1"}, {"kode": "B2"}])
    rid, nos = ret["id"], [b1["roll_no"], b2["roll_no"]]
    await setujui(klien, kepala_admin, rid)
    spk = (await tugaskan(klien, kepala_admin, (await spk_retur(rid))["id"]))["id"]
    await ambil(klien, h, rid, nos)
    await pindai(klien, kepala_admin, rid, "received", nos, d["rcm"])
    r = await klien.post(f"/api/sales-returns/{rid}/compensation", headers=kepala_admin, json={
        "lines": [{"kind": "discount", "product_id": d["produk"], "qty": 10, "amount": 100_000}], "note": "diskon dari hasil QC"})
    assert r.status_code == 200, r.text
    r = await isi_baris(klien, kepala_admin, spk, b1["id"], grade="B", actual_qty=10, fate="stok", cause="pemasok")
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b2["id"]: "discount"}, payout="store_credit")
    assert r.status_code in (400, 409) and "Sebelum QC" in r.text, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "discount"}, payout="store_credit")
    assert r.status_code == 200, r.text


async def _pilih_roll(db, c, qty):
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"items.0.roll_ids": c["rolls"], "items.0.quantity": qty}})


@pytest.mark.parametrize("langkah", ["supplier-accept", "reverse"])
async def test_sebagian_roll_yang_dikunci_mati_di_tengah(klien, kepala_admin, db, mesin, langkah):
    """Roll pilihan 50 + 20 dari 50, dikunci karantina selama retur berjalan. Diterima pemasok: sisa 30 kembali tersedia; dibalik:
    semuanya tersedia lagi. Mati di titik mana pun sama hasilnya."""
    async def siapkan():
        c = await _rb._benih(db, ret={**_rb.RMA, "qty": 70.0})
        await _pilih_roll(db, c, 70.0)
        await _tekan(klien, kepala_admin, c, *(SAMPAI_DITERIMA if langkah == "reverse" else SAMPAI_DITERIMA[:2]))
        return c
    c = await siapkan()
    await _tekan(klien, kepala_admin, c, (langkah, {"notes": "uji", "outcome": "ap_credit"}))
    assert (await _keadaan(db, c))[1] == [(20, "available" if langkah == "reverse" else "returned_supplier"), (30, "available"),
                                          (50, "available" if langkah == "reverse" else "returned_supplier")]
    await _rb._jalankan(db, klien, kepala_admin, mesin, siapkan, _rb._jalur(langkah, {"notes": "uji", "outcome": "ap_credit"}))
