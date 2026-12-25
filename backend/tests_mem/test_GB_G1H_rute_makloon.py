"""G1-H (tinjauan 5) — jalur makloon pada artikel yang rutenya "beli".

Dulu keputusan pemenang mitra makloon tidak membuat rute bila artikelnya sudah punya rute apa pun, sehingga Realisasi menjawab
"Data master kurang" padahal SKU sudah dirilis dan PR sudah lahir. Kini datanya diperiksa sebelum apa pun lahir, dan rutenya
bisa dibuat di tempat yang sama."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, spk_pesanan, tanpa_rujukan_roll, uid, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.fixture
async def d(db):
    """Artikel dengan satu rute utama: beli jadi dari pemasok."""
    out = await buat_dunia(db)
    await db.product_routes.insert_one({
        "id": uid("rte"), "entity_id": KSC, "template_id": out["tpl"], "product_id": "", "name": "Beli dari pemasok", "is_primary": True,
        "status": "active", "origin": "manual", "origin_ref": {}, "created_at": now_iso(), "updated_at": now_iso(), "history": [],
        "steps": [{"seq": 1, "kind": "purchase", "partner_id": "", "contract_id": "", "output_product_id": "", "to_stage": "finished"}]})
    return out


async def _rute(db, d):
    rows = await db.product_routes.find({"template_id": d["tpl"], "status": "active"}, {"_id": 0}).to_list(20)
    return {r["name"]: r["is_primary"] for r in rows if any(s["kind"] == "makloon" for s in r["steps"])}, \
        [r["name"] for r in rows if r["is_primary"]]


async def _tanpa_rute_makloon(db, d):
    await db.product_routes.delete_many({"template_id": d["tpl"], "steps.kind": "makloon"})


def _alamat(od, aksi):
    return f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/{aksi}"


async def _realisasi(klien, h, od, d):
    return await klien.post(_alamat(od, "realize"), headers=h, json={"warehouse_id": d["wh"], "route_reason": "pemenangnya pencelup"})


async def _barang(klien, h, od):
    r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["items"][0], r.json()["can"]


async def _belum_lahir(db, od, w):
    assert await db.purchase_requisitions.count_documents({"source_ref_id": od["id"]}) == 0
    assert await db.makloon_orders.count_documents({"special_order_id": od["id"]}) == 0
    assert (await db.products.find_one({"id": w["v"]}, {"_id": 0}))["lifecycle"] == "disetujui"
    assert (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["status"] == "confirmed"


@pytest.fixture
def rilis(monkeypatch, db):
    """Tiruan perilisan SKU: hanya mengubah tahapnya (aturan rilis punya ujinya sendiri)."""
    from services import special_order_fulfillment as ful

    async def _rilis(n, _actor, _od):
        await db.products.update_one({"id": n["product_id"]}, {"$set": {"lifecycle": "produksi"}})
    monkeypatch.setattr(ful, "ensure_released", _rilis)


async def _sku_baru(db, d):
    w = await warna(db, d)
    await db.products.update_one({"id": w["v"]}, {"$set": {"lifecycle": "disetujui"}})
    return w


async def test_pemenang_makloon_melahirkan_rute_bukan_utama(klien, kepala_admin, db, d, rilis):
    """Keputusan sample membuat rute makloon di samping rute beli; rute beli tetap utama, dan Realisasi langsung jalan."""
    w = await _sku_baru(db, d)
    makloon, utama = await _rute(db, d)
    assert list(makloon.values()) == [False] and utama == ["Beli dari pemasok"]
    await warna(db, d, mitra=d["b"])   # warna berikutnya memakai rute yang sama, tidak menambah rute
    assert len((await _rute(db, d))[0]) == 1
    od = await pesanan(db, d, w)
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200 and r.json()["result"]["doc"]["type"] == "mko", r.text


async def test_tanpa_rute_ditolak_sebelum_apa_pun_lahir(klien, kepala_admin, db, d, rilis):
    w = await _sku_baru(db, d)
    await _tanpa_rute_makloon(db, d)
    od = await pesanan(db, d, w)
    n, _can = await _barang(klien, kepala_admin, od)   # sudah tampak sebelum tombolnya ditekan
    assert n["status"] == "needs_data" and "belum punya rute makloon" in n["error"] and n["tawarkan_rute"] is True
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 400 and "belum punya rute makloon" in r.json()["detail"], r.text
    await _belum_lahir(db, od, w)


@pytest.mark.parametrize("kasus", ["gramasi", "aturan"])
async def test_data_lain_yang_kurang_juga_diperiksa_dulu(klien, kepala_admin, db, d, rilis, monkeypatch, kasus):
    """Gramasi kosong (jumlah bahan per kg tidak bisa dihitung) dan aturan pembuatan order makloon diperiksa sebelum SKU dan PR lahir."""
    from fastapi import HTTPException
    from services import makloon_order_service as mko
    w = await _sku_baru(db, d)
    od = await pesanan(db, d, w)
    if kasus == "gramasi":
        await db.products.update_one({"id": w["v"]}, {"$set": {"gramasi": None}})
        await db.products.update_one({"id": d["m"]}, {"$set": {"base_unit": "kg"}})
    else:
        async def _tolak(*_a, **_k):
            raise HTTPException(status_code=409, detail="Menyimpang dari rantai artikel.")
        monkeypatch.setattr(mko, "_periksa_rantai", _tolak)
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code in (400, 409), r.text
    await _belum_lahir(db, od, w)
    n, _can = await _barang(klien, kepala_admin, od)
    assert n["tawarkan_rute"] is False   # rutenya ada; membuat rute lagi tidak menolong


async def test_rute_dibuat_dari_pesanan_lalu_realisasi(klien, kepala_admin, db, d, rilis):
    w = await _sku_baru(db, d)
    await _tanpa_rute_makloon(db, d)
    od = await pesanan(db, d, w)
    r = await klien.get(_alamat(od, "makloon-route"), headers=kepala_admin)
    assert r.status_code == 200, r.text
    usul = r.json()["initial"]
    langkah, = usul["steps"]
    assert (langkah["stage_code"], langkah["partner_id"], langkah["contract_id"], langkah["input_product_id"]) == ("celup", d["a"], w["k"], d["m"])
    assert r.json()["family"]["id"] == d["tpl"] and r.json()["opts"]["stages"]
    r = await klien.post(_alamat(od, "makloon-route"), headers=kepala_admin, json=usul)
    assert r.status_code == 200, r.text
    n = r.json()["fulfillment"]["items"][0]
    assert n["status"] == "ready" and not n["error"] and not n["tawarkan_rute"]
    makloon, utama = await _rute(db, d)
    assert makloon == {usul["name"]: False} and utama == ["Beli dari pemasok"]
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    mko, = await spk_pesanan(db, od)
    assert (mko["steps"][0]["makloon_id"], mko["steps"][0]["contract_id"]) == (d["a"], w["k"])


async def test_pemenang_pemasok_memilih_mitra_sendiri(klien, kepala_admin, db, d):
    """Pemenangnya pemasok, orang memilih jalur makloon: usulannya tidak menyebut mitra, dan rute tanpa langkah makloon ditolak."""
    w = await warna(db, d)
    await _tanpa_rute_makloon(db, d)
    od = await pesanan(db, d, w)
    await db.supplier_contracts.delete_one({"id": w["k"]})   # pemenangnya pemasok: tidak ada kontrak makloon
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier", "decision.contract_id": ""}})
    r = await klien.post(_alamat(od, "route"), headers=kepala_admin, json={"route": "makloon", "reason": "pemasok tidak sanggup"})
    assert r.status_code == 200, r.text
    usul = (await klien.get(_alamat(od, "makloon-route"), headers=kepala_admin)).json()["initial"]
    assert usul["steps"][0]["partner_id"] == "" and usul["steps"][0]["input_product_id"] == d["m"]
    r = await klien.post(_alamat(od, "makloon-route"), headers=kepala_admin, json={"name": "Beli lagi", "steps": [{"kind": "purchase"}]})
    assert r.status_code == 400 and "langkah makloon" in r.json()["detail"], r.text
    r = await klien.post(_alamat(od, "makloon-route"), headers=kepala_admin,
                         json={"name": "Celup di B", "steps": [{**usul["steps"][0], "stage_code": "celup", "partner_id": d["b"]}]})
    assert r.status_code == 200, r.text
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert (await spk_pesanan(db, od))[0]["steps"][0]["makloon_id"] == d["b"]


async def test_membuat_rute_butuh_akses_mengubah_rute(klien, db, d, akun, sesi, peran_tanpa_acuan):
    w = await warna(db, d)
    await _tanpa_rute_makloon(db, d)
    od = await pesanan(db, d, w)
    h = await sesi(await akun(await peran_tanpa_acuan({"order": ["view"], "product": ["view"], "od_fulfillment": ["view", "realize"]}, label="Pengadaan")))
    _n, can = await _barang(klien, h, od)
    assert can["makloon_route"] is False
    assert (await klien.get(_alamat(od, "makloon-route"), headers=h)).status_code == 403
    r = await klien.post(_alamat(od, "makloon-route"), headers=h, json={"name": "X", "steps": [{"kind": "makloon", "stage_code": "celup"}]})
    assert r.status_code == 403, r.text
    assert (await _rute(db, d))[0] == {}


async def test_order_yang_sudah_lahir_tetap_ditemukan(klien, kepala_admin, db, d, rilis):
    """Order makloonnya sudah ada tetapi catatannya di pesanan hilang: pengulangan menautkannya walau rutenya kini nonaktif."""
    w = await _sku_baru(db, d)
    od = await pesanan(db, d, w)
    assert (await _realisasi(klien, kepala_admin, od, d)).status_code == 200
    kunci = od["items"][0]["id"]
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"fulfillment.{kunci}.docs": []}})
    await db.product_routes.update_many({"template_id": d["tpl"], "steps.kind": "makloon"}, {"$set": {"status": "inactive"}})
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert len(await spk_pesanan(db, od)) == 1
