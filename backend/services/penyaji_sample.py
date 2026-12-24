"""Penyaji sample R&D — SATU pintu yang memisahkan isi untuk divisi dari yang boleh dibaca orang lain.

Sales dan gudang membuka sample karena perlu tahu jalannya: tahap, tanggal, hasil ronde. Yang bukan untuk mereka:
* **catatan dalam** (alasan bebas saat perkiraan mundur, pertimbangan memilih pemenang, alasan melewati batas): dibaca
  pemegang izin menilai, memutus, atau mengelola sample;
* **harga pemenang dan biaya sample**: dibaca pemutus sample (`rnd.decide`) dan pemegang `od_pricing.view_cost`;
* **nama pemasok** di dalam kalimat: mengikuti `field_visibility.supplier`. Isian berkunci pemasok sudah disaring
  `field_visibility`; kalimat riwayat tidak, jadi namanya diganti "mitra" di sini.

Semua rute yang mengembalikan sample, utuh maupun ringkas, melewatkannya ke `sajikan`. Dokumen tersimpan tidak pernah diubah,
dan catatan lama (alasan bebas yang dulu menyatu di kalimat riwayat) ikut terpisah saat dibaca. Penjaganya:
`tests_mem/test_GB_G6-A_pintu_sample.py` menyapu semua rute baca."""
from __future__ import annotations

import re
from typing import Any, Dict, NamedTuple, Optional, Tuple

SEBUTAN_MITRA = "mitra"
#: Riwayat yang catatannya memang untuk semua pembaca; kejadian yang tidak disebut di sini tampil tanpa catatan.
RIWAYAT_UMUM = ("round_submitted", "round_assessed", "finished", "delivered", "cancelled", "decided", "chain_override", "perkiraan")
#: Bagian sample → isian yang dibuang. "" = kepala sample; daftar (`rounds`, …) berlaku untuk tiap barisnya.
CATATAN_DALAM: Dict[str, Tuple[str, ...]] = {
    "": ("perkiraan_alasan",), "timeline": ("catatan_internal",), "rounds": ("over_limit_reason",),
    "decision": ("note", "required_tests_override"), "pic_decision": ("reason", "scope")}
BIAYA: Dict[str, Tuple[str, ...]] = {
    "": ("cost_total",), "rounds": ("cost",), "material_issues": ("cost", "unit_cost"), "decision": ("price",)}
#: Kalimat yang bisa menyebut nama pemasok.
KALIMAT: Dict[str, Tuple[str, ...]] = {"timeline": ("label", "note"), "rounds": ("note", "assess_note", "qc")}


class Hak(NamedTuple):
    catatan: bool = False
    harga: bool = False
    pemasok: bool = False


async def hak_baca(aktor: Optional[Dict[str, Any]]) -> Hak:
    from dependencies import has_permission, permission_matrix
    from services import field_visibility as fv
    if not aktor:
        return Hak()
    rnd = ((await permission_matrix()).get(aktor.get("role"), {}) or {}).get("rnd") or []
    pemutus = await has_permission(aktor, "rnd", "decide")
    return Hak(catatan=pemutus or any(a.split("_")[0] in ("assess", "decide", "manage") for a in rnd),
               harga=pemutus or await has_permission(aktor, "od_pricing", "view_cost"),
               pemasok="supplier" not in await fv.hidden_for_user(aktor))


def _buang(s: Dict[str, Any], aturan: Dict[str, Tuple[str, ...]]) -> Dict[str, Any]:
    def bersih(o: Any, kunci: Tuple[str, ...]) -> Any:
        if isinstance(o, list):
            return [bersih(x, kunci) for x in o]
        return {k: v for k, v in o.items() if k not in kunci} if isinstance(o, dict) else o
    return {k: bersih(v, aturan[k]) if k in aturan else v for k, v in bersih(s, aturan[""]).items()}


def _catatan_riwayat(e: Dict[str, Any]) -> str:
    from services import special_order_perkiraan as perkiraan
    if e.get("event") not in RIWAYAT_UMUM:
        return ""
    if e["event"] == "perkiraan" and "catatan_internal" not in e:   # tersimpan sebelum catatannya dipisah
        return perkiraan.catatan_umum("sample", e.get("note") or "")
    return e.get("note") or ""


def _tanpa_identitas(o: Any) -> Any:
    from services.field_visibility import KEYS
    if isinstance(o, dict):
        return {k: _tanpa_identitas(v) for k, v in o.items() if k not in KEYS["supplier"]}
    return [_tanpa_identitas(x) for x in o] if isinstance(o, list) else o


def _tanpa_nama(s: Dict[str, Any]) -> Dict[str, Any]:
    """Tanpa identitas pemasok: isiannya dibuang, namanya di dalam kalimat diganti sebutan umum."""
    baris = [*(s.get("participants") or []), *(s.get("rounds") or []), s.get("decision") or {}, s.get("revalidation") or {}]
    nama = sorted({str(b.get("supplier_name") or "").strip() for b in baris} - {""}, key=len, reverse=True)
    if not nama:
        return _tanpa_identitas(s)
    pola = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, nama)) + r")(?!\w)", re.IGNORECASE)

    def ganti(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: ganti(v) for k, v in o.items()}
        return pola.sub(SEBUTAN_MITRA, o) if isinstance(o, str) else o
    kalimat = {bagian: [{k: ganti(v) if k in isian else v for k, v in b.items()} for b in s[bagian]]
               for bagian, isian in KALIMAT.items() if isinstance(s.get(bagian), list)}
    return _tanpa_identitas({**s, **kalimat})


def saring(s: Dict[str, Any], hak: Hak) -> Dict[str, Any]:
    """Satu sample, utuh atau ringkas, menurut hak pembacanya."""
    if not hak.catatan:
        if isinstance(s.get("timeline"), list):
            s = {**s, "timeline": [{**e, "note": _catatan_riwayat(e)} for e in s["timeline"]]}
        s = _buang(s, CATATAN_DALAM)
    if not hak.harga:
        s = _buang(s, BIAYA)
        if isinstance(s.get("master_data"), dict):
            s["master_data"] = _buang(s["master_data"], {"": (), "contract": ("price",)})
    return s if hak.pemasok else _tanpa_nama(s)


def saring_desain(d: Dict[str, Any], hak: Hak) -> Dict[str, Any]:
    """Desain yang memuat kabar sample-nya: riwayat (`timeline`, kejadian ber-`sample_id`) dan ringkasan `proofing`."""
    def kejadian(e: Dict[str, Any]) -> Dict[str, Any]:
        if not e.get("sample_id"):
            return e
        nama = "" if hak.pemasok else (e.get("supplier_name") or "")
        return {**{k: v for k, v in e.items() if (k != "price" or hak.harga) and (k != "supplier_name" or hak.pemasok)},
                "note": (e.get("note") or "").replace(nama, SEBUTAN_MITRA) if nama else e.get("note")}
    d = {**d, "timeline": [kejadian(e) for e in d["timeline"]]} if isinstance(d.get("timeline"), list) else d
    if hak.pemasok or not isinstance(d.get("proofing"), dict):
        return d
    return {**d, "proofing": {**d["proofing"], "samples": [{**s, "winner": ""} for s in d["proofing"].get("samples") or []]}}


async def sajikan_desain(aktor: Optional[Dict[str, Any]], data: Any) -> Any:
    hak = await hak_baca(aktor)
    if all(hak) or not data:
        return data
    return [saring_desain(d, hak) for d in data] if isinstance(data, list) else saring_desain(data, hak)


async def sajikan(aktor: Optional[Dict[str, Any]], data: Any) -> Any:
    """Sample, daftar sample, atau None untuk `aktor`."""
    hak = await hak_baca(aktor)
    if all(hak) or not data:
        return data
    return [saring(s, hak) for s in data] if isinstance(data, list) else saring(data, hak)
