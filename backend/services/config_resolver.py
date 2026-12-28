"""FASE G-0 — CONFIG RESOLVER: nilai efektif berlapis + jejak "kenapa begini" + berlaku-sejak.

Masalah lama: nilai konfigurasi ditimpa langsung di `system_settings` sehingga
(1) tidak ada riwayat, (2) tidak bisa dijadwalkan berlaku tanggal tertentu, dan
(3) user tidak pernah tahu **lapisan mana** yang menentukan nilai yang dia lihat.

Desain:
- Penyimpanan baru `config_values` (prefix `cfgv_`) bersifat **APPEND-ONLY**:
  setiap perubahan = baris baru berisi `value`, `prev_value`, `effective_from`,
  `reason`, `changed_by`. Riwayat, rollback, dan penjadwalan otomatis tersedia.
- Lapisan (kiri kalah, kanan menang):
    default kode → (legacy global) → global → (legacy entitas) → entitas
    → supplier → customer → produk → dokumen
- **Kompatibilitas penuh:** dokumen `system_settings` lama TETAP dibaca sebagai lapisan
  dan setiap penulisan level global/entitas juga **diproyeksikan** ke sana, sehingga
  seluruh mesin lama (yang membaca `system_settings`) langsung ikut berubah tanpa migrasi.
- PK-46 — kecuali kunci registry `bertanggal`: tidak diproyeksikan dan tidak membaca lapisan lama; nilainya untuk
  tanggal tertentu dibaca dengan `resolve(key, ctx, at=<waktu>)`.
- G3-B (4d) — SATU pembaca "nilai pada tanggal X": `nilai_pada(key, ctx, tanggal)` / `nilai_pada_banyak(keys, ctx,
  tanggal)`; `saat_tanggal(tanggal)` mengubah tanggal dokumen (TTTT-BB-HH = akhir hari WIB, TTTT-BB = detik terakhir
  bulan WIB) menjadi titik baca. Kunci bertanggal dibaca pada tanggal itu; kunci tidak bertanggal dibaca SEKARANG
  (riwayatnya tidak dijamin, jadi tidak dipura-purakan). Kunci LAMA yang dijadikan bertanggal (`awal_dari_lama`): nilai
  penyimpanan lama dibaca sebagai BARIS AWAL lapisannya (Aturan grup / Khusus PT) — berlaku sejak awal sampai baris
  bertanggal berikutnya; bila lapisan itu sudah punya baris, nilai awalnya = nilai sebelum perubahan tercatat pertama
  (`prev_value`). Tanpa migrasi; nilai lama tidak ditulis ulang maupun dihapus.

INV-CFG-03: baris `config_values` tidak pernah di-update pada field nilai. Penanda yang boleh diisi SEKALI:
`applied_at` (penanda bookkeeping proyeksi) dan — KF-T3 — `cancelled_at` (+ `cancelled_by`, `cancelled_by_id`,
`cancel_reason`) pada baris berjadwal yang dibatalkan sebelum berlaku. Baris ber-`cancelled_at` diabaikan resolver dan
`apply_due_values`, tetapi tetap tampil di riwayat (`cancelled: true`).

KF-T3 — `resolve()` juga menanyakan PENIMPAAN TERDAFTAR (`services/config_overrides.py`): bila aturan lain menimpa
nilai lapisan (mis. PT bukan PKP → tarif PPN 0), `value` = nilai yang dipakai mesin, `stored_value` = nilai lapisan
pemenang, `overridden_by` = siapa yang menimpa, dan `explain` mendapat lapisan terakhir `override` sebagai pemenang.
Perubahan berjadwal diterapkan begitu jatuh tempo oleh `ensure_due_applied()` (dipanggil pembaca lama) dan job
penjadwal `config_apply_due`, bukan hanya saat layar Pengaturan dibuka.
"""
import calendar
import logging
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import config_registry as registry
from core_utils import new_id, now_iso
from db import db
from services import baca_sekali   # G5-D — sekali baca selama satu pekerjaan panjang
logger = logging.getLogger(__name__)


COLL = "config_values"

# Lapisan dari paling umum → paling spesifik. Yang paling kanan MENANG.
LAYER_ORDER: List[str] = [
    "code_default",
    "legacy_global",
    "global",
    "legacy_entity",
    "entity",
    "location",   # G3-B (4e) — lokasi kerja di dalam PT (pasangan PT|lokasi)
    "supplier",
    "customer",
    "product",
    "document",
    "override",   # KF-T3 — penimpaan terdaftar (`config_overrides.PENIMPA`), selalu paling akhir
]
LAYER_LABEL = {
    # KF-T4 (KF-UX-21/22) — istilah awam: "Bawaan sistem" · "Aturan grup" · "Khusus PT"; lapisan lama ditulis sama
    # dengan padanannya (pengguna tidak perlu tahu penyimpanan mana yang dibaca).
    "code_default": "Bawaan sistem",
    "legacy_global": "Aturan grup",
    "global": "Aturan grup",
    "legacy_entity": "Khusus PT",
    "entity": "Khusus PT",
    "location": "Khusus lokasi",
    "supplier": "Khusus pemasok",
    "customer": "Khusus pelanggan",
    "product": "Khusus produk",
    "document": "Khusus dokumen",
    "hypothetical": "Coba dulu (belum disimpan)",
    "override": "Ditimpa aturan lain",   # KF-T3
}
# Lapisan yang berasal dari `config_values` (bisa ditulis lewat API baru).
WRITABLE_LAYERS = ("global", "entity", "location", "supplier", "customer", "product", "document")
CTX_FIELD = {
    "entity": "entity_id",
    "location": "location_id",   # G3-B (4e) — dibaca bersama `entity_id` (lihat `_scope_id_ctx`)
    "supplier": "supplier_id",
    "customer": "customer_id",
    "product": "product_id",
    "document": "document_id",
}
# KF-T5 — kata untuk pesan "tidak bisa dibedakan …" (tanpa id lapisan; L1).
PER_LAPISAN = {"global": "untuk semua PT", "entity": "per PT", "location": "per lokasi", "supplier": "per pemasok",
               "customer": "per pelanggan",
               "product": "per barang", "document": "per dokumen"}
_MISSING = object()

#: G3-B (4e) — pemisah `scope_id` lapisan lokasi: "<entity_id>|<site_id>".
PEMISAH_LOKASI = "|"


def lokasi_scope_id(entity_id: str, location_id: str) -> str:
    """`scope_id` lapisan lokasi untuk pasangan (PT, lokasi kerja); "" bila salah satunya kosong / "Semua PT"."""
    ent, loc = str(entity_id or "").strip(), str(location_id or "").strip()
    if not ent or ent == "all" or not loc:
        return ""
    return f"{ent}{PEMISAH_LOKASI}{loc}"


def urai_lokasi(scope_id: str) -> Tuple[str, str]:
    """Kebalikan `lokasi_scope_id`: (entity_id, location_id); ("", "") bila bentuknya tidak sah."""
    ent, sep, loc = str(scope_id or "").partition(PEMISAH_LOKASI)
    if not sep or not ent.strip() or not loc.strip() or PEMISAH_LOKASI in loc:
        return "", ""
    return ent.strip(), loc.strip()


def _scope_id_ctx(layer: str, ctx: Dict[str, Any]) -> str:
    """`scope_id` lapisan `layer` untuk konteks baca. Lokasi hanya terbaca bila PT dokumen juga diketahui."""
    if layer == "location":
        return lokasi_scope_id((ctx or {}).get("entity_id") or "", (ctx or {}).get("location_id") or "")
    return str((ctx or {}).get(CTX_FIELD[layer]) or "")


# ── util ──────────────────────────────────────────────────────────────────
def _dig(doc: Optional[Dict[str, Any]], path: str) -> Any:
    """Ambil nilai dot-path dari dokumen; `_MISSING` bila tak ada."""
    cur: Any = doc or {}
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return _MISSING
        cur = cur[part]
    return cur


_WIB = timezone(timedelta(hours=7))   # zona jam dinding bisnis (sama dengan `book_date.WIB`)


def _iso_now() -> str:
    return now_iso()


def _as_dt(value: Any) -> Optional[datetime]:
    """Waktu ber-zona. Teks TANPA zona ("berlaku sejak" dari pemilih tanggal-jam layar, `YYYY-MM-DDTHH:mm`, atau tanggal
    saja) = jam dinding WIB, sama dengan yang ditampilkan layar. Dulu dianggap UTC: nilai terjadwal "1 Des 00.00" baru
    berlaku pukul 07.00 WIB (semua jadwal mundur 7 jam; mis. tarif pajak baru belum dipakai pesanan 00.00–07.00 WIB).
    Objek `datetime` tanpa zona tetap dianggap UTC (jam sistem)."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=_WIB)
        except ValueError:
            return None
    return None


def _is_due(row: Dict[str, Any], at: datetime) -> bool:
    ef = _as_dt(row.get("effective_from")) or datetime.min.replace(tzinfo=timezone.utc)
    return ef <= at


def urutan_baris(row: Dict[str, Any]) -> Tuple[datetime, str]:
    """Kunci urut baris: SAAT berlaku (bukan teks — teks tanpa zona WIB dan stempel UTC tidak sebanding huruf demi
    huruf), lalu `created_at`."""
    return (_as_dt(row.get("effective_from")) or datetime.min.replace(tzinfo=timezone.utc),
            str(row.get("created_at") or ""))


_BULAN = re.compile(r"^\d{4}-\d{2}$")
_HARI = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def saat_tanggal(tanggal: Any = None) -> datetime:
    """G3-B (4d) — tanggal dokumen → titik baca pengaturan bertanggal (datetime ber-zona).

    `TTTT-BB-HH` / `date` = akhir hari itu jam WIB (sama dengan PK-46 `aturan_pph21`); `TTTT-BB` = detik terakhir bulan
    itu jam WIB (sama dengan komisi `akhir_bulan_wib`); `datetime` / teks ISO ber-jam = apa adanya (`_as_dt`: tanpa zona
    = WIB untuk teks, UTC untuk objek); kosong = sekarang. Teks lain → `ValueError`."""
    if tanggal is None or tanggal == "":
        return datetime.now(timezone.utc)
    if isinstance(tanggal, datetime):
        return tanggal if tanggal.tzinfo else tanggal.replace(tzinfo=timezone.utc)
    if isinstance(tanggal, date):
        return datetime.combine(tanggal, time.max, tzinfo=_WIB)
    teks = str(tanggal).strip()
    if _BULAN.match(teks):
        y, m = int(teks[:4]), int(teks[5:7])
        return datetime(y, m, calendar.monthrange(y, m)[1], 23, 59, 59, tzinfo=_WIB)
    if _HARI.match(teks):
        try:
            return datetime.combine(date.fromisoformat(teks), time.max, tzinfo=_WIB)
        except ValueError as exc:
            raise ValueError(f"Tanggal tidak dikenali: {tanggal!r}") from exc
    dt = _as_dt(teks)
    if dt is None:
        raise ValueError(f"Tanggal tidak dikenali: {tanggal!r}")
    return dt


# ── baca lapisan ───────────────────────────────────────────────────────────
async def _legacy_doc(scope: str) -> Dict[str, Any]:
    return await baca_sekali.satu("system_settings", {"scope": scope}) or {}


async def _stored_rows(keys: List[str], ctx: Dict[str, Any]) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
    """Semua baris `config_values` relevan untuk kumpulan kunci + konteks, dikelompokkan
    per (key, scope_type). Diurutkan effective_from lalu created_at (terbaru terakhir)."""
    ors: List[Dict[str, Any]] = [{"scope_type": "global"}]
    for layer in CTX_FIELD:
        val = _scope_id_ctx(layer, ctx or {})
        if val:
            ors.append({"scope_type": layer, "scope_id": val})
    out: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in await baca_sekali.semua(COLL, {"key": {"$in": keys}, "$or": ors}):
        if row.get("cancelled_at"):          # KF-T3 — jadwal yang dibatalkan tidak pernah berlaku
            continue
        out.setdefault((row["key"], row["scope_type"]), []).append(row)
    for rows in out.values():
        rows.sort(key=urutan_baris)
    return out


def _pick_effective(rows: List[Dict[str, Any]], at: datetime) -> Tuple[Any, Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """(nilai efektif, baris pemenang, baris terjadwal) dari daftar baris satu scope.

    FASE E-4 (E4.6) — baris ber-`cleared: True` adalah **nisan**: ia menyatakan
    "lapisan ini dikosongkan", bukan "nilainya None". Karena penyimpanan bersifat
    append-only (INV-CFG-03: baris nilai tidak pernah di-update/dihapus), inilah cara
    jujur menyediakan tombol "Kembalikan ke global" tanpa menghapus riwayat.
    """
    due = [r for r in rows if _is_due(r, at)]
    scheduled = [r for r in rows if not _is_due(r, at)]
    if not due:
        return _MISSING, None, scheduled
    winner = due[-1]
    if winner.get("cleared"):
        return _MISSING, winner, scheduled
    return winner.get("value"), winner, scheduled


#: G3-B — lapisan yang LEBIH UMUM dari lapisan yang ditanya (asal `prev_value` yang berarti "lapisan ini belum punya
#: nilai sendiri sebelum baris pertamanya").
_LEBIH_UMUM = {"global": ("code_default",), "entity": ("code_default", "legacy_global", "global")}


def _nilai_awal(rows: List[Dict[str, Any]], lama: Any, layer: str) -> Any:
    """G3-B (4d) — nilai AWAL satu lapisan (grup/PT) kunci lama yang dijadikan bertanggal (`awal_dari_lama`).

    * Lapisan tanpa baris `config_values` → nilai penyimpanan lama `lama` (apa adanya; `_MISSING` bila tidak ada).
    * Ada baris → nilai SEBELUM perubahan pertama yang DICATAT: baris dengan `created_at` paling awal (perbaikan putaran
      1, C1 — bukan baris yang BERLAKU paling awal: `prev_value` dicatat saat menulis, jadi baris bertanggal mundur yang
      ditulis belakangan membawa nilai tulisan sebelumnya, bukan nilai awal). `prev_value`-nya dipakai bila asalnya
      lapisan ini sendiri (`legacy_<layer>` sebelum kunci bertanggal, atau baris awal sesudahnya); bila asalnya lapisan
      yang lebih umum / bawaan sistem, lapisan ini belum punya nilai sendiri → `_MISSING`. Asal lain (lapisan lebih
      khusus, mis. baris grup yang ditulis dengan konteks PT) atau asal KOSONG (baris ditulis sebelum field itu ada)
      tidak membuktikan nilai sebelumnya → nilai lama sekarang (= perilaku sebelum kunci bertanggal; tidak ditebak)."""
    if not rows:
        return lama
    pertama = min(rows, key=lambda r: (str(r.get("created_at") or r.get("changed_at") or ""), urutan_baris(r)))
    asal = str(pertama.get("prev_source_layer") or "")
    if asal in (f"legacy_{layer}", layer):
        return pertama.get("prev_value")
    if asal in _LEBIH_UMUM.get(layer, ()):
        return _MISSING
    return lama


async def build_layers(key: str, ctx: Optional[Dict[str, Any]] = None,
                       at: Optional[datetime] = None,
                       preloaded: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Susun seluruh lapisan untuk satu kunci (tanpa menentukan pemenang)."""
    entry = registry.require(key)
    ctx = ctx or {}
    at = at or datetime.now(timezone.utc)
    pre = preloaded or {}

    legacy_scope, legacy_path = entry["legacy_scope"], entry["legacy_path"]
    # PK-46 — kunci `bertanggal` tidak membaca lapisan lama (`system_settings` tidak bertanggal): nilainya hanya bawaan
    # registry + baris `config_values` yang sudah berlaku pada `at`. G3-B (4d) — kecuali kunci lama yang dijadikan
    # bertanggal (`awal_dari_lama`): nilai lama dibaca sebagai BARIS AWAL lapisan grup/PT (`_nilai_awal`).
    bertanggal = bool(entry.get("bertanggal"))
    awal_lama = bertanggal and bool(entry.get("awal_dari_lama"))
    ent_id = ctx.get("entity_id") or ""
    legacy_global: Dict[str, Any] = {}
    legacy_entity: Dict[str, Any] = {}
    if not bertanggal or awal_lama:
        legacy_global = pre.get(f"legacy:{legacy_scope}")
        if legacy_global is None:
            legacy_global = await _legacy_doc(legacy_scope)
        if ent_id and ent_id != "all" and legacy_scope == "global":
            legacy_entity = pre.get(f"legacy:{ent_id}")
            if legacy_entity is None:
                legacy_entity = await _legacy_doc(ent_id)
    catatan_bertanggal = ("Tidak dibaca: pengaturan bertanggal hanya memakai nilai Pusat Pengaturan menurut "
                          "tanggal berlakunya.")
    catatan_awal = ("Dibaca sebagai nilai awal: berlaku sejak awal sampai perubahan bertanggal pertama "
                    "(lihat lapisan di bawahnya).")

    rows_map: Dict[Tuple[str, str], List[Dict[str, Any]]] = pre.get("rows") or {}
    if not pre:
        rows_map = await _stored_rows([key], ctx)

    layers: List[Dict[str, Any]] = [{
        "layer": "code_default", "label": LAYER_LABEL["code_default"], "scope_id": "",
        "present": True, "value": entry["default"],
        "note": "Nilai awal dari sistem — dipakai selama belum ada aturan grup atau nilai khusus PT.",
        "changed_by": "", "changed_at": "", "reason": "", "effective_from": "",
    }]

    lg = _dig(legacy_global, legacy_path)
    layers.append({
        "layer": "legacy_global", "label": LAYER_LABEL["legacy_global"], "scope_id": legacy_scope,
        "present": lg is not _MISSING and not bertanggal, "value": None if lg is _MISSING else lg,
        "note": (catatan_awal if awal_lama else catatan_bertanggal if bertanggal
                 else "Aturan grup yang tersimpan sebelum Pengaturan ini ada."),
        "changed_by": (legacy_global or {}).get("updated_by", ""),
        "changed_at": (legacy_global or {}).get("updated_at", ""),
        "reason": "", "effective_from": "",
    })

    def _cfgv_layer(layer: str, scope_id: str, lama: Any = _MISSING) -> Dict[str, Any]:
        rows = rows_map.get((key, layer), [])
        if scope_id:
            rows = [r for r in rows if r.get("scope_id") == scope_id]
        if awal_lama:   # G3-B — nilai penyimpanan lama = baris awal lapisan ini (berlaku sejak awal)
            awal = _nilai_awal(rows, lama, layer)
            if awal is not _MISSING:
                rows = [{"id": "", "value": awal, "effective_from": "", "awal": True, "changed_by": "",
                         "changed_at": "", "reason": ""}, *rows]
        val, win, sched = _pick_effective(rows, at)
        cleared = bool(win and win.get("cleared"))
        return {
            "layer": layer, "label": LAYER_LABEL[layer], "scope_id": scope_id,
            "present": val is not _MISSING,
            "value": None if val is _MISSING else val,
            "cleared": cleared,
            "awal": bool(win and win.get("awal")),
            "note": ("Dicabut — kembali mengikuti nilai di atasnya."
                     if cleared else
                     "Nilai awal (tersimpan sebelum pengaturan ini bertanggal) — berlaku sampai perubahan berikutnya."
                     if win and win.get("awal") else
                     ("Diatur lewat Pengaturan." if win else "Belum diatur di sini.")),
            "changed_by": (win or {}).get("changed_by", ""),
            "changed_at": (win or {}).get("changed_at", ""),
            "reason": (win or {}).get("reason", ""),
            "effective_from": (win or {}).get("effective_from", ""),
            # KF-T3 — `id` + cakupan supaya layar bisa menyebut lapisannya dan membatalkan jadwal itu.
            "scheduled": [{"id": s.get("id", ""), "scope_type": layer, "scope_id": s.get("scope_id", ""),
                           "value": s.get("value"), "effective_from": s.get("effective_from"),
                           "changed_by": s.get("changed_by", ""), "reason": s.get("reason", "")}
                          for s in sched],
        }

    layers.append(_cfgv_layer("global", "", lg))

    le = _dig(legacy_entity, legacy_path) if legacy_entity else _MISSING
    layers.append({
        "layer": "legacy_entity", "label": LAYER_LABEL["legacy_entity"], "scope_id": ent_id,
        "present": le is not _MISSING and not bertanggal, "value": None if le is _MISSING else le,
        "note": (catatan_awal if awal_lama else catatan_bertanggal if bertanggal else
                 "Nilai khusus PT yang tersimpan sebelum Pengaturan ini ada." if ent_id
                 else "Tidak ada PT yang dipilih."),
        "changed_by": (legacy_entity or {}).get("updated_by", ""),
        "changed_at": (legacy_entity or {}).get("updated_at", ""),
        "reason": "", "effective_from": "",
    })

    for layer in ("entity", "location", "supplier", "customer", "product", "document"):
        scope_id = _scope_id_ctx(layer, ctx)
        if not scope_id:
            continue
        layers.append(_cfgv_layer(layer, scope_id, le if layer == "entity" else _MISSING))

    allowed = set(entry["scopes"])
    for lay in layers:
        if lay["layer"] in WRITABLE_LAYERS and lay["layer"] not in allowed:
            lay["present"] = False
            lay["note"] = "Pengaturan ini tidak bisa dibedakan di sini — pembacanya belum mendukung."
    return layers


def _decide(layers: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Tentukan pemenang (lapisan paling spesifik yang punya nilai) + tandai di explain."""
    rank = {name: i for i, name in enumerate(LAYER_ORDER)}
    winner = None
    for lay in layers:
        if lay.get("present") and (winner is None or rank.get(lay["layer"], -1) >= rank.get(winner["layer"], -1)):
            winner = lay
    for lay in layers:
        lay["winner"] = winner is not None and lay is winner
    return winner or layers[0]


async def resolve(key: str, ctx: Optional[Dict[str, Any]] = None,
                  at: Optional[datetime] = None,
                  hypothetical: Any = _MISSING,
                  preloaded: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Nilai efektif + jejak lengkap. `hypothetical` = nilai simulasi (tidak disimpan)."""
    entry = registry.require(key)
    layers = await build_layers(key, ctx, at, preloaded)
    if hypothetical is not _MISSING:
        layers.append({
            "layer": "hypothetical", "label": LAYER_LABEL["hypothetical"], "scope_id": "",
            "present": True, "value": hypothetical,
            "note": "Nilai yang sedang Anda coba — belum tersimpan.",
            "changed_by": "", "changed_at": "", "reason": "", "effective_from": "",
        })
        for lay in layers:
            lay["winner"] = lay["layer"] == "hypothetical"
        winner = layers[-1]
    else:
        winner = _decide(layers)
    value = winner.get("value")
    stored = value
    overridden_by: Optional[Dict[str, Any]] = None
    if hypothetical is _MISSING:
        # KF-T3 (KF-04) — aturan lain yang menimpa nilai lapisan (PT bukan PKP, wajib transfer antar-PT, Master Grade).
        from services.config_overrides import penimpa
        overridden_by = await penimpa(key, ctx or {}, stored)
        if overridden_by is not None:
            value = overridden_by["value"]
            for lay in layers:
                lay["winner"] = False
            layers.append({
                "layer": "override", "label": LAYER_LABEL["override"], "scope_id": "",
                "present": True, "value": value, "winner": True, "note": overridden_by["label"],
                "changed_by": "", "changed_at": "", "reason": "", "effective_from": "",
            })
    return {
        "key": key,
        "value": value,
        # KF-T3 — lapisan asal NILAI TERSIMPAN (yang bisa diubah/dicabut di kartu); penimpa ada di `overridden_by`.
        "source_layer": winner["layer"],
        "source_label": winner["label"],
        "stored_value": stored,
        "overridden_by": overridden_by,
        "type": entry["type"],
        "status": entry["status"],
        "explain": layers,
        "scheduled": [s for lay in layers for s in (lay.get("scheduled") or [])],
    }


async def value_of(key: str, ctx: Optional[Dict[str, Any]] = None) -> Any:
    """Pintasan untuk kode mesin: ambil nilai efektif saja."""
    return (await resolve(key, ctx))["value"]


async def resolve_keys(keys: List[str], ctx: Optional[Dict[str, Any]] = None,
                       at: Optional[datetime] = None) -> Dict[str, Dict[str, Any]]:
    """TX-T1 — `resolve()` untuk beberapa kunci sekaligus pada waktu `at` (bawaan: sekarang), hemat kueri (pola
    `resolve_group`: baris `config_values` + dokumen lama dimuat sekali). Hasil per kunci identik dengan `resolve()`."""
    ctx = ctx or {}
    pre = await _muat_sekali(keys, ctx)
    when = _as_dt(at) or datetime.now(timezone.utc)   # teks tanpa zona = jam WIB (sama dengan `effective_from`)
    return {k: await resolve(k, ctx, at=when, preloaded=pre) for k in keys}


async def _muat_sekali(keys: List[str], ctx: Dict[str, Any],
                       legacy: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Baris `config_values` + dokumen lama untuk sekumpulan kunci, dimuat sekali (`preloaded` untuk `resolve`).
    `legacy` = dokumen lama yang sudah dipegang pemanggil (`{scope: dokumen}`), tidak dibaca ulang."""
    entries = [registry.require(k) for k in keys]
    pre: Dict[str, Any] = {"rows": await _stored_rows(list(keys), ctx)}
    sudah = legacy or {}
    lingkup = {e["legacy_scope"] for e in entries}
    ent_id = ctx.get("entity_id") or ""
    if ent_id and ent_id != "all":
        lingkup.add(ent_id)
    for sc in lingkup:
        pre[f"legacy:{sc}"] = sudah[sc] if sc in sudah else await _legacy_doc(sc)
    return pre


# ── G3-B (4d) — SATU pembaca "nilai pada tanggal X" ─────────────────────────────────────────────────────────────────
async def nilai_pada_banyak(keys: List[str], ctx: Optional[Dict[str, Any]] = None, tanggal: Any = None, *,
                            legacy: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Dict[str, Any]]:
    """Hasil `resolve` beberapa kunci untuk dokumen bertanggal `tanggal` (`saat_tanggal`: TTTT-BB-HH = akhir hari WIB,
    TTTT-BB = akhir bulan WIB, datetime apa adanya, kosong = sekarang), sekali muat.

    Kunci `bertanggal` dibaca PADA tanggal itu (perubahan sesudahnya tidak mengubah dokumen lebih lama, juga bila
    dihitung ulang); kunci tidak bertanggal dibaca SEKARANG — riwayatnya tidak dijamin (lapisan lama tidak bertanggal),
    jadi angkanya sama dengan pembaca tanpa tanggal."""
    ctx = ctx or {}
    keys = list(dict.fromkeys(keys))
    at = saat_tanggal(tanggal)
    sekarang = datetime.now(timezone.utc)
    pre = await _muat_sekali(keys, ctx, legacy)
    return {k: await resolve(k, ctx, at=at if registry.require(k).get("bertanggal") else sekarang, preloaded=pre)
            for k in keys}


async def nilai_pada(key: str, ctx: Optional[Dict[str, Any]] = None, tanggal: Any = None) -> Any:
    """Nilai satu kunci untuk dokumen bertanggal `tanggal` (lihat `nilai_pada_banyak`)."""
    return (await nilai_pada_banyak([key], ctx, tanggal))[key]["value"]


async def timpa_bertanggal(doc: Dict[str, Any], legacy_scope: str, ctx: Optional[Dict[str, Any]] = None,
                           tanggal: Any = None, *, legacy: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """G3-B (4d) — pembaca dokumen lama (`get_effective_settings`, `get_hr_settings`): jalur kunci BERTANGGAL yang ada
    di `doc` ditimpa nilai resolver pada `tanggal` (kunci bertanggal tidak diproyeksikan ke `system_settings`, jadi
    tanpa ini dokumen lama memuat nilai awal yang basi). Jalur yang tidak ada di `doc` tidak ditambahkan. Mengubah
    `doc` di tempat dan mengembalikannya."""
    entries = [e for e in registry.all_entries()
               if e.get("bertanggal") and e.get("status") == "active" and e["legacy_scope"] == legacy_scope
               and _dig(doc, e["legacy_path"]) is not _MISSING]
    if not entries:
        return doc
    hasil = await nilai_pada_banyak([e["key"] for e in entries], ctx, tanggal, legacy=legacy)
    for e in entries:
        _put(doc, e["legacy_path"], hasil[e["key"]]["value"])
    return doc


async def resolve_group(group_id: Optional[str] = None, ctx: Optional[Dict[str, Any]] = None,
                        term: str = "", entries: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Nilai efektif untuk sekumpulan setting (satu grup / hasil pencarian) — hemat query. `entries` = butir registri yang
    sudah dipilih pemanggil (G7-L6: beberapa kelompok atau satu tema sekaligus).

    KF-T4 — tiap butir juga memuat sub-judul (`section`), tema lintas kelompok (`themes`), isi daftar (`items`,
    `ordered`), rujukan master (`ref`, `ref_options`), layar pengubah lain (`edit_at`), izin pengubah + nama modulnya
    (`permission`, `permission_label`), dan `never_changed` (belum pernah diubah: tanpa baris riwayat dan nilai =
    bawaan). `group_id` boleh id kelompok lama (`GROUP_ALIASES`)."""
    if entries is None:
        entries = registry.search(term) if term else (
            registry.by_group(group_id) if group_id else registry.all_entries())
    if not entries:
        return []
    keys = [e["key"] for e in entries]
    ctx = ctx or {}
    scopes_needed = {e["legacy_scope"] for e in entries}
    pre: Dict[str, Any] = {"rows": await _stored_rows(keys, ctx)}
    for sc in scopes_needed:
        pre[f"legacy:{sc}"] = await _legacy_doc(sc)
    ent_id = ctx.get("entity_id") or ""
    if ent_id and ent_id != "all":
        pre[f"legacy:{ent_id}"] = await _legacy_doc(ent_id)
    pernah = set(await db[COLL].distinct("key", {"key": {"$in": keys}}))   # KF-T4 — `never_changed`
    refs: Dict[str, List[Dict[str, Any]]] = {}
    for e in entries:
        if e.get("ref") and e["ref"] not in refs:
            refs[e["ref"]] = await ref_options(e["ref"], ent_id)
    peran = role_options() if any(e.get("items") == "roles" or any(c.get("ref") == "role" for c in e.get("columns") or [])
                                  for e in entries) else []

    out: List[Dict[str, Any]] = []
    at = datetime.now(timezone.utc)
    for e in entries:
        res = await resolve(e["key"], ctx, at=at, preloaded=pre)
        out.append({**{k: e[k] for k in (
            "key", "group", "label", "help", "impact", "example", "type", "default",
            "min", "max", "step", "options", "unit", "scopes", "consumers",
            "risk", "requires_reason", "status", "not_used_reason", "simulate", "related",
            "row_shape", "columns", "editable", "bertanggal",
            # KF-T4 — sub-judul, isi daftar, rujukan, layar lain, format nilai, izin pengubah
            "section", "items", "ordered", "lengkap", "ref", "edit_at", "value_format", "permission",
            # G7-L6 — kalimat pengganti angka 0 dan tanda risiko di daftar
            "zero_label", "tanda_risiko")},
            "themes": registry.themes_for(e["key"]),
            "permission_label": permission_label(e),
            # KF-T4 — pilihan editor: rujukan master (`ref`) atau daftar peran (`items: "roles"`, kolom ber-`ref: "role"`).
            "ref_options": refs.get(e.get("ref") or "", []) if e.get("ref") else (
                peran if e.get("items") == "roles" else []),
            "role_options": peran if any(c.get("ref") == "role" for c in e.get("columns") or []) else [],
            "never_changed": e["key"] not in pernah and res["stored_value"] == e["default"],
            "value": res["value"], "source_layer": res["source_layer"],
            "source_label": res["source_label"], "scheduled": res["scheduled"],
            # KF-T3 — nilai tersimpan + penimpa (null bila tidak ditimpa): kartu menulis siapa yang menimpa.
            "stored_value": res["stored_value"], "overridden_by": res["overridden_by"],
            "is_default": res["source_layer"] == "code_default",
            # Tinjauan akhir G3 (B-I1) — sejak kapan nilai yang sedang menang berlaku ("" = nilai awal/tanpa tanggal)
            "effective_from": _berlaku_pemenang(res)})
    return out


def _berlaku_pemenang(res: Dict[str, Any]) -> str:
    for lay in res.get("explain") or []:
        if lay.get("winner"):
            return str(lay.get("effective_from") or "")
    return ""


def permission_label(entry: Dict[str, Any]) -> str:
    """KF-T4 — nama modul akses pemilik izin pengubah (`access_modules.MODULE_CATALOG`), untuk kalimat kartu terkunci."""
    resource = (entry.get("permission") or ["settings", "manage"])[0]
    try:
        from access_modules import MODULE_CATALOG
    except Exception:   # noqa: BLE001
        return resource
    for m in MODULE_CATALOG:
        if resource in (m.get("resources") or []):
            return m.get("label", resource)
    return resource


def role_options() -> List[Dict[str, Any]]:
    """KF-T4 — id peran yang dikenal (bawaan + kustom terdaftar) berlabel nama peran, untuk kotak centang daftar peran."""
    from role_registry import role_ids, role_label
    return [{"value": rid, "label": role_label(rid)} for rid in role_ids()]


# ── KF-T4 (KF-UX-18) — pilihan untuk kunci teks yang merujuk master ─────────────────────────────────────────────────
async def ref_options(ref: str, entity_id: str = "") -> List[Dict[str, Any]]:
    """Pilihan untuk kunci ber-`ref`: `[{value, label}]`.

    `payment_term` → baris efektif master Syarat Bayar PT itu (kode · nama) · `uom` → master satuan (`uoms`; nilai =
    kata satuan pertama, mis. "meter") · `department` → nama unit organisasi SDM yang dicocokkan
    `notification_audience._users_in_division`."""
    ent = entity_id if entity_id and entity_id != "all" else ""
    if ref == "payment_term":
        from services import entity_master_service as ems
        rows = await ems.effective_rows("payment-terms", ent)
        out = [{"value": r.get("code"), "label": f"{r.get('code')} · {r.get('name') or r.get('code')}"}
               for r in rows if r.get("code")]
        return sorted(out, key=lambda o: str(o["value"]))
    if ref == "uom":
        rows = await db.uoms.find({}, {"_id": 0, "code": 1, "name": 1, "aliases": 1, "status": 1}).to_list(500)
        out = []
        for r in rows:
            if r.get("status") not in (None, "", "active"):
                continue
            kata = (r.get("aliases") or [str(r.get("name") or r.get("code") or "").lower()])[0]
            out.append({"value": kata, "label": str(r.get("name") or kata),
                        "match": sorted({str(x).lower() for x in [r.get("code"), r.get("name"), *(r.get("aliases") or [])]
                                         if x})})
        return sorted(out, key=lambda o: o["label"])
    if ref == "department":
        from services.notification_audience import _ORG_COLL
        q: Dict[str, Any] = {"entity_id": ent} if ent else {}
        rows = await db[_ORG_COLL].find(q, {"_id": 0, "name": 1}).to_list(500)
        names = sorted({str(r.get("name") or "").strip() for r in rows if str(r.get("name") or "").strip()})
        return [{"value": n, "label": n} for n in names]
    return []


async def _check_ref(entry: Dict[str, Any], value: Any, entity_id: str) -> None:
    """Nilai kunci ber-`ref` harus ada di pilihannya (kosong hanya bila bawaannya kosong)."""
    teks = str(value or "").strip()
    if not teks:
        if str(entry.get("default") or "").strip():
            raise ConfigWriteError(f"'{entry['label']}' wajib dipilih.")
        return
    opsi = await ref_options(entry["ref"], entity_id)
    cocok = {str(o["value"]).lower() for o in opsi}
    for o in opsi:
        cocok |= set(o.get("match") or [])
    if teks.lower() not in cocok:
        daftar = ", ".join(str(o["label"]) for o in opsi[:12]) or "belum ada"
        raise ConfigWriteError(f"'{entry['label']}': butir '{teks}' tidak dikenal. Pilihan: {daftar}.")


async def entity_overrides(items: List[Dict[str, Any]], entity_ids: List[str]) -> List[Dict[str, Any]]:
    """KF-T4 (KF-UX-09) — cakupan grup: tiap butir mendapat `entity_overrides` = PT (di antara `entity_ids`) yang punya
    nilai sendiri untuk kunci itu: `[{entity_id, entity_label, value}]`."""
    keys = [it["key"] for it in items]
    ids = [e for e in dict.fromkeys(entity_ids or []) if e and e != "all"]
    nama = {d["id"]: (d.get("short_name") or d.get("legal_name") or d.get("name") or d["id"])
            async for d in db.business_entities.find({"id": {"$in": ids}},
                                                     {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1, "name": 1})}
    per_key: Dict[str, List[Dict[str, Any]]] = {k: [] for k in keys}
    entries = [registry.require(k) for k in keys]
    at = datetime.now(timezone.utc)
    for eid in ids:
        ctx = {"entity_id": eid}
        pre: Dict[str, Any] = {"rows": await _stored_rows(keys, ctx)}
        for sc in {e["legacy_scope"] for e in entries}:
            pre[f"legacy:{sc}"] = await _legacy_doc(sc)
        pre[f"legacy:{eid}"] = await _legacy_doc(eid)
        for e in entries:
            if "entity" not in (e.get("scopes") or []):
                continue
            res = await resolve(e["key"], ctx, at=at, preloaded=pre)
            if res["source_layer"] in ("entity", "legacy_entity"):
                per_key[e["key"]].append({"entity_id": eid, "entity_label": nama.get(eid, eid),
                                          "value": res["stored_value"]})
    for it in items:
        it["entity_overrides"] = per_key.get(it["key"], [])
    return items


# ── tulis (append-only) ─────────────────────────────────────────────────────
class ConfigWriteError(ValueError):
    """Nilai/scope tidak sah — pesan siap tampil ke user (Bahasa Indonesia)."""


#: KF-T4 — sasaran lapisan untuk pesan "Pilih … dulu." (tanpa id lapisan).
SASARAN = {"entity": "PT", "location": "PT dan lokasi", "customer": "pelanggan", "supplier": "pemasok",
           "product": "produk",
           "document": "dokumen"}
#: KF-T4 (KF-12) — alasan bawaan "kembalikan"/"cabut" untuk kunci yang tidak wajib beralasan.
ALASAN_BAWAAN_RESET = "Dikembalikan ke nilai bawaan sistem"
ALASAN_BAWAAN_CLEAR = "Kembali mengikuti nilai grup"


def alasan_wajib(entry: Dict[str, Any]) -> str:
    return f"'{entry['label']}' berisiko tinggi — alasan wajib diisi."


async def tersimpan_kini(key: str, scope_type: str = "global", scope_id: str = "",
                         ctx: Optional[Dict[str, Any]] = None) -> Tuple[Any, Dict[str, Any]]:
    """(nilai tersimpan sekarang, perubahan terakhirnya `{changed_by, changed_by_id, changed_at}`) — pembanding `dilihat` (P1-C)."""
    hasil = await resolve(key, {**(ctx or {}), **_ctx_for(scope_type, scope_id)})
    lapisan = [{"scope_type": scope_type, "scope_id": scope_id}]
    if scope_type in ("global", "entity"):   # lapisan PT tanpa nilai sendiri menampilkan nilai grup
        nilai = hasil["stored_value"]
        lapisan.append({"scope_type": "global"})
    else:
        nilai = next((x["value"] for x in hasil["explain"] if x["layer"] == scope_type and x["present"]), None)
    akhir = await db[COLL].find_one({"key": key, "$or": lapisan, "applied_at": {"$ne": ""}, "cancelled_at": {"$exists": False}},
                                    {"_id": 0, "changed_by": 1, "changed_by_id": 1, "changed_at": 1}, sort=[("changed_at", -1)])
    return nilai, akhir or {}


async def set_value(key: str, value: Any, *, scope_type: str = "global", scope_id: str = "",
                    actor: str = "system", actor_id: str = "", reason: str = "",
                    effective_from: str = "", ctx: Optional[Dict[str, Any]] = None,
                    approved_by: str = "") -> Dict[str, Any]:
    """Simpan perubahan sebagai baris BARU (append-only) + proyeksikan ke penyimpanan lama."""
    entry = registry.require(key)
    if entry["status"] != "active":
        raise ConfigWriteError(
            f"'{entry['label']}' tidak dipakai sistem saat ini — {entry['not_used_reason']}")
    if scope_type not in entry["scopes"]:
        # KF-T5 — pesan tanpa istilah "level"/id lapisan: "“{label}” tidak bisa dibedakan per pelanggan."
        raise ConfigWriteError(f"“{entry['label']}” tidak bisa dibedakan {PER_LAPISAN.get(scope_type, scope_type)}.")
    if scope_type != "global" and not scope_id:
        raise ConfigWriteError(f"Pilih {SASARAN.get(scope_type, 'sasarannya')} dulu.")
    if scope_type == "location" and urai_lokasi(scope_id) == ("", ""):   # G3-B (4e) — pasangan PT|lokasi
        raise ConfigWriteError("Pilih PT dan lokasi dulu.")
    if entry["requires_reason"] and not (reason or "").strip():
        raise ConfigWriteError(alasan_wajib(entry))
    try:
        clean = registry.coerce(entry, value)
        if key == "approval.extra_levels":   # KP-T3 — isi jenjang tambahan: peran dikenal, nilai minimal ≥ 0
            from services.config_service import validate_extra_levels
            validate_extra_levels(clean)
        from services.reminder_policy import periksa_nilai   # KP-T7 — penerima/rantai/peran/hari/nomor PIC pengingat
        clean = periksa_nilai(key, clean)
        from services import commission_rules   # KA-1 — pita/aturan sumber/jenjang pengali komisi
        if key in commission_rules.PRICE_KEYS + commission_rules.ACH_KEYS:
            clean = commission_rules.periksa_nilai(key, clean)
        if key == "tax.pemicu_faktur":   # TX-T2 (K-32) — pilihan "uang muka" terdaftar tetapi belum bisa dipakai (H4)
            from services.tax_config_service import periksa_pemicu_faktur
            clean = periksa_pemicu_faktur(clean)
    except ValueError as exc:
        raise ConfigWriteError(str(exc)) from exc
    if entry.get("ref"):   # KF-T4 — rujukan master harus ada di pilihannya (PT sasaran bila lapisan PT)
        await _check_ref(entry, clean, scope_id if scope_type == "entity" else (ctx or {}).get("entity_id", ""))

    eff = (effective_from or "").strip() or _iso_now()
    if _as_dt(eff) is None:
        raise ConfigWriteError("Tanggal 'berlaku sejak' tidak valid (pakai format ISO).")
    if key == "inventory.mode_adaptasi" and clean:   # G1-I — ditahan sesudah saldo awal persediaan PT itu dicatat
        from services.adaptasi_service import periksa_nyala
        try:
            await periksa_nyala([scope_id], terjadwal=_as_dt(eff) > datetime.now(timezone.utc))
        except ValueError as exc:
            raise ConfigWriteError(str(exc)) from exc

    from services import varian_pemasok_service as vps
    if key == vps.SAKELAR and clean:   # VP-2 — ditahan selama PT itu masih punya artikel berkode panjang
        try:
            await vps.periksa_nyala([scope_id] if scope_type == "entity" else None, terjadwal=_as_dt(eff) > datetime.now(timezone.utc))
        except ValueError as exc:
            raise ConfigWriteError(str(exc)) from exc

    prev = await resolve(key, {**(ctx or {}), **_ctx_for(scope_type, scope_id)})
    # Tinjauan akhir G3 (B-I1) — kunci bertanggal: nilai yang berlaku PADA tanggal berlaku baris ini sebelum ditulis
    # (isian tampilan riwayat "dari"). `prev_value` tetap = nilai tersimpan sekarang (dipakai `_nilai_awal`, C1).
    pada_tanggal: Dict[str, Any] = {}
    if entry.get("bertanggal"):
        pada_tanggal = {"nilai_pada_tanggal": (await resolve(key, {**(ctx or {}), **_ctx_for(scope_type, scope_id)},
                                                             at=_as_dt(eff)))["stored_value"]}
    row = {
        "id": new_id("cfgv"),
        "key": key,
        "scope_type": scope_type,
        "scope_id": scope_id,
        "value": clean,
        "prev_value": prev["stored_value"],   # KF-T3 — riwayat = perubahan nilai TERSIMPAN (bukan nilai penimpa)
        "prev_source_layer": prev["source_layer"],
        "effective_from": eff,
        "effective_to": "",
        "reason": (reason or "").strip(),
        "changed_by": actor,
        "changed_by_id": actor_id,
        "approved_by": approved_by,
        "risk": entry["risk"],
        "changed_at": _iso_now(),
        "created_at": _iso_now(),
        "applied_at": "",
        **pada_tanggal,
    }
    await db[COLL].insert_one(dict(row))
    if _is_due(row, datetime.now(timezone.utc)):
        await _project(entry, scope_type, scope_id, clean, actor)
        await db[COLL].update_one({"id": row["id"]}, {"$set": {"applied_at": _iso_now()}})
        row["applied_at"] = row["changed_at"]
    else:
        _catat_jadwal(_as_dt(eff))           # KF-T3 — `ensure_due_applied` tahu kapan harus menerapkan
    baca_sekali.lupakan()
    row.pop("_id", None)
    return row


# ── Tinjauan akhir G3 (B-I1) — tulisan "berlaku sejak X" ke tanggal sebelum baris lain di lapisan yang sama ─────────
#: Baris bertanggal berarti "berlaku sejak X sampai baris berikutnya di lapisan itu". Tulisan mundur ke X < T, sementara
#: sudah ada baris yang berlaku sejak T, hanya mengisi X … sebelum T; sejak T nilai lama tetap menang. Dulu dialog, pesan
#: simpan, dan riwayat menyebut nilai "berubah" — kini server menyebut rentang sebenarnya.
_MIN_DT = datetime.min.replace(tzinfo=timezone.utc)


async def titik_ubah_lapisan(key: str, scope_type: str = "global", scope_id: str = "") -> List[Dict[str, Any]]:
    """Titik ubah SATU lapisan (kunci × lapisan × sasaran), urut saat berlaku: satu titik per `effective_from` (tulisan
    yang dicatat terakhir menang, sama dengan `_pick_effective`). Jadwal yang dibatalkan diabaikan. → `[{id,
    effective_from, value, cleared, terjadwal}]`."""
    q: Dict[str, Any] = {"key": key, "scope_type": scope_type}
    if scope_type != "global":
        q["scope_id"] = scope_id or ""
    rows = [r async for r in db[COLL].find(q, {"_id": 0}) if not r.get("cancelled_at")]
    rows.sort(key=urutan_baris)
    per_saat: Dict[datetime, Dict[str, Any]] = {}
    for r in rows:
        per_saat[_as_dt(r.get("effective_from")) or _MIN_DT] = r
    now = datetime.now(timezone.utc)
    return [{"id": r.get("id", ""), "effective_from": r.get("effective_from") or "",
             "value": None if r.get("cleared") else r.get("value"), "cleared": bool(r.get("cleared")),
             "terjadwal": saat > now} for saat, r in sorted(per_saat.items(), key=lambda kv: kv[0])]


def berlaku_sampai(sesudah: List[Dict[str, Any]], nilai: Any) -> Optional[Dict[str, Any]]:
    """Titik ubah pertama sesudah tulisan yang MENGGANTI nilainya (nilai lain / dicabut) — batas akhir berlakunya
    tulisan itu; None = berlaku terus sampai ada perubahan baru."""
    for t in sesudah:
        if t["cleared"] or t["value"] != nilai:
            return t
    return None


async def pratinjau_tulisan(key: str, *, scope_type: str = "global", scope_id: str = "", effective_from: str = "",
                            ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Sebelum menulis "berlaku sejak X" di satu lapisan: `dari` = nilai tersimpan yang berlaku PADA X (bukan nilai
    sekarang), `tertutup_sesudah` = titik ubah lapisan itu SESUDAH X (sudah berlaku maupun terjadwal). Dialog layar
    memakai keduanya untuk memperingatkan bahwa tulisan baru hanya berlaku sampai titik pertama yang nilainya lain."""
    eff = (effective_from or "").strip() or _iso_now()
    at = _as_dt(eff)
    if at is None:
        raise ConfigWriteError("Tanggal 'berlaku sejak' tidak valid (pakai format ISO).")
    konteks = {**(ctx or {}), **_ctx_for(scope_type, scope_id)}
    dari = (await resolve(key, konteks, at=at))["stored_value"]
    sesudah = [t for t in await titik_ubah_lapisan(key, scope_type, scope_id)
               if (_as_dt(t["effective_from"]) or _MIN_DT) > at]
    return {"key": key, "scope_type": scope_type, "scope_id": scope_id, "effective_from": eff, "dari": dari,
            "tertutup_sesudah": sesudah}


async def rentang_tulisan(row: Dict[str, Any]) -> Dict[str, Any]:
    """Sesudah menulis: titik ubah lapisan yang sama SESUDAH tanggal berlaku baris ini + batas berlakunya
    (`berlaku_sampai`). Dipanggil router sesudah SEMUA butir satu permintaan tersimpan ("Berlakukan juga sejak …")."""
    at = _as_dt(row.get("effective_from")) or _MIN_DT
    sesudah = [t for t in await titik_ubah_lapisan(row["key"], row.get("scope_type") or "global",
                                                   row.get("scope_id") or "")
               if t["id"] != row.get("id") and (_as_dt(t["effective_from"]) or _MIN_DT) > at]
    return {"tertutup_sesudah": sesudah,
            "berlaku_sampai": None if row.get("cleared") else berlaku_sampai(sesudah, row.get("value"))}


def _ctx_for(scope_type: str, scope_id: str) -> Dict[str, Any]:
    if scope_type == "location":   # G3-B (4e) — "<PT>|<lokasi>" → konteks PT + lokasi
        ent, loc = urai_lokasi(scope_id)
        return {"entity_id": ent, "location_id": loc} if ent else {}
    field = CTX_FIELD.get(scope_type)
    return {field: scope_id} if field and scope_id else {}


async def _project(entry: Dict[str, Any], scope_type: str, scope_id: str,
                   value: Any, actor: str) -> None:
    """Tuliskan nilai ke `system_settings` supaya mesin lama langsung ikut berubah.

    Hanya level `global` & `entity` yang punya padanan di penyimpanan lama. Level
    lain (customer/supplier/product/document) HANYA dibaca lewat resolver — karena itu
    registry hanya mengizinkan level tersebut untuk kunci yang mesinnya sudah memakai resolver.

    PK-46 — kunci `bertanggal` TIDAK diproyeksikan: penyimpanan lama tidak bertanggal, sehingga nilai baru yang
    diproyeksikan akan ikut terbaca untuk tanggal lampau. Pembacanya memakai `resolve(key, ctx, at=…)`.
    """
    if entry.get("bertanggal"):
        return
    if scope_type == "global":
        target_scope = entry["legacy_scope"]
    elif scope_type == "entity":
        if entry["legacy_scope"] != "global":
            # FASE E-4 (E4.5) — dokumen setelan operasional (`hr`/`uom`/`lot`/
            # `receiving`/`makloon`) tidak punya varian per badan usaha di
            # penyimpanan lama, jadi TIDAK ada yang bisa diproyeksikan. Override
            # badan usaha tetap berlaku karena pembacanya memakai
            # `entity_overlay()` di atas nilai globalnya.
            return
        target_scope = scope_id
    else:
        return
    await db.system_settings.update_one(
        {"scope": target_scope},
        {"$set": {entry["legacy_path"]: value, "updated_at": _iso_now(), "updated_by": actor},
         "$setOnInsert": {"id": new_id("set"), "scope": target_scope, "created_at": _iso_now()}},
        upsert=True,
    )


async def clear_layer(key: str, *, scope_type: str, scope_id: str = "",
                      actor: str = "system", actor_id: str = "",
                      reason: str = "") -> Dict[str, Any]:
    """FASE E-4 (E4.6) — KOSONGKAN satu lapisan: "Kembalikan ke global".

    Bedanya dengan `values/reset`: `reset` MENULIS nilai bawaan kode pada lapisan ini
    (jadi lapisannya tetap ada dan tetap menang), sementara fungsi ini MENCABUT
    lapisannya sehingga nilai kembali diwarisi dari lapisan yang lebih umum
    (badan usaha → global → bawaan sistem). Itulah yang sebenarnya diminta pengguna
    ketika menekan "kembalikan ke global"; membedakannya mencegah nilai global yang
    sudah disesuaikan pemilik tertimpa angka bawaan kode.

    Tetap append-only: yang ditulis adalah baris NISAN (`cleared: True`), jadi
    riwayat "pernah diatur X lalu dicabut" tidak hilang.
    """
    entry = registry.require(key)
    if scope_type not in WRITABLE_LAYERS:
        raise ConfigWriteError("Nilai ini tidak bisa dicabut.")
    if scope_type == "global":
        raise ConfigWriteError(
            "Aturan grup tidak punya nilai di atasnya untuk diikuti. "
            "Pakai 'Pakai nilai bawaan sistem' bila ingin kembali ke nilai awal sistem.")
    if not scope_id or (scope_type == "location" and urai_lokasi(scope_id) == ("", "")):
        raise ConfigWriteError(f"Pilih {SASARAN.get(scope_type, 'sasarannya')} dulu.")
    # KF-T4 (KF-12) — kunci berisiko tinggi: mencabut nilai khusus juga perubahan, alasannya wajib (tanpa alasan otomatis).
    if entry["requires_reason"] and not (reason or "").strip():
        raise ConfigWriteError(alasan_wajib(entry))

    prev = await resolve(key, _ctx_for(scope_type, scope_id))
    row = {
        "id": new_id("cfgv"), "key": key,
        "scope_type": scope_type, "scope_id": scope_id,
        "value": None, "cleared": True,
        "prev_value": prev["stored_value"], "prev_source_layer": prev["source_layer"],   # KF-T3 — nilai tersimpan
        "effective_from": _iso_now(), "effective_to": "",
        "reason": (reason or "").strip() or ALASAN_BAWAAN_CLEAR,
        "changed_by": actor, "changed_by_id": actor_id, "approved_by": "",
        "risk": entry["risk"], "changed_at": _iso_now(), "created_at": _iso_now(),
        "applied_at": _iso_now(),
    }
    await db[COLL].insert_one(dict(row))
    # Bersihkan juga proyeksi di penyimpanan lama, kalau ada — kalau tidak, mesin
    # lama akan tetap membaca angka yang sudah dicabut (bug senyap).
    # G3-B (4d) — kecuali kunci bertanggal: nilai lama = nilai awal (riwayat sebelum dicabut), tidak dihapus; nisan di
    # atas yang mencabutnya mulai hari ini.
    if scope_type == "entity" and entry["legacy_scope"] == "global" and not entry.get("bertanggal"):
        await db.system_settings.update_one(
            {"scope": scope_id}, {"$unset": {entry["legacy_path"]: ""}})
        # Jangan tinggalkan CANGKANG KOSONG. `$unset` membuang nilainya tetapi baris
        # `system_settings` per badan usaha tetap ada — tanpa satu pun setelan di
        # dalamnya. Baris hampa itu tak mengubah perilaku (pembaca jatuh ke global),
        # tetapi ia BERTAMBAH permanen setiap kali sebuah override dicabut: layar
        # Pusat Pengaturan menampilkan "ada override untuk PT ini" yang isinya nol,
        # dan INV-GATE-01 memerah `system_settings +N` pada gate yang menjalankan
        # alur cabut-override (terukur 2026-08-24: +4 pada satu gate --full).
        # "Kembalikan ke global" karena itu berarti barisnya IKUT hilang.
        sisa = await db.system_settings.find_one({"scope": scope_id})
        if sisa is not None:
            META = {"_id", "id", "scope", "created_at", "updated_at", "updated_by"}
            # `$unset` pada jalur bersarang (mis. `ar.denda_rate_pct_per_month`)
            # meninggalkan INDUKNYA sebagai wadah kosong (`ar: {}`) — jadi "kosong"
            # harus dinilai dari ISI, bukan dari ada/tidaknya kunci.
            kosong = [k for k, v in sisa.items()
                      if k not in META and v in ({}, None, "")]
            isi = [k for k, v in sisa.items()
                   if k not in META and v not in ({}, None, "")]
            if not isi:
                await db.system_settings.delete_one({"_id": sisa["_id"]})
            elif kosong:
                await db.system_settings.update_one(
                    {"_id": sisa["_id"]}, {"$unset": {k: "" for k in kosong}})
    baca_sekali.lupakan()
    row.pop("_id", None)
    after = await resolve(key, _ctx_for(scope_type, scope_id))
    row["value_now"] = after["value"]
    row["source_layer_now"] = after["source_layer"]
    row["source_label_now"] = after["source_label"]
    return row


def _put(doc: Dict[str, Any], path: str, value: Any) -> None:
    """Tulis nilai ke dot-path (membuat sub-dict bila perlu)."""
    parts = path.split(".")
    cur = doc
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


async def entity_overlay(legacy_scope: str, entity_id: str) -> Dict[str, Any]:
    """FASE E-4 (E4.5) — HANYA nilai yang benar-benar ditimpa satu badan usaha.

    Dokumen setelan operasional (`system_settings{scope:"hr"|"uom"|"lot"|"receiving"|
    "makloon"}`) dulu **hanya bisa global**: BPJS, presisi satuan, ketatnya nomor lot,
    toleransi makloon — satu nilai memaksa seluruh grup. Padahal PT Kain Suka Cita
    (PKP, karyawan tetap) dan CV Kanda Suka (non-PKP, borongan) memang berbeda.

    Fungsi ini mengembalikan dokumen bersarang berisi **hanya** kunci yang lapisan
    pemenangnya = badan usaha. Sengaja tidak mengembalikan seluruh nilai efektif:
    dengan begitu pemanggil cukup menimpa dokumen globalnya (`deep_merge`) dan
    perilaku lama tetap identik bila belum ada override sama sekali — nol risiko
    regresi untuk badan usaha yang tidak mengatur apa pun.
    """
    ent = (entity_id or "").strip()
    if not ent or ent == "all":
        return {}
    entries = [e for e in registry.all_entries()
               if e.get("legacy_scope") == legacy_scope and "entity" in e.get("scopes", [])]
    if not entries:
        return {}
    keys = [e["key"] for e in entries]
    ctx = {"entity_id": ent}
    pre: Dict[str, Any] = {"rows": await _stored_rows(keys, ctx)}
    pre[f"legacy:{legacy_scope}"] = await _legacy_doc(legacy_scope)
    pre[f"legacy:{ent}"] = await _legacy_doc(ent)
    at = datetime.now(timezone.utc)
    out: Dict[str, Any] = {}
    for e in entries:
        res = await resolve(e["key"], ctx, at=at, preloaded=pre)
        if res["source_layer"] in ("entity", "legacy_entity"):
            _put(out, e["legacy_path"], res["value"])
    return out


async def apply_due_values() -> Dict[str, int]:
    """Terapkan perubahan berjadwal yang sudah jatuh tempo (idempotent).

    Dipanggil oleh `ensure_due_applied` (pembaca lama), job penjadwal `config_apply_due`, dan saat membaca Pusat
    Pengaturan, sehingga nilai "berlaku sejak" otomatis aktif tanpa intervensi manual. KF-T3 — baris yang dibatalkan
    dilewati; `applied_at` diisi bersyarat (sekali saja, juga bila dua pemanggil berjalan bersamaan).
    """
    now = datetime.now(timezone.utc)
    applied = 0
    cur = db[COLL].find({"applied_at": ""}, {"_id": 0})
    pending: List[Dict[str, Any]] = [r async for r in cur if not r.get("cancelled_at") and _is_due(r, now)]
    pending.sort(key=urutan_baris)
    for row in pending:
        entry = registry.get(row["key"])
        if not entry:
            continue
        await _project(entry, row["scope_type"], row.get("scope_id", ""),
                       row["value"], row.get("changed_by", "scheduler"))
        res = await db[COLL].update_one({"id": row["id"], "applied_at": "", "cancelled_at": {"$exists": False}},
                                        {"$set": {"applied_at": _iso_now()}})
        if getattr(res, "modified_count", 1):
            applied += 1
    if pending:
        baca_sekali.lupakan()
    await _muat_jadwal()
    return {"applied": applied, "pending": len(pending) - applied}


# ── KF-T3 (KF-09) — jadwal diterapkan begitu jatuh tempo ────────────────────────────────────────────────────────────
#: Cache memori proses: waktu jatuh tempo terdekat dari baris `applied_at == ""` tanpa `cancelled_at`.
#: `{}` = belum dimuat; `{"dimuat": True, "berikut": None}` = tidak ada jadwal tertunda (nol kueri).
#: ASUMSI (unit KF-T3): satu proses server; proses lain baru segar saat job lima menit berjalan.
_JATUH_TEMPO: Dict[str, Any] = {}


async def _muat_jadwal() -> None:
    berikut: Optional[datetime] = None
    async for r in db[COLL].find({"applied_at": ""}, {"_id": 0, "key": 1, "effective_from": 1, "cancelled_at": 1}):
        if r.get("cancelled_at") or not registry.get(r.get("key", "")):
            continue                         # baris kunci yang sudah tidak terdaftar tidak pernah diterapkan
        t = _as_dt(r.get("effective_from")) or datetime.min.replace(tzinfo=timezone.utc)
        if berikut is None or t < berikut:
            berikut = t
    _JATUH_TEMPO.clear()
    _JATUH_TEMPO.update({"dimuat": True, "berikut": berikut})


def _catat_jadwal(t: Optional[datetime]) -> None:
    """`set_value` berjadwal: majukan waktu jatuh tempo terdekat bila cache sudah dimuat."""
    if not _JATUH_TEMPO.get("dimuat") or t is None:
        return
    cur = _JATUH_TEMPO.get("berikut")
    if cur is None or t < cur:
        _JATUH_TEMPO["berikut"] = t


def _lupakan_jadwal() -> None:
    """Pembatalan jadwal: cache dihitung ulang pada pembacaan berikutnya."""
    _JATUH_TEMPO.clear()


async def ensure_due_applied() -> Dict[str, int]:
    """Terapkan jadwal yang sudah jatuh tempo SEBELUM pembaca lama membaca `system_settings`.

    Dipanggil baris pertama `config_service.get_global_settings()` dan `policy_settings()`. Tanpa jadwal tertunda
    biayanya nol kueri (sesudah pemuatan pertama)."""
    if not _JATUH_TEMPO.get("dimuat"):
        await _muat_jadwal()
    berikut = _JATUH_TEMPO.get("berikut")
    if berikut is None or datetime.now(timezone.utc) < berikut:
        return {"applied": 0, "pending": 0}
    return await apply_due_values()


async def job_config_apply_due() -> Dict[str, Any]:
    """Job penjadwal `config_apply_due` (setiap 5 menit) — jaring pengaman untuk proses lain / baris tanpa pembaca."""
    res = await apply_due_values()
    return {**res, "scanned": res["applied"] + res["pending"],
            "detail": f"{res['applied']} perubahan pengaturan diterapkan"}


class ScheduleError(ValueError):
    """KF-T3 — pembatalan jadwal ditolak; `status` = kode HTTP, pesan siap tampil."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


async def scheduled_row(row_id: str) -> Dict[str, Any]:
    row = await db[COLL].find_one({"id": row_id}, {"_id": 0}) if row_id else None
    if not row or not registry.get(row.get("key", "")):
        raise ScheduleError(404, "Jadwal perubahan tidak ditemukan.")
    return row


async def cancel_scheduled(row_id: str, *, actor: str = "system", actor_id: str = "",
                           reason: str = "") -> Dict[str, Any]:
    """Batalkan satu baris berjadwal yang belum berlaku. Nilai yang berlaku sekarang tidak berubah."""
    row = await scheduled_row(row_id)
    entry = registry.require(row["key"])
    if row.get("cancelled_at"):
        raise ScheduleError(409, "Jadwal ini sudah dibatalkan.")
    sudah = ("Perubahan ini sudah berlaku, jadi tidak bisa dibatalkan. Simpan nilai baru bila ingin mengubahnya.")
    if row.get("applied_at") or _is_due(row, datetime.now(timezone.utc)):
        raise ScheduleError(409, sudah)
    alasan = (reason or "").strip()
    if entry["requires_reason"] and not alasan:
        raise ScheduleError(400, "Alasan pembatalan wajib diisi.")
    tanda = {"cancelled_at": _iso_now(), "cancelled_by": actor, "cancelled_by_id": actor_id, "cancel_reason": alasan}
    res = await db[COLL].update_one(
        {"id": row_id, "applied_at": "", "cancelled_at": {"$exists": False}}, {"$set": tanda})
    if not getattr(res, "modified_count", 1):
        now = await db[COLL].find_one({"id": row_id}, {"_id": 0}) or {}
        raise ScheduleError(409, "Jadwal ini sudah dibatalkan." if now.get("cancelled_at") else sudah)
    _lupakan_jadwal()
    baca_sekali.lupakan()
    return {**row, **tanda}


def _awal_hari_wib(tanggal: str, tambah_hari: int = 0) -> str:
    """'YYYY-MM-DD' (tanggal WIB) → awal hari itu dalam ISO UTC, bentuk yang sama dengan `changed_at` (`now_iso`)."""
    from datetime import date, timedelta
    try:
        d = date.fromisoformat(str(tanggal).strip()[:10]) + timedelta(days=tambah_hari)
    except ValueError as exc:
        raise ConfigWriteError("Tanggal saringan riwayat tidak valid (pakai tahun-bulan-tanggal).") from exc
    awal = datetime(d.year, d.month, d.day, tzinfo=timezone(timedelta(hours=7)))
    return awal.astimezone(timezone.utc).isoformat()


async def history(key: str = "", scope_type: str = "", scope_id: str = "",
                  limit: int = 100, *, keys: Optional[List[str]] = None, changed_by: str = "",
                  date_from: str = "", date_to: str = "", offset: int = 0) -> Tuple[List[Dict[str, Any]], int]:
    """Riwayat perubahan (terbaru dulu): siapa, kapan, dari→ke, alasan.

    KF-T4 (KF-UX-19) — saringan kelompok (`keys` = kunci kelompok itu), orang (`changed_by`, sebagian nama), rentang
    tanggal (`date_from`/`date_to`, YYYY-MM-DD, WIB tidak diubah: dibandingkan dengan awalan `changed_at`) dan halaman
    (`offset`). Mengembalikan `(baris, total sebelum dipotong halaman)`."""
    import re as _re
    q: Dict[str, Any] = {}
    if key:
        q["key"] = key
    elif keys is not None:
        q["key"] = {"$in": list(keys)}
    if scope_type:
        q["scope_type"] = scope_type
    if scope_id:
        q["scope_id"] = scope_id
    if changed_by.strip():
        q["changed_by"] = {"$regex": _re.escape(changed_by.strip()), "$options": "i"}
    rentang: Dict[str, Any] = {}
    if date_from.strip():
        rentang["$gte"] = _awal_hari_wib(date_from)
    if date_to.strip():
        rentang["$lt"] = _awal_hari_wib(date_to, tambah_hari=1)
    if rentang:
        q["changed_at"] = rentang
    total = await db[COLL].count_documents(q)
    rows = await (db[COLL].find(q, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).skip(max(int(offset), 0)).limit(int(limit))
                  .to_list(int(limit)))
    for r in rows:
        e = registry.get(r["key"])
        r["label"] = e["label"] if e else r["key"]
        r["group"] = e["group"] if e else ""
        r["section"] = e["section"] if e else ""
        r["unit"] = e["unit"] if e else ""
        # KF-T4 — layar memformat nilai riwayat seperti di kartu (label pilihan, rupiah, satuan).
        r["type"] = e["type"] if e else ""
        r["options"] = e["options"] if e else []
        r["cancelled"] = bool(r.get("cancelled_at"))      # KF-T3 — jadwal yang dibatalkan tetap tercatat
        r["scheduled"] = not r["cancelled"] and not _is_due(r, datetime.now(timezone.utc))
    await _rentang_riwayat(rows)
    return rows, total


async def _rentang_riwayat(rows: List[Dict[str, Any]]) -> None:
    """Tinjauan akhir G3 (B-I1) — baris riwayat kunci bertanggal membawa `bertanggal`, `berlaku_sampai` (titik ubah
    pertama sesudahnya yang nilainya lain, dihitung dari baris lapisan SEKARANG) dan `tertimpa` (tulisan lain bertanggal
    berlaku sama dicatat sesudahnya, jadi baris ini tidak pernah berlaku). Satu kueri per lapisan di halaman ini."""
    titik: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
    for r in rows:
        e = registry.get(r["key"])
        if not (e and e.get("bertanggal")):
            continue
        r["bertanggal"] = True
        r["berlaku_sampai"], r["tertimpa"] = None, False
        if r["cancelled"] or r.get("cleared"):
            continue
        lap = (r["key"], r.get("scope_type") or "global", r.get("scope_id") or "")
        if lap not in titik:
            titik[lap] = await titik_ubah_lapisan(*lap)
        at = _as_dt(r.get("effective_from")) or _MIN_DT
        sama = [t for t in titik[lap] if (_as_dt(t["effective_from"]) or _MIN_DT) == at]
        r["tertimpa"] = bool(sama) and sama[0]["id"] != r.get("id")
        r["berlaku_sampai"] = berlaku_sampai(
            [t for t in titik[lap] if (_as_dt(t["effective_from"]) or _MIN_DT) > at], r.get("value"))


async def ensure_indexes() -> None:
    """Index minimal untuk pembacaan resolver (idempotent, non-fatal)."""
    try:
        await db[COLL].create_index([("key", 1), ("scope_type", 1), ("scope_id", 1),
                                     ("effective_from", 1)], name="cfgv_lookup", background=True)
        await db[COLL].create_index([("applied_at", 1)], name="cfgv_pending", background=True)
        await db[COLL].create_index([("created_at", -1)], name="cfgv_recent", background=True)
    except Exception as exc:  # noqa: BLE001 — index bentrok tidak boleh menggagalkan request
        logger.warning("[ensure_indexes] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def policy_settings(legacy_scope: str, defaults: Dict[str, Any], entity_id: str = "") -> Dict[str, Any]:
    """GN-15 — SATU resolver kebijakan operasional: default → dokumen global → override badan usaha.

    Dipakai `get_settings` lot/makloon/receiving/uom (dulu empat salinan AST identik).
    Tanpa `entity_id` hasilnya = nilai global; `entity_overrides` = kunci yang ditimpa PT.
    """
    await ensure_due_applied()   # KF-T3 (KF-09) — jadwal yang jatuh tempo berlaku sebelum dokumen lama dibaca
    doc = await db.system_settings.find_one({"scope": legacy_scope}, {"_id": 0}) or {}
    out = dict(defaults)
    for key in defaults:
        if doc.get(key) is not None:
            out[key] = doc[key]
    out["updated_at"] = doc.get("updated_at", "")
    out["updated_by"] = doc.get("updated_by", "")
    if entity_id and entity_id != "all":
        ovr = await entity_overlay(legacy_scope, entity_id) or {}
        for key, val in ovr.items():
            if key in defaults:
                out[key] = val
        out["entity_id"] = entity_id
        out["entity_overrides"] = sorted(k for k in ovr if k in defaults)
    return out
