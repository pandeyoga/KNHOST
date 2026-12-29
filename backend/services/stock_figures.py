"""FIX-2 (audit 9 Nov 2026 — B3a STK-1…14/SSOT-4/DUP-1…4, B1 UI-06/07/40) — SATU layanan angka stok.

Keinginan pemilik: "user bisa melihat jelas stok dari semua bahkan multi entitas sampai barang yang akan datang, tetapi
banyaknya angka membuat pusing — angka lain muncul ketika lihat detail". Maka setiap layar menampilkan DUA angka
(LOKAL + GLOBAL), dan rinciannya dibuka saat diklik. Semua endpoint yang mengeluarkan kuantitas stok mengambil angka
dari modul ini (langsung atau lewat pembungkus lama `stock_availability`), FE hanya MENAMPILKAN.

DEFINISI (tabel lengkap: docs/audit/2026-11-09-wms-rfid/hasil/FIX-2-ANGKA-STOK.md §2)
-----------------------------------------------------------------------------------
* Gudang yang dihitung   = gudang master `active != false` dan tidak ditandai data uji (`is_test: true`).
                           Saldo yatim (gudang tak terdaftar) tidak pernah ikut.
* Tersedia (K-04)        = Σ panjang roll status `available` yang tidak diklaim perpindahan (PA), dikurangi panjang
                           yang dipesan untuk potong & reservasi — yaitu ember `available_qty` saldo yang DIBANGUN
                           ULANG DARI ROLL (`roll_service.rebuild_balance`; tahan QC/karantina/blokir/hold/MD Quality
                           = status ≠ available, jadi otomatis keluar) — DIKURANGI cadangan bahan makloon aktif
                           (`material_reservations`). FIX-9: bagian cadangan yang TERKUNCI di roll (`length_reservations`
                           bertipe makloon) sudah keluar dari ember `available_qty` lewat `rebuild_balance` — saldo
                           menandainya `makloon_locked_qty` dan angka ini memindahkannya dari "Dipesan" ke "Cadangan
                           makloon". Yang masih dialokasikan secara agregat hanya sisa BELUM terkunci (`qty −
                           locked_qty`) per produk×PT, ke gudang PT itu dengan SATU aturan: gudang bertersedia terbesar
                           dulu (aturan lama `deduct_makloon`). Rumus Tersedia tidak berubah dan tidak dobel-kurang.
                           G5-B: barang yang sudah tiba untuk pesanan yang menunggu (`hak_roll`) dihitung "Dipesan"
                           (`janji_qty`), bukan "Tersedia": pesanan lain memang tidak bisa mengambilnya.
                           PP-17: roll yang mutunya di bawah grade kode barangnya disebut terpisah (`pilih_roll`, `stok_pilih_roll`):
                           Tersedia = yang bisa dipesan TANPA memilih roll. Barangnya tetap di Stok Fisik.
                           STOK-1 (W12): yang disisihkan untuk satu toko, Barang BS, karung, roll di gudang retur, di draf perbaikan, dan
                           yang masih ditahan juga keluar, di semua layar. Aturannya satu: `keadaan_roll.sebab_bebas`.
* Tujuh kartu            = `BahanStok.kartu`; Akan datang = belum berupa roll. Tiap roll di satu kartu (`services/keadaan_roll.py`).
* Siap dijanjikan (W11)  = Tersedia + Di jalan yang belum dipesan + Akan datang dalam batas hari (`atp_policy`) − pesanan yang menunggu.
                           Satu rumus: `BahanStok.siap` / `siap_dijanjikan`; dipakai semua layar, unduhan, dan HP.
* Roll tersedia          = jumlah roll yang masih punya panjang bebas (saldo `roll_count`; roll yang terkunci penuh
                           untuk makloon tidak terhitung — FIX-9).
* LOKAL                  = Tersedia di cakupan kerja pengguna: PT aktif (mode gabungan: semua PT yang diizinkan) ∩
                           site kerja (sales: site POS tersimpan di server; gudang: lokasi tugas; selain itu: semua site,
                           atau `?site_id=`). Titik kait FIX-1: `location_scope.work_site_ids(user)` bila tersedia.
* GLOBAL                 = Tersedia benar-benar total: semua PT & semua gudang yang dihitung (agregat angka saja untuk
                           PT di luar izin — keputusan B3a #7).
* Satuan                 = satuan dasar produk; tidak pernah dijumlah lintas satuan. Urutan tampil: roll lalu panjang.
"""
import asyncio
from typing import Any, Dict, Iterable, List, Optional, Set

from db import db
from core_utils import DEFAULT_ENTITY_ID
from services import baca_sekali

EPS = 0.001

#: Ember saldo yang dibaca segmen. Ember fisiknya mengikuti `roll_service.PHYSICAL_STATUS_TO_BUCKET`.
BUCKET_FIELDS = ("available_qty", "blocked_qty", "committed_qty", "damaged_qty", "hold_qty", "in_transit_inbound_qty", "in_transit_intercompany_qty",
                 "in_transit_sales_qty", "in_transit_transfer_qty", "on_hand_qty", "packed_qty", "picked_qty", "quarantine_qty", "reserved_qty", "subcon_qty", "wip_qty")

DEFINITIONS: Dict[str, str] = {
    "available": "Tersedia = bisa dipesan sekarang tanpa memilih roll: tidak dipesan, disisihkan, dicadangkan makloon, ditahan, atau di bawah grade kodenya.",
    "local": "Tersedia di cakupan kerja Anda: PT aktif × site kerja (POS: lokasi jualan; gudang: lokasi tugas).",
    "global": "Tersedia benar-benar total: semua PT dan semua gudang aktif (bukan data uji).",
    "on_hand": "Stok Fisik = Tersedia + Dipesan + Keep + Disisihkan + yang belum bisa dipakai.",
    "incoming": "Akan datang: belum berupa roll. Sisa PO, barang dari PT lain yang disetujui, hasil makloon, dan retur yang belum diterima.",
    "atp": "Siap dijanjikan = Tersedia + Di jalan yang belum dipesan + Akan datang dalam batas hari − pesanan yang menunggu. Retur tidak ikut: "
           "diperiksa dulu.",
}


def is_test_doc(doc: Optional[Dict[str, Any]]) -> bool:
    """Data uji yang DITANDAI (`is_test: true`). Keputusan implementer FIX-2: TIDAK menebak dari nama ("TEST_WH …") —
    puluhan uji otomatis membuat gudang bernama TEST lalu memeriksa angkanya; gudang uji tertinggal di data acuan
    (B3a §8) tidak berisi roll/saldo, jadi angka tidak berubah. Pembersihan data uji = tugas data, bukan rumus."""
    return (doc or {}).get("is_test") is True


async def warehouse_map() -> Dict[str, Dict[str, Any]]:
    """Semua gudang master + `counted` (dihitung di angka stok) + nama site. Dibaca segar tiap panggilan (≤ puluhan
    dokumen; di dalam satu checkout cukup sekali, `baca_sekali`) — cache membuat gudang yang baru diubah/dinonaktifkan salah hitung sampai kedaluwarsa."""
    from services.kota import kota_gudang   # G1-D — kota gudang = kota lokasinya (satu penyeragam)
    sites = {s["id"]: s for s in await baca_sekali.semua("warehouse_sites", {}, {
        "_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "city_code": 1, "active": 1, "is_test": 1})}
    out: Dict[str, Dict[str, Any]] = {}
    for w in await baca_sekali.semua("warehouses", {}, {"_id": 0, "id": 1, "code": 1, "name": 1, "city": 1, "city_code": 1,
                                                        "active": 1, "site_id": 1, "sharing_mode": 1, "is_test": 1}):
        if not w.get("id"):
            continue
        site = sites.get(w.get("site_id") or "") or {}
        w["site_name"] = site.get("name") or ""
        w["kota"] = kota_gudang(w, sites)
        w["counted"] = w.get("active") is not False and not is_test_doc(w) and not is_test_doc(site)
        out[w["id"]] = w
    return out


async def counted_warehouse_ids() -> Set[str]:
    return {wid for wid, w in (await warehouse_map()).items() if w["counted"]}


async def makloon_by_product_entity(product_ids: Optional[Iterable[str]] = None) -> Dict[tuple, float]:
    """{(product_id, owner_entity_id): qty} cadangan makloon aktif yang BELUM terkunci di roll — SATU pembaca
    `material_reservations`. FIX-9: bagian terkunci (`locked_qty`) sudah dikurangi lewat saldo roll."""
    q: Dict[str, Any] = {"status": "active"}
    ids = [p for p in (product_ids or []) if p]
    if ids:
        q["product_id"] = {"$in": ids}
    out: Dict[tuple, float] = {}
    async for m in db.material_reservations.find(q, {"_id": 0, "product_id": 1, "owner_entity_id": 1, "qty": 1,
                                                     "locked_qty": 1}):
        k = (m.get("product_id"), m.get("owner_entity_id") or DEFAULT_ENTITY_ID)
        left = max(float(m.get("qty") or 0) - float(m.get("locked_qty") or 0), 0.0)
        out[k] = round(out.get(k, 0.0) + left, 4)
    return out


def allocate_makloon(segs: List[Dict[str, Any]], makloon: Dict[tuple, float]) -> None:
    """SATU aturan alokasi cadangan makloon ke segmen (gudang bertersedia terbesar dulu). Mengubah `segs` di tempat:
    `makloon_reserved_qty` per segmen, `available_qty` dikurangi; sisa yang tak tertutup → `makloon_shortfall_qty`."""
    by_pe: Dict[tuple, List[Dict[str, Any]]] = {}
    for s in segs:
        s.setdefault("makloon_reserved_qty", 0.0)
        by_pe.setdefault((s["product_id"], s["owner_entity_id"]), []).append(s)
    for key, qty in makloon.items():
        left = float(qty or 0)
        for s in sorted(by_pe.get(key, []), key=lambda x: (-x["available_qty"], x["warehouse_id"])):
            cut = min(left, max(s["available_qty"], 0.0))
            if cut <= 0:
                continue
            s["available_qty"] = round(s["available_qty"] - cut, 4)
            s["makloon_reserved_qty"] = round(s["makloon_reserved_qty"] + cut, 4)
            left -= cut
            if left <= EPS:
                break
        if left > EPS and by_pe.get(key):
            seg = by_pe[key][0]
            seg["makloon_shortfall_qty"] = round(seg.get("makloon_shortfall_qty", 0.0) + left, 4)


async def segments(product_ids: Optional[Iterable[str]] = None, hak: Any = None, dibaca: Optional[tuple] = None) -> List[Dict[str, Any]]:
    """Segmen saldo (produk × gudang × PT) di gudang yang dihitung, SESUDAH cadangan makloon dialokasikan.
    Alokasi selalu memakai seluruh gudang PT itu (bukan hanya yang disaring pemanggil) agar angka tidak bergantung
    pada saringan. Pemanggil menyaring sendiri sesudahnya. `hak` = `hak_roll.hitung` barang-barang ini yang sudah dihitung
    pemanggil (dipakai juga untuk `pasokan_bebas.baris`, supaya keduanya dari satu keadaan); `dibaca` = hasil `keadaan_roll.baca` barang yang sama."""
    whmap = await warehouse_map()
    ids = [p for p in (product_ids or []) if p]
    q: Dict[str, Any] = {"product_id": {"$in": ids}} if ids else {}
    proj = {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "roll_count": 1,
            "on_hand_roll_count": 1, "roll_counts": 1, "makloon_locked_qty": 1, **{f: 1 for f in BUCKET_FIELDS}}
    segs: List[Dict[str, Any]] = []
    async for b in db.inventory_balances.find(q, proj):
        pid, wid = b.get("product_id"), b.get("warehouse_id")
        w = whmap.get(wid or "")
        if not pid or not w or not w["counted"]:
            continue
        s = {"product_id": pid, "warehouse_id": wid, "owner_entity_id": b.get("owner_entity_id") or DEFAULT_ENTITY_ID,
             "site_id": w.get("site_id") or "",
             "available_rolls": int(b.get("roll_count") or 0), "on_hand_rolls": int(b.get("on_hand_roll_count") or 0),
             "roll_counts": dict(b.get("roll_counts") or {})}
        for f in BUCKET_FIELDS:
            s[f] = float(b.get(f) or 0)
        s["balance_available_qty"] = s["available_qty"]
        # FIX-9 — panjang terkunci makloon ada di ember `reserved_qty` saldo; tampil sebagai "Cadangan makloon".
        locked = min(float(b.get("makloon_locked_qty") or 0), s["reserved_qty"])
        s["makloon_locked_qty"] = round(locked, 4)
        s["makloon_reserved_qty"] = round(locked, 4)
        s["reserved_qty"] = round(s["reserved_qty"] - locked, 4)
        segs.append(s)
    from services import hak_roll
    hak = hak or await hak_roll.hitung(ids or None)
    await _sisihkan_janji(segs, ids or None, hak)
    allocate_makloon(segs, await makloon_by_product_entity(ids or None))
    await _sisihkan_luar(segs, ids or None, hak, dibaca)
    return segs


async def _sisihkan_luar(segs: List[Dict[str, Any]], product_ids: Optional[List[str]], hak: Any, dibaca: Optional[tuple] = None) -> None:
    """STOK-1 — keluarkan dari Tersedia semua roll yang tidak bisa dipesan toko mana pun (`keadaan_roll.di_luar_tersedia`). Yang mutunya di bawah
    kodenya masuk `pilih_roll` (PP-17), yang dipatok `disisihkan_qty`, selebihnya `lain` ({sebab: [panjang, roll]}). Tidak pernah membuat Tersedia minus."""
    from services import keadaan_roll as kr
    from services.stok_pilih_roll import terpisah
    per: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in await kr.di_luar_tersedia(product_ids, hak, dibaca):
        per.setdefault((r["product_id"], r["warehouse_id"], r["owner_entity_id"]), []).append(r)
    for s in segs:
        s.update(pilih_roll={}, pilih_roll_qty=0.0, disisihkan_qty=0.0, disisihkan_rolls=0, lain={}, lain_qty=0.0)
        for r in per.get((s["product_id"], s["warehouse_id"], s["owner_entity_id"]), ()):
            n = round(min(r["qty"], max(s["available_qty"], 0.0)), 4)
            if n <= EPS:
                continue
            s["available_qty"], s["available_rolls"] = round(s["available_qty"] - n, 4), max(s["available_rolls"] - 1, 0)
            if r["kartu"] == kr.DISISIHKAN:
                s["disisihkan_qty"], s["disisihkan_rolls"] = round(s["disisihkan_qty"] + n, 4), s["disisihkan_rolls"] + 1
                continue
            wadah, kunci, jumlah = (s["pilih_roll"], r["grade"], "pilih_roll_qty") if terpisah(r["kode"], r["grade"]) and r["sebab"] in ("di_bawah_kode", "bs") \
                else (s["lain"], r["sebab"], "lain_qty")
            q = wadah.setdefault(kunci, [0.0, 0])
            q[0], q[1] = round(q[0] + n, 4), q[1] + 1
            s[jumlah] = round(s[jumlah] + n, 4)


async def _sisihkan_janji(segs: List[Dict[str, Any]], product_ids: Optional[List[str]], hak: Any = None) -> None:
    """G5-B — barang yang sudah tiba untuk pesanan yang menunggu berpindah dari "Tersedia" ke "Dipesan" (`janji_qty`), pintu
    yang sama dengan pencadangannya (`hak_roll`). Di ATP kekurangannya dihitung sesudah dikurangi jumlah ini."""
    from services import hak_roll
    janji = (hak or await hak_roll.hitung(product_ids)).per_gudang()
    for s in segs:
        qty, rolls = janji.get((s["product_id"], s["warehouse_id"], s["owner_entity_id"]), (0.0, 0))
        n = s["janji_qty"] = round(min(qty, max(s["available_qty"], 0.0)), 4)
        if n > 0:
            rolls = min(rolls, s["available_rolls"])
            s["available_qty"], s["reserved_qty"] = round(s["available_qty"] - n, 4), round(s["reserved_qty"] + n, 4)
            s["available_rolls"] -= rolls
            s["roll_counts"]["reserved_qty"] = int(s["roll_counts"].get("reserved_qty") or 0) + rolls


def _empty_totals() -> Dict[str, float]:
    t = {f: 0.0 for f in BUCKET_FIELDS}
    t.update(available_rolls=0, on_hand_rolls=0, makloon_reserved_qty=0.0, makloon_locked_qty=0.0,
             balance_available_qty=0.0, janji_qty=0.0, pilih_roll_qty=0.0, disisihkan_qty=0.0, disisihkan_rolls=0, lain_qty=0.0, lain_rolls=0)
    return t


def sum_segments(segs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    from services import stok_pilih_roll
    t, segs = _empty_totals(), list(segs)
    rc: Dict[str, int] = {}
    for s in segs:
        for f in BUCKET_FIELDS:
            t[f] += s.get(f, 0.0)
        t["makloon_reserved_qty"] += s.get("makloon_reserved_qty", 0.0)
        t["makloon_locked_qty"] += s.get("makloon_locked_qty", 0.0)
        t["balance_available_qty"] += s.get("balance_available_qty", 0.0)
        t["janji_qty"] += s.get("janji_qty", 0.0)
        for k in ("pilih_roll_qty", "disisihkan_qty", "disisihkan_rolls", "lain_qty"):
            t[k] += s.get(k, 0)
        t["lain_rolls"] += sum(int(k) for _, k in (s.get("lain") or {}).values())
        t["available_rolls"] += s.get("available_rolls", 0)
        t["on_hand_rolls"] += s.get("on_hand_rolls", 0)
        for k, v in (s.get("roll_counts") or {}).items():
            rc[k] = rc.get(k, 0) + int(v or 0)
    out = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in t.items()}
    out["available_qty"] = round(max(out["available_qty"], 0.0), 2)
    out["roll_counts"], out["pilih_roll"] = rc, stok_pilih_roll.jumlahkan(segs)
    return out


# ── Cakupan LOKAL ────────────────────────────────────────────────────────────



async def _work_site_ids(user: Dict[str, Any]) -> Optional[List[str]]:
    """Site kerja pengguna untuk angka LOKAL (BUKAN pagar akses — pagar tetap `location_scope`/FIX-1).
    None = tanpa batas site. Titik kait FIX-1: bila `location_scope.work_site_ids(user)` ada, dipakai."""
    from services import location_scope as _ls
    hook = getattr(_ls, "work_site_ids", None)
    if hook is not None:
        res = hook(user)
        if hasattr(res, "__await__"):
            res = await res
        if res is not None:
            return list(res)
    from dependencies import has_permission
    from role_registry import category_of
    sites = [s for s in (user.get("location_site_ids") or []) if s]
    pos_site = (user.get("pos_site_id") or "").strip()
    pos_sites = [pos_site] if pos_site else []
    if user.get("pos_city") or pos_site:
        # G1-D (keputusan pemilik Sales 8) — sales memilih KOTA: angka LOKAL = semua lokasi di kota itu. Data lama yang
        # hanya menyimpan `pos_site_id` dibaca sebagai kota lokasi itu.
        from services import kota as _kota
        pos_sites = await _kota.lokasi_di_kota(user.get("pos_city") or await _kota.kota_dari_lokasi(pos_site)) or pos_sites
    # PR-T4 — lokasi jualan bawaan untuk yang MENJUAL: pemegang `order.create` yang bukan pengawas (dulu nama peran
    # sales/sales_admin).
    if category_of(user.get("role")) != "pengawas" and await has_permission(user, "order", "create"):
        if pos_sites:
            return pos_sites
        return sites[:1] or None
    if sites:
        return sites
    whs = [w for w in (user.get("location_warehouse_ids") or []) if w]
    if whs:
        wm = await warehouse_map()
        return sorted({wm[w]["site_id"] for w in whs if w in wm and wm[w].get("site_id")}) or None
    return pos_sites or None


async def viewer_scope(ctx: Any, site_id: str = "", entity_id: str = "", city: str = "") -> Dict[str, Any]:
    """Cakupan LOKAL pengguna → {entity_ids, site_ids|None, warehouse_ids|None, label, basis}. G1-D — `city` = semua
    lokasi di kota itu (tanpa `site_id`)."""
    user = getattr(ctx, "user", None) or {}
    allowed = list(getattr(ctx, "allowed_entity_ids", None) or [])
    active = getattr(ctx, "active_entity_id", "") or ""
    lihat = getattr(ctx, "gudang_tampil", None)   # T-41 — di menu gudang cakupannya gudang yang dilihat di bilah atas
    entity_id = entity_id if entity_id and entity_id != "all" else getattr(ctx, "saring_pt", "") or entity_id
    if entity_id and entity_id != "all":
        ents = [entity_id] if (not allowed or entity_id in allowed) else []
    elif entity_id == "all" or getattr(ctx, "view_all", False) or not active or active == "all":
        ents = allowed or ([active] if active and active != "all" else [])
    else:
        ents = [active]
    wm = await warehouse_map()
    if site_id:
        sites, basis = [site_id], "param"
    elif city:
        from services import kota as _kota
        sites, basis = await _kota.lokasi_di_kota(city), "param"
    elif lihat:
        sites, basis = None, "gudang"
    else:
        sites = await _work_site_ids(user)
        basis = "work_site" if sites else "none"
    whs = None
    narrow = [w for w in (user.get("location_warehouse_ids") or []) if w] if basis == "work_site" else []
    if sites is not None:
        whs = sorted(wid for wid, w in wm.items() if w["counted"] and (w.get("site_id") or "") in sites)
        if narrow:
            whs = [w for w in whs if w in narrow] or whs
    ent_names = await entity_names()
    site_names = sorted({w["site_name"] for w in wm.values() if (w.get("site_id") or "") in (sites or []) and w["site_name"]})
    ent_label = (", ".join(ent_names.get(e, e) for e in ents) if len(ents) <= 2 else f"{len(ents)} PT") or "—"
    if sites and len(sites) > 1:   # G1-D — semua lokasi satu kota disebut dengan nama kotanya
        from services import kota as _kota
        for k in (await _kota.daftar_kota()).values():
            if {s["id"] for s in k["sites"]} == set(sites):
                site_names = [f"{k['name']} ({', '.join(site_names)})"] if site_names else [k["name"]]
    if basis == "gudang":
        whs = None if lihat.get("ids") is None else sorted(w for w in lihat["ids"] if (wm.get(w) or {}).get("counted"))
        site_names = [lihat["label"]] if lihat.get("ids") is not None and lihat.get("label") else []
    label = (" · ".join(site_names) + " · " if site_names else "") + ent_label
    return {"entity_ids": ents, "site_ids": sites, "warehouse_ids": whs, "label": label, "basis": basis,
            "site_names": site_names}


def in_local(seg: Dict[str, Any], scope: Dict[str, Any]) -> bool:
    if seg["owner_entity_id"] not in (scope.get("entity_ids") or []):
        return False
    whs = scope.get("warehouse_ids")
    return whs is None or seg["warehouse_id"] in whs


async def entity_names() -> Dict[str, str]:
    return {e["id"]: (e.get("short_name") or e.get("name") or e.get("legal_name") or e["id"])
            async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1, "name": 1,
                                                          "legal_name": 1})}


# ── Dua angka ────────────────────────────────────────────────────────────────

def stock_state(qty: float, low_qty: float) -> str:
    """"habis" (0) · "rendah" (0 < Tersedia < batas K-04 `low_qty` = `stock_availability.low_stock_qty()`) · "ada" —
    SATU aturan; FE tidak lagi memakai ambang sendiri (B3a STK-10: ≤ 40 di POS vs < 100 di server)."""
    from services.stock_availability import is_low_stock
    q = float(qty or 0)
    if q <= EPS:
        return "habis"
    return "rendah" if is_low_stock(q, low_qty) else "ada"


#: Kantong fisik yang sudah menjadi hak pesanan pelanggan (selebihnya di luar Tersedia = tertahan: karantina, ditahan, diblokir, …).
UNTUK_PESANAN = ("reserved_qty", "committed_qty", "picked_qty", "packed_qty")


def keadaan_stok(tersedia: float, fisik: float, untuk_pesanan: float, low_qty: float, pilih_roll: float = 0.0) -> str:
    """Keadaan stok untuk orang gudang, di semua layar stok: `stock_state`, kecuali Tersedia 0 padahal barangnya ada. "habis" hanya bila
    raknya memang kosong; yang masih bisa dipesan dengan memilih rollnya = "pilih_roll" (PP-17), yang seluruhnya milik pesanan = "dipesan",
    selebihnya "tertahan"."""
    s = stock_state(tersedia, low_qty)
    if s != "habis" or float(fisik or 0) <= EPS:
        return s
    if float(pilih_roll or 0) > EPS:
        return "pilih_roll"
    return "dipesan" if float(untuk_pesanan or 0) >= float(fisik) - EPS else "tertahan"


def _pair(tot: Dict[str, Any], low_qty: float) -> Dict[str, Any]:
    from services.stok_pilih_roll import untuk_layar
    qty, lain = round(float(tot.get("available_qty") or 0), 2), untuk_layar(tot.get("pilih_roll") or {})
    s = stock_state(qty, low_qty)
    return {"rolls": int(tot.get("available_rolls") or 0), "qty": qty, "state": "pilih_roll" if lain and s == "habis" else s,
            **({"pilih_roll": lain} if lain else {})}


async def figures_for(product_ids: List[str], scope: Dict[str, Any],
                      segs: Optional[List[Dict[str, Any]]] = None,
                      satuan: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """{product_id: {"unit", "local": {rolls, qty}, "global": {rolls, qty}}} — dua angka per produk. `satuan` = satuan dasar
    per barang yang sudah dibaca pemanggil."""
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    if not ids:
        return {}
    segs = segs if segs is not None else await segments(ids)
    units = satuan if satuan is not None else {p["id"]: p.get("base_unit") or "" async for p in db.products.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "base_unit": 1})}
    per: Dict[str, Dict[str, List[Dict[str, Any]]]] = {pid: {"local": [], "global": []} for pid in ids}
    for s in segs:
        slot = per.get(s["product_id"])
        if slot is None:
            continue
        slot["global"].append(s)
        if in_local(s, scope):
            slot["local"].append(s)
    from services.stock_availability import low_stock_qty
    batas = await low_stock_qty()   # KF-T7 — pengaturan `inventory.low_stock_default_qty`
    nol = _pair(sum_segments([]), batas)
    out: Dict[str, Dict[str, Any]] = {}
    for i, (pid, v) in enumerate(per.items()):
        if i % 500 == 499:
            await asyncio.sleep(0)   # G5-D — semua barang sekaligus: permintaan lain tetap dilayani di sela hitungan
        out[pid] = {"unit": units.get(pid, ""), "low_stock_qty": batas,
                    **{k: _pair(sum_segments(v[k]), batas) if v[k] else dict(nol) for k in ("local", "global")}}
    return out


async def angka_artikel(product_ids: List[str], scope: Dict[str, Any], segs: Optional[List[Dict[str, Any]]] = None,
                        satuan: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, Any]]:
    """`figures_for` ditambah `own` = milik PT cakupan itu di SEMUA gudang (PRODUK-1). `local` dibatasi kota kerja, jadi "PT Anda belum
    punya barang ini" tidak boleh disimpulkan darinya: barangnya bisa ada di gudang luar kotanya."""
    segs = segs if segs is not None else await segments(product_ids)
    dua = await figures_for(product_ids, scope, segs, satuan)
    pt = await figures_for(product_ids, {**scope, "warehouse_ids": None}, segs, satuan)
    return {pid: {**f, "own": pt[pid]["local"]} for pid, f in dua.items()}


def scope_public(scope: Dict[str, Any]) -> Dict[str, Any]:
    return {"label": scope.get("label"), "basis": scope.get("basis"), "entity_ids": scope.get("entity_ids"),
            "site_ids": scope.get("site_ids"), "site_names": scope.get("site_names")}


# ── Barang akan datang (SATU pembaca dokumen pasokan) ───────────────────────

INCOMING_INTERCO_CONFIRMED = ["confirmed", "shipped"]
INCOMING_INTERCO_TENTATIVE = ["draft"]
TRANSIT_TRANSFER_STATUSES = ["dispatched", "in_transit", "shipped"]
RUNNING_MKO_STATUSES = ["in_process", "partially_received"]   # G1-D MK-0 (N10-02) — SPK "Sebagian" ikut
RETURN_PENDING_STATUSES = ["approved"]


def po_open_base_qty(it: Dict[str, Any]) -> float:
    """Sisa PO belum diterima dalam SATUAN DASAR: (qty − diterima) × quantity_base/qty (SCH-3/STK-3/STK-4)."""
    q_doc = float(it.get("quantity", it.get("qty", 0)) or 0)
    open_doc = q_doc - float(it.get("received_qty", 0) or 0)
    if open_doc <= 0:
        return 0.0
    base = float(it.get("quantity_base") or it.get("base_quantity") or 0)
    if base > 0 and q_doc > 0:
        return round(open_doc * base / q_doc, 4)
    return round(open_doc, 4)


def _roll_po(it: Dict[str, Any]) -> Optional[int]:
    """Banyak roll sisa baris PO menurut dokumennya; None = PO-nya hanya menyebut panjang."""
    rencana, q = int(it.get("qty_rolls") or 0), float(it.get("quantity", it.get("qty", 0)) or 0)
    return max(round(rencana * (q - float(it.get("received_qty", 0) or 0)) / q), 1) if rencana and q > 0 else None


async def incoming_rows(product_ids: Optional[Iterable[str]] = None, *,
                        include_tentative: bool = False,
                        sources: Iterable[str] = ("po", "interco", "transfer", "makloon", "return")
                        ) -> List[Dict[str, Any]]:
    """Semua pasokan yang sedang berjalan per baris dokumen. Bendera per baris:
    `in_atp` (boleh dihitung Siap dijanjikan; `transfer` juga, tetapi dihitung dari rollnya), `in_global` (pasokan baru bagi grup),
    `tentative` (draf), `rolls` (banyak rollnya, None = dokumennya hanya menyebut panjang). Berapa yang
    sudah milik pesanan dan berapa yang masih bebas: `services/pasokan_bebas.baris` (G5-B, per jumlah)."""
    from services.roll_service import OPEN_PO_STATUSES
    ids = [p for p in dict.fromkeys(product_ids or []) if p]
    idset = set(ids)
    want = set(sources)
    rows: List[Dict[str, Any]] = []

    def ok(pid: Optional[str]) -> bool:
        return bool(pid) and (not idset or pid in idset)

    item_q: Dict[str, Any] = {"items.product_id": {"$in": ids}} if ids else {}
    if "po" in want:
        async for po in db.purchase_orders.find({"status": {"$in": OPEN_PO_STATUSES}, **item_q},
                                                {"_id": 0, "id": 1, "po_number": 1, "items": 1, "entity_id": 1,
                                                 "warehouse_id": 1, "expected_delivery_date": 1, "status": 1}):
            for it in po.get("items") or []:
                if not ok(it.get("product_id")):
                    continue
                qty = po_open_base_qty(it)
                if qty <= 0.01:
                    continue
                rows.append({"source": "po", "label": "PO terbuka", "number": po.get("po_number", ""),
                             "doc_id": po.get("id", ""), "status": po.get("status", ""),
                             "product_id": it["product_id"], "owner_entity_id": po.get("entity_id") or "",
                             "warehouse_id": po.get("warehouse_id") or "", "eta": po.get("expected_delivery_date") or "",
                             "qty": round(qty, 2), "rolls": _roll_po(it), "in_atp": True, "in_global": True, "tentative": False})
    if "interco" in want:
        sts = INCOMING_INTERCO_CONFIRMED + (INCOMING_INTERCO_TENTATIVE if include_tentative else [])
        async for d in db.interco_transactions.find({"role": "buyer", "status": {"$in": sts}, **item_q},
                                                    {"_id": 0, "id": 1, "number": 1, "items": 1, "status": 1,
                                                     "buyer_entity_id": 1, "seller_entity_id": 1,
                                                     "seller_entity_name": 1, "due_date": 1, "doc_date": 1,
                                                     "source_order_id": 1, "source_order_number": 1, "warehouse_transfer_id": 1,
                                                     "warehouse_transfer_status": 1}):
            tentative = d.get("status") in INCOMING_INTERCO_TENTATIVE
            for it in d.get("items") or []:
                if not ok(it.get("product_id")):
                    continue
                qty = float(it.get("quantity_base") or it.get("quantity", it.get("qty", 0)) or 0)
                if qty <= 0.01:
                    continue
                rows.append({"source": "interco", "label": "Antar-PT" + (" (draf)" if tentative else ""),
                             "number": d.get("number", ""), "doc_id": d.get("id", ""), "status": d.get("status", ""),
                             "product_id": it["product_id"], "owner_entity_id": d.get("buyer_entity_id") or "",
                             "from_entity_id": d.get("seller_entity_id") or "",
                             "from_entity_name": d.get("seller_entity_name") or "",
                             "source_order_id": d.get("source_order_id") or "",
                             "source_order_number": d.get("source_order_number") or "",
                             "warehouse_id": "", "eta": d.get("due_date") or d.get("doc_date") or "",
                             "qty": round(qty, 2), "rolls": len(it.get("preferred_roll_ids") or []) or None,
                             # rollnya sudah disiapkan PT penjual, jadi tidak lagi di Tersedia-nya
                             "disiapkan": bool(d.get("warehouse_transfer_id")) and d.get("warehouse_transfer_status") not in ("rejected", "cancelled"),
                             "in_atp": not tentative, "in_global": False, "tentative": tentative})
    if "transfer" in want:
        from services.bawa_transit import BAWA
        from services.keadaan_roll import id_pindah
        rq: Dict[str, Any] = {"status": "in_transit_transfer"}
        if ids:
            rq["product_id"] = {"$in": ids}
        agg: Dict[tuple, Dict[str, Any]] = {}
        async for r in db.inventory_rolls.find(rq, {"_id": 0, "product_id": 1, "owner_entity_id": 1, "reserved_ref": 1,
                                                    "transfer_ref": 1, "length_remaining": 1, "warehouse_id": 1}):
            if not id_pindah(r):
                continue
            k = (id_pindah(r), r.get("product_id"), r.get("owner_entity_id") or "")
            a = agg.setdefault(k, {"qty": 0.0, "rolls": 0, "from_wh": r.get("warehouse_id") or ""})
            a["qty"] += float(r.get("length_remaining") or 0)
            a["rolls"] += 1
        trf_ids = list({k[0] for k in agg})
        trfs = {t["id"]: t async for t in db.warehouse_transfers.find(
            {"id": {"$in": trf_ids}}, {"_id": 0, "id": 1, "number": 1, "code": 1, "jenis": 1, "status": 1, "dest_warehouse_id": 1,
                                       "source_warehouse_id": 1, "expected_arrival_date": 1, "eta": 1})} if trf_ids else {}
        for (tid, pid, owner), a in agg.items():
            t = trfs.get(tid) or {}
            if t.get("jenis") == BAWA:   # barang pesanan ke Transit: kartunya sendiri, bukan barang yang akan datang
                continue
            rows.append({"source": "transfer", "label": "Pindah gudang", "number": t.get("number") or t.get("code") or "",
                         "doc_id": tid, "status": t.get("status", ""), "product_id": pid, "owner_entity_id": owner,
                         "warehouse_id": (t.get("source_warehouse_id") if t.get("status") == "returning" else t.get("dest_warehouse_id")) or "",
                         "from_warehouse_id": t.get("source_warehouse_id") or a["from_wh"],
                         "eta": t.get("expected_arrival_date") or t.get("eta") or "",
                         "qty": round(a["qty"], 2), "rolls": a["rolls"], "in_atp": False, "in_global": False, "tentative": False})
    if "makloon" in want:
        # G1-D MK-0 (N10-02) — SPK "Sebagian" (langkah tengah sudah diterima, langkah berikut belum/sedang dikirim) tetap
        # pasokan yang akan datang; qty = estimasi hasil akhir (beruntun, N10-01) − yang sudah diterima; ETA dari satu
        # pembantu (`makloon_order_service.perkiraan_tiba`: tenggat > tanggal dokumen > perkiraan lead time).
        from services import makloon_order_service as _mos
        from services.book_date import tanggal_buku
        mq: Dict[str, Any] = {"status": {"$in": RUNNING_MKO_STATUSES}}
        mkos: List[Dict[str, Any]] = []
        async for m in db.makloon_orders.find(mq, {"_id": 0, "id": 1, "mko_number": 1, "status": 1, "entity_id": 1,
                                                   "target_warehouse_id": 1, "final_output_product_id": 1,
                                                   "expected_date": 1, "due_date": 1, "steps": 1}):
            steps = sorted(m.get("steps") or [], key=lambda s: int(s.get("seq") or 0))
            last = steps[-1] if steps else {}
            pid = last.get("output_product_id") or m.get("final_output_product_id")
            if not ok(pid) or last.get("status") in ("received", "completed", "cancelled"):
                continue
            # G6-B (O9-4) — kiriman sebagian per kiriman sudah jadi stok: tidak dihitung lagi sebagai akan datang.
            qty = float(last.get("expected_output_qty") or 0) - float(last.get("actual_output_qty") or 0) \
                - float(last.get("kiriman_qty") or 0)
            if qty <= 0.01:
                continue
            mkos.append({**m, "_pid": pid, "_last": last, "_qty": qty})
        contracts, partners = await _mos.lead_time_maps(mkos)
        today = tanggal_buku()
        for m in mkos:
            last = m["_last"]
            eta, eta_basis = _mos.perkiraan_tiba(m, contracts, partners, today)
            rows.append({"source": "makloon", "label": "Makloon berjalan", "number": m.get("mko_number", ""),
                         "doc_id": m.get("id", ""), "status": m.get("status", ""), "product_id": m["_pid"],
                         "owner_entity_id": m.get("entity_id") or "",
                         "warehouse_id": last.get("output_warehouse_id") or m.get("target_warehouse_id") or "",
                         "eta": eta, "eta_basis": eta_basis, "qty": round(m["_qty"], 2), "rolls": None,
                         "in_atp": True, "in_global": True, "tentative": False})
    if "return" in want:
        async for rt in db.sales_returns.find({"status": {"$in": RETURN_PENDING_STATUSES}, **item_q},
                                              {"_id": 0, "id": 1, "number": 1, "status": 1, "entity_id": 1,
                                               "warehouse_id": 1, "items": 1, "expected_date": 1,
                                               "roll_locations": 1}):
            locs = rt.get("roll_locations") or {}
            for it in rt.get("items") or []:
                if not ok(it.get("product_id")):
                    continue
                qty = float(it.get("quantity_base") or it.get("quantity_returned") or it.get("quantity") or 0)
                # FIX-6 (D5) — roll yang sudah dipindai diterima sudah MASUK STOK (karantina retur, kelompok
                # "Ditahan / QC"); "akan datang" hanya sisa yang belum diterima (tanpa dihitung dua kali).
                tiba = [r for r in it.get("roll_ids") or [] if (locs.get(r) or {}).get("stage") in ("received", "arrived", "in_transit")]
                qty -= sum(float((it.get("roll_qtys") or {}).get(r) or 0) for r in tiba)
                if qty <= 0.01:
                    continue
                rows.append({"source": "return", "label": "Retur disetujui, belum diterima",
                             "number": rt.get("number", ""), "doc_id": rt.get("id", ""), "status": rt.get("status", ""),
                             "product_id": it["product_id"], "owner_entity_id": rt.get("entity_id") or "",
                             "warehouse_id": rt.get("warehouse_id") or "", "eta": rt.get("expected_date") or "",
                             "qty": round(qty, 2), "rolls": len(it.get("roll_ids") or []) - len(tiba) or None, "condition": it.get("condition") or "",
                             "in_atp": False, "in_global": True, "tentative": False})
        # RQC-T5 (spec §11 M5) — retur qc2 yang uangnya sudah diproses: roll yang belum diterima gudang KN
        from services.return_qc2_transit import incoming_settled
        rows += await incoming_settled(item_q, ok)
    rows.sort(key=lambda r: (r["eta"] or "9999-12-31", r["source"], r["number"]))
    return rows


def incoming_in_scope(row: Dict[str, Any], scope: Dict[str, Any]) -> bool:
    if row.get("owner_entity_id") not in (scope.get("entity_ids") or []):
        return False
    whs = scope.get("warehouse_ids")
    return whs is None or not row.get("warehouse_id") or row["warehouse_id"] in whs


# ── STOK-1: tujuh kartu dan siap dijanjikan ───────────────────────────────────

KARTU = ("tersedia", "dipesan", "keep", "disisihkan", "di_jalan", "ke_transit", "akan_datang")


def _nol() -> Dict[str, float]:
    return {"qty": 0.0, "rolls": 0}


def _tambah(wadah: Dict[str, Any], qty: float, rolls: Optional[int], kira: bool = False) -> None:
    wadah["qty"] = round(wadah["qty"] + qty, 2)
    wadah["rolls"] = None if rolls is None or wadah["rolls"] is None else wadah["rolls"] + rolls
    if kira:
        wadah["kira"] = True


class BahanStok:
    """STOK-1 — semua bahan layar Stok untuk sekumpulan barang, dibaca sekali (`bahan`). Tiap angka dihitung dari sini, jadi papan, jendela barang,
    HP, dan unduhan tidak bisa berbeda. Cakupan tiap hitungan: `pts` = PT pemilik (None = semua PT), `whs` = gudang (None = semua gudang)."""

    def __init__(self, segs: List[Dict[str, Any]], isi: List[tuple], datang: List[Dict[str, Any]], menunggu: Dict[tuple, Dict[str, Any]], hari: int):
        self.segs, self.isi, self.datang, self.menunggu, self.hari = {}, {}, {}, {}, hari
        for s in segs:
            self.segs.setdefault(s["product_id"], []).append(s)
        for r, k in isi:
            self.isi.setdefault(r["product_id"], []).append((r, k))
        for d in datang:
            self.datang.setdefault(d["product_id"], []).append(d)
        for (pid, pt), rec in menunggu.items():
            self.menunggu.setdefault(pid, {})[pt] = rec
        self.rata: Dict[str, float] = {}
        for pid in {*self.segs, *self.isi}:
            k = self._gudang(pid, None, None)[2]
            if k["rolls"]:
                self.rata[pid] = k["qty"] / k["rolls"]

    def barang(self) -> Set[str]:
        return {*self.segs, *self.isi, *self.datang, *self.menunggu}

    def _gudang(self, pid: str, pts: Optional[Set[str]], whs: Optional[Set[str]]) -> tuple:
        """(kartu yang rollnya nyata, sisanya per sebab, jumlah di gudang)"""
        from services import keadaan_roll as kr
        kartu, sisa, ada = {k: _nol() for k in KARTU}, {}, _nol()
        for s in self.segs.get(pid, ()):
            if (pts is None or s["owner_entity_id"] in pts) and (whs is None or s["warehouse_id"] in whs):
                _tambah(kartu["tersedia"], max(s["available_qty"], 0.0), s["available_rolls"])
                mk = round(s.get("makloon_reserved_qty", 0.0) - s.get("makloon_locked_qty", 0.0), 2)
                if mk > EPS:   # dicadangkan makloon, rollnya belum dipilih: panjangnya keluar dari Tersedia, rollnya masih terhitung di sana
                    _tambah(sisa.setdefault("makloon", _nol()), mk, 0)
        for r, k in self.isi.get(pid, ()):
            if not self._cocok(r, k, pts, whs):
                continue
            for b in k.bagian:
                if b.kartu != kr.TERSEDIA:
                    _tambah(sisa.setdefault(b.sebab, _nol()) if b.kartu == kr.BELUM_BISA else kartu[b.kartu], b.qty, 0)
            if k.utama != kr.TERSEDIA:
                _tambah(sisa.setdefault(k.sebab, _nol()) if k.utama == kr.BELUM_BISA else kartu[k.utama], 0.0, 1)
        for x in (*(kartu[k] for k in kr.DI_GUDANG), *sisa.values()):
            _tambah(ada, x["qty"], x["rolls"])
        return kartu, sisa, ada

    @staticmethod
    def _cocok(r: Dict[str, Any], k: Any, pts: Optional[Set[str]], whs: Optional[Set[str]]) -> bool:
        """Yang di jalan milik gudang tujuannya; yang dibawa ke Transit terlihat di gudang asal dan tujuannya."""
        from services import keadaan_roll as kr
        if pts is not None and (r.get("owner_entity_id") or DEFAULT_ENTITY_ID) not in pts:
            return False
        if whs is None:
            return True
        if k.utama == kr.DI_JALAN:
            return k.tujuan in whs
        return bool({k.asal, k.tujuan} & whs) if k.utama == kr.KE_TRANSIT else r["warehouse_id"] in whs

    def akan_datang(self, pid: str, pts: Optional[Set[str]] = None, whs: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
        """Yang belum berupa roll, satu baris per dokumen; `rolls` dari dokumennya, atau kira-kira dari rata-rata panjang roll barang itu (`kira`).
        Barang dari PT lain yang penjualnya juga di cakupan dihitung sesudah rollnya disiapkan: sebelum itu masih di Tersedia penjualnya."""
        out = []
        for r in self.datang.get(pid, ()):
            if (pts is not None and r["owner_entity_id"] not in pts) or (whs is not None and r.get("warehouse_id") not in whs):
                continue
            if r["source"] == "interco" and not r.get("disiapkan") and (pts is None or r.get("from_entity_id") in pts):
                continue
            rolls, kira = r.get("rolls"), False
            if rolls is None and self.rata.get(pid):
                rolls, kira = max(round(r["qty"] / self.rata[pid]), 1), True
            out.append({**r, "rolls": rolls, "kira": kira})
        return out

    def kartu(self, pid: str, pts: Optional[Set[str]] = None, whs: Optional[Set[str]] = None) -> Dict[str, Any]:
        """{"kartu": {tujuh kartu: {qty, rolls[, kira]}}, "sisa": {sebab: {qty, rolls}}, "di_gudang": {qty, rolls}}. Satuan dasar barangnya."""
        kartu, sisa, ada = self._gudang(pid, pts, whs)
        for r in self.akan_datang(pid, pts, whs):
            _tambah(kartu["akan_datang"], r["qty"], r["rolls"], r["kira"])
        from services.keadaan_roll import SEBAB
        return {"kartu": kartu, "sisa": {k: {**v, "label": SEBAB[k][1]} for k, v in sisa.items()}, "di_gudang": ada}

    def siap(self, pid: str, pts: Optional[Set[str]] = None, whs: Optional[Set[str]] = None) -> Dict[str, Any]:
        """W11 — Tersedia + Di jalan yang belum dipesan + Akan datang dalam `hari` − pesanan yang menunggu. Disaring per gudang: yang gudangnya belum
        ditentukan tidak ikut hitungan gudang itu dan ditulis sendiri di `tanpa_gudang`."""
        from services import atp_policy as _atp
        from services import keadaan_roll as kr
        tersedia, janji, jalan, datang, luar = _nol(), 0.0, _nol(), _nol(), _nol()
        for s in self.segs.get(pid, ()):
            if (pts is None or s["owner_entity_id"] in pts) and (whs is None or s["warehouse_id"] in whs):
                _tambah(tersedia, max(s["available_qty"], 0.0), s["available_rolls"])
                janji += s.get("janji_qty", 0.0)
        for r, k in self.isi.get(pid, ()):
            if k.utama == kr.DI_JALAN and k.bebas > EPS and self._cocok(r, k, pts, whs):
                _tambah(jalan, k.bebas, 1)
        for w, wadah in ((whs, datang), ({""}, luar) if whs is not None else (set(), luar)):
            for r in self.akan_datang(pid, pts, w):
                if r["in_atp"] and _atp.within_horizon(r.get("eta"), horizon_days=self.hari):
                    _tambah(wadah, r["qty"], r["rolls"], r["kira"])
        rec = [v for pt, v in (self.menunggu.get(pid) or {}).items() if pts is None or pt in pts]
        semua = sum(v["total"] for v in rec) if whs is None else sum(q for v in rec for w, q in v["by_wh"].items() if w in whs)
        tunggu = round(max(semua - janji, 0.0), 2)
        lepas = round(max(sum(v["unassigned"] for v in rec) - max(janji - semua, 0.0), 0.0), 2) if whs is not None else 0.0
        kira = lambda n: 0 if n <= EPS else max(round(n / self.rata[pid]), 1) if self.rata.get(pid) else None  # noqa: E731
        menunggu = {"qty": tunggu, "rolls": kira(tunggu)}
        rolls = [tersedia["rolls"], jalan["rolls"], datang["rolls"], menunggu["rolls"]]
        out = {"qty": _atp.compute_atp(tersedia["qty"], jalan["qty"] + datang["qty"], tunggu), "rolls": None if None in rolls else sum(rolls[:3]) - rolls[3],
               "hari": self.hari, "tersedia": tersedia, "di_jalan": jalan, "akan_datang": datang, "menunggu": menunggu}
        if whs is not None and (luar["qty"] > EPS or lepas > EPS):
            out["tanpa_gudang"] = {"akan_datang": luar, "menunggu": {"qty": lepas, "rolls": kira(lepas)}}
        return out


async def bahan(product_ids: Optional[Iterable[str]] = None, *, segs: Optional[List[Dict[str, Any]]] = None, hak: Any = None) -> BahanStok:
    """Bahan layar Stok untuk barang-barang ini (None = semua barang). `segs` dan `hak` = hasil `segments` dan `hak_roll.hitung` barang yang sama bila
    sudah dibaca pemanggil."""
    from services import atp_policy as _atp
    from services import hak_roll, keadaan_roll
    ids = None if product_ids is None else [p for p in dict.fromkeys(product_ids) if p]
    if ids == []:
        return BahanStok([], [], [], {}, await _atp.horizon_days())
    hak = hak or await hak_roll.hitung(ids)
    dibaca = await keadaan_roll.baca(ids, hak=hak)      # sekali: dipakai memisah Tersedia dan mengisi kartunya
    segs = segs if segs is not None else await segments(ids, hak, dibaca)
    return BahanStok(segs, dibaca[0], await incoming_rows(ids, sources=("po", "interco", "makloon", "return")), await _atp.backorder_map(ids), await _atp.horizon_days())


async def siap_dijanjikan(product_ids: Iterable[str], cakupan: Optional[Dict[str, Any]] = None, b: Optional[BahanStok] = None) -> Dict[str, Dict[str, Any]]:
    """W11 — {barang: `BahanStok.siap`} untuk banyak barang sekaligus. `cakupan` = {entity_ids, warehouse_ids} (None = semua PT, semua gudang)."""
    ids = [p for p in dict.fromkeys(product_ids) if p]
    b = b or await bahan(ids)
    return {p: b.siap(p, *batas(cakupan)) for p in ids}


def batas(cakupan: Optional[Dict[str, Any]]) -> tuple:
    """(PT, gudang) sebuah cakupan sebagai himpunan; None = tanpa batas."""
    if cakupan is None:
        return None, None
    whs = cakupan.get("warehouse_ids")
    return set(cakupan.get("entity_ids") or []), None if whs is None else set(whs)


def cakupan_stok(ctx: Any, entity_id: str = "") -> Dict[str, Any]:
    """Cakupan layar Stok: PT yang dipilih (atau semua PT yang ditugaskan pada mode gabungan) dan gudang yang dilihat (T-41; None = semua gudang).
    `terbatas` = orang gudang yang hanya bertugas di gudang-gudang itu: gudang lain disebut jumlahnya saja (W13)."""
    from entity_scope import resolve_scope_ids
    from services.lingkup_gudang import gudang_dilihat
    return {"entity_ids": resolve_scope_ids(ctx, entity_id or None), "warehouse_ids": gudang_dilihat(ctx) if ctx.lintas_pt_gudang else None,
            "terbatas": ctx.warehouse_ids is not None}


def gudang_lain(b: BahanStok, pid: str, cakupan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """W13 — roll di gudang selain yang dilihat, jumlahnya saja; None = pembacanya memang melihat semua gudang."""
    pts, whs = batas(cakupan)
    if whs is None:
        return None
    return _gabung(b.kartu(pid, pts, {w})["di_gudang"] for w in {s["warehouse_id"] for s in b.segs.get(pid, ())} | {r["warehouse_id"] for r, _ in b.isi.get(pid, ())}
                   if w not in whs)


def _gabung(daftar: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    out = _nol()
    for x in daftar:
        _tambah(out, x["qty"], x["rolls"], bool(x.get("kira")))
    return out


def gabung_kartu(daftar: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Jumlah `BahanStok.kartu` beberapa barang bersatuan sama yang tampil sebagai satu barang (dua versi warna di layar sales, V1)."""
    return {"kartu": {k: _gabung(d["kartu"][k] for d in daftar) for k in KARTU},
            "sisa": {k: {**_gabung(d["sisa"][k] for d in daftar if k in d["sisa"]), "label": next(d["sisa"][k]["label"] for d in daftar if k in d["sisa"])}
                     for k in dict.fromkeys(x for d in daftar for x in d["sisa"])},
            "di_gudang": _gabung(d["di_gudang"] for d in daftar)}


def tanpa_sebab(sisa: Dict[str, Any]) -> Dict[str, Any]:
    """Bagi yang tidak melihat mutu: roll yang belum bisa dipakai disebut jumlahnya, tanpa sebabnya."""
    return {"lain": {**_gabung(sisa.values()), "label": "belum bisa dipesan"}} if sisa else {}


def gabung_siap(daftar: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Jumlah `BahanStok.siap` beberapa barang yang tampil sebagai satu barang."""
    if len(daftar) == 1:
        return daftar[0]
    out = {**_gabung(daftar), "hari": daftar[0]["hari"], **{k: _gabung(d[k] for d in daftar) for k in ("tersedia", "di_jalan", "akan_datang", "menunggu")}}
    if any("tanpa_gudang" in d for d in daftar):
        out["tanpa_gudang"] = {k: _gabung(d["tanpa_gudang"][k] for d in daftar if "tanpa_gudang" in d) for k in ("akan_datang", "menunggu")}
    return out


async def nilai_stok(cakupan: Dict[str, Any], product_ids: Optional[Iterable[str]] = None) -> Dict[str, Any]:
    """Harga pokok roll di layar Stok: {"di_gudang", "di_jalan" (termasuk yang dibawa ke Transit), "tanpa_harga": banyak roll yang harganya belum ada}.
    Hanya untuk pemegang `costing.view`. Yang belum ada harganya (`harga_pokok_roll.tanpa_harga`) disebut jumlahnya, tidak dihitung nol diam-diam."""
    from services import harga_pokok_roll, keadaan_roll as kr
    pts, whs = batas(cakupan)
    ids = None if product_ids is None else [p for p in product_ids if p]
    dasar = {"owner_entity_id": {"$in": sorted(pts)}, "length_remaining": {"$gt": 0},
             "warehouse_id": {"$in": sorted((await counted_warehouse_ids()) & whs if whs is not None else await counted_warehouse_ids())},
             **({"product_id": {"$in": ids}} if ids is not None else {})}
    out = {"di_gudang": 0.0, "di_jalan": 0.0, "tanpa_harga": 0}
    harga = {"$cond": [{"$gt": [{"$ifNull": ["$unit_cost", 0]}, 0]}, "$unit_cost", {"$ifNull": ["$base_unit_cost", 0]}]}
    async for g in db.inventory_rolls.aggregate([{"$match": {**dasar, "status": {"$in": list(kr.STATUS)}}}, {"$group": {
            "_id": "$status", "n": {"$sum": {"$multiply": ["$length_remaining", harga]}}}}]):
        out["di_jalan" if g["_id"] in kr._JALAN else "di_gudang"] += float(g["n"] or 0)
    kosong = harga_pokok_roll.tanpa_harga(pts)
    out["tanpa_harga"] = await db.inventory_rolls.count_documents({**kosong, **{k: v for k, v in dasar.items() if k in ("warehouse_id", "product_id")}})
    return {**out, "di_gudang": round(out["di_gudang"], 2), "di_jalan": round(out["di_jalan"], 2)}


async def detail(product_id: str, scope: Dict[str, Any], visible_entity_ids: Optional[List[str]] = None,
                 city: str = "", customer_id: str = "", *, cakupan: Optional[Dict[str, Any]] = None, gabung: Iterable[str] = (),
                 nilai: bool = False, tanpa_rak: bool = False, tanpa_mutu: bool = False, sales: bool = True) -> Dict[str, Any]:
    """Jendela satu barang di layar Stok: tujuh kartu, asal angka Siap dijanjikan, yang akan datang, dan Tersedia per gudang, menurut `cakupan`
    (`cakupan_stok`); `scope` = cakupan dua angka LOKAL dan GLOBAL di kartu katalog. `gabung` = barang lain yang tampil sebagai satu barang di
    layar sales. `tanpa_rak` = pembacanya melihat kota, bukan gudang. PT di luar `visible_entity_ids` hanya disebut jumlahnya.
    `sales` (G5-B) = tiga angka untuk yang berjualan (`services/stok_sales.py`)."""
    from services import hak_roll, pasokan_bebas, stok_sales
    from services.stock_availability import low_stock_qty
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1}) or {}
    ids = list(dict.fromkeys([product_id, *gabung]))
    hak = await hak_roll.hitung(ids)
    b, wm, names = await bahan(ids, hak=hak), await warehouse_map(), await entity_names()
    segs = [s for baris in b.segs.values() for s in baris]
    visible, cakupan = set(visible_entity_ids or []), cakupan or {**scope, "terbatas": False}
    pts, whs = batas(cakupan)

    satu = [s for s in segs if s["product_id"] == product_id]
    by_ent: Dict[str, List[Dict[str, Any]]] = {}
    for s in satu:
        by_ent.setdefault(s["owner_entity_id"], []).append(s)
    ents_out = [{"entity_id": eid, "entity_name": names.get(eid, eid), "own": eid in (scope.get("entity_ids") or []),
                 "visible": (not visible) or eid in visible, "available_qty": t["available_qty"], "available_rolls": t["available_rolls"]}
                for eid, ss in by_ent.items() for t in [sum_segments(ss)]]
    ents_out.sort(key=lambda r: (not r["own"], -r["available_qty"]))
    asing = [r for r in ents_out if not r["visible"]]   # T-43 — PT yang tidak ditugaskan padanya: satu baris jumlah, tanpa nama PT-nya
    if asing:
        ents_out = [r for r in ents_out if r["visible"]] + [{"entity_id": "", "entity_name": "PT lain", "own": False, "visible": False,
                                                             "available_qty": round(sum(r["available_qty"] for r in asing), 2), "available_rolls": sum(r["available_rolls"] for r in asing)}]

    def sebut(r: Dict[str, Any]) -> Dict[str, Any]:
        w = wm.get(r.get("warehouse_id") or "") or {}
        boleh = not visible or r.get("owner_entity_id") in visible   # B3a #7 — PT di luar izin: angka saja
        return {**{k: r.get(k) for k in ("source", "label", "status", "eta", "eta_basis", "qty", "rolls", "kira", "tentative", "in_atp", "owner_entity_id")},
                "number": r.get("number", "") if boleh and not tanpa_rak else "", "doc_id": r.get("doc_id", "") if boleh and not tanpa_rak else "",
                "from_entity_name": r.get("from_entity_name", ""), "owner_entity_name": names.get(r.get("owner_entity_id") or "", ""),
                "warehouse_name": "" if tanpa_rak else w.get("name") or "", "kota": w.get("kota") or ""}

    tempat: Dict[str, Dict[str, Any]] = {}
    for s in segs:
        if s["owner_entity_id"] not in pts or (whs is not None and s["warehouse_id"] not in whs):
            continue
        w = wm.get(s["warehouse_id"]) or {}
        kunci = (w.get("kota") or "") if tanpa_rak else s["warehouse_id"]
        t = tempat.setdefault(kunci, {"kota": w.get("kota") or "", "tersedia": _nol(), "di_gudang": _nol(),
                                      **({} if tanpa_rak else {"warehouse_id": s["warehouse_id"], "name": w.get("name") or s["warehouse_id"]})})
        t["_whs"] = {*t.get("_whs", ()), s["warehouse_id"]}
    for t in tempat.values():
        isi = [b.kartu(p, pts, t["_whs"]) for p in ids]
        t["tersedia"], t["di_gudang"] = _gabung(x["kartu"]["tersedia"] for x in isi), _gabung(x["di_gudang"] for x in isi)
        t.pop("_whs")
    from services.kota import nama_kota
    batas_rendah = await low_stock_qty()   # KF-T7 — batas "Stok rendah" dari pengaturan
    lain = [x for p in ids if (x := gudang_lain(b, p, cakupan))] if cakupan.get("terbatas") else []
    isi = gabung_kartu([b.kartu(p, pts, whs) for p in ids])
    return {"product_id": product_id, "sku": prod.get("sku", ""), "product_name": prod.get("name", ""),
            "unit": prod.get("base_unit") or "", "scope": scope_public(scope),
            "local": _pair(sum_segments(s for s in satu if in_local(s, scope)), batas_rendah), "global": _pair(sum_segments(satu), batas_rendah),
            "by_entity": ents_out, "dipesan_semua": _gabung(k[x] for p in ids for k in [b.kartu(p)["kartu"]] for x in ("dipesan", "keep", "ke_transit")),
            **isi, "sisa": tanpa_sebab(isi["sisa"]) if tanpa_mutu else isi["sisa"], "siap": gabung_siap([b.siap(p, pts, whs) for p in ids]),
            "gudang": sorted(({**t, "nama_kota": nama_kota(t["kota"])} for t in tempat.values() if t["di_gudang"]["rolls"]),
                             key=lambda t: (-t["tersedia"]["rolls"], t.get("name") or t["kota"])),
            **({"gudang_lain": _gabung(lain)} if cakupan.get("terbatas") else {}),
            **({"nilai": await nilai_stok(cakupan, ids)} if nilai else {}),
            "akan_datang": [sebut(r) for p in ids for r in b.akan_datang(p, pts, whs)],
            **({"sales": await stok_sales.tiga_angka(product_id, scope, satu, await pasokan_bebas.baris([product_id], include_tentative=True, hak=hak),
                                                     city=city, customer_id=customer_id)} if sales else {}),
            "definitions": DEFINITIONS}


# ── Pembungkus untuk endpoint lama ──────────────────────────────────────────

async def available_by_owner(product_ids: Optional[Iterable[str]] = None, warehouse_ids: Optional[Iterable[str]] = None,
                             untuk_pesanan: bool = False, semua_mutu: bool = False) -> Dict[tuple, Dict[str, float]]:
    """{(product_id, owner_entity_id): {"qty", "rolls"}} Tersedia (definisi tunggal: yang bisa dipesan toko mana pun), opsional disaring gudang.
    `semua_mutu` = juga yang mutunya di bawah kode barangnya, Barang BS, dan yang di gudang retur: bahan produksi dan makloon, dan baris Barang BS.
    `untuk_pesanan` bersama `semua_mutu` = tanpa roll yang tertulis di draf perbaikan."""
    segs = await segments(product_ids)
    whs = set(warehouse_ids) if warehouse_ids is not None else None
    out: Dict[tuple, Dict[str, float]] = {}
    for s in segs:
        if whs is not None and s["warehouse_id"] not in whs:
            continue
        o = out.setdefault((s["product_id"], s["owner_entity_id"]), {"qty": 0.0, "rolls": 0})
        juga = [*s["pilih_roll"].values(), *(v for k, v in s["lain"].items() if k != "ditahan" and not (untuk_pesanan and k == "draf"))] if semua_mutu else []
        o["qty"] = round(o["qty"] + max(s["available_qty"], 0.0) + sum(q for q, _ in juga), 4)
        o["rolls"] += s["available_rolls"] + sum(int(n) for _, n in juga)
    return out


async def available_by_warehouse(product_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """{PT pemilik: [{warehouse_id, warehouse_name, available_qty}]} Tersedia per gudang, terbanyak dulu — jumlahnya sama
    persis dengan `available_by_owner`. G1-D (SO-01): dipakai layar pemenuhan, yang dulu membaca saldo mentah (gudang
    nonaktif dan cadangan makloon ikut ditawarkan)."""
    names = {wid: w.get("name") or wid for wid, w in (await warehouse_map()).items()}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for s in sorted(await segments([product_id]), key=lambda x: (-x["available_qty"], x["warehouse_id"])):
        qty = round(float(s["available_qty"]), 2)
        if qty > EPS:
            out.setdefault(s["owner_entity_id"], []).append({
                "warehouse_id": s["warehouse_id"], "warehouse_name": names.get(s["warehouse_id"], s["warehouse_id"]),
                "available_qty": qty})
    return out


def segment_index(segs: List[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    """{(product_id, warehouse_id, owner_entity_id): segmen} — untuk endpoint yang menampilkan baris saldo."""
    return {(s["product_id"], s["warehouse_id"], s["owner_entity_id"]): s for s in segs}


def adjust_balance_row(b: Dict[str, Any], idx: Dict[tuple, Dict[str, Any]]) -> Dict[str, Any]:
    """Baris saldo mentah → `available_qty` menurut definisi tunggal (cadangan makloon dikurangi). Baris di gudang
    yang tidak dihitung (non-aktif / uji / yatim) diberi `counted=false` dan Tersedia 0."""
    from services.stok_pilih_roll import untuk_layar
    k = (b.get("product_id"), b.get("warehouse_id"), b.get("owner_entity_id") or DEFAULT_ENTITY_ID)
    s = idx.get(k)
    b["balance_available_qty"] = round(float(b.get("available_qty") or 0), 2)
    if s is None:
        b["counted"] = False
        b["makloon_reserved_qty"] = 0.0
        b["available_qty"] = 0.0
        return b
    b["counted"] = True
    b["makloon_reserved_qty"] = round(s.get("makloon_reserved_qty", 0.0), 2)
    b["makloon_locked_qty"] = round(s.get("makloon_locked_qty", 0.0), 2)
    b["janji_qty"] = round(s.get("janji_qty", 0.0), 2)   # G5-B — sudah tiba untuk pesanan yang menunggu (di dalam "Dipesan")
    if b["janji_qty"] > 0:
        b["roll_count"] = int(s["available_rolls"])
    b["reserved_qty"] = round(s.get("reserved_qty", 0.0), 2)   # FIX-9 — kunci makloon pindah ke "Cadangan makloon"
    b["available_qty"], b["pilih_roll_qty"] = round(max(s["available_qty"], 0.0), 2), round(s["pilih_roll_qty"], 2)
    b["pilih_roll"] = untuk_layar(s["pilih_roll"])
    if s["pilih_roll_qty"] > 0:
        b["roll_count"] = int(s["available_rolls"])
    if s["disisihkan_qty"] > 0 or s["lain_qty"] > 0:   # STOK-1 — disebut terpisah dari Tersedia
        b["roll_count"], b["disisihkan_qty"], b["lain_qty"] = int(s["available_rolls"]), round(s["disisihkan_qty"], 2), round(s["lain_qty"], 2)
    return b
