"""G2-C2 T1 (12-IZ-02) — antrean Meja Keuangan & Meja Admin Sales disaring DI SERVER dari satu tabel antrean → izin.

Dulu kedua meja mengirim SELURUH antrean ke setiap pemegang pintu (`payment_variance.decide` / `order.confirm`); yang
tak berhak hanya disembunyikan layar (nilai retur, saldo buku opname, nominal PD, denda tetap ada di muatan).

Kasus (fixture: peran kustom tanpa acuan dibuat lewat `POST /api/access/roles`; akun disisipkan; sesi disisipkan):
* Tanpa Acuan {payment_variance.decide+view, tax_invoice.create} → hanya `selisih_bayar` + `siap_faktur_pajak`;
  `totals` tanpa `ap_overdue`/`advance_liability` (antrean sumbernya tak terlihat); tiap antrean membawa `izin`.
* Tanpa Acuan {order.confirm, order.view, document.print} → antrean alur pesanan + cetak + jatuh tempo; TANPA retur,
  permintaan internal, pelanggan tanpa sales, pesanan khusus.
* Peran bawaan pemegang pintu lama (finance, manager, admin, sales_admin) → himpunan antrean SAMA dengan sebelum
  (pembangun tanpa saringan).
* Setiap id antrean yang ditulis pembangun meja (`_queue("<id>", …)` di `finance_desk`/`sales_admin_desk`/Meja Saya)
  punya baris tabel (gagal-tertutup tidak boleh diam-diam membuang antrean baru).
"""
from __future__ import annotations

import ast
import inspect
import textwrap

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _ids(desk):
    return [q["id"] for q in desk["queues"]]


def _queue_ids_in(fn) -> set:
    """Argumen pertama setiap panggilan `_queue("<id>", …)` di badan fungsi (dibaca dari sumbernya)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_queue" and node.args \
                and isinstance(node.args[0], ast.Constant):
            out.add(node.args[0].value)
    return out


async def test_setiap_antrean_pembangun_punya_baris_tabel():
    from services import desk_queue_access as dqa
    from services import role_desk_service as rds
    from services import retur_tanpa_harga as rth
    from services import work_desk_service as wds
    # G3-A — antrean opname kas (`opname_kas_queue`) dan makloon (`makloon_queues`) dibangun SATU fungsi bersama dengan
    # Meja Keuangan / Meja MD; sumber `kas` & `makloon` Meja Saya memakainya.
    # G5-D — Meja Keuangan dirakit dari bagian-bagian `_keu_*` yang dibaca bersamaan.
    fin = set().union(*(_queue_ids_in(f) for n, f in vars(wds).items() if n.startswith("_keu_"))) | _queue_ids_in(wds.opname_kas_queue) | _queue_ids_in(rth.antrean)
    sa = _queue_ids_in(wds.sales_admin_desk)
    me = set()
    for fn in (rds._turn_queue, rds.manager_queues, rds.sales_queues, rds.warehouse_queues, rds.return_receipt_qc_queue,
               rds.designer_queues, rds.driver_queues, rds.escalation_queue, rds.tugas_queue, wds.opname_kas_queue, wds.makloon_queues, rth.antrean):   # G4-E: + tugas_queue
        me |= _queue_ids_in(fn)
    assert len(fin) >= 15 and len(sa) >= 14 and len(me) >= 17
    assert fin - set(dqa.FINANCE) == set(), "antrean Meja Keuangan tanpa baris tabel"
    assert sa - set(dqa.SALES_ADMIN) == set(), "antrean Meja Admin Sales tanpa baris tabel"
    assert me - set(dqa.ME) == set(), "antrean Meja Saya tanpa baris tabel"
    # dan sebaliknya: tidak ada baris tabel yatim
    assert set(dqa.FINANCE) - fin == set() and set(dqa.SALES_ADMIN) - sa == set() and set(dqa.ME) - me == set()


async def test_tabel_gagal_tertutup_dan_bentuk_json():
    from services import desk_queue_access as dqa
    assert dqa.boleh_antrean("finance", "tidak_ada", {"*": ["*"]}) is False
    assert dqa.boleh_antrean("me", "giliran_saya", {}) is True
    assert dqa.boleh_antrean("finance", "mutasi_berkode", {"ar_receipt": ["create", "view"]}) is False   # kas juga wajib
    assert dqa.boleh_antrean("finance", "mutasi_berkode", {"ar_receipt": ["create", "view"], "cash": ["create"]}) is True
    # izin baca dialog di tempat ikut wajib (temuan uji sifat G2-C2): kerja tanpa baca = antrean tidak dikirim
    assert dqa.boleh_antrean("finance", "selisih_bayar", {"payment_variance": ["decide"]}) is False
    assert dqa.boleh_antrean("finance", "jatuh_tempo", {"penalty": ["issue"]}) is True
    assert dqa.izin_json("finance", "mutasi_berkode") == [[["ar_receipt", "create"], ["cash", "create"],
                                                           ["ar_receipt", "view"]]]
    assert dqa.izin_json("finance", "jatuh_tempo") == [[["accounting", "view"]], [["penalty", "issue"]]]


async def test_keuangan_hanya_antrean_berizin(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"payment_variance": ["decide", "view"], "tax_invoice": ["create"]})
    r = await klien.get("/api/finance/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text
    d = r.json()
    assert sorted(_ids(d)) == ["selisih_bayar", "siap_faktur_pajak"]
    assert "ap_overdue" not in d["totals"] and "advance_liability" not in d["totals"]
    assert "advance_recognized_legacy" not in d["totals"]
    izin = {q["id"]: q["izin"] for q in d["queues"]}
    assert izin == {"selisih_bayar": [[["payment_variance", "decide"], ["payment_variance", "view"]]],
                    "siap_faktur_pajak": [[["tax_invoice", "create"]]]}
    assert d["totals"]["open_items"] == sum(q["count"] for q in d["queues"])


async def test_admin_sales_hanya_antrean_berizin(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "confirm"], "document": ["print"]})
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text
    ids = set(_ids(r.json()))
    assert {"perlu_verifikasi", "siap_dikonfirmasi", "menunggu_manajer", "siap_cetak_dokumen", "perlu_dipenuhi",
            "jatuh_tempo", "harga_ditolak"} <= ids
    for terlarang in ("retur", "retur_tukar", "permintaan_internal", "pelanggan_tanpa_sales", "od_acc_pelanggan",
                      "od_kunci_harga", "od_siap_kirim"):
        assert terlarang not in ids, terlarang


@pytest.mark.parametrize("peran", ["finance", "manager", "admin"])
async def test_keuangan_peran_bawaan_tidak_berubah(klien, sesi, akun, peran):
    from services import work_desk_service as wds
    u = await akun(peran)
    r = await klien.get("/api/finance/desk", headers=await sesi(u))
    assert r.status_code == 200, r.text
    mentah = await wds.finance_desk(u, {"entity_id": KSC}, [KSC])
    assert _ids(r.json()) == _ids(mentah)
    assert {"ap_overdue", "advance_liability"} <= set(r.json()["totals"])


@pytest.mark.parametrize("peran", ["sales_admin", "finance", "manager", "admin"])
async def test_admin_sales_peran_bawaan_tidak_berubah(klien, sesi, akun, peran):
    from services import work_desk_service as wds
    u = await akun(peran)
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(u))
    assert r.status_code == 200, r.text
    mentah = await wds.sales_admin_desk(u, {"entity_id": KSC}, [KSC])
    # PLB-T6/T8 — `toko_tanpa_belanja` (keputusan manajer) dan `permintaan_pegang` butuh `sales_force.assign`: Admin Sales
    # bawaan tidak memegangnya.
    # PLB-T9 — `verifikasi_toko` butuh `customer.verify`: bawaan Admin, Manajer, Admin Sales (spec §6.7) dan Finance
    # (K-FIN-01) — semua peran di sini memegangnya.
    ids_mentah = [i for i in _ids(mentah) if (peran != "sales_admin" or i not in ("toko_tanpa_belanja", "permintaan_pegang"))]
    # U13 (pemilik, 28 Des) — isinya sama; urutannya menahan barang, menahan uang, lainnya (`kelompok_antrean`).
    from services import kelompok_antrean
    assert sorted(_ids(r.json())) == sorted(ids_mentah)
    assert _ids(r.json()) == [i for i in _ids(await kelompok_antrean.susun("sales_admin", mentah)) if i in ids_mentah]


async def test_admin_sample_kehilangan_antrean_domain_yang_tak_dipegang(klien, sesi, akun):
    """Bukti perbedaan yang disengaja: `sample_admin` (order.confirm tanpa izin retur/permintaan internal/kunci harga OD)
    dulu menerima antrean itu; kini tidak."""
    r = await klien.get("/api/sales-admin/desk", headers=await sesi(await akun("sample_admin")))
    assert r.status_code == 200, r.text
    ids = set(_ids(r.json()))
    assert "perlu_verifikasi" in ids
    assert not ({"retur", "retur_tukar", "permintaan_internal", "od_kunci_harga"} & ids)


async def test_meja_saya_memakai_tabel_bersama():
    from services import desk_queue_access as dqa
    from services import role_desk_service as rds
    assert rds._queue_allowed({"id": "giliran_saya"}, {}) is True
    assert rds._queue_allowed({"id": "po_acc"}, {"purchase_order": ["view"]}) is True
    assert rds._queue_allowed({"id": "po_acc"}, {"order": ["view"]}) is False
    assert rds._queue_allowed({"id": "antrean_baru"}, {"*": ["*"]}) is False   # gagal-tertutup
    assert dqa.QUEUE_PERMISSIONS["me"] is dqa.ME
