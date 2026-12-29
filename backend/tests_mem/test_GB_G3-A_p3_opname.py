"""G3-A putaran 3 — opname selalu punya satu jalan keluar yang aman, dan memutus serta membuka kembali tidak saling
menimpa. Hitung tangan: tiap PT mulai 50 m; hasil hitungan KSC 48, Kanda 44, PT ketiga 47 (atau 38 sesudah 2 m keluar).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest

from core_utils import now_iso

p2 = import_module("test_GB_G3-A_p2_opname")
op, barang, persetujuan_lama = p2.op, p2.barang, p2.persetujuan_lama   # fixture yang sama: satu gudang, tiga PT, satu roll 50 m per PT
KSC, KANDA, CST, PTS, WH, BIN = p2.KSC, p2.KANDA, p2.CST, p2.PTS, p2.WH, p2.BIN
pytestmark = [pytest.mark.anyio, pytest.mark.usefixtures("persetujuan_lama")]
FISIK = {KSC: 48, KANDA: 44, CST: 47}
SETUJU = {"reason": "Selisih opname bulanan"}


class Mati(BaseException):
    """Proses server hilang di tengah (listrik padam, dinyalakan ulang): tidak ada penanganan galat yang sempat jalan."""


def _url(sid: str, aksi: str = "") -> str:
    return f"/api/cycle-count/sessions/{sid}" + (f"/{aksi}" if aksi else "")


async def _baca(db, sid: str) -> dict:
    return await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 0})


def _pada(sesi: dict, pt: str) -> dict:
    return next(i for i in sesi["items"] if i["owner_entity_id"] == pt)


def _jurnal_gagal(monkeypatch, pt: str):
    from services import gl_service
    return p2._gagal_sekali(monkeypatch, gl_service, "_insert_entry",
                            lambda *a, **k: pt in (k.get("entity_id"), *a) and k.get("source_type") == "cycle_count_variance")


async def _terhenti_di_ksc(klien, db, op, barang, monkeypatch) -> str:
    """Kanda sudah tuntas, KSC baru setengah (stok berubah, jurnalnya belum), PT ketiga belum disentuh."""
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    with monkeypatch.context() as mp:
        sisa = _jurnal_gagal(mp, KSC)
        r = await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU)
        assert r.status_code == 409 and sisa["n"] == 0, r.text[:300]
    s = await _baca(db, sid)
    assert [(_pada(s, e).get("adjustment") or {}).get("status") for e in (KANDA, KSC, CST)] == ["applied", "proses", None]
    return sid


async def _sisanya_per_roll(klien, op, barang: dict, sid: str, ukur: dict) -> None:
    """PP-18 (A03) — opname lama per barang yang dibuka kembali dilanjutkan per roll di sesi yang sama."""
    await p2._ok(await klien.post(_url(sid, "roll-scope"), headers=op["petugas"], json={"node_id": ""}))
    for pt, n in ukur.items():
        await p2._ok(await klien.post(_url(sid, "roll-scans"), headers=op["petugas"], json={"code": barang["no"][pt], "bin_id": BIN, "measured_qty": n}))
    await p2._ok(await klien.post(_url(sid, "submit"), headers=op["petugas"], json={}))


async def _stok_bergerak(db, barang: dict, pt: str, jadi: float) -> None:
    from services.roll_service import rebuild_balance
    await db.inventory_rolls.update_one({"id": barang["roll"][pt]}, {"$set": {"length_remaining": jadi, "updated_at": now_iso()}})
    await rebuild_balance(barang["prod"], WH, pt)


async def _akhir(db, barang: dict, akhir: dict, awal: dict) -> None:
    """Stok, saldo, mutasi, dan jurnal tiap PT tepat satu kali; `awal` = stok sesaat sebelum opname menyesuaikannya."""
    for e, sisa in akhir.items():
        beda = round(sisa - awal[e], 2)
        roll = await db.inventory_rolls.find_one({"id": barang["roll"][e]}, {"_id": 0})
        assert roll["length_remaining"] == sisa and not roll.get("opname_potong"), (e, roll["length_remaining"])
        saldo = await db.inventory_balances.find_one({"product_id": barang["prod"], "warehouse_id": WH, "owner_entity_id": e}, {"_id": 0})
        assert float(saldo["on_hand_qty"]) == sisa, (e, saldo["on_hand_qty"])
        mut = await db.inventory_movements.find({"product_id": barang["prod"], "owner_entity_id": e}, {"_id": 0}).to_list(None)
        assert [m["quantity"] for m in mut] == ([beda] if beda else []), (e, mut)
        je = [j for j in await db.journal_entries.find({"source_type": "cycle_count_variance", "entity_id": e}, {"_id": 0}).to_list(None)
              if barang["prod"].upper() in str(j).upper() or barang["no"][e] in str(j)]   # opname per roll menyebut nomor rollnya
        assert [sum(x["debit"] for x in j["lines"]) for j in je] == ([abs(beda) * p2.MODAL] if beda else []), (e, je)
        assert all(sum(x["debit"] for x in j["lines"]) == sum(x["credit"] for x in j["lines"]) for j in je)


# ─── Penting 2 — buka kembali tidak menyela persetujuan ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["barang", "roll"])
async def test_buka_kembali_ditahan_selama_disetujui(klien, db, op, barang, monkeypatch, cara):
    from services import stock_count_roll_service as rcs, stock_count_service as scs
    if cara == "barang":
        sid, pintu, modul, nama = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK), "approve", scs, "apply_line"
    else:
        sid, pintu, modul, nama = await p2._sesi_roll(klien, op["petugas"], barang, FISIK), "roll-finalize", rcs, "apply_scan"
    mulai, lanjut, asli = asyncio.Event(), asyncio.Event(), getattr(modul, nama)

    async def _pelan(*a, **k):
        out = await asli(*a, **k)
        mulai.set()
        await lanjut.wait()
        return out
    monkeypatch.setattr(modul, nama, _pelan)
    putus = asyncio.create_task(klien.post(_url(sid, pintu), headers=op["kepala"], json=SETUJU))
    await asyncio.wait_for(mulai.wait(), 30)
    try:
        for aksi, isi in (("reopen", {}), ("reject", {"reason": "salah hitung semua"})):
            r = await klien.post(_url(sid, aksi), headers=op["kepala"], json=isi)
            assert r.status_code == 409 and "disetujui" in r.text, (aksi, r.status_code, r.text[:300])
        s = await _baca(db, sid)
        assert s["status"] == "submitted" and s.get("saga_lock"), "kuncinya masih dipegang persetujuan"
    finally:
        lanjut.set()
        r = await putus
    assert r.status_code == 200, r.text[:300]
    s = await _baca(db, sid)
    assert s["status"] == "approved" and not s.get("saga_lock")
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})


async def test_buka_kembali_tidak_menimpa_yang_baru_diterapkan(klien, db, op, barang, monkeypatch):
    """Persetujuan berjalan lalu terhenti DI ANTARA bacaan dan tulisan "Hitung ulang": baris yang baru diterapkan tidak
    boleh hilang tandanya (akan diterapkan dua kali)."""
    from routers import cycle_count as cc
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    asli, sekali = cc.ccs.transition, {"n": 1}

    async def _sela(session_id, action, to, **kw):
        if action == "reopen" and sekali["n"]:
            sekali["n"] = 0
            with monkeypatch.context() as mp:
                _jurnal_gagal(mp, KSC)
                assert (await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU)).status_code == 409
        return await asli(session_id, action, to, **kw)
    monkeypatch.setattr(cc.ccs, "transition", _sela)
    r = await klien.post(_url(sid, "reopen"), headers=op["kepala"], json={})
    assert r.status_code == 409, r.text[:300]
    assert _pada(await _baca(db, sid), KANDA)["adjustment"]["status"] == "applied"
    await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})


async def test_pindaian_ditahan_selama_difinalisasi(klien, db, op, barang, monkeypatch):
    """Sesi per roll yang masih terbuka: roll yang dipindai selagi hasilnya diterapkan tidak boleh hilang tanpa kabar."""
    from services import stock_count_roll_service as rcs
    sid = await p2._sesi_roll(klien, op["petugas"], barang, FISIK, kirim=False)
    mulai, lanjut, asli = asyncio.Event(), asyncio.Event(), rcs.apply_scan

    async def _pelan(*a, **k):
        mulai.set()
        await lanjut.wait()
        return await asli(*a, **k)
    monkeypatch.setattr(rcs, "apply_scan", _pelan)
    putus = asyncio.create_task(klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=SETUJU))
    await asyncio.wait_for(mulai.wait(), 30)
    try:
        r = await klien.post(_url(sid, "roll-scans"), headers=op["petugas"], json={"code": "BARU-DIPINDAI", "bin_id": BIN, "measured_qty": 5})
        assert r.status_code == 409 and "disetujui" in r.text, (r.status_code, r.text[:300])
    finally:
        lanjut.set()
        r = await putus
    assert r.status_code == 200, r.text[:300]
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})


# ─── Penting 4 — selalu ada jalan keluar ────────────────────────────────────────────────────────────────────────────
async def test_terhenti_lalu_stok_bergerak_dihitung_ulang(klien, db, op, barang, monkeypatch):
    sid = await _terhenti_di_ksc(klien, db, op, barang, monkeypatch)
    await _stok_bergerak(db, barang, CST, 40)
    r = await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU)
    assert r.status_code == 409 and "Hitung ulang" in r.text and "50→40" in r.text, r.text[:400]
    r = await klien.post(_url(sid, "reject"), headers=op["kepala"], json={"reason": "batal saja semuanya"})
    assert r.status_code == 409 and "Setujui" in r.text and "Hitung ulang" in r.text, r.text[:400]
    j = await p2._ok(await klien.post(_url(sid, "reopen"), headers=op["kepala"], json={}))
    assert j["status"] == "open" and len(j["recount_items"]) == 1
    assert [_pada(j, e)["status"] for e in (KANDA, KSC, CST)] == ["counted", "counted", "pending"]
    assert (_pada(j, CST)["expected_qty"], _pada(j, CST)["actual_qty"]) == (40, None)
    assert _pada(j, KANDA)["adjustment"]["status"] == "applied" and _pada(j, KSC)["adjustment"]["status"] == "proses"
    # PP-18 (A03) — cara per barang sudah ditutup: sisanya dihitung per roll di sesi yang sama; yang stoknya sudah disesuaikan tetap di hasilnya
    r = await klien.patch(_url(sid, f"items/{_pada(j, CST)['id']}"), headers=op["petugas"], json={"actual_qty": 38})
    assert r.status_code == 410 and "per roll" in r.text, r.text[:300]
    await _sisanya_per_roll(klien, op, barang, sid, {KSC: 48, KANDA: 44, CST: 38})
    s = await _baca(db, sid)
    assert {i["owner_entity_id"] for i in s["items"]} == {KSC, KANDA} and [i["owner_entity_id"] for i in s["items_lama"]] == [CST]
    await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    s = await _baca(db, sid)
    assert s["status"] == "approved" and all(i["adjustment"]["status"] == "applied" for i in s["items"]), s.get("roll_exceptions")
    await _akhir(db, barang, {KSC: 48, KANDA: 44, CST: 38}, {KSC: 50, KANDA: 50, CST: 40})


async def test_pesan_menyebut_kode_rak(klien, db, op, barang):
    sid = await p2.sesi_barang(klien, op["petugas"], WH, barang["prod"], {KSC: 48}, nama="Per rak", rak=BIN, kode="OP2-01")
    await _stok_bergerak(db, barang, KSC, 45)
    r = await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU)
    assert r.status_code == 409 and "OP2-01" in r.text and BIN not in r.text, r.text[:300]


async def test_periode_tertutup_pt_yang_sudah_tuntas_tidak_menahan(klien, db, op, barang, monkeypatch):
    """Jurnal Kanda sudah terbit; periodenya ditutup sesudah itu. Sisa PT lain tetap bisa dituntaskan."""
    from pembantu import tutup_periode
    from services.book_date import tanggal_buku
    sid = await _terhenti_di_ksc(klien, db, op, barang, monkeypatch)
    c = await tutup_periode(KANDA, tanggal_buku()[:7])
    try:
        await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})


# ─── Proses mati di tengah ──────────────────────────────────────────────────────────────────────────────────────────
async def _mati_di(klien, monkeypatch, url: str, h: dict, isi: dict, pt: str) -> None:
    from services import gl_service
    asli = gl_service._insert_entry

    async def _palsu(*a, **k):
        if pt in (k.get("entity_id"), *a) and k.get("source_type") == "cycle_count_variance":
            raise Mati()
        return await asli(*a, **k)
    with monkeypatch.context() as mp:
        mp.setattr(gl_service, "_insert_entry", _palsu)
        with pytest.raises(BaseException) as e:   # noqa: PT011 — `Mati`, bisa terbungkus grup galat
            await klien.post(url, headers=h, json=isi)
        assert "Mati" in repr(e.value) or isinstance(e.value, Mati), repr(e.value)


async def _tua(db, sid: str, menit: int = 11) -> None:
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()
    s = await _baca(db, sid)
    assert s.get("saga_lock"), "proses yang mati meninggalkan kuncinya"
    ops = {f"roll_count.ops.{k}.lease.at": lalu for k, v in ((s.get("roll_count") or {}).get("ops") or {}).items() if v.get("lease")}
    await db.cycle_count_sessions.update_one({"id": sid}, {"$set": {"saga_lock.started_at": lalu, **ops}})


@pytest.mark.parametrize("lewat", ["setujui", "penyapu"])
async def test_proses_mati_per_barang_dilanjutkan(klien, db, op, barang, monkeypatch, lewat):
    from services import niat
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    await _mati_di(klien, monkeypatch, _url(sid, "approve"), op["kepala"], SETUJU, KSC)
    for aksi, isi in (("reopen", {}), ("approve", SETUJU)):   # mungkin masih berjalan: tidak disela
        assert (await klien.post(_url(sid, aksi), headers=op["kepala"], json=isi)).status_code == 409, aksi
    await _tua(db, sid)
    r = await klien.post(_url(sid, "reopen"), headers=op["kepala"], json={})
    assert r.status_code == 409 and "Setujui" in r.text, r.text[:300]
    if lewat == "setujui":
        await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    else:
        assert not (await niat.sapu())["sisa"]
    s = await _baca(db, sid)
    assert (s["status"], s.get("saga_lock"), s["approval_reason"]) == ("approved", None, SETUJU["reason"])
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})


async def test_proses_mati_lalu_stok_bergerak(klien, db, op, barang, monkeypatch):
    """Mati di tengah DAN stok barang yang belum disentuh bergerak: penyapu melepas kuncinya, orang menghitung ulang."""
    from services import niat
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    await _mati_di(klien, monkeypatch, _url(sid, "approve"), op["kepala"], SETUJU, KSC)
    await _stok_bergerak(db, barang, CST, 40)
    await _tua(db, sid)
    await niat.sapu()
    s = await _baca(db, sid)
    assert s["status"] == "submitted" and not s.get("saga_lock") and "Hitung ulang" in s["terhenti"]["sebab"], s.get("terhenti")
    await p2._ok(await klien.post(_url(sid, "reopen"), headers=op["kepala"], json={}))
    await _sisanya_per_roll(klien, op, barang, sid, {KSC: 48, KANDA: 44, CST: 38})
    await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    await _akhir(db, barang, {KSC: 48, KANDA: 44, CST: 38}, {KSC: 50, KANDA: 50, CST: 40})


@pytest.mark.parametrize("lewat", ["finalisasi", "penyapu"])
async def test_proses_mati_per_roll_dilanjutkan(klien, db, op, barang, monkeypatch, lewat):
    from services import niat
    sid = await p2._sesi_roll(klien, op["petugas"], barang, FISIK)
    await _mati_di(klien, monkeypatch, _url(sid, "roll-finalize"), op["kepala"], SETUJU, KSC)
    await _tua(db, sid)
    if lewat == "finalisasi":
        await p2._ok(await klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=SETUJU))
    else:
        assert not (await niat.sapu())["sisa"]
    s = await _baca(db, sid)
    assert (s["status"], s.get("saga_lock")) == ("approved", None)
    await p2._periksa_tuntas(db, barang, FISIK)


async def test_hitung_ulang_per_roll_tidak_melepas_kunci_di_tengah(klien, db, op, barang):
    """Roll berubah sesudah dipindai → sesi yang sudah dikirim terbuka lagi untuk roll itu saja, sekali tulis."""
    sid = await p2._sesi_roll(klien, op["petugas"], barang, FISIK)
    await _stok_bergerak(db, barang, CST, 40)
    j = await p2._ok(await klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=SETUJU))
    assert j["status"] == "open" and j["recount"] == [barang["no"][CST]]
    s = await _baca(db, sid)
    assert s["status"] == "open" and not s.get("saga_lock")
    await p2._ok(await klien.post(_url(sid, "roll-scans"), headers=op["petugas"], json={"code": barang["no"][CST], "bin_id": BIN, "measured_qty": 38}))
    await p2._ok(await klien.post(_url(sid, "submit"), headers=op["petugas"], json={}))
    j = await p2._ok(await klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=SETUJU))
    assert j["status"] == "approved"
    await _akhir(db, barang, {KSC: 48, KANDA: 44, CST: 38}, {KSC: 50, KANDA: 50, CST: 40})


# ─── Butir kecil ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_dua_roll_temuan_tombol_yang_sama_melanjutkan(klien, db, op, barang, monkeypatch):
    from services import stock_count_roll_service as rcs
    h = op["petugas"]
    sid = await p2._sesi_roll(klien, h, barang, {e: 50 for e in PTS}, kirim=False)
    pindai = [(await p2._ok(await klien.post(_url(sid, "roll-scans"), headers=h, json={
        "code": f"TANPA-LABEL-{n}-{barang['prod']}", "bin_id": BIN, "measured_qty": n})))["scan"] for n in (11, 12)]
    isi = {"reason": "Roll tanpa label", "new_rolls": [
        {"scan_id": s["id"], "product_id": barang["prod"], "owner_entity_id": KANDA, "qty": s["measured_qty"]} for s in pindai]}
    with monkeypatch.context() as mp:
        sisa = p2._gagal_sekali(mp, rcs, "create_found_roll", lambda session, ln, *a, **k: ln["id"] == pindai[1]["id"])
        r = await klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=isi)
        assert r.status_code == 409 and sisa["n"] == 0, r.text[:300]
    j = await p2._ok(await klien.post(_url(sid, "roll-finalize"), headers=op["kepala"], json=isi))
    assert j["status"] == "approved", j.get("message")
    baru = await db.inventory_rolls.find({"product_id": barang["prod"], "owner_entity_id": KANDA, "id": {"$ne": barang["roll"][KANDA]}}, {"_id": 0}).to_list(None)
    assert sorted(r["length_remaining"] for r in baru) == [11, 12]
    asing = {**isi, "new_rolls": [{**isi["new_rolls"][0], "scan_id": "tidak-ada"}]}
    dua = await p2._sesi_roll(klien, h, barang, {e: 50 for e in PTS}, kirim=False)
    assert (await klien.post(_url(dua, "roll-finalize"), headers=op["kepala"], json=asing)).status_code == 400


async def test_hitungan_pt_lain_tidak_bisa_diubah(klien, db, op, barang):
    """Sejak A03 yang dihitung adalah rollnya: pindaian PT lain tidak bisa dibuang, yang PT sendiri bisa."""
    sid = await p2._sesi_roll(klien, op["petugas"], barang, FISIK, kirim=False)
    baris = {x["owner_entity_id"]: x["id"] for x in (await _baca(db, sid))["roll_count"]["scans"]}
    for h in (op["dua_pt"], op["dua_pt_ksc"]):
        r = await klien.post(_url(sid, f"roll-scans/{baris[CST]}/hapus"), headers=h, json={})
        assert r.status_code == 404, (r.status_code, r.text[:200])
    await p2._ok(await klien.post(_url(sid, f"roll-scans/{baris[KSC]}/hapus"), headers=op["dua_pt"], json={}))
    assert (await klien.post(_url(sid, "roll-scans/tidak-ada/hapus"), headers=op["petugas"], json={})).status_code == 404
    assert {x["owner_entity_id"] for x in (await _baca(db, sid))["roll_count"]["scans"]} == {KANDA, CST}


async def test_pindaian_pt_lain_tidak_terbuka_dan_tidak_terganti(klien, db, op, barang):
    sid = await p2._sesi_roll(klien, op["petugas"], barang, FISIK, kirim=False)
    awal = next(s for s in (await _baca(db, sid))["roll_count"]["scans"] if s["owner_entity_id"] == CST)
    kirim = {"code": barang["no"][CST], "bin_id": BIN, "measured_qty": 1}
    r = await p2._ok(await klien.post(_url(sid, "roll-scans"), headers=op["dua_pt"], json=kirim))
    assert r["duplicate"] and CST not in str(r) and barang["roll"][CST] not in str(r), r
    await db.cycle_count_sessions.update_one({"id": sid, "roll_count.scans.id": awal["id"]}, {"$set": {"roll_count.scans.$.adjustment": {"status": "recount"}}})
    await p2._ok(await klien.post(_url(sid, "roll-scans"), headers=op["dua_pt"], json=kirim))
    kini = next(s for s in (await _baca(db, sid))["roll_count"]["scans"] if s["id"] == awal["id"])
    assert (kini["measured_qty"], kini["owner_entity_id"]) == (47, CST)


async def test_pesan_terhenti_tanpa_bahasa_mesin(klien, db, op, barang, monkeypatch):
    from services import gl_service
    sid = await p2._sesi_barang(klien, op["petugas"], barang["prod"], FISIK)
    asli = gl_service._insert_entry
    for galat, tampil in ((RuntimeError("E11000 duplicate key error collection: x"), ""),
                          (gl_service.ClosedPeriodError("Periode Desember sudah ditutup."), "Periode Desember sudah ditutup.")):
        async def _palsu(*a, **k):
            if k.get("source_type") == "cycle_count_variance":
                raise galat
            return await asli(*a, **k)
        with monkeypatch.context() as mp:
            mp.setattr(gl_service, "_insert_entry", _palsu)
            r = await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU)
        assert r.status_code == 409 and "tombol yang sama" in r.text and "E11000" not in r.text, r.text[:300]
        sebab = (await _baca(db, sid))["terhenti"]["sebab"]
        assert "E11000" not in sebab and (tampil in sebab and tampil in r.text if tampil else True), sebab
    await p2._ok(await klien.post(_url(sid, "approve"), headers=op["kepala"], json=SETUJU))
    await _akhir(db, barang, FISIK, {e: 50 for e in PTS})
