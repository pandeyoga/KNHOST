"""DS-T14 (tahap 1a) — uji beban kecil "data seketika" (spec docs/superpowers/specs/2026-12-08-data-seketika-design.md §8-7).

50 aliran `GET /api/live` (httpx stream, satu token sesi admin) + 20 tulisan/dtk `POST /api/notifications/read-all`
selama 60 dtk, dijadwalkan terbuka (satu tulisan tiap 50 ms tanpa menunggu tulisan sebelumnya). Diukur: waktu jawab
tulisan (p50/p95/p99/maks), jumlah event per aliran, dan `GET /api/live/status` (koneksi, `signals_per_min`, `overflow`
— harus 0) di awal, tiap 10 dtk, dan di akhir. Jalankan sekali dengan sinyal menyala dan sekali dengan `KN_LIVE=0`:

    # di dalam kontainer backend (repo = /app); hasil JSON ke --out
    python /app/scripts/uji_seketika/beban.py --api http://127.0.0.1:8001/api --label nyala --out /app/.work/uji_seketika/beban_nyala.json
    # backend kedua tanpa sinyal (port lain, tanpa penjadwal):
    sh -c 'echo $$ > /tmp/kn_beban.pid; cd /app/backend; KN_LIVE=0 KN_DISABLE_SCHEDULER=1 exec uvicorn server:app --host 127.0.0.1 --port 8011'
    python /app/scripts/uji_seketika/beban.py --api http://127.0.0.1:8011/api --label mati --out /app/.work/uji_seketika/beban_mati.json

Catatan: `read-all` menandai notifikasi admin dibaca (`read_by`). Skrip mencatat id notifikasi yang sebelumnya belum
dibaca admin (ditambah yang terbit selama uji) dan sesudahnya mengembalikan status baca admin persis seperti semula lewat
Mongo (MONGO_URL/DB_NAME dari lingkungan backend) — hanya untuk id itu (`--tanpa-pulihkan` mematikannya).
"""
import argparse
import asyncio
import json
import math
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx


def persentil(nilai: List[float], p: float) -> Optional[float]:
    if not nilai:
        return None
    urut = sorted(nilai)
    i = max(0, min(len(urut) - 1, math.ceil(p / 100.0 * len(urut)) - 1))
    return round(urut[i], 1)


async def masuk(api: str, email: str, sandi: str) -> Dict[str, Any]:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{api}/auth/login", json={"email": email, "password": sandi})
        r.raise_for_status()
        return r.json()


async def aliran(client: httpx.AsyncClient, api: str, kepala: Dict[str, str], st: Dict[str, Any]) -> None:
    """Satu koneksi SSE: hitung event; berhenti saat dibatalkan atau server menutup."""
    try:
        async with client.stream("GET", f"{api}/live", headers=kepala) as r:
            st["status"] = r.status_code
            st["content_type"] = r.headers.get("content-type", "")
            event = None
            async for baris in r.aiter_lines():
                st["byte"] += len(baris) + 1
                if baris.startswith("event: "):
                    event = baris[7:].strip()
                    st["event"][event] = st["event"].get(event, 0) + 1
                elif baris.startswith(":"):
                    st["ping"] += 1
                elif baris.startswith("data: ") and event == "bye":
                    try:
                        st["bye"].append(json.loads(baris[6:]).get("reason"))
                    except ValueError:
                        st["bye"].append(baris[6:])
                elif not baris:
                    event = None
            st["selesai_server"] = True
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 — dicatat, bukan dilempar
        st["galat"] = f"{type(exc).__name__}: {exc}"[:200]


async def status_live(client: httpx.AsyncClient, api: str, kepala: Dict[str, str], t0: float) -> Dict[str, Any]:
    try:
        r = await client.get(f"{api}/live/status", headers=kepala)
        d = r.json() if r.status_code == 200 else {"http": r.status_code}
    except Exception as exc:  # noqa: BLE001
        d = {"galat": str(exc)[:200]}
    d["detik"] = round(time.monotonic() - t0, 1)
    return d


def _mongo():
    from pymongo import MongoClient
    return MongoClient(os.environ.get("MONGO_URL", "mongodb://mongo:27017"))[os.environ.get("DB_NAME", "test_database")]


def belum_dibaca(uid: str) -> List[Dict[str, Any]]:
    """Notifikasi yang belum dibaca `uid` (superset dari yang bisa disentuh read-all miliknya)."""
    return list(_mongo().notifications.find({"read": {"$ne": True}, "read_by": {"$ne": uid}},
                                            {"_id": 0, "id": 1, "recipient_user": 1}))


def pulihkan(uid: str, sebelum: List[Dict[str, Any]], sejak_iso: str) -> Dict[str, int]:
    """Kembalikan status baca `uid` hanya untuk notifikasi yang sebelumnya belum dibacanya, ditambah yang baru terbit
    selama uji (`created_at` ≥ `sejak_iso`) — kebalikan `mark_read`."""
    db = _mongo()
    ada = {n["id"] for n in sebelum}
    sebelum = sebelum + [n for n in db.notifications.find({"created_at": {"$gte": sejak_iso}},
                                                         {"_id": 0, "id": 1, "recipient_user": 1}) if n["id"] not in ada]
    milik = [n["id"] for n in sebelum if n.get("recipient_user") == uid]
    lain = [n["id"] for n in sebelum if n.get("recipient_user") != uid]
    a = db.notifications.update_many({"id": {"$in": milik}, "read_by": uid},
                                     {"$set": {"read": False}, "$unset": {"read_at": ""}, "$pull": {"read_by": uid}})
    b = db.notifications.update_many({"id": {"$in": lain}, "read_by": uid},
                                     {"$pull": {"read_by": uid}, "$unset": {f"read_at_by.{uid}": ""}})
    return {"pribadi": a.modified_count, "siaran": b.modified_count}


async def utama(a: argparse.Namespace) -> Dict[str, Any]:
    sesi = await masuk(a.api, a.email, a.password)
    uid = sesi["user"]["id"]
    kepala = {"Authorization": f"Bearer {sesi['token']}"}
    sejak_iso = datetime.now(timezone.utc).isoformat()
    sebelum = belum_dibaca(uid) if a.pulihkan else []

    batas_aliran = httpx.Limits(max_connections=a.streams + 5, max_keepalive_connections=a.streams + 5)
    batas_tulis = httpx.Limits(max_connections=100, max_keepalive_connections=100)
    c_aliran = httpx.AsyncClient(limits=batas_aliran, timeout=httpx.Timeout(None, connect=15))
    c_tulis = httpx.AsyncClient(limits=batas_tulis, timeout=httpx.Timeout(30))
    t0 = time.monotonic()
    st_aliran = [{"status": None, "byte": 0, "event": {}, "ping": 0, "bye": [], "selesai_server": False}
                 for _ in range(a.streams)]
    tugas_aliran = [asyncio.create_task(aliran(c_aliran, a.api, kepala, s)) for s in st_aliran]
    # tunggu aliran tersambung (atau langsung ditolak bila KN_LIVE=0), maks. 20 dtk
    batas = time.monotonic() + 20
    while time.monotonic() < batas and any(s["status"] is None and "galat" not in s for s in st_aliran):
        await asyncio.sleep(0.1)
    await asyncio.sleep(1.0)
    awal = await status_live(c_tulis, a.api, kepala, t0)

    latensi: List[float] = []
    kode: Dict[str, int] = {}

    async def tulis() -> None:
        m = time.perf_counter()
        try:
            r = await c_tulis.post(f"{a.api}{a.write_path}", headers=kepala)
            k = str(r.status_code)
        except Exception as exc:  # noqa: BLE001
            k = type(exc).__name__
        latensi.append((time.perf_counter() - m) * 1000.0)
        kode[k] = kode.get(k, 0) + 1

    jumlah = int(round(a.rate * a.duration))
    mulai = time.monotonic()
    tugas_tulis = []
    sampel = []
    berikut_sampel = mulai + 10
    for i in range(jumlah):
        jadwal = mulai + i / a.rate
        tunda = jadwal - time.monotonic()
        if tunda > 0:
            await asyncio.sleep(tunda)
        tugas_tulis.append(asyncio.create_task(tulis()))
        if time.monotonic() >= berikut_sampel:
            sampel.append(await status_live(c_tulis, a.api, kepala, t0))
            berikut_sampel += 10
    lama_kirim = time.monotonic() - mulai
    await asyncio.gather(*tugas_tulis)
    await asyncio.sleep(0.5)            # sinyal terakhir (gabung 250 ms) sampai ke aliran
    akhir = await status_live(c_tulis, a.api, kepala, t0)
    for t in tugas_aliran:
        t.cancel()
    await asyncio.gather(*tugas_aliran, return_exceptions=True)
    await c_aliran.aclose()
    await c_tulis.aclose()
    dipulihkan = pulihkan(uid, sebelum, sejak_iso) if a.pulihkan else None

    change = [s["event"].get("change", 0) for s in st_aliran]
    return {
        "label": a.label, "api": a.api, "aliran": a.streams, "tulisan_per_dtk": a.rate, "durasi_dtk": a.duration,
        "jalur_tulis": f"POST {a.write_path}",
        "tulisan": {"jumlah": len(latensi), "kode": kode, "laju_tercapai": round(jumlah / lama_kirim, 2),
                    "p50_ms": persentil(latensi, 50), "p95_ms": persentil(latensi, 95),
                    "p99_ms": persentil(latensi, 99), "maks_ms": round(max(latensi), 1) if latensi else None,
                    "rata_ms": round(sum(latensi) / len(latensi), 1) if latensi else None},
        "aliran_hasil": {
            "status_http": sorted({str(s["status"]) for s in st_aliran}),
            "content_type": sorted({s.get("content_type", "") for s in st_aliran}),
            "galat": [s["galat"] for s in st_aliran if "galat" in s][:5],
            "ditutup_server": sum(1 for s in st_aliran if s["selesai_server"]),
            "bye": sorted({str(b) for s in st_aliran for b in s["bye"]}),
            "hello": sum(s["event"].get("hello", 0) for s in st_aliran),
            "change_per_aliran": {"min": min(change), "maks": max(change), "rata": round(sum(change) / len(change), 1)},
            "ping": sum(s["ping"] for s in st_aliran),
        },
        "live_status": {"awal": awal, "sampel": sampel, "akhir": akhir,
                        "overflow_bertambah": (akhir.get("overflow", 0) or 0) - (awal.get("overflow", 0) or 0)},
        "status_baca_admin_dipulihkan": dipulihkan,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--api", default=os.environ.get("KN_API", "http://127.0.0.1:8001/api"))
    p.add_argument("--email", default=os.environ.get("KN_AKUN", "admin@kainnusantara.id"))
    p.add_argument("--password", default=os.environ.get("KN_PASS", "demo12345"))
    p.add_argument("--streams", type=int, default=50)
    p.add_argument("--rate", type=float, default=20.0)
    p.add_argument("--duration", type=float, default=60.0)
    p.add_argument("--write-path", default="/notifications/read-all")
    p.add_argument("--label", default="")
    p.add_argument("--out", default="")
    p.add_argument("--tanpa-pulihkan", dest="pulihkan", action="store_false")
    a = p.parse_args()
    hasil = asyncio.run(utama(a))
    teks = json.dumps(hasil, ensure_ascii=False, indent=2)
    print(teks)
    if a.out:
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(teks + "\n")


if __name__ == "__main__":
    main()
