"""DS-T4 — saluran SSE `/api/live`, `/api/live/status`, `/api/handheld/live` (`services/live_stream`, spec §5.4–§5.5).

`ASGITransport` baru mengembalikan jawaban setelah aliran selesai, jadi uji endpoint memakai `_stream_sambil`: GET
dijalankan sebagai task, ditunggu sampai pelanggan baru terdaftar di hub, aksi dijalankan + `bus.flush()`, ditunggu
sampai antrean pelanggan terbaca, lalu `bus.close_all("restart")` menutup aliran (atau aliran ditunggu selesai sendiri,
`tutup=False`). Uji tingkat generator memanggil `sse_events` langsung dengan detak dan cek ulang sesi yang sangat
pendek. Hub adalah singleton proses: fixture `_tanpa_sisa_pelanggan` memastikan tiap uji tidak meninggalkan pelanggan.
Berhentinya uvicorn diuji dua lapis: `Server.handle_exit` terbungkus dipanggil di proses ini, dan uvicorn sungguhan di
subproses menerima SIGTERM saat satu aliran terbuka.
"""
import asyncio
import inspect
import json
import os
import signal
import socket
import subprocess
import sys
import types
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

import sapuan_izin
from services import handheld_core, live_stream
from services.live_bus import HEARTBEAT_S, RING_MAX, bus

pytestmark = pytest.mark.anyio   # sejak koleksi: uji ber-parametrize tetap membawa parameternya (pola BTP4/BTP5)

GUDANG = "wh_uji_ds4"
BACKEND =Path(__file__).resolve().parents[1]
BYE_RESTART = {"event": "bye", "id": None, "data": {"reason": "restart"}, "komentar": None}


# ── Pembantu ────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _tanpa_sisa_pelanggan():
    awal = bus.stats()["connections"]
    yield
    assert bus.stats()["connections"] == awal, "uji meninggalkan pelanggan di hub"


async def _tunggu(syarat, batas: float = 5.0) -> None:
    sisa = int(batas / 0.005)
    while not syarat():
        sisa -= 1
        assert sisa > 0, "syarat tidak terpenuhi dalam batas waktu"
        await asyncio.sleep(0.005)


async def _stream_sambil(klien, path, headers, aksi, extra_headers=None, *, tutup=True):
    """GET aliran sebagai task → tunggu tersambung → `aksi()` + `flush` → tunggu antrean terbaca → tutup.

    `tutup=False`: aliran ditunggu berakhir sendiri (mis. `bye auth`); bila tidak berakhir dalam 5 dtk hub ditutup
    dan uji gagal. Sinyal tertunda dari langkah sebelumnya (mis. POST pembuat data uji) dibagikan dulu sebelum
    tersambung, supaya tidak ikut ke aliran."""
    await bus.flush()
    awal = bus.stats()["connections"]
    tugas = asyncio.create_task(klien.get(path, headers={**headers, **(extra_headers or {})}))
    try:
        await _tunggu(lambda: bus.stats()["connections"] > awal or tugas.done())
        if aksi is not None:
            hasil = aksi()
            if inspect.isawaitable(hasil):
                await hasil
        await bus.flush()
        await _tunggu(lambda: tugas.done() or all(s.queue.empty() for s in list(bus._subs.values())))
        if not tutup:
            await asyncio.wait_for(asyncio.shield(tugas), 5)
    finally:
        if not tugas.done():
            await bus.close_all("restart")
    return await asyncio.wait_for(tugas, 10)


async def _segera(klien, path, headers):
    """GET yang harus berakhir sendiri (mis. hanya `bye`). Regresi yang membuka aliran → gagal dalam 5 dtk, bukan
    menggantung: aliran ditutup lalu `TimeoutError` diteruskan."""
    tugas = asyncio.create_task(klien.get(path, headers=headers))
    try:
        return await asyncio.wait_for(asyncio.shield(tugas), 5)
    finally:
        if not tugas.done():
            await bus.close_all("restart")
            await asyncio.wait_for(tugas, 5)


def _urai(teks: str) -> list:
    """Teks SSE → daftar blok {event, id, data, komentar}."""
    hasil = []
    for blok in teks.split("\n\n"):
        if not blok:
            continue
        ev = {"event": None, "id": None, "data": None, "komentar": None}
        for baris in blok.split("\n"):
            if baris.startswith(":"):
                ev["komentar"] = baris[1:].strip()
            elif baris.startswith("event: "):
                ev["event"] = baris[len("event: "):]
            elif baris.startswith("id: "):
                ev["id"] = int(baris[len("id: "):])
            elif baris.startswith("data: "):
                ev["data"] = json.loads(baris[len("data: "):])
        hasil.append(ev)
    return hasil


def _jenis(evs: list) -> list:
    return [e["event"] for e in evs]


async def _kumpulkan(gen, batas: float = 5.0) -> list:
    async def _semua():
        return [c async for c in gen]
    return await asyncio.wait_for(_semua(), batas)


async def _tanpa_reauth():
    raise AssertionError("cek ulang sesi tidak diharapkan dalam uji ini")


# ── Format event ────────────────────────────────────────────────────────────
async def test_format_event():
    assert live_stream.format_event("hello", {"seq": 3, "resync": False}) == \
        'event: hello\ndata: {"seq":3,"resync":false}\n\n'
    assert live_stream.format_event("change", {"ids": ["só"]}, 7) == 'event: change\nid: 7\ndata: {"ids":["só"]}\n\n'
    assert live_stream.format_event(None, {"a": 1}) == 'data: {"a":1}\n\n'
    assert live_stream.PING == ": ping\n\n"


# ── /api/live ───────────────────────────────────────────────────────────────
async def test_tanpa_sesi_401(klien):
    assert (await klien.get("/api/live")).status_code == 401


async def test_saklar_mati(klien, kepala_admin, monkeypatch):
    dipanggil = []
    asli = bus.subscribe
    monkeypatch.setattr(bus, "subscribe", lambda *a, **kw: dipanggil.append(a) or asli(*a, **kw))
    monkeypatch.setenv("KN_LIVE", "0")
    r = await _segera(klien, "/api/live", kepala_admin)
    assert r.status_code == 200 and "event: bye" in r.text and '"disabled"' in r.text
    assert r.headers["content-type"].startswith("text/event-stream") and r.headers["x-accel-buffering"] == "no"
    assert _urai(r.text) == [{"event": "bye", "id": None, "data": {"reason": "disabled"}, "komentar": None}]
    assert dipanggil == []                       # tanpa pelanggan


async def test_alur_hello_change_bye_dan_header(klien, kepala_admin):
    r = await _stream_sambil(klien, "/api/live", kepala_admin,
                             lambda: bus.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_1"]))
    assert r.headers["content-type"].startswith("text/event-stream") and r.headers["x-accel-buffering"] == "no"
    assert r.headers["cache-control"] == "no-cache"
    t = r.text
    assert t.index("event: hello") < t.index("event: change") < t.index("event: bye") and "so_1" in t
    evs = _urai(t)
    assert _jenis(evs) == ["hello", "change", "bye"]
    hello, change, bye = evs
    assert hello["data"] == {"seq": change["id"] - 1, "resync": False, "heartbeat_s": HEARTBEAT_S}
    assert change["id"] == change["data"]["seq"] and change["data"]["ids"] == ["so_1"]
    assert sorted(change["data"]) == sorted(["seq", "topics", "entity_ids", "exact", "ids", "actor", "origin", "kind",
                                             "at"])
    assert bye["data"] == {"reason": "restart"} and bye["id"] is None


async def test_pt_lain_tidak_menerima(klien, akun, sesi):
    kanda = await akun("sales", entitas=("ent_kanda",))
    kepala = await sesi(kanda, entitas="ent_kanda")

    def aksi():
        bus.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_ksc"])
        bus.publish(["deliveries"], entity_ids=["ent_kanda"], ids=["dl_kanda"])    # pembanding: PT sendiri sampai
    evs = _urai((await _stream_sambil(klien, "/api/live", kepala, aksi)).text)
    assert _jenis(evs) == ["hello", "change", "bye"], [(e.get("event"), e.get("data")) for e in evs]   # isi ikut dicetak: bocor atau hanya telat
    assert "so_ksc" not in str(evs) and evs[1]["data"]["ids"] == ["dl_kanda"]


async def test_replay_last_event_id(klien, kepala_admin):
    bus.publish(["uji-replay-a"], entity_ids=["ent_ksc"], ids=["a1"])
    bus.publish(["uji-replay-b"], entity_ids=["ent_ksc"], ids=["b1"])
    bus.publish(["uji-replay-c"], entity_ids=["ent_uji_lain"], ids=["c1"])   # PT di luar cakupan: tidak diputar
    await bus.flush()
    dari = bus.last_seq - 3
    r = await _stream_sambil(klien, "/api/live", kepala_admin, None, {"Last-Event-ID": str(dari)})
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "change", "change", "bye"]
    assert evs[0]["data"]["resync"] is False and evs[0]["data"]["seq"] == dari + 3
    assert [e["id"] for e in evs[1:3]] == [dari + 1, dari + 2]
    assert [e["data"]["ids"] for e in evs[1:3]] == [["a1"], ["b1"]]


async def test_last_event_id_bukan_angka_diabaikan(klien, kepala_admin):
    r = await _stream_sambil(klien, "/api/live", kepala_admin, None, {"Last-Event-ID": "abc"})
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "bye"] and evs[0]["data"]["resync"] is False


async def test_resync_bila_di_luar_penyangga(klien, kepala_admin):
    for i in range(RING_MAX + 5):
        bus.publish([f"uji-cincin-{i}"], entity_ids=["ent_ksc"])
    await bus.flush()
    r = await _stream_sambil(klien, "/api/live", kepala_admin, None, {"Last-Event-ID": "1"})
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "bye"]
    assert evs[0]["data"] == {"seq": bus.last_seq, "resync": True, "heartbeat_s": HEARTBEAT_S}


async def test_resync_bila_seq_dari_proses_lain(klien, kepala_admin):
    r = await _stream_sambil(klien, "/api/live", kepala_admin, None, {"Last-Event-ID": str(bus.last_seq + 1000)})
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "bye"] and evs[0]["data"]["resync"] is True


async def test_topik_dari_query(klien, kepala_admin):
    def aksi():
        bus.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_t"])
        bus.publish(["wms"], entity_ids=["ent_ksc"], ids=["wms_t"])
    evs = _urai((await _stream_sambil(klien, "/api/live?topics=wms,%20approvals,", kepala_admin, aksi)).text)
    assert _jenis(evs) == ["hello", "change", "bye"] and evs[1]["data"]["ids"] == ["wms_t"]


async def test_sesi_dicabut_bye_auth(klien, sesi, db, monkeypatch):
    monkeypatch.setattr(live_stream, "REAUTH_S", 0.1)
    kepala = await sesi("admin@kainnusantara.id")
    token = kepala["Authorization"].split(" ", 1)[1]

    async def cabut():
        await db.sessions.delete_one({"token": token})
    evs = _urai((await _stream_sambil(klien, "/api/live", kepala, cabut, tutup=False)).text)
    assert evs[0]["event"] == "hello"
    assert evs[-1] == {"event": "bye", "id": None, "data": {"reason": "auth"}, "komentar": None}


# ── Generator `sse_events` ──────────────────────────────────────────────────
async def test_cek_ulang_sesi_menutup():
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    cakupan_saat_cek = []

    async def reauth():
        cakupan_saat_cek.append(set(sub.entities))
        return ["ent_kanda"] if len(cakupan_saat_cek) == 1 else None
    try:
        keluaran = await _kumpulkan(live_stream.sse_events(sub, last_event_id=None, reauth=reauth,
                                                           heartbeat_s=0.05, reauth_s=0.1))
    finally:
        bus.unsubscribe(sub)
    assert keluaran[0].startswith("event: hello\n")
    assert keluaran[-1] == live_stream.format_event("bye", {"reason": "auth"})
    assert cakupan_saat_cek == [{"ent_ksc"}, {"ent_kanda"}]      # cek pertama menetapkan cakupan baru
    assert live_stream.PING in keluaran


async def test_cek_ulang_galat_tak_terduga_bye_restart():
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])

    async def reauth():
        raise RuntimeError("uji: database tidak menjawab")
    keluaran = await _kumpulkan(live_stream.sse_events(sub, last_event_id=None, reauth=reauth,
                                                       heartbeat_s=1, reauth_s=0.05))
    assert keluaran[-1] == live_stream.format_event("bye", {"reason": "restart"})


async def test_detak():
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    gen = live_stream.sse_events(sub, last_event_id=None, reauth=_tanpa_reauth, heartbeat_s=0.05, reauth_s=60)
    try:
        assert (await anext(gen)).startswith("event: hello\n")
        assert await asyncio.wait_for(anext(gen), 2) == ": ping\n\n"
        assert await asyncio.wait_for(anext(gen), 2) == ": ping\n\n"
    finally:
        await gen.aclose()
    assert sub.sid not in bus._subs                              # `finally` generator melepas pelanggan


async def test_batal_melepas_pelanggan():
    """Klien putus = task pembaca dibatalkan saat menunggu antrean → `finally` tetap melepas pelanggan."""
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    gen = live_stream.sse_events(sub, last_event_id=None, reauth=_tanpa_reauth, heartbeat_s=30, reauth_s=60)
    assert (await anext(gen)).startswith("event: hello\n")
    tugas = asyncio.create_task(anext(gen))
    await asyncio.sleep(0.02)
    tugas.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tugas
    assert sub.sid not in bus._subs


async def test_tidak_ganda_replay_dan_antrean():
    """Event yang terbit setelah berlangganan ada di penyangga DAN di antrean → dikirim sekali."""
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    dari = bus.last_seq
    bus.publish(["uji-ganda"], entity_ids=["ent_ksc"], ids=["g1"])
    await bus.flush()
    assert sub.queue.qsize() == 1
    gen = live_stream.sse_events(sub, last_event_id=dari, reauth=_tanpa_reauth, heartbeat_s=0.05, reauth_s=60)
    try:
        keluaran = [await asyncio.wait_for(anext(gen), 2) for _ in range(3)]
    finally:
        await gen.aclose()
    hello, change, ping = _urai("".join(keluaran))
    assert hello["data"]["seq"] == dari + 1 and hello["data"]["resync"] is False
    assert change["event"] == "change" and change["id"] == dari + 1
    assert ping["komentar"] == "ping"


async def test_jawaban_melepas_pelanggan_walau_generator_tak_berjalan():
    """Klien putus saat header jawaban masih tertahan: generator tidak pernah dimulai, `finally`-nya tidak berjalan —
    jawaban HTTP tetap melepas pelanggan."""
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    gen = live_stream.sse_events(sub, last_event_id=None, reauth=_tanpa_reauth, heartbeat_s=30, reauth_s=60)
    terkirim = []

    async def receive():
        await asyncio.sleep(0.02)
        return {"type": "http.disconnect"}

    async def send(pesan):
        terkirim.append(pesan)
        await asyncio.sleep(2)                                   # penulisan tertahan: pembatalan jatuh di sini
    await asyncio.wait_for(live_stream.sse_response(gen, sub)({"type": "http"}, receive, send), 1)
    assert sub.sid not in bus._subs
    assert not any(p.get("body") for p in terkirim)              # generator memang tidak sempat mengirim apa pun


async def test_antrean_ditutup_bye_alasan():
    sub = bus.subscribe("uji-ds4", ["ent_ksc"])
    gen = live_stream.sse_events(sub, last_event_id=None, reauth=_tanpa_reauth, heartbeat_s=30, reauth_s=60)
    assert (await anext(gen)).startswith("event: hello\n")
    await bus.close_all("disabled")
    sisa = await _kumpulkan(gen)
    assert sisa == [live_stream.format_event("bye", {"reason": "disabled"})]


# ── /api/live/status ────────────────────────────────────────────────────────
async def test_status_butuh_izin(klien, sesi, kepala_admin):
    kepala_sales = await sesi("sales@kainnusantara.id")
    assert (await klien.get("/api/live/status", headers=kepala_sales)).status_code == 403
    assert (await klien.get("/api/live/status")).status_code == 401
    r = await klien.get("/api/live/status", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert {"connections", "rules", "signals_per_min", "overflow", "by_kind"} <= set(r.json())


async def test_sapuan_izin_hanya_melewati_dua_aliran(aplikasi):
    """Penjaga matriks melewati kedua aliran SSE PERSIS (tidak pernah selesai); `/api/live/status` tetap disapu."""
    jalur = {p for _m, p in sapuan_izin.daftar_rute(aplikasi)}
    assert "/api/live/status" in jalur
    assert not {"/api/live", "/api/handheld/live"} & jalur
    assert not any(p.startswith("/api/auth/logout") for p in jalur)


# ── /api/handheld/live ──────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, sesi, db):
    """Perangkat handheld (registri `POST /api/handheld/devices`, kunci tampil sekali) + sesi operator gudang."""
    await db.warehouses.insert_one({"id": GUDANG, "code": "DS4", "name": "Gudang Uji DS4", "entity_id": "ent_ksc",
                                    "active": True})
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C72 Uji DS4", "warehouse_id": GUDANG, "code": "C72-DS4",
                               "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    perangkat = r.json()
    operator = await sesi("warehouse@kainnusantara.id")
    return {"perangkat": perangkat, "login": {"Authorization": operator["Authorization"]},
            "kepala": {"Authorization": operator["Authorization"], "X-Device-Key": perangkat["api_key"]}}


@pytest.mark.parametrize("kode, alasan", [(401, "auth"), (403, "auth"), (404, "restart"), (503, "restart")])
async def test_handheld_cek_ulang_hanya_401_403_jadi_auth(klien, hh, monkeypatch, kode, alasan):
    """Penolakan konteks (401/403: kunci dicabut, sesi operator tidak sah) → `bye auth`; HTTPException lain bukan soal
    sesi → jalur galat umum → `bye restart`."""
    monkeypatch.setattr(live_stream, "REAUTH_S", 0.1)

    async def gagal(request, perm=None):
        raise HTTPException(status_code=kode, detail="uji DS4")
    evs = _urai((await _stream_sambil(klien, "/api/handheld/live", hh["kepala"],
                                      lambda: monkeypatch.setattr(handheld_core, "context", gagal), tutup=False)).text)
    assert evs[0]["event"] == "hello"
    assert evs[-1] == {"event": "bye", "id": None, "data": {"reason": alasan}, "komentar": None}


async def test_handheld_live(klien, kepala_admin, hh, monkeypatch):
    r = await klien.get("/api/handheld/live", headers=hh["login"])
    assert r.status_code == 401 and r.json()["detail"]["code"] == "DEVICE_KEY_REQUIRED"

    me = await klien.get("/api/handheld/me", headers=hh["kepala"])
    assert me.status_code == 200, me.text
    pt = me.json()["entity_ids"]
    sebelum = set(bus._subs)
    dilihat = {}

    def aksi():
        [sid] = set(bus._subs) - sebelum
        s = bus._subs[sid]
        dilihat.update(kind=s.kind, user_id=s.user_id, entities=set(s.entities), topics=s.topics)
        bus.publish(["sales-orders"], entity_ids=[pt[0]], ids=["so_hh"])       # di luar topik langganan
        bus.publish(["wms"], entity_ids=[pt[0]], ids=["wms_hh"])
    r = await _stream_sambil(klien, "/api/handheld/live?topics=wms,presence", hh["kepala"], aksi)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert dilihat == {"kind": "handheld", "user_id": me.json()["user"]["id"], "entities": set(pt),
                       "topics": {"wms", "presence"}}
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "change", "bye"] and evs[1]["data"]["ids"] == ["wms_hh"], evs

    # perangkat dicabut → cek ulang berikutnya menutup dengan `bye auth` (perangkat tak bisa dipakai lagi: uji terakhir)
    monkeypatch.setattr(live_stream, "REAUTH_S", 0.1)

    async def cabut():
        r = await klien.post(f"/api/handheld/devices/{hh['perangkat']['device']['id']}/revoke", headers=kepala_admin,
                             json={"reason": "uji DS4: perangkat hilang"})
        assert r.status_code == 200, r.text
    evs = _urai((await _stream_sambil(klien, "/api/handheld/live", hh["kepala"], cabut, tutup=False)).text)
    assert evs[0]["event"] == "hello"
    assert evs[-1] == {"event": "bye", "id": None, "data": {"reason": "auth"}, "komentar": None}


# ── Berhentinya uvicorn ─────────────────────────────────────────────────────
async def test_berhenti_uvicorn_menutup_aliran(klien, kepala_admin, monkeypatch):
    """Sinyal berhenti (penangan `Server.handle_exit` terbungkus) → aliran terbuka berakhir `bye restart`, pelanggan
    lepas, penangan asli tetap berjalan, dan sambungan baru langsung `bye restart` tanpa pelanggan."""
    from uvicorn.server import Server
    monkeypatch.setattr(live_stream, "_berhenti", False)            # dipulihkan setelah uji
    pelayan = types.SimpleNamespace(should_exit=False, force_exit=False)
    r = await _stream_sambil(klien, "/api/live", kepala_admin,
                             lambda: Server.handle_exit(pelayan, signal.SIGTERM, None), tutup=False)
    assert pelayan.should_exit is True and pelayan.force_exit is False
    evs = _urai(r.text)
    assert _jenis(evs) == ["hello", "bye"] and evs[-1] == BYE_RESTART
    dipanggil = []
    asli = bus.subscribe
    monkeypatch.setattr(bus, "subscribe", lambda *a, **kw: dipanggil.append(a) or asli(*a, **kw))
    r = await _segera(klien, "/api/live", kepala_admin)
    assert _urai(r.text) == [BYE_RESTART] and dipanggil == []


async def test_kait_uvicorn_tidak_ganda():
    from uvicorn.server import Server
    kait = Server.handle_exit
    assert getattr(kait, "_kn_live_tutup", False)
    live_stream._pasang_kait_uvicorn()                                # mis. modul dimuat ulang
    assert Server.handle_exit is kait
    assert not getattr(kait.__wrapped__, "_kn_live_tutup", False)     # satu lapis di atas penangan asli


APLIKASI_UVICORN = '''
from fastapi import FastAPI, Request

from services import live_stream

app = FastAPI()


@app.get("/siap")
async def siap():
    return {"ok": True}


@app.get("/aliran")
async def aliran(request: Request):
    async def reauth():
        return ["ent_uji"]
    return live_stream.live_response(request, user_id="uji", entities=["ent_uji"], kind="web", topics=None,
                                     reauth=reauth)
'''


async def _baca_sampai(potongan, teks: str, penanda: str) -> str:
    while penanda not in teks:
        teks += await anext(potongan)
    return teks


@pytest.mark.skipif(sys.platform == "win32" or not hasattr(signal, "SIGTERM"), reason="butuh sinyal SIGTERM POSIX")
async def test_uvicorn_berhenti_saat_aliran_terbuka(tmp_path):
    """uvicorn sungguhan + satu aliran terbuka + SIGTERM → aliran `bye restart` dan proses keluar ≤ 5 dtk."""
    (tmp_path / "aplikasi_uji_ds4.py").write_text(APLIKASI_UVICORN, encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if k != "KN_LIVE"}
    env["PYTHONPATH"] = os.pathsep.join([str(BACKEND), str(tmp_path)])
    proses = subprocess.Popen([sys.executable, "-m", "uvicorn", "aplikasi_uji_ds4:app", "--host", "127.0.0.1",
                               "--port", str(port), "--log-level", "warning"],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            for _ in range(300):
                assert proses.poll() is None, proses.stdout.read().decode(errors="replace")
                try:
                    if (await c.get(f"{url}/siap")).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(0.05)
            else:
                pytest.fail("uvicorn uji tidak siap dalam 15 dtk")
            async with c.stream("GET", f"{url}/aliran") as r:
                potongan = r.aiter_text()
                teks = await asyncio.wait_for(_baca_sampai(potongan, "", "event: hello"), 5)
                proses.send_signal(signal.SIGTERM)
                teks = await asyncio.wait_for(_baca_sampai(potongan, teks, "event: bye"), 5)
        kode = await asyncio.wait_for(asyncio.to_thread(proses.wait), 5)
    finally:
        if proses.poll() is None:
            proses.kill()
            proses.wait()
    assert kode == 0
    assert _urai(teks)[-1] == BYE_RESTART
