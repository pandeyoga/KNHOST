"""Tinjauan akhir G6 kursi makloon I-2 — kiriman per kiriman (G6-B O9-4) yang GAGAL DI TENGAH (sesudah bahan dipotong,
`kiriman_progress` tertinggal, kunci saga `failed`). Sesudah admin melepas kunci di Pengaturan › Kunci Saga:
  * kiriman lain (GRN lain), penerimaan akhir, tutup langkah, dan batal SPK langkah itu DITOLAK 409 tanpa tulisan, dengan
    pesan yang menunjuk GRN tertunda; dulu GRN lain menimpa kemajuan (bahan dipotong dua kali, PK3) dan penerimaan akhir
    mengabaikannya (kiriman yatim, 409 "sudah tidak menunggu kiriman" selamanya, PK3b);
  * GRN yang gagal ditutup ulang melanjutkan dari potretnya (bahan tidak dipotong dua kali), lalu pintu lain terbuka;
  * layar Kunci Saga melihat efek kiriman (mutasi `source_document = <SPK>:<langkah>`, jurnal `<SPK>:<langkah>:k<n>`,
    tagihan `kiriman:<GRN>`) dan kiriman setengah jalan, sehingga pelepasan kunci meminta pengakuan.
Probe peninjau PK3 dan PK3b diangkat ke sini. Kerangka: G6-B T5 (benang 1.000 kg = Rp 40.000.000, perkiraan 5.000 yd).
"""
from __future__ import annotations

import uuid

import pytest
from fastapi import HTTPException

from test_G6B_T5_kiriman_sebagian import akhir, kiriman, langkah, mode, sisa_mitra, spk, wip_spk  # noqa: F401
from test_MK0_makloon_cepat import KSC, _filter_larik, rantai  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
def mati(monkeypatch):
    """Konsumsi bahan kiriman berhasil, lalu proses mati (galat) sebelum kemajuan berikutnya tersimpan."""
    from services import makloon_kiriman_service as mks
    asli = mks._konsumsi

    async def mati_sesudah_konsumsi(*a, **k):
        await asli(*a, **k)
        raise HTTPException(status_code=500, detail="proses mati sesudah bahan dikonsumsi (uji)")

    class Saklar:
        def nyala(self):
            monkeypatch.setattr(mks, "_konsumsi", mati_sesudah_konsumsi)

        def mati(self):
            monkeypatch.setattr(mks, "_konsumsi", asli)
    return Saklar()


async def _gagal_di_tengah(klien, h, db, d, mati, *, grn_id):
    """SPK per kiriman; GRN `grn_id` 2.000 yd mati sesudah 400 kg (Rp 16 jt) dipotong; admin melepas kunci."""
    from services import atomic_claim as saga
    mko = await spk(klien, h, db, d)
    mati.nyala()
    with pytest.raises(HTTPException):
        await kiriman(db, d, mko, 2_000, grn_id=grn_id)
    mati.mati()
    s = await langkah(db, mko)
    assert s["kiriman_progress"]["grn_id"] == grn_id and not s.get("partial_receipts")
    assert await sisa_mitra(db, mko) == (600.0, 24_000_000.0)
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "saga_lock": 1})
    assert o["saga_lock"].get("failed_at")
    await saga.release("makloon_orders", mko, (await db.makloon_orders.find_one({"id": mko}))["saga_lock"]["token"])          # admin melepas kunci (Pengaturan › Kunci Saga)
    return mko


async def _ditolak(coro, grn_id):
    with pytest.raises(HTTPException) as exc:
        await coro
    assert exc.value.status_code == 409
    pesan = str(exc.value.detail)
    assert grn_id[-6:] in pesan and "tutup ulang" in pesan.lower(), pesan
    return pesan


async def test_I2_PK3_grn_lain_ditolak_sampai_grn_gagal_dituntaskan(klien, kepala_admin, db, rantai, mati):
    from services import makloon_rekon_service as rekon
    d = rantai
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    ga, gb = f"grn_i2a_{uuid.uuid4().hex[:6]}", f"grn_i2b_{uuid.uuid4().hex[:6]}"
    async with mode("per_kiriman"):
        mko = await _gagal_di_tengah(klien, kepala_admin, db, d, mati, grn_id=ga)
        sebelum = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        await _ditolak(kiriman(db, d, mko, 1_000, grn_id=gb), ga)
        sesudah = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert sesudah["steps"] == sebelum["steps"] and "saga_lock" not in sesudah   # tanpa tulisan, tanpa kunci
        assert await db.vendor_bills.count_documents({"receive_op_id": f"kiriman:{gb}"}) == 0
        await kiriman(db, d, mko, 2_000, grn_id=ga)       # GRN A ditutup ulang → lanjut dari potretnya
        await kiriman(db, d, mko, 1_000, grn_id=gb)       # baru GRN B
    s = await langkah(db, mko)
    assert "kiriman_progress" not in s
    kir = [(k["grn_id"], k["n"], k["fraction"], k["material_value"]) for k in s["partial_receipts"]]
    assert kir == [(ga, 1, 0.4, 16_000_000.0), (gb, 2, round(1_000 / 3_000, 6), 8_000_000.0)]
    assert await sisa_mitra(db, mko) == (400.0, 16_000_000.0)
    bahan = round(sum(float(k["material_value"]) for k in s["partial_receipts"]), 2)
    assert round(bahan + 16_000_000.0, 2) == 40_000_000.0
    assert await wip_spk(db, mko) == 16_000_000.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_I2_PK3b_penerimaan_akhir_tutup_dan_batal_ditolak_selama_kiriman_tertunda(
        klien, kepala_admin, db, rantai, mati):
    from services import makloon_rekon_service as rekon
    from services.makloon_order_service import cancel_order, tutup_langkah_kiriman
    d = rantai
    awal = (await rekon.rekonsiliasi(KSC))["wip"]["selisih"]
    ga = f"grn_i2c_{uuid.uuid4().hex[:6]}"
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 1_000)                  # kiriman ke-1 tuntas (tutup langkah jadi sah)
        from services import atomic_claim as saga
        mati.nyala()
        with pytest.raises(HTTPException):
            await kiriman(db, d, mko, 1_000, grn_id=ga)
        mati.mati()
        await saga.release("makloon_orders", mko, (await db.makloon_orders.find_one({"id": mko}))["saga_lock"]["token"])
        sebelum = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        await _ditolak(akhir(db, mko, 2_900), ga)
        with _filter_larik():
            await _ditolak(tutup_langkah_kiriman(mko, 1, actor_name="Uji G6fix I-2"), ga)
            await _ditolak(cancel_order(mko, reason="batal saat kiriman tertunda", actor_name="Uji G6fix I-2"), ga)
        sesudah = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert sesudah["steps"] == sebelum["steps"] and sesudah["status"] == sebelum["status"]
        assert "saga_lock" not in sesudah
        await kiriman(db, d, mko, 1_000, grn_id=ga)       # dituntaskan dari potret
        s = (await akhir(db, mko, 2_900))["steps"][0]
    assert s["status"] == "received" and len(s["partial_receipts"]) == 2 and "kiriman_progress" not in s
    assert s["actual_output_qty"] == 4_900.0
    assert await sisa_mitra(db, mko) == (0.0, 0.0) and await wip_spk(db, mko) == 0.0
    assert (await rekon.rekonsiliasi(KSC))["wip"]["selisih"] == awal


async def test_I2_kunci_saga_memperlihatkan_efek_dan_kiriman_setengah_jalan(klien, kepala_admin, db, rantai, mati):
    d = rantai
    ga = f"grn_i2d_{uuid.uuid4().hex[:6]}"
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        mati.nyala()
        with pytest.raises(HTTPException):
            await kiriman(db, d, mko, 2_000, grn_id=ga)
        mati.mati()
    r = await klien.get(f"/api/saga-locks/makloon_orders/{mko}/inspect", headers=kepala_admin)
    assert r.status_code == 200, r.text
    ins = r.json()
    assert [(k["seq"], k["grn_id"]) for k in ins["kiriman_tertunda"]] == [(1, ga)]
    efek = {e["collection"]: e for e in ins["effects"]}
    assert efek["inventory_movements"]["count"] == 1                     # mutasi subcon_consume kiriman
    assert efek["kiriman_setengah_jalan"]["count"] == 1
    assert ga[-6:] in " ".join(efek["kiriman_setengah_jalan"]["samples"])
    r = await klien.post(f"/api/saga-locks/makloon_orders/{mko}/release", headers=kepala_admin,
                         json={"reason": "uji I-2 tanpa pengakuan efek"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_EFFECTS_PRESENT"
    r = await klien.post(f"/api/saga-locks/makloon_orders/{mko}/release", headers=kepala_admin,
                         json={"reason": "uji I-2 sudah diperiksa", "acknowledge_effects": True,
                               "lock_token": ins["lock"]["token"]})
    assert r.status_code == 200, r.text
