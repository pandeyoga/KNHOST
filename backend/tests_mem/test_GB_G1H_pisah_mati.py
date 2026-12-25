"""G1-H × G7-T — server mati di tengah memisahkan barang pesanan khusus dari PR atau PO yang memuat barang lain.

Di titik mana pun terputus: jumlah barang lain tidak berubah, barang pesanannya tidak tertinggal di dua PR, dan menekan tombolnya
sekali lagi menghasilkan keadaan yang sama dengan yang tidak terputus."""
import pytest

from pembantu_g1h import tanpa_rujukan_roll
from pembantu_g6a import po_hidup
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _od, d  # noqa: F401
from test_GB_G1H_pr_kedua import HIDUP, _campur, _tombol
from test_GB_G1H_satu_jumlah import _beli
from test_GB_G7T_titik_mati import _tuakan, bangunkan, mesin, sampai_titik  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _jumlah(db, pid):
    """(jumlah di PR yang masih berjalan, jumlah PR batal, jumlah di PO yang masih berjalan) untuk satu barang."""
    prs = await db.purchase_requisitions.find({"items.product_id": pid}, {"_id": 0}).to_list(None)
    per = [(p["status"], sum(i["quantity"] for i in p["items"] if i["product_id"] == pid)) for p in prs]
    pos = await po_hidup(db, pid)
    return (sum(q for s, q in per if s not in HIDUP["$nin"]), sum(s in HIDUP["$nin"] for s, _q in per),
            sum(i["quantity"] for p in pos for i in p["items"] if i["product_id"] == pid))


@pytest.mark.parametrize("aksi", ["ganti jalur", "realisasi", "batalkan dokumen"])
async def test_mati_di_tengah_memisahkan(klien, kepala_admin, db, d, mesin, aksi):  # noqa: F811
    from services import niat

    async def siapkan():
        od, v, lain, pr = await _campur(klien, kepala_admin, db, d, "draft" if aksi == "realisasi" else "approved")
        if aksi == "batalkan dokumen":
            await _beli(klien, kepala_admin, d, pr)
        return od, v, lain

    async def tekan(od):
        if aksi == "realisasi":
            return await _tombol(klien, kepala_admin, od, d)
        jalur = f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/"
        if aksi == "ganti jalur":
            return await klien.post(jalur + "route", headers=kepala_admin, json={"route": "makloon", "reason": "dicelup sendiri"})
        return await klien.post(jalur + "cancel", headers=kepala_admin, json={"reason": "tidak jadi dibeli"})

    async def lihat(od, v, lain):
        st = (await _od(db, od))["fulfillment"][od["items"][0]["id"]]
        kunci = await db.purchase_requisitions.count_documents({"items.product_id": {"$in": [v, lain]}, "saga_lock": {"$exists": True}})
        return await _jumlah(db, v), await _jumlah(db, lain), st.get("route"), len(st.get("docs") or []), kunci

    async def kirim(od, k=0):
        mesin.update(aktif=True, n=0, k=k)
        try:
            r = await tekan(od)
            return r.status_code, r.text
        except BaseException as exc:  # noqa: BLE001 — proses mati
            return 0, repr(exc)
        finally:
            mesin.update(aktif=False)
    c = await siapkan()
    belum = await lihat(*c)
    st, teks = await kirim(c[0])
    assert st == 200, teks
    utuh, banyak = await lihat(*c), mesin["n"]
    assert utuh[0] == {"ganti jalur": (0, 1, 0), "realisasi": (100, 0, 100), "batalkan dokumen": (0, 1, 0)}[aksi]
    assert utuh[1] == belum[1] and banyak >= 5
    rusak = []
    for k in range(1, banyak + 1):
        c = await siapkan()
        beku = await sampai_titik(mesin, kirim(c[0], k))
        await _tuakan(db)
        await niat.sapu()
        if beku:   # prosesnya bangun sesudah diteruskan: yang sudah tuntas tidak berubah lagi
            sesudah = await lihat(*c)
            bangun = await bangunkan(mesin, beku)
            if sesudah == utuh and await lihat(*c) != utuh:
                rusak.append((k, sesudah, f"bangun={bangun}"[:200], await lihat(*c)))
                continue
        v, lain, *_ = await lihat(*c)
        aman = lain == belum[1] and v[0] <= 100 and v[2] <= 100
        st, teks = await kirim(c[0])   # orangnya menekan lagi
        akhir = await lihat(*c)
        if not aman or akhir != utuh:
            rusak.append((k, (v, lain), st, teks[:140], akhir))
    assert not rusak, f"{len(rusak)} dari {banyak} titik; utuh={utuh}\n" + "\n".join(map(str, rusak))
