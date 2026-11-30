"""G5-C (BK-1, N13 + tambahan pemilik 1; O7-3, O7-4) Tugas 5 — Bukti Kas Keluar / Masuk (BKK/BKM).

Dokumen bernomor sendiri yang menunjuk 1…n transaksi kas (PT, rekening, arah sama); bawaan per transaksi, boleh digabung;
tunai dan bank, juga dari baris Rekonsiliasi Bank. TIDAK menjurnal. PT uji `ent_uji_g5c5` (kode UJI G5C5).

Hitungan tangan (U3): tiga kas keluar Kas Kecil Rp 20.000 + Rp 35.000 + Rp 45.000 → satu BKK gabungan total
Rp 100.000 ("Seratus ribu rupiah").
"""
import itertools

import pytest

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
BASE = "/api/bukti-kas"
KK, KK2, BANK = "ba_g5c5_kk", "ba_g5c5_kk2", "ba_g5c5_bank"
HARI = tanggal_buku()
YYMM = HARI[2:4] + HARI[5:7]
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5C5")
    for rid, nama, at, ct in ((KK, "Kas Kecil G5C5", "cash", "kas_kecil"), (KK2, "Kas Kecil Gudang G5C5", "cash", "kas_kecil"),
                              (BANK, "BCA G5C5", "bank", "kas_besar")):
        await db.bank_accounts.insert_one({"id": rid, "name": nama, "account_type": at, "cash_type": ct,
                                           "entity_id": eid, "is_active": True, "status": "active",
                                           "opening_balance": 5_000_000})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _kas(klien, pt, amount, *, arah="out", rek=KK, ct="kas_kecil", kategori="operasional"):
    r = await klien.post("/api/cash-transactions", headers={**pt["h"], "Idempotency-Key": f"g5c5k-{next(_n)}"},
                         json={"cash_type": ct, "direction": arah, "amount": amount, "category": kategori,
                               "description": f"uji bukti kas {amount}", "account_id": rek, "txn_date": HARI})
    assert r.status_code == 200, r.text
    return r.json()


async def _bukti(klien, h, ids, kunci=""):
    hh = {**h, "Idempotency-Key": kunci} if kunci else h
    return await klien.post(BASE, headers=hh, json={"cash_ids": ids})


async def test_G5C_T5_U1_per_transaksi_bkk_bernomor_sendiri(klien, db, pt):
    k = await _kas(klien, pt, 25_000)
    r = await _bukti(klien, pt["h"], [k["id"]])
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["number"] == f"UJI G5C5/BKK-{YYMM}-0001" or b["number"].endswith(f"/BKK-{YYMM}-0001"), b["number"]
    assert (b["jenis"], b["direction"], b["mode"], b["total"], b["status"]) == ("bkk", "out", "per_transaksi", 25_000,
                                                                               "aktif")
    assert b["judul"] == "Bukti Kas Keluar" and b["doc_type"] == "cash_voucher_out"
    kas = await db.cash_transactions.find_one({"id": k["id"]})
    assert kas["bukti_kas_id"] == b["id"] and kas["bukti_kas_number"] == b["number"]
    # klik ganda = bukti yang sama
    r2 = await _bukti(klien, pt["h"], [k["id"]])
    assert r2.status_code == 200 and r2.json()["id"] == b["id"]
    assert await db.cash_vouchers.count_documents({"cash_ids": k["id"]}) == 1
    j = (await klien.get(f"{BASE}/kas/{k['id']}", headers=pt["h"])).json()
    assert j["bukti"]["number"] == b["number"]


async def test_G5C_T5_U2_kas_masuk_jadi_bkm(klien, db, pt):
    k = await _kas(klien, pt, 300_000, arah="in", rek=BANK, ct="kas_besar", kategori="lain")
    b = (await _bukti(klien, pt["h"], [k["id"]])).json()
    assert b["jenis"] == "bkm" and f"/BKM-{YYMM}-" in b["number"] and b["judul"] == "Bukti Kas Masuk"


async def test_G5C_T5_U3_gabung_banyak_transaksi_satu_bukti(klien, db, pt):
    ks = [await _kas(klien, pt, a) for a in (20_000, 35_000, 45_000)]
    ids = [k["id"] for k in ks]
    n_jurnal = await db.journal_entries.count_documents({})
    r = await _bukti(klien, pt["h"], ids, kunci="g5c5-gabung-1")
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["mode"] == "gabung" and b["total"] == 100_000 and sorted(b["cash_ids"]) == sorted(ids)
    assert len(b["items"]) == 3
    assert await db.journal_entries.count_documents({}) == n_jurnal   # bukti kas tidak menjurnal
    for k in ks:
        assert (await db.cash_transactions.find_one({"id": k["id"]}))["bukti_kas_id"] == b["id"]
    # kirim ulang berkunci sama = bukti yang sama
    assert (await _bukti(klien, pt["h"], ids, kunci="g5c5-gabung-1")).json()["id"] == b["id"]
    # kas yang sudah di bukti gabungan tidak bisa dibuktikan lagi
    r = await _bukti(klien, pt["h"], [ids[0]])
    assert r.status_code == 409 and b["number"] in r.json()["detail"], r.text


async def test_G5C_T5_U4_syarat_gabung_ditolak_tanpa_tulisan(klien, db, pt):
    a = await _kas(klien, pt, 10_000)
    lain_rek = await _kas(klien, pt, 11_000, rek=KK2)
    masuk = await _kas(klien, pt, 12_000, arah="in", kategori="lain")
    r = await _bukti(klien, pt["h"], [a["id"], lain_rek["id"]], kunci="g5c5-u4a")
    assert r.status_code == 409 and "rekening lain" in r.json()["detail"], r.text
    r = await _bukti(klien, pt["h"], [a["id"], masuk["id"]], kunci="g5c5-u4b")
    assert r.status_code == 409 and "arah lain" in r.json()["detail"], r.text
    assert (await _bukti(klien, pt["h"], [])).status_code == 400
    assert (await _bukti(klien, pt["h"], ["cash_tidak_ada"])).status_code == 404
    for k in (a, lain_rek, masuk):
        assert not (await db.cash_transactions.find_one({"id": k["id"]})).get("bukti_kas_id")
    # kas PT lain tidak bisa dibuktikan dari PT ini
    kain = await db.cash_transactions.find_one({"entity_id": "ent_ksc", "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    if kain:
        assert (await _bukti(klien, pt["h"], [kain["id"]])).status_code == 404


async def test_G5C_T5_U5_batal_membebaskan_kas_nomor_berikutnya(klien, db, pt):
    k = await _kas(klien, pt, 15_000)
    b = (await _bukti(klien, pt["h"], [k["id"]])).json()
    r = await klien.post(f"{BASE}/{b['id']}/batal", headers=pt["h"], json={"alasan": "x"})
    assert r.status_code == 400, r.text
    r = await klien.post(f"{BASE}/{b['id']}/batal", headers=pt["h"], json={"alasan": "salah cetak, buat ulang"})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    assert not (await db.cash_transactions.find_one({"id": k["id"]})).get("bukti_kas_id")
    b2 = (await _bukti(klien, pt["h"], [k["id"]])).json()
    assert b2["id"] != b["id"] and b2["status"] == "aktif"
    assert int(b2["number"].rsplit("-", 1)[1]) > int(b["number"].rsplit("-", 1)[1])


async def test_G5C_T5_U6_cetak_registri_bkk(klien, db, pt):
    k = await _kas(klien, pt, 40_000)
    b = (await _bukti(klien, pt["h"], [k["id"]])).json()
    r = await klien.get(f"/api/pdf/render/cash_voucher_out/{b['id']}", headers=pt["h"], params={"format": "html"})
    assert r.status_code == 200, r.text[:300]
    html = r.text
    assert "Bukti Kas Keluar" in html and b["number"] in html and k["number"] in html
    assert "6-4000" in html   # akun lawan dari jurnal kas manual Operasional
    assert "Diterima oleh" in html
    assert "empat puluh ribu" in html.lower()   # terbilang total


async def test_G5C_T5_U7_izin_cetak_dan_daftar(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    k = await _kas(klien, pt, 41_000)
    b = (await _bukti(klien, pt["h"], [k["id"]])).json()
    rid = await peran_tanpa_acuan({"document": ["print", "view"], "cash": ["view"]}, label="Cetak Tanpa Bukti G5C")
    u = await akun(rid, entitas=(pt["id"],))
    h = await sesi(u, entitas=pt["id"])
    assert (await klien.get(f"/api/pdf/render/cash_voucher_out/{b['id']}", headers=h,
                            params={"format": "html"})).status_code == 403
    rid2 = await peran_tanpa_acuan({"document": ["print", "view"], "cash_voucher": ["view", "create"], "cash": ["view"]},
                                   label="Kasir Bukti G5C")
    u2 = await akun(rid2, entitas=(pt["id"],))
    h2 = await sesi(u2, entitas=pt["id"])
    assert (await klien.get(f"/api/pdf/render/cash_voucher_out/{b['id']}", headers=h2,
                            params={"format": "html"})).status_code == 200
    k2 = await _kas(klien, pt, 42_000)
    assert (await _bukti(klien, h2, [k2["id"]])).status_code == 200
    assert (await klien.post(f"{BASE}/{b['id']}/batal", headers=h2, json={"alasan": "tanpa izin batal"})).status_code \
        == 403
    u3 = await akun(await peran_manajer_kosong(), entitas=(pt["id"],))
    assert (await klien.get(BASE, headers=await sesi(u3, entitas=pt["id"]))).status_code == 403
    # Pusat Dokumen: jenis BKK hanya memuat bukti arah keluar
    r = await klien.get("/api/pdf/documents/cash_voucher_out", headers=pt["h"])
    assert r.status_code == 200, r.text
    rows = r.json()["documents"]
    assert rows and all("/BKK-" in (x.get("number") or "") for x in rows)


async def test_G5C_T5_U8_dari_mutasi_bank_tercocok(klien, db, pt):
    lid = "stl_g5c5_1"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BANK, "entity_id": pt["id"], "stmt_date": HARI, "amount": 6_500.0,
        "direction": "out", "description": "biaya adm", "counterparty": "", "ref": "", "external_id": "g5c5-1",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 409 and "belum dicocokkan" in r.json()["detail"], r.text
    r = await klien.post(f"/api/bank-reconciliation/lines/{lid}/book-charge", headers=pt["h"], json={"kind": "charge"})
    assert r.status_code == 200, r.text
    j = (await klien.get(f"{BASE}/mutasi/{lid}", headers=pt["h"])).json()
    assert j["bisa_buat"] is True and j["bukti"] == [] and len(j["kas_belum"]) == 1
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["bukti"]) == 1 and j["bisa_buat"] is False and j["bukti"][0]["jenis"] == "bkk"
    assert j["bukti"][0]["total"] == 6_500 and j["bukti"][0]["sumber"] == f"mutasi:{lid}"
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 200 and [b["id"] for b in r.json()["bukti"]] == [j["bukti"][0]["id"]]
    assert await db.cash_vouchers.count_documents({"sumber": f"mutasi:{lid}"}) == 1


async def test_G5C_T5_U9_kas_dianulir_sesudah_masuk_bukti_ditandai(klien, db, pt):
    k = await _kas(klien, pt, 17_000)
    b = (await _bukti(klien, pt["h"], [k["id"]])).json()
    r = await klien.post(f"/api/cash-transactions/{k['id']}/void", headers=pt["h"], json={"reason": "salah input kas"})
    assert r.status_code == 200, r.text
    j = (await klien.get(f"{BASE}/{b['id']}", headers=pt["h"])).json()
    assert j["ada_batal"] is True and j["items"][0]["kas_batal"] is True and j["status"] == "aktif"


async def test_G5C_T5_U10_calon_gabung(klien, db, pt):
    ks = [await _kas(klien, pt, a, rek=KK2) for a in (5_000, 6_000)]
    r = await klien.get(f"{BASE}/calon", headers=pt["h"], params={"account_id": KK2, "direction": "out"})
    assert r.status_code == 200, r.text
    ids = {x["cash_id"] for x in r.json()["items"]}
    assert {k["id"] for k in ks} <= ids
    assert (await _bukti(klien, pt["h"], [k["id"] for k in ks], kunci="g5c5-calon")).status_code == 200
    ids = {x["cash_id"] for x in (await klien.get(f"{BASE}/calon", headers=pt["h"],
                                                   params={"account_id": KK2, "direction": "out"})).json()["items"]}
    assert not ({k["id"] for k in ks} & ids)


async def test_G5C_T5_U11_daftar_dan_registri(klien, db, pt):
    j = (await klien.get(BASE, headers=pt["h"], params={"jenis": "bkm"})).json()
    assert j["total"] >= 1 and all(x["jenis"] == "bkm" for x in j["items"])
    from services import doc_print_inventory as inv
    import nominal_registry as nr
    assert inv.pelanggaran() == []
    assert inv.KIND_PRINT["bkk"] == "cash_voucher_out" and inv.KIND_PRINT["bkm"] == "cash_voucher_in"
    assert nr.CETAK["cash_voucher_out"] == ("kas_bank",)
    from services import nominal
    assert nominal.jalur_untuk("/api/bukti-kas/abc") == "bukti_kas"
