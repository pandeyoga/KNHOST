"""G9-A — foto toko, foto kunjungan, dan bukti uang ikut disimpan di Cloudflare. Yang dijaga: isinya hanya keluar lewat rute
aplikasi yang memeriksa izin, jawabannya tidak disimpan peramban atau perantara, dan pesan galatnya tidak memuat letak
berkas, nama pelanggan, atau nama orang."""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

from awan_palsu import ISIAN, AwanPalsu
from services import berkas_awan as ba
from services import penyimpanan_awan as awan
from services import penyimpanan_foto as foto
from services import storage_service as st
from services.penyimpanan_jenis import PETA

pytestmark = pytest.mark.anyio
FOTO = b"\xff\xd8\xff" + b"bukti" * 60
KSC, ORANG = "ent_ksc", "Ibu Sari Toko Melati"
BACKEND = Path(__file__).resolve().parents[1]

#: (awalan path, koleksi, kolom daftar lampiran, kolom path, alamat). {d} = dokumen, {a} = lampiran.
RUTE = [
    ("kn7/visit/", "hr_visits", "photos", "path", "/api/hr/visits/{d}/photo/{a}"),
    ("kn7/customer-verification/", "customers", None, "path", "/api/customers/{d}/verification/photo"),
    ("bank_statement_lines/", "bank_statement_lines", "lampiran_catat", "path", "/api/bank-reconciliation/lines/{d}/lampiran/{a}"),
    ("biaya_kirim/", "biaya_kirim", "bukti", "path", "/api/logistics/ongkir/{d}/lampiran/{a}"),
    ("cash_advance_settlements/", "cash_advance_settlements", "attachments", "path", "/api/cash-advance-settlements/{d}/attachments/{a}"),
    ("petty_expenses/", "petty_expenses", "lampiran", "path", "/api/kas-kecil/pengeluaran/{d}/lampiran/{a}"),
    ("reimbursement_claims/", "reimbursement_claims", "lampiran", "path", "/api/kas-kecil/reimbursement/{d}/lampiran/{a}"),
    ("supplier_prepayments/", "supplier_prepayments", "attachments", "path", "/api/supplier-prepayments/{d}/attachments/{a}"),
    ("tax_remittances/", "tax_remittances", "attachments", "path", "/api/tax/remittances/{d}/attachments/{a}"),
    ("vendor_bills/", "vendor_bills", "attachments", "path", "/api/expense-bills/{d}/attachments/{a}"),
    ("kn7/payment_reports/", "payment_reports", "attachments", "storage_path", "/api/payment-reports/{d}/attachments/{a}"),
    ("kn7/price_approvals/", "price_approvals", "attachments", "storage_path", "/api/price-approvals/{d}/attachments/{a}/download"),
    ("kn7/so_approvals/", "sales_orders", "evidence", "storage_path", "/api/sales-orders/{d}/approvals/apr1/evidence/{a}/download"),
    ("doc_amendments/", "doc_amendments", "attachments", "path", "/api/amendments/{d}/attachments/{a}"),
    ("kn7/obrolan/", "kerja_pesan", "berkas", "path", "/api/kerja/berkas/{d}/{a}"),
]


@pytest.fixture
async def r2(monkeypatch, tmp_path, aplikasi, db):
    p = AwanPalsu()
    monkeypatch.setenv("KN_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(st, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(awan, "_buat_klien", lambda cfg, rahasia: p)
    for d in (awan._KLIEN, ba._PINDAI, ba._JALAN):
        d.clear()
    awan.lupakan()
    await foto.simpan(dict(ISIAN), "Uji")
    assert (await foto.uji("Uji"))["ok"]
    await foto.nyalakan(True, "Uji")
    yield p
    p.mati = False
    await ba.tunggu_latar()
    await db[ba.KOLEKSI].delete_many({})
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    awan.lupakan()


async def _siapkan(db, awalan, koleksi, kolom, kolom_path, alamat):
    """Dokumen paling sederhana yang diterima rutenya, dengan satu berkas yang hanya ada di Cloudflare."""
    did, aid = f"g9a_{uuid.uuid4().hex[:10]}", f"att_{uuid.uuid4().hex[:8]}"
    path = f"{awalan}{did}/{aid}-{ORANG}.jpg"
    await st.put_object(path, FOTO, "image/jpeg")
    lampiran = {"id": aid, kolom_path: path, "filename": f"{ORANG}.jpg", "original_filename": "bukti.jpg",
                "content_type": "image/jpeg", "size": len(FOTO), "is_deleted": False}
    doc = {"id": did, "entity_id": KSC, "status": "draft", "customer_name": ORANG, "number": "UJI-1"}
    if koleksi == "customers":
        doc["verification"] = {"photo": lampiran}
    elif koleksi == "sales_orders":
        doc["pending_approvals"] = [{"id": "apr1", kolom: [lampiran]}]
    else:
        doc[kolom] = [lampiran]
    if koleksi == "kerja_pesan":
        from services.kanal_service import SEMUA
        kanal = {"id": f"knl_{did}", "entity_id": KSC, "nama": "Uji", "cakupan": SEMUA}
        await db.kerja_kanal.insert_one(dict(kanal))
        doc.update(ruang_tipe="kanal", ruang_id=kanal["id"])
    if koleksi == "vendor_bills":
        from services.expense_bill_service import BILL_TYPE
        doc["bill_type"] = BILL_TYPE
    if koleksi == "payment_reports":
        so = {"id": f"so_{did}", "entity_id": KSC, "status": "draft", "customer_name": ORANG}
        await db.sales_orders.insert_one(dict(so))
        doc["order_id"] = so["id"]
    await db[koleksi].insert_one(dict(doc))
    return path, alamat.format(d=did, a=aid)


def test_setiap_jenis_pribadi_dan_uang_ada_di_daftar_uji():
    perlu = {a for j in ("verifikasi_toko", "kunjungan", "bukti_uang", "laporan_bayar", "persetujuan", "obrolan") for a in PETA[j].awalan}
    assert perlu == {r[0] for r in RUTE}


@pytest.mark.parametrize("rute", RUTE, ids=[r[0] for r in RUTE])
async def test_hanya_lewat_aplikasi_dengan_izin_dan_tidak_disimpan(klien, db, kepala_admin, sesi, akun, peran_tanpa_acuan, r2, rute):
    path, alamat = await _siapkan(db, *rute)
    assert r2.isi(path) == FOTO and not (st.STORAGE_DIR / path).exists()   # isinya memang hanya ada di Cloudflare
    klien.cookies.clear()
    assert (await klien.get(alamat)).status_code == 401
    lain = await sesi(await akun(await peran_tanpa_acuan({"product": ["view"]})))
    assert (await klien.get(alamat, headers=lain)).status_code in (403, 404)
    r = await klien.get(alamat, headers=kepala_admin)
    assert r.status_code == 200 and r.content == FOTO, r.text[:300]
    assert "no-store" in r.headers["cache-control"] and "location" not in r.headers

    def _bersih(jawab):
        for kata in (path, "kn7", "Sari", "Melati", "cloudflarestorage", ISIAN["bucket"], ISIAN["account_id"]):
            assert kata not in jawab.text, (kata, jawab.text)
    r2.mati = True
    awan.lupakan()
    r = await klien.get(alamat, headers=kepala_admin)
    assert r.status_code == 503 and r.json()["detail"] == "Penyimpanan foto sedang tidak bisa dihubungi. Coba lagi sebentar lagi."
    _bersih(r)
    r2.mati = False
    awan._PUTUS.clear()
    awan.lupakan()
    r2.ember["foto-kn"].clear()
    r = await klien.get(alamat, headers=kepala_admin)
    assert r.status_code == 404, r.text
    _bersih(r)


async def test_gagal_simpan_di_server_tidak_menyebut_letak_berkas(monkeypatch):
    from fastapi import HTTPException
    from services.return_attachment_service import simpan_berkas

    async def _penuh(path, *a):
        raise OSError(28, "No space left on device", f"/data/uploads/{path}")
    monkeypatch.setattr(st, "put_object", _penuh)
    with pytest.raises(HTTPException) as e:
        await simpan_berkas(f"kn7/payment_reports/{ORANG}.jpg", FOTO, "image/jpeg")
    assert e.value.status_code == 502 and e.value.detail == "Lampiran belum tersimpan. Coba lagi sebentar lagi."


def test_tidak_ada_tautan_langsung_ke_cloudflare():
    """Tidak ada tautan bertanda tangan, izin umum, atau alamat Cloudflare di luar berkas sambungannya."""
    langsung = re.compile(r"presigned|r2\.dev|\bACL\s*=|GrantRead|cloudflarestorage")
    salah = [p.relative_to(BACKEND).as_posix() for d in ("services", "routers") for p in sorted((BACKEND / d).rglob("*.py"))
             if any(langsung.search(b) for b in p.read_text(encoding="utf-8").splitlines() if "tidak ada presigned URL" not in b)]
    assert salah == ["services/penyimpanan_awan.py"], salah
    kode = (BACKEND / "services/penyimpanan_awan.py").read_text(encoding="utf-8")
    assert not re.search(r"presigned|r2\.dev|\bACL\s*=|GrantRead", kode)
