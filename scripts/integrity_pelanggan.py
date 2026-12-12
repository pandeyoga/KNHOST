"""PLG-T6 — invarian PELANGGAN = TOKO (lapisan `pelanggan` di `verify_data_integrity.py`).

INV-PLG-01  paling banyak SATU baris riwayat pemilik terbuka (`customer_owner_history.terbuka`) per pelanggan; bila
            pelanggan sudah punya riwayat, baris terbukanya = `assigned_sales_id` + `entity_id` pelanggan. Pelanggan
            tanpa baris riwayat sama sekali (data lama sebelum skrip isi-awal Task 13) dilewati untuk bagian kesamaan.
INV-PLG-02  PIC tim sales (`sales_team`, `role == "pic"`) = `assigned_sales_id` bila tim tidak kosong.

`periksa_pelanggan(db)` murni (dipakai uji); `layer_pelanggan_invariants(db)` melapor lewat `line`/`results` milik
`verify_data_integrity` (modul tuan rumah, bila dimuat) atau mencetak biasa."""
from __future__ import annotations

import sys
from typing import Any, Dict, List


async def periksa_pelanggan(db) -> Dict[str, Any]:
    """→ `{checked, plg01: [teks], plg02: [teks]}`; daftar kosong = bersih."""
    terbuka: Dict[str, List[Dict[str, Any]]] = {}
    ada_riwayat = set()
    async for h in db.customer_owner_history.find({}, {"_id": 0, "customer_id": 1, "sales_id": 1, "entity_id": 1,
                                                       "terbuka": 1}):
        ada_riwayat.add(h["customer_id"])
        if h.get("terbuka"):
            terbuka.setdefault(h["customer_id"], []).append(h)
    plg01: List[str] = []
    plg02: List[str] = []
    checked = 0
    async for c in db.customers.find({}, {"_id": 0, "id": 1, "name": 1, "assigned_sales_id": 1, "entity_id": 1,
                                          "sales_team": 1, "status": 1}):
        checked += 1
        cid, nama = c["id"], c.get("name") or c["id"]
        baris = terbuka.get(cid, [])
        if len(baris) > 1:
            plg01.append(f"{nama} ({cid}): {len(baris)} baris pemilik terbuka")
        elif cid in ada_riwayat and c.get("status") != "merged":
            b = baris[0] if baris else None
            if b is None:
                if c.get("assigned_sales_id"):
                    plg01.append(f"{nama} ({cid}): punya riwayat tapi tanpa baris terbuka, pemegang "
                                 f"{c.get('assigned_sales_id')}")
            elif (b.get("sales_id") or "") != (c.get("assigned_sales_id") or "") or \
                    (b.get("entity_id") or "") != (c.get("entity_id") or ""):
                plg01.append(f"{nama} ({cid}): baris terbuka {b.get('sales_id')}/{b.get('entity_id')} ≠ pelanggan "
                             f"{c.get('assigned_sales_id')}/{c.get('entity_id')}")
        tim = c.get("sales_team") or []
        if tim:
            pic = next((m for m in tim if m.get("role") == "pic"), None)
            if (pic or {}).get("sales_id") != c.get("assigned_sales_id"):
                plg02.append(f"{nama} ({cid}): PIC tim {(pic or {}).get('sales_id') or '-'} ≠ pemegang "
                             f"{c.get('assigned_sales_id') or '-'}")
    return {"checked": checked, "plg01": plg01, "plg02": plg02}


def _tuan():
    for nama in ("verify_data_integrity", "__main__"):
        m = sys.modules.get(nama)
        if m is not None and hasattr(m, "line") and hasattr(m, "results"):
            return m
    return None


async def layer_pelanggan_invariants(db):
    m = _tuan()
    if m is None:
        def lapor(tag, _w, msg, detail=""):
            print(f"[{tag}] {msg} {detail}".strip())
        hasil = {"pass": 0, "fail": 0, "warn": 0}
        merah, hijau, judul = None, None, ""
    else:
        lapor, hasil, merah, hijau, judul = m.line, m.results, m.R, m.G, f"\n{m.C}{m.B}PLG — Pelanggan = toko (PLG-T6){m.X}"
    if judul:
        print(judul)
    try:
        r = await periksa_pelanggan(db)
    except Exception as exc:  # noqa: BLE001 — penjaga tidak boleh buta diam-diam
        hasil["fail"] += 1
        lapor("FAIL", merah, f"INV-PLG: pelanggan tidak bisa diperiksa ({exc.__class__.__name__}: {exc})")
        return
    for kode, kunci, ket in (("INV-PLG-01", "plg01", "riwayat pemilik terbuka tidak konsisten dengan pelanggan"),
                             ("INV-PLG-02", "plg02", "PIC tim sales ≠ pemegang toko")):
        if r[kunci]:
            hasil["fail"] += 1
            lapor("FAIL", merah, f"{kode}: {len(r[kunci])} pelanggan — {ket}: {r[kunci][:5]}",
                  "→ pindahkan lewat pintu kepemilikan (`customer_ownership`), bukan sunting kolom langsung")
        else:
            hasil["pass"] += 1
            lapor("PASS", hijau, f"{kode}: {r['checked']} pelanggan konsisten")
