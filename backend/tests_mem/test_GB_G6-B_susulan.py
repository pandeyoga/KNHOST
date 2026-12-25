"""G6-B perbaikan susulan — persetujuan lama tidak menimpa koreksi pesanan, uang masuk hanya memegang pesanan yang dituju,
dan dua pekerjaan gudang yang dulu lolos dari pintu koreksi.

Harga khusus   pengajuan yang menunggu ditutup begitu harga atau diskon barangnya dikoreksi (pengajunya dikabari); putusannya
               memegang kunci pesanan, dinilai pada isi terbaru, dan menyegarkan status bayar seperti koreksi pesanan.
Uang masuk     tanpa memilih pesanan: yang dikunci hanya pesanan yang menerima uangnya, dihitung lagi sesudah dipegang.
Gudang         barang kurang pada pesanan berfaktur terbit notanya; kirim dan faktur menunggu giliran, tidak ditolak.
"""
from __future__ import annotations

import asyncio
import contextvars
import importlib

import pytest

from core_utils import now_iso
from services import kunci_pesanan as kp

_p = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
_t = importlib.import_module("tests_mem.test_GB_G6-B_tinjauan")
dunia, kain, kedua_diskon, kirim = _p.dunia, _p.kain, _p.kedua_diskon, _t.kirim   # fixture bersama
ajukan, pesan, putus, so_kini, uid, KSC = _p.ajukan, _p.pesan, _p.putus, _p.so_kini, _p.uid, _p.KSC
_selagi_dipegang, _menunggu, _uang_masuk, _nota, _sisa_jadwal = (
    _t._selagi_dipegang, _t._menunggu, _t._uang_masuk, _t._nota, _t._sisa_jadwal)
pytestmark = pytest.mark.anyio


# ── alat ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _khusus(klien, db, d, so: dict, pid: str, harga: float = 9500) -> dict:
    """Sales mengajukan harga khusus satu barang → entri yang menunggu."""
    r = await klien.post(f"/api/sales-orders/{so['id']}/request-special-price", headers=d["h_sales"],
                         json={"product_id": pid, "requested_price": harga, "reason": "toko langganan"})
    assert r.status_code == 200, r.text
    return (await _entri(db, so["id"], pid))[-1]


async def _entri(db, oid: str, pid: str) -> list:
    return [p for p in (await so_kini(db, oid)).get("pending_approvals") or []
            if p["type"] == "special_price" and p["product_id"] == pid]


async def _putuskan(klien, d, oid: str, entri: dict, aksi: str = "approve"):
    return await klien.post(f"/api/sales-orders/{oid}/approvals/{entri['id']}/decide", headers=d["h_man"],
                            json={"decision": aksi, "notes": "uji"})


async def _koreksi(klien, d, oid: str, body: dict) -> None:
    amd = await _menunggu(klien, d, oid, body)
    r = await putus(klien, d["h_man"], amd["id"])
    assert r.status_code == 200, r.text


async def _kabar(db, ref: str) -> list:
    return [n async for n in db.notifications.find({"ref": ref}, {"_id": 0})]


def _harga(so: dict, pid: str) -> float:
    return next(i["price"] for i in so["items"] if i["product_id"] == pid)


# ── 1. harga khusus lama tidak menimpa koreksi ──────────────────────────────────────────────────────────────────────
async def test_S1_koreksi_harga_menutup_pengajuan_lama(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])
    lain = await _khusus(klien, db, dunia, so, kain["linen"], 14_000)
    await _koreksi(klien, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "price": 12000}]})
    kini = await so_kini(db, so["id"])
    assert kini["grand_total"] == 2_164_500
    [tutup] = await _entri(db, so["id"], kain["merah"])
    assert (tutup["status"], tutup["previous_status"]) == ("cancelled", "pending"), tutup
    assert (await db.price_approvals.find_one({"id": e["ref_id"]}))["status"] == "cancelled"
    [k] = await _kabar(db, e["id"])
    assert k["recipient_user"] == dunia["sales"]["id"] and "sudah dikoreksi" in k["body"], k
    assert [x["status"] for x in await _entri(db, so["id"], kain["linen"])] == ["pending"], "barang lain tidak ikut ditutup"
    r = await _putuskan(klien, dunia, so["id"], e)
    assert r.status_code == 409, r.text
    assert (await so_kini(db, so["id"]))["grand_total"] == 2_164_500
    r = await _putuskan(klien, dunia, so["id"], lain)
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert (_harga(kini, kain["merah"]), _harga(kini, kain["linen"])) == (12000, 14000)


@pytest.mark.parametrize("letak", ["barang", "pesanan"])
async def test_S2_diskon_hasil_koreksi_tidak_menumpuk(klien, db, dunia, kain, kedua_diskon, letak):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])
    await _koreksi(klien, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "discount_percent": 5}]}
                   if letak == "barang" else {"order_discount_percent": 5})
    nilai = (await so_kini(db, so["id"]))["grand_total"]
    assert (await _entri(db, so["id"], kain["merah"]))[0]["status"] == "cancelled"
    assert (await _putuskan(klien, dunia, so["id"], e)).status_code == 409
    assert (await so_kini(db, so["id"]))["grand_total"] == nilai


async def test_S2_koreksi_tanpa_harga_membiarkan_pengajuan(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"delivery_date": _p.besok(9)}})
    assert r.status_code == 200, r.text
    assert (await _entri(db, so["id"], kain["merah"]))[0]["status"] == "pending"
    r = await _putuskan(klien, dunia, so["id"], e)
    assert r.status_code == 200, r.text
    assert (await so_kini(db, so["id"]))["grand_total"] == 1_887_000


@pytest.mark.parametrize("berubah", ["harga", "diskon", "diskon_pesanan", "faktur"])
async def test_S3_putusan_dinilai_pada_isi_terbaru(klien, db, dunia, kain, berubah):
    """Pengajuan yang masih menunggu (data lama, atau berubah lewat jalan lain): setuju ditolak tanpa menulis apa pun, tolak bisa."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])
    oid = so["id"]
    if berubah == "faktur":
        await db.tax_invoices.insert_one({"id": uid("fkt"), "order_id": oid, "number": uid("FKT"), "status": "normal",
                                          "entity_id": KSC})
    else:
        await db.sales_orders.update_one({"id": oid}, {"$set": {
            "harga": {"items.0.price": 9000.0}, "diskon": {"items.0.discount_percent": 5.0},
            "diskon_pesanan": {"order_discount_percent": 5.0}}[berubah]})
    awal = await so_kini(db, oid)
    r = await _putuskan(klien, dunia, oid, e)
    assert r.status_code == 409, r.text
    assert await so_kini(db, oid) == awal
    assert (await db.price_approvals.find_one({"id": e["ref_id"]}))["status"] == "pending"
    r = await _putuskan(klien, dunia, oid, e, "reject")
    assert r.status_code == 200, r.text


async def test_S4_status_bayar_dan_kelebihan_sesudah_harga_khusus(klien, db, dunia, kain):
    """Sudah lunas 1.942.500, harga khusus 9.500 menurunkan nilai 55.500: tetap lunas, jadwal ikut, orang keuangan dikabari."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])
    await _uang_masuk(klien, dunia, so["id"], 1_942_500)
    r = await _putuskan(klien, dunia, so["id"], e)
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert (kini["grand_total"], kini["payment_status"], kini.get("dp_ikut_nilai")) == (1_887_000, "paid", True), kini
    # kelebihannya langsung menjadi titipan pelanggan; pemegang Meja Finance dikabari lewat pintu titipan
    kabar = [n async for n in db.notifications.find({"ref": {"$regex": f"^titipan_pesanan_batal:{so['id']}"}}, {"_id": 0})]
    assert kabar and all("Rp 55.500 sekarang menjadi titipan" in k["body"] for k in kabar), kabar


async def test_S4_harga_khusus_naik_membuka_sisa_tagihan(klien, db, dunia, kain):
    """Status bayar yang tersimpan tidak tertinggal di "lunas" bila nilainya naik."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"], 10_500)
    await _uang_masuk(klien, dunia, so["id"], 1_942_500)
    assert (await so_kini(db, so["id"]))["payment_status"] == "paid"
    r = await _putuskan(klien, dunia, so["id"], e)
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert (kini["grand_total"], kini["payment_status"]) == (1_998_000, "partial")


async def test_S5_putusan_menunggu_koreksi_yang_sedang_berjalan(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    e = await _khusus(klien, db, dunia, so, kain["merah"])

    async def _harga_dikoreksi():
        await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"items.0.price": 12_000.0}})
    r = await _selagi_dipegang(so["id"], lambda: _putuskan(klien, dunia, so["id"], e), _harga_dikoreksi)
    assert r.status_code == 409 and "dikoreksi" in r.text, r.text
    assert _harga(await so_kini(db, so["id"]), kain["merah"]) == 12_000


async def test_S6_jenjang_memakai_nilai_pesanan_terbaru(db):
    from routers.so_approvals import so_entry_kind
    for jenis in ("nilai", "kredit"):
        _k, nilai = await so_entry_kind({"entity_id": KSC, "grand_total": 9_000_000}, {"type": jenis, "amount": 1_000_000})
        assert nilai == 9_000_000, jenis


# ── 3. uang masuk hanya memegang pesanan yang dituju ────────────────────────────────────────────────────────────────
async def _toko(db, d, n: int, nilai: float = 100_000) -> tuple:
    cus = uid("cus")
    await db.customers.insert_one({"id": cus, "name": f"Toko {cus}", "entity_id": KSC, "status": "active", "deposit_balance": 0.0,
                                   "created_at": now_iso()})
    ids = []
    for i in range(n):
        oid = uid("so")
        await db.sales_orders.insert_one({
            "id": oid, "number": oid.upper(), "entity_id": KSC, "customer_id": cus, "customer_name": "Toko", "status": "confirmed",
            "payment_term_code": "NET30", "payment_method": "kredit", "items": [], "allocations": [], "payments": [], "paid_total": 0.0,
            "payment_status": "unpaid", "total_amount": nilai, "net_subtotal": nilai, "dpp": nilai, "ppn_amount": 0.0, "ppn_rate": 0,
            "grand_total": nilai, "created_at": f"2026-01-{i + 1:02d}T08:00:00+07:00", "confirmed_at": now_iso()})
        ids.append(oid)
    return cus, ids


async def _masuk(klien, d, cus: str, jumlah: float, **kw):
    return await klien.post("/api/ar-receipts", headers=d["adm"], json={
        "customer_id": cus, "amount": jumlah, "method": "transfer", "entity_id": KSC, "account_id": d["rek"],
        "reference_no": uid("TRF"), **kw})


async def _dipegang_orang(ids: list, kerja):
    """`kerja` berjalan selagi `ids` terus dipegang orang lain."""
    async with kp.kunci_pesanan(ids, "kirim barang"):
        return await asyncio.create_task(kerja(), context=contextvars.Context())


async def test_U1_pesanan_lain_yang_sibuk_tidak_menolak_kasir(klien, db, dunia, monkeypatch):
    monkeypatch.setattr(kp, "TUNGGU", 0.5)
    cus, ids = await _toko(db, dunia, 6)
    r = await _dipegang_orang(ids[2:], lambda: _masuk(klien, dunia, cus, 150_000))
    assert r.status_code == 200, r.text
    assert [(a["order_id"], a["applied"]) for a in r.json()["allocations"]] == [(ids[0], 100_000), (ids[1], 50_000)]
    r = await _dipegang_orang(ids, lambda: _masuk(klien, dunia, cus, 30_000, jadikan_titipan=True))
    assert r.status_code == 200, r.text
    r = await _dipegang_orang([ids[1]], lambda: _masuk(klien, dunia, cus, 40_000))
    assert r.status_code == 409 and "kirim barang" in r.text, r.text


async def test_U2_tujuan_bergeser_selagi_menunggu(klien, db, dunia):
    """Pesanan tertua dilunasi selagi ditunggu: uangnya pindah ke pesanan berikutnya, yang dipegang lebih dulu."""
    cus, ids = await _toko(db, dunia, 3)

    async def _lunas():
        await db.sales_orders.update_one({"id": ids[0]}, {"$set": {"paid_total": 100_000, "payment_status": "paid", "payments": [
            {"id": uid("pay"), "kind": "kas", "amount": 100_000, "receipt_id": uid("arc"), "date": now_iso()}]}})
    r = await _selagi_dipegang(ids[0], lambda: _masuk(klien, dunia, cus, 60_000), _lunas)
    assert r.status_code == 200, r.text
    assert [(a["order_id"], a["applied"]) for a in r.json()["allocations"]] == [(ids[1], 60_000)]
    assert not await db.order_work_locks.count_documents({"_id": {"$in": ids}})


async def test_U3_saldo_pelanggan_dihitung_sekali_bukan_tiap_pesanan(klien, db, dunia, monkeypatch):
    from services import customer_balance_service as cbs
    asli, hitung = cbs.refresh_safe, []

    async def _catat(*a, **k):
        hitung.append(a)
        return await asli(*a, **k)
    monkeypatch.setattr(cbs, "refresh_safe", _catat)
    jumlah = {}
    for n in (2, 8):
        cus, ids = await _toko(db, dunia, n)
        hitung.clear()
        r = await _masuk(klien, dunia, cus, 100_000 * n)
        assert r.status_code == 200 and len(r.json()["allocations"]) == n, r.text
        jumlah[n] = len(hitung)
        assert {(await so_kini(db, o))["payment_status"] for o in ids} == {"paid"}
        saldo = await db.customer_balances.find_one({"customer_id": cus, "entity_id": KSC}, {"_id": 0}) or {}
        assert float(saldo.get("receivable") or saldo.get("ar_balance") or 0) == 0, saldo
    assert jumlah[2] == jumlah[8], jumlah


# ── 4. gudang ───────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktur", [True, False])
async def test_G1_barang_kurang_pada_pesanan_berfaktur_terbit_nota(klien, db, dunia, kain, faktur):
    so = await pesan(klien, db, dunia, kain, faktur=faktur)
    t = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": kain["merah"], "flow_type": "outbound"}, {"_id": 0})
    await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"status": "escalated", "picked_qty": 0, "escalation": {
        "status": "pending", "reason": "barang kurang", "prev_status": t["status"], "escalated_at": now_iso()}}})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/resolve-escalation", headers=dunia["adm"],
                         params={"adjusted_qty": t["quantity"] - 40, "resolution_notes": "rol cacat"})
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert kini["grand_total"] == so["grand_total"] - 444_000
    nota = await _nota(db, so["id"])
    if not faktur:
        assert nota == []
        return
    [n] = nota
    assert (n["kind"], n["source"], n["gross_amount"], n["ppn_amount"]) == ("credit_note", "perubahan_pesanan", 444_000, 44_000), n
    assert n["tax_invoice_number"] and n["status"] == "posted" and "CN-" in n["number"], n
    assert not [p for p in kini.get("payments") or [] if p.get("kind") == "nota_kredit"], "nilainya sudah turun di pesanan"
    fkt = await db.tax_invoices.find_one({"order_id": so["id"]}, {"_id": 0})     # putaran 5: fakturnya sendiri yang bertanda
    assert fkt["perlu_diganti"]["selisih_ppn"] == -44_000 and n["number"] in str(fkt["perlu_diganti"]["nota"]), fkt
    kabar = [k async for k in db.notifications.find({"type": "faktur_perlu_diganti", "ref": {"$regex": fkt["id"]}}, {"_id": 0})]
    assert kabar and all("lebih Rp" in k["body"] and fkt["number"] in k["title"] for k in kabar), kabar
    assert await _sisa_jadwal(so["id"]) == 0, "belum ada yang terkirim, jadi belum ada yang ditagih"


@pytest.mark.parametrize("pekerjaan", ["kirim", "faktur"])
async def test_G2_kirim_dan_faktur_menunggu_giliran(klien, db, dunia, kain, kirim, monkeypatch, pekerjaan):
    """Pekerjaan lain yang lebih lama dari tunggu biasa: petugas gudang dan pembuat faktur tidak ditolak."""
    monkeypatch.setattr(kp, "TUNGGU", 0.2)
    so = await pesan(klien, db, dunia, kain)
    from services.tax_invoice_service import issue_tax_invoice
    await _selagi_dipegang(so["id"], (lambda: kirim(so["id"])) if pekerjaan == "kirim" else
                           (lambda: issue_tax_invoice(so["id"], None, None, None, "Uji")))
    if pekerjaan == "kirim":
        assert (await so_kini(db, so["id"]))["status"] == "shipped"
    else:
        assert await db.tax_invoices.count_documents({"order_id": so["id"]}) == 1
