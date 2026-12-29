"""G8-A — barang yang boleh ditawarkan lewat e-katalog dan penyusun POTRET UNTUK UMUM.

Dua tugas, sengaja satu berkas supaya aturannya tidak bisa berbeda:

* `daftar_tawar` / `kelompokkan` — barang yang boleh ditawarkan pelaku ke pelanggan tujuan, dikelompokkan per ARTIKEL (induk
  produk) dengan warnanya. Dipakai pemilih barang dan penyusun potret.
* `susun` — potret `publik.barang`: DAFTAR ISIAN YANG DIIZINKAN (`ISIAN_ARTIKEL`, `ISIAN_WARNA`), bukan dokumen produk yang
  dikurangi. Yang tidak ditulis di sini tidak pernah sampai ke pelanggan: pemasok, harga modal, kode asli, stok berupa
  angka, mutu, lot, nama pelanggan, id produk. Halaman umum dan PDF hanya membaca potret ini.

Tidak ditawarkan: produk nonaktif/belum dirilis, digantikan, bahan mentah (`catalog.sales_hidden_stages`), BS kiloan, kode
khusus sistem, hasil Pesanan Khusus, milik khusus pelanggan atau sales lain, di luar lini pelaku, dan mutu selain A (mutu
tidak pernah ditulis di dokumen pelanggan, jadi dua mutu akan tampak sebagai barang yang sama).

G5-B nanti menambah sorotan lain dan stok per warna yang lebih rinci: sambungannya `BAGIAN`/`sumber_bagian` dan `teks_stok`.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import rupiah
from db import db
from services import kode_produk_service as kps
from services.book_date import _BULAN, tanggal_buku

ISIAN_ARTIKEL = ("kunci", "nama", "kode", "kategori", "bagian", "lebar", "gramasi", "satuan", "harga", "ada_foto",
                 "ilustrasi", "warna")
ISIAN_WARNA = ("kunci", "nama", "hex", "kode", "stok", "harga")
#: Sorotan yang bisa dipilih: kode → judul di katalog (isi: `sumber_bagian`).
BAGIAN = {"unggulan": "Produk unggulan", "terlaris": "Paling laris"}
TERSEDIA, TANYA = "Tersedia", "Tanya ketersediaan"
#: Segmen kode yang tidak pernah ditulis di dokumen pelanggan.
SEMBUNYI = {"origin", "supplier", "grade", "lot"}
#: Kode format lama ARTIKEL9-ASAL-WARNA4-MUTU2-PELANGGAN2-LOT2 (pola yang sama dengan `field_visibility._SKU_RE`).
_KODE_LAMA = re.compile(r"\b([A-Z0-9]{9})-([A-Z])-([A-Z0-9]{4})-([A-Z0-9]{2})-([A-Z0-9]{2})-([A-Z0-9]{2})\b")
_TERSAMAR = re.compile(r"[A-Za-z0-9•]+(?:-[A-Za-z0-9•]+)+")
_BUANG = {"_id": 0, "batch_lot_rolls": 0, "uom_conversions": 0, "description": 0, "source_file": 0, "variant_options": 0}
#: Kolom yang cukup untuk menyaring, mengelompokkan, dan mencari (G5-D). Isi lengkap (foto, harga, pemasok) dibaca belakangan,
#: hanya untuk artikel yang tampil atau dipilih; dulu daftar berhenti di 20.000 barang.
_RINGAN = {"_id": 0, **{k: 1 for k in (
    "id", "sku", "name", "template_id", "template_name", "category", "color", "color_name", "grade", "variant_attrs", "bs_kiloan",
    "special_order_id", "source_special_order_id", "superseded_by", "status", "lifecycle", "dibuat_dari", "needs_review",
    "needs_review_reasons", "exclusive_customer_id", "exclusive_allow_customer_ids", "kelompok_jual")}}


# ─── nama, kode, dan teks yang aman untuk umum ──────────────────────────────────────────────────────────────────────

def _rapikan_segmen(kode: str) -> str:
    """Segmen tersamar ("•") dilewati, sama dengan `displaySku` di layar kasir."""
    return "-".join(x for x in str(kode).split("-") if x and not re.fullmatch(r"[•\s]+", x))


def kode_umum(sku: Any) -> str:
    """Kode yang boleh dilihat pelanggan: kode baru tanpa asal, pemasok, dan mutu; kode lama hanya artikel dan warna.
    Bentuk lain (kode khusus, ketikan) → kosong, supaya tidak ada kode dalam yang lolos."""
    s = str(sku or "").strip().upper()
    if kps.urai_kode(s):
        return _rapikan_segmen(kps.samarkan_kode(s, set(SEMBUNYI)))
    m = _KODE_LAMA.fullmatch(s)
    return f"{m[1]}-{m[3]}" if m else ""


def teks_aman(teks: Any) -> str:
    """Kode asli di dalam kalimat ketikan (judul, catatan, nama) diganti kode umumnya."""
    t = _KODE_LAMA.sub(lambda m: f"{m[1]}-{m[3]}", str(teks or "").strip())
    return _TERSAMAR.sub(lambda m: _rapikan_segmen(m[0]) if "•" in m[0] else m[0], kps.samarkan_teks(t, set(SEMBUNYI)))


def _tanpa_pemasok(teks: str, pemasok: Iterable[str]) -> str:
    for nama in pemasok:
        if len(nama) >= 3:
            teks = re.sub(re.escape(nama), "", teks, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", re.sub(r"\(\s*\)|\[\s*\]", "", teks)).strip(" -–·,/")


def _nama_artikel(p: Dict[str, Any], pemasok: Iterable[str]) -> str:
    nama = str(p.get("template_name") or "").strip() or kps.nama_terlihat(p, set(SEMBUNYI))
    return _tanpa_pemasok(teks_aman(nama), pemasok) or "Kain"


def _nama_warna(p: Dict[str, Any], pemasok: Iterable[str]) -> str:
    va = p.get("variant_attrs") if isinstance(p.get("variant_attrs"), dict) else {}
    return _tanpa_pemasok(teks_aman(p.get("color_name") or p.get("color") or va.get("color") or ""), pemasok) or "Satu warna"


# ─── barang yang boleh ditawarkan ───────────────────────────────────────────────────────────────────────────────────

def _mutu_a(p: Dict[str, Any]) -> bool:
    va = p.get("variant_attrs") if isinstance(p.get("variant_attrs"), dict) else {}
    return str(p.get("grade") or va.get("grade") or "A").strip().upper() == "A"


def _boleh(p: Dict[str, Any], customer_id: str) -> bool:
    from services.pos_recommendation_service import visible_for
    return (visible_for(p, customer_id) and _mutu_a(p) and not p.get("bs_kiloan") and not kps.kode_khusus(p.get("sku"))
            and not p.get("special_order_id") and not p.get("source_special_order_id"))


async def daftar_tawar(actor: Dict[str, Any], customer_id: str = "") -> List[Dict[str, Any]]:
    """Produk (per warna) yang boleh ditawarkan pelaku ke pelanggan itu, urut nama. Isinya ringkas (`_RINGAN`); pemakai yang
    butuh foto, harga, atau pemasok memanggil `lengkapi`."""
    from services import catalog_access, product_exclusivity as pexcl, product_supersede
    tahap = await pexcl.refresh_hidden_stages()
    # Peran bukan sales melihat semua barang di layarnya; yang DITAWARKAN ke pelanggan tetap mengikuti pagar sales.
    umum = {"$and": [{"$or": [{"exclusivity": {"$ne": pexcl.EXCLUSIVE}}, {"owner_sales_ids": actor.get("id")}]},
                     {"stage": {"$nin": tahap}}]}
    q = product_supersede.exclude_superseded({"$and": [catalog_access.visible_query(actor), umum]})
    return [p async for p in db.products.find(q, dict(_RINGAN)).sort([("template_name", 1), ("name", 1), ("id", 1)])
            if _boleh(p, customer_id)]


async def lengkapi(daftar: List[List[Dict[str, Any]]]) -> List[List[Dict[str, Any]]]:
    """Isi lengkap untuk kelompok produk ringkas, urutannya sama."""
    ids = [p["id"] for varian in daftar for p in varian]
    penuh = {p["id"]: p async for p in db.products.find({"id": {"$in": ids}}, dict(_BUANG))} if ids else {}
    return [[penuh.get(p["id"], p) for p in varian] for varian in daftar]


def id_artikel(p: Dict[str, Any]) -> str:
    return p.get("template_id") or p["id"]


def kelompokkan(produk: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for p in produk:
        out.setdefault(id_artikel(p), []).append(p)
    return out


def _warna_unik(varian: List[Dict[str, Any]], pemasok: Dict[str, List[str]]) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """[(nama warna, produknya)] — lot berbeda dari warna yang sama digabung, juga warna yang datang dari beberapa pemasok (VP-3,
    `kelompok_jual`): pelanggan melihat satu warna."""
    out: Dict[str, Tuple[str, List[Dict[str, Any]]]] = {}
    milik: Dict[str, str] = {}
    for p in varian:
        nama = _nama_warna(p, pemasok.get(p["id"], ()))
        k = milik.setdefault(p.get("kelompok_jual") or p["id"], nama.casefold())
        out.setdefault(k, (nama, []))[1].append(p)
    return list(out.values())


async def _nama_pemasok(produk: Iterable[Dict[str, Any]]) -> Dict[str, List[str]]:
    """produk → nama pemasoknya, untuk dibuang dari nama artikel yang diketik bebas."""
    produk = list(produk)
    ids = sorted({p["supplier_id"] for p in produk if p.get("supplier_id")})
    master = {s["id"]: s.get("name") or "" for s in await db.suppliers.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(ids) or 1)} if ids else {}
    return {p["id"]: sorted({str(n).strip() for n in (p.get("supplier"), p.get("supplier_name"),
                                                      master.get(p.get("supplier_id"))) if str(n or "").strip()
                             and str(n).strip().lower() != "internal"}, key=len, reverse=True) for p in produk}


# ─── ketersediaan & harga (teks jadi) ───────────────────────────────────────────────────────────────────────────────

def teks_stok(tersedia: float, tanggal_datang: Iterable[str], hari_ini: str = "") -> str:
    """"Tersedia" · "Perkiraan datang <bulan>" (tahun ditulis bila bukan tahun ini) · "Tanya ketersediaan". Tanpa angka stok;
    perkiraan yang bulannya sudah lewat tidak diulang ke pelanggan."""
    if float(tersedia or 0) > 0.01:
        return TERSEDIA
    hari = hari_ini or tanggal_buku()
    bulan = sorted(str(t)[:7] for t in tanggal_datang if re.match(r"^\d{4}-(0[1-9]|1[0-2])", str(t or "")))
    bulan = [b for b in bulan if b >= hari[:7]]
    if not bulan:
        return TANYA
    th, bl = bulan[0].split("-")
    return f"Perkiraan datang {_BULAN[int(bl)]}" + ("" if th == hari[:4] else f" {th}")


async def stok_teks(ids: List[str]) -> Dict[str, Tuple[float, List[str]]]:
    """produk → (tersedia global, [tanggal datang barang yang belum terikat pesanan])."""
    from services.sales_stock_service import global_available_many
    from services import pasokan_bebas
    if not ids:
        return {}
    ada = await global_available_many(ids)
    datang: Dict[str, List[str]] = {}
    for r in await pasokan_bebas.baris(ids):
        if r["source"] in ("po", "makloon") and pasokan_bebas.bisa_dijanjikan(r):
            datang.setdefault(r["product_id"], []).append(str(r.get("eta") or ""))
    return {i: (float(ada.get(i) or 0), datang.get(i, [])) for i in ids}


def _stok_warna(produk: List[Dict[str, Any]], stok: Dict[str, Tuple[float, List[str]]]) -> str:
    s = [stok.get(p["id"], (0.0, [])) for p in produk]
    return teks_stok(max(x[0] for x in s), [t for x in s for t in x[1]])


def _harga_biasa(r: Dict[str, Any]) -> float:
    return float(r.get("customer_price") or r.get("entity_price") or r.get("global_price") or 0)


def _harga_warna(produk: List[Dict[str, Any]], harga: Dict[str, Dict[str, Any]], satuan: str) -> Tuple[str, float]:
    """(teks harga satu warna, angka pembandingnya). Harga khusus berjumlah minimum ditulis bersama syaratnya."""
    from core_utils import qty_num_id
    angka, khusus = [], ""
    for p in produk:
        r = harga.get(p["id"]) or {}
        minimal = float(r.get("min_quantity") or 0)
        if r.get("source") == "special_approval" and minimal > 0:
            angka.append(_harga_biasa(r))
            khusus = f" ({rupiah(r['price'])} untuk minimal {qty_num_id(minimal)} {satuan})"
        else:
            angka.append(float(r.get("price") or 0))
    angka = [round(a, 2) for a in angka if a > 0]
    if not angka:
        return "Tanya harga", 0.0
    awal = "mulai " if len(set(angka)) > 1 else ""
    return f"{awal}{rupiah(min(angka))} / {satuan}{khusus}", min(angka)


def _harga_artikel(warna: List[Tuple[str, float]], satuan: str) -> str:
    """Satu teks bila semua warna sama; selain itu rentang."""
    teks = {t for t, _ in warna}
    if len(teks) == 1:
        return next(iter(teks))
    angka = sorted({a for _, a in warna if a > 0})
    if not angka:
        return "Tanya harga"
    return f"{rupiah(angka[0])} / {satuan}" if len(angka) == 1 else f"{rupiah(angka[0])} – {rupiah(angka[-1])} / {satuan}"


# ─── foto ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _foto(varian: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Foto sampul pertama yang SUDAH disetujui di antara warna artikel itu."""
    for p in varian:
        ada = [m for m in p.get("media") or [] if m.get("status") == "approved" and not m.get("deleted") and m.get("path")]
        ada.sort(key=lambda m: (m.get("id") != p.get("cover_media_id"), m.get("sort_order", 0), str(m.get("id"))))
        if ada:
            return ada[0]
    return None


# ─── pilihan → potret ───────────────────────────────────────────────────────────────────────────────────────────────

async def sumber_bagian(kode: str, entity_id: str, customer_id: str) -> List[str]:
    """Id produk sebuah sorotan, berurutan (sumber yang sama dengan sorotan etalase kasir)."""
    from services import pos_recommendation_service as pr
    if kode == "unggulan":
        return [r["product_id"] for r in await pr.featured(customer_id, limit=60, entity_id=entity_id)]
    if kode == "terlaris":
        hari = int((await pr.highlights_config(entity_id))["best_sellers"]["window_days"])
        return [r["product_id"] for r in await pr.best_sellers([entity_id], limit=24, window_days=hari, customer_id=customer_id)]
    raise HTTPException(status_code=400, detail="Bagian sorotan tidak dikenal. Pilih dari daftar yang tersedia.")


async def pilih_artikel(actor: Dict[str, Any], entity_id: str, customer_id: str, pilihan: Dict[str, Any]
                        ) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
    """[(id artikel, judul bagian, produknya)] sesuai pilihan; barang yang tidak lagi boleh ditawarkan dilewati."""
    grup = kelompokkan(await daftar_tawar(actor, customer_id))
    hasil: Dict[str, Tuple[str, List[Dict[str, Any]]]] = {}
    for b in pilihan.get("barang") or []:
        varian = grup.get(b.get("artikel") or "") or []
        mau = set(b.get("warna") or [])
        if mau:
            nama = {_nama_warna(p, ()).casefold() for p in varian if p["id"] in mau}
            sewarna = {p["kelompok_jual"] for p in varian if p["id"] in mau and p.get("kelompok_jual")}
            varian = [p for p in varian if _nama_warna(p, ()).casefold() in nama or p.get("kelompok_jual") in sewarna]
        if varian:
            hasil.setdefault(b["artikel"], ("", varian))
    asal = {p["id"]: a for a, vs in grup.items() for p in vs}
    for kode in pilihan.get("bagian") or []:
        for pid in await sumber_bagian(kode, entity_id, customer_id):
            a = asal.get(pid)
            if a:
                hasil.setdefault(a, (BAGIAN[kode], grup[a]))
    for kat in pilihan.get("kategori") or []:
        for a, varian in grup.items():
            if str(varian[0].get("category") or "") == kat:
                hasil.setdefault(a, (kat, varian))
    penuh = await lengkapi([varian for _, varian in hasil.values()])
    return [(a, judul, varian) for (a, (judul, _)), varian in zip(hasil.items(), penuh)]


async def susun(entity_id: str, customer_id: str, terpilih: List[Tuple[str, str, List[Dict[str, Any]]]], dengan_harga: bool,
                kunci_lama: Optional[Dict[str, str]] = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """(potret `publik.barang`, catatan dalam). Catatan dalam = `kunci` (artikel & warna → kunci umum; tetap sama saat isi
    diperbarui, supaya jejak lama masih terbaca) dan `foto` (kunci artikel → berkas foto); tidak pernah keluar ke umum."""
    semua = [p for _, _, varian in terpilih for p in varian]
    ids = [p["id"] for p in semua]
    stok = await stok_teks(ids)
    pemasok = await _nama_pemasok(semua)
    harga: Dict[str, Dict[str, Any]] = {}
    if dengan_harga:
        from services import customer_price_service as cps
        harga = await cps.resolve_many(entity_id, customer_id, ids, {p["id"]: p for p in semua}, include_special=True)
    kunci = dict(kunci_lama or {})

    def _kunci(awalan: str, asal: str) -> str:
        if asal not in kunci:
            kunci[asal] = f"{awalan}{1 + max([int(v[1:]) for v in kunci.values() if v[:1] == awalan], default=0)}"
        return kunci[asal]

    barang, foto = [], {}
    for artikel, judul, varian in terpilih:
        utama = varian[0]
        satuan = str(utama.get("base_unit") or "").strip()
        warna, angka = [], []
        for nama, produk in _warna_unik(varian, pemasok):
            teks, nilai = _harga_warna(produk, harga, satuan) if dengan_harga else ("", 0.0)
            angka.append((teks, nilai))
            warna.append({"kunci": _kunci("w", f"{artikel}|{nama.casefold()}"), "nama": nama,
                          "hex": next((h for h in (str(p.get("color_hex") or "") for p in produk)
                                       if re.fullmatch(r"#[0-9A-Fa-f]{6}", h)), ""),
                          "kode": kode_umum(produk[0].get("sku")), "stok": _stok_warna(produk, stok), "harga": teks})
        k = _kunci("b", artikel)
        m = _foto(varian)
        if m:
            foto[k] = m["path"]
        kode = kode_umum(utama.get("sku"))
        barang.append({
            "kunci": k, "nama": _nama_artikel(utama, pemasok.get(utama["id"], ())),
            "kode": "-".join(kode.split("-")[:2 if kps.urai_kode(str(utama.get("sku") or "")) else 1]),
            "kategori": str(utama.get("category") or ""), "bagian": judul,
            "lebar": round(float(utama.get("lebar") or 0), 2), "gramasi": round(float(utama.get("gramasi") or 0), 1),
            "satuan": satuan, "harga": _harga_artikel(angka, satuan) if dengan_harga else "",
            "ada_foto": bool(m), "ilustrasi": bool(m and m.get("ai")), "warna": warna})
    potret = [{**{k: b[k] for k in ISIAN_ARTIKEL}, "warna": [{k: w[k] for k in ISIAN_WARNA} for w in b["warna"]]} for b in barang]
    return potret, {"kunci": kunci, "foto": foto}


# ─── pemilih barang (layar sales) ───────────────────────────────────────────────────────────────────────────────────

def cocok_cari(varian: List[Dict[str, Any]], kata: str) -> bool:
    """Semua kata ada di nama artikel, warna, kategori, atau kode umum (bukan kode asli)."""
    teks = " ".join(" ".join((_nama_artikel(p, ()), _nama_warna(p, ()), str(p.get("category") or ""), kode_umum(p.get("sku"))))
                    for p in varian).casefold()
    return all(k in teks for k in str(kata or "").casefold().split())


async def baris_pemilih(halaman: List[Tuple[str, List[Dict[str, Any]]]]) -> List[Dict[str, Any]]:
    """Baris pemilih barang untuk SATU halaman (stok dihitung hanya untuk halaman itu)."""
    halaman = list(zip([a for a, _ in halaman], await lengkapi([v for _, v in halaman])))
    semua = [p for _, varian in halaman for p in varian]
    stok, pemasok = await stok_teks([p["id"] for p in semua]), await _nama_pemasok(semua)
    out = []
    for artikel, varian in halaman:
        warna = [{"id": produk[0]["id"], "nama": nama, "stok": _stok_warna(produk, stok)}
                 for nama, produk in _warna_unik(varian, pemasok)]
        out.append({"artikel": artikel, "nama": _nama_artikel(varian[0], pemasok.get(varian[0]["id"], ())),
                    "kategori": varian[0].get("category") or "", "warna": warna, "jumlah_warna": len(warna),
                    "tersedia": sum(1 for w in warna if w["stok"] == TERSEDIA), "ada_foto": bool(_foto(varian))})
    return out
