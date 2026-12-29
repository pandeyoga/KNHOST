"""L11 LN-110/LN-113 — mesin Pusat Export: validasi kolom/filter, kueri ber-scope, join to-one,
preview dan penulisan file (XLSX berpartisi / CSV) yang aman dari formula injection."""
import csv
import io
import re
import time
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

import role_registry as reg
from core_utils import COST_SAFE_ROLES, new_id, now_iso
from db import db
from dependencies import permission_matrix
from entity_scope import field_for, resolve_list_scope
from services.export_registry import DATASET_BY_ID
from services.field_visibility import ensure_product_grades, hidden_for_user, redact

CMP = {"eq", "ne", "contains", "not_contains", "starts", "gt", "gte", "lt", "lte", "in", "empty", "not_empty"}
CMP_LABEL = {"eq": "=", "ne": "≠", "contains": "berisi", "not_contains": "tidak berisi", "starts": "diawali",
             "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "in": "salah satu dari", "empty": "kosong",
             "not_empty": "tidak kosong"}
MAX_CONDITIONS, MAX_DEPTH = 40, 4
MAX_EXPORT_ROWS = 2_000_000
EXCEL_MAX_ROWS = 1_000_000
FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def _kait(path: str):
    """ADAPTASI P2 — kait dataset bernama `modul:fungsi` (registry tetap data murni & bisa diserialisasi)."""
    import importlib
    mod, _, fn = path.partition(":")
    return getattr(importlib.import_module(mod), fn)


def _err(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


async def _perms(user: Dict[str, Any]) -> Dict[str, List[str]]:
    return (await permission_matrix()).get(user.get("role"), {}) or {}


def _has(perms: Dict[str, List[str]], perm: Any) -> bool:
    """`perm` = satu izin (sumber daya, aksi), atau daftar izin: salah satunya cukup."""
    if not perm:
        return True
    if isinstance(perm, list):
        return any(_has(perms, p) for p in perm)
    acts = perms.get(perm[0], []) or []
    return perm[1] in acts or "*" in acts


def _col_denied(col: Dict[str, Any], user, perms, hidden) -> Optional[str]:
    if col.get("vis") and col["vis"] in hidden:
        return f"Atribut {col['vis']} disembunyikan untuk peran Anda"
    if col.get("cost") and (user.get("role") or "") not in COST_SAFE_ROLES:   # PR-T2 — pemegang `costing.view`
        return "Kolom biaya (HPP) hanya untuk admin/manajer"
    if col.get("perm") and not _has(perms, col["perm"]):
        return f"Butuh izin {' atau '.join('.'.join(p) for p in (col['perm'] if isinstance(col['perm'], list) else [col['perm']]))}"
    return None


#: FIX-4 (K-B4-07 · K-B3b-04) — peran yang izin Pusat Export-nya dibatasi ke daftar putih dataset (petugas gudang:
#: dataset gudang yang izin lihatnya ia punya; bukan penjualan/keuangan/SDM atau riwayat nilai roll).
def _role_whitelist(role: Optional[str]) -> Optional[frozenset]:
    from services.export_registry_wms import WAREHOUSE_ROLE_DATASETS
    return WAREHOUSE_ROLE_DATASETS if reg.category_of(role) == "gudang" else None   # PR-T4 — kategori kerja


async def dataset_access(user: Dict[str, Any], ds: Dict[str, Any]) -> Optional[str]:
    perms = await _perms(user)
    if not _has(perms, ds["perm"]):
        return f"Butuh izin {ds['perm'][0]}.{ds['perm'][1]}"
    allowed_ids = _role_whitelist(user.get("role"))
    if allowed_ids is not None and ds["id"] not in allowed_ids:
        return "Peran petugas gudang hanya boleh mengunduh dataset gudang"
    if ds.get("vis") and ds["vis"] in await hidden_for_user(user):
        return f"Atribut {ds['vis']} disembunyikan untuk peran Anda"
    return None


async def resolve_columns(user: Dict[str, Any], ds: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Kolom yang boleh dipakai user (dasar + relasi) dan daftar kolom yang ditolak beserta alasan."""
    perms, hidden = await _perms(user), await hidden_for_user(user)
    allowed, denied = [], []
    for c in ds["columns"]:
        why = _col_denied(c, user, perms, hidden)
        row = {**c, "source": "base", "perm": None}
        (denied if why else allowed).append({**row, "reason": why} if why else row)
    for j in ds.get("joins", []):
        jdeny = None if _has(perms, j.get("perm")) else f"Butuh izin {j['perm'][0]}.{j['perm'][1]}"
        for c in j["fields"]:
            why = jdeny or _col_denied(c, user, perms, hidden)
            row = {**c, "key": f"{j['id']}.{c['key']}", "label": c["label"], "source": j["id"],
                   "source_label": j["label"], "filterable": False, "perm": None}
            (denied if why else allowed).append({**row, "reason": why} if why else row)
    return allowed, denied


def _all_keys(ds: Dict[str, Any]) -> set:
    return {c["key"] for c in ds["columns"]} | {f"{j['id']}.{c['key']}" for j in ds.get("joins", []) for c in j["fields"]}


_ORDER_TYPE_LABEL = {"regular": "Reguler", "sample": "Sampel"}


def enum_label(enum: Optional[str], v: Any) -> Any:
    """G5-14 — label Indonesia untuk nilai kode (peta status bersama `pdf_engine.status_label`)."""
    if not enum or v is None or v == "":
        return v
    if enum.startswith("domain:"):        # G1-C — label dari registri enum domain (sama dengan layar)
        from domain_registry import label_of
        return label_of(enum[7:], str(v))
    from services.pdf_engine import status_label
    s = str(v)
    if enum == "order_type":
        return _ORDER_TYPE_LABEL.get(s, status_label(s))
    if enum == "stage_legacy":            # "Reserved"/"Shipped" (huruf besar, Inggris) → peta status
        return status_label(s.strip().lower().replace(" ", "_"))
    return status_label(s, payment=(enum == "payment_status"))


def _enum_codes(col: Dict[str, Any], v: Any) -> List[str]:
    """Filter boleh berisi LABEL ("Dikirim") — dipetakan balik ke SEMUA kode berlabel itu (dispatched + shipped).
    Kosong = nilai sudah berupa kode / tak dikenali (dipakai apa adanya)."""
    enum = col.get("enum")
    if not enum or not isinstance(v, str) or not v.strip():
        return []
    if enum.startswith("domain:"):
        from domain_registry import enum_items
        return [k for x in enum_items(enum[7:]) if str(x["label"]).lower() == v.strip().lower()
                for k in (x["value"], *(x.get("lama") or ()))]
    from services.pdf_engine import DOC_STATUS_LABEL, PAYMENT_STATUS_LABEL
    pool = {**DOC_STATUS_LABEL, **PAYMENT_STATUS_LABEL, **_ORDER_TYPE_LABEL}
    want = v.strip().lower()
    if want in pool:
        return []
    return [code for code in pool if str(enum_label(enum, code)).lower() == want]


def _coerce(col: Dict[str, Any], v: Any) -> Any:
    t = col["type"]
    if t in ("number", "money"):
        try:
            return float(v)
        except (TypeError, ValueError):
            raise _err(422, "FILTER_VALUE", f"Nilai “{v}” untuk {col['label']} harus angka")
    if t == "bool":
        return v in (True, "true", "1", 1, "ya", "Ya")
    return str(v if v is not None else "")


def compile_filter(node: Optional[Dict[str, Any]], cols: Dict[str, Dict[str, Any]], depth: int = 0,
                   counter: Optional[List[int]] = None) -> Optional[Dict[str, Any]]:
    if not node:
        return None
    counter = counter if counter is not None else [0]
    if depth > MAX_DEPTH:
        raise _err(422, "FILTER_TOO_DEEP", f"Kurung filter maksimal {MAX_DEPTH} tingkat")
    if "items" in node:
        op = node.get("op", "and")
        if op not in ("and", "or"):
            raise _err(422, "FILTER_OP", "Operator grup harus DAN/ATAU")
        parts = [p for p in (compile_filter(i, cols, depth + 1, counter) for i in node.get("items") or []) if p]
        if not parts:
            return None
        return parts[0] if len(parts) == 1 else {f"${op}": parts}
    counter[0] += 1
    if counter[0] > MAX_CONDITIONS:
        raise _err(422, "FILTER_TOO_MANY", f"Maksimal {MAX_CONDITIONS} kondisi")
    key, cmp, val = node.get("field"), node.get("cmp", "eq"), node.get("value")
    col = cols.get(key)
    if not col:
        raise _err(403, "FIELD_NOT_ALLOWED", f"Kolom filter “{key}” tidak tersedia untuk Anda", fields=[key])
    if col.get("hook"):   # ADAPTASI P2 — kolom isian kait baris (tampilan), bukan field kueri
        raise _err(422, "FILTER_HOOK", f"Kolom tampilan “{col['label']}” tidak bisa disaring — pakai kolom saringannya")
    if not col.get("filterable", True):
        raise _err(422, "FILTER_JOIN", f"Filter hanya untuk kolom dataset utama, bukan relasi ({col['label']})")
    if cmp not in CMP:
        raise _err(422, "FILTER_CMP", f"Pembanding “{cmp}” tidak dikenal")
    p = col["path"]
    if cmp == "empty":
        return {p: {"$in": [None, ""]}}
    if cmp == "not_empty":
        return {p: {"$nin": [None, ""]}}
    if cmp in ("contains", "not_contains", "starts"):
        rx = ("^" if cmp == "starts" else "") + re.escape(str(val or ""))
        cond = {"$regex": rx, "$options": "i"}
        return {p: {"$not": re.compile(re.escape(str(val or "")), re.I)}} if cmp == "not_contains" else {p: cond}
    if cmp == "in":
        vals = val if isinstance(val, list) else [x.strip() for x in str(val or "").split(",") if x.strip()]
        return {p: {"$in": [c for x in vals for c in (_enum_codes(col, x) or [_coerce(col, x)])]}}
    codes = _enum_codes(col, val)
    if codes and cmp in ("eq", "ne"):
        return {p: {"$in" if cmp == "eq" else "$nin": codes}}
    v = _coerce(col, val)
    return {p: v} if cmp == "eq" else {p: {f"${cmp}": v}}


def describe_filter(node: Optional[Dict[str, Any]], labels: Dict[str, str], top: bool = True) -> str:
    if not node:
        return "(tanpa filter)" if top else ""
    if "items" in node:
        parts = [s for s in (describe_filter(i, labels, False) for i in node.get("items") or []) if s]
        joined = f" {'DAN' if node.get('op', 'and') == 'and' else 'ATAU'} ".join(parts)
        return joined if top or len(parts) < 2 else f"({joined})"
    cmp = node.get("cmp", "eq")
    val = "" if cmp in ("empty", "not_empty") else f" “{node.get('value')}”"
    return f"{labels.get(node.get('field'), node.get('field'))} {CMP_LABEL.get(cmp, cmp)}{val}"


def _date_bounds(col: Dict[str, Any], dfrom: str, dto: str) -> Dict[str, str]:
    """Batas inklusif berbasis tanggal WIB (UTC+7). Kolom datetime tersimpan ISO UTC."""
    out: Dict[str, str] = {}
    try:
        f = date.fromisoformat(dfrom) if dfrom else None
        t = date.fromisoformat(dto) if dto else None
    except ValueError:
        raise _err(422, "DATE_FORMAT", "Format tanggal harus YYYY-MM-DD")
    if f and t and f > t:
        raise _err(422, "DATE_RANGE", "Tanggal awal setelah tanggal akhir")
    if col["type"] == "datetime":
        if f:
            out["$gte"] = f"{(f - timedelta(days=1)).isoformat()}T17:00:00"
        if t:
            out["$lt"] = f"{t.isoformat()}T17:00:00"
    else:
        if f:
            out["$gte"] = f.isoformat()
        if t:
            out["$lt"] = (t + timedelta(days=1)).isoformat()
    return out


async def _owner_clause(ds: Dict[str, Any], user: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Baris "milik pelaku" = aturan yang SAMA dengan daftar layarnya (`services/pemilik_dokumen.py`, G1-C)."""
    from services import pemilik_dokumen
    try:
        return await pemilik_dokumen.klausa_dataset(ds, user)
    except LookupError:
        raise _err(403, "OWNER_SCOPE_MISSING", f"Data “{ds['label']}” belum bisa diunduh oleh peran yang hanya melihat "
                                               "datanya sendiri. Minta Admin mengunduhnya.")


async def build_plan(spec: Dict[str, Any], user: Dict[str, Any], ctx) -> Dict[str, Any]:
    ds = DATASET_BY_ID.get(spec.get("dataset") or "")
    if not ds:
        raise _err(404, "DATASET_UNKNOWN", "Dataset tidak dikenal")
    why = await dataset_access(user, ds)
    if why:
        raise _err(403, "DATASET_NOT_ALLOWED", f"Dataset “{ds['label']}” tidak boleh Anda akses: {why}")
    allowed, denied = await resolve_columns(user, ds)
    by_key = {c["key"]: c for c in allowed}
    # GUDANG-1 (U08) — dari menu gudang, harga pokok tidak ikut kecuali kolomnya diminta sendiri di Pusat Export
    tanpa_hpp = getattr(ctx, "gudang_tampil", None) is not None
    keys = list(dict.fromkeys(spec.get("columns") or [c["key"] for c in allowed if c["source"] == "base" and c.get("default", True)
                                                       and not (tanpa_hpp and c.get("cost"))]))
    known = _all_keys(ds)
    unknown = [k for k in keys if k not in known]
    if unknown:
        raise _err(422, "FIELD_UNKNOWN", f"Kolom tidak dikenal: {', '.join(unknown)}", fields=unknown)
    blocked = [k for k in keys if k not in by_key]
    if blocked:
        raise _err(403, "FIELD_NOT_ALLOWED", "Kolom tidak diizinkan untuk peran Anda", fields=blocked)
    if not keys:
        raise _err(422, "NO_COLUMNS", "Pilih minimal satu kolom")
    base_cols = {k: c for k, c in by_key.items() if c["source"] == "base"}
    # G3-C (P8: kolom tetap ada, nominalnya dibintangi) — kolom uang kelompok tersembunyi: isi "••••", dan tidak boleh
    # dipakai saring/urut/kelompok (urutan & hasil saringan membocorkan peringkat/nilai; 07 §3.2-4).
    nominal_cols = await _kolom_tersamar(user, ds, list(by_key.values()))
    if nominal_cols:
        def _tolak(keys_):
            bad = [k for k in keys_ if k in nominal_cols]
            if bad:
                raise _err(403, "FIELD_NOT_ALLOWED", "Kolom bernilai uang tersamar untuk peran Anda tidak bisa "
                           "dipakai menyaring, mengurutkan, atau mengelompokkan.", fields=bad)
        _tolak(_filter_keys(spec.get("filter")))
        _tolak([s_.get("key") for s_ in spec.get("sort") or []])
        _tolak(spec.get("group_by") or [])
    post = compile_filter(spec.get("filter"), base_cols)
    pre, location_text = await _scope_clause(ds, spec, ctx)
    ands = [pre] if pre else []
    screen_text, cari_ds = "", ds
    if spec.get("screen_filter"):   # G1-C — saringan layar yang dihitung server (kueri yang sama dengan daftarnya)
        from services import saringan_layar
        try:
            layar = await saringan_layar.bangun(ds["id"], str(spec["screen_filter"]), user, ctx)
        except KeyError:
            raise _err(422, "SCREEN_FILTER", "Saringan layar ini belum bisa diikuti berkas unduhan. Kosongkan saringannya "
                                             "atau unduh dari Pusat Export.")
        if layar["query"]:
            ands.append(layar["query"])
        screen_text = layar["text"]
        cari_ds = {**ds, "search_fields": layar.get("search_fields") or ds.get("search_fields")}
    search, search_text = await _search_clause(cari_ds, spec.get("search"), {"$and": list(ands)} if ands else {}, user)
    if search:
        ands.append(search)
    owner = await _owner_clause(ds, user)
    if owner:
        ands.append(owner)
    from services.pemilik_dokumen import klausa_barang   # G1-C — pagar lini & barang eksklusif = daftar layarnya
    barang = await klausa_barang(ds["collection"], user)
    if barang:
        ands.append(barang)
    dkey = spec.get("date_field")
    date_label = ""
    if dkey and (spec.get("date_from") or spec.get("date_to")):
        dcol = next((d for d in ds["date_fields"] if d["key"] == dkey), None)
        if not dcol:
            raise _err(422, "DATE_FIELD", "Basis tanggal tidak tersedia pada dataset ini")
        bounds = _date_bounds(dcol, spec.get("date_from") or "", spec.get("date_to") or "")   # validasi format & urutan
        # ADAPTASI P2 — basis tanggal dengan klausa sendiri (`match` = `modul:fungsi(dari, sampai)`), mis. tanggal buku
        # mutasi = `book_date`, data lama `timestamp` (SATU klausa dengan layar Laporan Mutasi).
        ands.append(_kait(dcol["match"])(spec.get("date_from") or "", spec.get("date_to") or "") if dcol.get("match")
                    else {dcol["path"]: bounds})
        date_label = f"{dcol['label']}: {spec.get('date_from') or '…'} s/d {spec.get('date_to') or '…'} (WIB, inklusif)"
    sort = []
    for s in spec.get("sort") or []:
        col = base_cols.get(s.get("key"))
        if not col or col.get("hook"):   # kolom isian kait baris tidak ada di kueri → tidak bisa jadi urutan
            raise _err(403, "FIELD_NOT_ALLOWED", f"Kolom urut “{s.get('key')}” tidak tersedia", fields=[s.get("key")])
        sort.append((col["path"], -1 if s.get("dir") == "desc" else 1))
    labels = {c["key"]: c["label"] for c in allowed}
    pipeline: List[Dict[str, Any]] = []
    if ds.get("tambahan") and (baris := await _kait(ds["tambahan"])()):   # STOK-1 — baris hitungan yang belum punya dokumen; ikut saringan yang sama
        pipeline.append({"$unionWith": {"pipeline": [{"$documents": baris}]}})
    if ands:
        pipeline.append({"$match": {"$and": ands} if len(ands) > 1 else ands[0]})
    if ds.get("unwind"):
        pipeline.append({"$unwind": {"path": f"${ds['unwind']}", "includeArrayIndex": "_line",
                                     "preserveNullAndEmptyArrays": bool(ds.get("unwind_preserve"))}})
    for tahap in ds.get("stages") or []:   # `{"$kait": "modul:fungsi"}` = tahap yang isinya baru diketahui saat dijalankan (mis. kode akun PT)
        pipeline += await _kait(tahap["$kait"])() if "$kait" in tahap else [tahap]
    if post:
        pipeline.append({"$match": post})
    sort_doc = {p: d for p, d in sort}
    sort_doc.setdefault(ds["key"], 1)
    if ds.get("unwind"):
        sort_doc.setdefault("_line", 1)
    cols = [by_key[k] for k in keys]
    group = None
    if spec.get("group_by"):
        cols, group = _group_plan(ds, spec["group_by"], cols, base_cols)
    return {"ds": ds, "columns": cols, "group": group, "pipeline": pipeline, "sort": sort_doc, "hidden": await hidden_for_user(user),
            "nominal_cols": sorted(nominal_cols), "user": user,
            "filter_text": " · ".join(t for t in (
                screen_text, describe_filter(spec.get("filter"), labels) if spec.get("filter") or not (search_text or screen_text) else "",
                search_text) if t), "date_text": date_label or "(semua tanggal)",
            "sort_text": ", ".join(f"{labels.get(s.get('key'))} {'↓' if s.get('dir') == 'desc' else '↑'}"
                                   for s in spec.get("sort") or []) or "(bawaan: kunci dataset)",
            "entity_ids": [ctx.saring_pt] if getattr(ctx, "saring_pt", "") else list(ctx.allowed_entity_ids if spec.get("entity_scope") in ("all", "work") or ctx.view_all
                               else [ctx.active_entity_id]),
            "location_text": location_text,
            "denied": [{"key": d["key"], "label": d["label"], "reason": d["reason"]} for d in denied]}


async def _scope_clause(ds: Dict[str, Any], spec: Dict[str, Any], ctx) -> Tuple[Dict[str, Any], str]:
    """Cakupan baris export = cakupan DAFTAR sumbernya (FIX-4, K-B4-07: "ikut saringan & cakupan pengguna").

    * `entity_scope`: `active` (PT aktif, bawaan lama) · `all` (semua PT yang ditugaskan) · `work` (FIX-1 — daftar
      pekerjaan fisik: semua PT yang ditugaskan + cakupan TAMPILAN lokasi dari header `X-Location-Scope`).
    * `location_view` (opsional) — saringan tampilan lokasi juga untuk cakupan `active`/`all` (layar stok yang memakai
      `location_view=1`, keputusan FIX-1 K-I3).
    * Pagar keras petugas berpagar (`ctx.warehouse_ids`) SELALU berlaku — juga untuk koleksi yang gudangnya disimpan di
      field lain (`location_fields`) atau lewat dokumen lain (`location_clause`: SPK → tugas, pengiriman → surat jalan).
    """
    from entity_scope import resolve_work_scope
    from services import location_scope as ls
    coll = ds["collection"]
    mode = spec.get("entity_scope") or "active"
    # T-41 — dari menu Gudang & Logistik daftarnya menurut gudang di bilah atas, jadi unduhannya juga
    want_view = mode == "work" or bool(spec.get("location_view")) or getattr(ctx, "gudang_tampil", None) is not None
    view = await ls.view_for(ctx) if want_view else None
    if ds.get("shared"):
        # Koleksi tanpa pemilik PT (perangkat/lintasan gerbang) — daftar aslinya hanya bercakupan lokasi.
        pre = ls.narrow(coll, {}, getattr(ctx, "warehouse_ids", None))
    elif mode == "work":
        pre = await resolve_work_scope(coll, {}, ctx, spec.get("entity_id") or None)
    elif field_for(coll) is not None:
        pre = resolve_list_scope(coll, {}, ctx, "all" if mode == "all" else None)
    else:
        pre = ls.narrow(coll, {}, getattr(ctx, "warehouse_ids", None))
    if view is not None and mode != "work":
        pre = ls.narrow_view(coll, pre, view)
    extra: List[Dict[str, Any]] = []
    if ds.get("scope_all_field"):
        # RF-08 — dokumen ber-PT jamak (mis. opname RFID): hanya bila SELURUH PT-nya dalam cakupan pemanggil.
        from entity_scope import resolve_scope_ids
        ids = resolve_scope_ids(ctx, "all" if mode in ("all", "work") else None)
        extra.append({ds["scope_all_field"]: {"$exists": True, "$ne": [], "$not": {"$elemMatch": {"$nin": list(ids)}}}})
    loc_fields = tuple(ds.get("location_fields") or ())
    ids_hard = getattr(ctx, "warehouse_ids", None)
    ids_view = view.get("ids") if view is not None else None
    for ids in (ids_hard, ids_view):
        if ids is None:
            continue
        if loc_fields:
            ors = [{f: {"$in": list(ids)}} for f in loc_fields]
            extra.append(ors[0] if len(ors) == 1 else {"$or": ors})
        clause = ds.get("location_clause")
        if clause:
            fn = {"inspection": ls.inspection_clause, "delivery": ls.delivery_clause}[clause]
            c = await fn(list(ids))
            if c:
                extra.append(c)
    if extra:
        pre = {"$and": [p for p in [pre, *extra] if p]}
    if view is None:
        text = "Lokasi tugas Anda" if ids_hard is not None else "Semua lokasi yang boleh Anda lihat"
    else:
        text = view.get("label") or "—"
    return pre, text


async def _search_clause(ds: Dict[str, Any], text: Optional[str], dasar: Optional[Dict[str, Any]] = None,
                         user: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Dict[str, Any]], str]:
    """Kotak cari daftar → kueri yang SAMA dengan endpoint daftarnya (FIX-4). Jalur cari didefinisikan registry
    (`search_fields`), bukan klien; nama produk/gudang/PT yang tidak tersimpan di dokumen diselesaikan ke id-nya
    (`search_product_paths` / `search_warehouse_paths` / `search_entity_paths`). Teks di-escape (bukan regex mentah)."""
    text = (text or "").strip()[:100]
    if not text:
        return None, ""
    rx = {"$regex": re.escape(text), "$options": "i"}
    from services.cari_dokumen import id_barang, klausa_cari
    ors: List[Dict[str, Any]] = list((await klausa_cari(ds["collection"], dasar, text, ds.get("search_fields") or [], user)).get("$or", []))
    lookups = (("search_product_paths", "products", ("name", "sku")),
               ("search_warehouse_paths", "warehouses", ("name", "code", "city")),
               ("search_entity_paths", "business_entities", ("short_name", "legal_name")),
               ("search_trip_paths", "perjalanan_kirim", ("number",)))
    for key, coll, fields in lookups:
        paths = ds.get(key) or []
        if not paths:
            continue
        ids = await id_barang(text, actor=user) if coll == "products" else await db[coll].distinct("id", {"$or": [{f: rx} for f in fields]})
        if ids:
            ors += [{p: {"$in": ids}} for p in paths]
    if not ds.get("search_fields") and not any(ds.get(k) for k, _c, _f in lookups):
        raise _err(422, "SEARCH_UNSUPPORTED", f"Dataset “{ds['label']}” belum mendukung pencarian teks — "
                                              "kosongkan kotak cari atau pakai Pusat Export.")
    return ({"$or": ors} if ors else {"_id": {"$exists": False}}), f"Cari “{text}”"


ROWS_COL = {"key": "_rows", "label": "Jumlah baris", "type": "number", "path": "_rows", "source": "base",
            "derived": "group_count"}
#: AUD-EXP-01 — kolom TURUNAN yang ditambahkan engine (bukan kolom dataset): asal & aturan izinnya. `_rows`
#: = hitungan baris per kelompok; tidak membawa nilai kolom apa pun, jadi cukup hak atas dataset + kolom
#: pengelompokan (yang tetap diperiksa ulang saat unduh). Jangan dihapus dari pemeriksaan unduh.
DERIVED_COLUMNS = {ROWS_COL["key"]: {"origin": "group_count", "requires": "dataset"}}


def _group_plan(ds, group_by, cols, base_cols):
    """LN-111 — ringkasan per kunci: angka diagregasi (sum/avg) dari baris grain yang sama, tanpa join."""
    if len(group_by) > 3:
        raise _err(422, "GROUP_TOO_MANY", "Kelompokkan maksimal 3 kolom")
    bad = [g for g in group_by if g not in base_cols or base_cols[g].get("hook")]   # kolom kait baris: bukan kunci kueri
    if bad:
        raise _err(403, "FIELD_NOT_ALLOWED", "Kolom pengelompokan tidak tersedia", fields=bad)
    if any(c["source"] != "base" for c in cols):
        raise _err(422, "GROUP_JOIN", "Mode ringkasan hanya untuk kolom dataset utama (tanpa relasi)")
    keys = [base_cols[g] for g in group_by]
    measures = [c for c in cols if c["type"] in ("number", "money") and c["key"] not in group_by]
    agg = ds.get("agg") or {}
    measures = [c for c in measures if agg.get(c["key"]) != "none"]
    measures = [{**c, "agg": agg.get(c["key"], "sum"),
                 "label": c["label"] + (" (rata-rata, kosong diabaikan)" if agg.get(c["key"]) == "avg" else "")}
                for c in measures]
    group = {"_id": {g["key"]: f"${g['path']}" for g in keys}, "_rows": {"$sum": 1},
             **{m["key"]: {f"${m['agg']}": f"${m['path']}"} for m in measures}}
    return keys + measures + [ROWS_COL], {"stage": group, "keys": [g["key"] for g in keys]}


def _grouped(plan):
    g = plan["group"]
    return plan["pipeline"] + [{"$group": g["stage"]}]


async def count(plan: Dict[str, Any]) -> int:
    pipe = _grouped(plan) if plan.get("group") else plan["pipeline"]
    res = await db[plan["ds"]["collection"]].aggregate(pipe + [{"$count": "n"}]).to_list(1)
    return res[0]["n"] if res else 0


def _filter_keys(node: Any) -> List[str]:
    """Kunci kolom yang dirujuk pohon saringan (`{field, op, value}` / `{items: […]}`)."""
    if not isinstance(node, dict):
        return []
    out = [node["field"]] if isinstance(node.get("field"), str) else []
    for i in node.get("items") or []:
        out += _filter_keys(i)
    return out


async def _kolom_tersamar(user: Dict[str, Any], ds: Dict[str, Any], cols: List[Dict[str, Any]]) -> set:
    """G3-C — kunci kolom `money` (bukan kolom biaya `cost=True`, yang tetap ditolak `_col_denied`) milik dataset yang
    kelompok nominalnya (`nominal_registry.EKSPOR`) tersembunyi untuk pengguna; dataset bertanda `tunda` dilewati.
    G3-A — bagi yang bekerja per gudang tanda `tunda` tidak berlaku (harga jual & modal sudah diputus tertutup baginya), dan
    dataset beruang yang belum terdaftar ikut tertutup."""
    import nominal_registry as nreg
    from services.lingkup_gudang import bekerja_per_gudang
    from services.nominal import kena, tersembunyi_untuk
    uang = {c["key"] for c in cols if c.get("type") == "money" and not c.get("cost")}
    if ds.get("nominal_dok"):   # aturan layarnya per dokumen, bukan per kelompok
        from services.nominal import tertutup_per_dokumen
        return uang if await tertutup_per_dokumen(user, ds["nominal_dok"]) else set()
    ent = nreg.EKSPOR.get(ds.get("id") or "")
    gudang = bekerja_per_gudang(user)
    if not ent:
        return uang if gudang else set()
    if (ent.get("tunda") and not gudang) or not kena(ent["kelompok"], await tersembunyi_untuk(user)):
        return set()
    return uang


def _samar_baris(plan: Dict[str, Any], rows: List[Dict[str, Any]], terbuka: Optional[List[bool]] = None) -> List[Dict[str, Any]]:
    """`terbuka` = per baris, untuk dataset yang aturannya per dokumen (`_baris_terbuka`); None = semua baris disamarkan."""
    keys = set(plan.get("nominal_cols") or [])
    if not keys:
        return rows
    from nominal_registry import MASK
    return [r if terbuka and terbuka[i] else {k: (MASK if k in keys and v is not None else v) for k, v in r.items()} for i, r in enumerate(rows)]


async def _baris_terbuka(plan: Dict[str, Any], docs: List[Dict[str, Any]]) -> Optional[List[bool]]:
    """Baris yang nilainya boleh dilihat menurut aturan dokumen di layarnya (`nominal.daftar_tertutup`)."""
    jenis = plan["ds"].get("nominal_dok")
    if not jenis or not plan.get("nominal_cols"):
        return None
    from services.nominal import daftar_tertutup
    tutup = await daftar_tertutup(plan["user"], jenis, docs)
    return [str(d.get("id")) not in tutup for d in docs]


def _get(doc: Any, path: str) -> Any:
    for part in path.split("."):
        if isinstance(doc, dict):
            doc = doc.get(part)
        else:
            return None
    return doc


def _norm(col: Dict[str, Any], v: Any) -> Any:
    if v is None or v == "":
        return None
    if col["type"] in ("number", "money"):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    if col["type"] == "bool":
        return bool(v)
    if isinstance(v, list):
        return ", ".join(str(x) for x in v if not isinstance(x, (dict, list)))
    if isinstance(v, dict):
        return None
    return enum_label(col.get("enum"), str(v)) if col.get("enum") else str(v)


def _shape_grouped(plan, docs):
    keys = plan["group"]["keys"]
    rows = [{c["key"]: _norm(c, d["_id"].get(c["key"]) if c["key"] in keys else d.get(c["key"])) for c in plan["columns"]}
            for d in docs]
    rows = _samar_baris(plan, rows)   # G3-C — ringkasan Σ kolom uang tersamar ikut tersamar
    return redact(rows, plan["hidden"]) if plan["hidden"] else rows


async def _fetch_grouped(plan, skip, limit):
    keys = plan["group"]["keys"]
    pipe = _grouped(plan) + [{"$sort": {**{f"_id.{k}": 1 for k in keys}}}, {"$skip": skip}, {"$limit": limit}]
    docs = await db[plan["ds"]["collection"]].aggregate(pipe, allowDiskUse=True).to_list(limit)
    return _shape_grouped(plan, docs)


def _used_joins(plan) -> Dict[str, Dict[str, Any]]:
    joins = {j["id"]: j for j in plan["ds"].get("joins", [])}
    return {jid: joins[jid] for jid in {c["source"] for c in plan["columns"] if c["source"] != "base"}}


def _base_proj(plan) -> Dict[str, Any]:
    ds = plan["ds"]
    proj = {"_id": 0, ds["key"]: 1}
    for c in plan["columns"]:
        if c["source"] == "base":
            proj[c["path"]] = 1
    for j in _used_joins(plan).values():
        proj[j["local"]] = 1
    for path in ds.get("hook_paths") or ():   # ADAPTASI P2 — bahan kait baris (`row_hook`)
        proj[path] = 1
    return proj


async def _lookup_maps(plan, ids_by_join: Dict[str, List[Any]]) -> Dict[str, Dict[str, Dict[str, Any]]]:
    lookups: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for jid, j in _used_joins(plan).items():
        ids = ids_by_join.get(jid) or []
        fp = {"_id": 0, j["foreign"]: 1, **{f["path"]: 1 for f in j["fields"]}}
        found: List[Dict[str, Any]] = []
        for i in range(0, len(ids), 5000):
            chunk = ids[i:i + 5000]
            found += await db[j["collection"]].find({j["foreign"]: {"$in": chunk}}, fp).to_list(len(chunk) + 1)
        lookups[jid] = {str(f.get(j["foreign"])): f for f in found}
    return lookups


async def _shape(plan, docs, lookups) -> List[Dict[str, Any]]:
    joins = _used_joins(plan)
    hook = plan["ds"].get("row_hook")
    if hook and docs:
        # ADAPTASI P2 — kait baris (`modul:fungsi(docs)`): isian tampil yang sama dengan layar sumbernya (mis. asal/tujuan
        # terbaca, nomor roll, tanggal buku mutasi). Dipakai pratinjau DAN berkas (snapshot) — satu jalur.
        docs = await _kait(hook)(docs)
    rows = []
    for d in docs:
        row = {}
        for c in plan["columns"]:
            if c["source"] == "base":
                row[c["key"]] = _norm(c, _get(d, c["path"]))
            else:
                j = joins[c["source"]]
                ref = lookups[c["source"]].get(str(_get(d, j["local"]) or ""), {})
                row[c["key"]] = _norm(c, _get(ref, c["path"]))
        rows.append(row)
    rows = _samar_baris(plan, rows, await _baris_terbuka(plan, docs))   # G3-C — kolom tetap ada, nominal "••••"
    if plan["hidden"]:
        await ensure_product_grades(rows, set(plan["hidden"]))
        rows = redact(rows, plan["hidden"])
    return rows


async def fetch(plan: Dict[str, Any], skip: int, limit: int) -> List[Dict[str, Any]]:
    """Baca LIVE per halaman — untuk preview. File export memakai snapshot (`materialize`), bukan ini."""
    if plan.get("group"):
        return await _fetch_grouped(plan, skip, limit)
    ds = plan["ds"]
    pipe = plan["pipeline"] + [{"$sort": plan["sort"]}, {"$skip": skip}, {"$limit": limit}, {"$project": _base_proj(plan)}]
    docs = await db[ds["collection"]].aggregate(pipe, allowDiskUse=True).to_list(limit)
    ids = {jid: list({v for d in docs for v in [_get(d, j["local"])] if v and not isinstance(v, (dict, list))})
           for jid, j in _used_joins(plan).items()}
    return await _shape(plan, docs, await _lookup_maps(plan, ids))


# ─── AUD-EXP-02 — konsistensi export: SATU pembacaan sumber (snapshot) ──────────────────────────────────────
# Tanpa replica set (keputusan T-01) tidak ada snapshot read Mongo. Definisi konsistensi export: himpunan baris =
# hasil SATU agregasi atas sumber yang dimaterialisasi ke koleksi sementara `export_snap_<job>` (unik per dokumen
# sumber + baris unwind). File dibaca dari snapshot statis itu lewat SATU cursor terurut; jumlah baris, ringkasan &
# nilai join juga dari snapshot itu — perubahan sumber selama penulisan file (insert/hapus/ubah filter/urutan/
# nilai) tidak menggeser, menggandakan, atau mencampur versi baris. Waktu snapshot dicatat di sheet Ringkasan.
SNAP_PREFIX = "export_snap_"
QUICK_PREFIX = "exq"
#: Unduhan langsung dibatasi jumlah barisnya dan selesai jauh sebelum ini; lebih tua = prosesnya mati di tengah.
SNAP_LANGSUNG_DETIK = 3600


def _clean_proj(paths: List[str]) -> Dict[str, int]:
    """Proyeksi tanpa tabrakan jalur (`a` dan `a.b` → cukup `a`)."""
    keep: List[str] = []
    for path in sorted(set(paths), key=lambda x: (x.count("."), x)):
        if not any(path == k or path.startswith(k + ".") for k in keep):
            keep.append(path)
    return {k: 1 for k in keep}


def _snap_paths(plan) -> List[str]:
    ds = plan["ds"]
    paths = [ds["key"], *plan["sort"].keys()]
    paths += [k for k in _base_proj(plan) if k != "_id"]
    sp = plan.get("summary_plan")
    if sp:   # ringkasan dihitung dari snapshot yang sama → jalur kunci & ukurannya ikut disimpan
        paths += [c["path"] for c in sp["columns"] if c.get("source") == "base" and c["key"] != ROWS_COL["key"]]
    return paths


async def materialize(plan: Dict[str, Any], name: str) -> int:
    await db[name].drop()
    src = db[plan["ds"]["collection"]]
    if plan.get("group"):
        pipe = _grouped(plan)
    else:
        ds = plan["ds"]
        uniq: Dict[str, Any] = {"o": "$_id"}
        if ds.get("unwind"):
            uniq["l"] = "$_line"
        pipe = plan["pipeline"] + [
            {"$project": {**_clean_proj(_snap_paths(plan)), "_id": 1}},
            {"$group": {"_id": uniq, "d": {"$first": "$$ROOT"}}},   # satu versi per dokumen sumber (+ baris)
            {"$replaceRoot": {"newRoot": "$d"}}, {"$unset": "_id"}]
    await src.aggregate(pipe + [{"$out": name}], allowDiskUse=True).to_list(None)
    return await db[name].count_documents({})


def _snap_sort(plan) -> Dict[str, int]:
    return {f"_id.{k}": 1 for k in plan["group"]["keys"]} if plan.get("group") else plan["sort"]


async def _snap_batches(name: str, batch: int, plan: Dict[str, Any]):
    """Satu cursor terurut atas snapshot statis (tanpa skip/limit berulang) → tidak ada pergeseran halaman."""
    pipe: List[Dict[str, Any]] = [{"$sort": _snap_sort(plan)}]
    if not plan.get("group"):
        pipe.append({"$project": {"_id": 0}})
    chunk: List[Dict[str, Any]] = []
    async for d in db[name].aggregate(pipe, allowDiskUse=True, batchSize=batch):
        chunk.append(d)
        if len(chunk) >= batch:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


async def _snap_lookups(plan, name: str):
    """Nilai join dibaca SEKALI untuk seluruh snapshot — baris dengan kunci relasi sama memakai versi yang sama."""
    ids: Dict[str, List[Any]] = {}
    for jid, j in _used_joins(plan).items():
        vals = await db[name].aggregate([{"$group": {"_id": f"${j['local']}"}}], allowDiskUse=True).to_list(None)
        ids[jid] = [v["_id"] for v in vals if v["_id"] and not isinstance(v["_id"], (dict, list))]
    return await _lookup_maps(plan, ids)


async def _snap_summary(sp, name: str) -> List[Dict[str, Any]]:
    keys = sp["group"]["keys"]
    pipe = [{"$group": sp["group"]["stage"]}, {"$sort": {f"_id.{k}": 1 for k in keys}}]
    return _shape_grouped(sp, await db[name].aggregate(pipe, allowDiskUse=True).to_list(None))


async def sweep_snapshots() -> None:
    """Snapshot yatim (proses mati di tengah) dibuang bila job-nya tidak sedang berjalan. G5-D — unduhan langsung tidak punya
    catatan job; salinannya dibuang hanya bila sudah lebih tua dari batas, sehingga dua unduhan yang bersamaan tidak saling
    membuang."""
    kini = time.time()
    for n in await db.list_collection_names(filter={"name": {"$regex": f"^{SNAP_PREFIX}"}}):
        jid = n[len(SNAP_PREFIX):]
        if jid.startswith(QUICK_PREFIX):
            dibuat = jid.rsplit("_", 1)[-1]
            if dibuat.isdigit() and kini - int(dibuat) < SNAP_LANGSUNG_DETIK:
                continue
        else:
            job = await db.export_jobs.find_one({"id": jid}, {"_id": 0, "status": 1})
            if job and job.get("status") in ("queued", "running"):
                continue
        await db[n].drop()


def id_unduhan_langsung() -> str:
    """Id unduhan langsung = nama salinan sementaranya; waktu mulainya dibaca `sweep_snapshots`."""
    return f"{new_id(QUICK_PREFIX)}_{int(time.time())}"


def csv_cell(v: Any, id_dialect: bool = False) -> Any:
    """Satu sel CSV. Dialek `id` (FIX-4): angka berdesimal koma tanpa pemisah ribuan, boolean Ya/Tidak."""
    if v is None:
        return ""
    if not id_dialect:
        return safe_text(v)
    if isinstance(v, bool):
        return "Ya" if v else "Tidak"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else ("%.6f" % v).rstrip("0").rstrip(".").replace(".", ",")
    if isinstance(v, int):
        return str(v)
    return safe_text(v)


def safe_text(v: Any) -> Any:
    """LN-113-T03 — teks diawali karakter formula diberi apostrof agar dibaca sebagai teks."""
    if isinstance(v, str) and v.startswith(FORMULA_PREFIX):
        return "'" + v
    return v


def summary_lines(job: Dict[str, Any], plan: Dict[str, Any]) -> List[List[Any]]:
    ds = plan["ds"]
    lines = [["Dataset", ds["label"]], ["Grain", ds["grain"]], ["Kunci", ds["key"]],
             ["Dibuat", job["created_at"]], ["Oleh", f"{job['user_name']} ({job['role']})"],
             ["Badan usaha", ", ".join(plan["entity_ids"])], ["Lokasi", plan.get("location_text") or "—"],
             ["Periode", plan["date_text"]],
             ["Filter", plan["filter_text"]], ["Urutan", plan["sort_text"]],
             ["Total baris", job.get("written_rows", 0)], ["Format", job["format"].upper()]]
    if job.get("snapshot_at"):
        lines.append(["Data per", f"{job['snapshot_at']} (snapshot sekali baca; baris unik per dokumen sumber)"])
    for p in job.get("partitions") or []:
        lines.append([f"Partisi {p['sheet']}", f"baris {p['from']}–{p['to']}"])
    if plan["denied"]:
        lines.append(["Kolom tidak tersedia untuk peran ini", ", ".join(d["label"] for d in plan["denied"])])
    lines.append([])
    lines.append(["Definisi kolom", "Label", "Tipe", "Sumber"])
    for c in plan["columns"]:
        lines.append([c["key"], c["label"], c["type"], c.get("source_label") or ds["label"]])
    return lines


async def write_file(job: Dict[str, Any], plan: Dict[str, Any], path: str, rows_per_sheet: int,
                     batch: int = 2000) -> Dict[str, Any]:
    """AUD-EXP-02 — sumber dibaca SEKALI ke snapshot; file, ringkasan & join dari snapshot itu."""
    name = f"{SNAP_PREFIX}{job['id']}"
    try:
        await sweep_snapshots()
    except Exception:  # noqa: BLE001 — pembersihan oportunistik, tidak menggagalkan export
        pass
    snapshot_at = now_iso()
    try:
        await materialize(plan, name)
        grouped = bool(plan.get("group"))
        lookups = {} if grouped else await _snap_lookups(plan, name)

        async def rows_iter():
            async for docs in _snap_batches(name, batch, plan):
                yield _shape_grouped(plan, docs) if grouped else await _shape(plan, docs, lookups)

        res = await _write(job, plan, path, rows_per_sheet, rows_iter(), name, snapshot_at)
    finally:
        await db[name].drop()
    return {**res, "snapshot_at": snapshot_at}


async def _write(job, plan, path, rows_per_sheet, rows_iter, name, snapshot_at) -> Dict[str, Any]:
    cols = plan["columns"]
    header = [c["label"] for c in cols]
    written, partitions = 0, []
    if job["format"] == "csv":
        id_dialect = job.get("csv_dialect") == "id"
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            # FIX-4 — dialek "id" (tombol Unduh daftar, INV-UI-07): pemisah `;`, desimal koma, Ya/Tidak — dibuka
            # benar oleh Excel wilayah Indonesia. Pusat Export klasik tetap koma (perilaku lama; dicatat sebagai sisa).
            w = csv.writer(fh, delimiter=";" if id_dialect else ",")
            w.writerow(header)
            async for rows in rows_iter:
                for r in rows:
                    w.writerow([csv_cell(r.get(c["key"]), id_dialect) for c in cols])
                written += len(rows)
        return {"written_rows": written, "partitions": []}
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    wb = Workbook(write_only=True)
    ws, in_sheet, sheet_no = None, 0, 0

    def new_sheet():
        nonlocal ws, in_sheet, sheet_no
        sheet_no += 1
        ws = wb.create_sheet(f"Data {sheet_no}")
        ws.append(header)
        in_sheet = 0
        partitions.append({"sheet": f"Data {sheet_no}", "from": written + 1, "to": written})

    new_sheet()
    async for rows in rows_iter:
        for r in rows:
            if in_sheet >= rows_per_sheet:
                new_sheet()
            out = []
            for c in cols:
                v = r.get(c["key"])
                cell = WriteOnlyCell(ws, value=v)
                if isinstance(v, str):
                    cell.data_type = "s"
                out.append(cell)
            ws.append(out)
            in_sheet += 1
            written += 1
            partitions[-1]["to"] = written
    job = {**job, "written_rows": written, "partitions": partitions, "snapshot_at": snapshot_at}
    sp = plan.get("summary_plan")
    if sp:
        label = "+".join(c["label"] for c in sp["columns"] if c["key"] in sp["group"]["keys"])
        ws2 = wb.create_sheet(f"Ringkasan per {label}"[:31])
        ws2.append([c["label"] for c in sp["columns"]])
        for r in await _snap_summary(sp, name):
            ws2.append([WriteOnlyCell(ws2, value=r.get(c["key"])) for c in sp["columns"]])
    summary = wb.create_sheet("Ringkasan")
    for line in summary_lines(job, plan):
        cells = []
        for v in line:
            cell = WriteOnlyCell(summary, value=v)
            if isinstance(v, str):
                cell.data_type = "s"
            cells.append(cell)
        summary.append(cells)
    wb._sheets.insert(0, wb._sheets.pop())
    wb.save(path)
    return {"written_rows": written, "partitions": partitions}


def xlsx_tabel(kolom: List[str], baris: List[List[Any]], ringkasan: List[List[Any]]) -> bytes:
    """G5-D — tabel jadi (tanpa dataset) → berkas .xlsx: lembar Ringkasan dan Data. Tulisan selalu disimpan sebagai tulisan."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    wb = Workbook(write_only=True)
    for nama, isi in (("Ringkasan", ringkasan), ("Data", [kolom, *baris])):
        ws = wb.create_sheet(nama)
        for r in isi:
            sel = []
            for v in r:
                if isinstance(v, str):
                    v = ILLEGAL_CHARACTERS_RE.sub("", v)
                cell = WriteOnlyCell(ws, value=("Ya" if v else "Tidak") if isinstance(v, bool) else v)
                if isinstance(v, str):
                    cell.data_type = "s"
                sel.append(cell)
            ws.append(sel)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
