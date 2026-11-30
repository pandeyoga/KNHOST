"""G5 perbaikan akhir — M-1 titipan (probe PT1 peninjau, diangkat apa adanya + kasus pembanding): Terima Lapor titipan
ikut aturan perbaikan G4 M-7 (`7fb2434`) × G5-A T2 "Lapor titipan".

PT1 — Lapor titipan dibuat Finance A; Terima pertama oleh Finance B menerbitkan kwitansi titipan TUNTAS lalu mati sebelum
      laporan ditandai diterima (laporan `memproses`, klaim basi). Layar (penilaian_terima, aturan M-7) menyalakan tombol
      Terima untuk A. Harapan aman (M-7): `POST /payment-reports/{id}/terima` oleh A = penuntasan (200, kwitansi yang sama),
      bukan 403 empat mata.
PT2 — pembanding: tanpa kwitansi tuntas, pelapor yang sama tetap ditolak D3 (403) dan layar mematikan tombolnya.

    python -m pytest backend/tests_mem/test_G5F_8_titipan_d3_penuntasan.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from test_G4B_T1_kelebihan_titipan import KSC, PDF, _id, _isi, _kwitansi, _laporan, _rekening

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_probe_titipan"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    A = await _rekening(klien, kepala_admin, name="BCA Penerimaan PT1", account_number="434-555-1111",
                        show_on_documents=True)
    cus = _id("cus")
    await db.customers.insert_one({"id": cus, "name": "Toko PT1", "entity_id": KSC, "status": "active"})
    fin, fin2 = await akun("finance"), await akun("finance")
    return {"A": A, "cus": cus, "fin": fin, "fin2": fin2, "h_fin": await sesi(fin), "h_fin2": await sesi(fin2)}


def _klaim_basi():
    from services import payment_report_service as prs
    at = (datetime.now(timezone.utc) - timedelta(minutes=prs.KLAIM_BASI_MENIT + 5)).isoformat()
    return {"token": "klaim_lama", "by": "usr_lama", "by_name": "Finance B", "at": at}


async def test_PT1_pelapor_menuntaskan_terima_titipan_yang_kwitansinya_sudah_ada(klien, db, siap):
    from services import ar_receipt_service as ars
    from services import payment_report_service as prs
    r = await klien.post(f"/api/customers/{siap['cus']}/payment-reports", headers=siap["h_fin"],
                         json=_isi(siap, 750_000))
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_fin"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    lap = await _laporan(db, rep["id"])
    kw = await ars.create_receipt(prs.isi_kwitansi_titipan(lap),
                                  {"id": siap["fin2"]["id"], "name": siap["fin2"]["name"], "role": "finance"})
    assert kw.get("effects_done") is not False
    await db.payment_reports.update_one({"id": rep["id"]}, {"$set": {"status": "memproses", "claim": _klaim_basi()}})
    r = await klien.get(f"/api/customers/{siap['cus']}/payment-reports", headers=siap["h_fin"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    print("PT1 terima_kontrol layar:", baris.get("terima_kontrol"))
    assert baris["terima_kontrol"] == {"ditolak": False, "pesan": ""}, baris        # tombol menyala (M-7)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    print("PT1 terima:", r.status_code, r.text[:300])
    assert r.status_code == 200, r.text
    assert [k["id"] for k in await _kwitansi(db, rep["id"])] == [kw["id"]]



async def test_PT2_tanpa_kwitansi_tuntas_pelapor_tetap_ditolak_d3(klien, db, siap):
    r = await klien.post(f"/api/customers/{siap['cus']}/payment-reports", headers=siap["h_fin"],
                         json=_isi(siap, 650_000))
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=siap["h_fin"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/customers/{siap['cus']}/payment-reports", headers=siap["h_fin"])
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert baris["terima_kontrol"]["ditolak"] is True, baris
    r = await klien.post(f"/api/payment-reports/{rep['id']}/terima", headers=siap["h_fin"])
    assert r.status_code == 403, r.text
    assert await _kwitansi(db, rep["id"]) == []
