"""G3 tinjauan ulang (putaran terakhir) — regresi gelombang perbaikan nominal.

Bukti peninjau (`scratchpad/g3fin/probe-izin4/`):
* `test_probe4_hitung_total.py` — HITUNGAN bukan uang tersamar "••••": `/price-approvals/stats/summary .total`,
  `/sample-orders/stats/summary .total/.paid`, `/sales/my-rank .total`; sebaliknya heuristik saudara (`total` bulat
  bersaudara `items`) membuka `pricing.total` UANG bilangan bulat (gagal-terbuka). Kini hitungan didaftarkan PER JALUR
  (`nominal_registry.HITUNGAN_JALUR`), heuristik dicabut.
* `test_probe4_kwitansi.py`, `test_probe4_assess.py` — blok `variance` kwitansi (`funds`, `expected`, `capacity`,
  `boundary`, `delta`), `open-orders.due_now`, dan `/payment-variances/assess` (expected, delta, targets[], kalimat
  "Sisa Rp …") utuh untuk peran tanpa harga jual.
* M39 untuk kwitansi: `ar_receipt.create` & `payment_report.decide` (mencatat kwitansi beralokasi) BERPRASYARAT
  `nominal.harga_jual` — pemegang bawaan semuanya sudah memegangnya (pemberian awal & PRT9 tidak berubah).
"""
from __future__ import annotations

import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
MASK = "••••"
TOK = re.compile(r"7\.?773\.?119|4\.?442\.?002|3\.?331\.?117|3\.?442\.?002|1\.?500\.?000")


def _bocor(o, path=""):
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            out += _bocor(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            out += _bocor(v, f"{path}[{i}]")
    elif TOK.search(str(o)):
        out.append((path, str(o)[:160]))
    return out


async def _peran_tanpa_harga(klien, kepala_admin, label: str, tambah: dict | None = None) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji putaran terakhir"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    for res, acts in (tambah or {}).items():
        perms[res] = sorted(set(perms.get(res, [])) | set(acts))
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


async def test_G3C_FX4_U1_hitungan_tetap_angka(klien, db, kepala_admin, akun, sesi):
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga FX4 U1"), entitas=(KSC,))
    h = await sesi(u, entitas=KSC)
    await db.sales_orders.insert_one({"id": f"sos_fx4_{uuid.uuid4().hex[:6]}", "number": "SOS-FX4", "entity_id": KSC,
                                      "customer_id": "c", "status": "approved", "order_type": "sample",
                                      "sample_billing": "paid", "grand_total": 7773119.0, "sales_id": u["id"],
                                      "created_by_id": u["id"], "created_at": "2026-11-29T05:00:00+00:00"})
    pa = (await klien.get("/api/price-approvals/stats/summary", headers=h)).json()
    assert isinstance(pa["total"], int) and isinstance(pa["pending"], int), pa
    so = (await klien.get("/api/sample-orders/stats/summary", headers=h)).json()
    assert isinstance(so["total"], int) and isinstance(so["paid"], int) and isinstance(so["free"], int), so
    assert so["paid_value"] == MASK and not _bocor(so)                             # nilai sample berbayar = uang
    r = await klien.get("/api/sales/my-rank", headers=h)
    if r.status_code == 200:
        assert isinstance(r.json()["total"], int) and r.json()["total_sales"] == MASK, r.json()


def test_G3C_FX4_U2_hitungan_per_jalur_bukan_heuristik_saudara():
    """`total` bulat bersaudara `items` di jalur yang TIDAK mendaftarkannya sebagai hitungan = uang (gagal-tertutup)."""
    import nominal_registry as nr
    from services import nominal
    body = {"id": "od1", "pricing": {"mode": "items", "items": [{"total": 7773119.0}], "total": 7773119}}
    out = nominal.samarkan_jalur(body, "dokumen_penjualan", frozenset({"harga_jual"}), path="/api/special-orders/od1")
    assert out["pricing"]["total"] == MASK and out["pricing"]["items"][0]["total"] == MASK
    assert not hasattr(nr, "HITUNG_TOTAL_SAUDARA")
    cn = nominal.samarkan_jalur({"items": [], "total": 3, "total_amount": 7773119.0}, "piutang_pesanan",
                                frozenset({"harga_jual"}), path="/api/credit-notes")
    assert cn["total"] == 3 and cn["total_amount"] == MASK
    j = nominal.samarkan_jalur({"grand_total": 1.0, "progress": {"done": 7, "skipped": 1, "total": 9}},
                               "dokumen_penjualan", frozenset({"harga_jual"}), path="/api/sales-orders/so1/journey")
    assert j["progress"] == {"done": 7, "skipped": 1, "total": 9} and j["grand_total"] == MASK
    for rx, kunci in nr.HITUNGAN_JALUR:              # setiap entri menunjuk jalur terdaftar
        assert nominal.jalur_untuk(rx.strip("^$").replace("[^/]+", "x").replace("(admin|manager)", "admin")), rx


async def test_G3C_FX4_U3_kwitansi_berprasyarat_lihat_harga(klien, db, kepala_admin, akun, sesi, peran_tanpa_acuan):
    import nominal_registry as nr
    from permissions_config import DEFAULT_PERMISSIONS
    for pas in (("ar_receipt", "create"), ("payment_report", "decide")):
        assert nr.PRASYARAT[pas] == "harga_jual"
        pemegang = [r for r, p in DEFAULT_PERMISSIONS.items() if pas[1] in (p.get(pas[0]) or [])]
        assert pemegang and all("harga_jual" in (DEFAULT_PERMISSIONS[r].get("nominal") or []) for r in pemegang), pas
    rid = await peran_tanpa_acuan({"ar_receipt": ["view", "create"], "customer": ["view"]}, label="FX4 kwitansi tanpa")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    me = (await klien.get("/api/auth/me", headers=h)).json()["permissions"]
    assert "create" not in (me.get("ar_receipt") or []) and "view" in me["ar_receipt"]
    r = await klien.post("/api/ar-receipts", headers=h, json={"customer_id": "c", "amount": 1000, "method": "transfer"})
    assert r.status_code == 403, r.text
    rid2 = await peran_tanpa_acuan({"ar_receipt": ["view", "create"], "nominal": ["harga_jual"]},
                                   label="FX4 kwitansi dengan")
    me2 = (await klien.get("/api/auth/me", headers=await sesi(await akun(rid2, entitas=(KSC,)), entitas=KSC))).json()
    assert "create" in me2["permissions"]["ar_receipt"]


async def test_G3C_FX4_U4_kwitansi_variance_due_now_dan_takaran(klien, db, kepala_admin, akun, sesi, monkeypatch):
    from services import pay_hold_service as phs
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fx4"
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga FX4 U4",
                                            tambah={"payment_variance": ["view"]}), entitas=(KSC,))
    h = await sesi(u, entitas=KSC)
    sid = f"so_fx4_{uuid.uuid4().hex[:6]}"
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-FX4-{sid[-4:]}", "entity_id": KSC, "customer_id": cid,
        "customer_name": cust.get("name") or "Toko FX4", "status": "approved", "order_type": "regular",
        "payment_status": "partial", "grand_total": 7773119.0, "paid_total": 3331117.0,
        "payments": [{"amount": 3331117.0}], "payment_term_code": "NET30", "created_at": "2026-09-20T05:00:00+00:00",
        "sales_id": u["id"], "created_by_id": u["id"], "items": []})

    async def _sisa(o):
        return 1500000.0 if (o or {}).get("id") == sid else None
    monkeypatch.setattr(phs, "sisa_wajib_sebelum_gudang", _sisa)
    r = await klien.get("/api/ar-receipts/open-orders", params={"customer_id": cid}, headers=h)
    mine = [x for x in r.json() if x.get("order_id") == sid]
    assert mine and not _bocor(mine), _bocor(mine)
    assert mine[0]["due_now"] == MASK
    arid = f"ar_fx4_{uuid.uuid4().hex[:6]}"
    await db.ar_receipts.insert_one({
        "id": arid, "number": f"KW-FX4-{arid[-4:]}", "entity_id": KSC, "customer_id": cid, "customer_name": "Toko FX4",
        "amount": 7773119.0, "status": "posted", "method": "transfer", "receipt_date": "2026-11-29",
        "allocations": [{"order_id": sid, "order_number": "SO-FX4", "amount": 4442002.0}],
        "variance": {"expected": 4442002.0, "funds": 7773119.0, "capacity": 4442002.0, "boundary": 4442002.0,
                     "boundary_label": "sisa tagihan", "delta": 3331117.0, "direction": "over", "tolerance": 1000.0,
                     "needs_decision": True, "target_order_ids": [sid], "explain": ["Lebih bayar Rp 3.331.117"]},
        "created_at": "2026-11-29T05:00:00+00:00"})
    for url in (f"/api/ar-receipts/{arid}", f"/api/ar-receipts?customer_id={cid}",
                f"/api/ar-receipts?customer_id={cid}&page=1&page_size=20"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 200 and not _bocor(r.json()), (url, _bocor(r.json()))
    v = (await klien.get(f"/api/ar-receipts/{arid}", headers=h)).json()["variance"]
    assert v["direction"] == "over" and v["needs_decision"] is True and v["boundary_label"] == "sisa tagihan"
    r = await klien.post("/api/payment-variances/assess", headers=h,
                         json={"customer_id": cid, "amount": 1000000, "allocations": [{"order_id": sid, "amount": 1000000}]})
    assert r.status_code == 200, r.text
    assert not _bocor(r.json()), _bocor(r.json())
    assert any("Rp ••••" in (o.get("help") or "") for o in r.json().get("options") or []), r.json().get("options")


#: `total` bilangan bulat yang MEMANG uang (jumlah sisa yang kebetulan 0 → `round(sum([]), 2)` = 0 bulat) — tetap tersamar.
TOTAL_UANG = {("/api/penjualan-saya/ringkasan", ".outstanding.total"), ("/api/penjualan-saya/outstanding", ".ringkas.total")}


def _total_bulat(o, path=""):
    out = []
    if isinstance(o, dict):
        if isinstance(o.get("total"), int) and not isinstance(o.get("total"), bool):
            out.append(f"{path}.total")
        for k, v in o.items():
            out += _total_bulat(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o[:5]):
            out += _total_bulat(v, f"{path}[{i}]")
    return out


def _ambil(o, path):
    for part in re.findall(r"\.([^.\[]+)|\[(\d+)\]", path):
        k, i = part
        o = o[int(i)] if i else o[k]
    return o


async def test_G3C_FX4_U5_sapuan_hitungan_total_ratchet(klien, db, kepala_admin):
    """Bentuk probe `test_probe4_hitung_total.py`: setiap `total` BULAT di jalur GET terdaftar yang menjadi "••••" untuk
    kelompok harga jual tersembunyi wajib berupa uang yang terdaftar (`TOTAL_UANG`); hitungan didaftarkan di
    `nominal_registry.HITUNGAN_JALUR`."""
    import asyncio

    import server
    from services import nominal
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fx4"
    so = await db.sales_orders.find_one({"entity_id": KSC}, {"_id": 0, "id": 1}) or {}
    sid = so.get("id") or "so_x"
    salah, diuji, seen = [], 0, set()
    for rt in server.app.routes:
        path = getattr(rt, "path", "")
        if not path.startswith("/api/") or "GET" not in (getattr(rt, "methods", None) or set()):
            continue
        url = re.sub(r"\{customer_id\}|\{cid\}|\{party_id\}", cid, path)
        url = re.sub(r"\{[^}]+\}", sid, url)
        jenis = nominal.jalur_untuk(url)
        if not jenis or ":" in jenis or jenis.startswith("papan") or url in seen:
            continue
        seen.add(url)
        try:
            resp = await asyncio.wait_for(klien.get(url, headers=kepala_admin), timeout=15)
        except Exception:  # noqa: BLE001
            continue
        if resp.status_code != 200 or "json" not in resp.headers.get("content-type", ""):
            continue
        body = resp.json()
        out = nominal.samarkan_jalur(body, jenis, frozenset({"harga_jual"}), path=url.split("?")[0])
        diuji += 1
        for p in _total_bulat(body):
            try:
                sesudah = _ambil(out, p)
            except (KeyError, IndexError, TypeError):
                continue
            if sesudah == MASK and (url.split("?")[0], p) not in TOTAL_UANG:
                salah.append(f"{url} {p}")
    assert diuji >= 30, diuji
    assert not salah, "hitungan bukan uang tersamar (daftarkan di HITUNGAN_JALUR atau TOTAL_UANG): " + "; ".join(salah)
