"""G1-H (tinjauan 4) — artikel yang rute utamanya beli tetapi barangnya lewat makloon (dan sebaliknya).

Dulu panelnya "Siap direalisasi", tetapi Buat PR dan Realisasi ditolak "tulis alasan memilih jalur", sedangkan memilih jalur yang
sama lagi tidak menyimpan alasannya."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, uid, warna
from test_GB_G1H_ganti_ke_beli import _buat_pr, _od
from test_GB_G1H_satu_jumlah import _barang

pytestmark = pytest.mark.anyio
ALASAN = "warna ini hanya bisa dicelup"
HIDUP = {"$nin": ["cancelled", "rejected"]}


@pytest.fixture(scope="module")
async def d(db, akun):
    await akun("manager")
    return await buat_dunia(db, harga_bahan=20000)


@pytest.fixture
async def od(db, d, monkeypatch):
    """Pemenang sample-nya mitra makloon, sumber restock artikelnya makloon, rute utama di PT ini beli."""
    tanpa_rujukan_roll(monkeypatch)
    w = await warna(db, d)
    await db.product_routes.insert_one({
        "id": uid("rt"), "entity_id": KSC, "template_id": d["tpl"], "product_id": w["v"], "status": "active", "is_primary": True,
        "name": "Beli dari pemasok", "steps": [{"seq": 1, "kind": "purchase"}], "created_at": now_iso()})
    await db.product_routes.insert_one({
        "id": uid("rt"), "entity_id": KSC, "template_id": d["tpl"], "product_id": w["v"], "status": "active", "is_primary": False, "name": "Celup",
        "steps": [{"seq": 1, "kind": "makloon", "stage_code": "dye", "partner_id": w["mitra"], "contract_id": w["k"], "input_product_id": d["m"]}],
        "created_at": now_iso()})
    return await pesanan(db, d, w)


async def _jalur(klien, h, od, jalur, alasan=""):
    return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/route", headers=h, json={"route": jalur, "reason": alasan})


async def _pr_hidup(db, od):
    return await db.purchase_requisitions.count_documents({"source_ref_id": od["id"], "status": HIDUP})


@pytest.mark.parametrize("tombol", ["pr", "realisasi"])
async def test_alasan_diisi_di_tempat_tombolnya(klien, kepala_admin, db, d, od, tombol):
    n = await _barang(klien, kepala_admin, od)
    assert n["status"] == "ready" and "alasan" in n["butuh_alasan_jalur"] and "makloon" in n["butuh_alasan_jalur"]

    async def tekan(**isi):
        if tombol == "pr":
            return await _buat_pr(klien, kepala_admin, od, item_key=n["key"], **isi)
        return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{n['key']}/realize", headers=kepala_admin, json={"warehouse_id": d["wh"], **isi})
    r = await tekan()
    assert r.status_code == 400 and "alasan" in r.json()["detail"], r.text
    assert await _pr_hidup(db, od) == 0
    r = await tekan(route_reason=ALASAN)
    assert r.status_code == 200, r.text
    assert (await _od(db, od))["fulfillment"][n["key"]]["reason"] == ALASAN
    n = await _barang(klien, kepala_admin, od)
    assert n["butuh_alasan_jalur"] == "" and await _pr_hidup(db, od) == 1


async def test_alasan_tersimpan_saat_jalurnya_sama(klien, kepala_admin, db, d, od):
    r = await _jalur(klien, kepala_admin, od, "makloon")
    assert r.status_code == 400 and "alasan" in r.json()["detail"], r.text   # diminta sejak memilih, bukan saat tombolnya ditekan
    assert (await _jalur(klien, kepala_admin, od, "makloon", ALASAN)).status_code == 200
    k = od["items"][0]["id"]
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"fulfillment.{k}.reason": ""}})   # keadaan buntu di data lama
    assert (await _barang(klien, kepala_admin, od))["butuh_alasan_jalur"]
    assert (await _jalur(klien, kepala_admin, od, "makloon", ALASAN)).status_code == 200
    assert (await _od(db, od))["fulfillment"][k]["reason"] == ALASAN
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    assert len(await spk_pesanan(db, od)) == 1


async def test_bolak_balik_jalur_tanpa_pr_yatim(klien, kepala_admin, db, d, od):
    for _ in range(2):
        for jalur in ("makloon", "purchase"):
            r = await _jalur(klien, kepala_admin, od, jalur, ALASAN)
            assert r.status_code == 200, r.text
            assert await _pr_hidup(db, od) == 0
            r = await _buat_pr(klien, kepala_admin, od)
            assert r.status_code == 200, r.text
            n = await _barang(klien, kepala_admin, od)
            assert (await _pr_hidup(db, od), [p["id"] for p in n["prs"]]) == (1, [r.json()["pr"]["id"]])
            assert r.json()["pr"]["items"][0]["fulfillment_mode"] == jalur
    semua = await db.purchase_requisitions.find({"source_ref_id": od["id"]}, {"_id": 0}).to_list(20)
    assert sorted(p["status"] == "cancelled" for p in semua) == [False, True, True, True]


async def test_pr_dari_pesanan_lahir_sudah_menyebut_barangnya(klien, kepala_admin, db, d, od, monkeypatch):
    """Proses mati tepat sesudah PR lahir: PR-nya tetap ditemukan, bukan menjadi yatim lalu dibuat lagi."""
    from services import special_order_fulfillment as ful
    await _jalur(klien, kepala_admin, od, "makloon", ALASAN)

    async def mati(*_a, **_k):
        raise RuntimeError("mati")
    with monkeypatch.context() as m:
        m.setattr(ful, "_save", mati)
        with pytest.raises(RuntimeError):
            await _buat_pr(klien, kepala_admin, od)
    n = await _barang(klien, kepala_admin, od)
    assert (len(n["prs"]), n["can_create_pr"], await _pr_hidup(db, od)) == (1, False, 1)
