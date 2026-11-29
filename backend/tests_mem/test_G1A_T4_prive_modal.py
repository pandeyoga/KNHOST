"""G1-A T4 — FIX-14 (14-KK-03): kas manual KELUAR berkategori "Setoran Modal" dulu dijurnal sebagai beban 6-4000 (kata
kunci "modal" hanya ada di tabel MASUK). Kini "Setoran Modal" hanya untuk uang masuk; uang perusahaan yang diambil pemilik
dicatat dengan kategori **Prive** (arah keluar) berakun pemetaan `ekuitas.prive`. Akun prive tidak disebut keputusan
pemilik → kunci pemetaan lahir TANPA bawaan dan kas Prive ditolak sampai Finance memetakannya (titik henti H4).

Rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 4. Sumber `14_keuangan_rekon_aset_kas_gaji.md` §3.1.

Persiapan: PT uji `G1A4` (bagan akun baku + akun ekuitas uji 3-1900 "Prive Uji", FIXTURE), rekening kas besar
bersaldo awal 0 (FIXTURE). PT kedua `G1A4B` tanpa pemetaan. Kas dicatat lewat ALUR `POST /api/cash-transactions`.

Hitung tangan:
  U3 kas keluar Prive Rp 250.000 → Dr 3-1900 Prive 250.000 / Cr 1-1100 Kas Besar 250.000.
  U6 kas masuk Setoran Modal Rp 1.000.000 → Dr 1-1100 1.000.000 / Cr 3-1000 Modal Disetor 1.000.000 (perilaku lama).
"""
from __future__ import annotations

import pytest

from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio

PESAN_MODAL = ("Setoran Modal hanya untuk uang masuk. Uang perusahaan yang diambil pemilik dicatat dengan kategori "
               "Prive.")
PESAN_PRIVE_MASUK = ("Prive hanya untuk uang keluar (diambil pemilik). Setoran dari pemilik dicatat dengan kategori "
                     "Setoran Modal.")


async def _pt(db, kode: str) -> dict:
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji(kode)
    rek = f"rek_{kode.lower()}"
    if not await db.bank_accounts.find_one({"id": rek}):
        await db.bank_accounts.insert_one({"id": rek, "name": f"Kas Besar {kode}", "entity_id": eid,
                                           "account_type": "bank", "cash_type": "kas_besar", "bank_name": "BCA",
                                           "is_active": True, "opening_balance": 0,
                                           "created_at": "2000-01-01T00:00:00"})
    invalidate_status_cache()
    return {"id": eid, "rek": rek}


@pytest.fixture(scope="module")
async def siap(db, kepala_admin):
    from services import gl_service as gl
    a = await _pt(db, "G1A4")
    b = await _pt(db, "G1A4B")
    from types import SimpleNamespace
    await gl.create_account(SimpleNamespace(code="3-1900", name="Prive Uji", type="equity", parent_code="3-0000",
                                            is_postable=True, description="", currency="IDR"), entity_id=a["id"])
    return {"a": a, "b": b, "h_a": {**kepala_admin, "X-Entity-Id": a["id"]},
            "h_b": {**kepala_admin, "X-Entity-Id": b["id"]}}


def _isi(rek: str, kategori: str, arah: str = "out", nominal: float = 250_000) -> dict:
    return {"cash_type": "kas_besar", "direction": arah, "amount": nominal, "category": kategori,
            "description": f"uji G1A4 {kategori}", "account_id": rek}


async def _baris(db, kas_id: str) -> set:
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert je, "jurnal kas tidak ada"
    return {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]}


async def _n_kas(db, rek: str) -> int:
    return await db.cash_transactions.count_documents({"account_id": rek})


# ── Registri ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1A_T4_U0_kunci_pemetaan_prive_tanpa_bawaan():
    from services import gl_mapping_registry as reg
    e = reg.require("ekuitas.prive")
    assert (e["default"], e["allowed_types"], e["remap"]) == ("", ["equity"], False), e
    assert "ekuitas" in {m for m, _l in reg.MODULES}


async def test_G1A_T4_U0b_prive_dicocokkan_tepat_bukan_potongan_kata():
    """Perbaikan putaran 1 — kategori teks bebas dari API yang hanya MEMUAT kata "prive" (mis. "operasional bukan
    prive") bukan Prive: tetap beban menurut tabel kata kunci, tidak dijurnal ke ekuitas. Nilai layar ("prive") dan
    labelnya diterima."""
    from services import gl_service as gl
    for kat in ("prive", "Prive", " PRIVE ", "Prive (diambil pemilik)"):
        assert gl.kategori_prive(kat) is True, kat
    for kat in ("operasional bukan prive", "priveleged", "private car hire", "", None, "operasional"):
        assert gl.kategori_prive(kat) is False, kat
    assert gl.cash_contra_account({"ref_type": "manual", "direction": "out",
                                   "category": "operasional bukan prive"}) == "6-4000"


# ── U1 — Setoran Modal arah keluar ditolak ───────────────────────────────────────────────────────────────────────
async def test_G1A_T4_U1_setoran_modal_keluar_ditolak_tanpa_tulisan(klien, db, siap):
    n = await _n_kas(db, siap["a"]["rek"])
    for kat in ("modal", "Setoran Modal"):
        r = await klien.post("/api/cash-transactions", headers=siap["h_a"], json=_isi(siap["a"]["rek"], kat))
        assert (r.status_code, r.json().get("detail")) == (400, PESAN_MODAL), (kat, r.text)
    assert await _n_kas(db, siap["a"]["rek"]) == n
    from services import cash_ledger as cl
    assert cl.kategori_kas_manual_ditutup("prive") is False   # bukan kategori Pembelian/Gaji


# ── U2 — Prive tanpa pemetaan ditolak (H4) ───────────────────────────────────────────────────────────────────────
async def test_G1A_T4_U2_prive_tanpa_pemetaan_ditolak(klien, db, siap):
    n = await _n_kas(db, siap["a"]["rek"])
    r = await klien.post("/api/cash-transactions", headers=siap["h_a"], json=_isi(siap["a"]["rek"], "prive"))
    assert r.status_code == 409, r.text
    assert "Akun Prive belum ditetapkan" in r.json()["detail"] and "Pemetaan Akun" in r.json()["detail"], r.text
    assert await _n_kas(db, siap["a"]["rek"]) == n
    r = await klien.post("/api/cash-transactions", headers=siap["h_a"], json=_isi(siap["a"]["rek"], "prive", "in"))
    assert (r.status_code, r.json().get("detail")) == (400, PESAN_PRIVE_MASUK), r.text


# ── U3 — Prive berakun pemetaan PT → jurnal ekuitas; PT lain tetap ditolak ─────────────────────────────────────────
async def test_G1A_T4_U3_prive_dijurnal_ke_akun_pemetaan(klien, db, siap):
    from services import gl_mapping_service as glm
    await glm.set_mapping("ekuitas.prive", siap["a"]["id"], "3-1900", "uji G1A T4", AKTOR_UJI)
    r = await klien.post("/api/cash-transactions", headers=siap["h_a"], json=_isi(siap["a"]["rek"], "prive"))
    assert r.status_code == 200, r.text
    kas = r.json()
    assert kas["contra_account_code"] == "3-1900"          # potret akun di dokumen kas
    assert await _baris(db, kas["id"]) == {("3-1900", 250_000.0, 0.0), ("1-1100", 0.0, 250_000.0)}
    r = await klien.post("/api/cash-transactions", headers=siap["h_b"], json=_isi(siap["b"]["rek"], "prive"))
    assert r.status_code == 409, r.text


# ── U4 — 02 §1: periode tertutup → tanpa tulisan; jurnal dipaksa gagal → kas failed → ulang → hasil tunggal ──────────
async def test_G1A_T4_U4_gagal_lalu_diulang_hasil_tunggal(klien, db, siap, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    a = siap["a"]
    n = await _n_kas(db, a["rek"])
    async with paksa_jurnal_gagal("periode", entity_id=a["id"], period_key=tanggal_buku()[:7]):
        r = await klien.post("/api/cash-transactions", headers=siap["h_a"], json=_isi(a["rek"], "prive", nominal=75_000))
        assert r.status_code == 409, r.text
    assert await _n_kas(db, a["rek"]) == n
    h = {**siap["h_a"], "Idempotency-Key": "g1a4-u4-prive"}
    async with paksa_jurnal_gagal("sisip", entity_id=a["id"], source_type="cash_transaction"):
        r = await klien.post("/api/cash-transactions", headers=h, json=_isi(a["rek"], "prive", nominal=75_000))
        assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    kas = await db.cash_transactions.find_one({"account_id": a["rek"], "amount": 75_000}, {"_id": 0})
    assert kas and kas["gl_status"] == "failed" and kas["contra_account_code"] == "3-1900"
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=siap["h_a"])
    assert r.status_code == 200, r.text
    assert await db.cash_transactions.count_documents({"account_id": a["rek"], "amount": 75_000}) == 1
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction", "source_id": kas["id"],
                                                     "status": {"$ne": "void"}}) == 1
    assert await _baris(db, kas["id"]) == {("3-1900", 75_000.0, 0.0), ("1-1100", 0.0, 75_000.0)}


# ── U5 — pengajuan kas keluar & anggaran ─────────────────────────────────────────────────────────────────────────
async def test_G1A_T4_U5_anggaran_tidak_menghitung_prive_dan_pembuat_kas_menolak_modal_keluar(db, siap):
    from services import budget_service as bs
    from services import cash_ledger as cl
    assert await bs.cash_budget_targets({"direction": "out", "ref_type": "manual", "category": "prive",
                                         "entity_id": siap["a"]["id"], "amount": 100_000}) == []
    # pintu tunggal `create_cash` (dipakai juga saat pengajuan kas keluar disetujui) menolak modal keluar
    with pytest.raises(cl.CashRejected) as ei:
        await cl.create_cash(entity_id=siap["a"]["id"], direction="out", amount=100_000, ref_type="manual",
                             ref_id="g1a4_u5", account_id=siap["a"]["rek"], category="modal",
                             description="uji", actor="Uji")
    assert ei.value.status_code == 400 and ei.value.detail == PESAN_MODAL
    assert not await db.cash_transactions.find_one({"ref_type": "manual", "ref_id": "g1a4_u5"})


# ── U6 — Setoran Modal masuk tetap seperti sebelumnya ────────────────────────────────────────────────────────────
async def test_G1A_T4_U6_setoran_modal_masuk_tetap(klien, db, siap):
    r = await klien.post("/api/cash-transactions", headers=siap["h_a"],
                         json=_isi(siap["a"]["rek"], "modal", "in", 1_000_000))
    assert r.status_code == 200, r.text
    assert await _baris(db, r.json()["id"]) == {("1-1100", 1_000_000.0, 0.0), ("3-1000", 0.0, 1_000_000.0)}
