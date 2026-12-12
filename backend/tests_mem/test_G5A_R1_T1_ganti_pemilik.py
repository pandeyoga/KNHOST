"""G5-A putaran perbaikan 1 — T1 I-1 (tinjauan per tugas; probe P1): titipan lama tidak boleh pindah PT bersama PT pemilik.

Titipan lama (bagian `deposit_balance` yang belum ada di buku PT) dibaca milik PT pemilik data pelanggan
(`customers.entity_id`). Dulu `PATCH /customers/{id} {"entity_id": …}` memindahkannya diam-diam: titipan PT A Rp 300.000
menjadi milik PT B dan bisa dipakai kwitansi PT B (Dr 2-1400 PT B, padahal Cr 2-1400 di PT A) — kasus 10-DP-01.

Pilihan pelaksana (dicatat di laporan): ganti PT pemilik TETAP boleh; titipan lama dipindahkan ke buku PT pemilik LAMA
dalam tulisan yang SAMA dengan pergantian (bersyarat `entity_id` lama + `titipan_rev`), jadi saldo per PT tidak berubah
dan jejaknya tercatat di `titipan_pemetaan` (sebab "ganti PT pemilik"). Penolakan tidak dipilih karena mengganti PT
pemilik pelanggan adalah pekerjaan data master biasa, sedangkan pemetaan titipan lama baru jalan atas izin pemilik (H3).

Hitung tangan: L milik A, titipan lama 300.000 → A 300.000, B 0. Pindah ke B → A 300.000 (buku PT A), B 0,
`deposit_balance` 300.000. Kwitansi B memakai 100.000 → 400; kwitansi A memakai 100.000 untuk pesanan A → 200, A 200.000.

PLG-T4 (jalur SENGAJA diubah) — ganti PT pemilik tidak lagi lewat `PATCH /customers/{id} {"entity_id"}` (kini 400
`LEWAT_PINDAH_SALES`), tetapi lewat pintu kepemilikan `POST /customers/{id}/reassign` (`to_entity_id`, sales PT tujuan,
alasan). Aturan titipannya sama (`customer_deposit_service.ganti_pemilik`, sebab "ganti PT pemilik").

    python -m pytest backend/tests_mem/test_G5A_R1_T1_ganti_pemilik.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

A, B = "ent_ksc", "ent_kanda"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r1_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, eid: str, nomor: str) -> None:
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": f"BCA {nomor}",
        "account_number": nomor, "holder_name": "PT Uji", "entity_id": eid})
    assert r.status_code == 200, r.text


async def _pesanan_terkirim(db, cid: str, eid: str, total: float = 100_000) -> dict:
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5R1-{next(_n)}", "entity_id": eid, "customer_id": cid,
          "customer_name": "Toko", "status": "shipped", "grand_total": float(total), "ppn_amount": 0.0,
          "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "NET30", "items": [],
          "created_at": now_iso(), "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                         # FIXTURE
    assert await gl.post_sales_order(so)
    return so


@pytest.fixture(scope="module")
async def siap(klien, akun, sesi):
    hA = await sesi("admin@kainnusantara.id", entitas=A)
    hB = await sesi("admin@kainnusantara.id", entitas=B)
    await _rekening(klien, hA, A, "561-000-0001")
    await _rekening(klien, hB, B, "561-000-0002")
    return {"hA": hA, "hB": hB, "sB": await akun("sales", entitas=(B,))}


async def _pindah_pt(klien, siap, cid: str):
    """PLG-T4 — ganti PT pemilik lewat pintu kepemilikan (sales aktif di daftar sales PT B)."""
    return await klien.post(f"/api/customers/{cid}/reassign", headers=siap["hA"], json={
        "assigned_sales_id": siap["sB"]["id"], "to_entity_id": B, "reason": "pindah PT pengelola"})


async def _titipan(db, cid):
    from services import customer_deposit_service as cds
    c = await db.customers.find_one({"id": cid}, {"_id": 0})
    return {"A": cds.saldo_dari(c, A), "B": cds.saldo_dari(c, B), "jumlah": float(c.get("deposit_balance") or 0)}


async def test_G5A_R1_T1_U1_ganti_PT_pemilik_tidak_memindah_titipan_lama(klien, db, siap):
    L = _id("cus")
    await db.customers.insert_one({"id": L, "name": "Toko G5R1 L", "entity_id": A, "status": "active",
                                   "deposit_balance": 300_000.0})                                     # FIXTURE lama
    assert await _titipan(db, L) == {"A": 300_000, "B": 0, "jumlah": 300_000}
    r = await klien.patch(f"/api/customers/{L}", headers=siap["hA"], json={"data": {"entity_id": B}})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "LEWAT_PINDAH_SALES", r.text
    r = await _pindah_pt(klien, siap, L)
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": L}, {"_id": 0})
    assert c["entity_id"] == B
    assert await _titipan(db, L) == {"A": 300_000, "B": 0, "jumlah": 300_000}
    assert c["titipan_per_pt"][A] == 300_000
    jejak = c["titipan_pemetaan"][-1]
    assert (jejak["pt"], jejak["amount"], jejak["sebab"]) == (A, 300_000, "ganti PT pemilik")
    so_b = await _pesanan_terkirim(db, L, B)
    r = await klien.post("/api/ar-receipts", headers=siap["hB"], json={
        "customer_id": L, "amount": 0, "method": "transfer", "entity_id": B, "use_deposit_amount": 100_000,
        "reference_no": f"TRF-G5R1-{next(_n)}", "allocations": [{"order_id": so_b["id"], "amount": 100_000}]})
    assert r.status_code == 400, r.text                                                # titipan PT A tidak terpakai di B
    so_a = await _pesanan_terkirim(db, L, A)
    r = await klien.post("/api/ar-receipts", headers=siap["hA"], json={
        "customer_id": L, "amount": 0, "method": "transfer", "entity_id": A, "use_deposit_amount": 100_000,
        "reference_no": f"TRF-G5R1-{next(_n)}", "allocations": [{"order_id": so_a["id"], "amount": 100_000}]})
    assert r.status_code == 200, r.text
    assert await _titipan(db, L) == {"A": 200_000, "B": 0, "jumlah": 200_000}


async def test_G5A_R1_T1_U2_tanpa_titipan_lama_ganti_PT_biasa(klien, db, siap):
    K = _id("cus")
    await db.customers.insert_one({"id": K, "name": "Toko G5R1 K", "entity_id": A, "status": "active"})  # FIXTURE
    r = await _pindah_pt(klien, siap, K)
    assert r.status_code == 200, r.text
    r = await klien.patch(f"/api/customers/{K}", headers=siap["hA"], json={"data": {"pic_name": "bu sari"}})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": K}, {"_id": 0})
    assert c["entity_id"] == B and c["pic_name"] and not c.get("titipan_pemetaan")
