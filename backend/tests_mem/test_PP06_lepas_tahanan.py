"""PP-06 — roll pesanan yang ditahan gudang lewat kartu rollnya selalu bisa dilepas lewat kartu yang sama, dan kembali persis seperti sebelumnya:
tetap milik pesanannya, tetap tercatat sudah diambil, tetap di truknya. Dulu tahanannya berlaku (surat jalannya tertahan) tetapi Lepas menjawab
"Roll tidak sedang ditahan", karena yang dibaca hanya status Ditahan dan ringkasan `hold`; roll pesanan tidak berganti status.

Yang tidak berubah: siapa yang boleh melepas, dan tahanan mutu (MD Quality, QC, periksa acak) pada roll pesanan tetap lepas dari pintunya sendiri.
"""
from __future__ import annotations

import asyncio
import contextvars

import pytest
from fastapi import HTTPException

from pembantu_prn import larik_tapis
from services import roll_hold_service as rh
from services.roll_ditolak_pesanan import periksa_kirim
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import ambil_semua, barang, pesan, so_kini, tugas

pytestmark = pytest.mark.anyio
UJI = {"id": "usr_pp06l", "name": "Lestari", "role": "admin"}
ALASAN = "Sudah dikeringkan dan diperiksa ulang"
TETAP = ("status", "reserved_ref", "length_remaining", "warehouse_id", "grade", "earmarked_for", "length_reservations")


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _roll(db, rid):
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _keadaan(db, so, pid, rid):
    """Yang harus kembali persis: rollnya, isi pesanannya, tugas dan pindaiannya, saldonya, dan truknya."""
    r, o = await _roll(db, rid), await so_kini(db, so["id"])
    return {"roll": {k: r.get(k) for k in TETAP}, "pesanan": (o["status"], o["items"], o["allocations"], o.get("backorders") or []),
            "tugas": [(t["id"], t["status"], t["quantity"], t["picked_qty"], [(e["roll_id"], e["scan_type"]) for e in t["scan_log"]]) for t in await tugas(db, so["id"])],
            "saldo": [(b.get("available_qty"), b.get("reserved_qty"), b.get("blocked_qty"), b.get("on_hand_qty")) async for b in db.inventory_balances.find({"product_id": pid})],
            "truk": [(p["id"], p["status"], p["muatan"]) async for p in db.perjalanan_kirim.find({"muatan.order_id": so["id"]}, {"_id": 0})]}


async def _siap(klien, db, d, keadaan):
    pid = await barang(db, d, f"Kain {keadaan}", rol=(50, 40))
    so = await pesan(klien, db, d, [(pid, 90)])
    if keadaan != "dipesan":
        await ambil_semua(klien, db, d, so["id"])
    if keadaan == "di truk":
        r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
        await pk.perjalanan(klien, d, pk.armada(d), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    rid = (await so_kini(db, so["id"]))["allocations"][0]["rolls"][0]["roll_id"]
    return pid, so, rid


def _tahan(klien, d, rid):
    return klien.post(f"/api/inventory/rolls/{rid}/hold", headers=d["h_gdg"], json={"reason": "Kena air di rak"})


def _lepas(klien, h, rid, note=ALASAN):
    return klien.post(f"/api/inventory/rolls/{rid}/release", headers=h, json={"note": note})


async def _aksi(klien, d, rid):
    r = await klien.get("/api/inventory/rolls", headers=d["adm"], params={"q": (await _nomor(klien, d, rid))})
    return next(x for x in r.json() if x["id"] == rid)["aksi_tahan"]["aksi"]


async def _nomor(klien, d, rid):
    from db import db
    return (await _roll(db, rid))["roll_no"]


async def _orang_lain(db, rid):
    return await rh.hold_roll(await _roll(db, rid), "Kena air di rak", UJI)


@pytest.mark.parametrize("keadaan", ["dipesan", "diambil", "di truk"])
async def test_ditahan_lalu_dilepas_kembali_persis(klien, db, d, keadaan, monkeypatch):
    from services import roll_ditolak_pesanan as rdp
    from services.kunci_pesanan import kunci_pesanan
    monkeypatch.setattr(rdp, "TUNGGU", 0.2)
    pid, so, rid = await _siap(klien, db, d, keadaan)
    semula = await _keadaan(db, so, pid, rid)
    if keadaan == "dipesan":      # pesanannya sedang dibuka orang: gantinya belum dicari, jadi rollnya masih miliknya
        async with kunci_pesanan(so["id"], "mengubah pesanan"):
            await asyncio.create_task(_orang_lain(db, rid), context=contextvars.Context())
            assert (await _roll(db, rid))["reserved_ref"]["id"] == so["id"]
            x = await _lepas(klien, d["adm"], rid)
    else:
        assert (await _tahan(klien, d, rid)).status_code == 200
        with pytest.raises(HTTPException) as e:
            await periksa_kirim(so["id"], d["wid"])
        assert e.value.status_code == 409 and "Ditahan gudang" in str(e.value.detail)
        assert await _aksi(klien, d, rid) == "release", "layarnya menawarkan Lepas, bukan Tahan lagi"
        x = await _lepas(klien, d["adm"], rid)
    assert x.status_code == 200 and x.json()["sisa_tahanan"] == [], x.text
    assert await _keadaan(db, so, pid, rid) == semula
    r = await _roll(db, rid)
    assert not rh.aktif(r) and r["tahanan_aktif"] == [] and [h["action"] for h in r["hold_history"]][-2:] == ["hold", "release"]
    await periksa_kirim(so["id"], d["wid"])      # boleh berangkat lagi
    assert await _aksi(klien, d, rid) == "hold"
    assert (await _lepas(klien, d["adm"], rid)).status_code == 400, "ditekan dua kali: tidak ada yang dilepas lagi"


async def test_yang_boleh_melepas_tidak_berubah(klien, db, d):
    _pid, so, rid = await _siap(klien, db, d, "diambil")
    assert (await _tahan(klien, d, rid)).status_code == 200
    for h in (d["h_gdg"], d["h_sales"], d["h_sopir"]):
        assert (await _lepas(klien, h, rid)).status_code == 403
    x = await _lepas(klien, d["adm"], rid, "kering")
    assert x.status_code == 400 and "15 huruf" in x.text, "alasannya sepanjang alasan melepas di SPK"
    assert list(rh.aktif(await _roll(db, rid))) == [rh.GUDANG]


@pytest.mark.parametrize("mutu", [rh.QC, rh.ACAK, rh.TRANSFER])
async def test_tahanan_mutu_roll_pesanan_tidak_ikut_terbuka(klien, db, d, mutu):
    _pid, so, rid = await _siap(klien, db, d, "diambil")
    await rh.pasang(rid, mutu, "Sobek di tengah", UJI, "SPK-1" if mutu == rh.QC else "")
    x = await _lepas(klien, d["adm"], rid)
    assert x.status_code == 400 and rh.PEMILIK[mutu] in x.text and "tidak sedang ditahan" not in x.text, x.text
    assert (await _tahan(klien, d, rid)).status_code == 200
    x = await _lepas(klien, d["adm"], rid)
    assert x.status_code == 200 and x.json()["sisa_tahanan"] == [rh.PEMILIK[mutu]], x.text
    assert list(rh.aktif(await _roll(db, rid))) == [mutu]
    with pytest.raises(HTTPException):
        await periksa_kirim(so["id"], d["wid"])


async def test_tahanan_md_quality_butuh_izinnya_sendiri(klien, db, d):
    _pid, so, rid = await _siap(klien, db, d, "diambil")
    await rh.tulis_mutu(rid, {"color_result": "tolak"}, {"held": True, "reason": "Warna turun", "by": "Nina", "at": pk.now_iso()}, UJI)
    assert (await _tahan(klien, d, rid)).status_code == 200
    r = await _roll(db, rid)
    kini = await rh.release_roll(r, ALASAN, UJI, {rh.GUDANG, rh.TRANSFER})
    assert list(rh.aktif(kini)) == [rh.MD] and kini["status"] == r["status"] and kini["reserved_ref"]["id"] == so["id"]


# ── tiap tahanan dilepas sendiri ────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def orang(akun, sesi, peran_tanpa_acuan):
    """Semuanya boleh menekan Lepas di kartu roll; yang berbeda izin melepas tahanan mutunya."""
    izin = {"kepala gudang": {}, "gudang dan MD": {"md_quality": ["view", "decide"]}, "pelepas tahanan": {"inspection": ["view", "release"]}}
    return {k: await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "update", "approve"], **x}, label=k), entitas=(pk.KSC,))) for k, x in izin.items()}


async def _tahan_dua(klien, db, d, keadaan, *pemilik):
    pid = await barang(db, d, "Kain Dua Tahanan", rol=(50,))
    rid = (await db.inventory_rolls.find_one({"product_id": pid}))["id"]
    if keadaan == "diambil":
        so = await pesan(klien, db, d, [(pid, 50)])
        await ambil_semua(klien, db, d, so["id"])
    for p in pemilik:
        if p == rh.MD:
            await rh.tulis_mutu(rid, {"color_result": "tolak"}, {"held": True, "reason": "Warna turun", "by": "Nina", "at": pk.now_iso()}, UJI)
        else:
            await rh.pasang(rid, p, "Sobek di tengah" if p == rh.QC else "Kena air di rak", UJI, "SPK-1" if p == rh.QC else "")
    return rid


@pytest.mark.parametrize("keadaan", ["di rak", "diambil"])
@pytest.mark.parametrize("siapa,pemilik,sisa", [
    ("kepala gudang", (rh.MD, rh.QC), [rh.MD, rh.QC]), ("gudang dan MD", (rh.MD, rh.QC), [rh.QC]), ("pelepas tahanan", (rh.MD, rh.QC), []),
    ("kepala gudang", (rh.MD, rh.GUDANG), [rh.MD]), ("kepala gudang", (rh.QC, rh.GUDANG), [rh.QC]), ("kepala gudang", (rh.MD, rh.QC, rh.GUDANG), [rh.MD, rh.QC])])
async def test_yang_lepas_hanya_tahanan_yang_izinnya_dimiliki(klien, db, d, orang, keadaan, siapa, pemilik, sisa):
    rid = await _tahan_dua(klien, db, d, keadaan, *pemilik)
    semula = (await _roll(db, rid))["status"]
    x = await _lepas(klien, orang[siapa], rid)
    if sisa == list(pemilik):
        assert x.status_code == 400 and all(rh.PEMILIK[p] in x.text for p in sisa), x.text
    else:
        assert x.status_code == 200 and x.json()["sisa_tahanan"] == [rh.PEMILIK[p] for p in sisa], x.text
    r = await _roll(db, rid)
    assert list(rh.aktif(r)) == sisa and r["status"] == (semula if sisa or keadaan == "diambil" else "available")
    assert bool((r["inspection"] or {}).get("hold", {}).get("held") if r.get("inspection") else False) is (rh.MD in sisa)


@pytest.mark.parametrize("pemilik", [rh.QC, rh.GUDANG, rh.TRANSFER, rh.ACAK])
async def test_satu_tahanan_di_rak_tidak_lebih_ketat(klien, db, d, orang, pemilik):
    rid = await _tahan_dua(klien, db, d, "di rak", pemilik)
    x = await _lepas(klien, orang["kepala gudang"], rid)
    assert x.status_code == 200 and x.json()["sisa_tahanan"] == [] and (await _roll(db, rid))["status"] == "available", x.text


# ── kabarnya ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _kabar(db, rid, awal):
    return [n async for n in db.notifications.find({"type": "roll_ditolak", "ref": {"$regex": f"^{awal}:.*{rid}"}}, {"_id": 0}).sort("ref", 1)]


async def test_yang_dulu_dikabari_jangan_muat_dikabari_boleh_dimuat(klien, db, d):
    _pid, so, rid = await _siap(klien, db, d, "di truk")
    assert (await _tahan(klien, d, rid)).status_code == 200
    await rh.pasang(rid, rh.QC, "Sobek di tengah", UJI, "SPK-1")
    lama = await _kabar(db, rid, "roll_ditolak_siap")
    assert len(lama) == 2 and not any(n.get("resolved_at") for n in lama)
    assert (await _lepas(klien, d["adm"], rid)).json()["sisa_tahanan"] == [rh.PEMILIK[rh.QC]]
    assert not await _kabar(db, rid, "roll_boleh_muat") and not any(n.get("resolved_at") for n in await _kabar(db, rid, "roll_ditolak_siap")), "masih ditahan QC"
    await rh.lepas(rid, [rh.QC], "Tepinya sudah dipotong", UJI, "SPK-1")
    lama, baru = await _kabar(db, rid, "roll_ditolak_siap"), await _kabar(db, rid, "roll_boleh_muat")
    assert all(n["resolved_at"] and n["read"] and n["resolved_by"] == "Lestari" for n in lama)
    kunci = ("recipient_role", "recipient_user", "warehouse_id", "entity_id", "link", "doc_id")
    assert [[n.get(k) for k in kunci] for n in baru] == [[n.get(k) for k in kunci] for n in lama], "orang yang sama"
    no = (await _roll(db, rid))["roll_no"]
    gudang, sales = next(n for n in baru if n["recipient_role"]), next(n for n in baru if n["recipient_user"])
    assert gudang["title"] == f"Roll {no} boleh dimuat lagi" and so["number"] in sales["title"] and all("Tepinya sudah dipotong" in n["body"] for n in baru)
    assert (await _tahan(klien, d, rid)).status_code == 200 and (await _lepas(klien, d["adm"], rid)).status_code == 200
    assert len(await _kabar(db, rid, "roll_boleh_muat")) == 4, "masa tahanan berikutnya dikabari lagi"


async def test_roll_yang_sudah_diganti_tidak_disuruh_dimuat(klien, db, d):
    from services import roll_ditolak_pesanan as rdp
    _pid, so, rid = await _siap(klien, db, d, "diambil")
    assert (await _tahan(klien, d, rid)).status_code == 200
    await rdp.ganti(so["id"], rid, UJI)
    assert (await _roll(db, rid))["status"] == "blocked"
    assert (await _lepas(klien, d["adm"], rid)).status_code == 200
    assert not await _kabar(db, rid, "roll_boleh_muat") and all(n["resolved_at"] for n in await _kabar(db, rid, "roll_ditolak_siap"))


async def test_server_mati_sebelum_kabarnya_terkirim(klien, db, d, monkeypatch):
    from services import roll_ditolak_pesanan as rdp
    _pid, _so, rid = await _siap(klien, db, d, "diambil")
    assert (await _tahan(klien, d, rid)).status_code == 200
    with monkeypatch.context() as m:
        async def mati(*_a, **_k):
            raise RuntimeError("server mati")
        m.setattr(rdp, "kabari_dilepas", mati)
        assert (await _lepas(klien, d["adm"], rid)).status_code == 200, "kabarnya tidak menggagalkan pelepasannya"
    assert not await _kabar(db, rid, "roll_boleh_muat")
    for _ in range(2):      # job "Barang Pending Siap"
        await rdp.susulkan()
    baru = await _kabar(db, rid, "roll_boleh_muat")
    assert len(baru) == 2 and all(ALASAN in n["body"] for n in baru), "alasannya dibaca dari riwayat rollnya"


async def test_hp_gudang_menawarkan_lepas(klien, db, d):
    from services.hp_gudang import tindakan_roll
    _pid, _so, rid = await _siap(klien, db, d, "diambil")
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    kunci = lambda r: {t["key"]: t["boleh"] for t in r}  # noqa: E731
    assert kunci(await tindakan_roll(await _roll(db, rid), admin, []))["tahan"] is True
    assert (await _tahan(klien, d, rid)).status_code == 200
    ada = kunci(await tindakan_roll(await _roll(db, rid), admin, []))
    assert ada["lepas"] is True and "tahan" not in ada
