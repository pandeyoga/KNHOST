"""Meja Peran satu susunan (T-08, U12, U13 · INV-MEJA-01) — kelompok antrean, urutan, baris utuh, siapa yang berhak, dan satu angka.

Dulu urutan antrean ditentukan layar menurut umur tertua, daftar antrean yang hanya dipantau ditulis lagi di layar, baris yang dikirim dipotong
200 tanpa urutan (yang terpotong bisa yang paling lama), dan "perlu diperiksa" di Pusat Persetujuan menghitung himpunan lain dari mejanya.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytestmark = pytest.mark.anyio

PINTU = {"sales_admin": "/api/sales-admin/desk", "md": "/api/md/desk", "warehouse_admin": "/api/warehouse-admin/desk", "sample_admin": "/api/sample-orders/desk"}


@pytest.fixture(autouse=True)
async def _bersih(aplikasi):
    yield
    from db import db
    await db.sales_orders.delete_many({"id": {"$regex": "^so_mp_"}})


def _q(d, qid):
    return next(q for q in d["queues"] if q["id"] == qid)


def _so(i, hari, **isi):
    return {"id": f"so_mp_{i}", "number": f"KSC/SO-MP{i:04d}", "entity_id": "ent_ksc", "customer_id": "cust_mp", "customer_name": f"Toko {i}", "status": "reserved",
            "order_type": "roll", "grand_total": 1000.0 * i, "items": [], "created_at": (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat(), **isi}


async def _isi(n, *, mulai=1, **isi):
    from db import db
    await db.sales_orders.insert_many([_so(i, i, **isi) for i in range(mulai, mulai + n)])


async def test_setiap_antrean_punya_kelompok_dan_urut_u13(klien, sesi, akun):
    from services import kelompok_antrean as ka
    h = await sesi(await akun("admin"))
    urut = [k for k, _ in ka.KELOMPOK] + [ka.PANTAU]
    for meja, url in PINTU.items():
        d = (await klien.get(url, headers=h)).json()
        assert [k["id"] for k in d["kelompok"]] == ["barang", "uang", "lain"], url
        assert {q["id"] for q in d["queues"]} <= set(ka.ANTREAN[meja]), url
        assert all(q["nama_pendek"] and q["kelompok"] in urut for q in d["queues"]), url
        kunci = [(urut.index(q["kelompok"]), -q["oldest_age_days"]) for q in d["queues"]]
        assert kunci == sorted(kunci), url


async def test_kelompok_mengikuti_pengaturan(klien, sesi, akun):
    h = await sesi(await akun("admin"))
    r = await klien.get("/api/sales-admin/desk", headers=h)
    assert _q(r.json(), "siap_cetak_dokumen")["kelompok"] == "uang"
    from services import kelompok_antrean as ka
    from services.config_resolver import value_of
    baru = [*(await value_of(ka.K_BARANG, {})), "sales_admin.siap_cetak_dokumen"]
    p = await klien.put("/api/config/values", headers=h, json={"items": [{"key": ka.K_BARANG, "value": baru, "scope_type": "global", "scope_id": "global", "reason": "uji kelompok meja"}]})
    assert p.status_code == 200, p.text
    d = (await klien.get("/api/sales-admin/desk", headers=h)).json()
    assert _q(d, "siap_cetak_dokumen")["kelompok"] == "barang"   # ada di keduanya → menahan barang yang dipakai
    await klien.post("/api/config/values/reset", headers=h, json={"key": ka.K_BARANG, "scope_type": "global", "scope_id": "global", "reason": "selesai uji"})


async def test_yang_tertua_di_atas_dan_antrean_terbuka_utuh(klien, sesi, akun):
    await _isi(230)
    h = await sesi(await akun("admin"))
    d = (await klien.get("/api/sales-admin/desk", headers=h)).json()
    q = _q(d, "perlu_verifikasi")
    assert (q["count"], q["shown"]) == (230, 200)
    umur = [r["age_days"] for r in q["rows"]]
    assert umur == sorted(umur, reverse=True) and umur[0] == 230   # yang terpotong selalu yang terbaru
    assert q["total_value"] == sum(1000.0 * i for i in range(1, 231))
    d = (await klien.get("/api/sales-admin/desk", params={"antrean": "perlu_verifikasi"}, headers=h)).json()
    q = _q(d, "perlu_verifikasi")
    assert (q["count"], q["shown"], len(q["rows"])) == (230, 230, 230)


async def test_meja_sample_menghitung_semua(klien, sesi, akun):
    await _isi(230, order_type="sample", status="approved", sample_billing="free", sample_payment_status="not_required")
    h = await sesi(await akun("admin"))
    d = (await klien.get("/api/sample-orders/desk", headers=h)).json()
    q = _q(d, "siap_gudang")
    assert (q["count"], q["shown"]) == (230, 200)   # dulu jumlahnya berhenti di 200
    assert q["rows"][0]["age_tone"] == "danger"     # warna umur ikut pengaturan, sama dengan meja lain
    assert [x["kelompok"] for x in d["queues"] if x["id"] in ("di_gudang", "kirim_ambil", "selesai")] == ["pantau"] * 3


async def test_perlu_diperiksa_satu_angka(klien, sesi, akun):
    await _isi(3)
    await _isi(1, mulai=10, status="waiting_approval", pending_approvals=[{"id": "a1", "type": "nilai", "status": "pending", "required_role": "manager"}])
    await _isi(1, mulai=11, verification={"status": "verified"})                       # diperiksa cara lama, belum pernah dilepas
    await _isi(1, mulai=12, release={"requested": True, "hold": True})                 # sudah diperiksa, ditahan
    await _isi(1, mulai=13, order_type="sample")
    h = await sesi(await akun("admin"))
    meja = _q((await klien.get("/api/sales-admin/desk", headers=h)).json(), "perlu_verifikasi")["count"]
    pusat = next(x for x in (await klien.get("/api/approvals/backlog", headers=h)).json()["all_items"] if x["key"] == "so_verify")["count"]
    assert meja == pusat == 5


async def test_kurang_lebih_dari_satu_satuan_tidak_digabung():
    from services import work_desk_service as wd
    baris = [wd._row(ref_type="sales_order", ref_id="a", number="a", title="A", value=125, extra={"unit": "yard", **wd._kurang_campur(
                 [{"unit": "yard", "backorder_qty": 120}, {"unit": "kg", "backorder_qty": 5}])}),
             wd._row(ref_type="sales_order", ref_id="b", number="b", title="B", value=10, extra={"unit": "kg"})]
    q = wd._queue("perlu_dipenuhi", "x", "", baris, value_kind="qty")
    assert q["per_satuan"] == {"yard": 120, "kg": 15}
    assert baris[0]["value_text"] == "120 yard · 5 kg"


async def test_siapa_yang_berhak_dari_matriks(klien, sesi, akun):
    d = (await klien.get("/api/sales-admin/desk", headers=await sesi(await akun("sales_admin")))).json()
    from role_registry import role_label
    assert role_label("manager") in d["pemegang"]["sales_force.assign"] and role_label("sales_admin") not in d["pemegang"]["sales_force.assign"]
    assert role_label("sales_admin") in d["pemegang"]["order.verify"]
    assert all(role_label("admin") not in p for p in d["pemegang"].values())
