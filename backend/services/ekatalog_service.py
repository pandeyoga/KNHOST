"""G8-A — e-katalog: menyusun, memperbarui, mencabut, dan membaca katalog dari sisi sales.

`ekatalog` (satu dokumen per katalog, milik satu PT dan satu pemilik):
  * bagian DALAM — pemilik, pelanggan tujuan, pilihan barang, token, `dalam` (peta kunci & berkas foto), hitungan dibuka;
  * `publik`    — potret yang dibaca halaman umum dan PDF (`ekatalog_barang.susun`); tidak memuat data dalam apa pun.
Status dihitung, tidak disimpan: `dicabut` (ada `dicabut_at`) · `kedaluwarsa` (lewat `berlaku_sampai`) · `aktif`.
"""
from __future__ import annotations

import secrets
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import ekatalog_barang as barang
from services import pemilik_dokumen
from services.book_date import WIB, tanggal_buku
from services.nilai_pengaturan import nilai

KOLEKSI, KUNJUNGAN = "ekatalog", "ekatalog_kunjungan"
STATUS = ("aktif", "kedaluwarsa", "dicabut")
MAKS_KUNJUNGAN_TAMPIL = 50
PESAN_TIDAK_ADA = "Katalog tidak ditemukan."
PESAN_TANPA_HARGA = "Akun Anda tidak bisa melihat harga jual, jadi katalog dengan harga tidak bisa dibuka atau dibuat."


async def batas_berlaku(entity_id: str) -> str:
    """Akhir hari terakhir (WIB) masa berlaku katalog yang dibuat sekarang, ISO UTC."""
    hari = int(await nilai("ekatalog.berlaku_hari", entity_id))
    akhir = datetime.fromisoformat(tanggal_buku()).date() + timedelta(days=hari)
    return datetime.combine(akhir, time(23, 59, 59), tzinfo=WIB).astimezone(timezone.utc).isoformat()


async def maks_artikel(entity_id: str) -> int:
    return int(await nilai("ekatalog.maks_artikel", entity_id))


def status_katalog(d: Dict[str, Any], sekarang: str = "") -> str:
    if d.get("dicabut_at"):
        return "dicabut"
    return "aktif" if str(d.get("berlaku_sampai") or "") >= (sekarang or now_iso()) else "kedaluwarsa"


def klausa_status(status: str) -> Dict[str, Any]:
    if status not in STATUS:
        raise HTTPException(status_code=422, detail="Status katalog tidak dikenal.")
    if status == "dicabut":
        return {"dicabut_at": {"$nin": [None, ""]}}
    kini = now_iso()
    return {"dicabut_at": {"$in": [None, ""]}, "berlaku_sampai": {"$gte": kini} if status == "aktif" else {"$lt": kini}}


async def klausa_pemilik(actor: Dict[str, Any]) -> Dict[str, Any]:
    """Cakupan data peran (milik sendiri / tim / semua) atas pemilik katalog; aturan yang sama dengan unduhannya."""
    return await pemilik_dokumen.klausa(KOLEKSI, actor) or {}


async def pelanggan_tujuan(actor: Dict[str, Any], customer_id: str) -> Dict[str, Any]:
    """Pelanggan tujuan yang boleh dibuka pelaku; tidak ada atau bukan haknya = jawaban yang sama."""
    from services.customer_identity import assert_customer_usable
    from services.customer_service import can_access_customer
    if not customer_id:
        return {}
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not c or not await can_access_customer(actor, c):
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan atau bukan pelanggan Anda.")
    await assert_customer_usable(c)
    return c


async def boleh_harga(actor: Dict[str, Any]) -> bool:
    from services.nominal import tersembunyi_untuk
    return "harga_jual" not in await tersembunyi_untuk(actor)


def _nomor_wa(teks: str) -> str:
    from services.customer_identity import phone_baku
    try:
        wa = phone_baku(teks)
    except ValueError:
        wa = ""
    if not wa:
        raise HTTPException(status_code=400, detail="Nomor WhatsApp sales wajib diisi dengan benar, misalnya 0812 3456 7890. "
                                                    "Pelanggan menghubungi nomor ini dari katalog.")
    return wa


async def wa_terakhir(sales_id: str) -> str:
    """Nomor WhatsApp di katalog terakhir sales ini, untuk isian awal bila akunnya belum bernomor."""
    d = await db[KOLEKSI].find_one({"sales_id": sales_id}, {"_id": 0, "kontak_wa": 1}, sort=[("created_at", -1)])
    return (d or {}).get("kontak_wa") or ""


def _pilihan(isi: Dict[str, Any]) -> Dict[str, Any]:
    return {"barang": [{"artikel": str(b.get("artikel") or ""), "warna": [str(w) for w in b.get("warna") or [] if w]}
                       for b in isi.get("barang") or [] if b.get("artikel")],
            "bagian": list(dict.fromkeys(isi.get("bagian") or [])), "kategori": list(dict.fromkeys(isi.get("kategori") or []))}


async def _catatan_harga(entity_id: str) -> str:
    """Harga di katalog sudah/belum termasuk PPN menurut aturan pajak PT; PT bukan PKP tanpa keterangan."""
    from services.tax_config_service import tax_settings
    t = await tax_settings(entity_id)
    if not t.get("is_pkp"):
        return ""
    return "Harga sudah termasuk PPN." if t.get("ppn_mode") == "included" else "Harga belum termasuk PPN."


async def _isi(actor: Dict[str, Any], d: Dict[str, Any], kunci_lama: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Bagian yang disusun ulang setiap dibuat/diperbarui: `publik`, `dalam`, dan masa berlaku."""
    ent = d["entity_id"]
    if d["dengan_harga"] and not await boleh_harga(actor):
        raise HTTPException(status_code=403, detail=PESAN_TANPA_HARGA)
    if d["dengan_harga"] and not d["customer_id"]:
        raise HTTPException(status_code=400, detail="Pilih pelanggan dulu: harga di katalog memakai harga yang berlaku untuk "
                                                    "pelanggan itu.")
    p = d["pilihan"]
    if not (p["barang"] or p["bagian"] or p["kategori"]):
        raise HTTPException(status_code=400, detail="Pilih barang, bagian sorotan, atau kategori yang mau dibagikan.")
    if any(k not in barang.BAGIAN for k in p["bagian"]):
        raise HTTPException(status_code=400, detail="Bagian sorotan tidak dikenal. Pilih dari daftar yang tersedia.")
    terpilih = await barang.pilih_artikel(actor, ent, d["customer_id"], p)
    if not terpilih:
        raise HTTPException(status_code=400, detail="Tidak ada barang yang bisa ditawarkan dari pilihan ini. Pilih barang lain.")
    batas = await maks_artikel(ent)
    if len(terpilih) > batas:
        raise HTTPException(status_code=400, detail=f"Pilihan Anda berisi {len(terpilih)} artikel, paling banyak {batas} per "
                                                    "katalog. Kurangi kategori atau pilih artikelnya satu per satu.")
    daftar, dalam = await barang.susun(ent, d["customer_id"], terpilih, d["dengan_harga"], kunci_lama)
    pt = await db.business_entities.find_one({"id": ent}, {"_id": 0, "name": 1, "legal_name": 1}) or {}
    sampai, kini = await batas_berlaku(ent), now_iso()
    publik = {"judul": barang.teks_aman(d["judul"]), "catatan": barang.teks_aman(d["catatan"]),
              "penjual": pt.get("name") or pt.get("legal_name") or "", "kontak_nama": d["kontak_nama"],
              "kontak_wa": d["kontak_wa"], "keadaan_per": kini, "berlaku_sampai": sampai, "dengan_harga": d["dengan_harga"],
              "catatan_harga": await _catatan_harga(ent) if d["dengan_harga"] else "", "barang": daftar}
    return {"publik": publik, "dalam": dalam, "berlaku_sampai": sampai, "diperbarui_at": kini,
            "jumlah_artikel": len(daftar), "jumlah_warna": sum(len(b["warna"]) for b in daftar)}


async def buat(actor: Dict[str, Any], entity_id: str, isi: Dict[str, Any]) -> Dict[str, Any]:
    judul = " ".join(str(isi.get("judul") or "").split())
    if len(judul) < 3:
        raise HTTPException(status_code=400, detail="Tulis judul katalog, minimal 3 huruf.")
    c = await pelanggan_tujuan(actor, str(isi.get("customer_id") or ""))
    kini = now_iso()
    d = {"id": new_id("ekt"), "entity_id": entity_id, "judul": judul, "catatan": str(isi.get("catatan") or "").strip(),
         "sales_id": actor["id"], "sales_name": actor.get("name") or "",
         "customer_id": c.get("id") or "", "customer_name": c.get("name") or "", "dengan_harga": bool(isi.get("dengan_harga")),
         "kontak_nama": " ".join(str(isi.get("kontak_nama") or actor.get("name") or "").split()),
         "kontak_wa": _nomor_wa(str(isi.get("kontak_wa") or "")), "pilihan": _pilihan(isi),
         "token": secrets.token_urlsafe(32), "dicabut_at": "", "dicabut_oleh": "",
         "dibuka": {"kali": 0, "pengunjung": 0, "terakhir": ""}, "created_at": kini, "updated_at": kini}
    d.update(await _isi(actor, d))
    await db[KOLEKSI].insert_one(dict(d))
    return d


async def ambil(actor: Dict[str, Any], saring: Dict[str, Any]) -> Dict[str, Any]:
    """Satu katalog dalam cakupan PT sesi (`saring`) dan cakupan data peran; di luar itu 404."""
    d = await db[KOLEKSI].find_one({"$and": [saring, await klausa_pemilik(actor)]}, {"_id": 0})
    if not d:
        raise HTTPException(status_code=404, detail=PESAN_TIDAK_ADA)
    return d


async def perbarui(actor: Dict[str, Any], d: Dict[str, Any]) -> Dict[str, Any]:
    """Susun ulang isi dari pilihan yang sama (stok, harga, barang terbaru); tautan tetap, masa berlaku mulai lagi."""
    if d.get("dicabut_at"):
        raise HTTPException(status_code=409, detail="Katalog ini sudah dicabut, jadi tidak bisa diperbarui. Buat katalog baru.")
    await pelanggan_tujuan(actor, d.get("customer_id") or "")
    baru = {**await _isi(actor, d, (d.get("dalam") or {}).get("kunci")), "updated_at": now_iso()}
    r = await db[KOLEKSI].update_one({"id": d["id"], "dicabut_at": {"$in": [None, ""]}}, {"$set": baru})
    if not r.matched_count:
        raise HTTPException(status_code=409, detail="Katalog ini baru saja dicabut. Buat katalog baru.")
    return {**d, **baru}


async def cabut(actor: Dict[str, Any], d: Dict[str, Any]) -> bool:
    """Matikan tautan. True bila pencabutan terjadi sekarang (mencabut dua kali = tidak ada yang berubah)."""
    kini = now_iso()
    r = await db[KOLEKSI].update_one({"id": d["id"], "dicabut_at": {"$in": [None, ""]}},
                                     {"$set": {"dicabut_at": kini, "dicabut_oleh": actor.get("name") or "", "updated_at": kini}})
    if r.matched_count:
        d.update(dicabut_at=kini, dicabut_oleh=actor.get("name") or "")
    return bool(r.matched_count)


# ─── bentuk jawaban untuk layar sales ───────────────────────────────────────────────────────────────────────────────

BARIS = ("id", "entity_id", "judul", "catatan", "sales_id", "sales_name", "customer_id", "customer_name", "dengan_harga",
         "kontak_nama", "kontak_wa", "berlaku_sampai", "created_at", "diperbarui_at", "dicabut_at", "dicabut_oleh",
         "jumlah_artikel", "jumlah_warna", "dibuka")
PROYEKSI_BARIS = {"_id": 0, "token": 1, **{k: 1 for k in BARIS}}


def tampil(d: Dict[str, Any], alamat: str, lihat_harga: bool) -> Dict[str, Any]:
    """Baris daftar. Katalog berharga tidak memberi tautannya kepada akun tanpa izin harga jual."""
    out = {k: d.get(k) for k in BARIS}
    out["status"] = status_katalog(d)
    out["tautan"] = f"{alamat}/api/katalog/{d['token']}" if lihat_harga or not d.get("dengan_harga") else ""
    return out


async def rincian(d: Dict[str, Any], alamat: str, lihat_harga: bool) -> Dict[str, Any]:
    """Baris + isi katalog + jejak dibuka (per barang dan per pengunjung)."""
    out = tampil(d, alamat, lihat_harga)
    kunjungan = await db[KUNJUNGAN].find({"ekatalog_id": d["id"]}, {"_id": 0}).sort("terakhir", -1).to_list(2000)
    lihat: Dict[str, int] = {}   # kunci artikel → jumlah pengunjung
    pilih: Dict[str, int] = {}
    nama: Dict[str, str] = {}
    artikel: Dict[str, str] = {}   # kunci warna → kunci artikelnya
    daftar: List[Dict[str, Any]] = []
    for b in d["publik"]["barang"]:
        nama[b["kunci"]] = b["nama"]
        nama.update({w["kunci"]: f"{b['nama']} {w['nama']}" for w in b["warna"]})
        artikel.update({w["kunci"]: b["kunci"] for w in b["warna"]})
    for k in kunjungan:
        for x in set(k.get("dilihat") or []):
            lihat[x] = lihat.get(x, 0) + 1
        for x in {artikel[w] for w in k.get("dipilih") or [] if w in artikel}:
            pilih[x] = pilih.get(x, 0) + 1
    for b in d["publik"]["barang"]:
        b = {**b, "dilihat": lihat.get(b["kunci"], 0), "dipilih": pilih.get(b["kunci"], 0)}
        if not lihat_harga and d.get("dengan_harga"):
            b.update(harga="", warna=[{**w, "harga": ""} for w in b["warna"]])
        daftar.append(b)
    out["barang"] = daftar
    out["catatan_harga"] = d["publik"].get("catatan_harga") or ""
    out["keadaan_per"] = d["publik"].get("keadaan_per") or ""
    out["kunjungan"] = [{"pertama": k.get("pertama") or "", "terakhir": k.get("terakhir") or "", "kali": int(k.get("kali") or 0),
                         "tanya": bool(k.get("tanya")),
                         "dilihat": [nama[x] for x in k.get("dilihat") or [] if x in nama],
                         "dipilih": [nama[x] for x in k.get("dipilih") or [] if x in nama]}
                        for k in kunjungan[:MAKS_KUNJUNGAN_TAMPIL]]
    return out
