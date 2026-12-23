"""DS-T3 — middleware sinyal tulis 2xx (`live_middleware`) dan penentuan PT pemilik berlapis (`live_signal`, §5.4a).

Rute sementara `/api/uji-live*` didaftarkan ke `server.app` (pola `test_PRT8_sapuan_izin.py`) dan dicabut di akhir
modul; pelanggan uji `bus.subscribe("uji", ["ent_ksc", "ent_kanda"])` dilepas di akhir modul. Hub adalah singleton
proses, jadi hitungan aturan dibandingkan sebelum/sesudah. `terbit` mencatat argumen tiap `bus.publish` (lalu
meneruskannya) supaya `generic_scope`/`user_ids` — yang tidak ikut di event — bisa diperiksa.
"""
import asyncio
import datetime
import logging

import pytest
from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

import entity_scope
import idempotency
import live_context
from core_utils import hash_password
from dependencies import current_user
from services import live_signal
from services.live_bus import bus

AWALAN = "/api/uji-live"
AWALAN_HH = "/api/uji-live-handheld"
ADMIN = "admin@kainnusantara.id"


# ── Rute sementara ──────────────────────────────────────────────────────────
async def _tanda(request: Request):
    await current_user(request)
    live_context.mark(entity_ids=["ent_kanda"])
    return {"ok": True}


async def _tanda_topik(request: Request):
    await current_user(request)
    live_context.mark(topics=["presence", "uji-live"])
    return {"ok": True}


async def _badan(request: Request):
    await current_user(request)
    return {"item": {"id": "x", "owner_entity_id": "ent_kanda"}}


async def _besar(request: Request):
    await current_user(request)
    return {"entity_id": "ent_kanda", "isi": "x" * (300 * 1024)}


async def _besar_alir(request: Request):
    """JSON > 256 KB tanpa Content-Length (dialirkan) — batas salinan diuji per potongan."""
    await current_user(request)

    async def potongan():
        yield b'{"entity_id": "ent_kanda", "isi": "'
        for _ in range(5):
            yield b"x" * (64 * 1024)
        yield b'"}'
    return StreamingResponse(potongan(), media_type="application/json")


async def _kecil_alir(request: Request):
    """JSON kecil dalam tiga potongan — salinan harus menyambung potongan."""
    await current_user(request)

    async def potongan():
        for b in (b'{"data": {"id": "x", ', b'"entity_id": "ent_', b'kanda"}}'):
            yield b
    return StreamingResponse(potongan(), media_type="application/json")


async def _ok(request: Request):
    await current_user(request)
    return {"ok": True}


async def _tanpa_pelaku():
    return {"ok": True}


async def _tolak(request: Request):
    await current_user(request)
    return JSONResponse({"detail": "uji"}, status_code=422)


async def _tunda(ent: str, request: Request):
    await current_user(request)
    await asyncio.sleep(0.05)
    live_context.mark(entity_ids=[ent], ids=[f"doc-{ent}"])
    await asyncio.sleep(0.05)
    return {"ok": True}


async def _alir(request: Request):
    await current_user(request)

    async def potongan():
        for i in range(3):
            yield f"baris {i}\n".encode()
            await asyncio.sleep(0)
    return StreamingResponse(potongan(), media_type="text/plain")


RUTE = [
    ("POST", f"{AWALAN}/tanda", _tanda),
    ("POST", f"{AWALAN}/tanda-topik", _tanda_topik),
    ("POST", f"{AWALAN}/badan", _badan),
    ("GET", f"{AWALAN}/baca", _badan),
    ("POST", f"{AWALAN}/besar", _besar),
    ("POST", f"{AWALAN}/besar-alir", _besar_alir),
    ("POST", f"{AWALAN}/kecil-alir", _kecil_alir),
    ("POST", f"{AWALAN}/ok", _ok),
    ("POST", f"{AWALAN}/{{doc_id}}/umum", _ok),        # ber-parameter: lolos pagar tulis mode "Semua"
    ("POST", f"{AWALAN}/{{doc_id}}/approve", _ok),
    ("POST", f"{AWALAN}/tanpa-pelaku", _tanpa_pelaku),
    ("POST", f"{AWALAN}/tolak", _tolak),
    ("POST", f"{AWALAN}/tunda/{{ent}}", _tunda),
    ("POST", f"{AWALAN}/alir", _alir),
    ("POST", f"{AWALAN}/kain/preview", _ok),           # segmen akhir `preview` dikecualikan
    ("POST", f"{AWALAN}/alat/heartbeat", _tanpa_pelaku),  # segmen akhir `heartbeat` dikecualikan (mesin)
    ("POST", f"{AWALAN_HH}/ok", _ok),
]


@pytest.fixture(scope="module", autouse=True)
def _rute(aplikasi):
    tambahan = []
    for metode, jalur, fungsi in RUTE:
        aplikasi.add_api_route(jalur, fungsi, methods=[metode])
        tambahan.append(aplikasi.router.routes[-1])
    aplikasi.openapi_schema = None
    try:
        yield
    finally:
        for rt in tambahan:
            aplikasi.router.routes.remove(rt)
        aplikasi.openapi_schema = None


@pytest.fixture(scope="module")
async def pelanggan(aplikasi):
    sub = bus.subscribe("uji", ["ent_ksc", "ent_kanda"])
    try:
        yield sub
    finally:
        bus.unsubscribe(sub)


@pytest.fixture
def terbit(monkeypatch):
    catatan: list = []
    asli = bus.publish

    def _spy(topics, **kw):
        catatan.append({"topics": list(topics), **kw})
        return asli(topics, **kw)
    monkeypatch.setattr(bus, "publish", _spy)
    return catatan


@pytest.fixture(scope="module")
async def admin(db):
    return await db.users.find_one({"email": ADMIN}, {"_id": 0})


# ── Pembantu ────────────────────────────────────────────────────────────────
def _ambil(sub):
    hasil = []
    while True:
        try:
            ev = sub.queue.get_nowait()
        except asyncio.QueueEmpty:
            return hasil
        if ev is not None:
            hasil.append(ev)


async def _kirim_semua(klien, sub, jalur, kepala=None, *, metode="POST", **kw):
    await bus.flush()
    _ambil(sub)                                   # buang sisa dari tes lain
    r = await klien.request(metode, jalur, headers=kepala or {}, **kw)
    await bus.flush()
    return r, _ambil(sub)


async def _kirim(klien, sub, jalur, kepala=None, **kw):
    r, evs = await _kirim_semua(klien, sub, jalur, kepala, **kw)
    assert r.status_code == 200, r.text
    assert len(evs) == 1, evs
    return evs[0]


def _aturan(n: int) -> int:
    return bus.stats()["rules"][str(n)]


# ── Aturan §5.4a ────────────────────────────────────────────────────────────
async def test_aturan_1_tanda_eksplisit(klien, kepala_admin, pelanggan, terbit, admin):
    sebelum = _aturan(1)
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/tanda", kepala_admin)
    assert ev["exact"] and ev["entity_ids"] == ["ent_kanda"]
    assert ev["actor"] == {"id": admin["id"], "name": admin.get("name") or admin.get("email")}
    assert _aturan(1) == sebelum + 1
    assert terbit[-1]["rule"] == 1


async def test_aturan_2_badan_jawaban(klien, kepala_admin, pelanggan, terbit):
    sebelum = _aturan(2)
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/badan", kepala_admin)
    assert ev["exact"] and ev["entity_ids"] == ["ent_kanda"]
    assert _aturan(2) == sebelum + 1 and terbit[-1]["rule"] == 2
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/kecil-alir", kepala_admin)   # badan berpotongan disambung
    assert ev["entity_ids"] == ["ent_kanda"] and terbit[-1]["rule"] == 2


async def test_aturan_2_dilewati_di_atas_256kb(klien, kepala_admin, pelanggan, terbit):
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/besar", kepala_admin)
    assert r.status_code == 200 and len(r.json()["isi"]) == 300 * 1024   # jawaban tetap utuh
    [ev] = evs
    assert ev["exact"] and ev["entity_ids"] == ["ent_ksc"]
    assert terbit[-1]["rule"] == 3
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/besar-alir", kepala_admin)
    assert r.status_code == 200 and len(r.json()["isi"]) == 5 * 64 * 1024
    [ev] = evs
    assert ev["entity_ids"] == ["ent_ksc"] and terbit[-1]["rule"] == 3


async def test_aturan_3_entitas_aktif(klien, kepala_admin, pelanggan, terbit):
    sebelum = _aturan(3)
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/ok", {**kepala_admin, "X-Live-Client": "tab_uji1"})
    assert ev["exact"] and ev["entity_ids"] == ["ent_ksc"]
    assert ev["origin"] == "tab_uji1" and ev["topics"] == ["uji-live"]
    assert _aturan(3) == sebelum + 1 and terbit[-1]["rule"] == 3


async def test_mode_semua_jatuh_ke_umum(klien, kepala_admin, pelanggan, terbit, admin):
    sebelum = _aturan(4)
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/so_0123456789ab/umum",
                      {**kepala_admin, "X-Entity-Id": "all", "X-Live-Client": "tab_uji2"})
    assert ev["exact"] is False and ev["ids"] == [] and ev["entity_ids"] == []
    assert ev["actor"] is None and ev["origin"] == ""
    c = terbit[-1]
    assert c["rule"] == 4 and c["exact"] is False
    assert sorted(c["generic_scope"]) == sorted(await entity_scope.allowed_entities_for(admin))
    assert not c["ids"] and c["actor"] is None          # dibuang sebelum ke hub, bukan hanya di hub
    assert _aturan(4) == sebelum + 1


async def test_handheld_tanpa_tanda_tidak_pakai_aturan_3(klien, kepala_admin, pelanggan, terbit, admin,
                                                         monkeypatch):
    ev = await _kirim(klien, pelanggan, f"{AWALAN_HH}/ok", kepala_admin)   # pembanding: bukan handheld → aturan 3
    assert ev["exact"] and terbit[-1]["rule"] == 3
    monkeypatch.setattr(live_signal, "HANDHELD_PREFIX", AWALAN_HH + "/")
    ev = await _kirim(klien, pelanggan, f"{AWALAN_HH}/ok", kepala_admin)
    assert ev["exact"] is False and ev["entity_ids"] == []
    assert terbit[-1]["rule"] == 4
    assert sorted(terbit[-1]["generic_scope"]) == sorted(await entity_scope.allowed_entities_for(admin))


async def test_tanpa_pelaku_umum_ke_semua(klien, pelanggan, terbit):
    lain = bus.subscribe("uji-lain", ["ent_uji_lain"])
    try:
        ev = await _kirim(klien, pelanggan, f"{AWALAN}/tanpa-pelaku")
        assert ev["exact"] is False and ev["actor"] is None
        assert terbit[-1]["rule"] == 4 and terbit[-1]["generic_scope"] is None
        assert len(_ambil(lain)) == 1                   # tanpa pelaku → semua pelanggan topik itu
    finally:
        bus.unsubscribe(lain)


async def test_get_4xx_dan_dikecualikan_diam(klien, kepala_admin, pelanggan, terbit, akun, db):
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/baca", kepala_admin, metode="GET")
    assert r.status_code == 200 and evs == []
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/tolak", kepala_admin)
    assert r.status_code == 422 and evs == []
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/kain/preview", kepala_admin)
    assert r.status_code == 200 and evs == []
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/alat/heartbeat")
    assert r.status_code == 200 and evs == []
    u = await akun("sales")
    sandi = "uji-sandi-ds3"
    await db.users.update_one({"id": u["id"]}, {"$set": {"password_hash": hash_password(sandi)}})
    r, evs = await _kirim_semua(klien, pelanggan, "/api/auth/login", json={"email": u["email"], "password": sandi})
    assert r.status_code == 200 and evs == []
    assert terbit == []


async def test_notifikasi_hanya_ke_pelaku(klien, kepala_admin, pelanggan, terbit, admin, db):
    await db.notifications.insert_one({
        "id": "ntf_0123456789ab", "type": "uji", "title": "Uji", "body": "", "severity": "info",
        "entity_id": "ent_ksc", "recipient_role": "all", "recipient_user": None, "read": False,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()})
    milik = bus.subscribe(admin["id"], ["ent_ksc", "ent_kanda"])
    try:
        r, evs = await _kirim_semua(klien, pelanggan, "/api/notifications/ntf_0123456789ab/read", kepala_admin)
        assert r.status_code == 200, r.text
        assert evs == []                                # pelanggan lain tidak menerima
        [ev] = _ambil(milik)
        assert ev["exact"] and ev["entity_ids"] == ["ent_ksc"] and ev["topics"] == ["notifications"]
        assert list(terbit[-1]["user_ids"]) == [admin["id"]]
    finally:
        bus.unsubscribe(milik)


async def test_dua_permintaan_bersamaan_tidak_tertukar(klien, kepala_admin, pelanggan):
    await bus.flush()
    _ambil(pelanggan)
    ra, rb = await asyncio.gather(klien.post(f"{AWALAN}/tunda/ent_ksc", headers=kepala_admin),
                                  klien.post(f"{AWALAN}/tunda/ent_kanda", headers=kepala_admin))
    assert ra.status_code == rb.status_code == 200
    await bus.flush()
    evs = {tuple(ev["entity_ids"]): ev for ev in _ambil(pelanggan)}
    assert set(evs) == {("ent_ksc",), ("ent_kanda",)}
    assert evs[("ent_ksc",)]["ids"] == ["doc-ent_ksc"]
    assert evs[("ent_kanda",)]["ids"] == ["doc-ent_kanda"]


async def test_topik_dan_ids_dari_path(klien, kepala_admin, pelanggan):
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/so_0123456789ab/approve", kepala_admin)
    assert {"uji-live", "approvals"} <= set(ev["topics"])
    assert ev["ids"] == ["so_0123456789ab"] and ev["entity_ids"] == ["ent_ksc"]


# ── Ketahanan middleware ────────────────────────────────────────────────────
async def test_saklar_mati_kn_live_0(klien, kepala_admin, pelanggan, terbit, monkeypatch):
    monkeypatch.setenv("KN_LIVE", "0")
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/tanda", kepala_admin)
    assert r.status_code == 200 and evs == [] and terbit == []


async def test_jawaban_alir_diteruskan_utuh(klien, kepala_admin, pelanggan, terbit):
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/alir", kepala_admin)
    assert r.status_code == 200 and r.text == "baris 0\nbaris 1\nbaris 2\n"
    [ev] = evs                                          # bukan JSON → badan tidak dibaca → aturan 3
    assert ev["entity_ids"] == ["ent_ksc"] and terbit[-1]["rule"] == 3


async def test_galat_sinyal_tidak_menggagalkan_permintaan(klien, kepala_admin, pelanggan, monkeypatch, caplog):
    async def _rusak(*a, **kw):
        raise RuntimeError("uji: resolve rusak")
    monkeypatch.setattr(live_signal, "resolve", _rusak)
    with caplog.at_level(logging.WARNING):
        r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/badan", kepala_admin)
    assert r.status_code == 200 and r.json() == {"item": {"id": "x", "owner_entity_id": "ent_kanda"}}
    assert evs == []
    assert any("[live] sinyal gagal diabaikan" in rec.getMessage() for rec in caplog.records)


async def test_umum_tetap_terbit_saat_db_menyerah_giliran(klien, kepala_admin, pelanggan, terbit, monkeypatch):
    """Motor sungguhan menyerah giliran (mongomock tidak). Emit di dalam `send` dulu dibatalkan task group
    `StreamingResponse` (pendengar putus menang begitu potongan terakhir terkirim) → sinyal umum hilang diam-diam."""
    asli = entity_scope.allowed_entities_for

    async def _lambat(user):
        await asyncio.sleep(0.01)
        return await asli(user)
    monkeypatch.setattr(entity_scope, "allowed_entities_for", _lambat)
    sebelum = _aturan(4)
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/so_0123456789ab/umum", {**kepala_admin, "X-Entity-Id": "all"})
    assert ev["exact"] is False and terbit[-1]["rule"] == 4
    assert _aturan(4) == sebelum + 1


async def test_balasan_idempoten_tidak_bersinyal(klien, kepala_admin, pelanggan, terbit, monkeypatch):
    monkeypatch.setattr(idempotency, "IDEMPOTENT_PREFIXES", idempotency.IDEMPOTENT_PREFIXES + (AWALAN + "/",))
    kepala = {**kepala_admin, "Idempotency-Key": "kunci-uji-ds3"}
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/badan", kepala)            # pertama: handler jalan, bersinyal
    assert ev["entity_ids"] == ["ent_kanda"]
    r, evs = await _kirim_semua(klien, pelanggan, f"{AWALAN}/badan", kepala)  # ulang: jawaban tersimpan diputar
    assert r.status_code == 200 and r.headers.get("x-idempotent-replay") == "true"
    assert r.json() == {"item": {"id": "x", "owner_entity_id": "ent_kanda"}}
    assert evs == [] and len(terbit) == 1


async def test_tanda_topik_ditambahkan_ke_topik_path(klien, kepala_admin, pelanggan, terbit):
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/tanda-topik", kepala_admin)
    assert terbit[-1]["topics"] == ["uji-live", "presence"]   # topik path dulu, lalu tanda, tanpa ganda
    assert set(ev["topics"]) == {"uji-live", "presence"}


async def test_origin_dipotong_64_karakter(klien, kepala_admin, pelanggan):
    ev = await _kirim(klien, pelanggan, f"{AWALAN}/ok", {**kepala_admin, "X-Live-Client": "t" * 100})
    assert ev["origin"] == "t" * 64


# ── `resolve`/`emit` langsung ───────────────────────────────────────────────
async def test_resolve_badan_tingkat_dan_nilai_all(aplikasi, admin):
    _tok, h = live_context.begin()
    live_context.end(_tok)
    h["actor"], h["active_entity"] = admin, "ent_ksc"
    res = await live_signal.resolve("/api/x", "ent_ksc", h, b'{"entity_id": "all", "item": {"entity_id": "all"}}')
    assert (res.rule, res.entity_ids, res.exact) == (3, ["ent_ksc"], True)
    res = await live_signal.resolve("/api/x", "ent_ksc", h, b'{"data": {"entity_id": "ent_kanda"}}')
    assert (res.rule, res.entity_ids, res.exact, res.generic_scope) == (2, ["ent_kanda"], True, None)
    for rusak in (b"bukan json", b'[{"entity_id": "ent_kanda"}]', b'{"item": ["ent_kanda"]}', None):
        assert (await live_signal.resolve("/api/x", "ent_ksc", h, rusak)).rule == 3
    res = await live_signal.resolve("/api/x", "all", h, None)
    assert res.rule == 4 and res.exact is False and res.entity_ids == []
    h["actor"] = None
    assert (await live_signal.resolve("/api/x", "all", h, None)).generic_scope is None


async def test_emit_notifikasi_tanpa_pelaku_tidak_terbit(aplikasi, terbit):
    _tok, h = live_context.begin()
    live_context.end(_tok)
    await live_signal.emit("/api/notifications/read-all", {}, h, b'{"updated": 1}')
    assert terbit == []
