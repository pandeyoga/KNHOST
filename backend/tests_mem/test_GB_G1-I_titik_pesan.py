"""G1-I (temuan X1-12) — saran beli ulang: BS kiloan tidak pernah disarankan; titik & jumlah pesan bawaan per PT.

Dulu setiap server menyala memberi titik pesan 300 dan jumlah 500 ke semua barang tanpa isian, termasuk karung BS kiloan
(saran "beli 500 kg majun"). Sekarang angka bawaan dibaca dari pengaturan PT (bawaan tetap 300/500, 0 = barang tanpa
titik pesan sendiri tidak disarankan) dan tidak ditulis ke barang.

Hitungan (tanpa stok, tanpa PO/PR → proyeksi 0):
* barang tanpa isian: 0 ≤ 300 → disarankan 500.
* PT Kanda diatur 120/40 → titik 120, saran 40; PT KSC tetap 300/500.
* titik bawaan 0 → tidak disarankan; barang bertitik sendiri 50/20 tetap disarankan 20.
"""
import uuid

import pytest

from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
TITIK, JUMLAH = "inventory.reorder.titik_bawaan", "inventory.reorder.jumlah_bawaan"


async def _produk(db, nama, **lain):
    pid = f"prod_g1i12_{uuid.uuid4().hex[:8]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"{nama} {pid[-6:]}", "base_unit": "yard",
                                  "status": "active", "stage": "finished", "lifecycle": "produksi", "price": 1000,
                                  "harga_pokok": 500, "fabric_type": "woven", "gramasi": 150, "lebar": 150,
                                  "color": "Navy", "grade": "A", **lain})
    return pid


async def _saran(klien, h, ent=KSC):
    r = await klien.get("/api/purchase-requisitions/reorder-suggestions", headers={**h, "X-Entity-Id": ent},
                        params={"entity_id": ent})
    assert r.status_code == 200, r.text
    return {x["product_id"]: x for x in r.json()["items"]}


@pytest.fixture
async def atur():
    dipakai = []

    async def _atur(kunci, nilai, ent):
        await resolver.set_value(kunci, nilai, scope_type="entity", scope_id=ent, reason="uji G1-I X1-12")
        dipakai.append((kunci, ent))
    yield _atur
    for kunci, ent in dipakai:
        await resolver.clear_layer(kunci, scope_type="entity", scope_id=ent, reason="uji G1-I selesai")


async def test_U1_bs_kiloan_tidak_disarankan_dan_tidak_diperingatkan(klien, kepala_admin, db):
    from services import bs_karung
    from services.notification_service import generate_system_notifications
    bs = await _produk(db, "BS Majun", bs_kiloan=True, base_unit="kg", stage="remnant", reorder_point=300.0, reorder_qty=500.0)
    kain = await _produk(db, "Kain Tipis", reorder_point=300.0, reorder_qty=500.0)
    s = await _saran(klien, kepala_admin)
    assert bs not in s and s[kain]["suggested_qty"] == 500
    await generate_system_notifications()
    assert await db.notifications.count_documents({"ref": {"$regex": f"^low_stock:{bs}(#|$)"}}) == 0
    assert await db.notifications.count_documents({"ref": {"$regex": f"^low_stock:{kain}(#|$)"}}) > 0
    dok = bs_karung._dok_jenis("BS Uji", "BSK-UJI-G1I")   # noqa: SLF001 — jenis baru lahir tanpa titik pesan
    assert (dok["reorder_point"], dok["reorder_qty"]) == (0, 0)


async def test_U2_bawaan_per_pt_300_500(klien, kepala_admin, db, atur):
    p = await _produk(db, "Kain Tanpa Isian")
    x = (await _saran(klien, kepala_admin))[p]
    assert (x["reorder_point"], x["suggested_qty"], x["rop_source"]) == (300, 500, "bawaan")
    await atur(TITIK, 120, KANDA)
    await atur(JUMLAH, 40, KANDA)
    x = (await _saran(klien, kepala_admin, KANDA))[p]
    assert (x["reorder_point"], x["suggested_qty"]) == (120, 40)
    assert (await _saran(klien, kepala_admin))[p]["suggested_qty"] == 500


async def test_U3_nol_tidak_disarankan_kecuali_titik_sendiri(klien, kepala_admin, db, atur):
    tanpa = await _produk(db, "Kain Ikut Bawaan")
    lama = await _produk(db, "Kain Cap Lama", reorder_point=300.0, reorder_qty=500.0)      # angka titipan server lama
    sendiri = await _produk(db, "Kain Titik Sendiri", reorder_point=50.0, reorder_qty=20.0)
    nol = await _produk(db, "Kain Dimatikan", reorder_point=0, reorder_qty=0)
    assert nol not in await _saran(klien, kepala_admin)
    await atur(TITIK, 0, KSC)
    s = await _saran(klien, kepala_admin)
    assert tanpa not in s and lama not in s and nol not in s
    assert (s[sendiri]["suggested_qty"], s[sendiri]["rop_source"]) == (20, "manual")
    # 300/500 yang diketik sendiri lewat layar Saran Beli = titik sendiri, tidak ikut bawaan PT
    r = await klien.patch(f"/api/products/{lama}", headers=kepala_admin,
                          json={"data": {"reorder_point": 300, "reorder_qty": 500}})
    assert r.status_code == 200, r.text
    assert (await _saran(klien, kepala_admin))[lama]["suggested_qty"] == 500


async def test_U4_server_menyala_tidak_menulis_angka_ke_barang(aplikasi, db):
    import inspect

    import bootstrap
    p = await _produk(db, "Kain Baru Impor")
    assert "reorder_point\": 300" not in inspect.getsource(bootstrap)
    assert "reorder_point" not in await db.products.find_one({"id": p}, {"_id": 0})


async def test_P2_K1_kartu_menyebut_barang_yang_ikut_dan_yang_nol(klien, kepala_admin, db):
    """Titik pesan 0 = tidak dipantau dan TIDAK ikut bawaan PT. Teks bantuan mengatakannya, dan kartu menyebut jumlah
    barangnya: +2 ikut bawaan (tanpa isian, titipan lama), +1 bertitik sendiri, +3 bertitik 0; BS kiloan & nonaktif
    tidak dihitung."""
    import re

    async def _kartu():
        r = await klien.get("/api/config/effective", headers=kepala_admin, params={"group": "stok", "entity_id": KSC})
        assert r.status_code == 200, r.text
        x = {i["key"]: i for i in r.json()["items"]}
        assert x[TITIK]["catatan"] == x[JUMLAH]["catatan"] and "catatan" not in x["inventory.reorder.safety_days"]
        return x, [int(n) for n in re.findall(r"\d+", x[TITIK]["catatan"])][:3]
    _, (ikut, punya, nol) = await _kartu()
    await _produk(db, "Ikut")
    await _produk(db, "Titipan Lama", reorder_point=300.0, reorder_qty=500.0)
    await _produk(db, "Sendiri", reorder_point=50.0, reorder_qty=20.0)
    for _ in range(3):
        await _produk(db, "Nol", reorder_point=0, reorder_qty=0)
    await _produk(db, "BS", bs_kiloan=True)
    await _produk(db, "Nonaktif", status="inactive")
    x, kini = await _kartu()
    assert kini == [ikut + 2, punya + 1, nol + 3], x[TITIK]["catatan"]
    assert "tidak dipantau" in x[TITIK]["catatan"] and "belum pernah diisi" in x[TITIK]["help"]
    assert "tersimpan 0 tidak dipantau" in x[TITIK]["help"] and "tidak memakai angka ini" in x[TITIK]["help"]
