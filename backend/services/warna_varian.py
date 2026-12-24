"""G5-B (S16) — SATU cara mengetahui warna tampil sebuah barang, dari Pustaka Warna (`color_library`).

`products.color_hex` hampir selalu kosong, jadi tombol warna di etalase hanya bertuliskan nama. Di sini warnanya
diturunkan SAAT DIBACA dan dikirim sebagai `warna_hex`; tidak ada barang yang ditulis. Urutannya:
  1. `color_hex` milik barang itu sendiri                              → sumber "barang"
  2. tautan ke pustaka (`color_ref.id`) atau `color_code` = kode pustaka → "pustaka"
  3. nama yang sudah dicocokkan orang (`color_library.nama_barang`)     → "dicocokkan"
  4. nama sama dengan nama/nama pabrik di pustaka                       → "nama"
Nama yang hanya nomor ("14", "A - 1") dicocokkan PER ARTIKEL dan tidak diadu dengan nama pustaka: nomor 14 di artikel lain
adalah warna lain (`kunci_cocok`).
Tidak ditebak: warna nonaktif, warna khusus pelanggan lain, dan warna hasil impor barang yang masih memakai warna pengganti.
Nama tanpa padanan muncul di Pustaka Warna › Cocokkan Warna beserta sarannya (`pencocokan`).
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional

from db import db
from services.color_service import normalize_hex

#: Warna hasil impor nama barang (`scripts/seed_demo_lengkap_kn.py`): namanya benar, warnanya bisa jadi hanya pengganti.
KELUARGA_IMPOR, HEX_PENGGANTI = "Master Produk", "B8B2A7"
#: Padanan kata untuk SARAN (bukan untuk mencocokkan otomatis).
_KATA = {"black": "hitam", "white": "putih", "red": "merah", "blue": "biru", "green": "hijau", "yellow": "kuning",
         "grey": "abu", "gray": "abu", "brown": "coklat", "cokelat": "coklat", "cream": "krem", "purple": "ungu",
         "orange": "oranye", "dongker": "navy", "maroon": "marun", "gold": "emas", "silver": "perak", "dark": "tua",
         "light": "muda", "pink": "merah muda", "bw": "broken white", "offwhite": "broken white"}
MIRIP = 0.72


def kunci_nama(v: Any) -> str:
    """"  Navy-Blue " → "navy blue"."""
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _baku(v: Any) -> str:
    """Kunci untuk saran: tanpa nomor, istilah asing disamakan."""
    kata = [k for k in kunci_nama(v).split() if not re.fullmatch(r"[a-z]?\d+[a-z]?", k)]
    return " ".join(_KATA.get(k, k) for k in kata)


def kunci_cocok(p: Dict[str, Any]) -> str:
    """Kunci padanan satu barang di `color_library.nama_barang`: namanya, atau artikel + nomor bila namanya hanya nomor."""
    k = kunci_nama(p.get("color"))
    return f"{_artikel(p)}|{k}" if k and hanya_nomor(k) else k


def hanya_nomor(nama: Any) -> bool:
    return len(_baku(nama)) < 3 and kunci_nama(nama) not in _KATA


def _artikel(p: Dict[str, Any]) -> str:
    return str(p.get("template_id") or p.get("id") or "")


def _pengganti(c: Dict[str, Any]) -> bool:
    return c.get("family") == KELUARGA_IMPOR and normalize_hex(c.get("hex")) in (HEX_PENGGANTI, None)


async def pustaka() -> Dict[str, Any]:
    """Pustaka Warna aktif yang bisa dipakai menebak warna, siap dicari menurut id, kode, dan nama."""
    rows = await db.color_library.find({"status": {"$ne": "inactive"}}, {
        "_id": 0, "id": 1, "code": 1, "name": 1, "hex": 1, "family": 1, "factory_name": 1, "nama_barang": 1,
        "exclusive_customer_id": 1}).to_list(5000)
    rows = [{**c, "hex": f"#{normalize_hex(c['hex'])}"} for c in rows if normalize_hex(c.get("hex")) and not _pengganti(c)]
    rows.sort(key=lambda c: (c.get("family") == KELUARGA_IMPOR, c.get("code") or ""))   # warna pilihan didahulukan
    nama: Dict[str, List[Dict[str, Any]]] = {}
    alias: Dict[str, List[Dict[str, Any]]] = {}
    for c in rows:
        for k in dict.fromkeys(kunci_nama(c.get(f)) for f in ("name", "factory_name")):
            if k:
                nama.setdefault(k, []).append(c)
        for k in c.get("nama_barang") or []:
            alias.setdefault(k, []).append(c)
    return {"rows": rows, "id": {c["id"]: c for c in rows}, "nama": nama, "alias": alias,
            "kode": {str(c.get("code") or "").upper(): c for c in rows}}


def warna_varian(p: Dict[str, Any], pus: Dict[str, Any]) -> Dict[str, Any]:
    """{hex "#RRGGBB" | "", sumber, warna: {id, kode, nama} | None} satu barang."""
    sendiri = normalize_hex(p.get("color_hex"))
    if sendiri:
        return {"hex": f"#{sendiri}", "sumber": "barang", "warna": None}
    pemilik = p.get("exclusive_customer_id") or ""

    def pilih(daftar: Iterable[Optional[Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
        return next((c for c in daftar if c and (c.get("exclusive_customer_id") or "") in ("", pemilik)), None)
    k = kunci_cocok(p)
    # kode warna barang biasanya nomor pemasok ("01"), jadi hanya kode berbentuk kode pustaka yang diadu
    kode = str(p.get("color_code") or "").strip().upper()
    for sumber, c in (("pustaka", pus["id"].get((p.get("color_ref") or {}).get("id") or "")),
                      ("pustaka", pilih([pus["kode"].get(kode)]) if "-" in kode else None),
                      ("dicocokkan", pilih(pus["alias"].get(k, []))),
                      ("nama", pilih(pus["nama"].get(k, [])))):
        if c:
            return {"hex": c["hex"], "sumber": sumber, "warna": {"id": c["id"], "kode": c.get("code") or "", "nama": c.get("name") or ""}}
    return {"hex": "", "sumber": "", "warna": None}


async def pasang_warna(produk: Iterable[Dict[str, Any]], pus: Optional[Dict[str, Any]] = None) -> None:
    """Isi `warna_hex` ("" = belum ada padanannya) pada barang yang akan DIKIRIM ke layar. Tidak menulis database."""
    produk = list(produk)
    if not produk:
        return
    pus = pus or await pustaka()
    for p in produk:
        p["warna_hex"] = warna_varian(p, pus)["hex"]


# ─── Cocokkan Warna ─────────────────────────────────────────────────────────────────────────────────────────────────
def saran(nama: Any, pus: Dict[str, Any], n: int = 3) -> List[Dict[str, Any]]:
    """Warna pustaka yang paling mungkin untuk nama itu. Nama yang hanya nomor → tanpa saran."""
    cari = _baku(nama)
    if len(cari) < 3:
        return []
    nilai = []
    for c in pus["rows"]:
        if c.get("exclusive_customer_id"):
            continue
        terbaik = 0.0
        for f in ("name", "factory_name"):
            b = _baku(c.get(f))
            if not b:
                continue
            a_kata, b_kata = set(cari.split()), set(b.split())
            sama = len(a_kata & b_kata) / len(a_kata | b_kata)
            terbaik = max(terbaik, 1.0 if b == cari else max(0.7 + 0.25 * sama if a_kata & b_kata and (a_kata <= b_kata or b_kata <= a_kata) else 0.0,
                                                           SequenceMatcher(None, cari, b).ratio()))
        if terbaik >= MIRIP:
            nilai.append((-terbaik, c.get("family") == KELUARGA_IMPOR, c.get("code") or "", c))
    nilai.sort(key=lambda x: x[:3])
    return [{"id": c["id"], "kode": c.get("code") or "", "nama": c.get("name") or "", "hex": c["hex"]} for *_, c in nilai[:n]]


async def pencocokan(tampil: str = "belum", cari: str = "", tersembunyi: Iterable[str] = ()) -> Dict[str, Any]:
    """Nama warna di barang aktif: yang `belum` punya padanan (beserta saran) atau yang sudah `cocok` (dan dari mana).
    `cari` menyaring baris menurut nama warna, artikel, atau contoh barangnya; `ringkas` selalu menghitung semuanya.
    `tersembunyi` = atribut yang tidak terlihat pembacanya (`hidden_for_user`): nama barang ditulis seperti yang terlihat."""
    from services.kode_produk_service import nama_terlihat
    tersembunyi = set(tersembunyi)
    pus = await pustaka()
    per: Dict[str, Dict[str, Any]] = {}
    async for p in db.products.find({"status": {"$ne": "inactive"}, "color": {"$nin": ["", None]}}, {
            "_id": 0, "id": 1, "name": 1, "color": 1, "color_hex": 1, "color_code": 1, "color_ref": 1,
            "exclusive_customer_id": 1, "template_id": 1, "template_name": 1, "sku": 1, "grade": 1, "variant_attrs": 1}):
        k = kunci_cocok(p)
        if not k:
            continue
        nama = nama_terlihat(p, tersembunyi)
        w = warna_varian(p, pus)
        x = per.setdefault(k, {"nama": str(p["color"]).strip(), "kunci": k, "jumlah_barang": 0, "contoh": [], "hex": w["hex"],
                               "artikel": _artikel(p) if "|" in k else "",
                               "artikel_nama": (p.get("template_name") or nama) if "|" in k else "",
                               "sumber": w["sumber"], "warna": w["warna"]})
        x["jumlah_barang"] += 1
        if len(x["contoh"]) < 3 and nama not in x["contoh"]:
            x["contoh"].append(nama)
        if not w["hex"]:   # satu saja barangnya belum berwarna → namanya masih perlu dicocokkan
            x.update(hex="", sumber="", warna=None)
    cocok = [x for x in per.values() if x["hex"]]
    belum = [x for x in per.values() if not x["hex"]]
    rows = cocok if tampil == "cocok" else belum
    kata = (cari or "").strip().lower()
    if kata:
        rows = [x for x in rows if kata in f"{x['nama']} {x['artikel_nama']} {' '.join(x['contoh'])}".lower()]
    for x in rows:
        x["saran"] = [] if x["hex"] else saran(x["nama"], pus)
    rows.sort(key=lambda x: (not x["saran"], -x["jumlah_barang"], x["nama"].lower()))   # yang tinggal diterima didahulukan
    return {"items": rows, "ringkas": {"cocok": len(cocok), "belum": len(belum)}}


async def cocokkan(nama: str, color_id: str, artikel: str = "") -> Optional[Dict[str, Any]]:
    """Catat bahwa nama warna barang `nama` = warna pustaka `color_id` ("" = lepas). Satu nama hanya di satu warna. Nama yang
    hanya nomor wajib menyebut `artikel` (id induk barangnya).
    ValueError = isian ditolak; LookupError = warnanya tidak ada."""
    k = kunci_cocok({"color": nama, "template_id": artikel})
    if not k:
        raise ValueError("Nama warna kosong.")
    if k.startswith("|"):
        raise ValueError("Nomor warna yang sama bisa berbeda di tiap artikel. Sebutkan artikelnya.")
    c = None
    if color_id:
        c = await db.color_library.find_one({"id": color_id, "status": {"$ne": "inactive"}}, {"_id": 0})
        if not c:
            raise LookupError("Warna itu tidak ada di Pustaka Warna atau sudah nonaktif.")
        if c.get("exclusive_customer_id"):
            raise ValueError(f"Warna {c.get('name')} khusus satu pelanggan, jadi tidak bisa dipakai untuk nama warna umum.")
        if not normalize_hex(c.get("hex")) or _pengganti(c):
            raise ValueError(f"Warna {c.get('name')} belum punya warna yang benar di pustaka. Lengkapi dulu atau pilih yang lain.")
    await db.color_library.update_many({"nama_barang": k, "id": {"$ne": color_id}}, {"$pull": {"nama_barang": k}})
    if c:
        await db.color_library.update_one({"id": c["id"]}, {"$addToSet": {"nama_barang": k}})
    return c
