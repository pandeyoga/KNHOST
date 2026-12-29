"""ALUR-KIRIM — HP tahu petugas yang hanya bekerja di Transit, jadi tab bawahnya Pengiriman, bukan Keluar yang selalu kosong."""
import pytest

from tests_mem import pembantu_alur as pa

pytestmark = pytest.mark.anyio


async def test_petugas_transit_dikenali_dari_gudang_tugasnya(klien, db, akun, sesi, kepala_admin):
    d = await pa.buat_dunia(db, akun, sesi, kepala_admin)

    async def tanda(h):
        r = await klien.get("/api/wms/hp/ringkas", headers=h)
        assert r.status_code == 200, r.text
        return r.json()["di_transit"]
    assert [await tanda(d["h"][s]) for s in ("transit", "woven", "dua")] == [True, False, False]
    keduanya = await akun("warehouse")
    await db.users.update_one({"id": keduanya["id"]}, {"$set": {"location_warehouse_ids": [d["w"]["transit"], d["w"]["woven"]]}})
    assert not await tanda(await sesi(keduanya)) and not await tanda(d["h_log"])      # yang juga memegang gudang penyimpanan tetap mendapat Keluar
