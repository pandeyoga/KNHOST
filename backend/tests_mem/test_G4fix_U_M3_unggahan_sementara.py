"""Perbaikan tinjauan akhir G4 (kursi uang) M-3 — uji `backend/tests_mem` tidak menulis unggahan ke `backend/uploads`.

Lampiran tagihan biaya dari uji G4-C (tanpa pengalih modul) dulu tertulis ke penyimpanan lokal sungguhan dan ikut
ter-commit (`backend/uploads/vendor_bills/vbill_*/att_*.png`, 9fe465d/9317d64). `boot_app.py` kini mengarahkan
`LOCAL_STORAGE_DIR` ke folder sementara untuk SEMUA modul uji; `.gitignore` mengabaikan `backend/uploads/**`.
"""
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def test_G4fix_M3_penyimpanan_uji_di_luar_repo():
    from services import storage_service
    simpan = Path(storage_service.STORAGE_DIR).resolve()
    assert REPO not in simpan.parents and simpan != REPO, simpan


async def test_G4fix_M3_lampiran_tagihan_biaya_tidak_menyentuh_repo(klien, kepala_admin):
    from services import config_resolver as resolver
    from core_utils import now_iso
    sebelum = {p for p in (REPO / "backend/uploads").rglob("*")}
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id="ent_ksc", reason="uji M-3")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "ATK M3"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-M3-1", "bill_date": now_iso()[:10], "tax_mode": "non_ppn",
        "lines": [{"description": "Kertas", "expense_account_code": "6-4100", "amount": 50000}]})
    assert r.status_code == 200, r.text
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/attachments", headers=kepala_admin,
                         files={"file": ("nota.png", png, "image/png")})
    assert r.status_code == 200, r.text
    assert {p for p in (REPO / "backend/uploads").rglob("*")} == sebelum
