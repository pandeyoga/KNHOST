"""G6-C putaran 3 — uang beberapa retur dari SATU pesanan yang dibayar sebagian: sisa tagihannya hanya boleh dipakai sekali.

Pesanan uji: 2 roll @ 40 yd × 50.000 + PPN 11 % = 4.440.000, dibayar 40 % (1.776.000) → sisa tagihan 2.664.000.
Hitung tangan (dua retur, masing-masing satu roll = 2.220.000):
  A  potong tagihan 2.220.000, tunai 0           → sisa tagihan 444.000
  B  potong tagihan   444.000, tunai 1.776.000   → sisa tagihan 0
  Berapa pun jeda antar-klik: Σ potong = 2.664.000 = turunnya buku piutang, Σ potong + tunai + saldo = Σ nota = 4.440.000.
Balapan di MongoDB asli dijalankan terpisah (hasilnya di `docs/gelombang-besar/hasil/G6-C.md`).
"""
import asyncio
from contextlib import asynccontextmanager
from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_rqc import (KSC, _so_terkirim, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, setujui, uid)
from pembantu_rqc_klaim import _w

NILAI, SISA = 2_220_000.0, 2_664_000.0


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


@pytest.fixture
def lambat(monkeypatch):
    """Dua permintaan benar-benar bertumpuk: jeda pendek tepat sesudah rencana dihitung, sebelum dokumennya diklaim."""
    from services import atomic_claim as saga
    asli = saga.claim

    async def claim(koleksi, *a, **k):
        if koleksi == "sales_returns":
            await asyncio.sleep(0.05)
        return await asli(koleksi, *a, **k)
    monkeypatch.setattr(saga, "claim", claim)


async def pesanan(db, dunia, bayar: float = 0.4, panjang=(40.0, 40.0)) -> Dict[str, Any]:
    kode = [uid("X")[-6:].upper() for _ in panjang]
    so = await _so_terkirim(db, _w(dunia), dunia["sari"], [(k, p, {}) for k, p in zip(kode, panjang)], bayar=bayar)
    dunia["rolls"].update(so["rolls"])
    return {**so, "kode": kode, "roll": [so["rolls"][k]["id"] for k in kode]}


async def retur_dua(klien, h_sales, h, db, dunia, **kw) -> Dict[str, Any]:
    """Pesanan dibayar sebagian + satu retur disetujui per roll."""
    so = await pesanan(db, dunia, **kw)
    so["retur"] = []
    for k in so["kode"]:
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k}])
        await setujui(klien, h, r["id"])
        so["retur"].append(r["id"])
    return so


async def uang(klien, h, so, i: int, hasil: str = "refund", **kw):
    kw.setdefault("refund_account_id", so["rekening"])
    return await proses_uang(klien, h, so["retur"][i], {so["roll"][i]: hasil}, **kw)


async def buku(db, so, retur: List[str]) -> Dict[str, float]:
    o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    akun: Dict[str, float] = {}
    async for je in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            akun[ln["account_code"]] = akun.get(ln["account_code"], 0) + float(ln.get("debit") or 0) - float(ln.get("credit") or 0)
    milik = [r for r in retur]
    for r in await db.sales_returns.find({"id": {"$in": retur}}, {"_id": 0, "id": 1, "settlements.id": 1}).to_list(20):
        milik += [f"{r['id']}:{e['id']}" for e in r.get("settlements") or []]
    hidup = {"ref_id": {"$in": milik}, "status": {"$ne": "void"}}
    cn = await db.credit_notes.find({"return_id": {"$in": retur}, "status": {"$ne": "void"}}, {"_id": 0}).to_list(20)
    from services import billing_schedule_service as bss
    jadwal = (await bss.lines_for_orders([o]))
    return {"sisa": round(o["grand_total"] - sum(p["amount"] for p in o["payments"]), 2), "piutang": round(akun.get("1-1200", 0), 2),
            "jadwal": round(sum(x["outstanding"] for x in jadwal[so["id"]]["rows"]), 2),
            "nota": round(sum(c["gross_amount"] for c in cn), 2), "potong": round(sum(c.get("ar_applied") or 0 for c in cn), 2),
            "tunai": round(sum([c["amount"] async for c in db.cash_transactions.find(hidup)]), 2),
            "saldo": round(sum([c["amount"] async for c in db.store_credit_ledger.find({**hidup, "type": "issue"})]), 2),
            "akun_saldo": round(-akun.get("2-1450", 0), 2), "ongkir": round(-akun.get("4-9000", 0), 2), "n": len(cn)}


async def cocok(db, so, awal: Dict[str, float], retur=None, **harap: float) -> Dict[str, float]:
    b = await buku(db, so, retur or so["retur"])
    assert b["sisa"] == b["jadwal"] >= 0, b
    assert round(b["sisa"] - awal["sisa"], 2) == round(b["piutang"] - awal["piutang"], 2) == -b["potong"], (awal, b)
    ongkir = round(b["ongkir"] - awal["ongkir"], 2)
    assert round(b["potong"] + b["tunai"] + b["saldo"] + ongkir, 2) == b["nota"], b
    assert round(b["akun_saldo"] - awal["akun_saldo"], 2) == b["saldo"], b
    assert {k: b[k] for k in harap} == harap, b
    return b


@asynccontextmanager
async def putus(monkeypatch, modul, nama: str):
    """Server mati tepat sebelum langkah `nama`."""
    async def mati(*a, **k):
        raise RuntimeError("server mati di tengah")
    with monkeypatch.context() as m:
        m.setattr(modul, nama, mati)
        yield


# ═══ (a) Satu kunci per pesanan; rencana dihitung di dalamnya ═══════════════════════════════════════════════════════════
async def test_G6C3_dua_retur_satu_pesanan_bersamaan(klien, h_sales, kepala_admin, db, dunia, lambat):
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])
    assert awal["sisa"] == awal["jadwal"] == SISA
    h = await asyncio.gather(uang(klien, kepala_admin, so, 0), uang(klien, kepala_admin, so, 1))
    assert [r.status_code for r in h] == [200, 200], [r.text for r in h]
    await cocok(db, so, awal, n=2, nota=2 * NILAI, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)
    # membatalkan yang satu selagi yang lain diproses lagi juga bergiliran
    r = await klien.post(f"/api/sales-returns/{so['retur'][1]}/reverse", headers=kepala_admin, json={"notes": "salah roll"})
    assert r.status_code == 200, r.text
    h = await asyncio.gather(klien.post(f"/api/sales-returns/{so['retur'][0]}/reverse", headers=kepala_admin, json={"notes": "salah roll"}),
                             uang(klien, kepala_admin, so, 1, "store_credit"))
    assert [r.status_code for r in h] == [200, 200], [r.text for r in h]
    await cocok(db, so, awal, n=1, nota=NILAI)


async def test_G6C3_dua_retur_gaya_lama_bersamaan(klien, h_sales, kepala_admin, db, dunia, lambat):
    so = {**await pesanan(db, dunia), "retur": []}
    for i, roll in enumerate(so["roll"]):
        sr = uid("sr")
        await db.sales_returns.insert_one({
            "id": sr, "number": f"RJ/G6C3/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
            "order_number": so["number"], "customer_id": dunia["sari"]["id"], "customer_name": "Toko Sari",
            "attachments": [{"id": "att_g6c3", "name": "foto.jpg"}], "created_at": now_iso(),
            "roll_locations": {roll: {"stage": "received", "warehouse_id": dunia["gdj"]}},
            "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard",
                       "condition": "ok", "reason": "salah warna", "roll_ids": [roll], "roll_qtys": {roll: 40},
                       "inspection": {"grade": "A", "roll_results": {roll: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}}]})
        so["retur"].append(sr)
    awal = await buku(db, so, so["retur"])
    h = await asyncio.gather(*(klien.post(f"/api/sales-returns/{rid}/settle", headers=kepala_admin, json={
        "outcome": hasil, "refund_account_id": dunia["rekening"], "decision_note": "uji"})
        for rid, hasil in zip(so["retur"], ("refund", "store_credit"))))
    assert [r.status_code for r in h] == [200, 200], [r.text for r in h]
    await cocok(db, so, awal, n=2, nota=2 * NILAI, potong=SISA, sisa=0)


async def test_G6C3_semua_pintu_uang_retur_memegang_kunci(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Selagi orang lain mengerjakan pesanannya, uang retur menunggu lalu 409 dengan sebabnya, tanpa menulis apa pun."""
    from services import kunci_pesanan as kp
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    monkeypatch.setattr(kp.kunci_pesanan.__wrapped__, "__kwdefaults__", {"tunggu": 0.2})
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    awal = await buku(db, so, so["retur"])
    sid = (await db.sales_returns.find_one({"id": so["retur"][0]}))["settlements"][0]["id"]
    await db[kp.KOLEKSI].insert_one({"_id": so["id"], "token": "orang-lain", "aksi": "koreksi pesanan", "sampai": "2999-01-01"})
    try:
        for r in (await uang(klien, kepala_admin, so, 1),
                  await klien.post(f"/api/sales-returns/{so['retur'][0]}/reverse", headers=kepala_admin, json={"notes": "x"}),
                  await klien.post(f"/api/sales-returns/{so['retur'][0]}/roll-settlement/{sid}/complete", headers=kepala_admin)):
            assert r.status_code == 409 and r.json()["detail"]["code"] == "SAGA_IN_PROGRESS", r.text
            assert "koreksi pesanan" in r.json()["detail"]["message"]
        assert await buku(db, so, so["retur"]) == awal
    finally:
        await db[kp.KOLEKSI].delete_one({"_id": so["id"]})
    assert (await uang(klien, kepala_admin, so, 1)).status_code == 200


# ═══ (b) Rencana yang sudah basi dinilai ulang; nota tidak pernah memotong diam-diam ════════════════════════════════════
async def test_G6C3_lengkapi_menilai_ulang_rencana_basi(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """B terhenti sebelum notanya terbit (rencana: potong 2.220.000), A lalu memakai sisa tagihannya. Lengkapi B harus
    mengeluarkan uang yang tidak lagi muat di tagihan."""
    from services import return_roll_settlement_service as rrs
    for langkah in ("issue_settlement_note", "post_settlement_gl"):      # sebelum nota ada · sesudah nota & potongannya
        so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
        awal = await buku(db, so, so["retur"])
        async with putus(monkeypatch, rrs, langkah):
            assert (await uang(klien, kepala_admin, so, 1)).status_code == 500
        ev = (await db.sales_returns.find_one({"id": so["retur"][1]}))["settlements"][0]
        assert (ev["status"], ev["plan"]["bill_total"], ev["plan"]["cash_total"]) == ("posting", NILAI, 0)
        assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
        r = await klien.post(f"/api/sales-returns/{so['retur'][1]}/roll-settlement/{ev['id']}/complete", headers=kepala_admin)
        assert r.status_code == 200, r.text
        await cocok(db, so, awal, n=2, nota=2 * NILAI, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)
        ev = next(e for e in r.json()["settlements"] if e["id"] == ev["id"])
        if langkah == "issue_settlement_note":
            assert (ev["status"], ev["plan"]["bill_total"], ev["plan"]["cash_total"]) == ("done", 444_000, 1_776_000)
            [cn] = await db.credit_notes.find({"return_id": so["retur"][1]}, {"_id": 0}).to_list(5)
            assert (cn["allocation_amount"], cn["ar_applied"], cn["excess_amount"]) == (444_000, 444_000, 1_776_000), cn
            assert {x["kind"]: x["amount"] for x in cn["split"]} == {"source_bill": 444_000, "cash": 1_776_000}
        # diulang lagi: tidak menulis apa pun
        assert (await klien.post(f"/api/sales-returns/{so['retur'][1]}/roll-settlement/{ev['id']}/complete",
                                 headers=kepala_admin)).status_code == 200
        await cocok(db, so, awal, n=2, tunai=2 * NILAI - SISA)


async def test_G6C3_lengkapi_nota_sudah_ada_belum_memotong(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Terhenti di antara nota terbit dan potongan tagihannya: nota yang sama dipakai, angkanya disesuaikan."""
    from services import credit_note_service as cns
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])
    async with putus(monkeypatch, cns, "settle"):
        assert (await uang(klien, kepala_admin, so, 1)).status_code == 500
    [cn] = await db.credit_notes.find({"return_id": so["retur"][1]}, {"_id": 0}).to_list(5)
    assert (cn["allocation_amount"], cn["effects"]["allocation"]) == (NILAI, "pending")
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    sid = cn["settlement_id"]
    r = await klien.post(f"/api/sales-returns/{so['retur'][1]}/roll-settlement/{sid}/complete", headers=kepala_admin)
    assert r.status_code == 200, r.text
    await cocok(db, so, awal, n=2, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)


async def test_G6C3_lengkapi_minta_rekening_bila_tunai_baru_muncul(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Rencana lama tidak mengeluarkan tunai sehingga rekeningnya belum dipilih; PT punya beberapa rekening."""
    from services import return_roll_settlement_service as rrs
    lain = uid("rek")
    await db.bank_accounts.insert_one({"id": lain, "name": "Bank Kedua Uji", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])
    async with putus(monkeypatch, rrs, "issue_settlement_note"):
        assert (await uang(klien, kepala_admin, so, 1, refund_account_id="")).status_code == 500
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    sid = (await db.sales_returns.find_one({"id": so["retur"][1]}))["settlements"][0]["id"]
    url = f"/api/sales-returns/{so['retur'][1]}/roll-settlement/{sid}/complete"
    r = await klien.post(url, headers=kepala_admin)
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "PILIH_REKENING_REFUND" and d["amount"] == 1_776_000, r.text
    assert "1.776.000" in d["message"] and "rekening" in d["message"].lower(), d
    await cocok(db, so, awal, n=1, potong=NILAI, tunai=0)                                   # belum menulis uang apa pun
    r = await klien.post(url, headers=kepala_admin, json={"refund_account_id": lain})
    assert r.status_code == 200, r.text
    await cocok(db, so, awal, n=2, potong=SISA, tunai=1_776_000, sisa=0)
    [k] = await db.cash_transactions.find({"ref_id": f"{so['retur'][1]}:{sid}", "status": {"$ne": "void"}}).to_list(5)
    assert (k["account_id"], k["amount"]) == (lain, 1_776_000)
    await db.bank_accounts.delete_one({"id": lain})


async def test_G6C3_diskon_yang_tidak_lagi_muat_menjadi_saldo(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Diskon "kurangi tagihan" yang tagihannya sudah habis dipakai retur lain: kelebihannya jadi saldo pelanggan, bukan
    mengurangi piutang yang tidak ada. Penyelesaian BARU tetap ditolak di depan seperti sebelumnya."""
    from services import return_roll_settlement_service as rrs
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    diskon = {"compensation": {"status": "decided", "lines": [{"kind": "discount", "product_id": dunia["produk"], "qty": 40,
                                                              "amount": 800_000, "evidence_ids": ["a"]}]}}   # +PPN = 888.000
    await db.sales_returns.update_one({"id": so["retur"][1]}, {"$set": diskon})
    awal = await buku(db, so, so["retur"])
    async with putus(monkeypatch, rrs, "issue_settlement_note"):
        assert (await uang(klien, kepala_admin, so, 1, "discount")).status_code == 500
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200                       # sisa tagihan tinggal 444.000
    sid = (await db.sales_returns.find_one({"id": so["retur"][1]}))["settlements"][0]["id"]
    r = await klien.post(f"/api/sales-returns/{so['retur'][1]}/roll-settlement/{sid}/complete", headers=kepala_admin)
    assert r.status_code == 200, r.text
    await cocok(db, so, awal, n=2, nota=NILAI + 888_000, potong=SISA, saldo=444_000, tunai=0, sisa=0)


async def test_G6C3_nota_retur_tidak_memotong_diam_diam(db, dunia):
    """Penjaga terakhir di mesin nota: sisa tagihan kurang dari rencana → ditolak dengan sebabnya, tidak ada yang tertulis."""
    from services import credit_note_service as cns
    so = await pesanan(db, dunia, bayar=0.9)                                                # sisa 444.000
    order = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    for sumber, refs in (("sales_return_roll", {"return_id": "sr_g6c3", "settlement_id": "rst_g6c3"}),
                         ("sales_return", {"return_id": "sr_g6c3b"})):
        cn = await cns.issue(kind="credit_note", source=sumber, order=order, number=uid("CN"), net=1_000_000, ppn=110_000,
                             lines=[], actor="uji", refs=refs, extra={"allocation_amount": 1_110_000, "settlement": "cash"})
        with pytest.raises(cns.SisaTagihanBerubah) as e:
            await cns.settle(cn["id"], "uji")
        assert e.value.status_code == 409 and "444.000" in e.value.detail and "1.110.000" in e.value.detail, e.value.detail
        doc = await db.credit_notes.find_one({"id": cn["id"]}, {"_id": 0})
        assert (doc["effects"]["allocation"], doc["gl_status"], doc["status"]) == ("pending", "pending", "issued"), doc
        o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
        assert len(o["payments"]) == len(order["payments"])
        await db.credit_notes.delete_one({"id": cn["id"]})


async def test_G6C3_pembayaran_masuk_tepat_sebelum_tagihan_dipotong(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Uang masuk mencatat pembayaran sesudah rencana retur dihitung: pembagiannya dihitung ulang sendiri, dua gaya retur."""
    from services import ar_allocation_service as aas
    from services import credit_note_service as cns
    asli = cns._alokasi
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])
    sekali: List[int] = []

    async def selip(note, order, actor):
        if not sekali:
            sekali.append(1)
            await aas.allocate(kind="kas", order_id=so["id"], amount=1_000_000, source_id=uid("rcp"), source_number="KW-G6C3",
                               customer_id=dunia["sari"]["id"], entity_id=KSC, date=now_iso(), actor="kasir")
        return await asli(note, order, actor)
    monkeypatch.setattr(cns, "_alokasi", selip)
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    b = await buku(db, so, so["retur"])
    # sisa 1.664.000 sesudah pembayaran → potong 1.664.000 + tunai 556.000 = 2.220.000
    assert (b["sisa"], b["potong"], b["tunai"], b["nota"]) == (0, 1_664_000, 556_000, NILAI), b
    assert round(awal["piutang"] - b["piutang"], 2) == 1_664_000                            # buku piutang = yang dipotong


async def test_G6C3_ongkir_tetap_terpotong_sesudah_dinilai_ulang(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    from services import credit_note_service as cns
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    rid = so["retur"][1]
    await db.sales_returns.update_one({"id": rid}, {"$set": {"ongkir_bearer": "pelanggan", "ongkir_pelanggan": [
        {"id": f"krt:{rid}", "manifest_id": "krt", "manifest_number": "KRT-1", "amount": 100_000.0, "status": "terbuka",
         "settlement_id": "", "billed_ref": "", "at": now_iso()}]}})
    awal = await buku(db, so, so["retur"])
    async with putus(monkeypatch, cns, "issue"):                                            # ongkir sudah ditandai dipotong
        assert (await uang(klien, kepala_admin, so, 1)).status_code == 500
    d = await db.sales_returns.find_one({"id": rid})
    assert d["ongkir_pelanggan"][0]["status"] == "dipotong"
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    sid = d["settlements"][0]["id"]
    r = await klien.post(f"/api/sales-returns/{rid}/roll-settlement/{sid}/complete", headers=kepala_admin)
    assert r.status_code == 200, r.text
    # 2.220.000 = tagihan 444.000 + tunai 1.676.000 + ongkir 100.000
    await cocok(db, so, awal, n=2, potong=SISA, tunai=1_676_000, sisa=0)
    [e] = (await db.sales_returns.find_one({"id": rid}))["ongkir_pelanggan"]
    assert (e["status"], e["amount"], e["settlement_id"]) == ("dipotong", 100_000, sid), e


async def test_G6C3_gaya_lama_tidak_selesai_tanpa_nota(klien, kepala_admin, db, dunia, monkeypatch):
    """Retur gaya lama yang notanya gagal dulu tetap ditandai selesai tanpa galat. Sekarang: 409, dan diulang sampai tuntas
    tanpa nota atau stok kedua."""
    from pembantu_rqc import retur_lama_diperiksa
    from services import credit_note_service as cns
    from services import store_credit_service as sc
    rid = await retur_lama_diperiksa(db, dunia)
    isi = {"outcome": "store_credit", "decision_note": "uji"}
    for modul, langkah in ((cns, "settle"), (sc, "issue")):
        async with putus(monkeypatch, modul, langkah):
            r = await klien.post(f"/api/sales-returns/{rid}/settle", headers=kepala_admin, json=isi)
        assert r.status_code == 409 and "belum selesai" in str(r.json()["detail"]).lower(), r.text
        d = await db.sales_returns.find_one({"id": rid})
        assert d["status"] == "inspected" and d["settlement_pending"]["error"], d["status"]
    r = await klien.post(f"/api/sales-returns/{rid}/settle", headers=kepala_admin, json=isi)
    assert r.status_code == 200 and r.json()["status"] == "credit_settled" and not r.json()["settlement_pending"], r.text
    [cn] = await db.credit_notes.find({"return_id": rid}, {"_id": 0}).to_list(5)
    assert (cn["gross_amount"], cn["gl_status"], cn["status"]) == (2_775_000, "posted", "posted"), cn
    [s] = await db.store_credit_ledger.find({"ref_id": rid, "type": "issue"}, {"_id": 0}).to_list(5)
    assert s["amount"] == 2_775_000
    assert await db.inventory_rolls.count_documents({"return_id": rid, "origin_type": "return"}) == 1
