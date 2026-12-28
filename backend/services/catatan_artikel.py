"""PRODUK-1 (T-11, T-13, T-15) — catatan kerja pendaftaran dipisahkan dari keterangan untuk pelanggan (INV-PRODUK-01).

Impor Barang Masuk Manual dan skrip opname 18 dan 22 Des menulis nama berkas, batch, pemasok, dan "PERKIRAAN" di `description` artikel, lalu
diwarisi variannya. Kalimat itu tampil sebagai keterangan produk di katalog, kasir, dan etalase. Sejak ini:

* yang baru ditulis di `catatan_kerja` dan `perkiraan` = {"gramasi": 160, "lebar": 1.48} (angka bawaan, belum diukur);
* yang lama dikenali dari kalimatnya saat dibaca (`pisahkan`), tanpa mengubah datanya. Yang ditulis orang di depan atau di belakang kalimat itu
  tetap keterangan. Begitu keterangannya disimpan orang, catatannya ikut dipindahkan (`susun_simpanan`).

Satu fungsi untuk semua jawaban: `untuk_layar(dok, manage=...)`. Dipasang di `catalog_access.public_product` (artikel, varian, daftar barang),
`katalog_service.lengkapi` (kasir, HP, pemilih barang), dan setiap pembaca dokumen barang utuh lainnya; `jaring` menyapu jawaban JSON bagi yang
tidak boleh mengubah produk (`redaksi_respons`), jadi pintu baru yang lupa memasangnya tetap tidak membocorkan.
Pemeriksa: `scripts/guardrails/verify_catatan_artikel.py`, `tests_mem/test_PRODUK1_sapuan_catatan.py` (mengetuk semua alamat GET).
"""
import re
import time
from typing import Any, Dict, Tuple

#: Kalimat otomatis dari awal sampai akhirnya. Bila ujungnya tidak ditemukan (terpotong), seluruh sisa teksnya dianggap catatan.
_PEMBUKA = (r"Didaftarkan dari impor Excel Barang Masuk Manual\b", r"Barang baru opname Gudang\b", r"PRODUK SEMENTARA dari opname gudang\b")
_PENUTUP = (r"Harga jual belum diisi\.", r"\[[A-Z0-9][A-Z0-9-]{5,}\]", r"\[[A-Z0-9][A-Z0-9-]{5,}\]")
OTOMATIS = re.compile("|".join(f"(?:{a}.*?(?:{b}|$))" for a, b in zip(_PEMBUKA, _PENUTUP)), re.S)
UKURAN = re.compile(r"[Ll]ebar (\d+(?:[.,]\d+)?) m & gramasi (\d+(?:[.,]\d+)?) g/m² PERKIRAAN")
#: Potongan yang harus ada di badan jawaban supaya `jaring` mengurai isinya.
_CIRI = (b'"catatan_kerja"', b"impor Excel Barang Masuk Manual", b"Barang baru opname Gudang", b"PRODUK SEMENTARA dari opname")
UKURAN_KAIN = ("gramasi", "lebar")
_SAMA = 1e-6


def _angka(v: Any) -> float:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def _pecah(teks: str) -> Tuple[str, str]:
    """(keterangan yang ditulis orang, catatan otomatisnya)."""
    m = OTOMATIS.search(teks)
    if not m:
        return teks, ""
    orang = [x.strip(" \t\r\n") for x in (teks[:m.start()], teks[m.end():])]
    return "\n".join(x for x in orang if x), m.group(0).strip()


def _bawaan(dok: Dict[str, Any], catatan: str) -> Dict[str, float]:
    """Angka bawaan yang masih tercatat. `perkiraan` yang ada di dokumen (walau kosong) menang atas kalimat lamanya."""
    if isinstance(dok.get("perkiraan"), dict):
        return dict(dok["perkiraan"])
    ukur = UKURAN.search(catatan)
    return {"lebar": _angka(ukur.group(1)), "gramasi": _angka(ukur.group(2))} if ukur else {}


def pisahkan(dok: Dict[str, Any]) -> Dict[str, Any]:
    """`{description, catatan_kerja, perkiraan}` satu artikel atau varian. `perkiraan` = nama ukuran yang nilainya masih angka bawaan."""
    teks, dipisah = _pecah(str(dok.get("description") or ""))
    lama = str(dok.get("catatan_kerja") or "")
    catatan = "\n".join(dict.fromkeys(x for x in (lama, dipisah) if x))
    bawaan = _bawaan(dok, catatan)
    return {"description": teks, "catatan_kerja": catatan,
            "perkiraan": [k for k in UKURAN_KAIN if k in bawaan and abs(_angka(dok.get(k)) - _angka(bawaan[k])) < _SAMA]}


def untuk_layar(dok: Dict[str, Any], *, manage: bool) -> Dict[str, Any]:
    """Salinan dokumen barang atau artikel yang boleh dikirim ke layar. Catatan kerjanya hanya untuk yang boleh mengubah produk; nama pemasok
    ada di dalamnya. Dokumen tanpa keterangan maupun catatan dikembalikan apa adanya."""
    if not isinstance(dok, dict) or not any(k in dok for k in ("description", "catatan_kerja", "perkiraan")):
        return dok
    p = pisahkan(dok)
    out = {k: v for k, v in dok.items() if k not in ("catatan_kerja", "perkiraan")}
    if "description" in dok:
        out["description"] = p["description"]
    if manage and p["catatan_kerja"]:
        out["catatan_kerja"] = p["catatan_kerja"]
    if p["perkiraan"]:
        out["perkiraan"] = p["perkiraan"]
    return out


async def boleh_lihat(actor: Any) -> bool:
    """Yang boleh membaca catatan pendaftaran = yang boleh mengubah produk."""
    from dependencies import has_permission
    return bool(actor) and await has_permission(actor, "product", "update")


_hak: Dict[str, Tuple[float, int, bool]] = {}


async def boleh_token(token: str) -> bool:
    """`boleh_lihat` untuk pemilik sesi, disimpan sebentar seperti `field_visibility.hidden_for_token`. Tanpa sesi = tidak."""
    from db import db
    from services import field_visibility as fv
    if not token:
        return False
    kini, versi, simpan = time.time(), fv.versi(), _hak.get(token)
    if simpan and simpan[0] > kini and simpan[1] == versi:
        return simpan[2]
    sesi = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    aktor = await db.users.find_one({"id": (sesi or {}).get("user_id")}, {"_id": 0, "password_hash": 0}) if sesi else None
    boleh = await boleh_lihat(aktor)
    if len(_hak) > 5000:
        _hak.clear()
    _hak[token] = (kini + fv.TTL, versi, boleh)
    return boleh


def mungkin_ada(badan: bytes) -> bool:
    return any(c in badan for c in _CIRI)


def jaring(data: Any) -> Any:
    """Lapis terakhir di jawaban JSON bagi yang tidak boleh mengubah produk: catatan dibuang dan kalimat otomatisnya dipotong dari `description`.
    Teks lain dibiarkan: skrip opname menulis kalimat berpembuka sama sebagai catatan dokumen Barang Masuk Manual, dan orang mengetiknya juga."""
    if isinstance(data, dict):
        return {k: _pecah(v)[0] if k == "description" and isinstance(v, str) else jaring(v) for k, v in data.items() if k != "catatan_kerja"}
    if isinstance(data, list):
        return [jaring(v) for v in data]
    return data


def seperti_dilihat(dok: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumen dengan `description` seperti yang tampil di layar, untuk dibandingkan dengan nilai yang dilihat penyimpannya (P1-C)."""
    return {**dok, "description": pisahkan(dok)["description"]}


def susun_simpanan(dok: Dict[str, Any], upd: Dict[str, Any]) -> Dict[str, Any]:
    """Tambahan yang ditulis bersama `upd`: catatan lama yang masih di `description` dipindahkan sebelum tertimpa keterangan baru."""
    if "description" not in upd:
        return {}
    kini, (teks, dikirim) = pisahkan(dok), _pecah(str(upd.get("description") or ""))
    out: Dict[str, Any] = {"description": teks} if dikirim else {}
    catatan = "\n".join(dict.fromkeys(x for x in (kini["catatan_kerja"], dikirim) if x))
    if catatan and catatan != str(dok.get("catatan_kerja") or ""):
        out["catatan_kerja"] = catatan
        bawaan = _bawaan(dok, catatan)
        if bawaan and not isinstance(dok.get("perkiraan"), dict):
            out["perkiraan"] = bawaan
    return out


def nyatakan_diukur(dok: Dict[str, Any], ukuran: Any) -> Dict[str, Any]:
    """`perkiraan` sesudah orang menyatakan ukuran itu hasil ukur, juga bila angkanya kebetulan sama dengan angka bawaan."""
    asing = [k for k in ukuran if k not in UKURAN_KAIN]
    if asing:
        raise ValueError(f"Ukuran yang bisa dinyatakan sudah diukur hanya gramasi dan lebar, bukan {', '.join(asing)}.")
    bawaan = _bawaan(dok, pisahkan(dok)["catatan_kerja"])
    return {"perkiraan": {k: v for k, v in bawaan.items() if k not in ukuran}}
