"""Penyaji sample R&D — SATU pintu yang memisahkan isi untuk divisi dari yang boleh dibaca orang lain.

Sales dan gudang membuka sample karena perlu tahu jalannya: tahap, tanggal, hasil ronde. Yang bukan untuk mereka:
* **catatan dalam** (alasan bebas saat perkiraan mundur, pertimbangan memilih pemenang, alasan melewati batas atau uji wajib):
  dibaca pemegang izin menilai, memutus, atau mengelola sample;
* **harga pemenang dan biaya sample**: dibaca pemutus sample (`rnd.decide`) dan pemegang `od_pricing.view_cost`;
* **nama pemasok**: mengikuti `field_visibility.supplier`. Pesertanya tetap bisa dibedakan: tiap pemasok di satu sample diberi
  penanda netral menurut urutannya (kunci `mitra-a`, nama "Pemasok A"), sama di peserta, ronde, pemenang, dan kalimatnya.
  Isian yang sama tetap terkirim, jadi layar mencocokkannya seperti biasa. Kunci itu tidak memuat apa pun tentang id aslinya;
  `pemasok_asli` mengembalikannya di server bila dikirim balik.

`redaksi_respons` melewatkan SEMUA jawaban JSON (baca dan tulis) ke `saring_jawaban`: sample, spesifikasi, desain, dan kabar
sample dikenali dari bentuknya di kedalaman mana pun, jadi rute baru tidak perlu memanggil apa-apa. Dokumen tersimpan tidak
pernah diubah, dan catatan lama (alasan bebas yang dulu menyatu di kalimat) ikut terpisah saat dibaca. Penjaganya:
`tests_mem/test_GB_G6-A_pintu_sample.py` (semua rute baca) dan `test_GB_G6-A_pintu_tulis.py` (jawaban rute tulis)."""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from services import field_visibility as fv

SEBUTAN_MITRA = "mitra"
#: Riwayat yang catatannya memang untuk semua pembaca; kejadian yang tidak disebut di sini tampil tanpa catatan.
RIWAYAT_UMUM = ("round_submitted", "round_assessed", "finished", "delivered", "cancelled", "decided", "chain_override", "perkiraan")
RIWAYAT_SPEK_UMUM = ("created", "updated", "submitted", "rejected")
#: Bagian sample → isian yang dibuang. "" = kepala sample; daftar (`rounds`, …) berlaku untuk tiap barisnya.
CATATAN_DALAM: Dict[str, Tuple[str, ...]] = {
    "": ("perkiraan_alasan",), "timeline": ("catatan_internal",), "rounds": ("over_limit_reason",), "material_issues": ("note",),
    "decision": ("note", "required_tests_override"), "pic_decision": ("reason", "scope")}
BIAYA: Dict[str, Tuple[str, ...]] = {
    "": ("cost_total",), "rounds": ("cost",), "material_issues": ("cost", "unit_cost"), "decision": ("price", "contract_pending", "contract_error")}
#: Catatan dalam yang dikenali dari kuncinya, di dokumen apa pun.
ALASAN_DALAM: Dict[str, Tuple[str, ...]] = {
    "required_tests_override": ("reason",), "release_tests_override": ("reason",), "pic_decision": ("reason", "scope")}
#: Uji ulang yang lahir dari keputusan PIC: alasan PIC-nya menyatu di belakang kalimat ini (`rnd_revalidation_service`).
ALASAN_PIC = "Uji ulang atas keputusan PIC"
#: Isian yang bukan kalimat tentang pemasok: tidak ikut diganti namanya.
BUKAN_KALIMAT = ("customer_name", "delivered_to_name", "created_by")
#: Potongan yang ada di setiap jawaban yang perlu disaring; tanpa satu pun, badan jawabannya tidak diurai untuk ini.
PENANDA = (b'"sample_types"', b'"sample_id"', b'"rounds"', b'"cost_total"', b'"proofing"', b'"required_tests_', b'"pic_decision"',
           b'"cycles"', b'"sku_hint"')


class Hak(NamedTuple):
    catatan: bool = False
    harga: bool = False
    pemasok: bool = False


async def hak_baca(aktor: Optional[Dict[str, Any]]) -> Hak:
    from dependencies import has_permission, permission_matrix
    if not aktor:
        return Hak()
    rnd = ((await permission_matrix()).get(aktor.get("role"), {}) or {}).get("rnd") or []
    pemutus = await has_permission(aktor, "rnd", "decide")
    return Hak(catatan=pemutus or any(a.split("_")[0] in ("assess", "decide", "manage") for a in rnd),
               harga=pemutus or await has_permission(aktor, "od_pricing", "view_cost"),
               pemasok="supplier" not in await fv.hidden_for_user(aktor))


_hak_token: Dict[str, Tuple[float, int, Hak]] = {}


async def hak_untuk_token(token: str) -> Hak:
    """Hak pembaca satu sesi, disimpan sebentar seperti `field_visibility.hidden_for_token`. Tanpa sesi = tanpa hak."""
    from db import db
    if not token:
        return Hak()
    kini, versi = time.time(), fv.versi()
    simpan = _hak_token.get(token)
    if simpan and simpan[0] > kini and simpan[1] == versi:
        return simpan[2]
    sesi = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    aktor = await db.users.find_one({"id": (sesi or {}).get("user_id")}, {"_id": 0, "password_hash": 0}) if sesi else None
    hak = await hak_baca(aktor)
    if len(_hak_token) > 5000:
        _hak_token.clear()
    _hak_token[token] = (kini + fv.TTL, versi, hak)
    return hak


# ─── Penanda netral ─────────────────────────────────────────────────────────
def _huruf(i: int) -> str:
    return (_huruf(i // 26 - 1) if i >= 26 else "") + chr(ord("a") + i % 26)


def _pihak(s: Dict[str, Any]) -> List[Tuple[str, str]]:
    """[(id, nama)] pemasok di satu sample, urut peserta lalu yang hanya tercatat di ronde/keputusan (data lama)."""
    baris = [*(s.get("participants") or []), *(s.get("rounds") or []), s.get("decision"), s.get("revalidation"),
             (s.get("pic_decision") or {}).get("scope"), s]
    out: Dict[str, Tuple[str, str]] = {}
    for b in baris:
        if isinstance(b, dict) and (b.get("supplier_id") or b.get("supplier_name")):
            sid, nama = str(b.get("supplier_id") or ""), str(b.get("supplier_name") or "").strip()
            kunci = sid or nama.casefold()
            out[kunci] = (sid, out.get(kunci, ("", ""))[1] or nama)
    return list(out.values())


def peserta_sample(s: Dict[str, Any]) -> List[Dict[str, str]]:
    """Peserta satu sample untuk baris yang menyebut sample itu di luar rinciannya (riwayat labdip)."""
    return [{"supplier_id": sid, "supplier_name": nama} for sid, nama in _pihak(s)]


def pemasok_asli(s: Dict[str, Any], pemasok_id: str) -> str:
    """Kebalikan penanda netral, hanya di server: layar yang nama pemasoknya disamarkan mengirim balik `mitra-b`."""
    if not fv.netral(pemasok_id):
        return pemasok_id
    return next((sid for i, (sid, _n) in enumerate(_pihak(s)) if fv.KUNCI_NETRAL + _huruf(i) == pemasok_id), pemasok_id)


def _pengganti(nama: Dict[str, str]) -> Callable[[str], str]:
    """Fungsi yang mengganti tiap nama (huruf besar-kecil dan batas katanya diperhatikan) dengan sebutannya."""
    nama = {n.casefold(): sebutan for n, sebutan in nama.items() if n}
    if not nama:
        return lambda t: t
    pola = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(nama, key=len, reverse=True))) + r")(?!\w)", re.IGNORECASE)
    return lambda t: pola.sub(lambda m: nama.get(m[0].casefold(), SEBUTAN_MITRA), t)


def _samarkan(o: Any, sebutan: Dict[str, Tuple[str, str]], ganti: Callable[[str], str], isian: str = "") -> Any:
    if isinstance(o, list):
        return [_samarkan(x, sebutan, ganti, isian) for x in o]
    if isinstance(o, str):
        return o if isian in BUKAN_KALIMAT else ganti(o)
    if not isinstance(o, dict):
        return o
    netral = sebutan.get(str(o.get("supplier_id") or "")) or sebutan.get(str(o.get("supplier_name") or "").strip().casefold())
    out = {k: _samarkan(v, sebutan, ganti, k) for k, v in o.items() if k not in fv.KEYS["supplier"]}
    return {**out, "supplier_id": netral[0], "supplier_name": netral[1]} if netral else out


def _tanpa_pemasok(s: Dict[str, Any]) -> Dict[str, Any]:
    """Satu sample tanpa identitas pemasok. Ringkasan yang tidak membawa pesertanya tidak diberi huruf: hurufnya belum tentu
    sama dengan yang terlihat saat sample itu dibuka."""
    pihak = _pihak(s)
    if "participants" not in s and not (s.get("revalidation") or {}).get("supplier_id"):
        return _samarkan(s, {}, _pengganti({x: SEBUTAN_MITRA for p in pihak for x in p}))
    sebutan: Dict[str, Tuple[str, str]] = {}
    for i, (sid, nama) in enumerate(pihak):
        netral = (fv.KUNCI_NETRAL + _huruf(i), f"Pemasok {_huruf(i).upper()}")
        sebutan.update({k: netral for k in (sid, nama.casefold()) if k})
    # Id ikut diganti: kunci uji ulang yang terbuka (`<barang>:<pemasok>:<jenis>`) memuatnya di tengah teks.
    return _samarkan(s, sebutan, _pengganti({x: sebutan[x if x == sid else x.casefold()][x != sid] for sid, nama in pihak
                                             for x in (sid, nama) if x}))


# ─── Isi tiap bentuk ────────────────────────────────────────────────────────
def _buang(s: Dict[str, Any], aturan: Dict[str, Tuple[str, ...]]) -> Dict[str, Any]:
    def bersih(o: Any, kunci: Tuple[str, ...]) -> Any:
        if isinstance(o, list):
            return [bersih(x, kunci) for x in o]
        return {k: v for k, v in o.items() if k not in kunci} if isinstance(o, dict) else o
    return {k: bersih(v, aturan[k]) if k in aturan else v for k, v in bersih(s, aturan.get("", ())).items()}


def _catatan_riwayat(e: Dict[str, Any]) -> str:
    from services import special_order_perkiraan as perkiraan
    if e.get("event") not in RIWAYAT_UMUM:
        return ""
    if e["event"] == "perkiraan" and "catatan_internal" not in e:   # tersimpan sebelum catatannya dipisah
        return perkiraan.catatan_umum("sample", e.get("note") or "")
    return e.get("note") or ""


def _alasan_uji_ulang(s: Dict[str, Any]) -> Dict[str, Any]:
    rv = s.get("revalidation")
    if not isinstance(rv, dict) or not str(rv.get("reason") or "").startswith(ALASAN_PIC):
        return s
    return {**s, "revalidation": {**rv, "reason": ALASAN_PIC}}


def saring(s: Dict[str, Any], hak: Hak) -> Dict[str, Any]:
    """Satu sample, utuh atau ringkas, menurut hak pembacanya."""
    s = {k: v for k, v in s.items() if k != "saga_lock"}   # kunci proses memuat isian putusannya
    if not hak.catatan:
        if isinstance(s.get("timeline"), list):
            s = {**s, "timeline": [{**e, "note": _catatan_riwayat(e)} for e in s["timeline"]]}
        s = _alasan_uji_ulang(_buang(s, CATATAN_DALAM))
    if not hak.harga:
        s = _buang(s, BIAYA)
        if isinstance(s.get("master_data"), dict):
            s["master_data"] = _buang(s["master_data"], {"contract": ("price",)})
    return s if hak.pemasok else _tanpa_pemasok(s)


def saring_spesifikasi(s: Dict[str, Any], hak: Hak) -> Dict[str, Any]:
    """Pengaju tetap membaca alasan penolakannya; catatan persetujuan dan rilis milik divisi."""
    if hak.catatan or not isinstance(s.get("timeline"), list):
        return s
    return {**s, "timeline": [e if e.get("event") in RIWAYAT_SPEK_UMUM else {**e, "note": ""} for e in s["timeline"]]}


def saring_kabar(e: Dict[str, Any], hak: Hak) -> Dict[str, Any]:
    """Satu baris tentang sample di luar sample-nya: kejadian di riwayat desain, ronde di riwayat labdip."""
    if not hak.catatan:
        e = _buang(e, {"": ("over_limit_reason",)})
    if not hak.harga:
        e = _buang(e, {"": ("price", "cost", "unit_cost")})
    return e if hak.pemasok else _tanpa_pemasok(e)


def _sample(o: Dict[str, Any]) -> bool:
    jenis = o.get("sample_types")
    if isinstance(jenis, list):   # daftar pilihan jenis di form berisi dict, bukan kode
        return all(isinstance(x, str) for x in jenis)
    return "sample_type" in o and "rounds" in o   # data lama: satu jenis per sample


def _kabar(o: Dict[str, Any]) -> bool:
    # Versi warna per pemasok juga menyebut asal sample-nya; identitasnya disaring `field_visibility`.
    return "sample_id" in o and ("supplier_name" in o or "round_no" in o) and "supplier_color_name" not in o


def saring_jawaban(o: Any, hak: Hak) -> Any:
    """Seluruh isi satu jawaban: tiap bentuk yang dikenal disaring di mana pun letaknya."""
    if isinstance(o, list):
        return [saring_jawaban(x, hak) for x in o]
    if not isinstance(o, dict):
        return o
    if _sample(o):
        o = saring(o, hak)
    elif "sku_hint" in o or "required_tests_check" in o:
        o = saring_spesifikasi(o, hak)
    elif _kabar(o):
        o = saring_kabar(o, hak)
    elif "awaiting_delivery" in o and not hak.harga:   # hitungan daftar sample
        o = _buang(o, {"": ("cost_total",)})
    if isinstance(o.get("issue"), dict) and "sample" in o:   # bahan yang baru diambil untuk sample
        o = {**o, "issue": saring({"material_issues": [o["issue"]]}, hak)["material_issues"][0]}
    if not hak.pemasok and isinstance(o.get("proofing"), dict) and "samples" in o["proofing"]:   # ringkasan sample di kartu desain
        o = {**o, "proofing": {**o["proofing"], "samples": [{**s, "winner": ""} for s in o["proofing"]["samples"] or []]}}
    if not hak.catatan:
        o = _buang(o, {k: v for k, v in ALASAN_DALAM.items() if k in o})
    if not hak.pemasok and isinstance(o.get("suppliers"), list) and any("cycles" in g for g in o["suppliers"] if isinstance(g, dict)):
        o = {**o, "suppliers": [{**g, **fv.sebutan_netral(i)} for i, g in enumerate(o["suppliers"], 1)]}   # kelayakan per pemasok
    return {k: saring_jawaban(v, hak) for k, v in o.items()}


def mungkin_ada(badan: bytes) -> bool:
    return any(p in badan for p in PENANDA)
