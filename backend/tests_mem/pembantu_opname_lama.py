"""PP-18 (A03) — opname per barang sudah ditutup: alamat menambah dan mengisi barangnya hilang, dan yang belum disetujui tidak bisa disetujui lagi. Yang masih
hidup hanya penerusannya: opname yang sudah mulai diterapkan ke stok sebelum pemasangan harus tetap tuntas, satu kali. Berkas ini menyiapkan sesi seperti
yang ditulis alamat lamanya, dan `persetujuan_lama` menempatkan ujinya sebelum cara itu ditutup."""
from __future__ import annotations

from typing import Any, Dict

import pytest

from core_utils import new_id, now_iso


@pytest.fixture
def persetujuan_lama(monkeypatch):
    from routers import cycle_count as cc
    monkeypatch.setattr(cc, "_per_barang_masih_boleh", lambda s: True)


async def sesi_barang(klien, h: Dict[str, str], wh: str, prod: str, fisik: Dict[str, Any], *, nama: str = "Opname dua", rak: str = "", kode: str = "",
                      kirim: bool = True) -> str:
    """Opname per barang dari sebelum ditutup: satu baris per PT di `fisik` ({pt: jumlah dihitung, None = belum dihitung}); `kirim` = sudah dikirim."""
    from db import db
    from services.stock_count_service import scope_qty
    r = await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": wh, "name": nama})
    assert r.status_code == 200, r.text[:300]
    s, p = r.json(), await db.products.find_one({"id": prod}, {"_id": 0}) or {}
    items = []
    for e, n in sorted(fisik.items()):      # urutan alamat lamanya: menurut PT
        items.append({"id": new_id("cci"), "product_id": prod, "sku": p.get("sku"), "product_name": p.get("name"), "bin_id": rak, "bin_code": kode, "owner_entity_id": e,
                      "expected_qty": await scope_qty(prod, wh, e, rak), "expected_scope": "bin" if rak else "warehouse", "expected_snapshot_at": now_iso(),
                      "actual_qty": n, "status": "pending" if n is None else "counted", "notes": "", "created_at": now_iso(),
                      **({} if n is None else {"counted_at": now_iso(), "counted_by": s["created_by"]})})
    beda = [{"item_id": i["id"], **{k: i[k] for k in ("product_id", "sku", "product_name", "owner_entity_id", "bin_id", "expected_qty", "actual_qty")},
             "difference": round(float(i["actual_qty"]) - i["expected_qty"], 4)} for i in items if i["actual_qty"] is not None and abs(float(i["actual_qty"]) - i["expected_qty"]) > 0.001]
    await db.cycle_count_sessions.update_one({"id": s["id"]}, {"$set": {"items": items, **({
        "status": "submitted", "discrepancies": beda, "submitted_by": s["created_by"], "submitted_by_id": s["created_by_id"], "submitted_at": now_iso()} if kirim else {})}})
    return s["id"]
