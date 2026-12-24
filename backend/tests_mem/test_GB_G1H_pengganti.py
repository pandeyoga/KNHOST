"""G1-H (tinjauan 4) — barang pesanan khusus yang ditolak QC butuh barang pengganti.

Dulu PO yang sudah diterima dianggap memenuhi walau semua isinya ditolak: panel "sisa 0" dan tombol beli menjawab berhasil
tanpa berbuat apa-apa."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, tanpa_rujukan_roll, uid
from pembantu_g6a import po_hidup
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _buat_pr, d  # noqa: F401
from test_GB_G1H_pr_kedua import _pesanan, _pr, _tombol
from test_GB_G1H_satu_jumlah import _barang

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _ditolak(db, d, po, v, tolak, *, retur=None):
    """PO diterima penuh, `tolak` yard-nya ditolak QC; `retur` = pilihan penyelesaian retur ke pemasok yang belum disetujui."""
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "completed", "items": [{**po["items"][0], "received_qty": 100}]}})
    await db.wms_tasks.insert_one({
        "id": uid("wt"), "flow_type": "inbound", "po_id": po["id"], "po_number": po["po_number"], "product_id": v, "warehouse_id": d["wh"],
        "entity_id": KSC, "quantity": 100, "received_qty": 100, "unit": "yard", "status": "qc_rejected" if tolak == 100 else "completed",
        "qc_accept_qty": 100 - tolak, "qc_reject_qty": tolak, "created_at": now_iso()})
    if retur:
        rid = uid("pret")
        await db.purchase_returns.insert_one({
            "id": rid, "number": rid, "po_id": po["id"], "entity_id": KSC, "source": "qc_reject", "status": "pending_approval",
            "remedy": {"choice": retur, "po_applied": False}, "items": [{"product_id": v, "quantity": tolak, "qty_base": tolak, "unit": "yard"}]})
        return rid


async def _dibeli(klien, h, db, d):
    od, v = await _pesanan(klien, h, db, d)
    await _buat_pr(klien, h, od)
    assert (await _tombol(klien, h, od, d)).status_code == 200
    return od, v, (await po_hidup(db, v))[0]


@pytest.mark.parametrize("tolak", [100, 40])
async def test_ditolak_qc_dibelikan_penggantinya(klien, kepala_admin, db, d, tolak):  # noqa: F811
    od, v, po = await _dibeli(klien, kepala_admin, db, d)
    await _ditolak(db, d, po, v, tolak)
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["pengganti"], n["can_create_pr"]) == ("replacement", tolak, tolak, True)
    assert any(f"{tolak} yard ditolak QC" in w and "pengganti" in w for w in n["warnings"])
    assert (await _pr(klien, kepala_admin, d, (v, tolak + 10))).status_code == 409   # penggantinya boleh, lebihnya beralasan
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200 and not r.json()["result"].get("skipped"), r.text
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, v)] == [100, tolak]
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["pengganti"], n["lebih"]) == ("realized", 0, 0, 0)
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.json()["result"].get("skipped") and len(await po_hidup(db, v)) == 2


async def test_pengganti_lewat_buat_pr(klien, kepala_admin, db, d):  # noqa: F811
    od, v, po = await _dibeli(klien, kepala_admin, db, d)
    await _ditolak(db, d, po, v, 100)
    r = await _buat_pr(klien, kepala_admin, od)
    assert r.status_code == 200 and r.json()["pr"]["items"][0]["quantity"] == 100, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (n["can_create_pr"], n["status"], n["lebih"]) == (False, "replacement", 0)   # sudah diminta, belum dibeli
    assert (await _buat_pr(klien, kepala_admin, od)).status_code == 400


async def test_pemasok_mengirim_pengganti_tidak_dibeli_lagi(klien, kepala_admin, db, d):  # noqa: F811
    """Retur "Ganti barang": pemasoknya yang mengirim pengganti, jadi panel tidak menyuruh membeli."""
    od, v, po = await _dibeli(klien, kepala_admin, db, d)
    rid = await _ditolak(db, d, po, v, 100, retur="replace")
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["can_create_pr"]) == ("realized", 0, False)
    assert any("ditolak QC" in w and rid in w for w in n["warnings"])
    await db.purchase_returns.update_one({"id": rid}, {"$set": {"status": "rejected"}})   # returnya ditolak: tidak ada pengganti
    assert (await _barang(klien, kepala_admin, od))["sisa_beli"] == 100


async def test_potong_tagihan_tidak_dihitung_dua_kali(klien, kepala_admin, db, d):  # noqa: F811
    od, v, po = await _dibeli(klien, kepala_admin, db, d)
    rid = await _ditolak(db, d, po, v, 40, retur="bill_cut")
    assert (await _barang(klien, kepala_admin, od))["sisa_beli"] == 40
    await db.purchase_returns.update_one({"id": rid}, {"$set": {"status": "approved", "remedy.po_applied": True}})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.returned_qty": 40}})
    assert (await _barang(klien, kepala_admin, od))["sisa_beli"] == 40


async def test_tolakan_kecil_dalam_toleransi_tidak_menyuruh_membeli(klien, kepala_admin, db, d):  # noqa: F811
    """Batasnya sama dengan syarat "Siap": toleransi terima 2 %."""
    od, v, po = await _dibeli(klien, kepala_admin, db, d)
    await _ditolak(db, d, po, v, 2)
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["can_create_pr"]) == ("realized", 0, False)
