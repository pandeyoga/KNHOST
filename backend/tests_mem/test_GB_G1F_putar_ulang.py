"""G1-F (tinjauan P1) — jawaban yang diputar ulang: keterangannya untuk layar, dan dokumen lama yang sudah batal.

Kunci kirim ulang boleh menjawab "berhasil" hanya selama dokumen yang dulu dibuatnya masih berlaku. Dokumennya sudah batal
→ kiriman itu dijalankan sebagai kiriman baru, tepat sekali. Antrean HP yang mengirim sendiri (tanpa ditekan orang) tidak
membuatnya: butirnya ditandai supaya pemakainya yang memutuskan.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from urllib.parse import unquote

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from g4fix_kontrabon_bantu import BARIS, REK, siapkan
from core_utils import now_iso
from services.book_date import tanggal_buku
from test_KB2_2_pengajuan import _kirim, _peran_segar, _pt  # noqa: F401 — perlengkapan PT & pengajuan kas

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
JALUR = "/api/ar-receipts"


def _ket(r) -> dict:
    return json.loads(unquote(r.headers["x-idempotent-doc"]))


def _k(h, kunci, **lain):
    return {**h, "Idempotency-Key": kunci, **lain}


@pytest.fixture
async def rakit(db, monkeypatch):
    """Aplikasi kecil di balik middleware asli: tiap kiriman yang DIJALANKAN menyisipkan satu kwitansi."""
    import httpx

    import idempotency as idem

    async def uid(_req):
        return "usr_uji"
    monkeypatch.setattr(idem, "_session_user_id", uid)
    jalan: list = []

    async def buat(request: Request):
        await asyncio.sleep(0)
        jalan.append(request.headers.get("idempotency-key"))
        n = uuid.uuid4().hex[:8]
        d = {"id": f"arc_{n}", "number": f"UJI/KW-{n}", "status": "posted", "entity_id": KSC}
        await db.ar_receipts.insert_one(dict(d))
        return JSONResponse(d)

    async def batal(request: Request):
        jalan.append("batal")
        rid = request.path_params["rid"]
        await db.ar_receipts.update_one({"id": rid}, {"$set": {"status": "void"}})
        return JSONResponse({"id": rid, "ok": True})
    app = Starlette(routes=[Route(JALUR, buat, methods=["POST"]), Route(JALUR + "/{rid}/void", batal, methods=["POST"])])
    app.add_middleware(idem.IdempotencyMiddleware)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://uji") as k:
        async def kirim(kunci, url=JALUR, **header):
            return await k.post(url, json={"amount": 1}, headers=_k(header, kunci))
        yield jalan, kirim


async def test_P1_putar_ulang_menyebut_nomor_jam_dan_tautan(rakit):
    jalan, kirim = rakit
    a = await kirim("p1-ket")
    assert "x-idempotent-doc" not in a.headers
    b = await kirim("p1-ket")
    ket = _ket(b)
    assert b.headers["x-idempotent-replay"] == "true" and len(jalan) == 1
    assert ket["number"] == a.json()["number"] and ket["label"] == "Kwitansi Pelanggan" and ket["at"][:4].isdigit()
    assert ket["link"]["focus_id"] == a.json()["id"] and ket["link"]["view"] == "collection-worklist"


async def test_P1_dokumen_batal_dijalankan_sebagai_kiriman_baru_tepat_sekali(rakit, db):
    jalan, kirim = rakit
    ke = [(await kirim("p1-batal")).json()["id"]]
    for n in (2, 3):   # batal → catat ulang, dua putaran dengan kunci yang sama dari layar
        await db.ar_receipts.update_one({"id": ke[-1]}, {"$set": {"status": "void"}})
        hasil = await asyncio.gather(*[kirim("p1-batal") for _ in range(5)])
        assert len(jalan) == n
        berhasil = {h.json()["id"] for h in hasil if h.status_code == 200}
        assert len(berhasil) == 1 and berhasil.isdisjoint(ke)
        assert all(h.status_code == 200 or h.json()["detail"]["code"] == "IDEMPOTENT_IN_PROGRESS" for h in hasil)
        ke.append(berhasil.pop())
        ulang = await kirim("p1-batal")
        assert ulang.json()["id"] == ke[-1] and ulang.headers["x-idempotent-replay"] == "true"
    # Layanan yang menurunkan id dokumen dari kunci harus menerima kunci lain, bukan kunci dokumen yang batal.
    assert len(set(jalan)) == 3


async def test_P1_antrean_otomatis_tidak_mencatat_ulang_sendiri(rakit, db):
    jalan, kirim = rakit
    a = (await kirim("p1-auto")).json()
    await db.ar_receipts.update_one({"id": a["id"]}, {"$set": {"status": "void"}})
    r = await kirim("p1-auto", **{"X-Idempotency-Auto": "true"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "IDEMPOTENT_DOC_CANCELLED"
    assert a["number"] in r.json()["detail"]["message"] and "x-idempotency-retry" not in r.headers
    assert len(jalan) == 1


async def test_P1_kirim_ulang_pembatalannya_sendiri_tetap_diputar(rakit):
    jalan, kirim = rakit
    a = (await kirim("p1-asal")).json()
    url = f"{JALUR}/{a['id']}/void"
    await kirim("p1-void", url)
    r = await kirim("p1-void", url)
    assert r.status_code == 200 and r.headers["x-idempotent-replay"] == "true" and jalan.count("batal") == 1


async def test_P1_kwitansi_asli_batal_lalu_dicatat_ulang(klien, db, kepala_admin):
    await db.customers.insert_one({"id": "c_p1", "name": "Toko P1", "entity_id": KSC, "status": "active"})
    await db.bank_accounts.insert_one({
        "id": "ba_p1", "name": "Kas P1", "account_type": "cash", "cash_type": "kas_besar", "entity_id": KSC,
        "is_active": True, "status": "active", "opening_balance": 0})
    isi = {"customer_id": "c_p1", "amount": 150_000, "method": "cash", "account_id": "ba_p1", "date": tanggal_buku(),
           "allocations": []}
    a = await klien.post(JALUR, headers=_k(kepala_admin, "p1-asli"), json=isi)
    assert a.status_code == 200, a.text
    v = await klien.post(f"{JALUR}/{a.json()['id']}/void?reason=salah%20pelanggan", headers=kepala_admin)
    assert v.status_code == 200, v.text
    b = await klien.post(JALUR, headers=_k(kepala_admin, "p1-asli"), json=isi)
    assert b.status_code == 200 and b.json()["id"] != a.json()["id"] and b.json()["status"] != "void", b.text
    assert "x-idempotent-replay" not in b.headers
    hidup = await db.ar_receipts.count_documents({"customer_id": "c_p1", "status": {"$ne": "void"}})
    kas = await db.cash_transactions.count_documents({"ref_id": b.json()["id"], "status": "posted"})
    assert (hidup, kas) == (1, 1)


async def test_P1_bayar_tagihan_yang_dianulir_dibayar_sungguhan(klien, db, kepala_admin):
    s = await siapkan(klien, db, kepala_admin, "G1F-P1")
    h = s["h"]
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": s["vid"], "supplier_invoice_no": "INV-G1F-P1", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "non_ppn"})
    bid = r.json()["id"]
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=h)).status_code == 200
    isi = {"amount": 700000, "paid_at": now_iso()[:10], "bank_account_id": REK, "method": "transfer"}
    url = f"/api/vendor-bills/{bid}/pay"
    a = await klien.post(url, headers=_k(h, "p1-bayar"), json=isi)
    assert a.status_code == 200, a.text
    bayar = a.json()["payments"][-1]
    ulang = await klien.post(url, headers=_k(h, "p1-bayar"), json=isi)
    kas = await db.cash_transactions.find_one({"ref_id": bid, "status": "posted"})
    assert _ket(ulang)["number"] == kas["number"]   # yang disebut layar = nomor kasnya, bukan nomor tagihan
    v = await klien.post(f"/api/vendor-bills/{bid}/payments/{bayar['id']}/void", headers=h,
                         json={"notes": "salah rekening bayar"})
    assert v.status_code == 200, v.text
    b = await klien.post(url, headers=_k(h, "p1-bayar"), json=isi)
    assert b.status_code == 200 and "x-idempotent-replay" not in b.headers, b.text
    assert b.json()["status"] == "paid"
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": "posted"}) == 1


async def test_P1_pengajuan_kas_keluar(klien, db, akun, sesi, peran_tanpa_acuan):
    """Pengajuan kas keluar dijawab layanannya sendiri (bukan rekaman kunci): keterangan dan aturan batalnya sama."""
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    a = await _kirim(klien, pt, 9_000_000, kunci="p1-pkk")
    assert a.status_code == 202, a.text
    p = a.json()["request"]
    r = await _kirim(klien, pt, 9_000_000, kunci="p1-pkk")
    assert r.headers.get("x-idempotent-replay") == "true" and _ket(r)["number"] == p["number"]
    v = await klien.post(f"/api/cash-out-requests/{p['id']}/cancel", headers=pt["o"]["aju"]["h"], json={"alasan": "salah isi"})
    assert v.status_code == 200, v.text
    for _ in range(2):
        b = await _kirim(klien, pt, 9_000_000, kunci="p1-pkk")
        assert b.status_code == 202 and b.json()["request"]["id"] != p["id"], b.text
    q = {"entity_id": pt["id"], "status": "menunggu_persetujuan"}
    assert await db.cash_out_requests.count_documents(q) == 1
