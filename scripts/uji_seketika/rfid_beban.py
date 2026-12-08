"""DS-T19 — uji beban kecil sinyal RFID (rencana Task 19 Step 2; spec §13; ulasan akhir perluasan I4).

20 lintasan gerbang berturut-turut lewat jalur READER sungguhan (X-Device-Key, perangkat uji dari `rfid_data_uji.py`),
dua seri:
  * `rapat`  — 20 lintasan kosong tanpa jeda (penggabungan 250 ms hub ikut bekerja);
  * `berjeda` — 20 lintasan berjeda 300 ms (> jendela gabung, jadi tiap kejadian menjadi event sendiri = batas atas
    per lintasan); lintasan ke-10 = lintasan OUT ber-SJ uji (pemetaan shipment, roll bertag uji).
Batas: sinyal ≤ 3 per lintasan (dibuka `rfid_passage_open`, ditutup = sinyal permintaan close, transaksi
`rfid_gate_txn`) + 1 per dokumen sumber tambahan; `overflow` tetap 0. Sinyal dihitung per jenis dari aliran SSE admin
(`/api/live?topics=rfid`) — `/api/live/status` tidak memecah per jenis event (`by_kind` = jenis koneksi), jadi status
dicatat untuk `signals_per_min`, `overflow`, dan hitungan aturan PT (`rules`) sebelum/sesudah.

    python /app/scripts/uji_seketika/rfid_beban.py --data /app/.work/uji_seketika/rfid_data_uji.json \
        --api http://127.0.0.1:8001/api --out /app/.work/uji_seketika/rfid_beban.json
"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rfid_lintasan as rl  # noqa: E402

JUMLAH = 20
JEDA_BERJEDA_S = 0.3
TENANG_S = 3.0          # sesudah lintasan terakhir: tunggu sampai 3 dtk tanpa sinyal rfid baru (transaksi latar selesai)
KIND_BUKA, KIND_TXN = "rfid_passage_open", "rfid_gate_txn"


async def aliran(client: httpx.AsyncClient, api: str, token: str, st: Dict[str, Any]) -> None:
    try:
        async with client.stream("GET", f"{api}/live", params={"topics": "rfid"},
                                 headers={"Authorization": f"Bearer {token}"}) as r:
            st["http"] = r.status_code
            jenis = None
            async for baris in r.aiter_lines():
                if baris.startswith("event: "):
                    jenis = baris[7:].strip()
                    st["event"][jenis] = st["event"].get(jenis, 0) + 1
                elif baris.startswith("data: ") and jenis == "change":
                    d = json.loads(baris[6:])
                    st["sinyal"].append({"t": time.time(), "seq": d["seq"], "kind": d.get("kind") or "",
                                         "topics": d.get("topics"), "exact": d.get("exact"),
                                         "entity_ids": d.get("entity_ids"), "ids": d.get("ids")})
                elif baris.startswith("data: ") and jenis == "bye":
                    st["bye"].append(baris[6:])
                elif not baris:
                    jenis = None
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        st["galat"] = f"{type(exc).__name__}: {exc}"[:200]


async def status(client: httpx.AsyncClient, api: str, token: str) -> Dict[str, Any]:
    r = await client.get(f"{api}/live/status", headers={"Authorization": f"Bearer {token}"})
    return r.json() if r.status_code == 200 else {"http": r.status_code}


def golong(ev: Dict[str, Any]) -> str:
    if ev["kind"] == KIND_BUKA:
        return "dibuka"
    if ev["kind"] == KIND_TXN:
        return "transaksi"
    if ev["kind"] == "" and sorted(ev["topics"] or []) == ["inventory", "rfid", "wms"]:
        return "ditutup (permintaan close)"
    return f"lain:{ev['kind'] or '(permintaan)'}:{','.join(ev['topics'] or [])}"


async def tunggu_tenang(st: Dict[str, Any], maks: float = 30.0) -> None:
    t0 = time.time()
    while time.time() - t0 < maks:
        akhir = st["sinyal"][-1]["t"] if st["sinyal"] else 0
        if time.time() - akhir >= TENANG_S:
            return
        await asyncio.sleep(0.2)


async def seri(nama: str, dev: Dict[str, Any], api: str, st: Dict[str, Any], jeda: float, sj=None) -> Dict[str, Any]:
    await tunggu_tenang(st)
    i0 = len(st["sinyal"])
    t_mulai = time.time()
    lintas: List[Dict[str, Any]] = []
    for n in range(1, JUMLAH + 1):
        if sj and n == 10:
            res = await asyncio.to_thread(rl.lintasan, api, dev, "full_load", sj["epcs"])
            res["sj"] = sj["sj"]
        else:
            res = await asyncio.to_thread(rl.lintasan, api, dev, "empty")
        res["ms_lintasan"] = res.get("t_close_ms", rl.ms()) - res["t_mulai_ms"]
        lintas.append({k: res.get(k) for k in ("local_passage_id", "skenario", "verdict", "reason_codes", "sources",
                                                 "status_close", "galat", "ms_lintasan", "sj")})
        if jeda:
            await asyncio.sleep(jeda)
    t_akhir_close = time.time()
    await tunggu_tenang(st)
    ev = st["sinyal"][i0:]
    per = {}
    for e in ev:
        per[golong(e)] = per.get(golong(e), 0) + 1
    dokumen = sum(len(x.get("sources") or []) for x in lintas)
    tambahan = sum(max(0, len(x.get("sources") or []) - 1) for x in lintas)
    batas = 3 * JUMLAH + tambahan
    txn_dok = [e for e in ev if e["kind"] == KIND_TXN and e["exact"]]
    return {"seri": nama, "jeda_s": jeda, "lintasan": lintas, "durasi_lintasan_s": round(t_akhir_close - t_mulai, 2),
            "sinyal_total": len(ev), "per_jenis": per, "dokumen_sumber": dokumen, "dokumen_tambahan": tambahan,
            "batas": batas, "per_lintasan": round(len(ev) / JUMLAH, 2), "lulus_batas": len(ev) <= batas,
            "galat_lintasan": [x for x in lintas if x.get("galat") or x.get("status_close") != 200],
            "txn_dokumen": [{"topics": e["topics"], "entity_ids": e["entity_ids"], "ids": e["ids"]} for e in txn_dok],
            "sinyal": [{"dt_ms": round((e["t"] - t_mulai) * 1000), "seq": e["seq"], "jenis": golong(e)} for e in ev]}


async def utama(a) -> Dict[str, Any]:
    data = json.loads(Path(a.data).read_text(encoding="utf-8"))
    dev, sj = data["device"], data.get("sj")
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{a.api}/auth/login", json={"email": a.email, "password": a.sandi})
        r.raise_for_status()
        token = r.json()["token"]
    st: Dict[str, Any] = {"event": {}, "sinyal": [], "bye": []}
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=None)) as c:
        task = asyncio.create_task(aliran(c, a.api, token, st))
        await asyncio.sleep(1.0)
        tel = await asyncio.to_thread(rl.telemetri, a.api, dev)   # detak segar: aturan kesehatan tetap tidak aktif
        s0 = await status(c, a.api, token)
        hasil = {"mulai": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "telemetri": tel["status"], "status_awal": s0,
                 "seri": []}
        hasil["seri"].append(await seri("rapat", dev, a.api, st, 0.0))
        hasil["seri"].append(await seri("berjeda", dev, a.api, st, JEDA_BERJEDA_S, sj))
        hasil["status_akhir"] = await status(c, a.api, token)
        hasil["aliran"] = {"http": st.get("http"), "event": st["event"], "bye": st["bye"], "galat": st.get("galat")}
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        async with httpx.AsyncClient(timeout=30) as c2:
            await c2.post(f"{a.api}/auth/logout", headers={"Authorization": f"Bearer {token}"})
    s1 = hasil["status_akhir"]
    hasil["overflow_naik"] = (s1.get("overflow") or 0) - (s0.get("overflow") or 0)
    hasil["rules_naik"] = {k: (s1.get("rules") or {}).get(k, 0) - (s0.get("rules") or {}).get(k, 0) for k in (s1.get("rules") or {})}
    hasil["lulus"] = all(x["lulus_batas"] and not x["galat_lintasan"] for x in hasil["seri"]) and hasil["overflow_naik"] == 0 \
        and not st["bye"]
    return hasil


def main() -> int:
    p = argparse.ArgumentParser(description="Uji beban sinyal lintasan gerbang (DS-T19)")
    p.add_argument("--data", required=True)
    p.add_argument("--api", default="http://127.0.0.1:8001/api")
    p.add_argument("--email", default="admin@kainnusantara.id")
    p.add_argument("--sandi", default="demo12345")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    hasil = asyncio.run(utama(a))
    Path(a.out).write_text(json.dumps(hasil, indent=2, ensure_ascii=False), encoding="utf-8")
    for s in hasil["seri"]:
        print(f"[{s['seri']}] {JUMLAH} lintasan dalam {s['durasi_lintasan_s']} dtk · sinyal {s['sinyal_total']} "
              f"(batas {s['batas']}) · per jenis {json.dumps(s['per_jenis'], ensure_ascii=False)} · "
              f"galat lintasan {len(s['galat_lintasan'])}")
    print(f"overflow naik {hasil['overflow_naik']} · bye {hasil['aliran']['bye']} · rules naik {hasil['rules_naik']} · "
          f"{'LULUS' if hasil['lulus'] else 'TIDAK LULUS'}")
    return 0 if hasil["lulus"] else 1


if __name__ == "__main__":
    sys.exit(main())
