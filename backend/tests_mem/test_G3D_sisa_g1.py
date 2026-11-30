"""G3-D T5 — sisa tinjauan G1 sisi server.

* (2) `/pdf/doc-types` menjawab pemegang izin aksi dokumen apa pun (lihat/cetak dokumen, tanda tangan, kirim) — dulu 403 tanpa
  `document.view` sehingga tombol dokumen bergantung izin lihat; tanpa satu pun izin itu tetap 403.
* (3) aturan WA otomatis membawa `doc_label` dari registri (layar tidak menampilkan kode mentah untuk jenis di luar modul pengatur).
* (4) setor pajak: `periksa_ulang_akun` tidak menahan penyelesaian bila jurnal kas SUDAH terposting.
"""
from __future__ import annotations

import datetime

import pytest

from pembantu import jurnal, pt_uji as _pt_uji

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK = "rek_g3dx"


# ── (2) /pdf/doc-types: izin aksi dokumen apa pun ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("izin", [{"document": ["print"]}, {"document": ["view"]}, {"esign": ["sign"]},
                                  {"document_delivery": ["send"]}, {"esign": ["view"]}])
async def test_doc_types_menerima_pemegang_izin_aksi_dokumen(klien, sesi, akun, peran_tanpa_acuan, izin):
    h = await sesi(await akun(await peran_tanpa_acuan(izin)))
    r = await klien.get("/api/pdf/doc-types", headers=h)
    assert r.status_code == 200, (izin, r.text)


async def test_doc_types_tanpa_izin_dokumen_tetap_403(klien, sesi, akun, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"logistics": ["view"], "order": ["view"]})))
    r = await klien.get("/api/pdf/doc-types", headers=h)
    assert r.status_code == 403 and "belum punya akses" in r.text.lower(), r.text


async def test_doc_types_cetak_tanpa_lihat_modul_hanya_jenis_modulnya(klien, sesi, akun, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"document": ["print"], "order": ["view"]})))
    jenis = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=h)).json()}
    assert "sales_order" in jenis and jenis["sales_order"]["can_print"] is True
    assert "vendor_bill" not in jenis and "penalty" not in jenis


# ── (3) aturan WA otomatis: label jenis dari server ────────────────────────────────────────────────────────────────
async def test_aturan_wa_membawa_label_jenis(klien, kepala_admin, db):
    await db.wa_auto_rules.delete_many({})
    r = await klien.post("/api/deliveries/whatsapp/rules", headers=kepala_admin,
                         json={"doc_type": "penalty", "event": "issued", "recipient_mode": "customer"})
    assert r.status_code in (200, 201), r.text
    await db.wa_auto_rules.insert_one({"id": "warule_g3d_lama", "doc_type": "jenis_sudah_dicabut", "event": "x",
                                       "recipient_mode": "customer", "created_at": "2026-11-01T00:00:00+00:00"})
    rules = {x["doc_type"]: x for x in (await klien.get("/api/deliveries/whatsapp/rules", headers=kepala_admin)).json()["rules"]}
    assert rules["penalty"]["doc_label"] == "Nota Denda Keterlambatan"
    assert rules["jenis_sudah_dicabut"]["doc_label"] == ""   # tak dikenal → kosong (layar memakai kalimat umum, bukan kode)


# ── (4) setor pajak: jurnal kas sudah terposting → tidak diperiksa ulang ─────────────────────────────────────────────
@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G3DX")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G3DX", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "1",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    await jurnal(eid, "2026-10-15", [("1-1200", 1_100_000, 0), ("4-1000", 0, 1_000_000), ("2-1200", 0, 100_000)],
                 "uji penjualan ber-PPN", "uji_g3dx_jual")
    return eid


@pytest.fixture(scope="module")
async def adm(sesi, pt):
    return await sesi("admin@kainnusantara.id", entitas=pt)


async def test_G3D_jurnal_kas_terposting_tidak_diperiksa_ulang(klien, db, adm, pt):
    p = await klien.put("/api/gl/account-mappings/pajak.hutang_ppn", headers=adm,
                        json={"entity_id": pt, "account_code": "2-1200", "reason": "uji G3-D setor pajak"})
    assert p.status_code == 200, p.text
    r = await klien.post(BASE, headers={**adm, "Idempotency-Key": "g3dx-1"},
                         json={"jenis": "ppn", "masa": "2026-10", "nominal": 9_000, "tanggal_setor": "2026-11-10",
                               "account_id": REK})
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    r = await klien.post(f"{BASE}/{sid}/post", headers=adm)
    assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    # proses terputus sesudah jurnal kas terposting tetapi sebelum setoran ditandai selesai
    await db.tax_remittances.update_one({"id": sid}, {"$set": {"status": "memposting", "gl_status": "pending"}})
    # pemetaan PPN keluaran berubah di antara — akun hutang yang dipotret tidak lagi sesuai
    m = await klien.put("/api/gl/account-mappings/penjualan.ppn_keluaran", headers=adm,
                        json={"entity_id": pt, "account_code": "2-1900", "reason": "uji G3-D setor pajak"})
    assert m.status_code == 200, m.text
    try:
        r = await klien.post(f"{BASE}/{sid}/post", headers=adm)
        assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
    finally:
        await klien.post("/api/gl/account-mappings/penjualan.ppn_keluaran/reset", headers=adm,
                         json={"entity_id": pt, "reason": "pulihkan sesudah uji G3-D"})
    assert await db.cash_transactions.count_documents({"ref_id": sid}) == 1
