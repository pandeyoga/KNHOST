"""Perbaikan G4 putaran susulan NB-2 (Important) — pemindai INV-CB-02 (`contra_bon_scan`, dipakai
`scripts/verify_data_integrity.py` L4-CB) mengabaikan pembayaran kontrabon & entri pelunasan tagihan yang DIBATALKAN.

RR1: kontrabon 2 × 700.000 dibayar, pembayarannya dibatalkan di tingkat kontrabon, lalu dibayar ulang 1.400.000 (data
sah: 2-1120 = buku pembantu). Dulu `totals_mismatch` menjumlah 2.800.000 ≠ 1.400.000 dan `settlement_mismatch`
1.400.000 ≠ 700.000 per faktur → gate merah palsu. Satu definisi dengan `recompute` (pembayaran batal tidak dihitung).
"""
import pytest

from g4fix_kontrabon_bantu import KSC, bayar, batal_bayar, kontrabon_biaya_lunas, siapkan
from pembantu import saldo_akun

SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "NB2"))
    return SIMPAN


async def test_G4fix_NB2_RR1_gate_inv_cb_02_sesudah_batal_lalu_bayar_ulang(klien, db, siap):
    from services import contra_bon_scan as cbn
    hutang_awal = await saldo_akun("2-1120", KSC)
    cb, _ids, pay = await kontrabon_biaya_lunas(klien, db, siap)
    mine = lambda rows: [r for r in rows if r.get("number") == cb["number"]]  # noqa: E731
    assert not mine(await cbn.totals_mismatch()) and not mine(await cbn.settlement_mismatch())
    r = await batal_bayar(klien, siap["h"], cb["id"], pay["id"])
    assert r.status_code == 200, r.text
    assert not mine(await cbn.totals_mismatch())          # terbuka lagi: Σ pembayaran sah = 0
    r = await bayar(klien, siap["h"], cb["id"], 1_400_000, f"nb2-ulang-{cb['id']}")
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    assert await saldo_akun("2-1120", KSC) == hutang_awal   # buku besar = buku pembantu (dua tagihan lunas)
    tot, settle = mine(await cbn.totals_mismatch()), mine(await cbn.settlement_mismatch())
    assert not tot and not settle, (tot, settle)
    # Gate L4-CB `scripts/verify_data_integrity.py` (lapisan yang sama, dijalankan atas database uji modul ini).
    import importlib.util
    from pathlib import Path
    jalur = Path(__file__).resolve().parents[2] / "scripts" / "verify_data_integrity.py"
    spec = importlib.util.spec_from_file_location("vdi_g4fix_nb2", jalur)
    vdi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vdi)
    gagal = vdi.results["fail"]
    await vdi.layer_contra_bon_invariants(db)
    assert vdi.results["fail"] == gagal, vdi.results


async def test_G4fix_NB2_pembayaran_batal_tetap_tidak_menutupi_kekurangan(klien, db, siap):
    """Pengecualian hanya untuk entri BATAL: kontrabon lunas yang pelunasan faktur aktifnya kurang tetap merah."""
    from services import contra_bon_scan as cbn
    cb, ids, _pay = await kontrabon_biaya_lunas(klien, db, siap)
    b = await db.vendor_bills.find_one({"id": ids[0]}, {"_id": 0})
    await db.vendor_bills.update_one({"id": ids[0], "payments.id": b["payments"][0]["id"]},
                                     {"$set": {"payments.$.voided": True}})
    settle = [r for r in await cbn.settlement_mismatch() if r.get("number") == cb["number"]]
    assert [r["bill"] for r in settle] == [b["bill_number"]], settle
