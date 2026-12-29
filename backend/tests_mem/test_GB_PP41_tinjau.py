"""PP-41 sesudah tinjauan — saldo kas per tanggal lama, dua orang di dua pintu, dan aturan orang kedua yang tidak ditanya saat membayar."""
import asyncio
from datetime import date, timedelta

import pytest
from pembantu_pp41 import KSC, REK, hari, uid
from test_GB_PP41_batal_uang import ALASAN, batal, d, dua_orang, maju, post  # noqa: F401
from pembantu import tutup_periode

pytestmark = pytest.mark.anyio
LALU = (date.fromisoformat(hari()).replace(day=1) - timedelta(days=1)).isoformat()      # hari terakhir bulan lalu


# ═══ Saldo kas per tanggal lama (PG-1141) ═════════════════════════════════════════════════════════════════════════════
async def _buku_kas(d, sampai):
    """Saldo buku kas rekening uji sampai tanggal itu, dibaca dari baris yang tampil di layar."""
    r = await d["k"].get(f"/api/bank-accounts/{REK}/ledger", headers=d["h"][(0, KSC)])
    assert r.status_code == 200, r.text
    baris = [t for t in r.json()["transactions"] if str(t["txn_date"])[:10] <= sampai]
    return round(r.json()["opening_balance"] + sum(t["amount"] * (1 if t["direction"] == "in" else -1) for t in baris), 2), r.json()


async def _buku_besar(sampai):
    """Akun kas PT uji sampai tanggal itu. Semua kas uji ini lewat satu rekening, jadi geraknya harus sama dengan buku kasnya."""
    from db import db
    n = 0.0
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}, "date": {"$lte": sampai + "T99"}}, {"_id": 0, "lines": 1, "date": 1}):
        if str(je["date"])[:10] <= sampai:
            n += sum(float(ln.get("debit") or 0) - float(ln.get("credit") or 0) for ln in je["lines"] if ln["account_code"].startswith("1-11"))
    return round(n, 2)


async def _kas_manual(d, tgl, nominal=125_000):
    r = await post(d, "/api/cash-transactions", {"cash_type": "kas_besar", "direction": "out", "amount": nominal, "category": "Operasional", "description": "biaya " + uid("x"),
                                                 "account_id": REK, "entity_id": KSC, "txn_date": tgl})
    assert r.status_code == 200, r.text
    return r.json()


async def _mundurkan(d, kas_id):
    """Kasnya dan jurnalnya terjadi bulan lalu (pencatatannya lewat pintunya hari ini)."""
    db = d["db"]
    k = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    await db.cash_transactions.update_one({"id": kas_id}, {"$set": {"txn_date": LALU}})
    await db.journal_entries.update_many({"$or": [{"source_type": "cash_transaction", "source_id": kas_id}, {"id": k.get("parent_journal") or "__none__"}]}, {"$set": {"date": LALU}})


@pytest.mark.parametrize("nama", ["anulir_transaksi_kas", "bayar_denda", "bayar_uang_muka", "bayar_gaji", "perolehan_aset", "pelunasan_antar_pt", "terima_setoran"])
async def test_saldo_kas_bulan_lalu_tidak_berubah(d, nama):  # noqa: F811
    db = d["db"]
    if nama == "anulir_transaksi_kas":
        kas = (await _kas_manual(d, LALU))["id"]
    else:
        from services.pembatalan import jenis
        did, butir, _ = await maju(d, nama)
        j = jenis(nama)
        x = await db[j.coll].find_one({"id": did}, {"_id": 0})
        ids = (await j.siapkan(x, butir))["kas"]
        kas = [i for i in ids if (await db.cash_transactions.find_one({"id": i}))["account_id"] == REK][0]
        for i in ids:
            await _mundurkan(d, i)
        for t, s, _pt in (await j.siapkan(x, butir)).get("jurnal") or []:
            await db.journal_entries.update_many({"source_type": t, "source_id": s}, {"$set": {"date": LALU}})
    (kas_lalu, _), besar_lalu = await _buku_kas(d, LALU), await _buku_besar(LALU)
    (kas_kini, _), besar_kini = await _buku_kas(d, hari()), await _buku_besar(hari())
    if nama == "anulir_transaksi_kas":
        r = await post(d, f"/api/cash-transactions/{kas}/void", {"reason": "salah catat"})
    else:
        r = await batal(d, nama, did, butir)
    assert r.status_code == 200, r.text
    (kini, layar), besar = await _buku_kas(d, LALU), await _buku_besar(LALU)
    assert besar == besar_lalu and kini == kas_lalu, "saldo bulan lalu berubah"
    (akhir, _), besar_akhir = await _buku_kas(d, hari()), await _buku_besar(hari())
    assert akhir - kas_kini == besar_akhir - besar_kini != 0 and akhir == layar["balance"]     # hari ini bergerak sama dengan buku besar
    asal, balik = [next(t for t in layar["transactions"] if t["id"] == i) for i in (kas, f"{kas}:batal")]
    assert str(asal["txn_date"])[:10] == LALU and asal["dibatalkan"] and str(balik["txn_date"])[:10] == hari() and balik["direction"] != asal["direction"]
    assert "salah" in balik["description"]
    q = f"/api/bank-reconciliation/summary?bank_account_id={REK}"
    r = await d["k"].get(f"{q}&start={LALU[:8]}01&end={LALU}", headers=d["h"][(0, KSC)])
    assert r.status_code == 200, r.text
    assert r.json()["book"]["net"] == round(sum(t["amount"] * (1 if t["direction"] == "in" else -1) for t in layar["transactions"] if str(t["txn_date"])[:7] == LALU[:7]), 2)


async def test_dibatalkan_di_hari_yang_sama_tidak_menambah_baris(d):  # noqa: F811
    kas = (await _kas_manual(d, hari()))["id"]
    _, sebelum = await _buku_kas(d, hari())
    assert (await post(d, f"/api/cash-transactions/{kas}/void", {"reason": "salah catat"})).status_code == 200
    _, layar = await _buku_kas(d, hari())
    assert not [t for t in layar["transactions"] if t["id"].startswith(kas)] and layar["txn_count"] == sebelum["txn_count"] - 1


async def test_kas_batal_lama_tanpa_tanggal_batal(d):  # noqa: F811
    """Dibatalkan sebelum tanggal batalnya disimpan: dibaca dari waktu pembatalannya. Yang jurnalnya tidak pernah terbit tidak muncul."""
    db = d["db"]
    kas = (await _kas_manual(d, LALU))["id"]
    awal, _ = await _buku_kas(d, LALU)
    assert (await post(d, f"/api/cash-transactions/{kas}/void", {"reason": "salah catat"})).status_code == 200
    await db.cash_transactions.update_one({"id": kas}, {"$unset": {"void_date": ""}})
    assert (await _buku_kas(d, LALU))[0] == awal
    await db.cash_transactions.insert_one({"id": uid("kas"), "number": "K-TANPA", "entity_id": KSC, "account_id": REK, "cash_type": "kas_besar", "direction": "out", "amount": 9_000, "txn_date": LALU,
                                           "status": "posted", "gl_status": "failed", "ref_type": "ar_receipt", "ref_id": "rc_x"})
    from services import kas_void_klaim as kvk
    tanpa = (await db.cash_transactions.find_one({"number": "K-TANPA"}))["id"]
    await kvk.void_dokumen(tanpa, alasan="tidak jadi", oleh="uji")
    assert (await _buku_kas(d, LALU))[0] == awal


# ═══ Dua orang di dua pintu ═══════════════════════════════════════════════════════════════════════════════════════════
async def test_batal_pelunasan_lawan_pengembalian_dana(d, monkeypatch):  # noqa: F811
    """Pengembalian dananya menyelip sesudah pembatalan memeriksa: salah satu saja yang berhasil."""
    from pembantu_pp41 import JT, KANDA
    from services import atomic_claim as saga
    db = d["db"]
    did, _b, _a = await maju(d, "pelunasan_antar_pt")
    pasangan = (await db.interco_settlements.find_one({"id": did}))["applied"][0]["pair_id"]
    await db.interco_transactions.update_many({"pair_id": pasangan}, {"$set": {"returned_amount": 5 * JT}})
    asli, hasil = saga.claim, []

    async def klaim(coll, *a, **k):
        x = await asli(coll, *a, **k)
        if coll == "interco_settlements" and not hasil:
            hasil.append(await post(d, "/api/interco/refunds", {"payer_entity_id": KSC, "payee_entity_id": KANDA, "transactions": [{"interco_id": f"{pasangan}_s"}],
                                                                "settle_date": hari(), "bank_account_id": REK}))
        return x
    monkeypatch.setattr(saga, "claim", klaim)
    r = await batal(d, "pelunasan_antar_pt", did, "")
    monkeypatch.setattr(saga, "claim", asli)
    assert [hasil[0].status_code, r.status_code].count(200) == 1, (hasil[0].text, r.text)
    s = await db.interco_settlements.find_one({"id": did})
    async for t in db.interco_transactions.find({"pair_id": pasangan}):
        assert (t.get("refund_paid") or 0) == (5 * JT if hasil[0].status_code == 200 else 0) and (t["settled_amount"] > 0) == (s["status"] == "posted") and not t.get("batal_pelunasan")
    assert "saga_lock" not in s


async def _isi_lpj(d, pd):  # noqa: F811
    return await post(d, "/api/cash-advance-settlements", {"cash_advance_id": pd, "periode": hari()[:7], "expense_lines": [{"date": hari(), "description": "bensin", "category": "operasional", "amount": 5000}]})


@pytest.mark.parametrize("pintu", ["batal_cair", "kembali_utuh"])
async def test_lpj_dibuat_selagi_uang_mukanya_dibatalkan(d, monkeypatch, pintu):  # noqa: F811
    from services import atomic_claim as saga
    db = d["db"]
    pd, _b, _a = await maju(d, "cair_pd")
    asli, hasil = saga.claim, []

    async def klaim(coll, *a, **k):
        x = await asli(coll, *a, **k)
        if coll == "cash_advances" and not hasil:
            hasil.append(await _isi_lpj(d, pd))
        return x
    monkeypatch.setattr(saga, "claim", klaim)
    r = await (batal(d, "cair_pd", pd, "") if pintu == "batal_cair" else post(d, f"/api/cash-advances/{pd}/kembali-utuh", {"cash_type": "kas_besar", "account_id": REK}))
    monkeypatch.setattr(saga, "claim", asli)
    assert r.status_code == 200 and hasil[0].status_code == 409, (r.text, hasil[0].text)
    assert "sedang" in hasil[0].json()["detail"] if isinstance(hasil[0].json()["detail"], str) else hasil[0].json()["detail"]["message"]
    assert await db.cash_advance_settlements.count_documents({"cash_advance_id": pd}) == 0


async def test_lpj_menyelip_sebelum_kuncinya(d, monkeypatch):  # noqa: F811
    """LPJ-nya sudah tersimpan tepat sebelum uang mukanya dikunci: pembatalannya yang mundur, tanpa perubahan."""
    from services import atomic_claim as saga
    pd, _b, _a = await maju(d, "cair_pd")
    asli, hasil = saga.claim, []

    async def klaim(coll, *a, **k):
        if coll == "cash_advances" and not hasil:
            hasil.append(await _isi_lpj(d, pd))
        return await asli(coll, *a, **k)
    monkeypatch.setattr(saga, "claim", klaim)
    r = await batal(d, "cair_pd", pd, "")
    assert hasil[0].status_code == 200 and r.status_code == 409 and "LPJ" in r.json()["detail"], r.text
    x = await d["db"].cash_advances.find_one({"id": pd})
    assert x["status"] == "disbursed" and "saga_lock" not in x
    assert (await d["db"].cash_transactions.find_one({"id": x["disbursement"]["cash_txn_id"]})).get("voiding") is not True


async def test_batal_setoran_mengulang_batas_bayar_dan_mengabari_izin(d, monkeypatch):  # noqa: F811
    """PP-28 — sama dengan batal kwitansi: pesanan yang tunainya kembali dipegang sales dihitung lagi batas bayarnya."""
    from services import dispatch_payment_gate as dpg
    from services import pay_hold_service as phs
    did, _b, _a = await maju(d, "terima_setoran")
    db, rc, dilihat = d["db"], uid("rc"), []
    hid = (await db.cash_deposits.find_one({"id": did}))["allocations"][0]["holding_id"]
    await db.ar_receipts.insert_one({"id": rc, "number": rc, "customer_id": "cus_pp41", "entity_id": KSC, "status": "posted", "allocations": [{"order_id": "so_a", "applied": 1.0}, {"order_id": "so_b", "applied": 2.0}]})
    await db.cash_holdings.update_one({"id": hid}, {"$set": {"receipt_id": rc}})

    async def lagi(oid, kwitansi, aktor=None):
        dilihat.append(("lagi", oid, kwitansi["id"]))

    async def gugur(oid, kwitansi):
        dilihat.append(("gugur", oid, kwitansi["id"]))
    monkeypatch.setattr(phs, "mulai_lagi_sesudah_batal", lagi)
    monkeypatch.setattr(dpg, "kabari_izin_gugur", gugur)
    assert (await batal(d, "terima_setoran", did, "")).status_code == 200
    assert sorted(dilihat) == sorted((a, o, rc) for a in ("lagi", "gugur") for o in ("so_a", "so_b"))


# ═══ Orang kedua dan kalimat ══════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nama,boleh", [("bayar_gaji", True), ("bayar_reimbursement", False), ("bayar_lebih_lpj", False)])
async def test_pembayar_membatalkan_catatannya_sendiri(d, akun, sesi, dua_orang, nama, boleh):  # noqa: F811
    """Gaji: aturannya ditanya saat disahkan, bukan saat dibayar, jadi pembayarnya boleh. Reimbursement dan kelebihan LPJ tetap butuh rekannya."""
    from services.pembatalan import jenis
    did, butir, _ = await maju(d, nama)
    m, _rekan = [await akun("manager", entitas=(KSC,)) for _ in range(2)]
    db, jejak = d["db"], {"bayar_gaji": "", "bayar_reimbursement": "hutang.", "bayar_lebih_lpj": "hutang_reimburse."}[nama]
    await db[jenis(nama).coll].update_one({"id": did}, {"$set": {f"{jejak}paid_by": m["name"], f"{jejak}paid_by_id": m["id"]}})
    for aksi in ("proses_gaji", "reimbursement", "lpj_uang_muka"):
        await dua_orang(aksi, batas_nominal=1000)
    from services import pembatalan
    x = await db[jenis(nama).coll].find_one({"id": did}, {"_id": 0})
    assert (await pembatalan.nilai(nama, x, butir, m))["boleh"] is boleh


async def test_bulan_tertutup_menyebut_ptnya(d):  # noqa: F811
    did, _b, _a = await maju(d, "pelunasan_antar_pt")
    c = await tutup_periode(KSC, hari()[:7])
    try:
        r = await batal(d, "pelunasan_antar_pt", did, "")
    finally:
        await d["db"].period_closings.delete_one({"id": c["id"]})
    nama = (await d["db"].business_entities.find_one({"id": KSC}))
    assert r.status_code == 409 and (nama.get("short_name") or nama.get("name")) in r.json()["detail"], r.text


async def test_dua_batal_bersamaan_tetap_satu(d):  # noqa: F811
    did, butir, _ = await maju(d, "bayar_denda")
    r = await asyncio.gather(*(batal(d, "bayar_denda", did, butir, i) for i in (0, 1)))
    assert sorted(x.status_code for x in r) == [200, 409], [x.text for x in r]


async def test_aset_dari_kas_yang_batal_tidak_menyebut_tagihan(d):  # noqa: F811
    from services.fixed_asset_service import AssetError, _assert_usable
    did, _b, _a = await maju(d, "perolehan_aset")
    assert (await batal(d, "perolehan_aset", did, "")).status_code == 200
    a = await d["db"].fin_fixed_assets.find_one({"id": did}, {"_id": 0})
    with pytest.raises(AssetError) as e:
        await _assert_usable(a)
    assert "tagihan" not in str(e.value) and "sudah dibatalkan" in str(e.value) and ALASAN["alasan"] in str(e.value)
    with pytest.raises(AssetError) as e:
        await _assert_usable({**a, "funding_source": "tagihan"})
    assert "bersama tagihan asalnya" in str(e.value)
