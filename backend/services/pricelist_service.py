"""F1a — Pricelist per-entitas (harga jual per-PT) dengan histori & tanggal efektif.

Model SILO multi-entity (F0): tiap entitas (PT/CV) boleh menetapkan harga jual
sendiri per produk. Bila entitas BELUM punya harga aktif untuk produk → fallback
ke harga global `products.price` (keputusan owner F1a-2a).

Koleksi: `entity_prices` (prefix `epr_`) — SCOPED via entity_id.
  {id, entity_id, product_id, sku, product_name, sell_price (per base unit),
   currency, valid_from (iso), valid_until (iso|""), is_listed, status (active|inactive),
   note, created_by, created_at, updated_at}

Resolusi (`resolve_sell_price`): di antara record aktif (status active, is_listed,
valid_from <= as_of, valid_until kosong / >= as_of) → ambil valid_from TERBESAR.
"""
import csv
import io
from typing import Any, Dict, List, Optional, Tuple

from db import db
from core_utils import new_id, now_iso, safe_doc
from services.baca_tanggal import batas_berlaku
from services import simpan_usang
from services.book_date import tanggal_buku

PREFIX = "epr"


def _norm_dt(value: Optional[str], end_of_day: bool = False) -> str:
    """Isian masa berlaku → batas hari (`baca_tanggal.batas_berlaku`). Kosong → ''; tidak terbaca → `ValueError`."""
    return batas_berlaku(value, akhir_hari=end_of_day, nama="Tanggal berlaku sampai" if end_of_day else "Tanggal berlaku dari")


# Penanda batas hari dari isian tanggal saja (`_norm_dt`, `price_approval_service.norm_until`).
_AWAL_HARI, _AKHIR_HARI = "T00:00:00+00:00", "T23:59:59+00:00"


def _hari_buku(now: str) -> str:
    try:
        return tanggal_buku(now)
    except ValueError:
        return str(now)[:10]


def belum_mulai(vf: str, now: str) -> bool:
    """`valid_from` masih di depan `now`. Isian TANGGAL saja (tersimpan `YYYY-MM-DDT00:00:00+00:00`) = berlaku mulai
    tanggal itu WIB: dibanding tanggal buku WIB `now`. Dulu dibanding stempel UTC → harga baru baru berlaku pukul
    07.00 WIB pada tanggal mulainya (pesanan pukul 00.00–07.00 WIB memakai harga lama)."""
    if not vf:
        return False
    if len(vf) == 25 and vf.endswith(_AWAL_HARI):
        return vf[:10] > _hari_buku(now)
    return vf > now


def sudah_berakhir(vu: str, now: str) -> bool:
    """`valid_until` sudah lewat pada `now`. Isian TANGGAL saja (`YYYY-MM-DDT23:59:59+00:00`) = berlaku sampai akhir
    tanggal itu WIB. Dulu dibanding stempel UTC → harga yang berakhir tanggal X masih dipakai sampai 06.59 WIB X+1."""
    if not vu:
        return False
    if len(vu) == 25 and vu.endswith(_AKHIR_HARI):
        return vu[:10] < _hari_buku(now)
    return vu < now


def effective_status(r: Dict[str, Any], now: Optional[str] = None) -> str:
    now = now or now_iso()
    if r.get("status") == "inactive":
        return "inactive"
    vf = r.get("valid_from") or ""
    vu = r.get("valid_until") or ""
    if belum_mulai(vf, now):
        return "scheduled"
    if sudah_berakhir(vu, now):
        return "expired"
    return "current"


def decorate(r: Dict[str, Any]) -> Dict[str, Any]:
    if not r:
        return r
    st = effective_status(r)
    r["effective_status"] = st
    r["is_current"] = st == "current"
    return r


def _active_candidates(records: List[Dict[str, Any]], as_of: str) -> List[Dict[str, Any]]:
    out = []
    for r in records:
        if r.get("status") == "inactive" or not r.get("is_listed", True):
            continue
        vf = r.get("valid_from") or ""
        vu = r.get("valid_until") or ""
        if belum_mulai(vf, as_of) or sudah_berakhir(vu, as_of):
            continue
        out.append(r)
    return out


def _rank(r: Dict[str, Any]) -> tuple:
    """Urutan “siapa yang menang” bila beberapa record sama-sama berlaku.

    `valid_from` saja TIDAK cukup: dua harga yang ditetapkan pada HARI yang sama
    punya `valid_from` identik (dinormalkan ke 00:00), dan `max()` lalu memilih
    sembarang — pernah membuat harga LAMA tetap dipakai setelah manajer
    memperbaiki angkanya di hari yang sama (ditemukan POC FASE E-4).
    Pemenangnya: tanggal berlaku terbaru → yang dibuat paling akhir.
    """
    return (r.get("valid_from") or "", r.get("created_at") or "", r.get("id") or "")


def pick_best(candidates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """SATU definisi “harga mana yang dipakai” untuk seluruh sistem."""
    return max(candidates, key=_rank) if candidates else None


async def resolve_sell_price(entity_id: Optional[str], product_id: str,
                             product: Optional[Dict[str, Any]] = None,
                             as_of: Optional[str] = None) -> Dict[str, Any]:
    """Harga jual efektif (per base unit) untuk (entity, product). Fallback global."""
    as_of = as_of or now_iso()
    fallback = float((product or {}).get("price", 0) or 0)
    if not entity_id or entity_id == "all":
        return {"price": fallback, "source": "global", "record_id": None}
    recs = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"}, {"_id": 0}).to_list(300)
    cand = _active_candidates(recs, as_of)
    if not cand:   # VP-3 — harga dibaca per warna: belum diisi khusus untuk versi ini → ikut versi lainnya
        return (await resolve_many(entity_id, [product_id], {product_id: product or {}}, as_of))[product_id]
    best = pick_best(cand)
    return {"price": round(float(best["sell_price"]), 2), "source": "entity",
            "record_id": best["id"], "valid_until": best.get("valid_until", "")}


async def _ikut_versi_lain(kosong: List[str], ambil: Any, as_of: str) -> Dict[str, Dict[str, Any]]:
    """VP-3 — SATU aturan harga per warna (harga PT, harga pelanggan, dan harga khusus): barang yang harganya belum diisi sendiri memakai catatan
    versi lain dari warna dan mutu yang sama, mulai dari versi bernomor terkecil. `ambil(ids)` = pembaca catatannya. Tidak ada versi lain → {}."""
    from services.versi_warna import versi_lain
    lain = await versi_lain(kosong)
    if not lain:
        return {}
    per: Dict[str, List[Dict[str, Any]]] = {}
    for r in _active_candidates(await ambil(sorted({x for xs in lain.values() for x in xs})), as_of):
        per.setdefault(r["product_id"], []).append(r)
    return {pid: pick_best(per[asal]) for pid, xs in lain.items() if (asal := next((x for x in xs if x in per), None))}


async def resolve_many(entity_id: Optional[str], product_ids: List[str],
                       products_map: Optional[Dict[str, Any]] = None,
                       as_of: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Batch resolve harga jual efektif untuk banyak produk (1 query)."""
    as_of = as_of or now_iso()
    products_map = products_map or {}
    ids = list(dict.fromkeys(product_ids))
    base = {pid: float((products_map.get(pid) or {}).get("price", 0) or 0) for pid in ids}
    if not entity_id or entity_id == "all":
        return {pid: {"price": base.get(pid, 0.0), "source": "global", "record_id": None} for pid in ids}
    recs = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": {"$in": ids}, "status": "active"}, {"_id": 0}).to_list(None)
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    for r in _active_candidates(recs, as_of):
        by_pid.setdefault(r["product_id"], []).append(r)
    ikut = await _ikut_versi_lain([pid for pid in ids if pid not in by_pid], lambda lain: db.entity_prices.find(
        {"entity_id": entity_id, "product_id": {"$in": lain}, "status": "active"}, {"_id": 0}).to_list(None), as_of)
    out: Dict[str, Dict[str, Any]] = {}
    for pid in ids:
        cand = by_pid.get(pid)
        if cand:
            best = pick_best(cand)
            out[pid] = {"price": round(float(best["sell_price"]), 2), "source": "entity", "record_id": best["id"]}
        elif pid in ikut:
            out[pid] = {"price": round(float(ikut[pid]["sell_price"]), 2), "source": "entity", "record_id": ikut[pid]["id"], "ikut_barang": ikut[pid]["product_id"]}
        else:
            out[pid] = {"price": base.get(pid, 0.0), "source": "global", "record_id": None}
    return out


async def create_price(data: Dict[str, Any], entity_id: str, actor_name: str, *, dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`dilihat` = harga PT yang tampil saat layarnya dibuka (P1-C): sudah diganti orang lain → 409. Satu penetap per barang."""
    from services.kunci_pesanan import kunci_pesanan
    eid = (data.get("entity_id") or "").strip() or entity_id
    async with kunci_pesanan(f"harga-pt:{eid}:{data.get('product_id')}", "menetapkan harga", sebutan="Harga barang ini"):
        if dilihat is not None:
            rows = await db.entity_prices.find({"entity_id": eid, "product_id": data.get("product_id"), "status": "active"}, {"_id": 0}).to_list(300)
            simpan_usang.periksa_berlaku(pick_best(_active_candidates(rows, now_iso())), dilihat)
        return await _tetapkan(data, eid, actor_name)


async def _tetapkan(data: Dict[str, Any], eid: str, actor_name: str) -> Dict[str, Any]:
    product = await db.products.find_one({"id": data.get("product_id")}, {"_id": 0})
    if not product:
        raise ValueError("Produk tidak ditemukan")
    price = round(float(data.get("sell_price") or 0), 2)
    if price <= 0:
        raise ValueError("Harga jual harus lebih dari 0")
    vfrom = _norm_dt(data.get("valid_from")) or now_iso()
    vuntil = _norm_dt(data.get("valid_until"), end_of_day=True)
    if sudah_berakhir(vuntil, vfrom):   # G2-D — isian tanggal = hari WIB
        raise ValueError("Tanggal berakhir tidak boleh sebelum tanggal mulai")
    # Auto-close record open-ended yang masih berlaku agar timeline tidak overlap.
    existing = await db.entity_prices.find(
        {"entity_id": eid, "product_id": product["id"], "status": "active"}, {"_id": 0}).to_list(300)
    for r in existing:
        rf = r.get("valid_from") or ""
        ru = r.get("valid_until") or ""
        # `<=` (bukan `<`): memperbaiki harga di HARI YANG SAMA harus menutup harga
        # sebelumnya. Dengan `<` keduanya tetap "berlaku" dan harga lama bisa menang. "Hari yang sama" = hari WIB (G2-D).
        if not belum_mulai(rf, vfrom) and not sudah_berakhir(ru, vfrom):
            await db.entity_prices.update_one(
                {"id": r["id"]}, {"$set": {"valid_until": vfrom, "updated_at": now_iso()}})
    doc = {
        "id": new_id(PREFIX), "entity_id": eid, "product_id": product["id"],
        "sku": product.get("sku", ""), "product_name": product.get("name", ""),
        "sell_price": price, "currency": "IDR",
        "valid_from": vfrom, "valid_until": vuntil,
        "is_listed": bool(data.get("is_listed", True)), "status": "active",
        "note": (data.get("note") or "").strip(),
        "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.entity_prices.insert_one(doc)
    return decorate(safe_doc(doc))


async def deactivate_price(price_id: str) -> Dict[str, Any]:
    rec = await db.entity_prices.find_one({"id": price_id}, {"_id": 0})
    if not rec:
        raise ValueError("Harga tidak ditemukan")
    await db.entity_prices.update_one(
        {"id": price_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}})
    return {"deactivated": True, "id": price_id}


async def get_record(price_id: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db.entity_prices.find_one({"id": price_id}, {"_id": 0}))


async def list_records(scope: Dict[str, Any], product_id: Optional[str] = None) -> List[Dict[str, Any]]:
    q = dict(scope or {})
    if product_id:
        q["product_id"] = product_id
    rows = await db.entity_prices.find(q, {"_id": 0}).sort(
        [("product_id", 1), ("valid_from", -1)]).to_list(None)
    return [decorate(safe_doc(r)) for r in rows]


async def barang_aktif(search: str = "", actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Kolom ringkas SEMUA barang aktif yang cocok pencarian, urut kategori lalu nama — dasar halaman, ringkasan, dan
    unduhan daftar harga. G5-D: dulu dibatasi 1.000 barang pertama, sehingga hitungan dan unduhannya ikut terpotong."""
    q: Dict[str, Any] = {"status": {"$ne": "inactive"}}
    if (search or "").strip():
        from services.katalog_service import lewat_cari
        q = await lewat_cari(q, search.strip(), actor or {})
    rows = [p async for p in db.products.find(q, {
        "_id": 0, "id": 1, "sku": 1, "name": 1, "category": 1, "base_unit": 1, "price": 1, "harga_pokok": 1})]
    rows.sort(key=lambda p: (p.get("category") or "", p.get("name") or "", p["id"]))
    return rows


async def daftar_harga(entity_id: str, *, search: str = "", actor: Optional[Dict[str, Any]] = None,
                       hanya_khusus: bool = False, skip: int = 0, limit: Optional[int] = None) -> Dict[str, Any]:
    """Satu baris per produk dengan **tiga angka + asal harga** (E4.7) → `{rows, total, summary}`.

    Kolom yang dipakai layar:
      `global_price`     harga master (dipakai semua badan usaha)
      `entity_price`     harga khusus badan usaha ini — `None` bila ikut global
      `effective_price`  yang benar-benar dipakai hari ini
      `price_source`     "entity" | "global"  → lencana asal harga di layar
      `ikut_versi`       VP-3: nomor versi warna yang harganya dipakai, bila versi ini belum diisi khusus (hanya ada bila ikut)

    Baris juga membawa **masa berlaku** record yang sedang berjalan dan jumlah
    record terjadwal, supaya pengguna tahu harga akan berubah minggu depan.

    `rows` = potongan `skip`/`limit`; `summary` dan `total` selalu atas SEMUA barang yang cocok (G5-D).
    """
    barang = await barang_aktif(search, actor)
    now = now_iso()
    by_pid: Dict[str, List[Dict[str, Any]]] = {}
    if entity_id and entity_id != "all":
        async for r in db.entity_prices.find({"entity_id": entity_id, "status": "active"}, {
                "_id": 0, "id": 1, "product_id": 1, "sell_price": 1, "valid_from": 1, "valid_until": 1, "status": 1,
                "is_listed": 1, "note": 1, "created_at": 1}):
            by_pid.setdefault(r["product_id"], []).append(r)

    ringkas = {"products": len(barang), "with_entity_price": 0, "following_global": 0, "higher_than_global": 0,
               "lower_than_global": 0, "scheduled": 0, "without_price": 0}
    berlaku: Dict[str, Dict[str, Any]] = {}
    terjadwal: Dict[str, int] = {}

    async def ambil(ids: List[str]) -> List[Dict[str, Any]]:
        return [r for i in ids for r in by_pid.get(i) or []]
    ikut = await _ikut_versi_lain([p["id"] for p in barang if not _active_candidates(by_pid.get(p["id"]) or [], now)], ambil, now) if by_pid else {}
    from services.versi_warna import nomor_versi
    versi = await nomor_versi(r["product_id"] for r in ikut.values())
    for p in barang:
        mine = by_pid.get(p["id"]) or []
        current = pick_best(_active_candidates(mine, now)) if mine else None
        glob = float(p.get("price") or 0)
        if mine:
            terjadwal[p["id"]] = sum(1 for r in mine if effective_status(r, now) == "scheduled")
            ringkas["scheduled"] += terjadwal[p["id"]]
        if current:
            berlaku[p["id"]] = current
            beda = round(float(current["sell_price"]) - glob, 2)
            ringkas["with_entity_price"] += 1
            ringkas["higher_than_global"] += beda > 0
            ringkas["lower_than_global"] += beda < 0
        ringkas["without_price"] += not (float((current or ikut.get(p["id"]) or {}).get("sell_price") or 0) or glob)
    ringkas["following_global"] = len(barang) - ringkas["with_entity_price"]

    dipilih = [p for p in barang if p["id"] in berlaku] if hanya_khusus else barang
    rows = []
    for p in dipilih[skip:None if limit is None else skip + limit]:
        glob = float(p.get("price") or 0)
        current = berlaku.get(p["id"])
        khusus = round(float(current["sell_price"]), 2) if current else None
        rows.append({
            "product_id": p["id"], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "category": p.get("category", ""), "base_unit": p.get("base_unit", "meter"),
            "global_price": glob,
            "entity_price": khusus,
            "effective_price": khusus if khusus is not None else round(float(ikut[p["id"]]["sell_price"]), 2) if p["id"] in ikut else glob,
            "price_source": "global" if khusus is None and p["id"] not in ikut else "entity",
            **({"ikut_versi": versi.get(ikut[p["id"]]["product_id"], 0)} if khusus is None and p["id"] in ikut else {}),
            "has_entity_price": khusus is not None,
            "record_id": (current or {}).get("id", ""),
            "valid_from": (current or {}).get("valid_from", ""),
            "valid_until": (current or {}).get("valid_until", ""),
            "note": (current or {}).get("note", ""),
            "scheduled_count": terjadwal.get(p["id"], 0),
            "history_count": len(by_pid.get(p["id"]) or []),
            "hpp_ref": round(float(p.get("harga_pokok") or 0), 2),
            "diff_vs_global": (round(float(current["sell_price"]) - glob, 2) if current else 0.0),
        })
    return {"rows": rows, "total": len(dipilih), "summary": ringkas}


async def remove_override(entity_id: str, product_id: str) -> Dict[str, Any]:
    """“Kembalikan ke harga global” — hentikan SEMUA harga khusus badan usaha ini
    untuk satu produk.

    Record TIDAK dihapus: dinonaktifkan, supaya riwayat harga (dan alasan pesanan
    lama memakai angka tertentu) tetap bisa dibaca.
    """
    rows = await db.entity_prices.find(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"},
        {"_id": 0}).to_list(500)
    if not rows:
        raise ValueError("Produk ini sudah memakai harga global — tidak ada yang perlu dilepas.")
    await db.entity_prices.update_many(
        {"entity_id": entity_id, "product_id": product_id, "status": "active"},
        {"$set": {"status": "inactive", "updated_at": now_iso()}})
    product = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    return {"reverted": True, "product_id": product_id, "deactivated": len(rows),
            "product_name": product.get("name", ""),
            "global_price": round(float(product.get("price", 0) or 0), 2)}


# ─── Ekspor / impor CSV (E4.7) ────────────────────────────────────────────────
CSV_HEADER = ("sku", "nama_produk", "harga_global", "harga_entitas",
              "berlaku_dari", "berlaku_sampai", "catatan")


async def export_csv(entity_id: str, only_with_price: bool = False) -> Tuple[bytes, str]:
    """CSV ber-BOM UTF-8 (Excel Windows membaca huruf Indonesia dengan benar).

    Kolom `harga_entitas` sengaja DIKOSONGKAN untuk produk yang ikut global —
    supaya file yang dikirim balik tidak diam-diam mengunci ribuan harga baru.
    """
    rows = (await daftar_harga(entity_id, hanya_khusus=only_with_price))["rows"]
    ent = await db.business_entities.find_one({"id": entity_id}, {"_id": 0}) or {}
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(list(CSV_HEADER))
    for r in rows:
        w.writerow([r["sku"], r["product_name"], f"{r['global_price']:.2f}",
                    ("" if r["entity_price"] is None else f"{r['entity_price']:.2f}"),
                    (r["valid_from"] or "")[:10], (r["valid_until"] or "")[:10],
                    r["note"] or ""])
    name = (ent.get("short_name") or ent.get("legal_name") or entity_id).replace(" ", "-").lower()
    return ("\ufeff" + buf.getvalue()).encode("utf-8"), f"harga-{name}.csv"


def parse_csv(text: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Baca CSV harga per badan usaha → baris {sku, sell_price, valid_from, ...}.

    Menerima berkas hasil ekspor sendiri (7 kolom) maupun berkas ringkas
    (`sku;harga`). Kolom harga yang KOSONG berarti “jangan diubah”, bukan nol —
    kalau tidak, sekali impor bisa menghapus seluruh harga khusus.
    """
    from services.csv_money import parse_money, sniff_delimiter
    body = (text or "").lstrip("\ufeff")
    if not body.strip():
        return [], ["Berkas kosong."]
    delim = sniff_delimiter(body.splitlines()[0])
    rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    reader = csv.reader(io.StringIO(body), delimiter=delim)
    for i, cells in enumerate(reader, start=1):
        if not cells or not any((c or "").strip() for c in cells):
            continue
        head = (cells[0] or "").strip().lower()
        if i == 1 and head in ("sku", "kode", "kode_sku"):
            continue                          # baris judul
        sku = (cells[0] or "").strip()
        if not sku:
            errors.append(f"Baris {i}: SKU kosong.")
            continue
        # Kolom harga: berkas ekspor kami = kolom ke-4 (harga_entitas);
        # berkas ringkas `sku;harga` = kolom ke-2.
        price_cell = ""
        if len(cells) >= 4 and (cells[3] or "").strip():
            price_cell = cells[3]
        elif len(cells) == 2 and (cells[1] or "").strip():
            price_cell = cells[1]
        elif len(cells) == 3 and (cells[2] or "").strip():
            price_cell = cells[2]
        if not str(price_cell).strip():
            continue                          # tanpa harga = tidak diubah
        try:
            price = parse_money(price_cell)
        except ValueError as exc:
            errors.append(f"Baris {i}: harga '{price_cell}' {exc}.")
            continue
        rows.append({"baris": i, "sku": sku, "sell_price": price,
                     "valid_from": (cells[4].strip() if len(cells) > 4 else ""),
                     "valid_until": (cells[5].strip() if len(cells) > 5 else ""),
                     "note": (cells[6].strip() if len(cells) > 6 else "")})
    return rows, errors


async def import_rows(entity_id: str, rows: List[Dict[str, Any]],
                      actor_name: str) -> Dict[str, Any]:
    """Terapkan baris impor per SKU. Tidak menghapus apa pun: record lama ditutup
    otomatis oleh `create_price` sehingga riwayat harga tetap utuh."""
    skus = [str(r.get("sku") or "").strip().upper() for r in rows if r.get("sku")]
    # KODE (Task 4) — SKU berkas lama yang sudah diganti kodenya tetap menemukan produknya lewat `kode_lama` (kode sekarang
    # menang): satu aturan `kode_produk_service.cari_per_kode`.
    from services import kode_produk_service as _kps
    by_sku = await _kps.cari_per_kode("products", "sku", skus)
    from services import impor_master as impor
    now, catat = now_iso(), impor.Catatan(impor.LABEL_HARGA, harga="sell_price")
    berjalan: Dict[str, List[Dict[str, Any]]] = {}
    async for h in db.entity_prices.find({"entity_id": entity_id, "status": "active",
                                          "product_id": {"$in": [p["id"] for p in by_sku.values()]}}, {"_id": 0}):
        berjalan.setdefault(h["product_id"], []).append(h)
    applied, errors = 0, []
    for i, r in enumerate(rows, start=1):
        sku = str(r.get("sku") or "").strip().upper()
        p = by_sku.get(sku)
        if not p:
            errors.append(f"SKU '{sku}' tidak ada di master produk — dilewati.")
            continue
        aktif = _active_candidates(berjalan.get(p["id"]) or [], now)
        kini = pick_best(aktif) if aktif else None
        try:
            ubah = impor.ubahan_harga(kini, r)
            if not ubah:   # G2-D — sama dengan yang berlaku (mis. ekspor diimpor balik): tidak membuat catatan harga baru
                catat.tetap()
                continue
            await create_price({"product_id": p["id"], "sell_price": r.get("sell_price"),
                                "valid_from": r.get("valid_from") or "",
                                "valid_until": r.get("valid_until") or "",
                                "note": r.get("note") or "impor CSV", **impor.warisan_harga(kini, r)},
                               entity_id, actor_name)
            applied += 1
            catat.ubah(r.get("baris") or i, sku, p.get("name") or "", kini or {}, ubah)
        except ValueError as exc:
            errors.append(f"Baris {r.get('baris') or i} (SKU '{sku}'): {exc}")
    return catat.ke({"applied": applied, "skipped": len(rows) - applied - catat.tidak_berubah,
                     "errors": errors[:50], "total_rows": len(rows)})
