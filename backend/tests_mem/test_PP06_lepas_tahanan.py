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
    assert rh.yang_bisa_dilepas(r, False) == [rh.GUDANG] and set(rh.yang_bisa_dilepas(r, True)) == {rh.MD, rh.GUDANG}
    kini = await rh.release_roll(r, ALASAN, UJI, False)
    assert list(rh.aktif(kini)) == [rh.MD] and kini["status"] == r["status"] and kini["reserved_ref"]["id"] == so["id"]


async def test_hp_gudang_menawarkan_lepas(klien, db, d):
    from services.hp_gudang import tindakan_roll
    _pid, _so, rid = await _siap(klien, db, d, "diambil")
    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    kunci = lambda r: {t["key"]: t["boleh"] for t in r}  # noqa: E731
    assert kunci(await tindakan_roll(await _roll(db, rid), admin, []))["tahan"] is True
    assert (await _tahan(klien, d, rid)).status_code == 200
    ada = kunci(await tindakan_roll(await _roll(db, rid), admin, []))
    assert ada["lepas"] is True and "tahan" not in ada
