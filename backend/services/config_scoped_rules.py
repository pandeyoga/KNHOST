"""KF-T5 — aturan khusus per pelanggan dan per barang (`docs/blueprint/unit/KF-T5.md`).

Kunci registry yang `scopes`-nya memuat `customer`/`product` bisa diberi nilai sendiri untuk satu pelanggan/barang.
Nilainya disimpan seperti lapisan lain di `config_values` (`scope_type` + `scope_id` = id pelanggan/barang) dan dibaca
resolver; modul ini hanya menambah tiga hal untuk layar dan penjaga tulis:

* `pastikan_sasaran_tulis` — sasaran lapisan harus ada (404) dan pelanggan harus milik PT dalam cakupan pelaku (403,
  pesan baku `resolve_requested_entity`). Lapisan pemasok/dokumen belum punya layar → 400.
* `tambah_nilai_lapisan` — butir `GET /api/config/effective?scope=…`: hanya kunci berlapis itu, plus `layer_value`
  (nilai milik pelanggan/barang itu, atau `None`) dan `inherited_value` (nilai tanpa lapisan itu: hasil PT/grup).
* `daftar_lapisan` — `GET /api/config/layers`: satu baris per pelanggan/barang yang punya nilai sendiri (nisan
  "kembali ikut aturan PT" tidak dihitung), bernama, terbaru dulu, paling banyak 200 baris.
* `beri_nama` — baris riwayat ber-lapisan pelanggan/barang diberi nama sasarannya (`scope_label`).

G3-B (4e, M13 c) — lapisan `location`: nilai milik pasangan (PT, lokasi kerja `warehouse_sites`), `scope_id` =
"<PT>|<lokasi>" (`config_resolver.lokasi_scope_id`). Sasaran sah = lokasi ada + PT ada dan dalam cakupan pelaku; nama =
"<lokasi> · <PT>".
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from db import db
from services import config_resolver as resolver

LAPISAN_KHUSUS = ("customer", "product", "location")
BELUM_TERSEDIA = ("supplier", "document")
MAKS_BARIS = 200
_KOLEKSI = {"customer": "customers", "product": "products"}
_TIDAK_ADA = {"customer": "Pelanggan tidak ditemukan.", "product": "Barang tidak ditemukan.",
              "location": "Lokasi tidak ditemukan."}
_PESAN_LOKASI = "Pilih PT dan lokasi dulu."
_HAPUS = {"customer": "Pelanggan sudah dihapus", "product": "Barang sudah dihapus", "location": "Lokasi sudah dihapus"}
_PESAN_BELUM = "Aturan khusus per pemasok atau per dokumen belum tersedia."


def periksa_lapisan(scope_type: str) -> str:
    """Lapisan aturan khusus yang sah untuk layar (`customer`/`product`); selain itu 400."""
    if scope_type in BELUM_TERSEDIA:
        raise HTTPException(status_code=400, detail=_PESAN_BELUM)
    if scope_type not in LAPISAN_KHUSUS:
        raise HTTPException(status_code=400, detail=(
            "Aturan khusus hanya bisa dibedakan per pelanggan, per barang, atau per lokasi."))
    return scope_type


async def _nama_pt(ids: Iterable[str]) -> Dict[str, str]:
    ids = [i for i in dict.fromkeys(ids) if i]
    if not ids:
        return {}
    return {d["id"]: (d.get("short_name") or d.get("legal_name") or d.get("name") or d["id"])
            async for d in db.business_entities.find({"id": {"$in": ids}},
                                                     {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1, "name": 1})}


async def nama_lokasi(scope_ids: Iterable[str]) -> Dict[str, str]:
    """G3-B — `{"<PT>|<lokasi>": "<nama lokasi> · <nama PT>"}` untuk `scope_id` lapisan lokasi yang masih ada."""
    pasang = {sid: resolver.urai_lokasi(sid) for sid in scope_ids}
    lokasi = {d["id"]: d.get("name") or "" async for d in db.warehouse_sites.find(
        {"id": {"$in": sorted({loc for _, loc in pasang.values() if loc})}}, {"_id": 0, "id": 1, "name": 1})}
    pt = await _nama_pt(ent for ent, _ in pasang.values())
    return {sid: f"{lokasi[loc]} · {pt.get(ent, ent)}" for sid, (ent, loc) in pasang.items() if loc in lokasi}


async def sasaran(scope_type: str, scope_id: str) -> Dict[str, Any]:
    """Dokumen pelanggan/barang sasaran (id, nama, PT); 404 bila tidak ada. Lokasi: pasangan PT|lokasi — bentuk salah
    400, lokasi atau PT tidak ada 404."""
    if scope_type == "location":
        ent, loc = resolver.urai_lokasi(scope_id)
        if not ent:
            raise HTTPException(status_code=400, detail=_PESAN_LOKASI)
        if not await db.warehouse_sites.find_one({"id": loc}, {"_id": 1}) or \
                not await db.business_entities.find_one({"id": ent}, {"_id": 1}):
            raise HTTPException(status_code=404, detail=_TIDAK_ADA["location"])
        return {"id": scope_id, "name": (await nama_lokasi([scope_id])).get(scope_id, ""), "entity_id": ent,
                "location_id": loc}
    doc = None
    if scope_id:
        doc = await db[_KOLEKSI[scope_type]].find_one(
            {"id": scope_id}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail=_TIDAK_ADA[scope_type])
    return doc


async def pastikan_sasaran(ctx: Any, scope_type: str, scope_id: str) -> Dict[str, Any]:
    """N2 — id pelanggan/barang dari klien dibuktikan ada; pelanggan harus milik PT dalam cakupan pelaku.

    Barang berlaku di semua PT grup (tidak ber-PT), jadi cukup dibuktikan ada. G3-B — lokasi: PT pasangannya harus
    dalam cakupan pelaku."""
    from entity_scope import resolve_requested_entity
    periksa_lapisan(scope_type)
    doc = await sasaran(scope_type, scope_id)
    if scope_type in ("customer", "location"):
        resolve_requested_entity(ctx, doc.get("entity_id") or "")
    return doc


async def tambah_nilai_lapisan(items: List[Dict[str, Any]], scope_type: str,
                               ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Saring ke kunci ber-lapisan `scope_type`, lalu tambah `layer_value` dan `inherited_value` tiap butir."""
    field = resolver.CTX_FIELD[scope_type]
    tanpa = {**ctx, field: ""}
    out: List[Dict[str, Any]] = []
    for it in items:
        if scope_type not in (it.get("scopes") or []):
            continue
        lapisan_nilai = None
        if ctx.get(field):
            res = await resolver.resolve(it["key"], ctx)
            lap = next((x for x in res["explain"] if x.get("layer") == scope_type), None)
            if lap and lap.get("present"):
                lapisan_nilai = lap.get("value")
        warisan = (await resolver.resolve(it["key"], tanpa))["value"]
        out.append({**it, "layer_value": lapisan_nilai, "inherited_value": warisan})
    return out


async def beri_nama(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris riwayat ber-lapisan pelanggan/barang/lokasi diberi `scope_label` (nama), supaya layar tidak menampilkan
    id."""
    lok = sorted({r.get("scope_id") for r in rows if r.get("scope_type") == "location" and r.get("scope_id")})
    if lok:
        nama = await nama_lokasi(lok)
        for r in rows:
            if r.get("scope_type") == "location" and r.get("scope_id"):
                r["scope_label"] = nama.get(r["scope_id"]) or _HAPUS["location"]
    for lapisan, koleksi in _KOLEKSI.items():
        ids = sorted({r.get("scope_id") for r in rows if r.get("scope_type") == lapisan and r.get("scope_id")})
        if not ids:
            continue
        nama = {d["id"]: d.get("name") or "" async for d in db[koleksi].find(
            {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1})}
        for r in rows:
            if r.get("scope_type") == lapisan and r.get("scope_id"):
                r["scope_label"] = nama.get(r["scope_id"]) or (
                    "Pelanggan sudah dihapus" if lapisan == "customer" else "Barang sudah dihapus")
    return rows


async def daftar_lapisan(key: str, scope_type: str,
                         allowed_entity_ids: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Pelanggan/barang yang punya nilai sendiri untuk `key`: `{"rows": [...], "total": n}`.

    `allowed_entity_ids` (bila diisi) menyaring pelanggan ke PT dalam cakupan pembaca; pelanggan tanpa PT ikut."""
    now = datetime.now(timezone.utc)
    per_sasaran: Dict[str, List[Dict[str, Any]]] = {}
    cur = db[resolver.COLL].find({"key": key, "scope_type": scope_type}, {"_id": 0})
    async for row in cur:
        if row.get("cancelled_at"):          # baris jadwal yang dibatalkan tidak pernah berlaku
            continue
        per_sasaran.setdefault(row.get("scope_id") or "", []).append(row)
    pemenang: List[Dict[str, Any]] = []
    for sid, rows in per_sasaran.items():
        if not sid:
            continue
        rows.sort(key=resolver.urutan_baris)
        val, win, _ = resolver._pick_effective(rows, now)
        if val is resolver._MISSING or not win:
            continue
        pemenang.append({"scope_id": sid, "value": val, "changed_by": win.get("changed_by", ""),
                         "changed_at": win.get("changed_at", ""), "reason": win.get("reason", "")})
    if not pemenang:
        return {"rows": [], "total": 0}
    izin = set(allowed_entity_ids) if allowed_entity_ids is not None else None
    rows_out: List[Dict[str, Any]] = []
    if scope_type == "location":   # G3-B — pasangan PT|lokasi; hanya PT dalam cakupan pembaca
        nama = await nama_lokasi(p["scope_id"] for p in pemenang)
        for p in pemenang:
            ent, _ = resolver.urai_lokasi(p["scope_id"])
            if not ent or (izin is not None and ent not in izin):
                continue
            rows_out.append({**p, "scope_label": nama.get(p["scope_id"]) or _HAPUS["location"]})
        rows_out.sort(key=lambda r: str(r.get("changed_at") or ""), reverse=True)
        return {"rows": rows_out[:MAKS_BARIS], "total": len(rows_out)}
    docs = {d["id"]: d async for d in db[_KOLEKSI[scope_type]].find(
        {"id": {"$in": [p["scope_id"] for p in pemenang]}}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1})}
    for p in pemenang:
        d = docs.get(p["scope_id"])
        if scope_type == "customer" and izin is not None and d and d.get("entity_id") and d["entity_id"] not in izin:
            continue
        nama = (d or {}).get("name") or ("Pelanggan sudah dihapus" if scope_type == "customer" else "Barang sudah dihapus")
        rows_out.append({**p, "scope_label": nama})
    rows_out.sort(key=lambda r: str(r.get("changed_at") or ""), reverse=True)
    return {"rows": rows_out[:MAKS_BARIS], "total": len(rows_out)}
