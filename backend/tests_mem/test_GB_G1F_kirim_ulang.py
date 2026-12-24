"""G1-F (UANG-02) — kunci kirim ulang yang masih berjalan, terputus, atau tertahan dokumen lain.

Aturan server: (1) selama permintaan pertama berjalan, kunci sama dijawab 409 bertanda SEMENTARA, bukan jawaban final;
(2) "sedang diproses orang lain" (SAGA_IN_PROGRESS) tidak disimpan sebagai jawaban, jadi kirim ulang benar-benar jalan;
(3) permintaan yang terputus > 10 menit: kirim ulang pertama diberi tahu untuk memeriksa dulu, berikutnya dijalankan sekali.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

pytestmark = pytest.mark.anyio

JALUR = "/api/ar-receipts"


@pytest.fixture
async def rakit(db, monkeypatch):
    """Aplikasi kecil di balik middleware asli; `isi` menentukan jawaban rute dan menghitung berapa kali dijalankan."""
    import httpx

    import idempotency as idem

    async def uid(_req):
        return "usr_uji"
    monkeypatch.setattr(idem, "_session_user_id", uid)
    keadaan = {"n": 0, "jawab": None, "tahan": None}

    async def rute(request: Request):
        keadaan["n"] += 1
        if keadaan["tahan"]:
            await keadaan["tahan"].wait()
        st, body = (keadaan["jawab"] or (lambda n: (200, {"ke": n})))(keadaan["n"])
        return JSONResponse(status_code=st, content=body)
    app = Starlette(routes=[Route(JALUR, rute, methods=["POST"])])
    app.add_middleware(idem.IdempotencyMiddleware)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://uji") as k:
        async def kirim(kunci, isi=None):
            return await k.post(JALUR, json=isi or {"amount": 1}, headers={"Idempotency-Key": kunci})
        yield keadaan, kirim


async def test_UANG02_masih_berjalan_bertanda_sementara_lalu_diputar(rakit):
    keadaan, kirim = rakit
    keadaan["tahan"] = asyncio.Event()
    k = uuid.uuid4().hex
    pertama = asyncio.create_task(kirim(k))
    while not keadaan["n"]:
        await asyncio.sleep(0)
    r = await kirim(k)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "IDEMPOTENT_IN_PROGRESS")
    assert r.headers["x-idempotency-retry"] == "true" and int(r.headers["retry-after"]) >= 1
    keadaan["tahan"].set()
    assert (await pertama).json() == {"ke": 1}
    r = await kirim(k)
    assert (r.json(), r.headers["x-idempotent-replay"], keadaan["n"]) == ({"ke": 1}, "true", 1)


async def test_UANG02_dokumen_sedang_diproses_tidak_disimpan(rakit):
    keadaan, kirim = rakit
    keadaan["jawab"] = lambda n: (409, {"detail": {"code": "SAGA_IN_PROGRESS", "message": "x"}}) if n == 1 else (200, {"ke": n})
    k = uuid.uuid4().hex
    r = await kirim(k)
    assert r.status_code == 409 and r.headers["x-idempotency-retry"] == "true"
    assert (await kirim(k)).json() == {"ke": 2}


async def test_UANG02_penolakan_bisnis_tetap_disimpan(rakit):
    keadaan, kirim = rakit
    keadaan["jawab"] = lambda n: (409, {"detail": {"code": "STATE_CHANGED", "message": "x"}})
    k = uuid.uuid4().hex
    r = await kirim(k)
    assert r.status_code == 409 and "x-idempotency-retry" not in r.headers
    r = await kirim(k)
    assert r.headers["x-idempotent-replay"] == "true" and keadaan["n"] == 1


async def test_UANG02_terputus_diberi_tahu_dulu_lalu_diambil_alih_sekali(rakit, db):
    import idempotency as idem
    keadaan, kirim = rakit
    k = uuid.uuid4().hex
    await kirim(k)
    assert keadaan["n"] == 1
    lama = datetime.now(timezone.utc) + timedelta(days=idem.TTL_DAYS) - timedelta(minutes=idem.PUTUS_MENIT + 1)
    await db.idempotency_keys.update_one({"key": k}, {"$set": {"status": "in_progress", "expires_at": lama},
                                                      "$unset": {"code": "", "body": ""}})
    r = await kirim(k)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "IDEMPOTENT_STALE")
    assert r.headers["x-idempotency-retry"] == "true" and keadaan["n"] == 1
    hasil = await asyncio.gather(*[kirim(k) for _ in range(6)])
    assert keadaan["n"] == 2   # hanya satu yang mengambil alih
    assert all(h.status_code == 200 and h.json() == {"ke": 2} or h.json()["detail"]["code"] == "IDEMPOTENT_IN_PROGRESS"
               for h in hasil)


async def test_UANG02_baru_sebentar_belum_dianggap_terputus(rakit, db):
    keadaan, kirim = rakit
    k = uuid.uuid4().hex
    await kirim(k)
    await db.idempotency_keys.update_one({"key": k}, {"$set": {"status": "in_progress"}})
    for _ in range(2):
        assert (await kirim(k)).json()["detail"]["code"] == "IDEMPOTENT_IN_PROGRESS"
    assert keadaan["n"] == 1


def test_UANG04_semua_pintu_antrean_hp_mengenali_kunci():
    """Antrean HP mengirim ulang dengan kunci yang sama; pintu yang tidak dikenali server akan mencatat dua kali."""
    import re
    from pathlib import Path

    from idempotency import is_idempotent_path
    akar = Path(__file__).resolve().parents[2] / "frontend" / "src"
    pintu = set()
    for f in [*akar.rglob("*.jsx"), *akar.rglob("*.js")]:
        if "__tests__" in f.parts:
            continue
        teks = f.read_text(encoding="utf-8")
        for m in re.findall(r"(?:offlinePost\(|url: )`\$\{API\}(/[^`]+)`", teks if "offlineQueue" in teks or f.name == "offlineQueue.js" else ""):
            pintu.add("/api" + re.sub(r"\$\{[^}]+\}", "ID1", m))
    assert {"/api/sales-orders", "/api/ar-receipts", "/api/crm/leads", "/api/inbound/tasks/ID1/scan-receive"} <= pintu
    assert [p for p in sorted(pintu) if not is_idempotent_path(p)] == []
