"""G3 tinjauan akhir C-1 — mesin dokumen lama (`routers/documents.py` → `inventory_service.render_order_html`) tidak lagi
mencetak harga utuh untuk peran yang kelompok nominalnya tersembunyi.

Bukti tinjauan (probe `test_probe_cetak_lama.py`): "Admin Sales tanpa harga" membuka `/documents/preview/{id}?
document_type=invoice` → HTML berisi "7.773.119"; `generate` dan `/documents/{id}/print` sama. Tiga rute itu ditutup PP-02 (tidak ada
tombolnya; 410 menunjuk Pusat Dokumen). Yang tersisa dari mesin lama hanya pratinjau templat, dan ia menyamarkan nominal ("Rp ••••", kolom & baris tetap — M37 a) bila kelompok jenis cetak padanannya (`nominal_registry.
CETAK_LAMA` → `CETAK`) tersembunyi; peran Admin Sales bawaan tetap melihat angka utuh.

Hitungan tangan: 63 yard × Rp111.043 = Rp6.995.709 → dibulatkan di data uji menjadi subtotal Rp7.002.809 (angka acak supaya
tidak bertabrakan dengan angka lain); PPN 11 % = Rp770.310; total Rp7.773.119.
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
ANGKA = ("7.773.119", "7.002.809", "111.043", "770.310", "7773119", "111043")
RP_ANGKA = re.compile(r"Rp\s?-?\d")


async def _so(db) -> dict:
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    so = {"id": f"so_fxc1_{uuid.uuid4().hex[:6]}", "number": f"SO-FXC1-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": cust.get("id", "cus_fxc1"), "customer_name": cust.get("name") or "Toko C1",
          "status": "confirmed", "order_type": "regular", "payment_status": "partial", "grand_total": 7773119.0,
          "total_amount": 7002809.0, "dpp": 7002809.0, "ppn_rate": 11, "ppn_amount": 770310.0, "paid_total": 0.0,
          "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "items": [{"product_id": "p_fxc1", "product_name": "Kain C1", "sku": "C1-1", "quantity": 63, "unit": "yard",
                     "price": 111043.0, "line_total": 7002809.0, "subtotal": 7002809.0}]}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _admin_sales_tanpa_harga(klien, kepala_admin, akun, sesi, label: str, tambah: dict | None = None):
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji C-1"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    for res, acts in (tambah or {}).items():
        perms[res] = sorted(set(perms.get(res, [])) | set(acts))
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


def _tersamar(txt: str) -> None:
    assert not [a for a in ANGKA if a in txt], [a for a in ANGKA if a in txt]
    assert not RP_ANGKA.search(txt), RP_ANGKA.search(txt).group(0)
    assert "Rp ••••" in txt


async def _pratinjau_templat(klien, db, h, so, jenis: str):
    tid = f"tmpl_fxc1_{uuid.uuid4().hex[:6]}"
    await db.document_templates.insert_one({"id": tid, "document_type": jenis, "name": f"Templat C1 {jenis}", "status": "active", "entity_id": "all"})
    return await klien.post(f"/api/document-templates/{tid}/preview", headers=h, json={"source_id": so["id"]})


async def test_G3C_FX_C1_U1_pratinjau_tersamar_semua_jenis(klien, db, kepala_admin, akun, sesi):
    so = await _so(db)
    h = await _admin_sales_tanpa_harga(klien, kepala_admin, akun, sesi, "AS tanpa harga C1 U1", tambah={"template": ["view"]})
    for dt in ("invoice", "quotation", "sales_order", "faktur", "receipt", "surat_barang_keluar", "bebas_apa_saja"):
        r = await _pratinjau_templat(klien, db, h, so, dt)
        assert r.status_code == 200, (dt, r.status_code, r.text[:200])
        _tersamar(r.text)
        assert "63" in r.text and "yard" in r.text and "Kain C1" in r.text, dt   # kolom & qty tetap
        assert r.headers.get("x-kn-nominal-hidden") == "harga_jual", dt


async def test_G3C_FX_C1_U2_cetak_lama_ditutup(klien, db, kepala_admin):
    so = await _so(db)
    n = await db.generated_documents.count_documents({})
    for metode, jalur in (("POST", "/api/documents/generate"), ("GET", "/api/documents/doc_apa_saja/print"), ("GET", f"/api/documents/preview/{so['id']}")):
        r = await klien.request(metode, jalur, headers=kepala_admin, params={"document_type": "invoice"},
                                **({"json": {"document_type": "invoice", "source_id": so["id"]}} if metode == "POST" else {}))
        assert r.status_code == 410 and "Pusat Dokumen" in r.json()["detail"], (jalur, r.text)
    assert await db.generated_documents.count_documents({}) == n


async def test_G3C_FX_C1_U3_pratinjau_templat_tersamar(klien, db, kepala_admin, akun, sesi):
    so = await _so(db)
    tid = f"tmpl_fxc1_{uuid.uuid4().hex[:6]}"
    await db.document_templates.insert_one({"id": tid, "document_type": "invoice", "name": "Templat C1",
                                            "status": "active", "entity_id": "all"})
    h = await _admin_sales_tanpa_harga(klien, kepala_admin, akun, sesi, "AS tanpa harga C1 U3",
                                       tambah={"template": ["view"]})
    r = await klien.post(f"/api/document-templates/{tid}/preview", headers=h, json={"source_id": so["id"]})
    assert r.status_code == 200, r.text
    _tersamar(r.text)


async def test_G3C_FX_C1_U4_yang_boleh_melihat_harga_utuh(klien, db, kepala_admin):
    so = await _so(db)
    r = await _pratinjau_templat(klien, db, kepala_admin, so, "invoice")
    assert r.status_code == 200 and "7.773.119" in r.text and "111.043" in r.text
    assert "x-kn-nominal-hidden" not in r.headers


def test_G3C_FX_C1_U5_jenis_lama_terklasifikasi():
    """Padanan jenis lama → jenis cetak registri wajib ada di `CETAK`; jenis lain gagal-tertutup ke pesanan penjualan."""
    import nominal_registry as nr
    from services import nominal
    assert set(nr.CETAK_LAMA.values()) <= set(nr.CETAK)
    assert nr.CETAK[nr.CETAK_LAMA_BAWAAN] == ("harga_jual",)
    assert nominal.jenis_cetak_lama("apa_saja") == nr.CETAK_LAMA_BAWAAN
    assert nominal.jenis_cetak_lama("faktur") == "tax_invoice"


def test_G3C_FX_C1_U6_setiap_mesin_cetak_lain_terklasifikasi_nominal():
    """`OTHER_ENGINES` (inventaris G3-D): setiap mesin cetak di luar Desainer PDF menyatakan kelompok nominalnya dan
    penjaganya; kelompok AKTIF wajib "tersamar" dan berkasnya memanggil redaktor nominal (bukan janji di komentar)."""
    from pathlib import Path

    import nominal_registry as nr
    from services import doc_print_inventory as inv
    akar = Path(__file__).resolve().parents[2]
    assert inv.pelanggaran() == []
    for m in inv.OTHER_ENGINES:
        assert "nominal" in m and "penjaga" in m, m["nama"]
        kel = tuple(m["nominal"] or ())
        assert set(kel) <= set(nr.KELOMPOK), m["nama"]
        if set(kel) & set(nr.AKTIF):
            assert m["penjaga"] == "tersamar", m["nama"]
            src = (akar / m["berkas"]).read_text(encoding="utf-8")
            assert "from services import nominal" in src or "import nominal_registry" in src, m["nama"]


def test_G3C_FX_C1_U7_mesin_lain_tanpa_klasifikasi_memerahkan(monkeypatch):
    from services import doc_print_inventory as inv
    monkeypatch.setattr(inv, "OTHER_ENGINES", [*inv.OTHER_ENGINES, {
        "nama": "Cetakan liar", "berkas": "backend/x.py", "mesin": "html-sendiri", "catatan": "uji"}])
    assert any("Cetakan liar" in p for p in inv.pelanggaran())
