"""T-31 lanjutan — kontrak pemenang sample tidak pernah hilang diam-diam (INV-RND-KONTRAK-01). Dijalankan `scripts/gate.sh`.

1. Masa berlaku yang sudah lewat saat barangnya lahir: tanggal barunya diminta sebelum apa pun ditulis.
2. Server mati sesudah barangnya lahir: penyapu dan ACC ulang meneruskan sampai sample-nya terikat, sekali saja.
3. Pemenang yang barangnya tidak akan lahir (handfeel, spesifikasi ditolak): layarnya tidak menjanjikan apa-apa, kontraknya dibuat orangnya."""
from datetime import datetime, timedelta, timezone

import pytest

from pembantu_g1h import buat_dunia
from test_T31_warna_labdip_varian import _acc, _barang, _isi, _putus

pytestmark = pytest.mark.anyio
NAVY = {"name": "Navy", "hex": "#1F2A44"}


class Mati(BaseException):
    """Proses mati: tidak ada penanganan galat yang sempat berjalan."""


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


def _tgl(hari):
    from services.book_date import tanggal_buku
    return (datetime.fromisoformat(tanggal_buku()) + timedelta(days=hari)).date().isoformat()


async def _smp(db, s):
    return await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})


async def _spec(db, s):
    return await db.md_specs.find_one({"id": s["spec"]}, {"_id": 0})


async def _kontrak(db, s):
    return await db.supplier_contracts.find({"sample_ref": (await _smp(db, s))["number"]}, {"_id": 0}).to_list(9)


async def _pemenang(klien, h, db, d, *, sampai="", **isi):
    """Pemenang sudah dipilih, barangnya belum ada."""
    s = await _isi(db, d, NAVY, varian="NVYX", **isi)
    r = await _putus(klien, h, s, d, acc=False)
    assert r.status_code == 200, r.text
    if sampai:
        await db.md_samples.update_one({"id": s["smp"]}, {"$set": {"decision.contract_pending.valid_to": sampai}})
    return s


async def _tuntas(db, s):
    """Barang, kontrak, dan ikatannya masing-masing tepat satu."""
    (p,), (k,), smp, spec = await _barang(db, s), await _kontrak(db, s), await _smp(db, s), await _spec(db, s)
    assert (smp["status"], smp["decision"]["product_id"], smp["decision"]["contract_id"], k["product_id"]) == ("decided", p["id"], k["id"], p["id"])
    assert "contract_pending" not in smp["decision"] and "saga_lock" not in smp and "saga_lock" not in spec and spec["product_id"] == p["id"]
    return p, k


async def _basi(db, coll, i):
    await db[coll].update_one({"id": i, "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()}})


# ═══ 1. Masa berlaku yang sudah lewat ═══════════════════════════════════════════════════════════════════════════════
async def test_masa_berlaku_yang_lewat_diminta_tanggal_barunya(klien, kepala_admin, db, d):
    s = await _pemenang(klien, kepala_admin, db, d, sampai=_tgl(-1))
    layar = (await klien.get(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin)).json()["kode_sku"]["kontrak_lewat"]
    assert layar == {"number": (await _smp(db, s))["number"], "valid_to": _tgl(-1)}                                # ditanya sebelum tombolnya ditekan
    r = await _acc(klien, kepala_admin, s)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KONTRAK_LEWAT", r.text
    assert await _barang(db, s) == [] and "saga_lock" not in await _spec(db, s)
    isi = {"override_reason": "uji warna tanpa uji wajib"}
    r = await klien.post(f"/api/rnd/specs/{s['spec']}/approve", headers=kepala_admin, json={**isi, "contract_valid_to": _tgl(-3)})
    assert r.status_code == 409 and await _barang(db, s) == [], r.text                                             # tanggal barunya juga harus belum lewat
    r = await klien.post(f"/api/rnd/specs/{s['spec']}/approve", headers=kepala_admin, json={**isi, "contract_valid_to": _tgl(90)})
    assert r.status_code == 200, r.text
    assert (await _tuntas(db, s))[1]["valid_to"] == _tgl(90)


async def test_masa_berlaku_yang_belum_lewat_tidak_ditanya(klien, kepala_admin, db, d):
    s = await _pemenang(klien, kepala_admin, db, d, sampai=_tgl(0))
    assert "kontrak_lewat" not in (await klien.get(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin)).json()["kode_sku"]
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    assert (await _tuntas(db, s))[1]["valid_to"] == _tgl(0)


# ═══ 2. Mati sesudah barangnya lahir ════════════════════════════════════════════════════════════════════════════════
def _pasang(m, titik):
    """Proses mati tepat di `titik` (sekali)."""
    from services import product_variant_service as pvs, rnd_sample_service as rss, rnd_spec_service as specs, special_order_link as odl
    asli = {"simpan": pvs.save_product, "status": specs.pintu_status.tulis, "ikat": rss._bind_product, "kontrak": rss._lahirkan_kontrak, "tautan": odl.link_for_spec}

    async def sesudah(fungsi, *a, **k):
        await fungsi(*a, **k)
        raise Mati()

    async def mati(*_a, **_k):
        raise Mati()
    if titik == "barang_lahir":
        m.setattr(pvs, "save_product", lambda *a, **k: sesudah(asli["simpan"], *a, **k))
    elif titik == "sebelum_diikat":
        m.setattr(odl, "link_for_spec", mati)
    elif titik == "sebelum_kontrak":
        m.setattr(rss, "_lahirkan_kontrak", mati)
    else:   # kontraknya sudah tertulis, ikatan lainnya belum
        m.setattr(rss, "_lahirkan_kontrak", lambda *a, **k: sesudah(asli["kontrak"], *a, **k))


@pytest.mark.parametrize("cara", ["penyapu", "acc_ulang"])
@pytest.mark.parametrize("titik", ["barang_lahir", "sebelum_diikat", "sebelum_kontrak", "sesudah_kontrak"])
async def test_mati_saat_acc_diteruskan_sekali_saja(klien, kepala_admin, db, d, monkeypatch, titik, cara):
    from services import niat, pegangan
    s = await _pemenang(klien, kepala_admin, db, d)
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        _pasang(m, titik)
        await _acc(klien, kepala_admin, s)
    assert len(await _barang(db, s)) == 1 and (await _spec(db, s))["saga_lock"]["action"] == "rnd_catalog_approve"
    assert (await _acc(klien, kepala_admin, s)).status_code == 409                                                  # belum cukup lama untuk dianggap mati
    await _basi(db, "md_specs", s["spec"])
    for _ in range(2):
        if cara == "penyapu":
            await niat.sapu()
        else:
            r = await _acc(klien, kepala_admin, s)
            assert r.status_code == 200 and r.json()["product"]["id"], r.text
    await _tuntas(db, s)
    assert sum("lahir" in str(t.get("label")) for t in (await _spec(db, s))["timeline"]) == 1


@pytest.mark.parametrize("cara", ["penyapu", "putus_ulang"])
@pytest.mark.parametrize("titik", ["barang_lahir", "sebelum_diikat", "sebelum_kontrak", "sesudah_kontrak"])
async def test_mati_saat_memutus_sekaligus_acc_diteruskan(klien, kepala_admin, db, d, monkeypatch, titik, cara):
    from services import niat, pegangan
    s = await _isi(db, d, NAVY, varian="NVYX")
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        _pasang(m, titik)
        await _putus(klien, kepala_admin, s, d)
    assert len(await _barang(db, s)) == 1 and (await _smp(db, s))["saga_lock"]["action"] == "sample_decide"
    await _basi(db, "md_samples", s["smp"])
    await _basi(db, "md_specs", s["spec"])
    for _ in range(2):
        if cara == "penyapu":
            await niat.sapu()
        elif (await _smp(db, s))["status"] != "decided":
            r = await _putus(klien, kepala_admin, s, d)
            assert r.status_code == 200, r.text
    await _tuntas(db, s)
    assert (await _smp(db, s))["decision"]["price"] == 9000


async def test_penolakan_tidak_dibalik_oleh_acc_yang_terhenti(klien, kepala_admin, db, d, monkeypatch):
    """Barangnya sudah lahir dan ACC-nya akan diteruskan: menolak atau membatalkan ditahan, bukan diterima lalu dibalik penyapu."""
    from services import niat, pegangan
    s = await _pemenang(klien, kepala_admin, db, d)
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        _pasang(m, "barang_lahir")
        await _acc(klien, kepala_admin, s)
    r = await klien.post(f"/api/rnd/specs/{s['spec']}/reject", headers=kepala_admin, json={"reason": "warna tidak jadi dipakai"})
    assert r.status_code == 409 and (await _spec(db, s))["status"] != "rejected", r.text
    await _basi(db, "md_specs", s["spec"])
    await niat.sapu()
    await _tuntas(db, s)


async def test_sample_yang_putusannya_terhenti_tidak_bisa_dibatalkan(klien, kepala_admin, db, d, monkeypatch):
    from services import niat, pegangan
    s = await _isi(db, d, NAVY, varian="NVYX")
    with monkeypatch.context() as m, pytest.raises(BaseException), pegangan.lingkup():
        _pasang(m, "sebelum_kontrak")
        await _putus(klien, kepala_admin, s, d)
    r = await klien.post(f"/api/rnd/samples/{s['smp']}/cancel", headers=kepala_admin, json={"reason": "tidak jadi dipakai"})
    assert r.status_code == 409 and (await _smp(db, s))["status"] != "cancelled", r.text
    await _basi(db, "md_samples", s["smp"])
    await _basi(db, "md_specs", s["spec"])
    await niat.sapu()
    await niat.sapu()
    await _tuntas(db, s)


async def test_barang_yang_sudah_lahir_tanpa_kunci_diikat_saat_acc_diulang(klien, kepala_admin, db, d):
    """Keadaan yang ditinggalkan versi sebelumnya: spesifikasinya sudah disetujui, sample-nya belum terikat."""
    s = await _pemenang(klien, kepala_admin, db, d)
    semula = await _smp(db, s)
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    await db.supplier_contracts.delete_many({"sample_ref": semula["number"]})
    await db.md_samples.update_one({"id": s["smp"]}, {"$set": {"decision": semula["decision"]}})
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    await _tuntas(db, s)


async def test_isi_kunci_tidak_terkirim_ke_pembaca_yang_tidak_berhak(klien, kepala_admin, db, d, akun, sesi):
    from services import atomic_claim as saga
    s = await _isi(db, d, NAVY, varian="NVYX")
    await db.md_samples.update_one({"id": s["smp"]}, {"$set": {"saga_lock": saga.kunci_baru("sample_decide", "Budi", {"isi": {"supplier_id": d["a"], "price": 9876}})}})
    r = await klien.get(f"/api/rnd/samples/{s['smp']}", headers=await sesi(await akun("sales")))
    assert r.status_code in (200, 403) and "9876" not in r.text and d["a"] not in r.text


# ═══ 3. Pemenang yang barangnya tidak akan lahir ════════════════════════════════════════════════════════════════════
async def _keadaan(klien, h, s):
    return (await klien.get(f"/api/rnd/samples/{s['smp']}", headers=h)).json()["master_data"]["contract_state"]


async def _buat(klien, h, s, **isi):
    return await klien.post(f"/api/rnd/samples/{s['smp']}/contract", headers=h, json=isi)


async def test_layar_hanya_menjanjikan_kontrak_bila_barangnya_memang_akan_lahir(klien, kepala_admin, db, d):
    labdip, hand = await _pemenang(klien, kepala_admin, db, d), await _pemenang(klien, kepala_admin, db, d, jenis=("handfeel",))
    assert (await _keadaan(klien, kepala_admin, labdip), await _keadaan(klien, kepala_admin, hand)) == ("bersama_barang", "belum")
    r = await klien.post(f"/api/rnd/specs/{labdip['spec']}/reject", headers=kepala_admin, json={"reason": "warna tidak jadi dipakai"})
    assert r.status_code == 200, r.text
    assert await _keadaan(klien, kepala_admin, labdip) == "belum"


@pytest.mark.parametrize("kasus", ["handfeel", "ditolak"])
async def test_kontraknya_dibuat_satu_tombol(klien, kepala_admin, db, d, kasus):
    s = await _pemenang(klien, kepala_admin, db, d, jenis=("handfeel",) if kasus == "handfeel" else ("labdip",))
    if kasus == "ditolak":
        assert (await _buat(klien, kepala_admin, s)).status_code == 409                                             # masih akan lahir bersama barangnya
        await klien.post(f"/api/rnd/specs/{s['spec']}/reject", headers=kepala_admin, json={"reason": "warna tidak jadi dipakai"})
    r = await _buat(klien, kepala_admin, s)
    assert r.status_code == 200 and r.json()["decision"]["contract_number"], r.text
    (k,) = await _kontrak(db, s)
    assert (k["tariff_rate"], k["partner_id"], k["product_id"]) == (9000, d["a"], "") and await _keadaan(klien, kepala_admin, s) == "jadi"
    assert (await _buat(klien, kepala_admin, s)).status_code == 409 and len(await _kontrak(db, s)) == 1               # klik kedua tidak menambah
    assert any("ontrak" in t["label"] for t in (await _smp(db, s))["timeline"])


async def test_handfeel_yang_kontraknya_dibuat_dulu_terikat_bila_barangnya_lahir(klien, kepala_admin, db, d):
    s = await _pemenang(klien, kepala_admin, db, d, jenis=("handfeel",))
    assert (await _buat(klien, kepala_admin, s)).status_code == 200
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    p, k = await _tuntas(db, s)
    assert (k["product_sku"], k["product_name"]) == (p["sku"], p["name"])


async def test_tombolnya_meminta_tanggal_baru_dan_izin_memutus(klien, kepala_admin, db, d, akun, sesi):
    s = await _pemenang(klien, kepala_admin, db, d, jenis=("handfeel",), sampai=_tgl(-1))
    r = await _buat(klien, kepala_admin, s)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "KONTRAK_LEWAT" and await _kontrak(db, s) == [], r.text
    assert (await _buat(klien, await sesi(await akun("sales")), s, valid_to=_tgl(30))).status_code == 403
    assert (await _buat(klien, kepala_admin, s, valid_to=_tgl(30))).status_code == 200
    assert (await _kontrak(db, s))[0]["valid_to"] == _tgl(30)


async def test_dua_klik_bersamaan_satu_kontrak(klien, kepala_admin, db, d):
    import asyncio
    s = await _pemenang(klien, kepala_admin, db, d, jenis=("handfeel",))
    r = await asyncio.gather(*[_buat(klien, kepala_admin, s) for _ in range(4)])
    assert sorted(x.status_code for x in r)[0] == 200 and {x.status_code for x in r} <= {200, 409} and len(await _kontrak(db, s)) == 1


# ═══ 4. Penolakan warna menyebut jalan keluarnya ════════════════════════════════════════════════════════════════════
async def test_penolakan_warna_menyebut_jalan_keluarnya(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "Hitam Pekat", "hex": "#101010"})
    await db.product_templates.update_one({"id": s["tpl"]}, {"$set": {"axes.0.options.0.label": "HITAM 1A"}})
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {"variant_attrs": {"color": "HITAM 1A"}}})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 400 and all(x in r.json()["detail"] for x in ("Hitam Pekat", "HITAM 1A", "pilih varian", "Warna baru dari labdip")), r.text
