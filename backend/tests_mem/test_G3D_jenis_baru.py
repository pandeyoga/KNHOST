"""G3-D T3/T4 — jenis dokumen baru terdaftar di registri cetak (Desainer PDF): nota kredit/debit, nota denda, jurnal,
Pindah Dana, rencana pembayaran.

Persiapan: dokumen disisipkan langsung (FIXTURE); cetak/pratinjau/daftar lewat API (ALUR). Yang diuji: dokumen tercetak memuat
nomor, pihak, rincian, total; izin lihat modul + `document.print`; pagar PT; jenis muncul di editor dan `/pdf/doc-types`; Jejak
Dokumen menawarkan cetaknya.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
T0 = "2026-11-20T00:00:00+00:00"
BARU = ("credit_note", "penalty")   # T4 menambah jurnal, Pindah Dana, rencana pembayaran


async def _html(klien, h, jenis, sid):
    return await klien.get(f"/api/pdf/render/{jenis}/{sid}", headers=h, params={"format": "html"})


@pytest.fixture(scope="module")
async def data_baru(db):
    await db.credit_notes.insert_many([
        {"id": "cn_g3d_1", "entity_id": KSC, "number": "KSC/CN-G3D-00001", "kind": "credit_note", "source": "sales_return",
         "order_id": "so_g3d", "order_number": "SO-G3D-1", "customer_name": "Toko Maju G3D", "status": "issued",
         "lines": [{"product_name": "Katun Combed 30s", "quantity": 12.5, "unit": "yard", "unit_price": 20000.0,
                    "line_total": 250000.0, "reason": "Cacat tenun"}],
         "net_amount": 250000.0, "ppn_amount": 27500.0, "gross_amount": 277500.0, "reason_label": "Retur barang cacat",
         "created_by": "Admin Uji", "created_at": T0},
        {"id": "dn_g3d_1", "entity_id": KSC, "number": "KSC/DN-G3D-00001", "kind": "debit_note", "source": "amendment",
         "order_id": "so_g3d", "order_number": "SO-G3D-1", "customer_name": "Toko Maju G3D", "status": "issued",
         "lines": [{"product_name": "Katun Combed 30s", "label": "Harga naik", "field": "price"}],
         "net_amount": 100000.0, "ppn_amount": 11000.0, "gross_amount": 111000.0, "due_date": "2026-12-20",
         "created_by": "Admin Uji", "created_at": T0},
        {"id": "cn_g3d_kanda", "entity_id": KANDA, "number": "KANDA/CN-G3D-00001", "kind": "credit_note",
         "source": "sales_return", "order_id": "so_g3d_k", "order_number": "SO-G3D-K", "customer_name": "Toko Kanda",
         "status": "issued", "lines": [], "net_amount": 1.0, "ppn_amount": 0.0, "gross_amount": 1.0, "created_at": T0},
    ])
    await db.penalties.insert_one({
        "id": "pnl_g3d_1", "entity_id": KSC, "number": "KSC/DN-DENDA-G3D-00001", "doc_type": "sales_order", "doc_id": "so_g3d",
        "doc_number": "SO-G3D-1", "customer_name": "Toko Maju G3D", "line_label": "Cicilan 1", "due_date": "2026-11-01",
        "base_amount": 1000000.0, "base": "installment", "amount": 25000.0, "days_late": 20, "billable_days": 13,
        "rate_pct_per_month": 2.0, "grace_days": 7, "cap_pct": 10.0, "status": "issued", "status_label": "Terbit",
        "explain": ["Terlambat 20 hari, tenggang 7 hari.", "13 hari x 2%/bulan x Rp 1.000.000 = Rp 8.666"],
        "created_by": "Admin Uji", "created_at": T0})
    return True


# ── T3 — nota kredit/debit & nota denda ────────────────────────────────────────────────────────────────────────────
async def test_jenis_baru_ada_di_registri_editor_dan_daftar_jenis(klien, kepala_admin, data_baru):
    from services.pdf_resolvers import DOC_REGISTRY as R
    for j in ("credit_note", "penalty"):
        assert j in R and R[j]["resolver"] and R[j]["module"] and R[j]["collection"]
    tpl = {t["doc_type"] for t in (await klien.get("/api/pdf/templates", headers=kepala_admin)).json()["data"]}
    jenis = {t["doc_type"] for t in (await klien.get("/api/pdf/doc-types", headers=kepala_admin)).json()}
    assert {"credit_note", "penalty"} <= tpl and {"credit_note", "penalty"} <= jenis
    # editor: token jenis nota denda tersedia dan boleh disimpan
    d = (await klien.get("/api/pdf/templates/penalty", headers=kepala_admin)).json()
    assert "no_pesanan" in {p["token"] for p in d["placeholders"]}


async def test_nota_kredit_tercetak_lengkap(klien, kepala_admin, data_baru):
    r = await _html(klien, kepala_admin, "credit_note", "cn_g3d_1")
    assert r.status_code == 200, r.text
    h = r.text
    for isi in ("Nota Kredit", "KSC/CN-G3D-00001", "Toko Maju G3D", "SO-G3D-1", "Katun Combed 30s", "Cacat tenun", "277.500"):
        assert isi in h, isi
    assert "Nota Debit" not in h


async def test_nota_debit_judul_dan_rincian(klien, kepala_admin, data_baru):
    r = await _html(klien, kepala_admin, "credit_note", "dn_g3d_1")
    assert r.status_code == 200, r.text
    assert "Nota Debit" in r.text and "KSC/DN-G3D-00001" in r.text and "Harga naik" in r.text and "111.000" in r.text
    assert "20 Des 2026" in r.text   # jatuh tempo


async def test_nota_denda_tercetak_dengan_penjelasan(klien, kepala_admin, data_baru):
    r = await _html(klien, kepala_admin, "penalty", "pnl_g3d_1")
    assert r.status_code == 200, r.text
    h = r.text
    for isi in ("Nota Denda", "KSC/DN-DENDA-G3D-00001", "Toko Maju G3D", "SO-G3D-1", "Cicilan 1", "20 hari", "25.000",
                "tenggang 7 hari"):
        assert isi in h, isi


async def test_nota_lintas_pt_ditolak_404(klien, sesi, akun, peran_tanpa_acuan, data_baru):
    h = await sesi(await akun(await peran_tanpa_acuan({"document": ["view", "print"], "sales_return": ["view"]}),
                              entitas=(KSC,)))
    assert (await _html(klien, h, "credit_note", "cn_g3d_1")).status_code == 200   # PT sendiri boleh
    assert (await _html(klien, h, "credit_note", "cn_g3d_kanda")).status_code == 404


async def test_izin_modul_dan_cetak_dipakai(klien, sesi, akun, peran_tanpa_acuan, data_baru):
    cetak_tanpa_modul = await sesi(await akun(await peran_tanpa_acuan({"document": ["view", "print"]})))
    assert (await _html(klien, cetak_tanpa_modul, "penalty", "pnl_g3d_1")).status_code == 403
    assert (await _html(klien, cetak_tanpa_modul, "credit_note", "cn_g3d_1")).status_code == 403
    lengkap = await sesi(await akun(await peran_tanpa_acuan({"document": ["view", "print"], "penalty": ["view"],
                                                             "sales_return": ["view"]})))
    assert (await _html(klien, lengkap, "penalty", "pnl_g3d_1")).status_code == 200
    assert (await _html(klien, lengkap, "credit_note", "cn_g3d_1")).status_code == 200
    modul_tanpa_cetak = await sesi(await akun(await peran_tanpa_acuan({"document": ["view"], "penalty": ["view"]})))
    assert (await _html(klien, modul_tanpa_cetak, "penalty", "pnl_g3d_1")).status_code == 403
    jenis = {t["doc_type"]: t for t in (await klien.get("/api/pdf/doc-types", headers=cetak_tanpa_modul)).json()}
    assert "penalty" not in jenis and "credit_note" not in jenis


async def test_kartu_jejak_menawarkan_cetak_jenis_baru():
    from services import doc_refs_service as refs
    for j in BARU:
        assert refs.pdf_type_of(j) == j, j


async def test_esign_nota_ke_pelanggan(klien, kepala_admin, data_baru):
    from services.pdf_resolvers import DOC_REGISTRY as R
    assert R["credit_note"]["esignable"] and R["penalty"]["esignable"]
