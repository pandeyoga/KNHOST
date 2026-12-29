"""L01 (LN-012) — visibilitas atribut stok per peran: grade · LOT · asal lokal/impor · pemasok (KODE, R-11) · rak (STOK-1).

Izin: `field_visibility.grade|lot|origin|supplier|rak` (boleh melihat) — satu-satunya penentu. (PR-T5: profil "POV Sales komersial"
`sales_pov.commercial` dihapus dari katalog; janji "grade selalu tersembunyi" tidak pernah ditegakkan kode mana pun.)
Penegakan di SATU choke point (middleware respons JSON `services/redaksi_respons.py` + filter query) supaya layar,
API langsung, detail dan ekspor tidak bisa lupa dipagari. PDF memakai `redact()`.
"""
import re
import time
from typing import Any, Dict, FrozenSet, List, Optional, Set
from db import db
from services import kode_produk_service as _kps

FIELDS = ("grade", "lot", "origin", "supplier", "rak")
KEYS: Dict[str, FrozenSet[str]] = {
    "grade": frozenset({"grade", "grades", "grade_label", "grade_rank", "grade_before", "grade_after",
                        "grade_code", "stock_by_grade", "by_grade", "grade_breakdown", "min_grade",
                        "allowed_grades", "preferred_grades", "quality_grade", "grade_counts"}),
    "lot": frozenset({"lot", "lots", "lot_id", "lot_code", "lot_number", "lot_no", "dye_lot", "dye_lots",
                      "supplier_lot", "batch_lot_rolls", "batch", "has_mixed_lot", "lot_label", "by_lot", "largest_lot"}),
    "origin": frozenset({"origin", "origin_label", "origin_code", "is_import"}),
    # KODE (R-11, P-4) — identitas pemasok barang; bawaan terlihat semua peran kecuali sales. HANYA di data
    # produk/katalog (`KATALOG_SAJA`). `supplier_lot` tetap milik `lot`. G5-D — kode, nama, dan warna barang MENURUT
    # pemasok yang ditempel ke data barang (`supplier_codes`, `supplier_alias`, `supplier_colors`, pemenang R&D) ikut
    # kelompok ini; `supplier_item_name`/`supplier_color` di baris dokumen pembelian dan gudang tetap (dokumennya sendiri
    # berizin).
    "supplier": frozenset({"supplier", "supplier_id", "supplier_name", "supplier_code", "kode_singkat",
                           "supplier_kode_singkat", "pemasok_artikel", "pemasok_artikel_id",   # + peringatan R-9
                           "pemasok_mitra", "pemasok_mitra_id",   # + peringatan makloon R-17
                           "supplier_codes", "supplier_alias", "supplier_colors", "rnd_supplier",
                           "supplier_skus", "supplier_item_names", "supplier_names",
                           "pemasok", "identitas_bersama", "pemasok_campur"}),   # + VP-1: daftar pemasok artikel & tanda campur
    # STOK-1 (W10) — tempat roll di dalam gudang. Tanpa izin ini pembacanya melihat kota, bukan rak (`keadaan_roll.UNTUK_SALES`).
    "rak": frozenset({"bin_id", "bin_code", "bin_label", "bin_name", "from_bin", "to_bin", "from_bin_code", "to_bin_code", "rack_code"}),
}
#: Kunci varian dan sidik catatan hanya dikirim kepada yang melihat semua atribut barang. Tidak ada layar yang memakainya.
SIDIK = frozenset({"variant_key", "content_hash"})
KEYS = {atribut: kunci | SIDIK for atribut, kunci in KEYS.items()}
#: KODE — kunci yang disembunyikan HANYA di data produk/katalog: dict produk/induk/varian (atau ber-`product_id`/`sku`)
#: beserta isinya. Dokumen pembelian & keuangan (PO, tagihan, kontrabon, retur pemasok) memakai pemasok sebagai rekanan
#: dokumen, jadi kepala dokumennya tidak disaring.
KATALOG_SAJA = frozenset({"supplier"})
# Parameter penyaring yang bisa membocorkan atribut lewat hitungan hasil.
QUERY_KEYS = {"grade": {"grade", "grades", "min_grade"}, "lot": {"lot", "lot_id", "dye_lot", "supplier_lot"},
              "origin": {"origin"}, "supplier": {"supplier", "supplier_id"}, "rak": {"bin_id"}}
#: KODE — penyaring `supplier`/`supplier_id` dibuang hanya di jalur produk & katalog (penyaring pemasok di jalur
#: pembelian/keuangan, mis. `/api/purchase-orders/resolve-sourcing`, `/api/contra-bons/unbilled-receipts`, tetap berlaku).
QUERY_PATHS = {"supplier": ("/api/products", "/api/product-templates", "/api/catalog", "/api/pos/", "/api/stock/")}


def query_keys_for(hidden: Set[str], path: str) -> Set[str]:
    """Parameter kueri yang dibuang untuk peran dengan atribut tersembunyi `hidden` pada jalur `path`."""
    out: Set[str] = set()
    for h in hidden:
        jalur = QUERY_PATHS.get(h)
        if jalur is None or path.startswith(jalur):
            out |= QUERY_KEYS[h]
    return out
# Kosakata (bukan data stok) dan layar pengaturan hak akses tidak disaring.
EXEMPT_PREFIXES = ("/api/enums", "/api/auth", "/api/access", "/api/permissions", "/api/admin/roles",
                   "/api/master/grades")

_cache: Dict[str, Any] = {}
TTL = 15.0   # detik simpanan izin per sesi
_version = {"n": 0}


def versi() -> int:
    """Nomor yang berubah setiap izin peran diubah; simpanan lain yang bergantung pada izin ikut menuakannya."""
    return _version["n"]


def invalidate() -> None:
    _version["n"] += 1
    _cache.clear()


def hidden_for(perms: Dict[str, Any]) -> Set[str]:
    fv = set(perms.get("field_visibility") or [])
    if "*" in fv:
        fv = set(FIELDS)
    hidden = {f for f in FIELDS if f not in fv}
    # Grade untuk sales mengikuti konfigurasi Manajemen Peran (field_visibility) — tidak dipaksa
    # tersembunyi oleh POV komersial (sebagian sales memang diberi hak lihat grade).
    return hidden


async def hidden_for_token(token: str) -> Set[str]:
    if not token:
        return set()
    hit = _cache.get(token)
    now = time.time()
    if hit and hit[0] > now and hit[2] == _version["n"]:
        return hit[1]
    session = await db.sessions.find_one({"token": token}, {"_id": 0, "user_id": 1})
    user = await db.users.find_one({"id": (session or {}).get("user_id")}, {"_id": 0, "role": 1}) if session else None
    hidden: Set[str] = set()
    if user:
        from dependencies import permission_matrix
        hidden = hidden_for((await permission_matrix()).get(user.get("role"), {}) or {})
    _cache[token] = (now + TTL, hidden, _version["n"])
    return hidden


async def hidden_for_user(user: Dict[str, Any]) -> Set[str]:
    from dependencies import permission_matrix
    return hidden_for((await permission_matrix()).get(user.get("role"), {}) or {})


async def wajib_lihat(actor: Dict[str, Any], atribut: str, pesan: str) -> None:
    """403 bila `atribut` tersembunyi bagi pelaku. Untuk jawaban yang seluruh isinya memang tentang atribut itu, jadi tidak bisa disaring per kunci."""
    if atribut in await hidden_for_user(actor):
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail=pesan)


async def pelaku_boleh_lihat(atribut: str) -> bool:
    """G1-D — pesan galat bebas-teks tidak lewat penyaring kunci: tanyakan ini sebelum menyebut nomor lot di pesan.
    Di luar permintaan pengguna (job) → True."""
    from request_context import get_actor
    actor = get_actor()
    return not actor or atribut not in await hidden_for_user(actor)


# Kode SKU KN lama: ARTIKEL(9)-ASAL(1)-WARNA(4)-GRADE(2)-CUSTOMER(2)-LOT(2) — segmen yang dirahasiakan disamarkan.
# Kode format baru `KF-WV26000001-L-ABC-002-A` / `…-002-B` (kode lama tanpa akhiran = A) disamarkan
# `kode_produk_service.samarkan_teks` (asal •, pemasok •••, grade selalu -••).
_SKU_RE = re.compile(r"\b([A-Z0-9]{9})-([A-Z])-([A-Z0-9]{4})-([A-Z0-9]{2})-([A-Z0-9]{2})-([A-Z0-9]{2})\b")
_NAME_KEYS = ("name", "product_name", "variant_name", "variant", "display_name", "label", "title", "item_name", "description")


def _mask_sku(text: str, hidden: Set[str]) -> str:
    text = _kps.samarkan_teks(text, hidden)

    def rep(m):
        g = list(m.groups())
        if "origin" in hidden:
            g[1] = "•"
        if "grade" in hidden:
            g[3] = "••"
        if "lot" in hidden:
            g[5] = "••"
        return "-".join(g)
    return _SKU_RE.sub(rep, text)


def _grade_sku(v: str) -> str:
    """Grade dari segmen kode: format lama (segmen ke-4 tanpa X) atau format baru (akhiran grade; kode varian LAMA tanpa
    akhiran — dibuat sebelum P-14 24 Des 2026, kode baru selalu berakhiran — tetap dibaca grade A). "" bila kode tidak
    membawa grade."""
    m = _SKU_RE.search(v)
    if m:
        return m.group(4).lstrip("X")
    d = _kps.urai_kode(v)
    if d and d["warna"]:
        return d["grade"] or "A"
    return ""


def _grade_of(o: Dict[str, Any]) -> str:
    va = o.get("variant_attrs")
    g = o.get("grade") or (va.get("grade") if isinstance(va, dict) else "")
    if g:
        return str(g)
    for k, v in o.items():
        if "sku" in k and isinstance(v, str):
            if _SKU_RE.search(v) or _kps.urai_kode(v):
                return _grade_sku(v)
    return ""


_LOT_TAIL = re.compile(r"\s+LOT\s+\S+\s*$")
_VERSI_TAIL = re.compile(r"\s+\(versi \d+\)\s*$")   # VP-3 — tugas gudang dan cetakan; mutunya ada tepat di depannya
_LOT_SEG = re.compile(r"^LOT\s+\S+$")
_LABEL_SEP = " · "
_PG: Dict[str, str] = {}
_PA: Dict[str, Dict[str, str]] = {}   # F-03 — product_id → label sumbu rahasia (grade/lot/origin)
_DIBACA: Dict[str, float] = {}        # G5-D — id yang sudah dibaca (juga yang bukan barang) → kapan
_UMUR_BARANG = 60.0


def _konteks_barang(o: Dict[str, Any]) -> bool:
    return any(k in o for k in ("product_id", "sku", "product_sku", "variant_attrs")) or str(o.get("id", "")).startswith("prod")


def _id_barang(data: Any) -> Set[str]:
    """Id barang yang ditanyakan `redact` untuk data ini."""
    out: Set[str] = set()
    antre = [data]
    while antre:
        o = antre.pop()
        if isinstance(o, dict) and _konteks_barang(o):
            out.add(str(o.get("product_id") or o.get("id") or ""))
        if isinstance(o, (dict, list)):
            antre.extend(v for v in (o.values() if isinstance(o, dict) else o) if isinstance(v, (dict, list)))
    return out - {""}


async def ensure_product_grades(data: Any, hidden: Set[str]) -> None:
    """Peta product_id → grade & label sumbu varian rahasia (cache 60 dtk) untuk membersihkan nama dan
    label varian di baris ringan {product_id, product_name, variant_label}. G5-D — hanya barang yang disebut `data`:
    dulu seluruh master barang dibaca ulang tiap 60 detik. Panggil sesaat sebelum `redact`."""
    if not hidden & {"grade", "lot", "origin"}:   # tidak ada sumbu yang perlu dicari di barangnya
        return
    from services.muat_data import produk_untuk
    kini = time.time()
    perlu = [i for i in _id_barang(data) if kini - _DIBACA.get(i, 0.0) >= _UMUR_BARANG]
    if not perlu:
        return
    peta = await produk_untuk(perlu, ["grade", *(f"variant_attrs.{f}" for f in FIELDS)])
    if len(_DIBACA) > 20_000:   # yang lama dibuang; yang baru saja dipastikan pembaca lain tetap ada
        for i in [i for i, t in _DIBACA.items() if kini - t > 5 * _UMUR_BARANG]:
            for simpanan in (_DIBACA, _PG, _PA):
                simpanan.pop(i, None)
    for i in perlu:
        p = peta.get(i) or {}
        va = p.get("variant_attrs")
        _PG[i] = str(p.get("grade") or "")
        _PA[i] = {f: str(v) for f, v in va.items() if v} if isinstance(va, dict) else {}
        _DIBACA[i] = kini


def _strip_name(name: str, grades: Set[str], hidden: Set[str]) -> str:
    """Nama varian KN: "<ARTIKEL> <warna> <grade>[ LOT <lot>]" — akhiran grade/LOT dibuang sesuai POV."""
    versi = _VERSI_TAIL.search(name)
    if versi:
        return _strip_name(name[: versi.start()], grades, hidden) + versi.group(0)
    lot = ""
    m = _LOT_TAIL.search(name)
    if m:
        lot, name = m.group(0), name[: m.start()]
    for grade in sorted(grades, key=len, reverse=True):
        if "grade" in hidden and name.endswith(" | " + grade):   # varian impor "ARTIKEL | IMPOR | 10 | A"
            name = name[: -len(grade) - 3]
            break
        if "grade" in hidden and name.endswith(" " + grade):
            name = name[: -len(grade) - 1]
            break
    return name if "lot" in hidden else name + lot


def nama_warna(prod: Dict[str, Any]) -> str:
    """Nama barang tanpa mutu dan lot, untuk kalimat bebas (pertanyaan, kabar): kalimat tidak ikut disaring `redact`."""
    nama = str(prod.get("name") or prod.get("sku") or prod.get("id") or "")
    return _strip_name(nama, {_grade_of(prod)} - {""}, {"grade", "lot"})


def _strip_variant_label(label: str, secrets: Dict[str, Set[str]], hidden: Set[str]) -> str:
    """F-03 — label varian "<asal> · <warna> · <grade>[ · <pelanggan>][ · LOT x]" (urutan sumbu induk):
    segmen asal/grade/LOT yang disembunyikan dibuang. Asal dicari dari depan, grade & LOT dari belakang,
    masing-masing satu segmen — warna yang kebetulan sama dengan kode grade tetap tampil."""
    parts = label.split(_LABEL_SEP)
    for f in ("lot", "grade", "origin"):
        if f not in hidden:
            continue
        vals = {str(v).strip().casefold() for v in secrets.get(f, ()) if v}
        order = range(len(parts)) if f == "origin" else range(len(parts) - 1, -1, -1)
        for i in order:
            seg = parts[i].strip()
            if seg.casefold() in vals or (f == "lot" and _LOT_SEG.match(seg)):
                del parts[i]
                break
    return _LABEL_SEP.join(parts)


#: G6-A — penanda pengganti id pemasok untuk pembaca yang tidak boleh tahu namanya: urutan saja, tidak diturunkan dari id aslinya.
#: Huruf (`mitra-a`, "Pemasok A") = peserta satu sample (`penyaji_sample`); angka (`mitra-1`, "Pemasok 1") = daftar lintas sample.
KUNCI_NETRAL = "mitra-"
CATATAN_PEMENANG = "Otomatis: pemenang sample"   # awal catatan sumber restock dari keputusan sample (`rnd_sample_service`)
_NETRAL = re.compile(r"mitra-(?:[a-z]{1,2}|\d{1,3})")


def netral(pemasok_id: Any) -> bool:
    return bool(_NETRAL.fullmatch(str(pemasok_id or "")))


def sebutan_netral(ke: int) -> Dict[str, str]:
    return {"supplier_id": f"{KUNCI_NETRAL}{ke}", "supplier_name": f"Pemasok {ke}"}


VERSI_WARNA = frozenset({"supplier_variants", "supplier_versions", "supplier_colors"})


def _versi_warna(rows: List[Any], pasti: bool = False) -> List[Any]:
    """Versi warna per pemasok tetap bisa dibedakan: nomor urut di warnanya, dari yang tercatat lebih dulu, sehingga sama di
    daftar warna, rincian satu warna, dan master barang. `pasti` = daftarnya sudah dikenal dari nama isiannya."""
    asal = {"supplier_id", "supplier_name", "sample_id", "sample_number"}
    # Satu baris yang dikenali sudah cukup: baris data lama yang isiannya kurang tidak membuka seluruh daftar.
    if not all(isinstance(r, dict) for r in rows) or not (pasti or any("supplier_color_name" in r and asal & r.keys() for r in rows)):
        return rows
    out, ke = list(rows), {}
    for i in sorted(range(len(rows)), key=lambda i: (str(rows[i].get("at") or ""), str(rows[i].get("sample_number") or ""))):
        warna = str(rows[i].get("color_id") or "")
        ke[warna] = ke.get(warna, 0) + 1
        if not netral(rows[i].get("supplier_id")):
            # VP-1 — nomor versi pemasok di artikelnya tetap untuk semua warna; urutan per warna hanya untuk baris tanpa nomor itu.
            out[i] = {**rows[i], **sebutan_netral(int(rows[i].get("versi_pemasok") or 0) or ke[warna])}
    return out


def _artikel_tanpa_pemasok(o: Dict[str, Any]) -> Dict[str, Any]:
    """Nama pemasok yang menyatu di rute artikel: langkah belinya dan nama rute "Beli dari <pemasok>". Id langkahnya tetap ada
    supaya rute yang disimpan ulang tidak kehilangan pemasoknya."""
    langkah = [s for s in o.get("steps") or [] if isinstance(s, dict) and s.get("kind") == "purchase" and s.get("partner_name")] \
        if isinstance(o.get("steps"), list) else []
    if langkah:
        nama = str(o.get("name") or "")
        for s in langkah:
            nama = nama.replace(s["partner_name"], "pemasok")
        o = {**o, "name": nama, "steps": [{**s, "partner_name": "pemasok"} if s in langkah else s for s in o["steps"]]}
    return o


def _variant_secrets(o: Dict[str, Any], grades: Set[str]) -> Dict[str, Set[str]]:
    va = o.get("variant_attrs")
    if not isinstance(va, dict):
        va = _PA.get(str(o.get("product_id") or o.get("id") or ""), {})
    return {"grade": set(grades) | {va.get("grade")}, "lot": {va.get("lot")},
            "origin": {va.get("origin"), o.get("origin") if isinstance(o.get("origin"), str) else None}}


def redact(obj: Any, hidden: Set[str], placeholder: Optional[str] = None) -> Any:
    """L01 LN-012 — buang kunci atribut tersembunyi, samarkan segmen SKU (asal/grade/LOT; format baru + pemasok), akhiran
    grade pada nama varian (keputusan owner 2026-10-16: kode & nama ikut disamarkan) dan segmen
    asal/grade/LOT pada `variant_label` (F-03)."""
    keys = frozenset().union(*(KEYS[h] for h in set(hidden or ()) - KATALOG_SAJA))
    keys_katalog = frozenset().union(*(KEYS[h] for h in set(hidden or ()) & KATALOG_SAJA))
    if not keys and not keys_katalog:
        return obj
    keys |= SIDIK   # di dalam maupun di luar data katalog

    def walk(o: Any, katalog: bool = False) -> Any:
        if isinstance(o, dict):
            product_ctx = _konteks_barang(o)
            # KODE — konteks katalog menurun ke isi dict produk/induk (mis. `supplier_codes[]` di produk).
            katalog = katalog or product_ctx or "sku_prefix" in o or "template_id" in o or \
                str(o.get("id", "")).startswith("ptpl")
            grade: Set[str] = set()
            if product_ctx and "grade" in hidden:
                grade = {g for g in (_grade_of(o), _PG.get(str(o.get("product_id") or o.get("id") or ""), "")) if g}
                for k, v in o.items():   # grade dari segmen SKU (roll ber-grade beda dari nama produk)
                    if "sku" in k and isinstance(v, str):
                        g_sku = _grade_sku(v)
                        if g_sku:
                            grade.add(g_sku)
            if katalog and keys_katalog:
                o = _artikel_tanpa_pemasok(o)
            if keys_katalog and str(o.get("note") or "").startswith(CATATAN_PEMENANG):   # catatan lama menyebut pemasoknya
                o = {**o, "note": o["note"].split(" — ")[0]}
            if keys_katalog and isinstance(o.get("supplier_refs"), list):   # kode barang versi pemasok di pemilih roll
                o = {**o, "supplier_refs": [{**r, "supplier_code": "", **sebutan_netral(i)} for i, r in enumerate(o["supplier_refs"], 1)]}
            out = {}
            disebut_netral = netral(o.get("supplier_id"))   # G6-A — nama dan id-nya sudah pengganti
            for k, v in o.items():
                if k in keys or (katalog and k in keys_katalog and not (disebut_netral and k in ("supplier_id", "supplier_name"))):
                    if placeholder is not None:
                        out[k] = placeholder
                    continue
                if isinstance(v, str):
                    if product_ctx and k == "variant_label":
                        v = _strip_variant_label(v, _variant_secrets(o, grade), hidden)
                    if product_ctx and k in _NAME_KEYS and (grade or "lot" in hidden):
                        v = _strip_name(v, grade, hidden)
                    out[k] = _mask_sku(v, hidden) if "-" in v else v
                else:
                    out[k] = walk(_versi_warna(v, True) if keys_katalog and k in VERSI_WARNA and isinstance(v, list) else v, katalog)
            return out
        if isinstance(o, list):
            return [walk(v, katalog) for v in (_versi_warna(o) if keys_katalog else o)]
        if isinstance(o, str) and "-" in o:
            return _mask_sku(o, hidden)
        return o
    return walk(obj)


#: Jawaban di luar data katalog yang memuat id pemasok padahal pembacanya tidak memerlukannya. Draf yang disimpan ulang tetap
#: memegang pemasoknya (`isian_tersembunyi`).
JALUR_TANPA_ID_PEMASOK = ("/api/inventory/manual-receipts", "/api/product-routes/step-options")


def tanpa_id_pemasok(o: Any) -> Any:
    """Id pemasok hanya untuk yang boleh melihat pemasok: isian `supplier_id`, daftar pilihan `suppliers`, dan pihak kontrak beli."""
    if isinstance(o, list):
        return [tanpa_id_pemasok(v) for v in o]
    if not isinstance(o, dict):
        return o
    buang = {"supplier_id"} | ({"partner_id"} if o.get("contract_type") == "purchase" else set())
    return {k: [] if k == "suppliers" else tanpa_id_pemasok(v) for k, v in o.items() if k not in buang}


# G3-C (12-NM-07) — middleware JSON-nya kini satu dengan biaya OD & nominal: `services/redaksi_respons.py` (urutan &
# header sama). Fungsi di atas (`hidden_for_token`, `redact`, `QUERY_KEYS`, `EXEMPT_PREFIXES`) dipakai dari sana.
