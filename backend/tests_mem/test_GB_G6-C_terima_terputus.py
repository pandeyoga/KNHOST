"""G6-C putaran 3 — penerimaan roll retur yang terputus di tengah (server mati) tampil di Posting Gagal dengan sebabnya,
dan "Lanjutkan" (atau penyapu otomatis) menuntaskannya: roll di karantina, nilainya masuk persediaan, jurnal pendaratan satu kali.

Roll 10 yd @ biaya 30.000 (B1/B2 dunia RQC): Dr persediaan 300.000 / Cr persediaan retur dalam perjalanan 300.000.
"""
from datetime import datetime, timedelta, timezone

import pytest

from pembantu import jurnal_dari
from pembantu_rqc import (KSC, ambil, baris_panel, dunia_rqc, larik_bertapis, nyalakan_qc2, buat_qc2, proses_uang, setujui,
                          _so_terkirim, transit_terbuka, uid)
from pembantu_rqc_klaim import _w

PANEL = "/api/finance/posting-failures"


class ServerMati(BaseException):
    """Bukan `Exception`: tidak bisa ditangkap penangan galat biasa, sama dengan proses yang mati."""


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def di_jalan(klien, h_sales, h, db, dunia) -> dict:
    """Satu roll 10 yd: uangnya sudah diproses, barangnya masih dibawa sales. → baris nilai dalam perjalanan."""
    k = uid("J")[-6:].upper()
    so = await _so_terkirim(db, _w(dunia), dunia["sari"], [(k, 10.0, {})])
    dunia["rolls"].update(so["rolls"])
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k}])
    await setujui(klien, h, r["id"])
    await ambil(klien, h_sales, r["id"], [so["rolls"][k]["roll_no"]])
    assert (await proses_uang(klien, h, r["id"], {so["rolls"][k]["id"]: "store_credit"})).status_code == 200
    [tv] = await db.return_transit_values.find({"return_id": r["id"]}, {"_id": 0}).to_list(5)
    return tv


async def tuakan(db, tv) -> None:
    """Pengganti menunggu: prosesnya dianggap mulai 11 menit lalu (di bawah 10 menit dianggap masih berjalan)."""
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.return_transit_values.update_one({"id": tv["id"]}, {"$set": {"updated_at": lama, "created_at": lama}})


async def terima(klien, h, dunia, tv, gudang="rcm"):
    return await klien.post(f"/api/sales-returns/{tv['return_id']}/journey/scan", headers=h, json={
        "stage": "received", "codes": [tv["roll_no"]], "warehouse_id": dunia[gudang]})


async def tuntas(db, dunia, tv) -> None:
    kini = await db.return_transit_values.find_one({"id": tv["id"]}, {"_id": 0})
    assert (kini["status"], kini["value_state"], kini["gl_status"], kini["gl_error"]) == ("landed", "done", "posted", ""), kini
    [je] = await jurnal_dari("return_transit_landing", tv["id"])
    assert sum(x["debit"] for x in je["lines"]) == 300_000
    rolls = await db.inventory_rolls.find({"return_intake.return_id": tv["return_id"]}, {"_id": 0}).to_list(5)
    assert [(r["return_intake"]["state"], r["status"], r["length_remaining"], r["unit_cost"], r["warehouse_id"])
            for r in rolls] == [("valued", "quarantine", 10, 30_000, dunia["rcm"])], rolls
    d = await db.sales_returns.find_one({"id": tv["return_id"]}, {"_id": 0})
    assert (d["goods_stage"], d["goods_counts"]) == ("at_qc", {"at_qc": 1}), (d.get("goods_stage"), d.get("goods_counts"))


async def test_G6C3_terima_terputus_tampil_dan_bisa_diulang(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    from services import gl_service, return_intake_service, return_qc2_stock, return_service
    for modul, langkah in ((return_intake_service, "receive"),            # pindai tercatat, roll belum masuk karantina
                           (return_qc2_stock, "land_transit"),            # di karantina, nilainya belum disentuh
                           (return_service, "_restock_returned_items"),   # sedang dinilai
                           (gl_service, "post_return_transit_landing")):  # bernilai, jurnalnya belum terbit
        tv = await di_jalan(klien, h_sales, kepala_admin, db, dunia)
        sebelum = await transit_terbuka()

        async def mati(*a, **k):
            raise ServerMati(langkah)
        with monkeypatch.context() as m:
            m.setattr(modul, langkah, mati)
            with pytest.raises(BaseException):
                await terima(klien, kepala_admin, dunia, tv)
        assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"]) is None   # baru mulai
        await tuakan(db, tv)
        baris = await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"])
        assert baris, f"terputus di {langkah}: tidak tampil di Posting Gagal"
        assert tv["roll_no"] in baris["error"] and "terputus" in baris["error"] and "Lanjutkan" in baris["error"], baris
        assert baris["terhenti"] and baris["amount"] == 300_000, baris
        assert not await jurnal_dari("return_transit_landing", tv["id"])
        if langkah == "land_transit":   # tidak ada yang menekan apa pun: penyapu berkala yang meneruskan
            from services import niat
            s = await niat.sapu()
            assert not [x for x in s["sisa"] if x["id"] == tv["id"]], s
        else:
            r = await klien.post(f"{PANEL}/return_transit_value/{tv['id']}/retry", headers=kepala_admin)
            assert r.status_code == 200, (langkah, r.text)
        await tuntas(db, dunia, tv)
        assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"]) is None
        assert round(sebelum - await transit_terbuka(), 2) in (0, 300_000)


async def test_G6C3_data_terputus_sebelum_penanda_ada(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Baris yang sudah terlanjur macet tanpa penanda apa pun juga tampil, dengan kalimat yang bisa ditindaklanjuti."""
    from services import gl_service
    tv = await di_jalan(klien, h_sales, kepala_admin, db, dunia)

    async def mati(*a, **k):
        raise ServerMati("jurnal")
    with monkeypatch.context() as m:
        m.setattr(gl_service, "post_return_transit_landing", mati)
        with pytest.raises(BaseException):
            await terima(klien, kepala_admin, dunia, tv)
    await db.return_transit_values.update_one({"id": tv["id"]}, {"$set": {"gl_status": "", "gl_error": "", "gl_failed_at": ""}})
    await tuakan(db, tv)
    baris = await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"])
    assert baris and "terhenti" in baris["error"].lower(), baris
    assert (await klien.post(f"{PANEL}/return_transit_value/{tv['id']}/retry", headers=kepala_admin)).status_code == 200
    await tuntas(db, dunia, tv)


async def test_G6C3_roll_masih_di_jalan_tidak_dituduh_gagal(klien, h_sales, kepala_admin, db, dunia):
    tv = await di_jalan(klien, h_sales, kepala_admin, db, dunia)
    assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"]) is None
    assert (await terima(klien, kepala_admin, dunia, tv)).status_code == 200
    assert await baris_panel(klien, kepala_admin, "return_transit_value", tv["id"]) is None
    await tuntas(db, dunia, tv)


async def test_G6C3_mati_sesudah_semua_nilai_masuk_tahap_barangnya_tetap_benar(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Mati di titik paling akhir: roll, nilai, dan jurnalnya sudah tuntas, jadi tidak ada lagi yang dilanjutkan. Tahap
    barangnya ("dibawa sales" → "di area QC") sudah harus benar karena ditulis bersama pindainya."""
    from services import return_qc2_flow as qflow
    tv = await di_jalan(klien, h_sales, kepala_admin, db, dunia)
    assert (await db.sales_returns.find_one({"id": tv["return_id"]}))["goods_stage"] == "with_holder"

    async def mati(*a, **k):
        raise ServerMati()
    with monkeypatch.context() as m:
        m.setattr(qflow, "refresh_goods_stage", mati)
        with pytest.raises(BaseException):
            await terima(klien, kepala_admin, dunia, tv)
    await tuntas(db, dunia, tv)
