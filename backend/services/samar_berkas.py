"""G5-D — SATU pintu berkas: kode dan nama barang di CSV, Excel, halaman cetak, dan PDF tampil seperti di layar pembacanya.

Penyamar jawaban (`redaksi_respons`) menyamarkan data terstruktur menurut kuncinya; berkas tidak punya kunci, jadi yang disamarkan
teksnya: setiap kode barang (`field_visibility._mask_sku`), nama barang yang membawa mutu atau LOT (dicari ke master barang), dan
isi kolom yang berjudul mutu, LOT, atau asal.

* CSV, Excel, dan halaman cetak: `redaksi_respons` memanggil `samarkan` untuk SEMUA rute, jadi unduhan baru ikut dengan sendirinya.
* PDF tidak bisa disamarkan sesudah jadi: halaman sumbernya lewat `html_terlihat` di dalam `cetak_pdf.buat`.
Keduanya dijaga `scripts/guardrails/verify_samar_berkas.py` (INV-SAMAR-BERKAS-01).
"""
from __future__ import annotations

import asyncio
import csv
import html as _html
import io
import re
import zipfile
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from db import db
from services.field_visibility import _LOT_TAIL, _SKU_RE, _VERSI_TAIL, _mask_sku, _strip_name, hidden_for_user
from services.kode_produk_service import KODE_TEKS_RE

#: Berkas yang barisnya sudah disamarkan pembuatnya dan bisa berisi jutaan baris (`export_engine._shape`).
SUDAH_SAMAR = ("/api/export-center/jobs/",)
#: Judul kolom (huruf kecil) → atribut barang yang isinya.
_KOLOM = {"grade": "grade", "mutu": "grade", "lot": "lot", "no. lot": "lot", "nomor lot": "lot", "dye lot": "lot", "lot supplier": "lot",
          "lot pemasok": "lot", "asal barang": "origin", "asal pemasok": "origin", "origin": "origin"}
_TANDA = "••"
_PANJANG_NAMA = 200
_POTONG = 20_000

Peta = Dict[str, Tuple[str, str]]   # nama barang utuh → (nama yang tampil, "") ; kode utuh → (nama utuh, nama yang tampil)


def jenis(tipe_isi: str) -> str:
    """Jenis berkas yang dikenal pintu ini menurut `Content-Type`; "" = bukan urusannya (gambar, PDF, aliran)."""
    t = (tipe_isi or "").lower()
    return "csv" if "csv" in t else "xlsx" if "spreadsheetml" in t else "html" if "html" in t else ""


# ─── teks ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _kode(teks: str) -> List[str]:
    return [m.group(0) for rx in (_SKU_RE, KODE_TEKS_RE) for m in rx.finditer(teks)] if "-" in teks else []


async def _peta(teks: Iterable[str], hidden: Set[str]) -> Peta:
    if not hidden & {"grade", "lot"}:
        return {}
    nama, kode = set(), set()
    for t in teks:
        t = t.strip()
        if " " in t and len(t) <= _PANJANG_NAMA:
            nama.add(_VERSI_TAIL.sub("", t))   # VP-3 — cetakan pesanan yang tercampur: "NAMA MUTU (versi 1)"
        kode.update(_kode(t))
    barang: Dict[str, Dict[str, Any]] = {}
    for isian, nilai in (("name", sorted(nama)), ("sku", sorted(kode))):
        for i in range(0, len(nilai), _POTONG):
            async for p in db.products.find({isian: {"$in": nilai[i:i + _POTONG]}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "grade": 1, "variant_attrs.grade": 1}):
                barang[p.get("id") or p.get("sku")] = p
    mutu: Dict[str, Set[str]] = {}
    for p in barang.values():
        mutu.setdefault(p.get("name") or "", set()).update(
            str(g) for g in (p.get("grade"), (p.get("variant_attrs") or {}).get("grade")) if g)
    out: Peta = {n: (_strip_name(n, g, hidden), "") for n, g in mutu.items() if n}
    out.update({p["sku"]: (p["name"], out[p["name"]][0]) for p in barang.values() if p.get("sku") and p.get("name")})
    return out


def _samar(t: str, peta: Peta, hidden: Set[str]) -> str:
    inti = _VERSI_TAIL.sub("", t.strip())
    if inti in peta and not peta[inti][1]:
        t = t.replace(inti, peta[inti][0])
    elif "lot" in hidden and peta and _LOT_TAIL.search(t) and _LOT_TAIL.sub("", t).strip() in peta:
        t = _LOT_TAIL.sub("", t)
    for k in _kode(t):   # "KODE · Nama barang" dalam satu isian
        if k in peta and peta[k][1]:
            t = t.replace(*peta[k])
    return _mask_sku(t, hidden) if "-" in t else t


def _kolom_rahasia(judul: Iterable[Any], hidden: Set[str]) -> Set[int]:
    return {i for i, j in enumerate(judul) if _KOLOM.get(str(j or "").strip().lower()) in hidden}


# ─── CSV ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _baca_csv(badan: bytes) -> Tuple[Any, List[str]]:
    teks = badan.decode("utf-8")
    bom, teks = ("\ufeff", teks[1:]) if teks.startswith("\ufeff") else ("", teks)
    kepala = teks.split("\n", 1)[0]
    pisah = max(";,\t|", key=kepala.count)
    baris = list(csv.reader(io.StringIO(teks, newline=""), delimiter=pisah))
    return (bom, pisah, "\r\n" if kepala.endswith("\r") else "\n", teks.endswith("\n"), baris), [s for b in baris for s in b]


def _tulis_csv(isi: Any, ubah: Callable[[str], str], hidden: Set[str]) -> bytes:
    bom, pisah, akhir, tutup, baris = isi
    keluar, rahasia = io.StringIO(newline=""), set()
    w = csv.writer(keluar, delimiter=pisah, lineterminator=akhir)
    for b in baris:
        judul = _kolom_rahasia(b, hidden)
        w.writerow([_TANDA if i in rahasia and s and i not in judul else ubah(s) for i, s in enumerate(b)])
        rahasia |= judul
    teks = keluar.getvalue()
    return (bom + (teks if tutup else teks[:-len(akhir)] if teks else teks)).encode()


# ─── HTML ───────────────────────────────────────────────────────────────────────────────────────────────────────────
_POTONG_HTML = re.compile(r"(<(?:style|script)\b.*?</(?:style|script)>|<[^>]*>)", re.IGNORECASE | re.DOTALL)
_MAKS_TAG = 2000   # penanda yang lebih panjang = gambar yang ditanam


def _baca_html(badan: str) -> Tuple[Any, List[str]]:
    potong = _POTONG_HTML.split(badan)
    return potong, [_html.unescape(t) for t in potong[::2]]


def _tulis_html(potong: Any, ubah: Callable[[str], str], hidden: Set[str]) -> str:
    def isi(t: str) -> str:
        asli = _html.unescape(t)
        baru = ubah(asli)
        return t if baru == asli else _html.escape(baru, quote=False)
    return "".join(isi(t) if not i % 2 else t if len(t) > _MAKS_TAG or "-" not in t else _mask_sku(t, hidden) for i, t in enumerate(potong))


# ─── Excel ──────────────────────────────────────────────────────────────────────────────────────────────────────────
_ISI_XML = re.compile(r">([^<>]+)<")
_SEL = re.compile(r'<c r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.DOTALL)
_JENIS_SEL = re.compile(r'\s+t="[^"]*"')
_TEKS_XML = re.compile(r"<t(?:\s[^>]*)?>([^<]*)</t>")


def _baca_xlsx(badan: bytes) -> Tuple[Any, List[str]]:
    with zipfile.ZipFile(io.BytesIO(badan)) as z:
        isi = [(i, z.read(i)) for i in z.infolist()]
    bagian = [(i, b.decode("utf-8") if i.filename.endswith((".xml", ".rels", ".vml")) else b) for i, b in isi]
    return bagian, [_html.unescape(m) for _i, b in bagian if isinstance(b, str) for m in _ISI_XML.findall(b)]


def _tutup_kolom(lembar: str, bersama: List[str], hidden: Set[str]) -> str:
    """Isi kolom berjudul mutu/LOT/asal diganti tanda, dari bawah judulnya sampai akhir lembar."""
    rahasia: Dict[str, int] = {}

    def sel(m: "re.Match[str]") -> str:
        kolom, baris, sifat, isi = m[1], int(m[2]), m[3], m[4] or ""
        teks = ""
        if 't="s"' in sifat:
            n = re.search(r"<v>(\d+)</v>", isi)
            teks = bersama[int(n[1])] if n and int(n[1]) < len(bersama) else ""
        elif 't="inlineStr"' in sifat:
            teks = "".join(_TEKS_XML.findall(isi))
        if _kolom_rahasia([_html.unescape(teks)], hidden):
            rahasia[kolom] = baris
        elif isi and kolom in rahasia and baris > rahasia[kolom]:
            return f'<c r="{kolom}{baris}"{_JENIS_SEL.sub("", sifat)} t="inlineStr"><is><t>{_TANDA}</t></is></c>'
        return m[0]
    return _SEL.sub(sel, lembar)


def _tulis_xlsx(bagian: Any, ubah: Callable[[str], str], hidden: Set[str]) -> bytes:
    def teks(m: "re.Match[str]") -> str:
        asli = _html.unescape(m[1])
        baru = ubah(asli)
        return m[0] if baru == asli else f">{_html.escape(baru, quote=False)}<"
    bersama = next((["".join(_TEKS_XML.findall(s)) for s in re.findall(r"<si>(.*?)</si>|<si/>", b, re.DOTALL)]
                    for i, b in bagian if i.filename == "xl/sharedStrings.xml"), [])
    keluar = io.BytesIO()
    with zipfile.ZipFile(keluar, "w", zipfile.ZIP_DEFLATED) as z:
        for i, b in bagian:
            if isinstance(b, str):
                if i.filename.startswith("xl/worksheets/"):
                    b = _tutup_kolom(b, bersama, hidden)
                b = _mask_sku(_ISI_XML.sub(teks, b), hidden)
            z.writestr(i, b, compress_type=i.compress_type)
    return keluar.getvalue()


# ─── pintu ──────────────────────────────────────────────────────────────────────────────────────────────────────────
_ALAT = {"csv": (_baca_csv, _tulis_csv), "xlsx": (_baca_xlsx, _tulis_xlsx),
         "html": (lambda b: _baca_html(b.decode("utf-8")), lambda p, u, h: _tulis_html(p, u, h).encode()), "teks": (_baca_html, _tulis_html)}


async def _jalankan(alat: str, badan: Any, hidden: Set[str]) -> Any:
    baca, tulis = _ALAT[alat]
    isi, teks = await asyncio.to_thread(baca, badan)
    peta = await _peta(teks, hidden)
    return await asyncio.to_thread(tulis, isi, lambda t: _samar(t, peta, hidden), hidden)


async def samarkan(badan: bytes, tipe_isi: str, hidden: Set[str]) -> bytes:
    """Berkas `badan` seperti boleh dilihat pembaca dengan atribut tersembunyi `hidden`; bentuk berkasnya tetap."""
    alat = jenis(tipe_isi)
    return await _jalankan(alat, badan, set(hidden)) if hidden and alat and badan else badan


async def html_terlihat(html: str, actor: Optional[Dict[str, Any]] = None) -> str:
    """Halaman yang akan dijadikan PDF, seperti boleh dilihat pelakunya (di luar permintaan pengguna: utuh)."""
    from request_context import get_actor
    actor = actor or get_actor()
    hidden = await hidden_for_user(actor) if actor else set()
    return await _jalankan("teks", html, set(hidden)) if hidden else html
