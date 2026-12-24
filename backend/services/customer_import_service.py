"""PLG-T5 — impor pelanggan (CSV/XLSX) lewat PINTU TULIS yang sama dengan form (`customer_write_service`).

Aturan (spec pelanggan-toko §6.7, F1):
  * Cocok: `code` persis di PT → bila tidak ketemu, `name_key` di PT; selalu `status != merged`. Kode menunjuk satu toko dan
    nama menunjuk toko lain → baris galat.
  * Ubah: lewat `update_customer`, hanya kolom yang BERISI (tanpa bawaan `pic_name = name`, tanpa menimpa dengan kosong).
    Pemegang TIDAK PERNAH diganti; sales berbeda di berkas dilaporkan di `selisih_pemilik` (ganti lewat Pindah Sales).
  * Baru: lewat `create_customer(sumber="impor")` — cek kembar menurut pengaturan PT; peringatan tanpa alasan → `perlu_ditinjau`
    (tidak dibuat). Kode dari berkas hanya bila berpola `CUST-<angka>`; sesudah impor deret dinaikkan ke kode tertinggi.
  * `dry_run` menjalankan pemeriksaan yang SAMA tanpa menulis (`hanya_periksa` pintu tulis + kembar antar-baris berkas) dan
    mengelompokkan baris persis seperti impor nyata; alamat & pajak hanya diperiksa saat dijalankan (`catatan`).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services import customer_write_service as cws
from services.customer_identity import SEGMENTS, kunci_nama, npwp_digits
from services.kota import kunci_kota

POLA_KODE = re.compile(r"^CUST-(\d+)$")
KODE_DUA_TOKO = "Kode dan nama menunjuk dua pelanggan berbeda"
_LOKASI = ("country", "country_code", "province", "province_code", "city_code", "district", "district_code",
           "postal_code")


def _pesan(exc: HTTPException) -> str:
    d = exc.detail
    return str(d.get("message") or d.get("code") or "") if isinstance(d, dict) else str(d)


def _segmen(row: Dict[str, str]) -> str:
    """Kolom `segment` (atau `type` lama) bila cocok segmen tertutup; nilai lain (mis. `umum`) diabaikan."""
    s = (row.get("segment") or row.get("type") or "").strip().casefold()
    return next((x for x in SEGMENTS if x.casefold() == s), "")


async def _daftar_sales() -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Dict[str, Any]]]]:
    from role_registry import roles_in_category
    users = [u async for u in db.users.find({"role": {"$in": roles_in_category("sales")}},
                                            {"_id": 0, "id": 1, "name": 1, "email": 1})]
    by_email = {(u.get("email") or "").strip().lower(): u for u in users if u.get("email")}
    by_name: Dict[str, List[Dict[str, Any]]] = {}
    for u in users:
        by_name.setdefault((u.get("name") or "").strip().lower(), []).append(u)
    return by_email, by_name


def _sales_baris(row: Dict[str, str], actor: Dict[str, Any], by_email: Dict[str, Any],
                 by_name: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """(sales, galat). Sales pengimpor = dirinya; peran lain lewat kolom `sales_email` / `sales_name`."""
    from services.data_scope import own_scoped   # cakupan data peran (izin/matriks), bukan nama/kategori peran (02_STANDAR §3)
    if own_scoped(actor):
        return {"id": actor["id"], "name": actor.get("name", "")}, ""
    s_email = (row.get("sales_email") or "").strip().lower()
    s_name = (row.get("sales_name") or row.get("assigned_sales") or "").strip().lower()
    if s_email:
        sales = by_email.get(s_email)
        return (sales, "") if sales else (None, f"sales dengan email {s_email} tidak ditemukan")
    if s_name:
        cands = by_name.get(s_name) or []
        if len(cands) != 1:
            return None, f"nama sales '{row.get('sales_name')}' " + ("tidak ditemukan" if not cands
                                                                    else "tidak unik — pakai kolom sales_email")
        return cands[0], ""
    return None, ""


async def _cocok(ent: str, code: str, kunci: str, nama: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """(toko, galat). Kode di PT dulu, lalu nama (`name_key`, atau `name` persis untuk data lama tanpa `name_key`)."""
    dasar = {"entity_id": ent, "status": {"$ne": "merged"}}
    a = await db.customers.find_one({**dasar, "code": code}, {"_id": 0}) if code else None
    pakai_nama = [{"name_key": kunci}] if kunci else []
    b = await db.customers.find({**dasar, "$or": [*pakai_nama, {"name": nama}]}, {"_id": 0}) \
        .sort("created_at", 1).to_list(5)
    if a:
        if b and all(x["id"] != a["id"] for x in b):
            return None, KODE_DUA_TOKO
        return a, ""
    if len(b) > 1:
        return None, "Nama ini menunjuk lebih dari satu pelanggan di PT ini — pakai kolom code"
    return (b[0] if b else None), ""


def _isian_ubah(row: Dict[str, str], existing: Dict[str, Any]) -> Dict[str, Any]:
    """Hanya kolom BERISI. Nama diganti hanya bila kuncinya berbeda dari toko yang cocok (kapitalisasi/awalan "Toko"
    yang dirapikan tidak mengubah apa pun)."""
    out: Dict[str, Any] = {}
    nama = (row.get("name") or "").strip()
    if nama and kunci_nama(nama) != (existing.get("name_key") or kunci_nama(existing.get("name") or "")):
        out["name"] = nama
    for k in ("pic_name", "phone", "email", "npwp"):
        v = (row.get(k) or "").strip()
        if v:
            out[k] = v
    if _segmen(row):
        out["segment"] = _segmen(row)
    alasan = (row.get("alasan_kembar") or "").strip()
    if alasan:
        out["alasan_kembar"] = alasan
    return out


def _data_baru(row: Dict[str, str], sales_id: str) -> Dict[str, Any]:
    g = lambda k: (row.get(k) or "").strip()  # noqa: E731
    data: Dict[str, Any] = {"name": g("name"), "pic_name": g("pic_name"), "phone": g("phone"), "email": g("email"),
                            "npwp": g("npwp"), "address": g("address"), "city": g("city"),
                            "assigned_sales_id": sales_id}
    if _segmen(row):
        data["segment"] = _segmen(row)
    data.update({k: g(k) for k in _LOKASI if g(k)})
    return data


def _cocok_berkas(virtual: List[Dict[str, Any]], data: Dict[str, Any], ent: str) -> List[Dict[str, Any]]:
    """Pratinjau: baris baru lain DI BERKAS YANG SAMA (belum tersimpan) yang akan jadi kembar bagi baris ini pada impor
    nyata — bentuk sama dengan `cari_kembar`, supaya kebijakan HP/NPWP kembar (`periksa_kembar`) berlaku sama."""
    hp = cws._hp_aman(data.get("phone"))
    nd = npwp_digits(data.get("npwp") or "")
    kunci = kunci_nama(data["name"])
    kota = kunci_kota(data.get("city"))   # G1-D — satu penyeragam kota
    out = []
    for v in virtual:
        sebab = []
        if hp and v["hp"] == hp:
            sebab.append("hp")
        if nd and v["npwp"] == nd:
            sebab.append("npwp")
        if kunci and kota and v["kunci"] == kunci and v["kota"] == kota:
            sebab.append("nama_kota")
        if sebab:
            out.append({"id": v["id"], "code": "", "name": v["name"], "city": v["city_asli"], "entity_id": ent,
                        "entity_name": "(baris lain di berkas ini)", "assigned_sales_name": v["sales"], "sebab": sebab})
    return out


async def impor_pelanggan(rows: List[Dict[str, str]], actor: Dict[str, Any], ent: str, *, dry_run: bool) -> Dict[str, Any]:
    """Jawaban: `{total, created, updated, errors[], selisih_pemilik[], perlu_ditinjau[], dry_run, entity_id}`."""
    from services.doc_numbering_service import naikkan_deret
    hasil: Dict[str, Any] = {"total": len(rows), "created": 0, "updated": 0, "errors": [], "selisih_pemilik": [],
                             "perlu_ditinjau": [], "dry_run": dry_run, "entity_id": ent}
    by_email, by_name = await _daftar_sales()
    seen_codes: Dict[str, int] = {}
    seen_names: Dict[str, int] = {}
    kode_tertinggi = 0
    virtual: List[Dict[str, Any]] = []      # pratinjau: baris baru yang lolos (belum tersimpan)
    if dry_run:
        hasil["catatan"] = "Pratinjau: alamat & pajak diperiksa saat impor dijalankan."
    for idx, row in enumerate(rows):
        baris = idx + 2
        galat = lambda teks: hasil["errors"].append(f"Baris {baris}: {teks}")  # noqa: E731
        nama = (row.get("name") or "").strip()
        if not nama:
            galat("Nama wajib diisi")
            continue
        code = (row.get("code") or "").strip().upper()
        if code:
            if code in seen_codes:
                galat(f"kode {code} ganda di file (sama dengan baris {seen_codes[code]})")
                continue
            seen_codes[code] = baris
        kunci = kunci_nama(nama)
        kunci_file = kunci or nama.lower()
        if kunci_file in seen_names:
            galat(f"pelanggan '{nama}' ganda di file (baris {seen_names[kunci_file]})")
            continue
        seen_names[kunci_file] = baris
        existing, err = await _cocok(ent, code, kunci, nama)
        if err:
            galat(err)
            continue
        sales, err = _sales_baris(row, actor, by_email, by_name)
        if err:
            galat(err)
            continue
        alasan = (row.get("alasan_kembar") or "").strip()
        try:
            if existing:
                if sales and sales["id"] != (existing.get("assigned_sales_id") or ""):
                    hasil["selisih_pemilik"].append({
                        "baris": baris, "code": existing.get("code") or "", "name": existing.get("name") or "",
                        "pemegang_kini": existing.get("assigned_sales_name") or "", "di_berkas": sales.get("name") or "",
                        "pemegang_kini_id": existing.get("assigned_sales_id") or "", "di_berkas_id": sales["id"]})
                from schemas_crm import CustomerPatch
                await cws.update_customer(existing["id"], CustomerPatch(**_isian_ubah(row, existing)), actor,
                                          hanya_periksa=dry_run)
                hasil["updated"] += 1
                continue
            if not sales:
                galat("sales penanggung jawab wajib (kolom sales_email atau sales_name)")
                continue
            if code and not POLA_KODE.match(code):
                galat(f"kode {code} bukan pola CUST-<angka> (kosongkan kolom code agar nomor dibuat otomatis)")
                continue
            if code and await db.customers.find_one({"code": code}, {"_id": 1}):
                galat(f"kode {code} sudah dipakai pelanggan lain")
                continue
            data = _data_baru(row, sales["id"])
            await cws.create_customer(data, actor, entity_id=ent, sumber="impor", alasan_kembar=alasan, kode=code,
                                      hanya_periksa=dry_run)
            if dry_run:
                await cws.periksa_kembar(_cocok_berkas(virtual, data, ent), entity_id=ent, alasan_kembar=alasan)
                virtual.append({"id": f"baris-{baris}", "name": nama, "hp": cws._hp_aman(data.get("phone")),
                                "npwp": npwp_digits(data.get("npwp") or ""), "kunci": kunci,
                                "kota": kunci_kota(data.get("city")), "city_asli": data.get("city") or "",
                                "sales": sales.get("name") or ""})
            hasil["created"] += 1
            if code:
                kode_tertinggi = max(kode_tertinggi, int(POLA_KODE.match(code).group(1)))
        except HTTPException as exc:
            d = exc.detail if isinstance(exc.detail, dict) else {}
            if d.get("code") == "KEMUNGKINAN_KEMBAR":
                hasil["perlu_ditinjau"].append({"baris": baris, "name": nama, "kembar": d.get("kembar") or [],
                                                "message": _pesan(exc)})
            else:
                galat(_pesan(exc))
    if kode_tertinggi and not dry_run:
        await naikkan_deret("customers", "code", "CUST-", kode_tertinggi)
    return hasil
