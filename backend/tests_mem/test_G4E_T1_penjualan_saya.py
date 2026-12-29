"""G4-E T1 (N2-b) — layar "Penjualan Saya": pesanan milik pelaku menurut status kerja, retur saya, ringkasan.

Aturan yang dikunci:
* SATU definisi "milik saya" = `sales_ownership.owner_clause`: pesanan buatan sendiri, `sales_id`, dan co-sales (`sales_team`)
  ikut; pelanggan yang dipindah ke PIC baru TIDAK membawa pesanan lama ke PIC baru (M2);
* peran bercakupan data "semua" (Admin) hanya melihat miliknya di layar "Saya";
* kelompok status kerja dipilah SERVER (Keep, Menunggu ACC, Menunggu bayar, Tahan kredit, Pending stok, Dikirim sebagian,
  Selesai, Ditolak); angka kartu (`ringkasan`) = isi daftar (`pesanan`);
* `sort` dibaca dari daftar putih; kolom uang tidak bisa dipakai urut bila harga jual tersamar;
* pintu `order.view`; retur butuh `sales_return.view`.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SKRG = "2026-11-28T00:00:00+00:00"


def _so(**kw) -> dict:
    d = {"id": f"so_g4e_{uuid.uuid4().hex[:7]}", "number": f"SO-G4E-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
         "customer_id": "cus_g4e", "customer_name": "Toko G4E", "order_type": "regular", "status": "waiting_approval",
         "grand_total": 1000.0, "created_at": SKRG, "updated_at": SKRG}
    d.update(kw)
    return d


async def _ambil(klien, sesi, u, jalur, **params):
    r = await klien.get(f"/api/penjualan-saya/{jalur}", headers=await sesi(u), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _ids(j):
    return {x["id"] for x in j["items"]}


@pytest.fixture(scope="module")
async def data(db, akun):
    ani, budi, cici = await akun("sales"), await akun("sales"), await akun("sales")
    d = {"ani": ani, "budi": budi, "cici": cici}
    a = {"sales_id": ani["id"], "created_by": ani["id"]}
    v = {"verification": {"status": "verified"}}
    dok = {
        "keep": _so(**a, status="reserved", sub_status=["menunggu_validasi"]),
        "diverifikasi": _so(**a, status="approved", sub_status=["siap_confirm"], **v),
        "bayar": _so(**a, status="approved", pay_hold=True, sub_status=["menunggu_bayar"], **v),
        "kredit": _so(**a, status="approved", credit_hold=True, sub_status=["tahan_kredit"], **v),
        "stok": _so(**a, status="waiting_stock", sub_status=["menunggu_stok"], has_backorder=True),
        "sebagian": _so(**a, status="partially_shipped", **v),
        "selesai": _so(**a, status="delivered", **v),
        "batal": _so(**a, status="cancelled"),
        "bersama": _so(**a, status="waiting_approval", sub_status=["menunggu_approval_nilai"], grand_total=9000.0,
                       sales_team=[{"sales_id": budi["id"], "sales_name": "Budi", "share_pct": 30}]),
        "milik_cici": _so(sales_id=cici["id"], created_by=cici["id"], status="reserved"),
        "sampel": _so(**a, order_type="sample", status="reserved"),
    }
    for o in dok.values():
        await db.sales_orders.insert_one(dict(o))
    d["so"] = dok
    # pelanggan dipindah ke Cici SESUDAH pesanan dibuat (M2)
    await db.customers.insert_one({"id": "cus_g4e", "name": "Toko G4E", "entity_id": KSC, "assigned_sales_id": cici["id"]})
    return d


async def test_milik_saya_termasuk_co_sales_dan_bukan_pic_baru(klien, sesi, data):
    ani = _ids(await _ambil(klien, sesi, data["ani"], "pesanan"))
    budi = _ids(await _ambil(klien, sesi, data["budi"], "pesanan"))
    cici = _ids(await _ambil(klien, sesi, data["cici"], "pesanan"))
    so = data["so"]
    assert so["bersama"]["id"] in ani and so["bersama"]["id"] in budi
    assert so["bersama"]["id"] not in cici and cici == {so["milik_cici"]["id"]}
    assert so["sampel"]["id"] not in ani          # pesanan sample punya daftarnya sendiri
    assert so["milik_cici"]["id"] not in ani | budi


async def test_admin_hanya_miliknya(klien, db, kepala_admin, data):
    await db.sales_orders.insert_one(_so(id="so_g4e_adm", sales_id="orang_lain", created_by="orang_lain"))
    r = await klien.get("/api/penjualan-saya/pesanan", headers=kepala_admin)
    assert r.status_code == 200 and "so_g4e_adm" not in _ids(r.json())
    assert not (_ids(r.json()) & {o["id"] for o in data["so"].values()})


async def test_kelompok_keep(klien, sesi, data):
    """G5-C (keputusan pemilik Des 2026): Keep = barangnya ada dan ditahan; yang menunggu barang = Pending."""
    so = data["so"]
    ids = _ids(await _ambil(klien, sesi, data["ani"], "pesanan", kelompok="keep"))
    assert so["keep"]["id"] in ids and so["bersama"]["id"] in ids and so["diverifikasi"]["id"] in ids
    assert so["stok"]["id"] not in ids and so["selesai"]["id"] not in ids and so["batal"]["id"] not in ids


async def test_kelompok_belum_diverifikasi(klien, sesi, data):
    """Arti lama "Keep" (O1-1) kini kelompok sendiri: pesanan yang belum diperiksa Admin Sales."""
    so = data["so"]
    ids = _ids(await _ambil(klien, sesi, data["ani"], "pesanan", kelompok="belum_verifikasi"))
    assert so["keep"]["id"] in ids and so["bersama"]["id"] in ids and so["stok"]["id"] in ids
    assert so["diverifikasi"]["id"] not in ids and so["selesai"]["id"] not in ids and so["batal"]["id"] not in ids


async def test_kelompok_lain(klien, sesi, data):
    so = data["so"]

    async def ids(k):
        return _ids(await _ambil(klien, sesi, data["ani"], "pesanan", kelompok=k))
    assert await ids("menunggu_bayar") == {so["bayar"]["id"]}
    assert await ids("tahan_kredit") == {so["kredit"]["id"]}
    assert await ids("pending_stok") == {so["stok"]["id"]}
    assert await ids("kirim_sebagian") == {so["sebagian"]["id"]}
    assert await ids("selesai") == {so["selesai"]["id"]}
    assert await ids("ditolak") == {so["batal"]["id"]}
    acc = await ids("menunggu_acc")
    assert so["bersama"]["id"] in acc and so["keep"]["id"] in acc


async def test_ringkasan_sama_dengan_daftar(klien, sesi, data):
    r = await _ambil(klien, sesi, data["ani"], "ringkasan")
    for k, v in r["kelompok"].items():
        j = await _ambil(klien, sesi, data["ani"], "pesanan", kelompok=k)
        assert v["count"] == j["total"], (k, v, j["total"])
    assert r["kelompok"]["semua"]["count"] >= 9 and r["urutan"][0] == "semua"


async def test_sort_dibaca_dan_daftar_putih(klien, sesi, data):
    j = await _ambil(klien, sesi, data["ani"], "pesanan", sort="-grand_total")
    totals = [x["grand_total"] for x in j["items"]]
    assert totals == sorted(totals, reverse=True) and j["sort"] == "-grand_total"
    j = await _ambil(klien, sesi, data["ani"], "pesanan", sort="password_hash")
    assert j["sort"] == "-created_at"


async def test_cari_dan_halaman(klien, sesi, data):
    j = await _ambil(klien, sesi, data["ani"], "pesanan", page=1, page_size=2)
    assert len(j["items"]) == 2 and j["has_more"] is True
    j = await _ambil(klien, sesi, data["ani"], "pesanan", q=data["so"]["keep"]["number"])
    assert _ids(j) == {data["so"]["keep"]["id"]}


async def test_kelompok_tak_dikenal_422(klien, sesi, data):
    r = await klien.get("/api/penjualan-saya/pesanan", headers=await sesi(data["ani"]), params={"kelompok": "x"})
    assert r.status_code == 422


async def test_tanpa_izin_403(klien, sesi, akun):
    r = await klien.get("/api/penjualan-saya/pesanan", headers=await sesi(await akun("driver")))
    assert r.status_code == 403


async def test_retur_saya(klien, db, sesi, data):
    so = data["so"]
    for rid, order in (("ret_g4e_a", so["keep"]), ("ret_g4e_b", so["bersama"]), ("ret_g4e_c", so["milik_cici"])):
        await db.sales_returns.insert_one({"id": rid, "number": rid.upper(), "order_id": order["id"], "order_number": order["number"],
                                           "customer_name": "Toko G4E", "status": "draft", "entity_id": KSC,
                                           "created_at": SKRG, "updated_at": SKRG})
    assert _ids(await _ambil(klien, sesi, data["ani"], "retur")) == {"ret_g4e_a", "ret_g4e_b"}
    assert _ids(await _ambil(klien, sesi, data["budi"], "retur")) == {"ret_g4e_b"}
    assert (await _ambil(klien, sesi, data["ani"], "ringkasan"))["retur"]["count"] == 2


async def test_retur_butuh_izin_lihat_retur(klien, sesi, akun, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view"]}, label="Hanya pesanan G4E")
    u = await akun(rid)
    assert (await klien.get("/api/penjualan-saya/pesanan", headers=await sesi(u))).status_code == 200
    assert (await klien.get("/api/penjualan-saya/retur", headers=await sesi(u))).status_code == 403
