"""G3-C putaran 5 — roll yang sedang ditahan siapa pun tidak pernah masuk pesanan, dan roll yang sudah dipegang pesanan lalu
ditolak MD Quality atau gagal QC tidak berangkat diam-diam.

Hitungan tangan (roll 50 m semua):
  pesanan 100 memegang R1+R2, R3 bebas, R1 ditolak      → pesanan memegang R2+R3, R1 Ditahan, sales dan gudang satu kabar;
  sama, tanpa R3                                         → 50 dicadangkan, 50 Pending;
  R1 sudah dipindai                                      → tidak berubah sampai gudang menekan Ganti roll; surat jalan ditolak;
  R1 dikirim dengan alasan oleh yang berizin             → surat jalan terbit; tolakan baru sesudah izinnya menggugurkan izin itu;
  R1 sudah di surat jalan                                → tidak ada yang diubah, sales dan MD Quality dikabari.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_prn import larik_tapis
from services import roll_hold_service as rh
from services import roll_state as rs
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, ambil_semua, barang, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio
UJI = {"id": "usr_g3cd", "name": "Lestari"}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_tapis():
        yield


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return {**await pk.buat_dunia(db, akun, sesi, kepala_admin), "h_md": await sesi(await akun("md_quality", entitas=(KSC,)))}


async def tolak(rid: str, alasan: str = "Warna turun") -> None:
    await rh.tulis_mutu(rid, {"color_result": "tolak"}, {"held": True, "reason": alasan, "by": "Lestari", "at": now_iso()}, UJI)


async def rolls(db, pid: str) -> list:
    return [r async for r in db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1)]


async def satu(db, rid: str) -> dict:
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def dipegang(db, oid: str) -> set:
    return {r["id"] async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": oid}, {"length_reservations.ref.id": oid}]}, {"_id": 0, "id": 1})}


async def kabar(db, awal: str, rid: str = "") -> list:
    return [n async for n in db.notifications.find({"type": "roll_ditolak", "ref": {"$regex": f"^{awal}"}, **({"ref": {"$regex": f"^{awal}.*{rid}"}} if rid else {})}, {"_id": 0})]


def angka(so: dict) -> tuple:
    it = so["items"][0]
    buka = round(sum(b["backorder_qty"] for b in so.get("backorders") or [] if b.get("status") != "fulfilled"), 2)
    dipakai = round(sum(a["quantity"] for a in so.get("allocations") or []), 2)
    assert abs(float(it.get("backorder_qty") or 0) - buka) < 0.01, "baris pesanan dan daftar Pending sama"
    return dipakai, buka


async def cocok(db, pid: str) -> None:
    """Saldo gudang = jumlah roll menurut status."""
    per: dict = {}
    for r in await rolls(db, pid):
        per[r["status"]] = per.get(r["status"], 0) + float(r["length_remaining"]) - float(r.get("length_reserved") or 0)
    b = await db.inventory_balances.find_one({"product_id": pid}, {"_id": 0}) or {}
    assert (round(b.get("available_qty") or 0, 2), round(b.get("blocked_qty") or 0, 2)) == (round(per.get("available", 0), 2), round(per.get("blocked", 0), 2))


# ── butir 1: satu syarat untuk semua pengambil ──────────────────────────────────────────────────────────────────────
TAHAN = {"md": {"inspection": {"hold": {"held": True, "reason": "Warna turun"}}, "tahanan_aktif": ["md_quality"], "tahanan_rev": 1},
         "qc": {"tahanan": {"qc": {"reason": "QC 4-point GAGAL"}}, "tahanan_aktif": ["qc"], "tahanan_rev": 1}}


async def _tertinggal(db, d, siapa: str, **kw) -> tuple:
    """Roll yang masih tercatat Tersedia padahal bertahanan (keadaan yang ditemukan peninjau; ditulis langsung ke data)."""
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, "Kain Tertahan", rol=(50,))
    r, = await rolls(db, pid)
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {**TAHAN[siapa], **kw}})
    await rebuild_balance(pid, d["wid"], KSC)
    return pid, r["id"]


@pytest.mark.parametrize("siapa", ["md", "qc"])
@pytest.mark.parametrize("sisihan", [False, True])
async def test_pesanan_tidak_mendapat_roll_yang_ditahan(klien, db, d, siapa, sisihan):
    toko = d["toko"][KSC]["id"]
    pid, rid = await _tertinggal(db, d, siapa, **({"earmarked_for": {"type": "customer", "id": toko, "name": "Toko Sinar"}} if sisihan else {}))
    r = await pk.buat(klien, d, [(pid, 50)], allow_backorder=True)
    assert r.status_code == 200, r.text
    assert angka(await so_kini(db, r.json()["id"])) == (0, 50) and await dipegang(db, r.json()["id"]) == set()
    from services.backorder_service import auto_fulfill_backorders
    await auto_fulfill_backorders(pid, KSC)
    assert (await satu(db, rid)).get("reserved_ref") is None, "pengisian Pending juga tidak mengambilnya"


async def _galat(kerja) -> bool:
    try:
        return not await kerja
    except (HTTPException, ValueError, RuntimeError):
        return True


async def test_pengambil_lain_memakai_syarat_yang_sama(klien, db, d):
    from services import makloon_issue_rolls as mi, makloon_roll_lock as mk, manual_issue_service as bkl, roll_service as rol, sample_sale_service as ss
    pid, rid = await _tertinggal(db, d, "md")
    r = await satu(db, rid)
    assert await rs.transition(rid, "reserved", from_="available", reason="uji") == 0, "mesin status menolak"
    for nama, kerja in {
        "roll pilihan": rol.reserve_specific_rolls([{"roll_id": rid, "take_qty": 0}], {"type": "sales_order", "id": "so_uji"}, pid),
        "potong": rol.reserve_specific_rolls([{"roll_id": rid, "take_qty": 20}], {"type": "sales_order", "id": "so_uji"}, pid),
        "antar-PT": rol.reserve_rolls_for_transfer(pid, KSC, 50, "ict_uji"), "antar-PT roll pilihan": rol.reserve_rolls_for_transfer(pid, KSC, 50, "ict_uji", roll_ids=[rid]),
        "antar gudang": rol.reserve_rolls_for_wh_transfer(pid, d["wid"], KSC, 50, "trf_uji"), "sample": ss.suggest_roll(pid, 1.0, [KSC]),
        "makloon": mk.candidates({"product_id": pid, "owner_entity_id": KSC})}.items():
        assert await _galat(kerja), nama
        kini = await satu(db, rid)
        assert (kini["status"], kini.get("length_reserved") or 0, kini.get("reserved_ref")) == ("available", 0, None), nama
    assert "ditahan" in (await bkl.alasan_tidak_tersedia(r) or "").lower() and "ditahan" in mi.block_reason(r, product_id=pid, warehouse_id=d["wid"], owner_entity_id=KSC)[1].lower()
    t = await klien.post(f"/api/inventory/rolls/{rid}/earmark", headers=d["adm"], json={"ref_type": "customer", "ref_id": d["toko"][KSC]["id"]})
    assert t.status_code == 409 and "ditahan" in t.text


async def test_sisihan_yang_ditolak_tetap_tercatat_dan_pemiliknya_dikabari_sekali(klien, db, d):
    toko = d["toko"][KSC]["id"]
    pid = await barang(db, d, "Kain Sisihan", rol=(50,))
    r, = await rolls(db, pid)
    x = await klien.post(f"/api/inventory/rolls/{r['id']}/earmark", headers=d["adm"], json={"ref_type": "customer", "ref_id": toko})
    assert x.status_code == 200, x.text
    await tolak(r["id"])
    await rh.pasang(r["id"], rh.QC, "QC 4-point GAGAL", UJI)      # pihak kedua: bukan kabar kedua
    r = await satu(db, r["id"])
    assert r["status"] == "blocked" and r["earmarked_for"]["id"] == toko
    n, = await kabar(db, "sisihan_ditolak", r["id"])
    assert n["recipient_user"] == d["sales"]["id"] and "ditolak MD Quality" in n["title"]
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False, allow_backorder=True)
    assert angka(so) == (0, 50), "toko pemilik sisihannya pun belum bisa mengambil"
    await rh.lepas(r["id"], [rh.MD, rh.QC], "Warna diterima", UJI)
    assert await dipegang(db, so["id"]) == {r["id"]} and angka(await so_kini(db, so["id"])) == (50, 0), "begitu lepas, ditawarkan ke pesanan toko itu"


# ── butir 2A: belum disiapkan gudang ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jadi", [True, False])
@pytest.mark.parametrize("siapa", ["md", "qc"])
async def test_roll_yang_belum_disiapkan_langsung_diganti(klien, db, d, jadi, siapa):
    pid = await barang(db, d, "Kain Ganti", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)], jadi=jadi)
    r1, r2 = [e["roll_id"] for a in so["allocations"] for e in a["rolls"]]
    if siapa == "md":
        await tolak(r1)
    else:
        await rh.pasang(r1, rh.QC, "QC 4-point GAGAL", UJI)
    kini, r3 = await so_kini(db, so["id"]), next(r["id"] for r in await rolls(db, pid) if r["id"] not in (r1, r2))
    assert await dipegang(db, so["id"]) == {r2, r3} and angka(kini) == (100, 0) and kini["status"] == so["status"]
    assert {e["roll_id"] for a in kini["allocations"] for e in a["rolls"]} == {r2, r3}
    r = await satu(db, r1)
    assert r["status"] == "blocked" and not r.get("reserved_ref")
    assert sum(t["quantity"] for t in await tugas(db, so["id"])) == (100 if jadi else 0)
    e, = kini["roll_ditolak"]
    assert e["kabar"] and e["pending"] == 0 and [x["roll_id"] for x in e["ganti"]] == [r3]
    ks = await kabar(db, f"roll_ditolak:{e['id']}")
    assert sorted(bool(n.get("recipient_user")) for n in ks) == [False, True], "satu untuk sales, satu untuk gudang"
    await rh.pasang(r1, rh.GUDANG, "Ditaruh di rak karantina", UJI)
    assert len(await kabar(db, f"roll_ditolak:{e['id']}")) == 2 and len((await so_kini(db, so["id"]))["roll_ditolak"]) == 1
    await cocok(db, pid)


async def test_tanpa_pengganti_menjadi_pending_lalu_terisi_saat_barang_datang(klien, db, d):
    from services.backorder_service import auto_fulfill_backorders
    pid = await barang(db, d, "Kain Habis", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 100)])
    r1 = so["allocations"][0]["rolls"][0]["roll_id"]
    await tolak(r1)
    kini = await so_kini(db, so["id"])
    assert angka(kini) == (50, 50) and kini["has_backorder"] and kini["roll_ditolak"][0]["pending"] == 50
    assert sum(t["quantity"] for t in await tugas(db, so["id"])) == 50
    n = next(n for n in await kabar(db, f"roll_ditolak:{kini['roll_ditolak'][0]['id']}") if n.get("recipient_user"))
    assert "Pending" in n["title"] and "50 meter menjadi Pending" in n["body"]
    await cocok(db, pid)
    r2 = next(r for r in await rolls(db, pid) if r["id"] != r1)
    await db.inventory_rolls.insert_one({**r2, "id": pk.uid("roll"), "roll_no": f"{r2['roll_no']}-B", "status": "available", "reserved_ref": None})
    await auto_fulfill_backorders(pid, KSC)
    assert angka(await so_kini(db, so["id"])) == (100, 0) and (await satu(db, r1))["status"] == "blocked"


async def test_semua_rollnya_ditolak_sebelum_disetujui_menunggu_stok(klien, db, d):
    pid = await barang(db, d, "Kain Semua Ditolak", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)], jadi=False)
    assert so["status"] == "reserved"
    await tolak(so["allocations"][0]["rolls"][0]["roll_id"])
    kini = await so_kini(db, so["id"])
    assert angka(kini) == (0, 50) and kini["status"] == "waiting_stock" and kini["allocations"] == []


async def test_bagian_yang_menunggu_dipotong_ikut_diganti(klien, db, d):
    from services import roll_service as rol
    pid = await barang(db, d, "Kain Potong", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 30)])
    r1, = await dipegang(db, so["id"])
    rsv = (await satu(db, r1))["length_reservations"][0]["id"]
    await tolak(r1)
    r2, = await dipegang(db, so["id"])
    assert r2 != r1 and angka(await so_kini(db, so["id"])) == (30, 0) and (await satu(db, r1))["length_reserved"] == 0
    with pytest.raises(HTTPException):
        await rol.confirm_cut(r1, rsv, 30, actor="Uji")
    await cocok(db, pid)


async def test_induk_yang_ditahan_tidak_dipotong(klien, db, d):
    """Tahanan yang sudah tercatat tetapi pesanannya belum sempat diurus: gudang tidak bisa memotongnya."""
    from services import roll_service as rol
    pid = await barang(db, d, "Kain Induk Ditahan", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 30)])
    r1, = await dipegang(db, so["id"])
    await db.inventory_rolls.update_one({"id": r1}, {"$set": TAHAN["md"]})
    with pytest.raises(HTTPException) as e:
        await rol.confirm_cut(r1, (await satu(db, r1))["length_reservations"][0]["id"], 30, actor="Uji")
    assert e.value.status_code == 409 and "ditahan" in str(e.value.detail)
    assert (await satu(db, r1))["length_remaining"] == 50


async def test_pesanan_yang_sedang_dikunci_diurus_begitu_kuncinya_lepas(klien, db, d, monkeypatch):
    from services import kunci_pesanan as kp, roll_ditolak_pesanan as rdt
    monkeypatch.setattr(rdt, "TUNGGU", 0)
    pid = await barang(db, d, "Kain Terkunci", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 50)])
    r1, = await dipegang(db, so["id"])
    import asyncio
    pegang, lepas = asyncio.Event(), asyncio.Event()

    async def orang():
        async with kp.kunci_pesanan(so["id"], "ubah pesanan"):
            pegang.set()
            await lepas.wait()
    t = asyncio.create_task(orang())
    await pegang.wait()
    await rh.tulis_mutu(r1, {"color_result": "tolak"}, {"held": True, "reason": "Warna turun", "at": now_iso()}, UJI)
    if (await so_kini(db, so["id"])).get("roll_ditolak"):
        pytest.fail("pesanan yang dikunci orang tidak boleh diubah")
    lepas.set()
    await t
    assert await dipegang(db, so["id"]) == {next(r["id"] for r in await rolls(db, pid) if r["id"] != r1)}
    assert (await satu(db, r1))["status"] == "blocked" and rdt.TUNDA not in await so_kini(db, so["id"])


@pytest.mark.parametrize("titik", ["simpan", "lepas", "tugas", "isi"])
async def test_server_mati_di_tengah_diteruskan(klien, db, d, monkeypatch, titik):
    from services import niat, roll_ditolak_pesanan as rdt
    pid = await barang(db, d, f"Kain Mati {titik}", rol=(50, 50, 50))
    so = await pesan(klien, db, d, [(pid, 100)])
    r1 = so["allocations"][0]["rolls"][0]["roll_id"]

    async def mati(*_a, **_k):
        raise RuntimeError("server mati")
    with monkeypatch.context() as m:
        m.setattr(rdt, {"simpan": "_jalankan", "lepas": "_lepas_roll", "tugas": "_sesuaikan_tugas", "isi": "tuntaskan"}[titik], mati)
        await tolak(r1)
    assert rs.ditahan(await satu(db, r1)), "tolakannya sendiri tetap tersimpan"
    await db.sales_orders.update_many({"id": so["id"], "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": "2020-01-01T00:00:00+00:00"}})
    macet = await so_kini(db, so["id"])
    if macet.get("saga_lock"):
        assert macet["saga_lock"]["niat"]["entri"]["roll_id"] == r1 and "roll_ditolak" in niat.PELANJUT_KUNCI
        await rdt.lanjutkan(macet, UJI)
    await rdt.susulkan()
    kini = await so_kini(db, so["id"])
    assert angka(kini) == (100, 0) and not kini.get("saga_lock") and len(kini["roll_ditolak"]) == 1 and kini["roll_ditolak"][0]["kabar"]
    assert r1 not in await dipegang(db, so["id"]) and (await satu(db, r1))["status"] == "blocked"
    assert sum(t["quantity"] for t in await tugas(db, so["id"])) == 100
    assert len(await kabar(db, f"roll_ditolak:{kini['roll_ditolak'][0]['id']}")) == 2
    await cocok(db, pid)


# ── butir 2B: sudah disiapkan, belum berangkat ──────────────────────────────────────────────────────────────────────
async def _siap(klien, db, d, rol=(50, 50, 50), qty=100) -> tuple:
    pid = await barang(db, d, "Kain Siap", rol=rol)
    so = await pesan(klien, db, d, [(pid, qty)])
    await ambil_semua(klien, db, d, so["id"])
    return pid, so, so["allocations"][0]["rolls"][0]["roll_id"]


async def _kirim(klien, d, oid: str, pj: str = ""):
    return await pk.kirim_muatan(klien, d, oid, pj=pj)


async def test_roll_yang_sudah_disiapkan_bertanda_dan_surat_jalannya_tertahan(klien, db, d):
    pid, so, r1 = await _siap(klien, db, d)
    await tolak(r1)
    kini, r = await so_kini(db, so["id"]), await satu(db, r1)
    assert angka(kini) == (100, 0) and r["reserved_ref"]["id"] == so["id"] and not kini.get("roll_ditolak"), "belum ada yang dipindah"
    ks = await kabar(db, "roll_ditolak_siap", r1)
    assert sorted(bool(n.get("recipient_user")) for n in ks) == [False, True]
    t, = await tugas(db, so["id"])
    daftar = (await klien.get(f"/api/outbound/tasks/{t['id']}/pick-list", headers=d["h_gdg"])).json()["rolls"]
    assert {x["id"]: (x["ditolak"] or {}).get("label") for x in daftar}[r1] == "Ditolak MD Quality" and sum(bool(x["ditolak"]) for x in daftar) == 1
    muat = (await klien.get(f"/api/outbound/so/{so['id']}/loading-check", headers=d["h_gdg"], params={"warehouse_id": d["wid"]})).json()["ditolak"]
    assert [(x["roll_id"], x["label"], x["alasan"], x["izin"]) for x in muat] == [(r1, "Ditolak MD Quality", "Warna turun", None)]
    jalan = await _kirim(klien, d, so["id"])
    assert jalan.status_code == 409 and jalan.json()["detail"]["code"] == "ROLL_DITOLAK" and r["roll_no"] in jalan.text, jalan.text
    jalan = await klien.post(f"/api/outbound/tasks/{t['id']}/dispatch", headers=d["h_gdg"])
    assert jalan.status_code in (404, 405, 410), "PP-03 (A08): kirim per barang ditutup"
    from services.roll_service import ship_order_rolls
    with pytest.raises(HTTPException) as e:                # penentu terakhir, di tulisan rollnya
        await ship_order_rolls(so["id"], pid, d["wid"], 50, roll_ids=[r1])
    assert e.value.status_code == 409
    assert await sj(db, so["id"]) == [] and (await satu(db, r1))["status"] == r["status"]


async def test_ganti_roll_yang_sudah_disiapkan_lalu_berangkat(klien, db, d):
    pid, so, r1 = await _siap(klien, db, d)
    await tolak(r1)
    x = await klien.post(f"/api/outbound/so/{so['id']}/roll/{r1}/ganti", headers=d["h_gdg"])
    assert x.status_code == 200 and x.json()["pending"] == 0 and len(x.json()["ganti"]) == 1, x.text
    r = await satu(db, r1)
    assert r["status"] == "blocked" and not r.get("reserved_ref") and r["return_to_rack"]["order_id"] == so["id"]
    assert angka(await so_kini(db, so["id"])) == (100, 0)
    ts = await tugas(db, so["id"])
    assert (sum(t["quantity"] for t in ts), sum(t["picked_qty"] for t in ts)) == (100, 50)
    lama = [e for t in ts for e in t.get("scan_log") or [] if e.get("roll_id") == r1]
    assert [e["scan_type"] for e in lama] == ["pick_batal"] and lama[0]["batal_oleh"], "pindaian lamanya tetap terbaca"
    lagi = await klien.post(f"/api/outbound/so/{so['id']}/roll/{r1}/ganti", headers=d["h_gdg"])
    assert lagi.status_code == 409
    r3 = x.json()["ganti"][0]["roll_id"]
    sebut = {t["quantity"] - t["picked_qty"]: {y["id"] for y in (await klien.get(f"/api/outbound/tasks/{t['id']}/pick-list", headers=d["h_gdg"])).json()["rolls"]} for t in ts}
    assert sebut == {0: await dipegang(db, so["id"]) - {r3}, 50: {r3}}, "tiap tugas hanya menyebut rollnya sendiri"
    t = next(t for t in ts if t["picked_qty"] < t["quantity"])
    p = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": r3})
    assert p.status_code == 200, p.text
    k = await _kirim(klien, d, so["id"])
    assert k.status_code == 200, k.text
    assert r1 not in {e["roll_id"] for s in await sj(db, so["id"]) for e in s["rolls"]} and sum(s["qty"] for s in await sj(db, so["id"])) == 100
    assert (await satu(db, r1))["status"] == "blocked"
    await cocok(db, pid)


async def test_dikirim_dengan_alasan_oleh_yang_berizin(klien, db, d):
    _pid, so, r1 = await _siap(klien, db, d)
    await tolak(r1)
    alamat, isi = f"/api/outbound/so/{so['id']}/roll/{r1}/izin-kirim", {"reason": "Toko menerima warna ini lewat telepon"}
    assert (await klien.post(alamat, headers=d["h_gdg"], json=isi)).status_code == 403, "gudang tidak berizin melepas tahanan MD Quality"
    assert (await klien.post(alamat, headers=d["adm"], json={"reason": "ok"})).status_code == 400
    x = await klien.post(alamat, headers=d["adm"], json=isi)
    assert x.status_code == 200 and x.json()["izin"]["reason"] == isi["reason"], x.text
    assert rs.ditahan(await satu(db, r1)), "tahanannya tidak dilepas"
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    pj = (await pk.susun_truk(klien, d, so["id"], r))["id"]      # satu pengiriman yang sama, ditekan sebelum dan sesudah izin barunya
    await rh.pasang(r1, rh.QC, "QC 4-point GAGAL", UJI)
    x = await _kirim(klien, d, so["id"], pj)
    assert x.status_code == 409 and "ROLL_DITOLAK" in x.text and await sj(db, so["id"]) == [], "tolakan baru sesudah izinnya: izin lama gugur"
    assert (await klien.post(alamat, headers=d["adm"], json=isi)).status_code == 200
    k = await _kirim(klien, d, so["id"], pj)
    assert k.status_code == 200, k.text
    assert r1 in {e["roll_id"] for s in await sj(db, so["id"]) for e in s["rolls"]}
    catatan = await db.audit_logs.find_one({"action": "roll_ditolak_diizinkan_kirim", "entity_id": r1}) or await db.audit_logs.find_one({"action": "roll_ditolak_diizinkan_kirim"})
    assert catatan and isi["reason"] in str(catatan)


async def test_roll_ditolak_tidak_bisa_dipindai(klien, db, d):
    pid = await barang(db, d, "Kain Dipindai", rol=(50,))
    so = await pesan(klien, db, d, [(pid, 50)])
    r1, = await dipegang(db, so["id"])
    await db.inventory_rolls.update_one({"id": r1}, {"$set": TAHAN["md"]})     # tolakannya tercatat, pesanannya belum sempat diurus
    t, = await tugas(db, so["id"])
    x = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": r1})
    assert x.status_code == 409 and "Ditolak MD Quality" in x.text, x.text


async def test_surat_jalan_per_armada_juga_tertahan(klien, db, d):
    _pid, so, r1 = await _siap(klien, db, d)
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, pk.armada(d), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    await tolak(r1)
    x = await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)
    assert "Ditolak MD Quality" in x.text and await sj(db, so["id"]) == [], x.text


# ── butir 2C: sudah berangkat ───────────────────────────────────────────────────────────────────────────────────────
async def test_yang_sudah_berangkat_hanya_dikabarkan(klien, db, d):
    _pid, so, r1 = await _siap(klien, db, d)
    assert (await _kirim(klien, d, so["id"])).status_code == 200
    semula = await satu(db, r1)
    await tolak(r1)
    kini = await satu(db, r1)
    assert kini["status"] == semula["status"] == "in_transit_sales" and kini["reserved_ref"] == semula["reserved_ref"]
    assert not (await so_kini(db, so["id"])).get("roll_ditolak")
    ks = await kabar(db, "roll_ditolak_berangkat", r1)
    assert {n.get("recipient_role") or n.get("recipient_user") for n in ks} == {d["sales"]["id"], "md_quality", "warehouse_admin"}, "surat jalannya terbit, truknya belum tercatat jalan"
    s, = await sj(db, so["id"])
    muatan = (await klien.get("/api/shipments/loads", headers=d["h_gdg"], params={"order_id": so["id"]})).json()
    assert [x["label"] for x in muatan[0]["ditolak"]] == ["Ditolak MD Quality"] and s["shipment_no"] in ks[0]["body"]


# ── butir 3: salin roll ─────────────────────────────────────────────────────────────────────────────────────────────
async def test_tolakan_di_antara_baca_dan_salin_ikut_ke_potongan(db, d):
    from services import roll_service as rol
    pid = await barang(db, d, "Kain Belah", rol=(50,))
    r, = await rolls(db, pid)
    await tolak(r["id"])                                   # `r` = bacaan sebelum tolakannya
    anak = await rol.insert_child_roll({**r, "id": pk.uid("roll"), "roll_no": f"{r['roll_no']}-P", "length_remaining": 10, "length_initial": 10}, r)
    anak = await satu(db, anak["id"])
    assert anak["status"] == "blocked" and anak["inspection"]["hold"]["held"]


async def test_potongan_dari_roll_yang_kemudian_ditolak_ikut_ditahan_dan_diganti(klien, db, d):
    from services import roll_service as rol
    pid = await barang(db, d, "Kain Sudah Dipotong", rol=(50, 50))
    so = await pesan(klien, db, d, [(pid, 30)])
    r1, = await dipegang(db, so["id"])
    await rol.confirm_cut(r1, (await satu(db, r1))["length_reservations"][0]["id"], 30, actor="Uji")
    anak = await db.inventory_rolls.find_one({"parent_roll_id": r1}, {"_id": 0})
    assert await dipegang(db, so["id"]) == {anak["id"]}
    await rh.pasang(r1, rh.QC, "QC 4-point GAGAL", UJI)
    assert not rs.ditahan(await satu(db, anak["id"])), "cacat di roll asal belum tentu ada di potongannya"
    await tolak(r1)
    assert (await satu(db, anak["id"]))["status"] == "blocked" and anak["id"] not in await dipegang(db, so["id"])
    assert angka(await so_kini(db, so["id"])) == (30, 0)
    await rh.lepas(r1, [rh.MD], "Warna diterima", UJI)
    assert (await satu(db, anak["id"]))["status"] == "available" and (await satu(db, r1))["status"] == "blocked", "satu putusan untuk kain yang sama"
    await cocok(db, pid)


async def _celup(db, d, monkeypatch, kapan: str) -> tuple:
    """Celup ulang ke barang lain, dengan tolakan MD Quality masuk tepat sebelum atau sesudah roll asalnya ditutup."""
    from services import repair_order_service as ro
    asal, tujuan = await barang(db, d, "Kain Pudar", rol=(50,)), await barang(db, d, "Kain Navy", rol=())
    r, = await rolls(db, asal)
    dok = await ro.create({"kind": "celup_ulang", "roll_ids": [r["id"]], "target_product_id": tujuan, "target_color": "Navy"}, UJI, KSC)
    await ro.send(dok["id"], UJI)
    asli, sudah = rs.transition, []

    async def sela(rid, ke, **kw):
        kena = rid == r["id"] and ke == "consumed" and not sudah
        if kena and kapan == "sebelum":
            sudah.append(1)
            await tolak(rid)
        hasil = await asli(rid, ke, **kw)
        if kena and kapan == "sesudah" and hasil:
            sudah.append(1)
            await tolak(rid)
        return hasil
    monkeypatch.setattr(rs, "transition", sela)
    await ro.receive(dok["id"], {"lines": [{"roll_id": r["id"], "qty_out": 49, "grade": "A"}]}, UJI)
    assert sudah
    return tujuan, r["id"]


@pytest.mark.parametrize("kapan", ["sebelum", "sesudah"])
async def test_tolakan_selagi_celup_ulang_diterima_ikut_ke_roll_hasil(db, d, monkeypatch, kapan):
    tujuan, _ = await _celup(db, d, monkeypatch, kapan)
    hasil, = await rolls(db, tujuan)
    assert hasil["status"] == "blocked" and hasil["inspection"]["hold"]["held"] and hasil["length_remaining"] == 49
    await cocok(db, tujuan)


# ── butir 4: data lama ──────────────────────────────────────────────────────────────────────────────────────────────
LAMA = {"tanpa catatan": {}, "hold sudah false": {"hold": {"held": False, "reason": "x"}},
        "md dilepas, roll tertinggal": {"hold": {"held": True, "reason": "Warna beda", "source": "inspection"}, "inspection": {"hold": {"held": False}}},
        "md tanpa inspection": {"hold": {"held": True, "reason": "Warna beda", "source": "inspection"}}}


@pytest.mark.parametrize("bentuk", list(LAMA))
async def test_roll_ditahan_apa_pun_punya_pelepas(klien, db, d, bentuk):
    pid = await barang(db, d, "Kain Lama", rol=(50,))
    r, = await rolls(db, pid)
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"status": "blocked", **LAMA[bentuk]}})
    x = await klien.post(f"/api/inventory/rolls/{r['id']}/release", headers=d["adm"], json={"note": "Sudah dicek ulang"})
    assert x.status_code == 200, x.text
    assert (await satu(db, r["id"]))["status"] == "available"


# ── butir 5: kirim perbaikan batal di tengah ────────────────────────────────────────────────────────────────────────
async def test_saldo_dibangun_ulang_saat_kirim_perbaikan_batal(db, d):
    from services import repair_order_service as ro
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, "Kain Batal Kirim", rol=(50, 50, 50))
    semua = await rolls(db, pid)
    dok = await ro.create({"kind": "perbaikan", "roll_ids": [r["id"] for r in semua]}, UJI, KSC)
    await db.inventory_rolls.update_one({"id": semua[2]["id"]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_lain"}}})
    await rebuild_balance(pid, d["wid"], KSC)
    asli = rs.transition

    async def sela(rid, ke, **kw):
        hasil = await asli(rid, ke, **kw)
        if rid == semua[1]["id"] and ke == "wip" and hasil:
            await tolak(semua[0]["id"])                    # ditolak selagi roll-roll itu tercatat keluar
        return hasil
    with pytest.MonkeyPatch.context() as m:
        m.setattr(rs, "transition", sela)
        with pytest.raises(ro.RepairError):
            await ro.send(dok["id"], UJI)
    assert [r["status"] for r in await rolls(db, pid)] == ["blocked", "available", "reserved"]
    await cocok(db, pid)
