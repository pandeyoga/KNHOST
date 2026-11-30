"""Tinjauan akhir G6 — kursi tutup M-2: butir tutup buku G6-A T7 `tunai_belum_disetor` dan `kas_menunggu` menyaring
dokumen menurut TANGGAL BUKU WIB (`book_date.tanggal_buku`), bukan stempel UTC mentah dibanding "<akhir>T23:59:59".

Titipan / kas keluar manual yang lahir 1 Des 2026 00.00–06.59 WIB (stempel `2026-11-30T17:xxZ`, tanggal tidak diketik)
dulu tercantum di daftar periksa NOVEMBER. Sekarang masuk Desember; yang lahir 30 Nov WIB tetap November.

Diangkat dari probe `probe-tutup/test_pt_lintas.py::test_K1` (+ varian `kas_menunggu`). Fixture disisipkan langsung.
"""
import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _butir(klien, kepala_admin, key: str, bulan: str) -> dict:
    r = await klien.get("/api/finance/closing/checklist", headers={**kepala_admin, "X-Entity-Id": KSC},
                        params={"period_type": "month", "period_key": bulan, "entity_id": KSC})
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["items"] if x["key"] == key)


async def test_G6fix_M2_U1_titipan_1_des_wib_bukan_november(klien, db, kepala_admin):
    for hid, nomor, jam in (("hold_g6fx_k1a", "TTP-G6FX-DES", "2026-11-30T17:20:00+00:00"),    # 1 Des 00.20 WIB
                            ("hold_g6fx_k1b", "TTP-G6FX-NOV", "2026-11-30T16:50:00+00:00")):   # 30 Nov 23.50 WIB
        await db.cash_holdings.insert_one({
            "id": hid, "number": nomor, "entity_id": KSC, "holder_user_id": "u1", "holder_name": "Sales",
            "receipt_id": f"rcp_{hid}", "amount": 250000.0, "deposited_amount": 0.0, "deposit_ids": [],
            "status": "dipegang", "received_at": jam, "gl_status": "posted", "created_at": jam})   # FIXTURE
    nov = (await _butir(klien, kepala_admin, "tunai_belum_disetor", "2026-11"))["rincian"]["titipan"]["nomor"]
    des = (await _butir(klien, kepala_admin, "tunai_belum_disetor", "2026-12"))["rincian"]["titipan"]["nomor"]
    assert "TTP-G6FX-DES" not in nov and "TTP-G6FX-NOV" in nov, nov
    assert {"TTP-G6FX-DES", "TTP-G6FX-NOV"} <= set(des), des   # belum disetor sampai akhir Desember: keduanya


async def test_G6fix_M2_U2_kas_keluar_manual_1_des_wib_bukan_november(klien, db, kepala_admin):
    for cid, nomor, tgl in (("pkk_g6fx_a", "PKK-G6FX-DES", "2026-11-30T17:20:00+00:00"),   # stempel UTC = 1 Des WIB
                            ("pkk_g6fx_b", "PKK-G6FX-NOV", "2026-11-30")):                 # tanggal diketik
        await db.cash_out_requests.insert_one({"id": cid, "number": nomor, "entity_id": KSC, "amount": 100000.0,
                                               "status": "menunggu_persetujuan", "txn_date": tgl})   # FIXTURE
    nov = (await _butir(klien, kepala_admin, "kas_menunggu", "2026-11"))["rincian"]
    nomor = (nov.get("kas keluar manual (PKK)") or {}).get("nomor") or []
    assert "PKK-G6FX-DES" not in nomor and "PKK-G6FX-NOV" in nomor, nov
