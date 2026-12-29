"""G3-C putaran 4 — tahanan roll punya pemilik: tiap pihak hanya memasang dan melepas tahanannya sendiri, status roll dihitung dari
semua tahanan yang masih berlaku, dan putusan satu baris SPK tidak menyentuh baris lain."""
from __future__ import annotations

import asyncio

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis
from pembantu_rqc import KSC
from services import roll_hold_service as rh
from services import roll_state as rs

pytestmark = pytest.mark.anyio
WH, KAIN, UJI = "wh_g3ct", "prod_g3ct", {"id": "usr_g3ct", "name": "Uji"}


def roll(rid: str, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": KAIN, "lot": "LOT-G3CT", "owner_entity_id": KSC, "entity_id": KSC, "warehouse_id": WH,
            "status": "available", "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "yard",
            "grade": "A", "created_at": now_iso(), "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def uji(klien, kepala_admin, db, akun, sesi, peran_tanpa_acuan):
    await db.warehouses.insert_one({"id": WH, "name": "Gudang Tahanan", "code": "WH-G3CT", "active": True, "sharing_mode": "shared", "entity_ids": [], "zones": []})
    await db.products.insert_one({"id": KAIN, "sku": "G3CT-1", "name": "Kain Tahanan", "base_unit": "yard", "unit": "yard", "active": True})
    gudang = await peran_tanpa_acuan({"wms": ["view", "update", "approve"]}, label="Kepala Gudang Uji")   # boleh melepas tahanan gudang, bukan tahanan MD Quality
    return {k: await sesi(await akun(p, entitas=(KSC,))) for k, p in (("qc", "qc"), ("md", "md_quality"), ("gudang", gudang))} | {
        "admin": {**kepala_admin, "X-Entity-Id": KSC}}


def _ok(r):
    assert r.status_code == 200, r.text[:400]
    return r.json()


def _baris(doc: dict, rid: str) -> dict:
    return next(ln for ln in doc["lines"] if ln["roll_id"] == rid)


async def _r(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _spk_qc(klien, uji, rids) -> dict:
    return _ok(await klien.post("/api/inspections/qc-4point", headers=uji["qc"], json={"roll_ids": rids}))


async def _spk_md(klien, db, uji, rids) -> dict:
    """SPK MD Quality kedatangan untuk roll yang sama: dibuat lewat pintu periksa QC, lalu dijadikan bagian MD Quality."""
    spk = _ok(await klien.post("/api/inspections/qc-4point", headers=uji["admin"], json={"roll_ids": rids}))
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"kind": "po_receipt", "md_only": True}})
    return spk


async def _isi(klien, h, spk, rid, part="qc", **isi):
    return await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, rid)['id']}/inspect", headers=h, json={"part": part, "seen": [], **isi})


GAGAL = {"grade": "BS", "decision": "tolak", "defects": [{"point_value": 4, "count": 9, "code": "KO"}], "remark": "Sobek panjang di tepi"}
WARNA = {"color_result": "tolak", "handfeel_result": "beda", "remark": "Warna turun"}


async def _tutup(klien, uji, spk):
    return _ok(await klien.post(f"/api/inspections/{spk['id']}/finish", headers=uji["admin"], json={"decision": "terima", "remark": "Selesai diperiksa"}))


async def _dua_spk(klien, db, uji, rid):
    await db.inventory_rolls.insert_one(roll(rid))
    md = await _spk_md(klien, db, uji, [rid])
    return md, await _spk_qc(klien, uji, [rid])


# ── Dua SPK, roll sama ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("urutan", ["md_dulu", "qc_dulu", "bersamaan"])
async def test_tolakan_md_quality_bertahan_sesudah_qc_lolos_dan_ditutup(klien, uji, db, urutan):
    rid = f"g3ct-{urutan}"
    md, qc = await _dua_spk(klien, db, uji, rid)
    isi_md, isi_qc = (lambda: _isi(klien, uji["md"], md, rid, "md_quality", **WARNA)), (lambda: _isi(klien, uji["qc"], qc, rid, grade="A", decision="terima"))
    if urutan == "bersamaan":
        for r in await asyncio.gather(isi_md(), isi_qc()):
            _ok(r)
    else:
        for kerja in ((isi_md, isi_qc) if urutan == "md_dulu" else (isi_qc, isi_md)):
            _ok(await kerja())
    await _tutup(klien, uji, qc)
    r = await _r(db, rid)
    assert r["status"] == "blocked" and r["tahanan_aktif"] == [rh.MD], "tutup SPK QC tidak melepas tahanan MD Quality"
    assert r["inspection"]["color_result"] == "tolak" and r["inspection"]["hold"]["held"] and r["grade"] == "A", "kedua hasil tercatat"


async def test_bacaan_qc_yang_basi_tidak_menghapus_hasil_warna(uji, db):
    """Bagian QC menulis dari bacaan roll yang lebih lama daripada tolakan MD Quality."""
    from services import qc_inspection_service as qis
    await db.inventory_rolls.insert_one(roll("g3ct-basi"))
    lama = await _r(db, "g3ct-basi")
    await rh.tulis_mutu("g3ct-basi", {"color_result": "tolak"}, {"held": True, "reason": "Warna turun", "by": "Nina", "at": now_iso()}, UJI)
    await qis.inspect_roll(lama, [], None, None, "", UJI, quality_from_roll=True, grade_input="A")
    r = await _r(db, "g3ct-basi")
    assert r["status"] == "blocked" and r["inspection"]["color_result"] == "tolak" and r["inspection"]["hold"]["held"]


@pytest.mark.parametrize("pertama", ["md", "qc"])
async def test_roll_bebas_hanya_sesudah_semua_tahanan_lepas(klien, uji, db, pertama):
    rid = f"g3ct-dua-{pertama}"
    md, qc = await _dua_spk(klien, db, uji, rid)
    _ok(await _isi(klien, uji["md"], md, rid, "md_quality", **WARNA))
    _ok(await _isi(klien, uji["qc"], qc, rid, **GAGAL))
    await _tutup(klien, uji, qc)
    r = await _r(db, rid)
    assert r["status"] == "blocked" and r["tahanan_aktif"] == [rh.MD, rh.QC] and "Warna" in r["hold"]["reason"] and "4-point" in r["hold"]["reason"], "kedua alasan disebut"
    lepas_md = lambda: klien.post(f"/api/inspections/{md['id']}/lines/{_baris(md, rid)['id']}/release-hold", headers=uji["md"], json={"reason": "Warna diterima pelanggan"})  # noqa: E731
    lepas_qc = lambda: klien.post(f"/api/inventory/rolls/{rid}/release", headers=uji["gudang"], json={"note": "Tepi yang rusak sudah dipotong"})  # noqa: E731
    # selagi MD Quality masih menahan, tahanan QC lepas dari SPK-nya sendiri oleh yang berizin; kartu roll tidak ikut membukanya
    lepas_qc_spk = lambda: klien.post(f"/api/inspections/{qc['id']}/lines/{_baris(qc, rid)['id']}/release-hold", headers=uji["admin"], json={"reason": "Tepi yang rusak sudah dipotong"})  # noqa: E731
    if pertama == "qc":
        x = await lepas_qc()
        assert x.status_code == 400 and "MD Quality dan QC 4 poin" in x.text and (await _r(db, rid))["tahanan_aktif"] == [rh.MD, rh.QC], x.text
    langkah = [(lepas_md, [rh.QC]), (lepas_qc, [])] if pertama == "md" else [(lepas_qc_spk, [rh.MD]), (lepas_md, [])]
    for kerja, sisa in langkah:
        _ok(await kerja())
        r = await _r(db, rid)
        assert r["tahanan_aktif"] == sisa and r["status"] == ("blocked" if sisa else "available"), "tiap pihak hanya melepas tahanannya sendiri"
    assert not r["hold"]["held"] and not r["inspection"]["hold"]["held"]


async def test_gudang_tanpa_izin_tidak_bisa_melepas_tahanan_md_quality(klien, uji, db):
    md, _qc = await _dua_spk(klien, db, uji, "g3ct-izin")
    _ok(await _isi(klien, uji["md"], md, "g3ct-izin", "md_quality", **WARNA))
    lepas = lambda h: klien.post("/api/inventory/rolls/g3ct-izin/release", headers=h, json={"note": "Boleh dipakai, sudah dilihat ulang"})  # noqa: E731
    r = await lepas(uji["gudang"])
    assert r.status_code == 400 and "MD Quality" in r.text and (await _r(db, "g3ct-izin"))["status"] == "blocked"
    _ok(await lepas(uji["admin"]))
    assert (await _r(db, "g3ct-izin"))["status"] == "available"


# ── Semua jalur yang membuat roll tersedia ───────────────────────────────────────────────────────────────────────────
TAHAN_MD = {"color_result": "tolak", "hold": {"held": True, "reason": "Warna turun", "by": "Nina", "at": "2026-12-01T00:00:00+00:00"}}


@pytest.mark.parametrize("asal", ["quarantine", "wip", "returned_supplier", "consumed"])
async def test_jalur_mana_pun_mendarat_ditahan(uji, db, asal):
    """Karantina diputus, pulang dari perbaikan, batal diretur, bahan makloon kembali: semuanya lewat `roll_state.transition`."""
    rid = f"g3ct-jalur-{asal}"
    await db.inventory_rolls.insert_one(roll(rid, status=asal, inspection=TAHAN_MD))
    assert await rs.transition(rid, "available", from_=asal, reason="kembali ke stok", actor="Uji", action="uji", rebuild=False)
    r = await _r(db, rid)
    assert r["status"] == "blocked" and r["hold"]["held"] and "Warna turun" in r["hold"]["reason"]
    await rh.lepas(rid, [rh.MD], "Warna diterima", UJI)
    assert (await _r(db, rid))["status"] == "available"


async def test_potongan_roll_yang_ditahan_lahir_ditahan(uji, db):
    from services.roll_service import insert_child_roll
    await insert_child_roll(roll("g3ct-potongan", inspection=TAHAN_MD), roll("g3ct-induk", status="blocked", inspection=TAHAN_MD))
    r = await _r(db, "g3ct-potongan")
    assert r["status"] == "blocked" and r["tahanan_aktif"] == [rh.MD]


@pytest.mark.parametrize("alasan,pemilik", [("QC 4-point GAGAL · 40 poin", rh.QC), ("Random check QC SPK-1", rh.ACAK), ("Menunggu kabar toko", rh.GUDANG)])
async def test_tahanan_bentuk_lama_tetap_terbaca(uji, db, alasan, pemilik):
    rid = f"g3ct-lama-{pemilik}"
    await db.inventory_rolls.insert_one(roll(rid, status="blocked", hold={"held": True, "reason": alasan, "by": "Lama", "prev_status": "available"}))
    assert list(rh.aktif(await _r(db, rid))) == [pemilik]
    await rh.tulis_mutu(rid, {"color_result": "tolak"}, {"held": True, "reason": "Warna turun"}, UJI)
    await rh.lepas(rid, [pemilik], "Sudah beres", UJI)
    r = await _r(db, rid)
    assert r["status"] == "blocked" and r["tahanan_aktif"] == [rh.MD]


@pytest.mark.parametrize("lewat", ["layar", "pesanan"])
async def test_sisihan_dilepas_roll_yang_ditahan_tidak_menjadi_stok_bebas(klien, uji, db, lewat):
    from services.roll_service import TAHAN_LOT, lepas_tahanan_lot
    rid = f"g3ct-sisih-{lewat}"
    await db.inventory_rolls.insert_one(roll(rid, inspection=TAHAN_MD, earmarked_for={"type": "order", "id": f"so_{rid}", "source": TAHAN_LOT}))
    if lewat == "layar":
        _ok(await klien.delete(f"/api/inventory/rolls/{rid}/earmark", headers=uji["admin"]))
    else:
        assert await lepas_tahanan_lot(f"so_{rid}") == 1
    r = await _r(db, rid)
    assert r["earmarked_for"] is None and r["status"] == "blocked" and r["tahanan_aktif"] == [rh.MD]


async def test_gagal_empat_poin_di_karantina_menunggu_keputusan_karantinanya(uji, db):
    await db.inventory_rolls.insert_one(roll("g3ct-karantina", status="quarantine"))
    await rh.pasang("g3ct-karantina", rh.QC, "QC 4-point GAGAL · 40 poin", UJI)
    r = await _r(db, "g3ct-karantina")
    assert r["status"] == "quarantine" and r["qc_hold_pending"]["reason"]
    assert await rs.transition("g3ct-karantina", "available", from_="quarantine", reason="karantina lolos", actor="Uji", action="uji", rebuild=False)
    r = await _r(db, "g3ct-karantina")
    assert r["status"] == "blocked" and r["tahanan_aktif"] == [rh.QC]


async def test_dua_pihak_memasang_bersamaan_keduanya_tercatat(uji, db):
    await db.inventory_rolls.insert_one(roll("g3ct-bareng"))
    await asyncio.gather(rh.pasang("g3ct-bareng", rh.QC, "QC 4-point GAGAL", UJI), rh.pasang("g3ct-bareng", rh.GUDANG, "Basah kena hujan", UJI),
                         rh.tulis_mutu("g3ct-bareng", {"color_result": "tolak"}, {"held": True, "reason": "Warna turun"}, UJI))
    assert (await _r(db, "g3ct-bareng"))["tahanan_aktif"] == [rh.MD, rh.QC, rh.GUDANG]


# ── Putusan satu baris ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("putusan", ["release-hold", "reject-hold"])
async def test_putusan_roll_a_tidak_menghapus_hasil_roll_b(klien, uji, db, monkeypatch, putusan):
    """Hasil roll B masuk sesudah SPK dibaca untuk memutus roll A dan sebelum putusannya ditulis."""
    a, b = f"g3ct-{putusan}-a", f"g3ct-{putusan}-b"
    await db.inventory_rolls.insert_many([roll(a), roll(b)])
    spk = await _spk_md(klien, db, uji, [a, b])
    _ok(await _isi(klien, uji["md"], spk, a, "md_quality", **WARNA))
    nama = "lepas" if putusan == "release-hold" else "tolak_mutu"
    asli = getattr(rh, nama)

    async def diselingi(*x, **k):
        _ok(await _isi(klien, uji["md"], spk, b, "md_quality", color_result="sesuai", remark="Warna B baik"))
        return await asli(*x, **k)
    monkeypatch.setattr(rh, nama, diselingi)
    d = _ok(await klien.post(f"/api/inspections/{spk['id']}/lines/{_baris(spk, a)['id']}/{putusan}", headers=uji["md"], json={"reason": "Sudah dibicarakan dengan pelanggan"}))
    kini = await db.inspections.find_one({"id": spk["id"]})
    for doc in (kini, d):
        assert (_baris(doc, b)["color_result"], _baris(doc, b)["md_remark"]) == ("sesuai", "Warna B baik"), "hasil roll B tidak boleh hilang"
        assert _baris(doc, a)["md_quality_decision"]["action"] == ("release" if putusan == "release-hold" else "reject")
    assert kini["summary"]["inspected"] == 2 and (await _r(db, a))["status"] == ("available" if putusan == "release-hold" else "blocked")


async def test_janji_pesanan_dihitung_ulang_siapa_pun_yang_menahan(uji, db, monkeypatch):
    """Sambungan dengan G5-B: roll Tersedia yang ditahan atau dilepas pihak mana pun mengabari pemegang janjinya, sekali per
    perpindahan status. Tahanan kedua di roll yang sudah ditahan tidak mengabari lagi."""
    kabar = []

    async def catat(rolls):
        kabar.append([r["id"] for r in rolls])
    monkeypatch.setattr(rh.hak_roll, "sesudah_fakta", catat)
    await db.inventory_rolls.insert_one(roll("rl_janji"))
    await rh.tulis_mutu("rl_janji", {"color_result": "tolak"}, {"held": True, "reason": "Warna turun"}, UJI)
    assert kabar == [["rl_janji"]]
    await rh.pasang("rl_janji", rh.QC, "QC 4-point GAGAL", UJI)
    await rh.lepas("rl_janji", [rh.MD], "Warna diterima", UJI)
    assert kabar == [["rl_janji"]] and (await _r(db, "rl_janji"))["status"] == "blocked"
    await rh.lepas("rl_janji", [rh.QC], "Lolos ulang", UJI)
    assert kabar == [["rl_janji"]] * 2 and (await _r(db, "rl_janji"))["status"] == "available"
