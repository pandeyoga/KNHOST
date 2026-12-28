"""PP-02 — "Retur: bukti foto wajib saat inspeksi" dijaga di pintu yang benar-benar menutup inspeksinya: SPK Inspeksi retur.

Dulu sakelarnya hanya diperiksa cara lama menutup inspeksi di layar retur; penutupan SPK, satu-satunya yang punya tombol, meloloskannya."""
import base64

import pytest

from pembantu_rqc import KSC, PNG, dunia_rqc, larik_bertapis
from pembantu_rqc_qc import isi_baris, retur_lama_disetujui, spk_retur, tugaskan, tutup_spk

pytestmark = pytest.mark.anyio
SAKELAR = "returns.evidence_required_inspect"


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture
async def siap(klien, db, kepala_admin):
    """Retur tanpa lampiran apa pun, SPK-nya sudah diperiksa, tinggal ditutup. → (retur, spk, roll, atur sakelar)"""
    from services import config_resolver as cr

    async def sakelar(nyala: bool):
        await cr.set_value(SAKELAR, nyala, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-02")
    dunia = await dunia_rqc(db)
    sr = await retur_lama_disetujui(db, dunia)
    await db.sales_returns.update_one({"id": sr}, {"$set": {"attachments": []}})
    r = await klien.post(f"/api/sales-returns/{sr}/spk", headers=kepala_admin)
    assert r.status_code == 200, r.text
    spk = await tugaskan(klien, kepala_admin, (await spk_retur(sr))["id"])
    roll = dunia["rolls"]["RX"]["id"]
    assert (await isi_baris(klien, kepala_admin, spk["id"], roll, grade="A", actual_qty=50)).status_code == 200
    await sakelar(True)
    yield sr, spk["id"], roll, sakelar
    await sakelar(False)


async def _ditolak(klien, db, h, sr, spk):
    sebelum = await db.inspections.find_one({"id": spk})
    r = await tutup_spk(klien, h, spk)
    nomor = (await db.sales_returns.find_one({"id": sr}))["number"]
    assert r.status_code == 400 and "foto" in r.json()["detail"] and nomor in r.json()["detail"], r.text
    assert await db.inspections.find_one({"id": spk}) == sebelum, "yang ditolak tidak menulis apa pun"
    assert (await db.sales_returns.find_one({"id": sr}))["status"] == "inspecting"


async def _bukti(klien, h, sr):
    return (await klien.get(f"/api/sales-returns/{sr}", headers=h)).json()["evidence"]


async def test_tanpa_foto_ditolak_lalu_diterima_dengan_foto_hasil_periksa(klien, db, kepala_admin, siap):
    sr, spk, roll, _ = siap
    assert "inspect" in (await _bukti(klien, kepala_admin, sr))["missing_for"]
    await _ditolak(klien, db, kepala_admin, sr, spk)
    foto = {"id": "f1", "name": "kain.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}
    r = await isi_baris(klien, kepala_admin, spk, roll, grade="A", actual_qty=50, photos=[foto])
    assert r.status_code == 200, r.text
    assert "inspect" not in (await _bukti(klien, kepala_admin, sr))["missing_for"], "layar retur tidak lagi menagih foto yang sudah ada"
    r = await tutup_spk(klien, kepala_admin, spk)
    assert r.status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": sr}))["status"] == "inspected"


async def test_lampiran_retur_dihitung_kecuali_yang_sudah_dihapus(klien, db, kepala_admin, siap):
    sr, spk, _roll, _ = siap
    await db.sales_returns.update_one({"id": sr}, {"$set": {"attachments": [{"id": "att1", "filename": "a.png", "is_deleted": True}]}})
    await _ditolak(klien, db, kepala_admin, sr, spk)
    await db.sales_returns.update_one({"id": sr}, {"$push": {"attachments": {"id": "att2", "filename": "b.png"}}})
    assert (await tutup_spk(klien, kepala_admin, spk)).status_code == 200


async def test_sakelar_mati_boleh_menyusul(klien, db, kepala_admin, siap):
    _sr, spk, _roll, sakelar = siap
    await sakelar(False)
    assert (await tutup_spk(klien, kepala_admin, spk)).status_code == 200
