"""PP-41 — uang yang tercatat bisa dibatalkan dari dokumennya. Tiap jenis diuji maju lalu mundur: jurnal per akun, kas per rekening, dan angka dokumennya kembali persis."""
import inspect

import pytest
from pembantu import tutup_periode
from pembantu_pp41 import ANGKA, JENIS_DARI, KANDA, KSC, REK, REK_B, SELESAI, SKENARIO, ambil, hari, rekening, uid

pytestmark = pytest.mark.anyio
ALASAN = {"alasan": "salah rekening tujuan"}
TANPA_BEDA = {"neraca": {}, "kas": {}, "eliminasi": {}}


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi):
    from services import config_resolver as cr
    from services import gl_service as gl
    from services import interco_money_service as money
    await gl.seed_default_coa()
    await db.bank_accounts.insert_many(rekening())
    await cr.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-41")
    orang = [await akun("admin", entitas=(KSC, KANDA)) for _ in range(2)]
    yield {"k": klien, "db": db, "a": orang[0], "b": orang[1], "h": {(i, e): await sesi(o, entitas=e) for i, o in enumerate(orang) for e in (KSC, KANDA)}}


async def post(d, rute, isi, ent=KSC, siapa=0, **kw):
    return await d["k"].post(rute, json=isi, headers={**d["h"][(siapa, ent)], "Idempotency-Key": uid("k"), "X-Tetap-Catat": "1"}, **kw)


async def potret(db):
    """Neraca per (PT, akun), kas hidup per rekening, dan angka dokumennya. Yang nol dan yang batal tidak ikut."""
    neraca, kas = {}, {}
    async for je in db.journal_entries.find({"status": {"$ne": "void"}}, {"_id": 0, "entity_id": 1, "lines": 1}):
        for ln in je["lines"]:
            k = (je.get("entity_id"), ln["account_code"])
            neraca[k] = neraca.get(k, 0) + round(100 * (float(ln.get("debit") or 0) - float(ln.get("credit") or 0)))
    async for k in db.cash_transactions.find({"status": {"$ne": "void"}}, {"_id": 0}):
        kas[k.get("account_id")] = kas.get(k.get("account_id"), 0) + round(100 * float(k["amount"]) * (1 if k["direction"] == "in" else -1))
    dok = {}
    for coll, kolom in ANGKA.items():
        async for x in db[coll].find({}, {"_id": 0}):
            dok[(coll, x.get("id"))] = tuple(str(ambil(x, k)) for k in kolom)
    elim = {}
    async for x in db.intercompany_eliminations.find({}, {"_id": 0}):
        k = str(x.get("source_non_trade_key") or (x.get("source_interco_pair_id") or x.get("pair_id"), x.get("period") or x.get("effective_date")))
        elim[k] = round(elim.get(k, 0) + float(x.get("total_debit") or 0), 2)
    return {"eliminasi": elim, "neraca": {k: v for k, v in neraca.items() if v}, "kas": {k: v for k, v in kas.items() if v}, "dok": dok}


async def maju(d, nama):
    """→ (PT dokumennya, id, butir, potret sebelum uangnya dicatat)"""
    g, balas, awal = SKENARIO[nama](), None, None
    while True:
        try:
            langkah = g.send(balas)
        except StopIteration as s:
            return (*s.value, awal)
        balas = None
        if langkah[0] == "sisip":
            await d["db"][langkah[1]].insert_one(dict(langkah[2]))
        elif langkah[0] == "ubah":
            await d["db"][langkah[1]].update_many(langkah[2], langkah[3])
        elif langkah[0] == "potret":
            awal = await potret(d["db"])
        elif langkah[0] == "atur":
            await atur(*langkah[1:])
        else:
            r = await post(d, *langkah[1:])
            assert r.status_code == 200, f"{nama} {langkah[1]}: {r.status_code} {r.text}"
            balas = r.json()


async def atur(kunci, nilai):
    from services import config_resolver as cr
    if nilai is None:
        return await cr.clear_layer(kunci, scope_type="entity", scope_id=KANDA, actor="uji", reason="uji PP-41")
    await cr.set_value(kunci, nilai, scope_type="entity", scope_id=KANDA, actor="uji", reason="uji PP-41")


async def pt_dokumen(d, nama, did):
    from services.pembatalan import jenis
    j = jenis(JENIS_DARI.get(nama, nama))
    x = await d["db"][j.coll].find_one({"id": did}, {"_id": 0})
    return j, x, (j.pembayar(x) if j.pembayar else x.get("entity_id"))


async def batal(d, nama, did, butir, siapa=0, isi=ALASAN):
    _j, _x, ent = await pt_dokumen(d, nama, did)
    return await post(d, f"/api/pembatalan/{JENIS_DARI.get(nama, nama)}/{did}?butir={butir}", isi, ent, siapa)


def beda(a, b):
    """Selisih dua potret; dokumen yang baru lahir (atau selesai karena dibatalkan) dilaporkan terpisah oleh pemanggil."""
    return {k: {x: (a[k].get(x), b[k].get(x)) for x in {*a[k], *b[k]} if a[k].get(x) != b[k].get(x)} for k in ("neraca", "kas", "eliminasi")}


# ═══ Maju lalu mundur ═════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nama", list(SKENARIO))
async def test_maju_lalu_mundur(d, nama):
    did, butir, awal = await maju(d, nama)
    tengah = await potret(d["db"])
    assert tengah["neraca"] != awal["neraca"] or tengah["kas"] != awal["kas"], "skenarionya tidak menggerakkan uang"
    j, _x, ent = await pt_dokumen(d, nama, did)
    r = await d["k"].get(f"/api/pembatalan/{JENIS_DARI.get(nama, nama)}/{did}?butir={butir}", headers=d["h"][(0, ent)])
    assert r.status_code == 200 and r.json()["boleh"] is True and r.json()["akibat"], r.text
    assert await potret(d["db"]) == tengah and await d["db"].approval_matrix_log.count_documents({"action": "cancel", "doc_id": did}) == 0   # bertanya saja tidak menulis
    r = await batal(d, nama, did, butir)
    assert r.status_code == 200, r.text
    akhir = await potret(d["db"])
    assert beda(awal, akhir) == TANPA_BEDA
    lain = {k: (awal["dok"][k], v) for k, v in akhir["dok"].items() if k in awal["dok"] and v != awal["dok"][k]}
    if nama in ("biaya_masuk", "lpj", "cair_pinjaman"):   # dokumennya selesai "dibatalkan", bukan terbuka lagi
        lain = {k: v for k, v in lain.items() if k[0] != j.coll}
    assert lain == {}
    x = await d["db"][j.coll].find_one({"id": did})
    assert "saga_lock" not in x
    if nama in SELESAI:
        assert x["status"] in ("cancelled", "dibatalkan")
    r = await batal(d, nama, did, butir)                         # tekan dua kali: ditolak dengan sebabnya, tidak ada yang bergerak
    assert r.status_code == 409 and r.json()["detail"], r.text
    assert await potret(d["db"]) == akhir


@pytest.mark.parametrize("nama", [n for n in SKENARIO if n not in SELESAI])
async def test_sesudah_batal_dicatat_ulang(d, nama):
    """Dokumen yang terbuka lagi menerima uangnya sekali lagi, dan angkanya sama dengan yang pertama."""
    g = SKENARIO[nama]()
    balas, bayar, tengah = None, None, None
    while True:
        try:
            langkah = g.send(balas)
        except StopIteration as s:
            did, butir = s.value
            break
        balas = None
        if langkah[0] == "sisip":
            await d["db"][langkah[1]].insert_one(dict(langkah[2]))
        elif langkah[0] == "post":
            r = await post(d, *langkah[1:])
            assert r.status_code == 200, r.text
            balas, bayar = r.json(), langkah
            tengah = await potret(d["db"])
    assert (await batal(d, nama, did, butir)).status_code == 200
    r = await post(d, *bayar[1:])
    assert r.status_code == 200, r.text
    akhir = await potret(d["db"])
    assert beda(tengah, akhir) == TANPA_BEDA and akhir["dok"] == tengah["dok"]


async def test_pelunasan_bulan_lalu_dibatalkan_bulan_ini(d):
    """Eliminasi grup bulan lalu mengikuti jurnal bulan lalu (lunas), dan terbuka lagi sejak tanggal pembaliknya."""
    from datetime import date, timedelta

    from services import interco_elimination_engine as mesin
    db = d["db"]
    did, _b, _a = await maju(d, "pelunasan_antar_pt")
    lalu = (date.fromisoformat(hari()).replace(day=1) - timedelta(days=1)).isoformat()
    s = await db.interco_settlements.find_one({"id": did}, {"_id": 0})
    pasangan = s["applied"][0]["pair_id"]
    await db.interco_settlements.update_one({"id": did}, {"$set": {"settle_date": lalu}})
    await db.journal_entries.update_many({"source_type": "interco_settlement", "source_id": {"$regex": f"^{did}"}}, {"$set": {"entry_date": lalu, "date": lalu}})
    await db.interco_transactions.update_many({"pair_id": pasangan}, {"$set": {"created_at": lalu, "confirmed_at": lalu, "doc_date": lalu}})
    sebelum = mesin.state_at(await mesin.facts(pasangan), lalu)["ic_balance"]
    assert mesin.state_at(await mesin.facts(pasangan), hari())["ic_balance"] == 0        # terjual dan lunas
    r = await batal(d, "pelunasan_antar_pt", did, "")
    assert r.status_code == 200, r.text
    f = await mesin.facts(pasangan)
    assert mesin.state_at(f, lalu)["ic_balance"] == sebelum
    assert mesin.state_at(f, hari())["ic_balance"] == 20_000_000


# ═══ Penolakan: sebab dan jalan keluarnya ═════════════════════════════════════════════════════════════════════════════
BERKAS = [n for n in SKENARIO if n not in ("lpj", "biaya_masuk", "refund_antar_pt", "saling_hapus_antar_pt")]


@pytest.mark.parametrize("nama", BERKAS)
async def test_kas_yang_sudah_dicocokkan_ditolak(d, nama):
    did, butir, _awal = await maju(d, nama)
    j, x, ent = await pt_dokumen(d, nama, did)
    kas = (await j.siapkan(x, butir))["kas"]
    assert kas
    await d["db"].cash_transactions.update_one({"id": kas[-1]}, {"$set": {"reconciled_amount": 1.0, "matched_line_ids": ["bsl_x"], "matched_line_id": "bsl_x"}})
    awal = await potret(d["db"])
    r = await batal(d, nama, did, butir)
    assert r.status_code == 409 and "Rekonsiliasi" in r.json()["detail"], r.text
    assert await potret(d["db"]) == awal and "saga_lock" not in await d["db"][j.coll].find_one({"id": did})
    await d["db"].cash_transactions.update_one({"id": kas[-1]}, {"$set": {"reconciled_amount": 0}, "$unset": {"matched_line_ids": "", "matched_line_id": ""}})
    assert (await batal(d, nama, did, butir)).status_code == 200


@pytest.mark.parametrize("nama", ["bayar_denda", "lpj", "biaya_masuk", "pelunasan_antar_pt", "perolehan_aset"])
async def test_bulan_tertutup_ditolak(d, nama):
    did, butir, _awal = await maju(d, nama)
    ent = KSC if nama != "pelunasan_antar_pt" else KSC   # PT penerima yang tutup buku menahan juga
    c = await tutup_periode(ent, hari()[:7])
    try:
        awal = await potret(d["db"])
        r = await batal(d, nama, did, butir)
        assert r.status_code == 409 and "Belum ada yang berubah" in r.json()["detail"], r.text
        assert await potret(d["db"]) == awal
    finally:
        await d["db"].period_closings.delete_one({"id": c["id"]})
    assert (await batal(d, nama, did, butir)).status_code == 200


async def test_alasan_wajib(d):
    did, butir, _ = await maju(d, "bayar_denda")
    for isi in ({"alasan": ""}, {"alasan": "  ab "}, {}):
        r = await batal(d, "bayar_denda", did, butir, isi=isi)
        assert r.status_code == 400 and "alasan" in r.json()["detail"].lower(), r.text


async def test_mundur_berurutan(d):
    """Yang lahir sesudahnya dibatalkan dulu, dan kalimatnya menunjuk ke tombolnya, tidak saling menunjuk."""
    db = d["db"]
    s, _b, _a = await maju(d, "bayar_lebih_lpj")
    r = await batal(d, "lpj", s, "")
    assert r.status_code == 409 and "Batalkan bayar kelebihan" in r.json()["detail"], r.text
    pd = (await db.cash_advance_settlements.find_one({"id": s}))["cash_advance_id"]
    r = await batal(d, "cair_pd", pd, "")
    assert r.status_code == 409 and "Batalkan LPJ" in r.json()["detail"], r.text
    for nama, i in (("bayar_lebih_lpj", s), ("lpj", s), ("cair_pd", pd)):
        r = await batal(d, nama, i, "")
        assert r.status_code == 200, r.text
    s, _b, _a = await maju(d, "terima_sisa_lpj")
    r = await batal(d, "lpj", s, "")
    assert r.status_code == 409 and "Batalkan terima sisa" in r.json()["detail"], r.text
    i, _b, _a = await maju(d, "angsur_pinjaman")
    r = await batal(d, "cair_pinjaman", i, "")
    assert r.status_code == 409 and "angsuran" in r.json()["detail"], r.text
    s, _b, _a = await maju(d, "refund_antar_pt")
    asal = (await db.interco_transactions.find_one({"refund_ids": s}))["settlement_ids"][0]
    r = await batal(d, "pelunasan_antar_pt", asal, "")
    assert r.status_code == 409 and "pengembalian dana" in r.json()["detail"], r.text
    assert (await batal(d, "refund_antar_pt", s, "")).status_code == 200
    assert (await batal(d, "pelunasan_antar_pt", asal, "")).status_code == 200
    c, b, _a = await maju(d, "pelunasan_kurang_kas")
    r = await post(d, f"/api/cash-counts/{c}/batal", ALASAN, KSC, 1)
    assert r.status_code == 409 and "Batalkan pelunasan" in r.json()["detail"], r.text
    v, b, _a = await maju(d, "bayar_biaya_masuk")
    r = await batal(d, "biaya_masuk", v, "")
    assert r.status_code == 409 and "Batalkan pembayaran" in r.json()["detail"], r.text


async def test_uang_muka_yang_sudah_dipakai_ditolak(d):
    u, butir, _ = await maju(d, "kembali_uang_muka")
    r = await batal(d, "bayar_uang_muka", u, "")
    assert r.status_code == 409 and "pengembaliannya" in r.json()["detail"], r.text
    assert (await batal(d, "kembali_uang_muka", u, butir)).status_code == 200
    r = await batal(d, "bayar_uang_muka", u, "")
    assert r.status_code == 200, r.text


async def test_jurnal_yang_belum_terbit_ditolak(d):
    """Kalau tidak, jurnalnya terbit menyusul lewat Posting Gagal sesudah dokumennya batal."""
    for nama, tipe in (("perolehan_aset", "fixed_asset_acquisition"), ("lpj", "petty_cash_settlement"), ("cair_pinjaman", "interco_loan")):
        did, butir, _ = await maju(d, nama)
        je = await d["db"].journal_entries.find_one({"source_type": tipe}, sort=[("created_at", -1)])
        await d["db"].journal_entries.update_one({"id": je["id"]}, {"$set": {"source_id": "hilang"}})
        r = await batal(d, nama, did, butir)
        assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
        await d["db"].journal_entries.update_one({"id": je["id"]}, {"$set": {"source_id": je["source_id"]}})
        assert (await batal(d, nama, did, butir)).status_code == 200


async def test_pinjaman_dari_salah_transfer_ditolak(d):
    did, _b, _ = await maju(d, "cair_pinjaman")
    await d["db"].interco_loans.update_one({"id": did}, {"$set": {"kind": "salah_transfer"}})
    r = await batal(d, "cair_pinjaman", did, "")
    assert r.status_code == 409 and "Kasus" in r.json()["detail"], r.text


async def test_pemegang_setoran_dikabari_sekali(d):
    did, butir, _ = await maju(d, "terima_setoran")
    assert (await batal(d, "terima_setoran", did, butir)).status_code == 200
    kabar = [x async for x in d["db"].notifications.find({"type": "setoran_dibatalkan", "ref": did})]
    assert len(kabar) == 1 and kabar[0]["recipient_user"] == "usr_pp41_sales" and "salah rekening tujuan" in kabar[0]["body"], kabar


async def test_transaksi_kas_menyebut_dokumennya(d):
    did, butir, _ = await maju(d, "bayar_denda")
    kas = (await d["db"].penalties.find_one({"id": did}))["payments"][0]["cash_txn_id"]
    r = await post(d, f"/api/cash-transactions/{kas}/void", {"reason": "salah"}, KSC)
    assert r.status_code == 409 and "Denda" in r.json()["detail"] and "Batalkan pembayaran" in r.json()["detail"], r.text


async def test_kas_manual_di_bulan_tertutup_bukan_galat_server(d):
    """PG-1140."""
    r = await post(d, "/api/cash-transactions", {"cash_type": "kas_besar", "direction": "in", "amount": 50_000, "category": "Operasional", "description": "uji", "account_id": REK, "entity_id": KSC})
    assert r.status_code == 200, r.text
    c = await tutup_periode(KSC, hari()[:7])
    try:
        r2 = await post(d, f"/api/cash-transactions/{r.json()['id']}/void", {"reason": "salah catat"}, KSC)
        assert r2.status_code == 409 and "ditutup" in r2.json()["detail"].lower() or "tutup" in r2.json()["detail"].lower(), r2.text
    finally:
        await d["db"].period_closings.delete_one({"id": c["id"]})


# ═══ Orang kedua ══════════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.fixture
async def dua_orang():
    from services import config_resolver as cr
    pasang = []

    async def _atur(aksi, **nilai):
        for k, v in nilai.items():
            kunci = f"kontrol.{aksi}.{k}" if aksi else f"kontrol.{k}"
            for ent in (KSC, KANDA):
                await cr.set_value(kunci, v, scope_type="entity", scope_id=ent, actor="uji", reason="uji PP-41")
                pasang.append((kunci, ent))
    yield _atur
    for k, ent in pasang:
        await cr.clear_layer(k, scope_type="entity", scope_id=ent, actor="uji", reason="uji PP-41")


@pytest.mark.parametrize("nama", ["bayar_uang_muka", "bayar_biaya_masuk", "bayar_reimbursement", "cair_pd", "bayar_gaji", "perolehan_aset", "angsur_pinjaman", "pelunasan_antar_pt"])
async def test_yang_mencatat_bukan_yang_membatalkan(d, akun, sesi, dua_orang, nama):
    """Aturan orang keduanya sama dengan saat uangnya keluar. Admin memegang izin memutuskan sendiri, jadi diuji dengan manajer."""
    from services.pembatalan import jenis
    did, butir, _ = await maju(d, nama)
    j, x, ent = await pt_dokumen(d, nama, did)
    m, _rekan = [await akun("manager", entitas=(KSC, KANDA)) for _ in range(2)]   # pemegang izin satu-satunya di PT tidak dikunci
    r = await j.siapkan(x, butir)
    await dua_orang(j.kontrol, batas_nominal=1000)

    async def pencatat(asli, dok, b):
        return {**await asli(dok, b), "pencatat": [m["id"], m["name"]]}
    from dataclasses import replace

    from services import pembatalan_dokumen as pdok
    lama = pdok.JENIS[JENIS_DARI.get(nama, nama)]
    pdok.JENIS[JENIS_DARI.get(nama, nama)] = replace(lama, siapkan=lambda dok, b: pencatat(lama.siapkan, dok, b), izin=lambda _d: (("cash", "view"),))
    try:
        assert any(r["pencatat"]), "pencatatnya tidak terbaca dari dokumennya"
        h = await sesi(m, entitas=ent)
        alamat = f"/api/pembatalan/{JENIS_DARI.get(nama, nama)}/{did}?butir={butir}"
        g = await d["k"].get(alamat, headers=h)
        assert g.json()["boleh"] is False and g.json()["sebab"], g.text
        r = await d["k"].post(alamat, headers=h, json=ALASAN)
        assert r.status_code == 403 and "Anda yang mencatat" in r.json()["detail"], r.text
        assert "saga_lock" not in await d["db"][j.coll].find_one({"id": did})
    finally:
        pdok.JENIS[JENIS_DARI.get(nama, nama)] = lama
    assert jenis(JENIS_DARI.get(nama, nama)) is lama
    assert (await batal(d, nama, did, butir, 1)).status_code == 200   # rekannya bisa


async def test_catat_batal_catat_tidak_melewati_batas_harian(d, akun, sesi, dua_orang):
    """Batas per pemasok per hari: uang yang dibatalkan pencatatnya sendiri tetap memakai jatahnya; yang dibatalkan rekannya tidak."""
    from services import uang_keluar as uk
    await dua_orang("bayar_hutang", batas_nominal=1_000_000)
    await dua_orang("", batas_dihitung="pemasok_hari")
    a, b = await akun("manager"), await akun("manager")

    async def nilai(kunci):
        return (await uk.dinilai("bayar_hutang", entity_id=KSC, nominal=900_000, aktor=a, pihak=pihak, kunci=kunci, rujukan=[("suppliers", {"id": {"$ne": ""}})]))["dua_orang"]
    for pembatal, diharap in ((a, True), (b, False)):
        pihak = uid("sup")
        assert await nilai("satu") is False
        await uk.sesudah_batal("satu", pembatal, "kas1")
        assert await nilai("satu") is diharap
        await uk.sesudah_batal("satu", pembatal, "kas1")


# ═══ Izin dan PT ══════════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nama", ["bayar_denda", "bayar_gaji", "pelunasan_antar_pt"])
async def test_izin_dan_pt(d, akun, sesi, peran_tanpa_acuan, nama):
    did, butir, _ = await maju(d, nama)
    _j, _x, ent = await pt_dokumen(d, nama, did)
    alamat = f"/api/pembatalan/{JENIS_DARI.get(nama, nama)}/{did}?butir={butir}"
    awal = await potret(d["db"])
    pembayar = await peran_tanpa_acuan({"penalty": ["view", "pay"], "payroll": ["pay"], "interco": ["view", "settle"]}, label=f"Pembayar {nama}")
    for peran, pt in (("sales", ent), (pembayar, KSC if ent == KANDA else KANDA)):
        h = await sesi(await akun(peran, entitas=(pt,)), entitas=pt)
        for r in (await d["k"].get(alamat, headers=h), await d["k"].post(alamat, headers=h, json=ALASAN)):
            assert r.status_code in (403, 404), f"{peran} {pt}: {r.text}"
    assert await potret(d["db"]) == awal


# ═══ Mati di tengah, diteruskan (rinci per tulisan: scripts/uji_mati/batal_uang.py) ════════════════════════════════════
async def test_pelanjut_terdaftar(d):
    from routers.saga_locks import LOCKED_COLLECTIONS
    from services import niat
    from services.pembatalan_dokumen import JENIS
    assert niat.pelanjut_kunci("batal_uang")
    assert {j.coll for j in JENIS.values()} <= set(LOCKED_COLLECTIONS)
    assert all(inspect.iscoroutinefunction(j.tulis) and j.izin({}) for j in JENIS.values())


# ═══ Biaya masuk: harga pokok roll turun persis sebesar yang dulu naik ═════════════════════════════════════════════════
async def _selisih_stok(d):
    r = await d["k"].get("/api/gl/inventory-reconciliation", headers=d["h"][(0, KSC)])
    assert r.status_code == 200, r.text
    x = next(x for x in r.json()["rows"] if x["entity_id"] == KSC)
    return round(x["difference"], 2)


async def test_biaya_masuk_dibatalkan_sesudah_roll_dipotong_dan_dijual(d):
    """Roll dipotong dan sebagian terjual sesudah biayanya dibebankan: potongannya ikut turun, yang sudah keluar mengurangi HPP, dan nilai
    stok tetap sama dengan buku besarnya. Roll yang sudah milik PT lain tidak disentuh."""
    from services.roll_service import insert_child_roll
    db = d["db"]
    v, _b, awal = await maju(d, "biaya_masuk")
    selisih = await _selisih_stok(d)
    rid = [a["roll_id"] for a in (await db.landed_cost_vouchers.find_one({"id": v}))["allocations"]]
    induk = await db.inventory_rolls.find_one({"id": rid[0]}, {"_id": 0})
    await insert_child_roll({**induk, "id": uid("ptg"), "length_initial": 30.0, "length_remaining": 30.0, "status": "available"}, induk)
    await db.inventory_rolls.update_one({"id": rid[0]}, {"$set": {"length_remaining": 70.0}})
    assert await _selisih_stok(d) == selisih                       # dipotong: nilainya tetap
    await db.inventory_rolls.update_one({"id": rid[1]}, {"$set": {"owner_entity_id": KANDA, "entity_id": KANDA}})
    antar = await _selisih_stok(d)
    r = await batal(d, "biaya_masuk", v, "")
    assert r.status_code == 200, r.text
    assert await _selisih_stok(d) == antar
    semua = [x async for x in db.inventory_rolls.find({"$or": [{"id": {"$in": rid}}, {"parent_roll_id": rid[0]}]}, {"_id": 0})]
    assert len(semua) == 5
    for x in semua:
        milik = x["owner_entity_id"] == KSC
        assert (x["unit_cost"] == 10_000 and x["landed_cost_refs"] == [] and x["landed_cost_total"] == 0) is milik, x
    kini = await potret(db)
    assert {k: v for k, v in kini["neraca"].items() if k == (KSC, "2-1100")} == {k: v for k, v in awal["neraca"].items() if k == (KSC, "2-1100")}


async def test_biaya_masuk_gagal_di_tengah_diteruskan(d, monkeypatch):
    """Harga rollnya sudah turun lalu jurnalnya gagal: kuncinya tetap terpasang dan penyapu meneruskannya, bukan dilepas setengah jalan."""
    from services import gl_service as gl
    from services import niat
    v, _b, awal = await maju(d, "biaya_masuk")
    asli = gl.balik_landed_cost

    async def gagal(*_a, **_k):
        raise RuntimeError("basis data putus")
    monkeypatch.setattr(gl, "balik_landed_cost", gagal)
    r = await batal(d, "biaya_masuk", v, "")
    assert r.status_code >= 400
    x = await d["db"].landed_cost_vouchers.find_one({"id": v}, {"_id": 0})
    assert x["saga_lock"]["action"] == "batal_uang" and x["status"] == "applied"
    monkeypatch.setattr(gl, "balik_landed_cost", asli)
    await d["db"].landed_cost_vouchers.update_one({"id": v}, {"$set": {"saga_lock.at": "2026-01-01T00:00:00+00:00"}})
    from services.pembatalan import lanjutkan
    monkeypatch.setattr(niat, "BASI_MENIT", 0)
    await lanjutkan(await d["db"].landed_cost_vouchers.find_one({"id": v}, {"_id": 0}), {})
    assert beda(awal, await potret(d["db"])) == TANPA_BEDA
    x = await d["db"].landed_cost_vouchers.find_one({"id": v})
    assert x["status"] == "cancelled" and "saga_lock" not in x


async def test_dua_biaya_masuk_dibatalkan_satu(d):
    db = d["db"]
    v, _b, _a = await maju(d, "biaya_masuk")
    dok = await db.landed_cost_vouchers.find_one({"id": v}, {"_id": 0})
    sebelum = {x["id"]: x["unit_cost"] async for x in db.inventory_rolls.find({"landed_cost_refs": dok["voucher_number"]}, {"_id": 0, "id": 1, "unit_cost": 1})}
    r = await post(d, "/api/landed-costs", {"po_ids": dok["po_ids"], "provider_name": "Bea masuk", "basis": "value", "entity_id": KSC, "submit_now": True, "created_by": "",
                                            "cost_lines": [{"category": "duty", "description": "Bea", "amount": 777_777}]})
    assert (await post(d, f"/api/landed-costs/{r.json()['id']}/approve", {})).status_code == 200
    assert (await batal(d, "biaya_masuk", r.json()["id"], "")).status_code == 200
    for rid, harga in sebelum.items():
        x = await db.inventory_rolls.find_one({"id": rid})
        assert abs(x["unit_cost"] - harga) < 1e-4 and x["landed_cost_refs"] == [dok["voucher_number"]] and x["landed_cost_total"] > 0


async def test_faktur_pajak_biaya_masuk_dibatalkan_dulu(d):
    v, _b, _a = await maju(d, "biaya_masuk")
    await d["db"].tax_invoices_in.insert_one({"id": uid("tin"), "active_key": f"lc:{v}", "nsfp": "010.000-26.00000041", "status": "recorded", "entity_id": KSC})
    r = await batal(d, "biaya_masuk", v, "")
    assert r.status_code == 409 and "Faktur Masukan" in r.json()["detail"], r.text
