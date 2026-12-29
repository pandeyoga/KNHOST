"""Pesanan bertermin tunai yang sudah dikirim tetapi belum dibayar: jurnal piutangnya ada, jadi ikut Umur Piutang dan daftar tagih, ditandai tunai.

Jatuh temponya hari surat jalannya berlaku. Yang belum dikirim tidak ditagih. Batas kredit, tahan kirim, dan denda tidak berubah."""
import datetime

import pytest
from pembantu import pt_uji
from test_PK41_dasar_laporan import RB, _baris, _bayar, _id, _kirim, _pelanggan, _pesanan, _ringkas

pytestmark = pytest.mark.anyio


def _lalu(n: int) -> str:
    from services.book_date import tanggal_buku
    return (datetime.date.fromisoformat(tanggal_buku()) - datetime.timedelta(days=n)).isoformat()


async def _tunai(db, cus, total, *, entitas="ent_ksc", profil=None, **kw):
    """Pesanan tunai. Termin 30 hari sengaja tertinggal di pesanannya: tetap jatuh tempo pada hari surat jalannya."""
    so = await _pesanan(db, cus, total, **kw)
    ubah = {"payment_term_code": "CASH", "entity_id": entitas, **(profil or {})}
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": ubah})
    return {**so, **ubah}


async def _jurnal_pt(db, je, entitas):
    await db.journal_entries.update_one({"id": je["id"]}, {"$set": {"entity_id": entitas}})


async def test_baris_tunai_hanya_yang_terjurnal(db):
    """100 dipesan, 40 dikirim 1 Sep → 40 terhutang sejak 1 Sep; 60 yang belum dikirim tidak ditagih."""
    cus = await _pelanggan(db)
    so = await _tunai(db, cus, 100 * RB)
    await _kirim(so, 40 * RB, "2026-09-01", "SJ-TUNAI-1")
    rows = await _baris(so, cus, "2026-09-11")
    assert _ringkas(rows) == [("surat_jalan", "2026-09-01", 40 * RB, 0.0, 40 * RB, 10)] and rows[0]["tunai"] is True and rows[0]["tercatat"] == 40 * RB
    # pesanan bertempo: bentuk dan angkanya tetap
    biasa = await _pesanan(db, cus, 100 * RB)
    await _kirim(biasa, 40 * RB, "2026-09-01", "SJ-TEMPO-1")
    rows = await _baris(biasa, cus, "2026-09-11")
    assert [r["sumber"] for r in rows] == ["surat_jalan", "belum_dikirim"] and rows[0]["jatuh_tempo"] == "2026-10-01" and not any(r.get("tunai") for r in rows)


async def test_tunai_dibayar_sebagian_lunas_dan_posisi_tanggal_lama(db):
    from services.report_basis import baris_tagihan
    cus = await _pelanggan(db)
    so = await _tunai(db, cus, 100 * RB, status="done", payments=[_bayar(30 * RB, "2026-09-05"), _bayar(70 * RB, "2026-09-20")], payment_status="paid")
    await _kirim(so, 100 * RB, "2026-09-01", "SJ-TUNAI-2")
    assert _ringkas(await _baris(so, cus, "2026-09-10")) == [("surat_jalan", "2026-09-01", 100 * RB, 30 * RB, 70 * RB, 9)]
    assert not (await baris_tagihan([so], {cus["id"]: cus}, per="2026-09-20")).get(so["id"])


async def _umur(entitas):
    from services.ar_aging_service import aging_report
    return await aging_report(entity_id=entitas)


async def test_umur_piutang_sama_dengan_buku_besar(db):
    """Yang tampil = saldo akun piutangnya; yang tunai disebut sendiri dan tidak mengubah kredit maupun denda pelanggannya."""
    eid = await pt_uji("PTN")
    cus = await _pelanggan(db)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"entity_id": eid}})
    tempo, tunai = await _pesanan(db, cus, 100 * RB), await _tunai(db, cus, 50 * RB, entitas=eid, status="done")
    await db.sales_orders.update_one({"id": tempo["id"]}, {"$set": {"entity_id": eid}})
    await _jurnal_pt(db, await _kirim(tempo, 100 * RB, _lalu(20), "SJ-T1"), eid)
    sebelum = await _umur(eid)
    await _jurnal_pt(db, await _kirim(tunai, 50 * RB, _lalu(60), "SJ-T2"), eid)
    r = await _umur(eid)
    baris, lama = r["customers"][0], sebelum["customers"][0]
    assert r["reconciliation"]["difference"] == 0 and r["reconciliation"]["gl_balance"] == 150 * RB
    assert (r["totals"]["ar_ledger"], r["totals"]["tunai"], r["totals"]["overdue"]) == (150 * RB, 50 * RB, 50 * RB)
    assert (baris["outstanding"], baris["tunai"], baris["b31_60"], baris["oldest_days"]) == (150 * RB, 50 * RB, 50 * RB, 60)
    assert {k: baris[k] for k in ("credit_status", "available_credit", "denda")} == {k: lama[k] for k in ("credit_status", "available_credit", "denda")}
    from services.ar_aging_service import customer_aging_detail
    d = await customer_aging_detail(cus["id"], entity_ids=[eid])
    satu = next(i for i in d["items"] if i["order_id"] == tunai["id"])
    assert satu["tunai"] is True and satu["due_date"] == _lalu(60) and satu["days_late"] == 60 and satu["exposure"] == 0 and satu["denda_estimate"] == 0
    assert "tunai" not in next(i for i in d["items"] if i["order_id"] == tempo["id"]) or not next(i for i in d["items"] if i["order_id"] == tempo["id"])["tunai"]


async def test_kredit_dan_denda_pelanggannya_tidak_bergeser(db):
    from services import customer_balance_service as cbs
    from services import penalty_service as ps
    from services.customer_service import compute_customer_credit
    cus = await _pelanggan(db)
    so = await _tunai(db, cus, 50 * RB, status="done")
    await _kirim(so, 50 * RB, _lalu(90), "SJ-T3")
    await cbs.refresh(cus["id"], "ent_ksc")
    k = await compute_customer_credit(cus, "ent_ksc")
    assert (k["ar_outstanding"], k["overdue_amount"], k["max_overdue_days"], k["status"]) == (0, 0, 0, "active")
    assert k["tunai_belum_dibayar"] == 50 * RB       # disebut, tidak dihitung
    assert await ps.accrue_customer(cus["id"], entity_ids=["ent_ksc"]) == []


async def test_daftar_tagih_dan_pengingat(db, klien, kepala_admin):
    from services.ar_aging_service import orders_due_soon
    cus = await _pelanggan(db)
    so = await _tunai(db, cus, 50 * RB, status="done")
    await _kirim(so, 50 * RB, _lalu(1), "SJ-T4")
    h = {**kepala_admin, "X-Entity-Id": "ent_ksc"}
    tagih = {r["order_id"]: r for r in (await klien.get("/api/collection-worklist", headers=h)).json()}
    assert (tagih[so["id"]]["outstanding"], tagih[so["id"]]["days_late"], tagih[so["id"]]["tunai"]) == (50 * RB, 1, True)
    ingat = {r["order_id"]: r for r in await orders_due_soon([1], entity_id="ent_ksc")}
    assert ingat[so["id"]]["due_date"] == _lalu(1) and ingat[so["id"]]["tunai"] is True
    # Meja Keuangan: tetap satu baris, tetap "tinggal dicatat" (uangnya sering sudah diterima di kasir)
    meja = (await klien.get("/api/finance/desk", headers=h)).json()
    masuk = [r for q in meja["queues"] if q["id"] == "uang_masuk" for r in q["rows"] if r.get("order_id") == so["id"]]
    assert len(masuk) == 1 and masuk[0]["tunai_belum_dicatat"] is True and "tunai" in masuk[0]["subtitle"] and masuk[0]["value"] == 50 * RB


async def test_meja_kredit_dan_naskah_pengingat_menandai_tunai(db):
    """Keduanya sejak dulu memuat pesanan tunai; sekarang barisnya bertanda."""
    from services import credit_desk_service as desk
    cus = await _pelanggan(db)
    so, tempo = await _tunai(db, cus, 50 * RB, status="done"), await _pesanan(db, cus, 70 * RB, status="done")
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payment_term_days": 0}})
    await _kirim(so, 50 * RB, _lalu(2), "SJ-T6")
    await _kirim(tempo, 70 * RB, _lalu(40), "SJ-T7")
    baris = next(r for r in (await desk.queue("jatuh_tempo", ["ent_ksc"], {"role": "admin", "id": "u"}, page_size=500))["items"] if r["customer_id"] == cus["id"])
    assert {ln["order_id"]: bool(ln.get("tunai")) for ln in baris["lines"]} == {so["id"]: True, tempo["id"]: False}
    kotak = await desk.exposure(cus, "ent_ksc")
    assert "Rp 50.000 sudah dikirim dan belum dibayar" in kotak["note"] and next(r for r in kotak["rows"] if r["key"] == "eksposur")["amount"] == 70 * RB


async def test_proyeksi_kas_dan_posisi_pelanggan(db):
    from services.cashflow_forecast_service import cashflow_forecast
    from services.party_statement_service import posisi_pelanggan
    from services import customer_balance_service as cbs
    cus = await _pelanggan(db)
    so = await _tunai(db, cus, 100 * RB)
    await _kirim(so, 40 * RB, _lalu(3), "SJ-T5")
    await cbs.refresh(cus["id"], "ent_ksc")
    masuk = [x for x in (await cashflow_forecast({"entity_id": "ent_ksc"}, "ent_ksc"))["ar_items"] if x["number"] == so["number"]]
    assert [(x["amount"], x["days_to_due"]) for x in masuk] == [(40 * RB, -3)]
    p = (await posisi_pelanggan(cus["id"], ["ent_ksc"], boleh_titipan=True))["by_entity"][0]
    assert (p["piutang"], p["overdue"]) == (40 * RB, 40 * RB)
