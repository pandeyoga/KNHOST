"""G7-T3 — penyelesaian kasus keuangan (uang muka pemasok dan pelanggan, saldo kredit toko, titipan bank, kwitansi): proses mati di tiap tulisan, dilanjutkan sendiri, hasil tetap satu.
Skenario bersama dengan uji MongoDB asli: `scripts/uji_mati/keuangan.py`; cara kerja: `test_GB_G7T_titik_mati._tiap_titik`."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, mati_tiap_titik  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("nama", ["kasus_selesai", "kasus_refund_pemasok", "kasus_uang_muka", "kasus_saldo_toko", "kasus_titipan", "kasus_kwitansi"])
async def test_mati_di_tiap_tulisan(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch):  # noqa: F811
    await mati_tiap_titik(nama, klien, kepala_admin, db, dunia_uang, mesin, monkeypatch)


async def test_dokumen_lain_sedang_dipakai_bukan_ditolak(klien, kepala_admin, db, dunia_uang, mesin):  # noqa: F811
    """Baris banknya sedang dikerjakan orang lain saat kasusnya diteruskan: niatnya tetap menunggu dan tuntas di putaran penyapu
    berikutnya; tidak ditandai gagal, karena yang gagal hanya diteruskan bila ditekan orang."""
    import keuangan as ku
    import test_GB_G7T_titik_mati as tm
    from core_utils import now_iso
    from pembantu_g7t3 import _tuakan_uang, jalan, serempak
    from services import niat
    siap, aksi, _ = ku.S["kasus_titipan"]
    c = await jalan(klien, kepala_admin, siap(serempak(db), dunia_uang))
    jalur, isi, kunci = aksi(c)
    mesin.update(aktif=True, n=0, k=5)   # mati sesudah niat kasus tersimpan
    try:
        await klien.post("/api" + jalur, headers={**kepala_admin, "X-Entity-Id": ku.KSC, "Idempotency-Key": kunci}, json=isi)
    except BaseException:  # noqa: BLE001 — proses mati
        pass
    finally:
        mesin.update(aktif=False)

    async def putaran():
        await tm._tuakan(db)
        await _tuakan_uang(db)
        if kunci_orang:
            await db.bank_statement_lines.update_one({"id": c["stl"]}, {"$set": {"saga_lock": kunci_orang}})
        await niat.sapu()
        return await db.finance_cases.find_one({"id": c["id"]}, {"_id": 0})
    kunci_orang = {"action": "to_holding", "by": "Orang lain", "token": "lk_lain", "started_at": now_iso()}
    d = await putaran()
    assert (d["status"], d["resolution_intent"]["status"]) == ("open", "pending") and d.get("gl_status") != "failed", d.get("gl_error")
    await db.bank_statement_lines.update_one({"id": c["stl"]}, {"$unset": {"saga_lock": ""}})
    kunci_orang = None
    d = await putaran()
    assert (d["status"], d["resolution_intent"]["status"]) == ("resolved", "done")
