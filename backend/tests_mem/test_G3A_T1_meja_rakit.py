"""G3-A T1 (06-D1, langkah 3e) — Meja Saya dirakit dari izin KERJA; kategori kerja hanya memilih TATA LETAK bawaan.

Dulu `GET /api/desks/me` menjawab 404 "Peran Anda belum punya meja kerja" untuk setiap peran tanpa kategori kerja, walau
peran itu memegang izin pekerjaan antrean Meja Saya (peran kustom tanpa acuan "Penyetuju PO", "Desainer Lepas", …). Jenis
meja ditetapkan kode dari kategori (`DESK_BY_CATEGORY`) dan nama peran Admin (`role == "admin"`).

Kini (fixture peran kustom lewat `POST /api/access/roles`; akun & sesi disisipkan):
* U1 Tanpa Acuan {purchase_order.view, .approve} → 200; antrean = Giliran saya + `po_acc` saja.
* U2 Tanpa Acuan {design_request.view, .deliver} → Giliran saya + `desain_saya` + `desain_bebas`.
* U3 Tanpa Acuan {order.view, .create} → empat antrean "pesanan saya"; baris hanya pesanan miliknya (dua pesanan
  menunggu ACC, satu buatan akun uji, satu buatan akun lain → `so_menunggu` memuat satu).
* U4 tujuh peran bawaan berkategori → daftar & urutan antrean SAMA dengan kode lama (tabel harapan dibaca dari pembangun
  lama: Admin = pengawas + gudang; Manajer/Finance = pengawas; Petugas gudang tanpa `wms.approve` = tanpa eskalasi; …).
* U5 peran bawaan TANPA kategori yang memegang izin kerja antrean (Admin Sales, Admin Gudang) → 200 dirakit; {customer.view}
  (tanpa izin kerja apa pun) → 404 kalimat lama.
* U6 menu `my-desk` peran kustom (`GET /api/roles` → `nav`) dan pilihan halaman awal "Meja Saya" mengikuti predikat yang
  sama (`desk_queue_access.boleh_rakit`): pemegang izin kerja → ada/boleh; {customer.view} → tidak.
* U7 tabel: setiap antrean Meja Saya (kecuali Giliran saya) punya izin kerja, dan setiap alternatif izin kerja memuat izin
  lihat antrean itu (izin kerja ⇒ antrean lolos saringan lihat).
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SKRG = "2026-11-29T00:00:00+00:00"
PESAN_404 = "Peran Anda belum punya meja kerja. Buka menu yang tersedia di samping."

#: Daftar antrean `GET /desks/me` kode LAMA per peran bawaan berkategori (dibaca dari `role_desk` sebelum unit ini):
#: [0] Giliran saya; eskalasi tepat sesudahnya untuk meja manajer/gudang/admin bila `wms.approve` dipegang; lalu antrean
#: khas meja menurut urutan pembangun.
HARAPAN_BAWAAN = {
    "admin": ["giliran_saya", "tugas_saya", "eskalasi_keputusan", "so_acc", "po_acc", "retur_acc", "retur_harga", "harga_khusus",
              "tugas_wms", "po_terima", "sampel_potong", "retur_terima_qc"],
    "manager": ["giliran_saya", "tugas_saya", "eskalasi_keputusan", "so_acc", "po_acc", "retur_acc", "retur_harga", "harga_khusus"],
    "finance": ["giliran_saya", "tugas_saya", "eskalasi_keputusan", "so_acc", "po_acc", "retur_acc", "retur_harga", "harga_khusus"],
    "sales": ["giliran_saya", "tugas_saya", "so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya",
              "retur_belum_kembali"],   # G6-C: barang retur yang disetujui tetapi belum tiba di gudang
    "warehouse": ["giliran_saya", "tugas_saya", "tugas_wms", "po_terima", "sampel_potong", "retur_terima_qc"],
    "designer": ["giliran_saya", "tugas_saya", "desain_saya", "desain_bebas"],
    "driver": ["giliran_saya", "tugas_saya", "kiriman"],
}


def _ids(d):
    return [q["id"] for q in d["queues"]]


async def _meja(klien, sesi, u):
    return await klien.get("/api/desks/me", headers=await sesi(u))


async def test_U1_penyetuju_po_tanpa_acuan_mendapat_meja_berisi_po(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"purchase_order": ["view", "approve"]}, label="G3A Penyetuju PO")
    r = await _meja(klien, sesi, await akun(rid))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == ["giliran_saya", "po_acc"]
    assert r.json()["title"] == "Kotak Kerja"


async def test_U2_desainer_lepas_tanpa_acuan(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"design_request": ["view", "deliver"]}, label="G3A Desainer Lepas")
    r = await _meja(klien, sesi, await akun(rid))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == ["giliran_saya", "desain_saya", "desain_bebas"]


async def test_U3_pesanan_saya_hanya_milik_sendiri(klien, db, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "create"]}, label="G3A Penjual Lepas")
    saya, lain = await akun(rid), await akun("sales")
    nomor = {}
    for pemilik in (saya, lain):
        oid = f"so_g3a_{uuid.uuid4().hex[:6]}"
        nomor[pemilik["id"]] = f"SO-G3A-{oid[-4:]}"
        await db.sales_orders.insert_one({
            "id": oid, "number": nomor[pemilik["id"]], "entity_id": KSC, "customer_id": f"c_{oid}",
            "customer_name": "Toko G3A", "order_type": "regular", "status": "waiting_approval", "grand_total": 500_000,
            "sales_id": pemilik["id"], "created_by": pemilik["id"], "created_at": SKRG, "updated_at": SKRG})
    r = await _meja(klien, sesi, saya)
    assert r.status_code == 200, r.text
    d = r.json()
    assert _ids(d) == ["giliran_saya", "so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya"]
    menunggu = next(q for q in d["queues"] if q["id"] == "so_menunggu")
    assert [x["number"] for x in menunggu["rows"] if x["number"] in nomor.values()] == [nomor[saya["id"]]]


@pytest.mark.parametrize("peran", sorted(HARAPAN_BAWAAN))
async def test_U4_peran_bawaan_berkategori_meja_sama(klien, sesi, akun, peran):
    r = await _meja(klien, sesi, await akun(peran))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == HARAPAN_BAWAAN[peran]


async def test_U5_peran_tanpa_kategori_dirakit_atau_404(klien, sesi, akun, peran_tanpa_acuan):
    # Admin Sales bawaan (tanpa kategori): `order.create` (pesanan saya) + `logistics.update` (kiriman).
    r = await _meja(klien, sesi, await akun("sales_admin"))
    assert r.status_code == 200, r.text
    assert _ids(r.json()) == ["giliran_saya", "tugas_saya", "so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya",
                              "retur_belum_kembali", "kiriman"]
    # Admin Gudang bawaan (tanpa kategori): eskalasi (`wms.approve`), antrean gudang, kiriman.
    r = await _meja(klien, sesi, await akun("warehouse_admin"))
    assert r.status_code == 200, r.text
    assert _ids(r.json())[:8] == ["giliran_saya", "tugas_saya", "eskalasi_keputusan", "tugas_wms", "po_terima", "sampel_potong",
                                  "retur_terima_qc", "kiriman"]
    rid = await peran_tanpa_acuan({"customer": ["view"]}, label="G3A Tanpa Izin Kerja")
    r = await _meja(klien, sesi, await akun(rid))
    assert r.status_code == 404, r.text
    assert r.json()["detail"] == PESAN_404


async def test_U6_menu_dan_halaman_awal_dari_predikat_yang_sama(klien, kepala_admin, peran_tanpa_acuan):
    import role_registry as reg
    from services import desk_queue_access as dqa
    kerja = await peran_tanpa_acuan({"purchase_order": ["view", "approve"]}, label="G3A Menu PO")
    tanpa = await peran_tanpa_acuan({"customer": ["view"]}, label="G3A Menu Tanpa")
    menu = {x["id"]: x for x in (await klien.get("/api/roles", headers=kepala_admin)).json()["roles"]}
    assert "my-desk" in menu[kerja]["nav"]["add"], menu[kerja]["nav"]
    assert "my-desk" in menu[tanpa]["nav"]["remove"], menu[tanpa]["nav"]
    roles = {x["id"]: x for x in (await klien.get("/api/access/roles", headers=kepala_admin)).json()["roles"]}
    pilih = {c["view"]: c for c in roles[kerja]["home_choices"]}["my-desk"]
    assert pilih["allowed"] is True and pilih["or_category"] is True
    assert [["purchase_order", "approve"], ["purchase_order", "view"]] in pilih["requires_alt"]
    assert {c["view"]: c for c in roles[tanpa]["home_choices"]}["my-desk"]["allowed"] is False
    # satu predikat: router, menu, halaman awal
    assert dqa.boleh_rakit({"purchase_order": ["view", "approve"]}) is True
    assert dqa.boleh_rakit({"purchase_order": ["approve"]}) is False   # izin kerja tanpa izin lihatnya
    assert dqa.boleh_rakit({"customer": ["view"]}) is False
    assert reg.home_allowed("my-desk", {"design_request": ["view", "deliver"]}, "") is True
    assert reg.home_allowed("my-desk", {"customer": ["view"]}, "gudang") is True     # kategori = tata letak bawaan
    assert reg.home_allowed("my-desk", {"customer": ["view"]}, "") is False


async def test_U7_tabel_izin_kerja_memuat_izin_lihat():
    from services import desk_queue_access as dqa
    assert set(dqa.KERJA_ME) == set(dqa.ME) - {"giliran_saya", "tugas_saya"}   # G4-E: tugas_saya bukan izin KERJA
    for qid, alternatif in dqa.KERJA_ME.items():
        assert alternatif, qid
        for alt in alternatif:
            perms = {}
            for r, a in alt:
                perms.setdefault(r, []).append(a)
            assert dqa.boleh_antrean("me", qid, perms), (qid, alt)   # izin kerja ⇒ lolos saringan lihat
    assert dqa.pegang_kerja("po_acc", {"purchase_order": ["approve", "view"]})
    assert not dqa.pegang_kerja("po_acc", {"purchase_order": ["view"]})
    assert not dqa.pegang_kerja("giliran_saya", {"*": ["*"]})
