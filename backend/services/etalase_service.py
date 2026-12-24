"""G5-B (S5) — bagian sorotan etalase: deretan barang bernama di kasir komputer dan katalog HP.

Koleksi `etalase_bagian` (milik satu PT; id `etl_…`):
  {id, entity_id, jenis, nama, urutan, aktif, mulai, selesai, barang: [{product_id, catatan, sampai}], …jejak}
  * `bagian`   — dibuat orang ("Produk fokus", "Baru datang", "Promo akhir tahun"); jumlahnya bebas.
  * `sorotan`  — tanda "unggulan" lama di barang (`products.is_featured*`). Selama isinya belum diubah di PT itu, isinya
                 dibaca langsung dari tanda itu (`ikut_tanda_lama`) dan TIDAK ADA barang yang ditulis; begitu isinya
                 diubah, susunannya berdiri sendiri untuk PT itu.
  * `terlaris` — "Produk Terlaris" otomatis. Hanya urutannya yang disimpan di sini; nyala/matinya = pengaturan
                 `pos.best_sellers.enabled` PT itu (satu sakelar dengan Pusat Pengaturan).
Yang tampil ke sales: aktif, dalam masa mulai–selesai (tanggal WIB), dan masih ada barang yang boleh ditawarkan.
Izin: `etalase.view` / `etalase.update`; bawaan MD dan Manajer.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core_utils import new_id, now_iso
from db import db
from services.book_date import tanggal_buku

BAGIAN, SOROTAN, TERLARIS = "bagian", "sorotan", "terlaris"
NAMA_SOROTAN, NAMA_TERLARIS = "Sorotan", "Produk Terlaris"
KUNCI_BAGIAN, KUNCI_TERLARIS = "pos.featured.enabled", "pos.best_sellers.enabled"
MAKS_BARANG, MAKS_NAMA, MAKS_CATATAN = 60, 40, 60
_URUTAN_SOROTAN, _URUTAN_TERLARIS = 500, 1_000   # sebelum diatur orang: bagian buatan, lalu Sorotan, lalu Terlaris
_TGL = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class EtalaseError(ValueError):
    """Isian ditolak; pesannya langsung tampil di layar."""


def _id_tetap(jenis: str, entity_id: str) -> str:
    return f"etl_{jenis}_{entity_id}"


# ─── baca ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _sorotan_lama() -> List[Dict[str, Any]]:
    """Barang bertanda unggulan (cara lama) → isi bagian "Sorotan"."""
    rows = await db.products.find({"is_featured": True}, {"_id": 0, "id": 1, "name": 1, "featured_rank": 1, "featured_note": 1,
                                                          "featured_until": 1}).to_list(500)
    rows.sort(key=lambda p: (p.get("featured_rank") if p.get("featured_rank") is not None else 10_000, p.get("name") or ""))
    return [{"product_id": p["id"], "catatan": p.get("featured_note") or "", "sampai": p.get("featured_until") or ""} for p in rows]


async def semua(entity_id: str) -> List[Dict[str, Any]]:
    """Semua bagian PT itu, urut tampil, termasuk Sorotan (bila ada tanda lama) dan Terlaris."""
    from services.config_resolver import value_of
    rows = await db.etalase_bagian.find({"entity_id": entity_id}, {"_id": 0}).to_list(500)
    ada = {r["jenis"]: r for r in rows if r["jenis"] != BAGIAN}
    dasar = {"entity_id": entity_id, "mulai": "", "selesai": "", "aktif": True, "barang": []}
    if SOROTAN not in ada or ada[SOROTAN].get("ikut_tanda_lama"):
        isi = await _sorotan_lama()
        if SOROTAN in ada:
            ada[SOROTAN]["barang"] = isi
        elif isi:
            rows.append({**dasar, "id": _id_tetap(SOROTAN, entity_id), "jenis": SOROTAN, "nama": NAMA_SOROTAN,
                         "urutan": _URUTAN_SOROTAN, "barang": isi, "ikut_tanda_lama": True})
    nyala = bool(await value_of(KUNCI_TERLARIS, {"entity_id": entity_id}))
    if TERLARIS in ada:
        ada[TERLARIS].update(nama=NAMA_TERLARIS, aktif=nyala, barang=[])
    else:
        rows.append({**dasar, "id": _id_tetap(TERLARIS, entity_id), "jenis": TERLARIS, "nama": NAMA_TERLARIS,
                     "urutan": _URUTAN_TERLARIS, "aktif": nyala})
    return sorted(rows, key=lambda r: (r.get("urutan") or 0, r.get("created_at") or "", r["id"]))


def keadaan(b: Dict[str, Any], hari: str = "") -> str:
    """tampil · terjadwal (belum mulai) · selesai (lewat) · mati."""
    hari = hari or tanggal_buku()
    if not b.get("aktif"):
        return "mati"
    if b.get("mulai") and b["mulai"] > hari:
        return "terjadwal"
    return "selesai" if b.get("selesai") and b["selesai"] < hari else "tampil"


def isi_berlaku(b: Dict[str, Any], hari: str = "") -> List[Dict[str, Any]]:
    hari = hari or tanggal_buku()
    return [x for x in b.get("barang") or [] if not x.get("sampai") or x["sampai"] >= hari]


async def bagian_tampil(entity_id: str) -> List[Dict[str, Any]]:
    """Bagian yang sekarang tampil di etalase PT itu (saklar pengaturan ikut dihormati), urut."""
    from services.config_resolver import value_of
    nyala = bool(await value_of(KUNCI_BAGIAN, {"entity_id": entity_id}))
    return [b for b in await semua(entity_id) if keadaan(b) == "tampil" and (nyala or b["jenis"] == TERLARIS)]


async def id_sorotan(entity_id: str) -> List[Dict[str, Any]]:
    """Isi semua bagian buatan yang tampil, berurutan tanpa barang kembar (dipakai deretan lama & e-katalog)."""
    out: Dict[str, Dict[str, Any]] = {}
    for b in await bagian_tampil(entity_id):
        for x in isi_berlaku(b) if b["jenis"] != TERLARIS else []:
            out.setdefault(x["product_id"], x)
    return list(out.values())


async def untuk_kelola(entity_id: str) -> List[Dict[str, Any]]:
    """Bagian + nama barang + sebab barang yang tidak ikut tampil, untuk layar pengelola."""
    from services.warna_varian import pasang_warna
    rows = await semua(entity_id)
    ids = sorted({x["product_id"] for b in rows for x in b.get("barang") or []})
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0})} if ids else {}
    await pasang_warna(prods.values())
    hari = tanggal_buku()
    return [{**b, "keadaan": keadaan(b, hari), "jumlah": len(b.get("barang") or []),
             "barang": [{**x, "nama": (prods.get(x["product_id"]) or {}).get("name") or "Barang sudah dihapus",
                         "sku": (prods.get(x["product_id"]) or {}).get("sku") or "",
                         "color": (prods.get(x["product_id"]) or {}).get("color") or "",
                         "warna_hex": (prods.get(x["product_id"]) or {}).get("warna_hex") or "",
                         "image": (prods.get(x["product_id"]) or {}).get("image") or "",
                         "tidak_tampil": _sebab(prods.get(x["product_id"]), x, hari)} for x in b.get("barang") or []]}
            for b in rows]


def _sebab(p: Optional[Dict[str, Any]], x: Dict[str, Any], hari: str) -> str:
    from services import rnd_gate
    from services.pos_recommendation_service import visible_for
    if not p:
        return "Barang sudah dihapus"
    if x.get("sampai") and x["sampai"] < hari:
        return "Masa sorotnya sudah lewat"
    if p.get("superseded_by"):
        return "Sudah digantikan barang lain"
    if not rnd_gate.is_orderable(p):
        return "Belum atau tidak lagi dijual"
    if not visible_for(p, ""):
        return "Khusus satu pelanggan: hanya tampil untuk pelanggan itu"
    return ""


# ─── tulis ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _tanggal(v: Any, nama: str) -> str:
    s = str(v or "").strip()[:10]
    if s and not _TGL.match(s):
        raise EtalaseError(f"Tanggal {nama} tidak terbaca.")
    return s


async def _periksa(entity_id: str, isi: Dict[str, Any], diri: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isian yang dikirim saja → kolom tersimpan."""
    out: Dict[str, Any] = {}
    if "nama" in isi:
        nama = " ".join(str(isi["nama"] or "").split())
        if len(re.sub(r"[^A-Za-z]", "", nama)) < 3:
            raise EtalaseError("Nama bagian wajib diisi (minimal 3 huruf).")
        if len(nama) > MAKS_NAMA:
            raise EtalaseError(f"Nama bagian paling panjang {MAKS_NAMA} huruf.")
        kembar = next((b for b in await semua(entity_id) if b["nama"].lower() == nama.lower() and b["id"] != (diri or {}).get("id")), None)
        if kembar:
            raise EtalaseError(f"Bagian “{kembar['nama']}” sudah ada. Pakai nama lain, atau ubah bagian itu.")
        out["nama"] = nama
    if "aktif" in isi:
        out["aktif"] = bool(isi["aktif"])
    for k, sebut in (("mulai", "mulai"), ("selesai", "selesai")):
        if k in isi:
            out[k] = _tanggal(isi[k], sebut)
    mulai, selesai = (out.get(k, (diri or {}).get(k) or "") for k in ("mulai", "selesai"))
    if mulai and selesai and selesai < mulai:
        raise EtalaseError("Tanggal selesai tidak boleh sebelum tanggal mulai.")
    if "barang" in isi:
        unik: Dict[str, Dict[str, Any]] = {}
        for x in isi["barang"] or []:
            pid = str(x.get("product_id") or "").strip()
            if pid:
                unik.setdefault(pid, {"product_id": pid, "catatan": str(x.get("catatan") or "").strip()[:MAKS_CATATAN],
                                      "sampai": _tanggal(x.get("sampai"), "akhir sorot")})
        if len(unik) > MAKS_BARANG:
            raise EtalaseError(f"Satu bagian paling banyak {MAKS_BARANG} barang. Bagi menjadi dua bagian.")
        lama = {x["product_id"] for x in (diri or {}).get("barang") or []}   # barang yang terhapus tidak memblokir perubahan lain
        baru = [p for p in unik if p not in lama]
        dikenal = {p["id"] async for p in db.products.find({"id": {"$in": baru}}, {"_id": 0, "id": 1})} if baru else set()
        if set(baru) - dikenal:
            raise EtalaseError("Ada barang yang tidak ditemukan. Muat ulang lalu pilih lagi.")
        out["barang"] = list(unik.values())
    return out


async def ambil(entity_id: str, bagian_id: str) -> Optional[Dict[str, Any]]:
    return next((b for b in await semua(entity_id) if b["id"] == bagian_id), None)


async def buat(entity_id: str, isi: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    kolom = await _periksa(entity_id, {"aktif": True, "mulai": "", "selesai": "", "barang": [], **isi, "nama": isi.get("nama")})
    terakhir = max([b["urutan"] for b in await semua(entity_id) if b["jenis"] == BAGIAN] or [0])
    doc = {"id": new_id("etl"), "entity_id": entity_id, "jenis": BAGIAN, "urutan": terakhir + 1, **kolom,
           "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""), "created_at": now_iso(),
           "updated_by": actor.get("name", ""), "updated_at": now_iso()}
    await db.etalase_bagian.insert_one(dict(doc))
    return doc


async def _simpan(b: Dict[str, Any], kolom: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Tulis satu bagian. Sorotan/Terlaris yang belum pernah disimpan lahir di sini (id tetap per PT, jadi tidak kembar)."""
    jejak = {"updated_by": actor.get("name", ""), "updated_at": now_iso()}
    awal = {k: b[k] for k in ("entity_id", "jenis", "nama", "urutan", "aktif", "mulai", "selesai", "barang") if k not in kolom}
    if b.get("ikut_tanda_lama"):
        if "barang" in kolom:
            jejak["ikut_tanda_lama"] = False
        else:
            awal.update(ikut_tanda_lama=True, barang=[])
    await db.etalase_bagian.update_one({"id": b["id"]}, {"$set": {**kolom, **jejak}, "$setOnInsert": {
        **awal, "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""), "created_at": now_iso()}}, upsert=True)


async def ubah(b: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    ent = b["entity_id"]
    if b["jenis"] == TERLARIS:
        if set(isi) - {"aktif"}:
            raise EtalaseError("Produk Terlaris disusun otomatis dari pesanan; yang bisa diatur hanya nyala, mati, dan urutannya.")
        if "aktif" in isi and bool(isi["aktif"]) != bool(b["aktif"]):
            from services.config_resolver import set_value
            await set_value(KUNCI_TERLARIS, bool(isi["aktif"]), scope_type="entity", scope_id=ent, actor=actor.get("name", ""),
                            actor_id=actor.get("id", ""), reason="Diatur dari layar Sorotan Etalase")
        return await ambil(ent, b["id"]) or b
    await _simpan(b, await _periksa(ent, isi, b), actor)
    return await ambil(ent, b["id"]) or b


async def hapus(b: Dict[str, Any]) -> None:
    if b["jenis"] == TERLARIS:
        raise EtalaseError("Produk Terlaris adalah bagian bawaan. Matikan saja bila tidak ingin ditampilkan.")
    if b["jenis"] == SOROTAN:
        raise EtalaseError("Sorotan berisi barang yang dulu ditandai unggulan. Kosongkan isinya atau matikan bagiannya.")
    await db.etalase_bagian.delete_one({"id": b["id"], "entity_id": b["entity_id"]})


async def susun_urutan(entity_id: str, ids: List[str], actor: Dict[str, Any]) -> None:
    """Urutan tampil = urutan `ids`; bagian yang tidak disebut tetap di belakangnya."""
    rows = await semua(entity_id)
    tempat = {x: i for i, x in enumerate(ids)}
    rows.sort(key=lambda b: tempat.get(b["id"], len(ids)))
    for i, b in enumerate(rows, 1):
        if b.get("urutan") != i:
            await _simpan(b, {"urutan": i}, actor)


# ─── dari layar barang ──────────────────────────────────────────────────────────────────────────────────────────────
async def bagian_barang(entity_id: str, product_id: str) -> List[Dict[str, Any]]:
    return [{"id": b["id"], "nama": b["nama"], "keadaan": keadaan(b),
             "termasuk": any(x["product_id"] == product_id for x in b.get("barang") or [])}
            for b in await semua(entity_id) if b["jenis"] != TERLARIS]


async def atur_barang(entity_id: str, product_id: str, ids: List[str], actor: Dict[str, Any]) -> List[str]:
    """Barang ini ikut hanya di bagian `ids`. → nama bagian yang berubah."""
    berubah = []
    for b in await semua(entity_id):
        if b["jenis"] == TERLARIS:
            continue
        isi, ada = list(b.get("barang") or []), any(x["product_id"] == product_id for x in b.get("barang") or [])
        if ada == (b["id"] in ids):
            continue
        isi = [x for x in isi if x["product_id"] != product_id] if ada else [*isi, {"product_id": product_id}]
        await _simpan(b, await _periksa(entity_id, {"barang": isi}, b), actor)
        berubah.append(b["nama"])
    return berubah


async def ikuti_tanda(entity_id: str, product_id: str, tanda: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Tanda "unggulan" dari klien lama → bagian Sorotan PT itu, bila bagiannya sudah disusun sendiri (selama belum, isinya
    memang dibaca dari tanda itu)."""
    b = await db.etalase_bagian.find_one({"id": _id_tetap(SOROTAN, entity_id), "ikut_tanda_lama": {"$ne": True}}, {"_id": 0})
    if not b:
        return
    isi = [x for x in b.get("barang") or [] if x["product_id"] != product_id]
    if tanda.get("is_featured"):
        isi.append({"product_id": product_id, "catatan": tanda.get("featured_note"), "sampai": tanda.get("featured_until")})
    await _simpan(b, await _periksa(entity_id, {"barang": isi}, b), actor)
