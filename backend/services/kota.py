"""G1-D (gelombang besar) — SATU penyeragam kota untuk alokasi, stok, dan pelanggan.

Kenapa ada: nama kota ditulis berbeda-beda ("Bandung", "Kota Bandung", "Kab. Bandung"), lalu tiap tempat membandingkannya
sendiri. Akibatnya pelanggan "Kota Bandung" tidak dikenal daftar urutan kota dan gudang Jakarta didahulukan.

Aturan `kunci_kota(nama, kode)`:
  * kode wilayah (mis. "32.73" / "3273") yang dikenal menang atas nama;
  * "Kota", "Kab.", "Kabupaten", "Kota Administrasi", "Kodya" di depan atau di belakang, nama provinsi di belakang
    ("Bandung, Jawa Barat"), huruf besar, tanda baca, dan spasi diabaikan — Kota Bandung dan Kabupaten Bandung satu wilayah
    kerja (keputusan pemilik: Soreang terhitung Bandung);
  * semua wilayah DKI = "jakarta"; nama sehari-hari disamakan (Jakbar → jakarta, Solo → surakarta, DIY → yogyakarta);
  * nama kembar di dua provinsi tetap dua kota: Kota Banjar (Jawa Barat) = "banjar", Kabupaten Banjar (Kalimantan
    Selatan) = "banjar kalsel". Hanya itu yang kembar di daftar wilayah (dijaga uji).

Tingkat lokasi (keputusan pemilik Sales 8): KOTA → lokasi (`warehouse_sites`) → gudang. Kota sebuah lokasi/gudang selalu
diturunkan di sini saat dibaca, tidak disimpan — data lama yang hanya menyimpan `site_id` tetap terbaca.

Urutan kota cadangan = pengaturan `allocation.city_fallback_order` (dulu konstanta `WAREHOUSE_PRIORITY`).
"""
import re
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import baca_sekali

KUNCI_CADANGAN = "allocation.city_fallback_order"
_AWALAN = re.compile(r"^(kota administrasi|kabupaten administrasi|kota adm|kab adm|kabupaten|kotamadya|kodya|kota|kab|"
                     r"administrasi)\s+")
_AKHIRAN = re.compile(r"\s+(kabupaten|kotamadya|kodya|kota|kab)$")
_ALIAS = {"solo": "surakarta", "jogja": "yogyakarta", "yogya": "yogyakarta", "jogjakarta": "yogyakarta",
          "diy": "yogyakarta", "di yogyakarta": "yogyakarta", "d i yogyakarta": "yogyakarta",
          "daerah istimewa yogyakarta": "yogyakarta", "dki": "jakarta", "dki jakarta": "jakarta",
          "jakarta raya": "jakarta", "daerah khusus ibukota jakarta": "jakarta", "daerah khusus jakarta": "jakarta",
          "jakarta pusat": "jakarta", "jakarta barat": "jakarta", "jakarta timur": "jakarta", "jakarta utara": "jakarta",
          "jakarta selatan": "jakarta", "jakpus": "jakarta", "jakbar": "jakarta", "jaktim": "jakarta", "jakut": "jakarta",
          "jaksel": "jakarta", "kepulauan seribu": "jakarta", "bdg": "bandung", "sby": "surabaya"}
#: Singkatan provinsi yang lazim ditulis di belakang nama kota → nama provinsi di daftar wilayah.
_PROVINSI = {"jabar": "jawa barat", "jateng": "jawa tengah", "jatim": "jawa timur", "sumut": "sumatera utara",
             "sumbar": "sumatera barat", "sumsel": "sumatera selatan", "kepri": "kepulauan riau",
             "babel": "kepulauan bangka belitung", "bangka belitung": "kepulauan bangka belitung",
             "kalbar": "kalimantan barat", "kalteng": "kalimantan tengah", "kalsel": "kalimantan selatan",
             "kaltim": "kalimantan timur", "kaltara": "kalimantan utara", "sulut": "sulawesi utara",
             "sulteng": "sulawesi tengah", "sulsel": "sulawesi selatan", "sultra": "sulawesi tenggara",
             "sulbar": "sulawesi barat", "ntb": "nusa tenggara barat", "ntt": "nusa tenggara timur",
             **{x: "daerah khusus ibukota jakarta" for x in ("dki", "dki jakarta", "daerah khusus jakarta")},
             **{x: "daerah istimewa yogyakarta" for x in ("diy", "di yogyakarta", "d i yogyakarta", "yogyakarta")}}
#: Nama yang dipakai dua wilayah di provinsi berbeda: {nama: (jenis, provinsi, kunci)} wilayah KEDUA-nya.
_KEMBAR = {"banjar": ("kab", "kalimantan selatan", "banjar kalsel")}
#: Baris pengaturan "kota lain" (berlaku untuk kota yang tidak punya baris sendiri).
_KOTA_LAIN = {"", "lain", "lainnya", "semua kota lain"}


@lru_cache(maxsize=1)
def _wilayah() -> Tuple[frozenset, Dict[str, str]]:
    """(nama wilayah tanpa "Kota"/"Kabupaten", {tulisan provinsi: nama provinsi} terpanjang dulu)."""
    from services import wilayah_service as ws
    data = ws._db()
    prov = {**{ws._key(p["name"]): ws._key(p["name"]) for p in data["prov"].values()}, **_PROVINSI}
    return (frozenset(_AWALAN.sub("", ws._key(r["name"])) for r in data["reg"].values()),
            dict(sorted(prov.items(), key=lambda x: -len(x[0]))))


@lru_cache(maxsize=4096)
def _kunci(nama: str, kode: str) -> str:
    from services import wilayah_service as ws
    dikenal, prov = _wilayah()
    angka, provinsi, jenis = re.sub(r"\D", "", kode), "", ""
    if len(angka) >= 4:
        r = ws._db()["reg"].get(f"{angka[:2]}.{angka[2:4]}")
        if r:
            nama, provinsi = r["name"], ws._key(ws._db()["prov"][r["province_code"]]["name"])
    k = ws._key(nama)
    while k not in dikenal and k not in _ALIAS:   # nama yang sudah dikenal utuh tidak dipotong lagi ("Lima Puluh Kota")
        depan, belakang = _AWALAN.match(k), _AKHIRAN.search(k)
        ujung = next((p for p in prov if k.endswith(" " + p)), "")
        if depan:
            jenis, k = jenis or depan.group(1), k[depan.end():]
        elif ujung:
            provinsi, k = provinsi or prov[ujung], k[:-len(ujung)].strip()
        elif belakang:
            jenis, k = jenis or belakang.group(1), k[:belakang.start()]
        else:
            break
    k = _ALIAS.get(k, k)
    if k in _KEMBAR:
        jenis_lain, provinsi_lain, kunci_lain = _KEMBAR[k]
        if provinsi == provinsi_lain or (not provinsi and jenis.startswith(jenis_lain)):
            return kunci_lain
    return k


def kunci_kota(nama: Any, kode: Any = "") -> str:
    """Kunci pembanding satu kota ("Kab. Bandung" → "bandung"); "" bila tidak diisi."""
    return _kunci(str(nama or ""), str(kode or ""))


def nama_kota(nama: Any, kode: Any = "") -> str:
    """Nama kota yang tampil di layar ("Kota Administrasi Jakarta Barat" → "Jakarta")."""
    return kunci_kota(nama, kode).title()


def sama_kota(a: Any, b: Any) -> bool:
    ka = kunci_kota(a)
    return bool(ka) and ka == kunci_kota(b)


def kota_lokasi(site: Optional[Dict[str, Any]]) -> str:
    """Kunci kota satu lokasi: kota/kode wilayahnya; belum diisi → nama lokasinya sendiri."""
    s = site or {}
    return kunci_kota(s.get("city"), s.get("city_code")) or kunci_kota(s.get("name"))


def kota_gudang(w: Optional[Dict[str, Any]], sites: Optional[Dict[str, Dict[str, Any]]] = None) -> str:
    """Kunci kota satu gudang: kota LOKASI-nya dulu (tingkat pemilik), baru kota gudang itu sendiri."""
    w = w or {}
    if w.get("_kota"):
        return w["_kota"]
    s = (sites or {}).get(w.get("site_id") or "")
    return (kota_lokasi(s) if s else "") or kunci_kota(w.get("city"), w.get("city_code"))


# ── kota yang bisa dipilih ───────────────────────────────────────────────────
async def daftar_kota() -> Dict[str, Dict[str, Any]]:
    """{kunci: {key, name, sites: [{id, name}]}} dari lokasi terdaftar (bukan data uji)."""
    out: Dict[str, Dict[str, Any]] = {}
    async for s in db.warehouse_sites.find({"is_test": {"$ne": True}, "active": {"$ne": False}},
                                           {"_id": 0, "id": 1, "name": 1, "city": 1, "city_code": 1}).sort("name", 1):
        k = kota_lokasi(s)
        if k:
            out.setdefault(k, {"key": k, "name": k.title(), "sites": []})["sites"].append(
                {"id": s["id"], "name": s.get("name") or ""})
    return out


async def lokasi_di_kota(kota: Any) -> List[str]:
    """Id semua lokasi di satu kota ([] bila kota tidak punya lokasi)."""
    return [s["id"] for s in ((await daftar_kota()).get(kunci_kota(kota)) or {}).get("sites", [])]


async def kota_dari_lokasi(site_id: str) -> str:
    """Kunci kota satu lokasi tersimpan (`site_id` data lama); "" bila lokasinya tidak ada."""
    s = await baca_sekali.satu("warehouse_sites", {"id": site_id}) if site_id else None
    return kota_lokasi(s) if s else ""


async def lokasi_roll(roll_ids: Iterable[str]) -> str:
    """Id lokasi tempat roll-roll itu berada (terbanyak dulu); "" bila tidak ada rollnya atau gudangnya tanpa lokasi."""
    ids = [x for x in roll_ids or [] if x]
    gudang = [r.get("warehouse_id") async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "warehouse_id": 1})]
    per: Dict[str, int] = {}
    async for w in db.warehouses.find({"id": {"$in": gudang}}, {"_id": 0, "id": 1, "site_id": 1}):
        if w.get("site_id"):
            per[w["site_id"]] = per.get(w["site_id"], 0) + gudang.count(w["id"])
    return min(per, key=lambda s: (-per[s], s)) if per else ""


async def tempat_pesanan(kota: str, site_id: str, *, ambil: bool) -> Dict[str, str]:
    """Kota + lokasi satu pesanan → {"city", "site_id"}. Sales memilih KOTA; lokasi hanya terisi bila sudah pasti (dipilih,
    atau kota itu hanya punya satu lokasi). Ambil sendiri wajib satu lokasi. ValueError bila tidak bisa dipenuhi."""
    semua = await daftar_kota()
    k = kunci_kota(kota)
    if k and k not in semua:
        raise ValueError(f"Belum ada lokasi gudang di {str(kota).strip()}.")
    lokasi = {s["id"]: s["name"] for s in (semua.get(k) or {}).get("sites", [])}
    if k and site_id and site_id not in lokasi:
        raise ValueError(f"Lokasi yang dipilih bukan di {semua[k]['name']}.")
    if not k:
        return {"city": await kota_dari_lokasi(site_id), "site_id": site_id}
    site_id = site_id or (next(iter(lokasi)) if len(lokasi) == 1 else "")
    if ambil and not site_id:
        raise ValueError(f"Pilih tempat ambil di {semua[k]['name']}: {', '.join(lokasi.values())}.")
    return {"city": k, "site_id": site_id}


# ── urutan kota cadangan (pengaturan) ────────────────────────────────────────
async def baris_cadangan(entity_id: str = "") -> List[Dict[str, Any]]:
    from services.config_resolver import value_of
    return list(await value_of(KUNCI_CADANGAN, {"entity_id": entity_id}) or [])


def baris_cadangan_bawaan() -> List[Dict[str, Any]]:
    from config_registry import default_of
    return list(default_of(KUNCI_CADANGAN))


def _pisah(teks: Any) -> List[str]:
    bagian: Iterable[Any] = teks if isinstance(teks, (list, tuple)) else re.split(r"[,;>\n]+", str(teks or ""))
    return [k for k in (kunci_kota(x) for x in bagian) if k]


def urutan_cadangan(kota: Any, baris: Iterable[Dict[str, Any]]) -> List[str]:
    """Urutan kunci kota gudang untuk melayani `kota`: kota itu sendiri, lalu cadangannya menurut pengaturan."""
    k = kunci_kota(kota)
    per = {kunci_kota(b.get("kota")): _pisah(b.get("cadangan")) for b in baris or []}
    lanjut = per[k] if k and k in per else next((per[x] for x in per if x in _KOTA_LAIN), [])
    return list(dict.fromkeys(x for x in [k, *lanjut] if x))
