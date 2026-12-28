"""Iter 323 — dua kiriman pembayaran yang sama pada saat bersamaan, lewat Uang Masuk (`POST /ar-receipts`).

Skenario:
- 3 ronde, tiap ronde 2× kiriman berkunci sama (`Idempotency-Key`) dengan amount=800+ronde (800, 801, 802).
- Tiap ronde: yang kedua ditahan (409 IDEMPOTENT_IN_PROGRESS) atau mendapat jawaban kwitansi yang sama; tidak ada 5xx.
- Total paid_total naik tepat 800+801+802=2403; kwitansi bertambah tepat 3; dokumen tanpa saga_lock.
- Pembayaran baru sebesar 802 (kunci baru) = 200: membayar jumlah yang sama dua kali memang sah.
"""
import asyncio
import os
import pathlib
import sys

import uuid

import httpx

from bantu_bayar import bayar, kwitansi

ROOT = pathlib.Path(__file__).resolve().parent.parent
for line in (ROOT / "frontend/.env").read_text().splitlines():
    if line.startswith("REACT_APP_BACKEND_URL=") and not os.environ.get("REACT_APP_BACKEND_URL"):
        os.environ["REACT_APP_BACKEND_URL"] = line.split("=", 1)[1].strip().strip('"')
API = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") + "/api"
FAILS = []


def check(name, ok, info=""):
    print(("PASS " if ok else "FAIL ") + name + (f" — {info}" if info else ""))
    if not ok:
        FAILS.append(name)


async def login(email, pw="demo12345"):
    c = httpx.AsyncClient(base_url=API, timeout=60)
    r = await c.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    c.headers["X-Entity-Id"] = "ent_ksc"
    return c


def extract_code(resp):
    try:
        j = resp.json()
    except Exception:
        return ""
    d = j.get("detail") if isinstance(j, dict) else None
    if isinstance(d, dict):
        return d.get("code") or ""
    return ""


async def main():
    from pymongo import MongoClient
    db = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[
        os.environ.get("DB_NAME", "test_database")]
    admin = await login("admin@kainnusantara.id")

    # Cari SO KSC yang belum lunas dan cukup outstanding untuk 3×~802 + 1×802 = ~3207
    needed = 800 + 801 + 802 + 802 + 5
    so = None
    for cand in db.sales_orders.find({
        "entity_id": "ent_ksc",
        "status": {"$in": ["confirmed", "shipped", "done", "delivered"]},
        "payment_status": {"$ne": "paid"},
        "saga_lock": {"$exists": False},
        "order_type": {"$ne": "sample"},
    }, {"_id": 0}):
        gt = float(cand.get("grand_total") or 0)
        paid0 = float(cand.get("paid_total") or 0)
        if gt - paid0 >= needed:
            so = cand
            break
    check("ada SO KSC belum lunas cukup untuk 3+1 ronde", bool(so),
          f"needed_outstanding={needed}")
    if not so:
        print("\nGAGAL:", FAILS)
        return 1

    paid0 = float(so.get("paid_total") or 0)
    n_inv0 = kwitansi(db, so)
    print(f"SO {so['number']} id={so['id']} gt={so.get('grand_total')} paid0={paid0} n_inv0={n_inv0}")

    winners_sum = 0.0
    for r_idx in range(3):
        amt = 800.0 + r_idx  # 800, 801, 802
        kunci = f"probe323-{uuid.uuid4().hex}"
        rs = await asyncio.gather(*[bayar(admin, db, so, amt, kunci) for _ in range(2)])
        codes = sorted(x.status_code for x in rs)
        code_reasons = [extract_code(x) for x in rs]
        no_5xx = all(x.status_code < 500 for x in rs)
        r409 = next((x for x in rs if x.status_code == 409), None)
        reason = extract_code(r409) if r409 else ""
        nomor = {x.json().get("id") for x in rs if x.status_code == 200}
        check(f"ronde{r_idx+1} amt={amt}: tidak ada 5xx", no_5xx, f"codes={codes}")
        check(f"ronde{r_idx+1} amt={amt}: satu kwitansi, yang kedua ditahan atau mendapat jawaban yang sama",
              codes in ([200, 200], [200, 409]) and len(nomor) == 1,
              f"codes={codes} reasons={code_reasons} bodies={[x.text[:120] for x in rs]}")
        check(f"ronde{r_idx+1}: kode 409 = IDEMPOTENT_IN_PROGRESS",
              r409 is None or reason == "IDEMPOTENT_IN_PROGRESS", f"reason={reason!r}")
        winners_sum += amt if len(nomor) == 1 else 0

    after = db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    n_inv1 = kwitansi(db, so)
    paid_delta = round(float(after["paid_total"]) - paid0, 2)
    check("paid_total naik tepat 2403 (800+801+802)", paid_delta == 2403.0,
          f"delta={paid_delta} winners_sum={winners_sum}")
    check("kwitansi bertambah tepat 3", n_inv1 - n_inv0 == 3, f"{n_inv0}→{n_inv1}")
    check("dokumen tanpa saga_lock", "saga_lock" not in after,
          f"lock={after.get('saga_lock')}")

    r2 = await bayar(admin, db, so, 802.0)
    check("pembayaran baru amount=802 (kunci baru) → 200",
          r2.status_code == 200, f"{r2.status_code} {r2.text[:200]}")
    n_inv2 = kwitansi(db, so)
    check("kwitansi bertambah lagi tepat 1", n_inv2 - n_inv1 == 1, f"{n_inv1}→{n_inv2}")

    print("\nGAGAL:" if FAILS else "\nSEMUA PASS", FAILS)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
