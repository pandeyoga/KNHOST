"""P2 — Server-side pagination helpers (opt-in, backward compatible).

Kontrak paginasi (disetujui user):
    { "items": [...], "total": N, "page": p, "page_size": s, "has_more": bool }
Param query: ?page=&page_size=&q=&sort=

OPT-IN: endpoint list yang mendukung paginasi HANYA mengembalikan envelope
di atas bila query param `page` ATAU `page_size` hadir. Bila tidak, endpoint
tetap mengembalikan array telanjang (kompatibel mundur — konsumen lama & gate
`verify_api_contract` tetap aman; CHECK C sudah membaca kedua bentuk).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import Request

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 200


def is_paged(request: Request) -> bool:
    """True bila klien meminta paginasi (ada param page / page_size)."""
    qp = request.query_params
    return ("page" in qp) or ("page_size" in qp)


def get_page_params(
    request: Request,
    default_size: int = DEFAULT_PAGE_SIZE,
    max_size: int = MAX_PAGE_SIZE,
) -> Tuple[int, int, str, str]:
    """Ambil (page, page_size, q, sort) dari query string dengan aman."""
    qp = request.query_params

    def _int(name: str, dflt: int) -> int:
        try:
            return int(qp.get(name, dflt))
        except (TypeError, ValueError):
            return dflt

    page = max(1, _int("page", 1))
    page_size = _int("page_size", default_size)
    page_size = max(1, min(page_size, max_size))
    q = (qp.get("q") or "").strip()
    sort = (qp.get("sort") or "").strip()
    return page, page_size, q, sort


def parse_sort(raw: str, allowed: Iterable[str], default: Tuple[str, int] = ("created_at", -1)) -> Tuple[str, int]:
    """N2-a — parameter `?sort=` daftar → (field, arah Mongo). Bentuk: `field` (menaik), `-field` (menurun),
    `field:asc` / `field:desc`. Field di luar daftar putih `allowed` (atau kosong) → `default` — klien tidak bisa
    mengurutkan menurut field sembarang (mis. yang tak berindeks atau sensitif)."""
    s = (raw or "").strip()
    if not s:
        return default
    direction = 1
    if s.startswith("-"):
        direction, s = -1, s[1:]
    elif s.startswith("+"):
        s = s[1:]
    if ":" in s:
        s, _, d = s.partition(":")
        direction = -1 if d.strip().lower() == "desc" else 1
    s = s.strip()
    return (s, direction) if s in set(allowed) else default


def search_pattern(q: str) -> str:
    """Pola regex (tanpa opsi; selalu dipakai case-insensitive) untuk kotak cari daftar — SATU sumber untuk
    `build_search` dan pencocokan di Python (FIX-7, cari roll)."""
    q = (q or "").strip()
    # Konvensi "nomor tepat": q ber-tanda kutip ("SO-0001") → cocok PERSIS (tanpa case),
    # bukan substring — dipakai lompatan dari meja kerja agar SO-00010 tidak ikut muncul.
    if len(q) >= 3 and q[0] == q[-1] == '"':
        return f"^{re.escape(q[1:-1].strip())}$"
    return re.escape(q)


def build_search(q: str, fields: Iterable[str]) -> Dict[str, Any]:
    """Bangun filter `$or` regex case-insensitive untuk daftar field.

    Return {} bila q kosong (tidak memfilter apa pun).
    """
    q = (q or "").strip()
    fields = list(fields or [])
    if not q or not fields:
        return {}
    rx = {"$regex": search_pattern(q), "$options": "i"}
    return {"$or": [{f: rx} for f in fields]}


def merge_query(base: Dict[str, Any], extra: Dict[str, Any]) -> Dict[str, Any]:
    """Gabung dua filter Mongo dengan aman (pakai $and bila keduanya isi)."""
    if not extra:
        return base
    if not base:
        return extra
    return {"$and": [base, extra]}


def urut_pasti(urutan: Any, arah: int = -1) -> List[Tuple[str, int]]:
    """Urutan daftar berhalaman beserta pemecah serinya (`id`). Tanpa itu baris yang nilainya sama (tanggal, tanggal impor, nama) boleh
    tertukar tempat antar permintaan, jadi satu baris tampil di dua halaman dan baris lain tidak pernah tampil."""
    urut = [(urutan, arah)] if isinstance(urutan, str) else list(urutan or [])
    return urut if any(k in ("id", "_id") for k, _ in urut) else [*urut, ("id", urut[-1][1] if urut else arah)]


async def fetch_page(
    collection,
    query: Dict[str, Any],
    page: int,
    page_size: int,
    sort_field: Optional[str] = "created_at",
    sort_dir: int = -1,
    projection: Optional[Dict[str, Any]] = None,
    total: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Hitung total + ambil satu halaman (skip/limit), selalu dengan pemecah seri (`urut_pasti`). Return (items, total). `total` = sudah dihitung pemanggil dengan cara yang lebih
    murah."""
    if projection is None:
        projection = {"_id": 0}
    if total is None:
        total = await collection.count_documents(query)
    cursor = collection.find(query, projection).sort(urut_pasti(sort_field or [], sort_dir))
    cursor = cursor.skip((page - 1) * page_size).limit(page_size)
    items = await cursor.to_list(page_size)
    return items, total


def clamp_limit(value: Any, default: int, maximum: int, minimum: int = 1) -> int:
    """FIX-5 (B3b LST-03) — `limit`/`skip` dari klien: bukan angka atau di bawah `minimum` → bawaan; di atas batas →
    batas. Dulu `limit=-1` → `to_list(-1)` → 500, `limit=100000` diterima apa adanya."""
    try:
        v = int(value)
    except (TypeError, ValueError):
        return default
    if v < minimum:
        return default
    return min(v, maximum)


def window_meta(total: int, shown: int, skip: int, limit: int) -> Dict[str, Any]:
    """FIX-5 (B3b LST-01) — penanda daftar berbatas: jumlah SUNGGUHAN + apakah masih ada sisa (tidak lagi senyap)."""
    return {"total": int(total), "skip": int(skip), "limit": int(limit), "truncated": int(total) > int(skip) + int(shown)}


def window_headers(meta: Dict[str, Any]) -> Dict[str, str]:
    """Bentuk header (KN-D25, diekspos CORS) untuk endpoint yang mengembalikan array telanjang."""
    return {"X-Total-Count": str(meta["total"]), "X-Truncated": "1" if meta["truncated"] else "0"}


def envelope(items: List[Any], total: int, page: int, page_size: int) -> Dict[str, Any]:
    """Bungkus hasil sesuai kontrak paginasi."""
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "has_more": page * page_size < total,
    }


async def paged_with_counts(request: Request, collection, query: Dict[str, Any], search_fields: Iterable[str],
                            status: str = "", sort_field: str = "created_at", sort_dir: int = -1,
                            tanda: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """G7-L5 — satu halaman daftar + `counts` = jumlah per status pada saringan & pencarian yang sama (tanpa saringan
    status), supaya angka di pilihan status layar selalu sama dengan isi daftarnya.

    `tanda` = pilihan status yang bukan isi field `status`, {nama: saringannya}; ikut `counts` bila ada isinya."""
    page, page_size, q, _ = get_page_params(request)
    scope = merge_query(query, build_search(q, search_fields))
    counts = {r["_id"]: r["n"] async for r in collection.aggregate(
        [{"$match": scope}, {"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    for nama, saringan in (tanda or {}).items():
        counts[nama] = await collection.count_documents(merge_query(scope, saringan))
    pilih = (tanda or {}).get(status) or ({"status": status} if status else {})
    items, total = await fetch_page(collection, merge_query(scope, pilih), page, page_size, sort_field, sort_dir)
    return {**envelope(items, total, page, page_size), "counts": {k: v for k, v in counts.items() if k and v}}


def paginate_list(
    rows: List[Any],
    page: int,
    page_size: int,
) -> Dict[str, Any]:
    """Paginasi in-memory (untuk list yang sudah ter-enrich/di-hitung penuh).

    Dipakai bila enrichment/sort kompleks sudah dilakukan di Python dan kita
    hanya perlu memotong halaman + mengembalikan envelope.
    """
    total = len(rows)
    start = (page - 1) * page_size
    end = start + page_size
    return envelope(rows[start:end], total, page, page_size)


def halaman_baris(request: Request, rows: List[Dict[str, Any]], *, cari, status: str = "", status_dari=None) -> Dict[str, Any]:
    """Kembaran `halaman_berstatus` untuk baris yang SUDAH dihitung di Python (status turunan, isian gabungan): cari →
    hitungan per status → saringan status → potong halaman. `cari(baris)` = teks yang bisa dicari; `status_dari(baris)` =
    satu status atau beberapa (daftar), bawaan field `status`."""
    page, page_size, q, _sort = get_page_params(request)
    ambil = status_dari or (lambda r: r.get("status"))
    def daftar(r):
        v = ambil(r)
        return [str(x or "") for x in v] if isinstance(v, (list, tuple, set)) else [str(v or "")]
    if q:
        pola = re.compile(search_pattern(q), re.IGNORECASE)
        rows = [r for r in rows if any(pola.search(str(t)) for t in cari(r) if t)]
    by_status: Dict[str, int] = {}
    for r in rows:
        for s in daftar(r):
            by_status[s] = by_status.get(s, 0) + 1
    pilihan = {s.strip() for s in str(status or "").split(",") if s.strip()}
    if pilihan:
        rows = [r for r in rows if pilihan & set(daftar(r))]
    return {**paginate_list(rows, page, page_size), "by_status": by_status}


async def halaman_berstatus(
    request: Request,
    collection,
    query: Dict[str, Any],
    *,
    cari: Iterable[str],
    status: str = "",
    status_field: str = "status",
    urut: Tuple[str, int] = ("created_at", -1),
) -> Dict[str, Any]:
    """Satu halaman daftar + `by_status` (jumlah dokumen per status untuk saringan & pencarian yang SAMA; status yang
    sedang dipilih tidak ikut menyaring hitungannya). `status` boleh beberapa, dipisah koma. Dipakai daftar yang kartu
    angkanya = saringan status, supaya angka di kartu selalu sama dengan jumlah baris yang tampil sesudah kartu ditekan."""
    page, page_size, q, _sort = get_page_params(request)
    from services.cari_dokumen import saring_cari   # impor tunda: modul itu memuat berkas ini
    dasar = await saring_cari(collection.name, query, q, cari)
    by_status: Dict[str, int] = {}
    async for r in collection.aggregate([{"$match": dasar}, {"$group": {"_id": f"${status_field}", "n": {"$sum": 1}}}]):
        by_status[str(r["_id"] or "")] = r["n"]
    pilihan = [s.strip() for s in str(status or "").split(",") if s.strip()]
    saring = merge_query(dasar, {status_field: {"$in": pilihan}} if pilihan else {})
    items, total = await fetch_page(collection, saring, page, page_size, urut[0], urut[1])
    return {**envelope(items, total, page, page_size), "by_status": by_status}
