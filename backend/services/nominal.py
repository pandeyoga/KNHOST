"""G3-C — REDAKTOR NOMINAL satu pintu (permintaan pemilik 29 Nov; keputusan M36–M42).

Registri (angka mana milik kelompok mana) ada di `nominal_registry.py`. Berkas ini pelaksananya: kelompok yang
tersembunyi untuk seorang pengguna (dari IZIN perannya, bukan nama peran), penyamaran objek respons/dokumen, antrean
meja, konteks cetak, dan pemeriksa penanda yang dikirim balik. Dipakai middleware respons (`services/redaksi_respons.py`)
dan agregator yang tidak lewat JSON (PDF, WA, ekspor, Tanya KN).
"""
from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple

import nominal_registry as reg

_cache: Dict[str, Any] = {}
_TTL = 15.0


#: Kunci di izin pembaca yang membawa kelompok tertutup karena lingkup kerjanya (`izin_pembaca`), bukan karena izinnya.
TERTUTUP = "_nominal_tertutup"


def tersembunyi(perms: Optional[Mapping[str, Any]]) -> FrozenSet[str]:
    """Kelompok AKTIF yang tidak dipegang peran berizin `perms` (aksi `nominal.<kelompok>`; `"*"` = semua).
    `perms=None` = pemanggil sistem (tanpa pengguna) → tidak ada yang disamarkan."""
    if perms is None:
        return frozenset()
    held = set((perms or {}).get(reg.SUMBER_DAYA) or [])
    if "*" in held:
        return frozenset()
    return frozenset(k for k in reg.AKTIF if k not in held) | frozenset((perms or {}).get(TERTUTUP) or ())


#: G3-A (keputusan pemilik) — peran yang bekerja per gudang melihat barang semua PT, tetapi tidak harga jual maupun harga
#: modalnya. Sifat perannya yang menentukan; izin lihat nominal yang terpasang pada peran itu tidak berlaku.
TERTUTUP_BAGI_GUDANG = frozenset({"harga_jual", "harga_beli", "harga_pokok"})


def tersembunyi_peran(role: Optional[str], perms: Optional[Mapping[str, Any]]) -> FrozenSet[str]:
    """Kelompok tersembunyi satu peran: dari izinnya, ditambah `TERTUTUP_BAGI_GUDANG` bila lingkup kerjanya per gudang."""
    from services.lingkup_gudang import bekerja_per_gudang
    return tersembunyi(perms) | (TERTUTUP_BAGI_GUDANG if role and bekerja_per_gudang(role) else frozenset())


def izin_pembaca(role: Optional[str], perms: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Izin peran pembaca dengan kelompok nominal yang tertutup bagi lingkup kerjanya sudah dicabut — untuk layanan yang
    menerima izin, bukan akun (jejak dokumen)."""
    out = dict(perms or {})
    tutup = tersembunyi_peran(role, out)
    if "*" in (out.get(reg.SUMBER_DAYA) or []):
        out[reg.SUMBER_DAYA] = [k for k in reg.AKTIF if k not in tutup]
    return {**out, TERTUTUP: sorted(tutup)} if tutup else out


async def tersembunyi_untuk(user: Optional[Dict[str, Any]]) -> FrozenSet[str]:
    """Kelompok tersembunyi untuk pengguna (matriks yang sama dengan `has_permission`, ditambah sifat perannya)."""
    if not user:
        return frozenset()
    from dependencies import permission_matrix
    role = user.get("role") or ""
    return tersembunyi_peran(role, (await permission_matrix()).get(role) or {})


async def kabar_untuk(user: Optional[Dict[str, Any]], note: Dict[str, Any], kelompok: Tuple[str, ...] = ()) -> Dict[str, Any]:
    """Kabar (lonceng, dorongan HP, WhatsApp, ringkasan harian) seperti yang boleh dibaca SATU penerima: judul & isi ber-
    Rupiah → "Rp ••••". Sama dengan layarnya: `kelompok` = kelompok nominal angkanya, disamarkan bila tersembunyi bagi
    penerima itu. G3-A — yang bekerja per gudang tidak menerima nominal barang apa pun, kecuali uangnya sendiri."""
    from services.lingkup_gudang import bekerja_per_gudang
    if not user or not any(isinstance(note.get(k), str) and _RP.search(note[k]) for k in ("title", "body")):
        return note
    kelompok = kelompok or reg.KABAR.get(str(note.get("type") or note.get("notif_type") or ""), ())
    tutup = bool(kelompok) and bool(kena(kelompok, await tersembunyi_untuk(user)))
    if not tutup and bekerja_per_gudang(user):
        tutup = not any(k in str(note.get("link") or "") for k in reg.KABAR_UANG_SENDIRI)
    return {**note, **{k: samarkan_teks(note[k]) for k in ("title", "body") if k in note}} if tutup else note


async def tersembunyi_token(token: str) -> FrozenSet[str]:
    """Seperti `tersembunyi_untuk`, dari token sesi; cache 15 dtk yang ikut dibatalkan `field_visibility.invalidate`
    (dipanggil setiap matriks izin disimpan)."""
    if not token:
        return frozenset()
    from services import field_visibility as fv
    hit = _cache.get(token)
    now = time.time()
    if hit and hit[0] > now and hit[2] == fv._version["n"]:   # noqa: SLF001 — versi matriks bersama
        return hit[1]
    from db import db
    session = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    user = await db.users.find_one({"id": (session or {}).get("user_id")}, {"_id": 0, "role": 1}) if session else None
    hidden = await tersembunyi_untuk(user) if user else frozenset()
    _cache[token] = (now + _TTL, hidden, fv._version["n"])   # noqa: SLF001
    return hidden


_cache_gudang: Dict[str, Tuple[float, bool, int]] = {}


async def pembaca_gudang_token(token: str) -> bool:
    """G3-A — pemilik sesi ini bekerja per gudang (sifat perannya)? Cache sama dengan `tersembunyi_token`."""
    if not token:
        return False
    from services import field_visibility as fv
    from services.lingkup_gudang import bekerja_per_gudang
    hit, now = _cache_gudang.get(token), time.time()
    if hit and hit[0] > now and hit[2] == fv._version["n"]:   # noqa: SLF001
        return hit[1]
    from db import db
    session = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    user = await db.users.find_one({"id": (session or {}).get("user_id")}, {"_id": 0, "role": 1}) if session else None
    out = bekerja_per_gudang(user)
    if len(_cache_gudang) > 5000:
        _cache_gudang.clear()
    _cache_gudang[token] = (now + _TTL, out, fv._version["n"])   # noqa: SLF001
    return out


async def id_pembaca(token: str) -> str:
    """Id akun pemilik sesi (dipakai hanya di `ISIAN_GUDANG`)."""
    from db import db
    return ((await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})) or {}).get("user_id") or ""


def saring_gudang(path: str) -> bool:
    """Respons jalur ini dibersihkan dari uang bagi pembaca gudang: pintu gudang + pesanan (jual & beli) + data barang dan
    pemasok yang hanya ia baca (`nominal_registry.UANG_GUDANG_BACAAN`)."""
    from services.lingkup_gudang import pintu_gudang
    if path.endswith(reg.HITUNGAN_DOKUMEN):
        return False
    return pintu_gudang(path) or path.startswith(reg.UANG_GUDANG_BACAAN)


# ─── Penyamaran ────────────────────────────────────────────────────────────────────────────────────────────────────
import re  # noqa: E402

_UANG = re.compile(reg.POLA_UANG, re.IGNORECASE)
_BUKAN = re.compile(reg.POLA_BUKAN_UANG, re.IGNORECASE)
#: "Rp 1.250.000", "Rp1.250.000,50", "IDR 5.000", "Rp 2,5 jt" → "Rp ••••".
_RP = re.compile(r"(?:Rp|IDR)\.?\s?-?\d[\d.,]*(?:\s?(?:jt|juta|rb|ribu|miliar|M|T)\b)?")
_ANGKA_TEKS = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def samarkan_teks(s: Any) -> Any:
    """Nominal Rupiah di dalam kalimat → "Rp ••••" (alasan persetujuan, subjudul meja, catatan riwayat)."""
    return _RP.sub(reg.MASK_RP, s) if isinstance(s, str) and ("Rp" in s or "IDR" in s) else s


def _angka(v: Any) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) or \
        (isinstance(v, str) and bool(_ANGKA_TEKS.match(v.strip())))


def kunci_uang(key: str, kunci: frozenset, pola: bool) -> bool:
    """Kunci ini kunci uang menurut aturan jenis? Eksplisit menang; pola tunduk pada pengecualian bukan-uang."""
    if key in kunci:
        return True
    return bool(pola and _UANG.search(key) and not _BUKAN.search(key))


def _walk(o: Any, aturan: Dict[str, Any], uang: bool) -> Any:
    kunci, pola, teks = aturan.get("kunci") or frozenset(), bool(aturan.get("pola")), bool(aturan.get("teks"))
    kecuali, bebas = aturan.get("kecuali") or frozenset(), aturan.get("baris_bebas_kind") or frozenset()
    if isinstance(o, dict):
        if bebas and o.get("kind") in bebas:
            return o
        out = {}
        for k, v in o.items():
            if not isinstance(k, str) or k in kecuali:
                out[k] = v
                continue
            eks = k in kunci
            bukan = (not eks) and bool(_BUKAN.search(k))
            this = eks or (not bukan and (uang or kunci_uang(k, kunci, pola)))
            if k in reg.WADAH_UANG and isinstance(v, dict):
                out[k] = {x: reg.MASK if _angka(y) else y for x, y in _walk(v, aturan, True).items()}
            elif isinstance(v, (dict, list)):
                out[k] = _walk(v, aturan, this)
            elif this and _angka(v):
                out[k] = reg.MASK
            elif teks and isinstance(v, str):
                out[k] = samarkan_teks(v)
            else:
                out[k] = v
        return out
    if isinstance(o, list):
        return [reg.MASK if (uang and _angka(v)) else _walk(v, aturan, uang) if isinstance(v, (dict, list))
                else samarkan_teks(v) if teks else v for v in o]
    return o


def samarkan_semua(obj: Any) -> Any:
    """Semua isian bernama uang dan kalimat ber-Rupiah tertutup (jumlah barang, hari, dan hitungan dokumen tetap)."""
    return _walk(obj, {"kunci": reg.KUNCI_UANG_GUDANG, "pola": True, "teks": True}, False)


def kena(kelompok: Any, hidden: FrozenSet[str]) -> FrozenSet[str]:
    """Kelompok tersembunyi yang mengenai aturan bertuple `kelompok` (kosong = tidak disamarkan)."""
    return frozenset(kelompok or ()) & frozenset(hidden or ())


#: Kunci akar amplop daftar berhalaman yang berupa jumlah/halaman (bukan uang).
_AMPLOP = frozenset({"total", "page", "page_size", "pages", "has_more", "total_pages"})


def _akar_amplop(k: str, v: Any, aturan: Dict[str, Any]) -> Any:
    """Putaran susulan 2 — kunci akar amplop berhalaman selain `_AMPLOP` (total/page/page_size/has_more/pages):
    objek/daftar dijalani; SKALAR angka disamarkan GAGAL-TERTUTUP kecuali namanya cocok `POLA_BUKAN_UANG` (count, qty,
    status, `_days`, rank, `_id`, …); teks "Rp …" disamarkan."""
    if k in _AMPLOP or k in (aturan.get("kecuali") or ()):
        return v
    if isinstance(v, (dict, list)):
        return _walk(v, aturan, False)
    if _angka(v) and not _BUKAN.search(k):
        return reg.MASK
    if aturan.get("teks") and isinstance(v, str):
        return samarkan_teks(v)
    return v


def _kena_butir(aturan: Dict[str, Any], hidden: FrozenSet[str]) -> Dict[str, FrozenSet[str]]:
    """`key` butir → kelompok tersembunyi yang mengenai jenis butirnya (`JENIS[...]["butir"]`; kosong = tidak kena)."""
    out: Dict[str, FrozenSet[str]] = {}
    for key, jenis in (aturan.get("butir") or {}).items():
        h = kena(reg.JENIS[jenis]["kelompok"], hidden)
        if h:
            out[key] = h
    return out


def _samarkan_butir(obj: Any, aturan: Dict[str, Any], hidden: FrozenSet[str]) -> Tuple[Any, FrozenSet[str]]:
    """G6-A putaran perbaikan 1 — unsur `items` ber-`key` terdaftar di `butir` disamarkan menurut jenis butirnya.
    → (objek, kelompok yang benar-benar menyamarkan unsur)."""
    kb = _kena_butir(aturan, hidden)
    if not kb or not isinstance(obj, dict) or not isinstance(obj.get("items"), list):
        return obj, frozenset()
    hit: set = set()
    items = []
    for it in obj["items"]:
        key = it.get("key") if isinstance(it, dict) else None
        if key in kb:
            hit |= kb[key]
            it = _walk(it, reg.JENIS[aturan["butir"][key]], False)
        items.append(it)
    return ({**obj, "items": items}, frozenset(hit)) if hit else (obj, frozenset())


def samarkan(obj: Any, jenis: str, hidden: FrozenSet[str]) -> Any:
    """Samarkan `obj` (respons/dokumen) menurut aturan jenis `jenis` bila salah satu kelompoknya tersembunyi.
    Tanpa kelompok tersembunyi yang mengenai → `obj` apa adanya (objek yang sama). Objek akar dict diberi `FLAG`.
    Unsur `items` yang terdaftar di `butir` jenis ini disamarkan lebih dulu menurut jenis butirnya sendiri."""
    aturan = reg.JENIS.get(jenis)
    if not aturan:
        raise KeyError(f"jenis nominal tidak terdaftar: {jenis}")
    obj, hit_butir = _samarkan_butir(obj, aturan, hidden)
    hit = kena(aturan["kelompok"], hidden)
    if not hit:
        if hit_butir and isinstance(obj, dict):
            obj[reg.FLAG] = sorted(hit_butir)
        return obj
    hit = hit | hit_butir
    di = aturan.get("di")
    if isinstance(obj, dict) and "items" in obj and ("page" in obj or "page_size" in obj):
        # amplop daftar berhalaman (`pagination.envelope`): `total`/`page`/`page_size`/`has_more` = jumlah baris &
        # halaman, bukan uang. Putaran susulan: kunci akar lain ikut disamarkan — objek (`totals`) dijalani; putaran
        # susulan 2: SKALAR (`total_amount`, `sum`, `note` "Sisa Rp …") gagal-tertutup (`_akar_amplop`).
        di = set(di or ()) | {"items"} if di else None
        out = {k: _akar_amplop(k, v, aturan) if di is None
               else (_walk(v, aturan, False) if k in di else v) for k, v in obj.items()}
    elif di and isinstance(obj, dict):
        out = {k: (_walk(v, aturan, False) if k in di else v) for k, v in obj.items()}
    else:
        out = _walk(obj, aturan, False)
    if isinstance(out, dict):
        out[reg.FLAG] = sorted(hit)
    return out


# ─── Harga modal di semua respons (G1-E, O3-4) ─────────────────────────────────────────────────────────────────────
_HPP_BEBAS = [re.compile(rx) for rx in reg.HPP_BELUM_DISARING]
_HPP_ARTI_LAIN = [(re.compile(rx), kunci) for rx, kunci in reg.HPP_ARTI_LAIN.items()]
_HPP_BADAN = re.compile(('"(?:%s|floor_from)"\\s*:|"cost"\\s*:\\s*true|biaya pokok|HPP' % "|".join(sorted(
    {*reg.KUNCI_HPP_RESPONS, *reg.KUNCI_HPP_DI_DALAM}))).encode())
#: "biaya pokok Rp 31.680", "HPP: Rp 5.000" di dalam kalimat → angkanya saja yang disamarkan.
_HPP_TEKS = re.compile(r"((?:biaya pokok|HPP)[^.;\d\n]{0,12}?)(?:Rp|IDR)\.?\s?-?\d[\d.,]*\d|((?:biaya pokok|HPP)[^.;\d\n]{0,12}?)Rp\s?\d")


def saring_hpp(path: str, hidden: FrozenSet[str]) -> bool:
    """Respons jalur ini wajib bersih dari harga modal? Ya bila pembaca tidak memegang kelompok "harga pokok" dan
    jalurnya tidak terdaftar di `nominal_registry.HPP_BELUM_DISARING`."""
    return "harga_pokok" in (hidden or ()) and not any(rx.search(path) for rx in _HPP_BEBAS)


def mungkin_ada_hpp(raw: bytes) -> bool:
    """Saringan murah sebelum mengurai JSON."""
    return bool(_HPP_BADAN.search(raw or b""))


def _kunci_hpp(k: Any, v: Any) -> bool:
    if k in reg.KUNCI_HPP_BUKAN_ANGKA:
        return True
    return k in reg.KUNCI_HPP_RESPONS and (v is None or _angka(v))


def buang_hpp(o: Any, path: str = "") -> Any:
    """Buang harga modal dari badan respons. Kunci bernilai objek/teks bukan angka (mis. penjelasan rumus "margin_pct")
    tetap ada dan isinya ikut diperiksa; batas bawah harga yang berasal dari modal dirapikan `price_guard_service`.
    G6-C — baris jurnal rencana ber-`cost: true` dibuang utuh; `path` = jalur, untuk nama yang berarti lain di sana."""
    return _tanpa_hpp(o, "", frozenset().union(*(kunci for rx, kunci in _HPP_ARTI_LAIN if rx.search(path))))


def _tanpa_hpp(o: Any, induk: str, tetap: FrozenSet[str]) -> Any:
    if isinstance(o, dict):
        if "floor_from" in o:
            from services.price_guard_service import tanpa_hpp
            o = tanpa_hpp(o)
        dalam = reg.KUNCI_HPP_DI_DALAM.get(induk, ())
        return {k: _tanpa_hpp(v, k, tetap) for k, v in o.items() if k in tetap or not (_kunci_hpp(k, v) or k in dalam)}
    if isinstance(o, list):
        return [_tanpa_hpp(v, induk, tetap) for v in o if not (isinstance(v, dict) and v.get("cost") is True)]
    if isinstance(o, str) and ("biaya pokok" in o or "HPP" in o):
        return _HPP_TEKS.sub(lambda m: (m.group(1) or m.group(2)) + reg.MASK_RP, o)
    return o


_GUDANG_BEBAS = [re.compile(rx) for rx in reg.UANG_GUDANG_BEBAS]
_ATURAN_GUDANG = {"kunci": reg.KUNCI_UANG_GUDANG | reg.KUNCI_HPP_RESPONS, "teks": True}
#: Gagal-tertutup: isian harga atau jumlah uang yang belum didaftarkan (`global_price`, `harga_kontrak`, `net_subtotal`)
#: tetap tertutup bagi petugas gudang; `total`, `sisa`, dan `value` tidak ikut karena di gudang berarti jumlah barang.
_HARGA_GUDANG = re.compile(r"(^|_)(price|harga|hpp|cogs|margin|subtotal|amount|nilai|dpp)(_|$)")
_BUKAN_HARGA = re.compile(r"(_count|_days|_qty|_id|_ids|_rolls|_pct|_percent|_persen|_rate|_pembilang|_penyebut)$")


def _nilai_barang(o: Any) -> Any:
    """`value` di gudang biasanya jumlah atau pilihan formulir; yang berupa uang hanya nilai penyesuaian (`adjustment`) dan
    antrean meja bertanda `value_kind: money`. Isian bernama harga ikut ditutup (`_HARGA_GUDANG`), kecuali `nilai` di
    peringatan laporan mutasi (ber-`kode`, isinya selisih jumlah). Catatan kerja penutupan opname (`roll_count.ops`, memuat
    jurnalnya) tidak dikirim dan nilai roll hilangnya ditutup."""
    if isinstance(o, list):
        return [_nilai_barang(x) for x in o]
    if not isinstance(o, dict):
        return o
    if isinstance(o.get("field"), str) and "to" in o:   # riwayat perubahan dokumen: uangnya dikenali dari nama isian yang berubah
        if o["field"] in reg.PERUBAHAN_UANG or _HARGA_GUDANG.search(o["field"]):
            o = {**o, **{k: reg.MASK for k in ("from", "to") if _angka(o.get(k))}}
        elif isinstance(o["to"], str) and " @ " in o["to"]:   # catatan lama: "30 yard @ harga"
            o = {**o, "to": o["to"].split(" @ ")[0]}
    jumlah = {"nilai"} if "kode" in o else ()
    out = {k: reg.MASK if (isinstance(k, str) and _angka(v) and _HARGA_GUDANG.search(k) and not _BUKAN_HARGA.search(k)
                           and k not in jumlah)
           else _nilai_barang(v) for k, v in o.items()}
    if isinstance(out.get("roll_count"), dict):
        out["roll_count"].pop("ops", None)
        for x in (out["roll_count"].get("missing_adjustments") or {}).values():   # nilai roll yang tidak ditemukan
            if isinstance(x, dict) and _angka(x.get("value")):
                x["value"] = reg.MASK
    adj = out.get("adjustment")
    if isinstance(adj, dict) and _angka(adj.get("value")):
        out["adjustment"] = {**adj, "value": reg.MASK}
    if out.get("value_kind") == "money":
        out["rows"] = [{**r, "value": reg.MASK} if isinstance(r, dict) and _angka(r.get("value")) else r
                       for r in out.get("rows") or []]
        if _angka(out.get("total_value")):
            out["total_value"] = reg.MASK
    return out


_ATURAN_GUDANG_JALUR = {awal: {**_ATURAN_GUDANG, "kunci": _ATURAN_GUDANG["kunci"] | kunci}
                        for awal, kunci in reg.UANG_GUDANG_JALUR.items()}
#: G2-D — jalur yang harganya bisa diisi orang gudang sendiri; penyaringnya perlu tahu siapa pembacanya.
ISIAN_GUDANG = ("/api/purchase-requisitions", "/api/rfqs")


def samarkan_gudang(body: Any, path: str = "", pembaca_id: str = "") -> Any:
    """G3-A — badan respons untuk petugas gudang: harga jual, harga modal, dan nilai barang disamarkan ("••••"), kalimat
    ber-Rupiah juga; jumlah barang, pelanggan, dan tujuan apa adanya. G2-D — di permintaan pembelian & RFQ harga yang diisi
    `pembaca_id` sendiri tetap terbaca."""
    if any(rx.search(path) for rx in _GUDANG_BEBAS):
        return body
    aturan = next((a for awal, a in _ATURAN_GUDANG_JALUR.items() if path.startswith(awal)), _ATURAN_GUDANG)
    out = _nilai_barang(_walk(body, aturan, False))
    if path.startswith("/api/rfqs"):
        out = _total_penawaran(out)
    return kembalikan_isian_sendiri(body, out, pembaca_id) if pembaca_id and path.startswith(ISIAN_GUDANG) else out


_DIKENAL = frozenset().union(*reg.ANGKA_BUKAN_UANG.values())


def angka_bukan_uang(jejak: str, path: str = "") -> bool:
    """Angka di `jejak` (`.items.quantity`; riwayat perubahan `.changes.to[item_qty]`) terdaftar sebagai bukan uang? Yang belum terdaftar dianggap uang yang
    bocor: pemeriksanya merah sampai isian itu disamarkan atau didaftarkan (`nominal_registry.ANGKA_BUKAN_UANG`)."""
    if path.endswith(reg.HITUNGAN_DOKUMEN):
        return True
    if jejak.endswith("]"):
        return jejak[jejak.index("[") + 1:-1] in reg.PERUBAHAN_BUKAN_UANG
    ruas = jejak.strip(".").split(".")
    if jejak in _DIKENAL or ruas[-1] in _DIKENAL or ".".join(ruas[-2:]) in _DIKENAL:
        return True
    return any(p in reg.PETA_BUKAN_UANG or f"{path.rsplit('/', 1)[-1]}.{p}" in reg.PETA_BUKAN_UANG for p in ruas[:-1])


def _total_penawaran(o: Any) -> Any:
    """`total` pada baris pemasok RFQ = nilai penawarannya (di amplop daftar = banyaknya RFQ, tidak disentuh)."""
    if isinstance(o, list):
        return [_total_penawaran(x) for x in o]
    if not isinstance(o, dict):
        return o
    return {k: reg.MASK if k == "total" and "supplier_id" in o and _angka(v) else _total_penawaran(v) for k, v in o.items()}


def kembalikan_isian_sendiri(asli: Any, out: Any, uid: str) -> Any:
    """Harga yang diketik pembaca: baris permintaan pembelian buatannya yang perkiraannya diketik (`est_price_source: input`;
    yang diisi server dari data barang tetap tertutup), dan penawaran RFQ yang ia catat (`quoted_by_id`)."""
    if isinstance(asli, list):
        return [kembalikan_isian_sendiri(a, o, uid) for a, o in zip(asli, out)]
    if not isinstance(asli, dict):
        return out
    out = {k: kembalikan_isian_sendiri(v, out[k], uid) for k, v in asli.items()}
    if asli.get("created_by_id") == uid and "total_est_amount" in asli:
        baris = [(a, o) for a, o in zip(asli.get("items") or [], out.get("items") or [])]
        sendiri = [(a, o) for a, o in baris if a.get("est_price_source") == "input"]
        for a, o in sendiri:
            o.update({k: a[k] for k in ("est_price", "subtotal") if k in a})
        if len(sendiri) == len(baris):
            out["total_est_amount"] = asli["total_est_amount"]
    milik = {s.get("supplier_id") for s in asli.get("suppliers") or [] if isinstance(s, dict) and s.get("quoted_by_id") == uid}
    for a, o in zip(asli.get("suppliers") or [], out.get("suppliers") or []) if milik else ():
        if a.get("supplier_id") in milik:
            o.update({k: a[k] for k in ("lines", "total") if k in a})
    for sid in milik & set(asli.get("price_map") or {}):
        out["price_map"][sid] = asli["price_map"][sid]
    for a, o in ([*zip(asli.get("recommended_line_awards") or [], out.get("recommended_line_awards") or []),
                  *((v, out["lowest_per_line"][k]) for k, v in (asli.get("lowest_per_line") or {}).items())] if milik else ()):
        if a.get("supplier_id") in milik:
            o["price"] = a.get("price")
    return out


# ─── Meja (12-NM-01, NM-04; M36 b) ─────────────────────────────────────────────────────────────────────────────────
_TIDAK_TERDAFTAR = ("tidak_terdaftar",)
_ATURAN_BARIS = {"kunci": reg.KUNCI_PENJUALAN, "pola": True, "teks": True}
#: Kunci baris meja yang bukan nilai (jangan disamarkan walau namanya cocok pola).
_BARIS_TETAP = frozenset({"ref_type", "ref_id", "number", "title", "badge", "action", "action_kind", "entity_id",
                          "age_kind", "age_days", "at", "subtitle", "value", "izin", "boleh", "unit", "order_id"})


def _kelompok_antrean(meja: str, qid: str) -> Optional[Tuple[str, ...]]:
    key = (meja, qid)
    if key not in reg.ANTREAN:
        return _TIDAK_TERDAFTAR   # gagal-tertutup: antrean bernilai yang belum didaftarkan disamarkan (uji T4 menjaga)
    return reg.ANTREAN[key]


def _kena_baris(kel: Optional[Tuple[str, ...]], hidden: FrozenSet[str]) -> bool:
    if not kel or not hidden:
        return False
    return kel == _TIDAK_TERDAFTAR or bool(kena(kel, hidden))


def _samarkan_baris(row: Dict[str, Any], jumlah: bool = False) -> Dict[str, Any]:
    """`jumlah=True` — antrean jumlah/qty: `value` baris = jumlah (bukan uang), tidak disamarkan."""
    out = {k: (v if k in _BARIS_TETAP else _walk({k: v}, _ATURAN_BARIS, False)[k]) for k, v in row.items()}
    if out.get("value") is not None and not jumlah:
        out["value"] = reg.MASK
    for k in ("title", "subtitle"):
        out[k] = samarkan_teks(out.get(k))
    out[reg.FLAG] = True
    return out


def _samarkan_teks_antrean(q: Dict[str, Any], peta: Dict[str, Tuple[str, ...]], hidden: FrozenSet[str],
                           hit_all: set) -> Dict[str, Any]:
    """I-1 — antrean jumlah/qty: ANGKA tidak disentuh (nilai = item), teks baris (judul/subjudul) yang memuat Rupiah
    disamarkan menurut kelompok `ref_type` barisnya (`nominal_registry.ANTREAN_TEKS_PER_REF`; tak dikenal = tertutup)."""
    rows = []
    for r in q.get("rows") or []:
        if not isinstance(r, dict):
            rows.append(r)
            continue
        rk = peta.get(str(r.get("ref_type") or ""), _TIDAK_TERDAFTAR)
        if not _kena_baris(rk, hidden):
            rows.append(r)
            continue
        nr_ = {**r, "title": samarkan_teks(r.get("title")), "subtitle": samarkan_teks(r.get("subtitle"))}
        if nr_["title"] != r.get("title") or nr_["subtitle"] != r.get("subtitle"):
            nr_[reg.FLAG] = True
            # putaran susulan (minor) — header hanya mengaku kelompok yang BENAR-BENAR menyamarkan teks
            hit_all |= set(hidden) if rk == _TIDAK_TERDAFTAR else set(kena(rk, hidden))
        rows.append(nr_)
    return {**q, "rows": rows}


def samarkan_antrean(body: Any, meja: str, hidden: FrozenSet[str]) -> Any:
    """Antrean meja: baris berkelompok tersembunyi → nilai "••••", subjudul tanpa angka (pencarian layar hanya membaca
    teks yang terlihat, NM-04); total antrean dikirim hanya bila SEMUA baris terlihat (selain itu "••••") dan antrean
    diberi `value_masked` supaya layar mematikan urut "Nilai terbesar" (07 §3.2-4). Antrean jumlah/qty: angkanya tidak
    disentuh, teks barisnya disamarkan per `ref_type` bila terdaftar di `ANTREAN_TEKS_PER_REF` (I-1).
    Ringkasan meja (`totals`) disamarkan per kunci terdaftar (`nominal_registry.RINGKASAN_MEJA`)."""
    if not hidden or not isinstance(body, dict):
        return body
    out = dict(body)
    hit_all: set = set()
    queues = []
    for q in body.get("queues") or []:
        if not isinstance(q, dict):
            queues.append(q)
            continue
        qid = str(q.get("id") or "")
        kel = _kelompok_antrean(meja, qid)
        per_ref = reg.ANTREAN_PER_REF.get((meja, qid))
        teks = reg.ANTREAN_TEKS_PER_REF.get((meja, qid))
        if teks:
            queues.append(_samarkan_teks_antrean(q, teks, hidden, hit_all))
            continue
        if kel is None:
            queues.append(q)
            continue
        if q.get("value_kind") in ("count", "qty"):
            # putaran susulan — antrean JUMLAH bernilai baris (Meja Sample: total & bayar sample per baris): baris
            # disamarkan, nilai antrean & baris (= jumlah) tetap angka, tanpa `value_masked`.
            if _kena_baris(kel, hidden):
                queues.append({**q, "rows": [_samarkan_baris(r, jumlah=True) if isinstance(r, dict) else r
                                             for r in q.get("rows") or []]})
                hit_all |= set(hidden) if kel == _TIDAK_TERDAFTAR else set(kena(kel, hidden))
            else:
                queues.append(q)
            continue
        rows, hit_q = [], set()
        for r in q.get("rows") or []:
            rk = per_ref.get(str((r or {}).get("ref_type") or ""), kel) if per_ref else kel
            if isinstance(r, dict) and _kena_baris(rk, hidden):
                rows.append(_samarkan_baris(r))
                hit_q |= set(hidden) if rk == _TIDAK_TERDAFTAR else set(kena(rk, hidden))
            else:
                rows.append(r)
        if not per_ref and _kena_baris(kel, hidden):
            hit_q |= set(hidden) if kel == _TIDAK_TERDAFTAR else set(kena(kel, hidden))
        nq = {**q, "rows": rows}
        if hit_q:
            if nq.get("total_value") is not None:
                nq["total_value"] = reg.MASK
            nq["value_masked"] = True
            hit_all |= hit_q
        queues.append(nq)
    if "queues" in body:
        out["queues"] = queues
    ringkas = reg.RINGKASAN_MEJA.get(meja) or {}
    if ringkas and isinstance(body.get("totals"), dict):
        tot = dict(body["totals"])
        for k, kel in ringkas.items():
            h = kena(kel, hidden)
            if k in tot and tot[k] is not None and h:
                tot[k] = reg.MASK
                hit_all |= set(h)
        out["totals"] = tot
    if hit_all:
        out[reg.FLAG] = sorted(hit_all)
    return out


# ─── Cetak & WA (07 §3.2-6; M37 a) ─────────────────────────────────────────────────────────────────────────────────
#: Kunci konteks cetak yang berisi nominal (resolver sudah memformatnya menjadi teks "Rp …").
_CETAK_KUNCI = frozenset({"price", "total", "amount", "subtotal", "nilai", "harga", "jumlah_rp", "value_rp", "dpp",
                          "ppn", "grand_total", "paid", "outstanding", "sisa"})


def kelompok_cetak(doc_type: str) -> Tuple[str, ...]:
    """Kelompok nominal jenis cetak (kosong = tanpa nominal atau ditunda). Jenis tak terdaftar = gagal-tertutup."""
    if doc_type in reg.CETAK_TUNDA:
        return ()
    if doc_type not in reg.CETAK:
        return _TIDAK_TERDAFTAR
    return tuple(reg.CETAK[doc_type] or ())


def perlu_samar_cetak(doc_type: str, hidden: FrozenSet[str]) -> FrozenSet[str]:
    kel = kelompok_cetak(doc_type)
    if kel == _TIDAK_TERDAFTAR:
        return frozenset(hidden or ())
    return kena(kel, hidden)


async def samar_cetak_untuk(user: Optional[Dict[str, Any]], doc_type: str, sumber: Optional[Dict[str, Any]] = None) -> FrozenSet[str]:
    """Kelompok yang disamarkan pada cetakan `doc_type` untuk pengguna ini (cetak PDF & kirim WA). G3-A — jenis yang
    penyamarannya masih ditunda (`CETAK_TUNDA`) tetap disamarkan bagi yang bekerja per gudang: baginya sudah diputus.
    G2-D — kontrabon (`sumber` = dokumennya) mengikuti aturan nominal layarnya: izin lihat jenis hutangnya (PK-17)."""
    hidden = await tersembunyi_untuk(user)
    if user and doc_type == "contra_bon":
        from services.contra_bon_service import boleh_nominal
        if not await boleh_nominal(user, sumber):
            return frozenset(reg.CETAK["contra_bon"] or ())
    if user and doc_type in reg.CETAK_TUNDA:
        from services.lingkup_gudang import bekerja_per_gudang
        if bekerja_per_gudang(user):
            return kena(reg.CETAK.get(doc_type), hidden)
    return perlu_samar_cetak(doc_type, hidden)


async def tertutup_per_dokumen(user: Dict[str, Any], doc_type: str) -> bool:
    """Ada dokumen jenis ini yang nilainya tertutup bagi pengguna menurut aturan layarnya (kontrabon: per jenis hutang)? Dipakai unduhan sebelum
    menyaring, mengurutkan, atau menjumlah menurut nilainya; baris mana yang tertutup diputuskan `daftar_tertutup`."""
    if doc_type != "contra_bon":
        raise ValueError(f"Jenis dokumen {doc_type} tidak punya aturan nominal per dokumen.")
    from services.vendor_kind import LEDGER, jenis_terlihat
    return set(await jenis_terlihat(user)) != set(LEDGER)


async def daftar_tertutup(user: Dict[str, Any], doc_type: str, rows: List[Dict[str, Any]]) -> FrozenSet[str]:
    """G2-D — id baris Pusat Dokumen yang nilainya tertutup menurut aturan cetakannya sendiri (`samar_cetak_untuk`):
    kontrabon per jenis hutang, dan jenis yang penyamarannya tertunda bagi peran gudang. Jenis lain disamarkan menurut
    jalurnya (`cetak_daftar`)."""
    if doc_type == "contra_bon":
        from services.contra_bon_service import boleh_nominal
        from services.vendor_kind import jenis_terlihat
        terlihat = await jenis_terlihat(user)
        return frozenset([str(r.get("id")) for r in rows if not await boleh_nominal(user, r, terlihat=terlihat)])
    if doc_type in reg.CETAK_TUNDA and await samar_cetak_untuk(user, doc_type):
        return frozenset(str(r.get("id")) for r in rows)
    return frozenset()


def samarkan_cetak(doc: Dict[str, Any], doc_type: str, hidden: FrozenSet[str], *, pasti: bool = False) -> Dict[str, Any]:
    """Konteks dokumen cetak (sesudah resolver & naskah): kolom nominal baris → "Rp ••••", baris total → "Rp ••••",
    terbilang → "—", teks "Rp …" di mana pun → "Rp ••••". Kolom & baris tetap ada (permintaan pemilik).
    `pasti` = `hidden` sudah dinilai untuk jenis ini (`samar_cetak_untuk`)."""
    hit = frozenset(hidden or ()) if pasti else perlu_samar_cetak(doc_type, hidden)
    if not hit or not isinstance(doc, dict):
        return doc

    def walk(o: Any, k: str = "") -> Any:
        if isinstance(o, dict):
            res = {}
            for kk, v in o.items():
                if kk == "terbilang" and v:
                    res[kk] = "—"
                elif kk == "_amount":
                    res[kk] = reg.MASK
                elif kk in _CETAK_KUNCI and (isinstance(v, str) or _angka(v)) and v not in ("", None):
                    res[kk] = reg.MASK_RP
                else:
                    res[kk] = walk(v, kk)
            return res
        if isinstance(o, list):
            if k == "totals":
                return [({**t, "value": reg.MASK_RP} if isinstance(t, dict) and t.get("value") not in (None, "")
                         else walk(t, k)) for t in o]
            return [walk(v, k) for v in o]
        if isinstance(o, str):
            return samarkan_teks(o)
        return o
    out = walk(doc)
    out[reg.FLAG] = sorted(hit)
    return out


def kelompok_jejak(doc_type: str, pdf_type: str = "") -> Tuple[str, ...]:
    """I-2 — kelompok nominal simpul Jejak Dokumen: `JEJAK` (jenis yang belum bisa dicetak) atau jenis cetak
    padanannya (`CETAK`); ditunda (M41 c) = kosong; tak terdaftar = gagal-tertutup."""
    if doc_type in reg.JEJAK_TUNDA:
        return ()
    if doc_type in reg.JEJAK:
        return tuple(reg.JEJAK[doc_type] or ())
    return kelompok_cetak(pdf_type) if pdf_type else _TIDAK_TERDAFTAR


def perlu_samar_jejak(doc_type: str, pdf_type: str, hidden: FrozenSet[str]) -> FrozenSet[str]:
    kel = kelompok_jejak(doc_type, pdf_type)
    if kel == _TIDAK_TERDAFTAR:
        return frozenset(hidden or ())
    return kena(kel, hidden)


def samarkan_html_kelompok(html: Any, kelompok: Tuple[str, ...], hidden: FrozenSet[str]) -> Tuple[Any, FrozenSet[str]]:
    """HTML cetakan mesin lain (rekening koran): "Rp …" → "Rp ••••" bila salah satu `kelompok` tersembunyi."""
    hit = kena(kelompok, hidden)
    if not hit or not isinstance(html, str):
        return html, frozenset()
    return samarkan_teks(html), hit


def jenis_cetak_lama(document_type: str) -> str:
    """Jenis cetak registri padanan `document_type` mesin lama (`nominal_registry.CETAK_LAMA`; lainnya = pesanan
    penjualan, gagal-tertutup)."""
    return reg.CETAK_LAMA.get(str(document_type or ""), reg.CETAK_LAMA_BAWAAN)


def samarkan_html(html: Any, doc_type: str, hidden: FrozenSet[str]) -> Tuple[Any, FrozenSet[str]]:
    """HTML jadi (mesin cetak lama, C-1): setiap "Rp …" → "Rp ••••" bila kelompok jenis cetak `doc_type` tersembunyi.
    Kolom, qty, dan baris tetap (M37 a). Mengembalikan (html, kelompok yang disamarkan)."""
    hit = perlu_samar_cetak(doc_type, hidden)
    if not hit or not isinstance(html, str):
        return html, frozenset()
    return samarkan_teks(html), hit


# ─── Tulis-balik (07 §3.2-11) ──────────────────────────────────────────────────────────────────────────────────────
_MASK_BYTES = (reg.MASK.encode("utf-8"), b"\\u2022\\u2022\\u2022\\u2022")


def mungkin_ada_penanda(raw: bytes) -> bool:
    """Saringan cepat badan permintaan mentah sebelum diurai."""
    return any(m in (raw or b"") for m in _MASK_BYTES)


def ada_penanda(body: Any) -> bool:
    """Badan permintaan memuat penanda tersamar SEBAGAI NILAI (bukan potongan teks)?"""
    if isinstance(body, dict):
        return any(ada_penanda(v) for v in body.values())
    if isinstance(body, list):
        return any(ada_penanda(v) for v in body)
    return isinstance(body, str) and body.strip() in (reg.MASK, reg.MASK_RP)


PESAN_PENANDA = ("Nilai yang tampil “Rp ••••” disembunyikan untuk peran Anda dan tidak bisa disimpan kembali. "
                 "Biarkan isiannya kosong atau minta pemegang izin harga mengisinya.")


# ─── Jalur API ─────────────────────────────────────────────────────────────────────────────────────────────────────
_JALUR = [(re.compile(rx), jenis) for rx, jenis in reg.JALUR]


def jalur_untuk(path: str) -> Optional[str]:
    """Jenis nominal jalur API ini (`meja:<meja>`, `cetak_daftar:<jenis cetak>`, `papan_setuju[:<antrean>]`, atau kunci
    `JENIS`), None = jalur tidak terdaftar."""
    for rx, jenis in _JALUR:
        m = rx.search(path or "")
        if m:
            doc = m.groupdict().get("doc")
            return f"{jenis}:{doc}" if doc else jenis
    return None


def _kelompok_papan(key: str) -> Tuple[str, ...]:
    if key in reg.PAPAN_SETUJU_TUNDA:
        return ()
    if key not in reg.PAPAN_SETUJU:
        return _TIDAK_TERDAFTAR
    return tuple(reg.PAPAN_SETUJU[key] or ())


def _kena_papan(key: str, hidden: FrozenSet[str]) -> FrozenSet[str]:
    kel = _kelompok_papan(key)
    return frozenset(hidden or ()) if kel == _TIDAK_TERDAFTAR else kena(kel, hidden)


def _samarkan_papan(body: Any, hidden: FrozenSet[str], hit: set, key: str = "") -> Any:
    """Ringkasan/papan Pusat Persetujuan: objek ber-`key` antrean yang kelompoknya tersembunyi disamarkan."""
    if isinstance(body, dict):
        k = body.get("key") if isinstance(body.get("key"), str) else key
        h = _kena_papan(k, hidden) if k else frozenset()
        if h:
            hit |= set(h)
            return _walk(body, _ATURAN_DAFTAR, False)
        return {kk: _samarkan_papan(v, hidden, hit, k) for kk, v in body.items()}
    if isinstance(body, list):
        return [_samarkan_papan(v, hidden, hit, key) for v in body]
    return body


_ATURAN_DAFTAR = {"kunci": reg.KUNCI_PENJUALAN, "pola": True, "teks": True}


_HITUNGAN = [(re.compile(rx), kunci) for rx, kunci in reg.HITUNGAN_JALUR]


def _pulihkan_hitungan(asli: Any, out: Any, path: str) -> Any:
    """Putaran terakhir — HITUNGAN terdaftar per jalur (`nominal_registry.HITUNGAN_JALUR`) dipulihkan dari respons asli
    bila bilangan bulat (bukan heuristik saudara)."""
    if not path or not isinstance(asli, dict) or not isinstance(out, dict):
        return out
    for rx, kunci in _HITUNGAN:
        if not rx.search(path):
            continue
        for jalur in kunci:
            a, o = asli, out
            bagian = jalur.split(".")
            for p in bagian[:-1]:
                a = a.get(p) if isinstance(a, dict) else None
                o = o.get(p) if isinstance(o, dict) else None
            v = a.get(bagian[-1]) if isinstance(a, dict) else None
            if isinstance(o, dict) and isinstance(v, int) and not isinstance(v, bool):
                o[bagian[-1]] = v
    return out


def samarkan_jalur(body: Any, jenis: str, hidden: FrozenSet[str], path: str = "") -> Any:
    """Satu pintu untuk middleware: antrean meja, daftar Pusat Dokumen per jenis cetak, atau jenis data biasa.
    `path` = jalur API (hitungan terdaftar per jalur dipulihkan, `_pulihkan_hitungan`)."""
    return _pulihkan_hitungan(body, _samarkan_jalur(body, jenis, hidden), path)


def _samarkan_jalur(body: Any, jenis: str, hidden: FrozenSet[str]) -> Any:
    if jenis.startswith("meja:"):
        return samarkan_antrean(body, jenis.split(":", 1)[1], hidden)
    if jenis.startswith("cetak_daftar:"):
        hit = kena_jalur(jenis, hidden)
        if not hit:
            return body
        out = _walk(body, _ATURAN_DAFTAR, False)
        if isinstance(out, dict):
            out[reg.FLAG] = sorted(hit)
        return out
    if jenis.startswith("papan_setuju"):
        hit: set = set()
        out = _samarkan_papan(body, hidden, hit, jenis.split(":", 1)[1] if ":" in jenis else "")
        if hit and isinstance(out, dict):
            out[reg.FLAG] = sorted(hit)
        return out
    return samarkan(body, jenis, hidden)


def kena_jalur(jenis: str, hidden: FrozenSet[str]) -> FrozenSet[str]:
    """Kelompok tersembunyi yang relevan untuk jenis jalur (meja: semua kelompok tersembunyi — per antrean)."""
    if jenis.startswith("meja:"):
        return frozenset(hidden or ())
    if jenis.startswith("cetak_daftar:"):
        doc = jenis.split(":", 1)[1]
        return kena(reg.CETAK_DAFTAR[doc], hidden) if doc in reg.CETAK_DAFTAR else perlu_samar_cetak(doc, hidden)
    if jenis.startswith("papan_setuju:"):
        return _kena_papan(jenis.split(":", 1)[1], hidden)
    if jenis == "papan_setuju":
        return frozenset(hidden or ())   # lintas antrean — per baris
    aturan = reg.JENIS.get(jenis) or {}
    return kena(aturan.get("kelompok"), hidden).union(*_kena_butir(aturan, hidden).values())


# ─── Tanya KN (M42 a) ──────────────────────────────────────────────────────────────────────────────────────────────
async def samarkan_daftar_ai(record_type: str, rows: Any, cols: Any, user: Optional[Dict[str, Any]]) -> Any:
    """Hasil alat daftar Tanya KN: kolom bersatuan Rupiah (`unit == "idr"`) disamarkan bila kelompok jenis daftar
    (`nominal_registry.AI_DAFTAR`, per baris untuk daftar campuran) tersembunyi — SEBELUM hasil masuk ke model."""
    kel = reg.AI_DAFTAR.get(record_type)
    hidden = await tersembunyi_untuk(user)
    if not kel or not kena(kel, hidden) or not isinstance(rows, list):
        return rows
    idr = {c.get("key") for c in cols or [] if isinstance(c, dict) and c.get("unit") == "idr"}
    per = reg.AI_DAFTAR_PER_BARIS.get(record_type)
    out = []
    for r in rows:
        rk = per.get(str((r or {}).get("type") or ""), kel) if per else kel
        if isinstance(r, dict) and kena(rk, hidden):
            r = {k: (reg.MASK if k in idr and v is not None else samarkan_teks(v)) for k, v in r.items()}
        out.append(r)
    return out


def _kolom_rupiah(o: Any) -> Any:
    """Tabel hasil alat: semua kolom bersatuan Rupiah ditutup, di baris, jumlah, dan pembandingnya."""
    if not isinstance(o, dict) or not isinstance(o.get("columns"), list):
        return o
    idr = {c.get("key") for c in o["columns"] if isinstance(c, dict) and c.get("unit") == "idr"}

    def tutup(x: Any) -> Any:
        if isinstance(x, list):
            return [tutup(v) for v in x]
        return {k: reg.MASK if k in idr and v is not None else tutup(v) for k, v in x.items()} if isinstance(x, dict) else x
    return {k: tutup(v) if k in ("rows", "totals", "compare") else v for k, v in o.items()} if idr else o


async def saring_alat(user: Optional[Dict[str, Any]]):
    """G2-D — penyaring jawaban alat Tanya KN untuk `user`, dipasang di satu pintu (`ai_tools.execute`) dan pada hasil yang
    disimpan. Nama pemasok mengikuti izinnya; bagi yang harga jual, beli, dan pokoknya tertutup semua, uang juga ditutup —
    sama dengan layar dokumennya."""
    from services import nama_pemasok
    rx = await nama_pemasok.pola_untuk(user)
    tutup = TERTUTUP_BAGI_GUDANG <= await tersembunyi_untuk(user)

    def saring(o: Any) -> Any:
        if tutup:
            o = samarkan_gudang(_kolom_rupiah(o), "/api/makloon")   # kunci terluas: dokumen makloon memuat tarif dan tagihan jasa
        return nama_pemasok.tanpa_pemasok(o, rx)
    return saring


async def samarkan_dokumen_ai(doc_type: str, doc: Any, user: Optional[Dict[str, Any]]) -> Any:
    """Dokumen Tanya KN (`get_document`) — jenis penjualan disamarkan dengan aturan dokumen penjualan."""
    jenis = reg.AI_DOKUMEN.get(doc_type)
    return samarkan(doc, jenis, await tersembunyi_untuk(user)) if jenis else doc


# ─── Wewenang yang butuh melihat (M39) ─────────────────────────────────────────────────────────────────────────────
async def wajib_lihat(user: Dict[str, Any], kelompok: str, aksi: str) -> None:
    """403 berkalimat manusia bila `user` tidak memegang izin lihat kelompok `kelompok` (M39 a/b)."""
    if kelompok in await tersembunyi_untuk(user):
        from dependencies import denied
        lbl = (reg.KELOMPOK.get(kelompok) or {}).get("label", kelompok)
        raise denied([(reg.SUMBER_DAYA, kelompok)], detail=(
            f"Anda belum punya akses untuk {aksi}, karena nominalnya disembunyikan untuk peran Anda. Minta Admin "
            f"menyalakan “{lbl}” di modul 'Visibilitas Nominal'."))


def peringatan_peran(perms: Mapping[str, Any], lingkup: str = "pt") -> Dict[str, Any]:
    """Untuk editor & ringkasan peran (M39 b; 12-SW-07/DP-07): kelompok yang tersamar bagi peran ini dan izin yang
    tidak berlaku karena izin lihat nominal syaratnya tidak dipasang."""
    from access_modules import ACTION_LABEL, RESOURCE_LABEL
    hidden = tersembunyi(perms or {})
    tersamar = [reg.KELOMPOK[k]["label"] for k in reg.AKTIF if k in hidden and reg.sumber_terpenuhi(perms or {}, k)]
    tidak_berlaku = []
    for (res, act), kel in reg.PRASYARAT.items():
        if act in ((perms or {}).get(res) or []) and kel in hidden:
            izin = ACTION_LABEL.get(f"{res}.{act}") or ACTION_LABEL.get(act) or act
            tidak_berlaku.append(f"“{izin}” di {RESOURCE_LABEL.get(res, res)} tidak berlaku tanpa "
                                 f"“{reg.KELOMPOK[kel]['label']}” (Visibilitas Nominal).")
    if lingkup == "gudang":   # G3-A — sifat peran menutup harga walau izinnya terpasang
        kena_ = [reg.KELOMPOK[k]["label"] for k in reg.AKTIF if k in TERTUTUP_BAGI_GUDANG and k not in hidden]
        tersamar += kena_
        tidak_berlaku += [f"“{lbl}” tidak berlaku karena lingkup kerja peran ini per gudang, semua PT." for lbl in kena_]
    return {"tersamar": tersamar, "tidak_berlaku": tidak_berlaku}
