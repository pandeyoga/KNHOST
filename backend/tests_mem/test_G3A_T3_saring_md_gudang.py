"""G3-A T3 (06-D1 untuk meja lain, pola 12-IZ-02) — Meja MD dan Meja Gudang disaring per antrean DI SERVER.

Dulu `GET /api/md/desk` (pintu `design_request.view`) dan `GET /api/warehouse-admin/desk` (pintu `wms.view`) mengirim SEMUA
antrean ke setiap pemegang pintu: Desainer bawaan menerima PR bahan beserta estimasi nilainya, PO bahan, SPK makloon dan
nilai jasanya; Admin Sales/Admin Sample (pemegang `wms.view`) menerima antrean persetujuan opname/transfer. Kini tabel
`desk_queue_access.QUEUE_PERMISSIONS["md"|"warehouse_admin"]` (pasangan pertama = pintu meja yang sudah ada, pasangan
berikut = izin lihat dokumen baris itu; gagal-tertutup).

Kasus:
* setiap `_queue("<id>")` pembangun ada di tabel dan sebaliknya; pintu tabel = pintu router lama;
* Desainer bawaan → Meja MD hanya `desain` & `sample`; MD/Manajer/Admin → semua antrean (himpunan sama dengan sebelum);
  Admin Sales → tanpa `po_bahan` (tidak memegang `purchase_order.view`);
* Petugas gudang bawaan → Meja Gudang tanpa `persetujuan_gudang`; Admin Gudang → semua; Tanpa Acuan {wms.view} → hanya
  `outbound`; tiap antrean membawa `izin`.
"""
from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

pytestmark = pytest.mark.anyio

MD_SEMUA = ["desain", "sample", "od_pemenuhan", "pr", "makloon_jalan", "makloon_faktur", "po_bahan", "acuan"]
GUDANG_SEMUA = ["sj_belum_diangkut", "outbound", "retur_terima_qc",
                "retur_qc2_menunggu_kiriman", "retur_qc2_kembalikan",   # RQC-T10 — antrean retur qc2 (wms.scan)
                "inbound", "qc_pesanan", "spk", "persetujuan_gudang", "logistik"]


def urut_u13(meja, ids):
    """Urutan tampil sejak U13 (pemilik, 28 Des): menahan barang, menahan uang, lainnya — satu tabel (`kelompok_antrean.ANTREAN`).
    Database uji kosong, jadi umurnya sama semua dan urutan tabelnya yang berlaku."""
    from services.kelompok_antrean import ANTREAN
    return sorted(ids, key=list(ANTREAN[meja]).index)


def _queue_ids_in(fn) -> set:
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    return {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_queue"
            and n.args and isinstance(n.args[0], ast.Constant)}


def _ids(d):
    return [q["id"] for q in d["queues"]]


async def test_tabel_lengkap_dan_pintu_sama():
    from services import desk_queue_access as dqa
    from services import work_desk_service as wds
    from services.role_desk_service import return_receipt_qc_queue
    md = _queue_ids_in(wds.md_desk) | _queue_ids_in(getattr(wds, "makloon_queues", wds.md_desk))
    gd = _queue_ids_in(wds.warehouse_admin_desk) | _queue_ids_in(return_receipt_qc_queue)
    assert md == set(dqa.MD), (md ^ set(dqa.MD))
    assert gd == set(dqa.WAREHOUSE_ADMIN), (gd ^ set(dqa.WAREHOUSE_ADMIN))
    assert dqa.pintu("md") == [("design_request", "view")]
    assert dqa.pintu("warehouse_admin") == [("wms", "view")]


@pytest.mark.parametrize("peran,harapan", [
    ("designer", ["desain", "sample"]),
    ("md", MD_SEMUA),
    ("manager", MD_SEMUA),
    ("admin", MD_SEMUA),
    ("sales_admin", [q for q in MD_SEMUA if q != "po_bahan"]),
])
async def test_meja_md_per_peran_bawaan(klien, sesi, akun, peran, harapan):
    r = await klien.get("/api/md/desk", headers=await sesi(await akun(peran)))
    assert r.status_code == 200, r.text
    d = r.json()
    assert [q for q in _ids(d) if q != "makloon_tenggat"] == urut_u13("md", harapan)
    assert all(q.get("izin") for q in d["queues"])


@pytest.mark.parametrize("peran,harapan", [
    ("warehouse", [q for q in GUDANG_SEMUA if q != "persetujuan_gudang"]),
    ("warehouse_admin", GUDANG_SEMUA),
    ("admin", GUDANG_SEMUA),
])
async def test_meja_gudang_per_peran_bawaan(klien, sesi, akun, peran, harapan):
    r = await klien.get("/api/warehouse-admin/desk", headers=await sesi(await akun(peran)))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == urut_u13("warehouse_admin", harapan)


async def test_meja_gudang_tanpa_acuan_wms_view_saja(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"wms": ["view"]}, label="G3A Pemantau Gudang")
    r = await klien.get("/api/warehouse-admin/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == ["outbound"]
    rid2 = await peran_tanpa_acuan({"customer": ["view"]}, label="G3A Bukan Gudang")
    assert (await klien.get("/api/warehouse-admin/desk", headers=await sesi(await akun(rid2)))).status_code == 403
