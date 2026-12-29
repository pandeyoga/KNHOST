"""Inventory router: balances (owner-aware), rolls (SSOT), movements, history."""
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from db import db
from dependencies import require_permission, require_any_permission, audit
from core_utils import new_id, now_iso, DEFAULT_ENTITY_ID, strip_cost_fields
from entity_scope import entity_ctx, pt_disaring, resolve_list_scope, resolve_scope_ids
from pagination import is_paged, get_page_params, merge_query, fetch_page, envelope
from services.cari_dokumen import saring_cari
from schemas import RollPayload
from services.roll_service import rebuild_balance
import services.roll_service as roll_service
from services import roll_cost_history as _roll_cost_history
from services.fulfillment_service import status_board as _status_board
from services.stock_analytics_service import compute_stock_analytics
from services.location_service import flatten_bins, putaway_queue, putaway_roll
from services.movement_label_service import attach_source_labels, attach_counterparty_labels
import domain_registry as _dr        # Fase A · R7 — SSOT enum/snapshot domain
from request_context import active_entity_or

router = APIRouter(prefix="/api")


class PutawayPayload(BaseModel):
    roll_id: str
    bin_id: str
    override_reason: str = ""
    seen_bin_id: Optional[str] = None   # G3-C — rak roll waktu pengirim melihatnya ("" = belum di rak); None = tidak diperiksa


class FixLocationPayload(BaseModel):
    bin_id: str = ""
    reason: str


class RollCorrectPayload(BaseModel):
    """ADAPTASI P4 — Ubah data roll: `changes` ⊆ {qty, unit, lot, grade, bin_id, note}; `expected` = data yang dilihat."""
    changes: Dict[str, Any] = {}
    reason: str = ""
    expected: Dict[str, Any] = {}


async def _pastikan_lihat_rak(actor: Dict[str, Any], pesan: str) -> None:
    """STOK-1 — rak, dokumen asal, dan riwayat roll hanya bagi pemegang `field_visibility.rak`."""
    from services.field_visibility import hidden_for_user
    if "rak" in await hidden_for_user(actor):
        raise HTTPException(status_code=403, detail=pesan)


@router.get("/inventory/rolls/{roll_id}/journey-timeline")
async def roll_journey_timeline(roll_id: str, request: Request) -> Dict[str, Any]:
    """JEJAK BARANG / INFO ROLL (ADAPTASI P3) — satu fungsi dengan C5 (`roll_timeline_service.roll_info`): kartu roll,
    dokumen terkait, riwayat. Cakupan PT **dan** gudang lokasi kerja pengguna; di luar cakupan = 404 (tanpa isi)."""
    actor = await require_permission(request, "inventory", "view")
    ctx = await entity_ctx(request)
    from services import location_scope
    from services import roll_timeline_service as rts
    await _pastikan_lihat_rak(actor, "Kartu roll dibuka oleh gudang. Stok dan rollnya bisa dilihat di Stok Barang.")
    out = await rts.roll_info(roll_id, entity_ids=resolve_scope_ids(ctx, None),
                              warehouse_ids=await location_scope.warehouse_ids_for(actor))
    if out is None:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan di PT dan lokasi kerja Anda.")
    return {**out, **await rts.izin_aksi(actor)}


@router.post("/inventory/rolls/{roll_id}/correct")
async def roll_correct(roll_id: str, payload: RollCorrectPayload, request: Request) -> Dict[str, Any]:
    """ADAPTASI P4 — Ubah data roll dari ERP (`roll_correction_service.correct_roll`, sama dengan C5). Cakupan PT +
    lokasi kerja (di luar = 404). Roll berubah sejak dilihat → 409 `{code: ROLL_CHANGED, roll: <terbaru>}`."""
    actor = await require_permission(request, "inventory", "correct_roll")
    ctx = await entity_ctx(request)
    from services import location_scope
    from services import roll_correction_service as rcor
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "owner_entity_id": 1, "warehouse_id": 1})
    whs = await location_scope.warehouse_ids_for(actor)
    if not roll or roll.get("owner_entity_id") not in resolve_scope_ids(ctx, None) \
            or (whs is not None and roll.get("warehouse_id") not in whs):
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan di PT dan lokasi kerja Anda.")
    return await rcor.correct_roll(roll_id, changes=payload.changes, reason=payload.reason, expected=payload.expected,
                                   actor=actor, source="erp")


@router.get("/inventory/movement-types")
async def movement_types(request: Request) -> Dict[str, Any]:
    """ADAPTASI P0 — katalog jenis mutasi tunggal (`services/movement_catalog.py`) untuk layar: label, arah, fisik,
    `tampil_filter` (False = jenis data lama/skrip uji: label tetap dipakai, tidak ditawarkan di penyaring).
    `status_fisik` = status roll yang dihitung saldo fisik gudang (B-6)."""
    await require_permission(request, "inventory", "view")
    from services import movement_catalog as mc
    return {"types": [{"code": k, "label": v["label"], "arah": v["arah"], "fisik": v["fisik"],
                       "tampil_filter": k not in mc.TANPA_PENYARING}
                      for k, v in mc.MOVEMENT_TYPES.items()],
            "status_fisik": list(mc.status_fisik())}


@router.get("/inventory/adaptasi/status")
async def adaptasi_status(request: Request) -> Dict[str, Any]:
    """ADAPTASI — mode adaptasi PT konteks, izin mode adaptasi pengguna, dan tujuan Barang Keluar Manual.
    Dipakai layar untuk menampilkan menu BMM/BKM dan tombol Ubah data roll (ERP/C5).
    Tujuan hanya dibaca bila mode PT itu MENYALA (tinjauan P1c 7): pengaturan tujuan tak terbaca → 503 gagal tertutup
    hanya untuk PT yang memakai Barang Keluar Manual; PT bermode mati menerima `tujuan_keluar: []`."""
    actor = await require_permission(request, "inventory", "view")
    from dependencies import has_permission
    from services import adaptasi_service as adp
    ctx = await entity_ctx(request)
    eid = ctx.active_entity_id or ""
    pts = [eid]
    if ctx.lintas_pt_gudang:   # G3-A — bekerja per gudang: menyala bila salah satu PT memakainya (`pt_aktif` = pilihan pemilik)
        pts = [p for p in ctx.allowed_entity_ids if await adp.mode_aktif(p)]
        eid = eid if eid in pts else (pts[0] if pts else eid)
    aktif = await adp.mode_aktif(eid)
    return {"aktif": aktif, "entity_id": eid, "pt_aktif": pts if aktif else [],
            "izin": {"manual_in": await has_permission(actor, "inventory", "manual_in"),
                     "manual_out": await has_permission(actor, "inventory", "manual_out"),
                     "correct_roll": await has_permission(actor, "inventory", "correct_roll")},
            "tujuan_keluar": await adp.tujuan_keluar(eid) if aktif else []}


@router.get("/inventory/rolls/{roll_id}/cost-history")
async def roll_cost_history_endpoint(roll_id: str, request: Request) -> Dict[str, Any]:
    """RIWAYAT NILAI (HPP) satu roll — siapa mengubahnya, kapan, dan atas dasar apa.

    KENAPA ADA (2026-06): nilai sebuah roll bisa berubah dari beberapa arah (migrasi
    startup, revaluasi retur/pembelian antar-PT, voucher biaya masuk). Selama
    perubahan itu tak berjejak, satu-satunya cara mengetahui "kenapa roll ini bernilai
    Rp 90.000" adalah membaca kode — dan itulah yang membuat selisih Rp 900.000 di
    buku CV Kanda Suka bertahan berbulan-bulan.
    """
    # T1 DIBAYAR (2026-06c): izinnya dulu HANYA `wms.view`, sementara layar yang
    # menampilkan data ini (Buku Besar → Rekonsiliasi Persediaan) dibuka peran
    # **finance** yang tidak punya izin gudang → 403 dan buktinya mustahil terlihat.
    # Nilai persediaan adalah urusan akuntansi, bukan hanya gudang.
    await require_any_permission(request, [("wms", "view"), ("accounting", "view"),
                                           ("product", "view")])
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    ctx = await entity_ctx(request)
    owner = roll.get("owner_entity_id") or roll.get("entity_id") or ""
    if owner and not ctx.can_access(owner):
        raise HTTPException(status_code=403, detail="Roll ini milik badan usaha lain.")
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(ctx, roll.get("warehouse_id"), "membuka roll di gudang ini")   # G3-A
    rows = await _roll_cost_history.history(roll_id)
    return {"roll_id": roll_id, "roll_no": roll.get("roll_no", ""),
            "unit_cost": float(roll.get("unit_cost") or 0),
            "base_unit_cost": float(roll.get("base_unit_cost") or 0),
            "length_remaining": float(roll.get("length_remaining") or 0),
            "cost_basis": roll.get("cost_basis") or {},
            "count": len(rows), "history": rows}


@router.get("/inventory/putaway/queue")
async def get_putaway_queue(request: Request, warehouse_id: Optional[str] = None, entity_id: Optional[str] = None,
                            skip: int = 0, limit: int = 100) -> Dict[str, Any]:
    """Fase 5 — antrean putaway: roll fisik yang belum ditempatkan ke bin.
    FIX-2 (B1b UI-46) — berhalaman (bawaan 100, maks 500) + `total` sungguhan + `total_building` (gedung, semua PT —
    angka agregat sama dengan KPI) + `truncated`; dulu `to_list(500)` diam-diam (Jakarta 4.700 roll tampil "(500)")."""
    await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    from services.location_service import putaway_queue_counts
    lim = max(1, min(int(limit or 100), 500))
    sk = max(0, int(skip or 0))
    rolls = await putaway_queue(warehouse_id, ctx, entity_id, limit=lim, skip=sk)
    counts = await putaway_queue_counts(warehouse_id, ctx, entity_id)
    return {"count": len(rolls), "rolls": rolls, "skip": sk, "limit": lim, **counts,
            "truncated": counts["total"] > sk + len(rolls)}


@router.get("/inventory/putaway/arrivals")
async def get_putaway_arrivals(request: Request, warehouse_id: str, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """GUDANG-2 — kedatangan yang rollnya belum punya rak di gudang ini, supaya satu kedatangan ditaruh sekali jalan."""
    actor = await require_permission(request, "warehouse", "view")
    ctx = await entity_ctx(request)
    from services import location_scope
    from services.location_service import kedatangan_belum_dirak
    await location_scope.assert_warehouse(actor, warehouse_id, "melihat roll di gudang ini")
    return {"items": await kedatangan_belum_dirak(warehouse_id, ctx, entity_id)}


@router.post("/inventory/putaway")
async def do_putaway(payload: PutawayPayload, request: Request) -> Dict[str, Any]:
    """Fase 5 — tempatkan/pindahkan roll ke bin (SSOT-safe: hanya ubah bin_id)."""
    actor = await _roll_wh_guard(request, payload.roll_id, "update", "menempatkan roll di gudang ini")
    ov = {"reason": payload.override_reason} if payload.override_reason.strip() else None
    res = await putaway_roll(payload.roll_id, payload.bin_id, actor=actor, override=ov, seen_bin_id=payload.seen_bin_id)
    await audit(actor["name"], "roll_putaway", "inventory_roll", payload.roll_id,
                {"bin_id": res["bin_id"], "from_bin": res.get("from_bin"), "capacity_override": res.get("capacity_override")})
    return res


async def _roll_wh_guard(request: Request, roll_id: str, perm: str, action: str) -> Dict[str, Any]:
    actor = await require_permission(request, "warehouse", perm)
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "warehouse_id": 1, "owner_entity_id": 1})
    if not roll:
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    ctx = await entity_ctx(request)
    if roll.get("owner_entity_id") and not ctx.can_access(roll["owner_entity_id"]):
        raise HTTPException(status_code=403, detail="Roll ini milik badan usaha lain.")
    from services import location_scope
    await location_scope.assert_warehouse(actor, roll.get("warehouse_id", ""), action)
    return actor


@router.get("/inventory/putaway/evaluate")
async def evaluate_putaway(roll_id: str, bin: str, request: Request) -> Dict[str, Any]:
    """P02 — pratinjau kelayakan bin (rules efektif, kapasitas roll); server tetap revalidasi saat simpan."""
    await _roll_wh_guard(request, roll_id, "view", "memeriksa bin di gudang ini")
    from services.location_service import evaluate_target
    return await evaluate_target(roll_id, bin)


@router.get("/inventory/putaway/suggest")
async def suggest_putaway(roll_id: str, request: Request, limit: int = 8) -> Dict[str, Any]:
    """P02 — saran bin valid: SKU+lot sama → SKU sama → kosong → lainnya."""
    await _roll_wh_guard(request, roll_id, "view", "melihat saran bin di gudang ini")
    from services.location_service import suggest_for_roll
    return await suggest_for_roll(roll_id, max(1, min(limit, 30)))


@router.post("/inventory/rolls/{roll_id}/fix-location")
async def fix_roll_location(roll_id: str, payload: FixLocationPayload, request: Request) -> Dict[str, Any]:
    """P02 — koreksi alamat yatim (bin tidak ada di master) berjejak + beralasan."""
    actor = await _roll_wh_guard(request, roll_id, "update", "mengoreksi alamat di gudang ini")
    from services.location_service import fix_orphan
    res = await fix_orphan(roll_id, payload.bin_id, payload.reason, actor)
    await audit(actor["name"], "roll_location_corrected", "inventory_roll", roll_id,
                {"from_bin": res.get("from_bin"), "to_bin": res.get("bin_id"), "reason": payload.reason})
    return res


async def _entity_map() -> Dict[str, Dict[str, Any]]:
    return {e["id"]: e for e in await db.business_entities.find({}, {"_id": 0}).to_list(100)}


@router.get("/inventory/stock-analytics")
async def stock_analytics(
    request: Request,
    entity_id: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    category: Optional[str] = None,
) -> Dict[str, Any]:
    """Fase 5 — Stock Analytics: klasifikasi Fast/Slow/Dead + aging + kecepatan jual.
    READ-ONLY, entity-scoped, ambang batas configurable (config_service)."""
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    res = await compute_stock_analytics(ctx, entity_id=entity_id, warehouse_id=warehouse_id, category=category)
    # 07-G1 — nilai persediaan diturunkan dari harga pokok roll: hanya untuk pemegang izin HPP (`costing.view`),
    # mekanisme yang sama dengan `strip_cost_fields`. Selain itu kelas/qty/umur tetap, nilai dibuang.
    from core_utils import COST_SAFE_ROLES
    if (actor.get("role") or "") not in COST_SAFE_ROLES:
        from services.stock_analytics_service import redact_values
        res = redact_values(res)
    return res


@router.get("/inventory/status-board")
async def inventory_status_board(
    request: Request,
    product_id: Optional[str] = None,
    owner_entity_id: Optional[str] = None,
    site_id: Optional[str] = None,
    tab: str = "",
    ringkas: bool = False,
    segar: bool = False,
) -> Any:
    """Sub-fase 1.4 — Inventory Status Board.

    G5-D — dengan `page`: satu halaman (`tab`, cari lewat `q`), hanya barang di halaman itu yang dihitung. `ringkas=true`:
    hitungan tab dan total untuk semua barang, disimpan sebentar (`segar=true` menghitung baru). Tanpa keduanya semua barang
    sebagai larik seperti dulu.

    Ringkasan per produk: on_hand / available / reserved / incoming / ATP,
    di-breakdown per entitas pemilik & gudang, plus indikator peluang
    pemenuhan lintas-entitas (inter-company)."""
    actor = await require_permission(request, "product", "view")
    # FASE E-0/E-5 (E5.1) — peran non-lintas hanya melihat rincian entitasnya sendiri
    # + angka grup sebagai agregat (`global_total`). Dulu papan ini membocorkan
    # rincian stok per gudang milik PT lain ke sales.
    ctx = await entity_ctx(request)
    owner_entity_id = pt_disaring(ctx, owner_entity_id)
    from dependencies import has_permission
    from services import papan_stok, stock_figures as _sf
    # FIX-2 (B1 UI-06/UI-40, K-B1-03) — dua angka per produk {LOKAL, GLOBAL} dari SATU layanan: "Habis" di komputer dan HP dihitung dari
    # angka yang sama dan menyebut cakupannya.
    lokal = await _sf.viewer_scope(ctx, site_id=site_id or "",
                                   entity_id=owner_entity_id if owner_entity_id and owner_entity_id != "all" else "")
    from services.stock_availability import low_stock_qty
    cakupan = _sf.cakupan_stok(ctx, owner_entity_id or "")   # STOK-1 — PT yang dipilih dan gudang yang dilihat (T-41)
    low = await low_stock_qty()
    from services.field_visibility import hidden_for_user
    tanpa_mutu = "grade" in await hidden_for_user(actor)
    # V1 — dua versi satu warna = satu baris bagi yang tidak melihat pemasoknya; `gabung` = {barang yang tampil: semua versinya}.

    async def baris(barang: Optional[List[str]] = None, gabung: Optional[Dict[str, List[str]]] = None, rinci: bool = True) -> List[Dict[str, Any]]:
        perlu = barang if not gabung else [x for p in barang or [] for x in gabung.get(p, [p])]
        b = await _sf.bahan(perlu)
        rows = await _status_board(visible_entity_ids=cakupan["entity_ids"], cross_entity_detail=ctx.is_cross_entity, product_ids=perlu, b=b,
                                   pt_dikenal=ctx.allowed_entity_ids, gudang=cakupan["warehouse_ids"], rinci=rinci, terbatas=cakupan["terbatas"])
        figs = await _sf.figures_for([r["product_id"] for r in rows], lokal, [s for ss in b.segs.values() for s in ss], {r["product_id"]: r["unit"] for r in rows})
        for r in rows:
            r["stock_figures"] = figs.get(r["product_id"])
            r["stock_scope_label"] = lokal["label"]
            r["sisa"] = _sf.tanpa_sebab(r["sisa"]) if tanpa_mutu else r["sisa"]
            r["state"] = _sf.keadaan_stok(r["total_available"], r["total_on_hand"], (r.get("total_reserved") or 0) + (r.get("total_committed") or 0), low,
                                         r.get("total_pilih_roll") or 0)
        return papan_stok.satukan(rows, gabung) if gabung else rows

    # G5-D — barang yang tampil = barang yang tampil di katalog pelaku ({} = tanpa batas: admin, gudang, MD).
    katalog = await papan_stok.saring_pelaku(actor)

    async def semua_baris(rinci: bool = False) -> List[Dict[str, Any]]:
        rows = await baris(rinci=rinci)
        boleh = set(await db.products.distinct("id", katalog)) if katalog else None
        return rows if boleh is None else [r for r in rows if r["product_id"] in boleh]

    if product_id:
        if katalog and not await db.products.find_one({"$and": [{"id": product_id}, katalog]}, {"_id": 0, "id": 1}):
            return []
        return await baris([product_id])
    paged = "page" in request.query_params
    if not (ringkas or paged):
        return await semua_baris(rinci=True)
    angka = None
    if ringkas or tab in papan_stok.TAB:
        kunci = (db.name, ctx.is_cross_entity, tanpa_mutu, str(cakupan), str(lokal), str(katalog))
        angka = await papan_stok.angka_tab(kunci, semua_baris, segar)
    if ringkas:
        nilai = await has_permission(actor, "costing", "view")
        return {**angka["ringkas"], **({"nilai": await papan_stok.nilai(kunci, cakupan, segar)} if nilai else {})}
    page, page_size, q, _ = get_page_params(request)
    barang, total, gabung = await papan_stok.barang_halaman(q, (angka or {}).get("id", {}).get(tab), page, page_size, actor)
    return envelope(await baris(barang, gabung) if barang else [], total, page, page_size)


@router.get("/inventory/low-stock-summary")
async def inventory_low_stock_summary(request: Request, owner_entity_id: Optional[str] = None,
                                      limit: int = 50) -> Dict[str, Any]:
    """K-04 (keputusan pemilik 26 Okt 2026) — "Stok rendah" dengan definisi TUNGGAL (`services/stock_availability`):
    per produk per badan usaha, 0 < Tersedia < 100 satuan dasar; Tersedia = papan stok. Dipakai Operasi Gudang."""
    await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    from services.stock_availability import low_stock_summary
    from services.lingkup_gudang import gudang_dilihat
    return await low_stock_summary(resolve_scope_ids(ctx, owner_entity_id), limit=max(0, min(int(limit or 0), 500)),
                                   gudang=gudang_dilihat(ctx) if ctx.lintas_pt_gudang else None)


# G5-D — kolom `ringkas` (dibaca layar Produksi Sendiri; layar Stok memakai papan, STOK-1): selalu dikirim / dikirim bila berisi.
_SALDO_WAJIB = ("id", "product_id", "sku", "product_name", "base_unit", "warehouse_id", "warehouse_name", "warehouse_city",
                "owner_entity_id", "owner_entity_name", "on_hand_qty", "reserved_qty", "available_qty", "state")
_SALDO_BILA_ADA = ("committed_qty", "picked_qty", "packed_qty", "hold_qty", "quarantine_qty", "blocked_qty", "damaged_qty",
                   "wip_qty", "subcon_qty", "makloon_reserved_qty", "on_hand_roll_count", "roll_count", "supplier_codes")


@router.get("/inventory/balances")
async def list_balances(request: Request, owner_entity_id: Optional[str] = None,
                        location_view: bool = False, product_id: Optional[str] = None,
                        ringkas: bool = False) -> List[Dict[str, Any]]:
    """`ringkas=1` (G5-D): hanya kolom yang dibaca layar Stok, isian nol/kosong tidak dikirim; angkanya sama."""
    await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    # G3-B — `product_id`: saldo satu barang saja (tab Stok di HP), cakupan & angkanya sama dengan daftar penuh.
    query: Dict[str, Any] = resolve_list_scope("inventory_balances", {"product_id": product_id} if product_id else {}, ctx, owner_entity_id)
    if location_view:   # FIX-1 (K-B1-01) — layar stok WMS meminta saringan lokasi kerja (bilah cakupan)
        from services import location_scope
        query = location_scope.narrow_view("inventory_balances", query, await location_scope.view_for(ctx))
    # KN-D25 — batas 2.000 baris DIBERI PENANDA (header X-Truncated + X-Total-Count) dan join
    # produk hanya untuk produk yang memang muncul (tidak lagi dipangkas 1.000 → baris ke-1.001
    # tanpa nama/SKU).
    _LIMIT = 2000
    total = await db.inventory_balances.count_documents(query)
    balances = await db.inventory_balances.find(query, {"_id": 0}).limit(_LIMIT).to_list(_LIMIT)
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(1000)}
    _pids = list({b.get("product_id") for b in balances if b.get("product_id")})
    products = {p["id"]: p for p in await db.products.find({"id": {"$in": _pids}}, {"_id": 0}).to_list(len(_pids) or 1)}
    from starlette.responses import JSONResponse as _JSON
    # FASE SL — alias supplier ikut ke tabel stok (kode & nama versi pabrik).
    from services.supplier_item_service import attach_supplier_codes
    await attach_supplier_codes(list(products.values()))
    entities = await _entity_map()
    # FIX-2 (B3a SSOT-4/STK-5 D2) — kolom "Tersedia" menurut SATU definisi (`stock_figures`): cadangan makloon
    # dikurangi per segmen (aturan alokasi tunggal), gudang non-aktif/uji/yatim → `counted=false`, Tersedia 0.
    # Angka saldo mentah tetap dikirim sebagai `balance_available_qty` (diagnosa).
    from services import stock_figures as _sf
    from services.stock_availability import low_stock_qty
    _idx, _low = _sf.segment_index(await _sf.segments(_pids)), await low_stock_qty()
    result = []
    for b in balances:
        _sf.adjust_balance_row(b, _idx)
        b["warehouse_name"] = warehouses.get(b["warehouse_id"], {}).get("name", "")
        b["warehouse_city"] = warehouses.get(b["warehouse_id"], {}).get("city", "")
        p = products.get(b["product_id"], {})
        b["sku"] = p.get("sku", "")
        b["product_name"] = p.get("name", "")
        b["supplier_codes"] = p.get("supplier_codes", [])
        b["base_unit"] = p.get("base_unit", "meter")  # F2 (UoM SSOT) — untuk tampilan "X roll / Y base_unit"
        owner = b.get("owner_entity_id", DEFAULT_ENTITY_ID)
        b["owner_entity_id"] = owner
        b["owner_entity_name"] = entities.get(owner, {}).get("short_name") or entities.get(owner, {}).get("legal_name", owner)
        b["state"] = _sf.keadaan_stok(b.get("available_qty"), b.get("on_hand_qty"), sum(float(b.get(k) or 0) for k in _sf.UNTUK_PESANAN), _low,
                                      b.get("pilih_roll_qty") or 0)
        result.append({k: b[k] for k in _SALDO_WAJIB if k in b} | {k: b[k] for k in _SALDO_BILA_ADA if b.get(k)} if ringkas else b)
    return _JSON(result, headers={"X-Total-Count": str(total),
                                  "X-Truncated": "1" if total > len(result) else "0"})


async def _rolls_query(actor: Dict[str, Any], ctx: Any, *, product_id: Any = None,
                       warehouse_id: Optional[str] = None, owner_entity_id: Optional[str] = None,
                       status: Optional[str] = None, lot: Optional[str] = None, line: str = "", check: str = "",
                       location_view: bool = False, bin_id: Optional[str] = None,
                       physical: bool = False, warna: str = "", grade: str = "", asal: str = "", stok: bool = False,
                       keadaan: str = "") -> Dict[str, Any]:
    """Kueri daftar roll (satu sumber untuk `/inventory/rolls` & `/inventory/roll-groups` — FIX-5).
    `physical` = roll fisik di gudang (status fisik & panjang > 0), bila `status` tidak dipilih. `stok` = roll yang dihitung di layar Stok, juga yang
    di jalan (STOK-1, `keadaan_roll.klausa_cakupan`). `keadaan` = satu kartunya, "belum_bisa", atau salah satu sebabnya."""
    query: Dict[str, Any] = {}
    from services import keadaan_roll
    barang = None if not product_id else list(product_id) if isinstance(product_id, list) else [product_id]
    if keadaan:
        if keadaan not in keadaan_roll.LABEL and keadaan not in keadaan_roll.SEBAB:
            raise HTTPException(status_code=400, detail="Keadaan roll itu tidak dikenal.")
        query["$and"] = [await keadaan_roll.klausa(keadaan, barang)]
    if physical and not status:
        from services.location_service import klausa_fisik
        query.update(klausa_fisik())
    if barang:
        query["product_id"] = barang[0] if len(barang) == 1 else {"$in": barang}
    if warehouse_id:
        query["warehouse_id"] = warehouse_id
    if status:
        query["status"] = status
    if lot == "__none__":   # FIX-5 — kelompok "(tanpa lot)" di tampilan kelompok
        query["lot"] = {"$in": [None, ""]}
    elif lot:
        query["lot"] = lot
    if bin_id is not None:   # FIX-5 — rincian per alamat di tampilan kelompok ("" = belum ditempatkan)
        query["bin_id"] = bin_id if bin_id and bin_id != "__none__" else {"$in": [None, ""]}
    if asal:   # GUDANG-2 — roll dari satu dokumen kedatangan (`/inventory/putaway/arrivals`)
        from services.location_service import klausa_kedatangan
        query["$and"] = [*(query.get("$and") or []), klausa_kedatangan(asal)]
    if warna:   # G3-A (G2 pemilik) — saringan roll menurut warna barangnya
        from services.saringan_gudang import produk_warna
        pids = await produk_warna(warna)
        query["$and"] = [*(query.get("$and") or []), {"product_id": {"$in": pids}}]
    if grade:
        from services.field_visibility import hidden_for_user
        if "grade" not in await hidden_for_user(actor):   # grade yang dirahasiakan tidak boleh menjadi penyaring
            query["grade"] = grade
    if check == "no_mdq":
        query["md_quality_checked"] = {"$ne": True}
    elif check == "mdq_sampling":
        query["md_quality_via_sampling"] = {"$exists": True}
    elif check == "no_4point":
        query["inspected_4point"] = {"$ne": True}
    elif check == "grade_kosong":   # LN-012 — yang perlu diisi gudang atau QC; toko berbatas mutu tidak bisa memakainya
        from services.stok_pilih_roll import saring_belum_diisi
        query["$and"] = [*(query.get("$and") or []), await saring_belum_diisi()]
    if stok:
        from services.stock_figures import cakupan_stok
        query["$and"] = [*(query.get("$and") or []), await keadaan_roll.klausa_cakupan(cakupan_stok(ctx, owner_entity_id or ""), barang)]
    else:
        query = resolve_list_scope("inventory_rolls", query, ctx, owner_entity_id)
    # FIX-1 (K-B1-01) — layar roll WMS (Operasi Gudang › Stok, HP) meminta saringan lokasi kerja (`location_view=1`);
    # pemilih gudang eksplisit (`warehouse_id`) tetap menang. Pemakai lain (rekonsiliasi Finance, R&D) tidak berubah.
    if location_view and not warehouse_id and not stok:
        from services import location_scope
        query = location_scope.narrow_view("inventory_rolls", query, await location_scope.view_for(ctx))
    # FASE L — pagar lini di Daftar Roll. Roll lama tanpa lini TETAP terlihat, kalau
    # tidak layar gudang mendadak kosong bagi staf ber-lini (user story L.G #4).
    from services import line_scope as _lines
    return _lines.narrow(query, actor, line)


ROLL_SEARCH_FIELDS = ("roll_no", "lot", "dye_lot", "batch", "grade", "consignor_ref")
# FIX-7 (FIX-5 §8.1: cari roll 2,0–2,5 dtk pada 346.700 roll) — dulu `$or` 6 regex "mengandung" (tanpa index) +
# product_id → pindai penuh koleksi DUA kali (hitung + halaman). Kini HASIL SAMA (regex & aturan kutip yang sama,
# `search_pattern`) tetapi tiap cabang memakai index:
#   * field berkardinalitas sedang (lot, dye_lot, batch, grade, consignor_ref): nilai berbeda dibaca lewat index
#     (`distinct` = DISTINCT_SCAN, ratusan–ribuan nilai), dicocokkan di Python → `{field: {$in: nilai}}`;
#   * nomor roll (unik per roll): regex dievaluasi di KUNCI index `kn_roll_no_1` saja (kueri tertutup, tanpa membaca
#     dokumen) sekali → `{roll_no: {$in: nomor}}`; bila cocok > `_ROLL_NO_IN_MAX` (cari terlalu umum) kembali ke
#     regex (hasil tetap sama, hanya lebih lambat);
#   * EPC (baru): teks heksadesimal ≥ 16 karakter dicari persis di `rfid_tags.epc` → roll pemilik tag.
_DISTINCT_SEARCH_FIELDS = ("lot", "dye_lot", "batch", "grade", "consignor_ref")
_ROLL_NO_IN_MAX = 5000
_EPC_RE = re.compile(r"^[0-9A-Fa-f]{16,}$")


async def _roll_search(qry: Dict[str, Any], text: str, products: Dict[str, Dict[str, Any]],
                       hidden: Optional[set] = None) -> Dict[str, Any]:
    """`hidden` = atribut tersembunyi pelaku (`field_visibility.hidden_for_user`). KODE (R-11) — cari bebas tidak boleh
    menjadi penyaring atribut yang dirahasiakan: SKU dicocokkan dalam bentuk TERSAMAR (`cocok_cari_produk`) dan cabang
    field roll yang tersembunyi (grade; lot/dye_lot/batch) dilewati — pola `field_visibility.QUERY_KEYS`."""
    if not text:
        return qry
    from services.field_visibility import KEYS as _VIS_KEYS
    from services.kode_produk_service import cocok_cari_produk
    hidden = set(hidden or ())
    rahasia = frozenset().union(*(_VIS_KEYS[h] for h in hidden if h in _VIS_KEYS))
    from pagination import search_pattern
    pattern = search_pattern(text)
    rx = re.compile(pattern, re.IGNORECASE)
    mongo_rx = {"$regex": pattern, "$options": "i"}
    branches: List[Dict[str, Any]] = []
    # nomor roll — kueri tertutup pada index (hanya kunci), dibatasi
    try:
        nos = await (db.inventory_rolls.find({"roll_no": mongo_rx}, {"_id": 0, "roll_no": 1})
                     .hint("kn_roll_no_1").limit(_ROLL_NO_IN_MAX + 1).to_list(_ROLL_NO_IN_MAX + 1))
        hit = sorted({r["roll_no"] for r in nos if isinstance(r.get("roll_no"), str)})
        branches.append({"roll_no": mongo_rx} if len(nos) > _ROLL_NO_IN_MAX else {"roll_no": {"$in": hit}})
    except Exception:  # noqa: BLE001 — index belum ada (DB baru) → regex biasa, hasil sama
        branches.append({"roll_no": mongo_rx})
    for field in _DISTINCT_SEARCH_FIELDS:
        if field in rahasia:
            continue
        try:
            vals = await db.inventory_rolls.distinct(field)
        except Exception:  # noqa: BLE001 — distinct > 16 MB / gagal → regex biasa
            branches.append({field: mongo_rx})
            continue
        hit = [v for v in vals if isinstance(v, str) and rx.search(v)]
        if hit:
            branches.append({field: {"$in": hit}})
    # Cari juga lewat nama/SKU produk (tak tersimpan di roll → resolusi product_id); KODE §5.7 — SKU seperti terlihat
    # pelaku, atau kode lama produk (`kode_lama`, cocok persis) sesudah ganti kode.
    match_pids = [pid for pid, p in products.items() if cocok_cari_produk(p, text, hidden)]
    if match_pids:
        branches.append({"product_id": {"$in": match_pids}})
    if _EPC_RE.match(text.strip()):
        rids = [t["roll_id"] async for t in db.rfid_tags.find({"epc": text.strip().upper()}, {"_id": 0, "roll_id": 1})
                if t.get("roll_id")]
        if rids:
            branches.append({"id": {"$in": rids}})
    branches = [b for b in branches if not (isinstance(next(iter(b.values())), dict)
                                            and next(iter(b.values())).get("$in") == [])]
    return merge_query(qry, {"$or": branches} if branches else {"id": {"$in": []}})


def _pids_kode_lama(products: Dict[str, Dict[str, Any]], text: str) -> set:
    """KODE (spec §5.7) — produk yang salah satu `kode_lama`-nya sama persis dengan teks cari (tanpa peka huruf besar)."""
    from services.kode_produk_service import cocok_kode_lama
    t = (text or "").strip()
    return {pid for pid, p in products.items() if cocok_kode_lama(p, t)} if t else set()


@router.get("/inventory/rolls")
async def list_rolls(
    request: Request,
    product_id: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    owner_entity_id: Optional[str] = None,
    status: Optional[str] = None,
    lot: Optional[str] = None,
    line: str = "",
    q: str = "",
    limit: int = 5000,
    skip: int = 0,
    check: str = "",
    location_view: bool = False,
    bin_id: Optional[str] = None,
    scope: str = "",
    warna: str = "",
    grade: str = "",
    asal: str = "",
    keadaan: str = "",
    gabung: str = "",
) -> Any:
    """Daftar roll fisik (SSOT) dengan filter owner/lot/status/warehouse.
    UAT 24 Okt (P11.4) — `check`: no_mdq (belum dicek MD Quality) · mdq_sampling · no_4point (belum 4-point) · grade_kosong.
    STOK-1 — `scope=stok`: roll yang dihitung di layar Stok; `keadaan`: satu kartunya. Tiap baris berisi keadaan dan pemegangnya
    (`keadaan_roll.tandai`). Pembaca tanpa izin rak hanya menerima `keadaan_roll.UNTUK_SALES`: kotanya, tanpa rak, gudang, PO, dan pemegang rollnya.

    OPT-IN paginasi: bila ?page/?page_size hadir → envelope {items,total,...};
    kalau tidak → array telanjang (kompatibel mundur)."""
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    barang = [x for x in dict.fromkeys([product_id or "", *(i.strip() for i in gabung.split(","))]) if x][:20]   # `gabung` = versi lain warna itu (V1)
    query = await _rolls_query(actor, ctx, product_id=barang if len(barang) > 1 else product_id, warehouse_id=warehouse_id,
                               owner_entity_id=owner_entity_id, status=status, lot=lot, line=line, check=check,
                               location_view=location_view, bin_id=bin_id, physical=scope == "physical",
                               warna=warna, grade=grade, asal=asal, stok=scope == "stok", keadaan=keadaan)

    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    products = {p["id"]: p for p in await db.products.find(   # KODE M-1 — grade: cari nama tanpa akhiran grade
        {}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "kode_lama": 1, "grade": 1, "variant_attrs.grade": 1}).to_list(None)}
    entities = await _entity_map()

    def _enrich(rows: List[Dict[str, Any]], text: str = "") -> List[Dict[str, Any]]:
        lewat_lama = _pids_kode_lama(products, text)   # KODE — roll ditemukan lewat kode lama produknya
        rak: Dict[str, Dict[str, str]] = {}
        for r in rows:
            if r.get("bin_id") and not r.get("bin_code"):      # PP-18 (PG-348) — data lama hanya menyimpan raknya, tanpa kodenya
                g = r.get("warehouse_id") or ""
                if g not in rak:
                    rak[g] = {b["bin_id"]: b.get("code") or "" for b in flatten_bins(warehouses.get(g) or {})}
                r["bin_code"] = rak[g].get(r["bin_id"], "")
            wh = warehouses.get(r.get("warehouse_id"), {})
            p = products.get(r.get("product_id"), {})
            ent = entities.get(r.get("owner_entity_id"), {})
            r["warehouse_name"] = wh.get("name", "")
            r["warehouse_city"] = wh.get("city", "")
            r["sku"] = p.get("sku", "")
            r["product_name"] = p.get("name", "")
            r["owner_entity_name"] = ent.get("short_name") or ent.get("legal_name", r.get("owner_entity_id", ""))
            if r.get("product_id") in lewat_lama:
                r["ditemukan_lewat"] = "kode_lama"
        return rows

    from services.field_visibility import hidden_for_user
    from services.roll_hold_service import tandai_aksi   # PP-06 — boleh ditahan atau dilepas
    from services.stok_pilih_roll import tandai_belum_diisi
    from services import keadaan_roll
    tersembunyi = await hidden_for_user(actor)
    singkat = "rak" in tersembunyi

    async def _with_search(qry: Dict[str, Any], text: str) -> Dict[str, Any]:
        return await _roll_search(qry, text, products, tersembunyi)

    if is_paged(request):
        page, page_size, pq, _sort = get_page_params(request)
        query = await _with_search(query, pq)
        items, total = await fetch_page(db.inventory_rolls, query, page, page_size,
                                        sort_field="created_at", sort_dir=-1)
        _enrich(items, pq)
        await tandai_aksi(items)
        await tandai_belum_diisi(items)
        await keadaan_roll.tandai(items, actor)
        from dependencies import has_permission
        if scope == "stok" and await has_permission(actor, "costing", "view"):   # yang harganya memang nol (Barang BS) tidak disebut "belum ada harga"
            from services import harga_pokok_roll
            kosong = set(await db.inventory_rolls.distinct("id", {"id": {"$in": [r["id"] for r in items]}, **harga_pokok_roll.tanpa_harga({r["owner_entity_id"] for r in items})}))
            for r in items:
                r["tanpa_harga"] = r["id"] in kosong
        items = await keadaan_roll.untuk_sales(items) if singkat else strip_cost_fields(items, actor.get("role"))
        return envelope(items, total, page, page_size)

    # Array telanjang: hormati ?limit (1–5000) & ?skip & ?q — dulu diabaikan sehingga
    # pemindai/pemilih roll selalu menerima ~5.000 baris (±6 MB) dengan 45 ribu roll.
    from pagination import clamp_limit
    limit = clamp_limit(limit, 5000, 5000)
    sk = clamp_limit(skip, 0, 10 ** 7, minimum=0)
    query = await _with_search(query, (q or "").strip())
    rolls = await (db.inventory_rolls.find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)])
                   .skip(sk).limit(limit + 1).to_list(limit + 1))
    more = len(rolls) > limit
    rolls = rolls[:limit]
    _enrich(rolls, (q or "").strip())
    await tandai_aksi(rolls)
    await tandai_belum_diisi(rolls)
    if singkat:
        await keadaan_roll.tandai(rolls, actor)
        rolls = await keadaan_roll.untuk_sales(rolls)
    # FIX-5 (B3b LST-01) — array telanjang tetap (kompatibel), batas TIDAK lagi senyap: `X-Truncated` dari baris ke-(n+1)
    # (murah). Jumlah sungguhan saat terpotong hanya bila diminta (`with_total=1`) — menghitung ratusan ribu roll
    # menambah ±0,3 dtk; layar memakai mode berhalaman (`page`/`page_size`) yang sudah membawa `total`.
    from starlette.responses import JSONResponse as _JSON
    from fastapi.encoders import jsonable_encoder
    headers = {"X-Truncated": "1" if more else "0"}
    if not more:
        headers["X-Total-Count"] = str(sk + len(rolls))
    elif request.query_params.get("with_total") in ("1", "true"):
        headers["X-Total-Count"] = str(await db.inventory_rolls.count_documents(query))
    return _JSON(jsonable_encoder(strip_cost_fields(rolls, actor.get("role"))), headers=headers)


@router.get("/inventory/roll-filter-options")
async def roll_filter_options(request: Request, warehouse_id: Optional[str] = None, owner_entity_id: Optional[str] = None,
                              line: str = "", location_view: bool = False) -> Dict[str, Any]:
    """G3-A — isi saringan roll (warna, grade, status, rak) dari roll fisik yang memang ada dalam cakupan pembaca."""
    actor = await require_permission(request, "product", "view")
    query = await _rolls_query(actor, await entity_ctx(request), warehouse_id=warehouse_id, owner_entity_id=owner_entity_id,
                               line=line, location_view=location_view, physical=True)
    from services.field_visibility import hidden_for_user
    from services.saringan_gudang import pilihan_roll
    return await pilihan_roll(query, await hidden_for_user(actor))


GROUP_LEVELS = ("product", "lot", "location", "address")
GROUP_STATUSES = ("available", "reserved", "committed", "picked", "packed", "hold", "wip", "quarantine", "blocked",
                  "damaged", "in_transit_transfer", "in_transit_sales", "in_transit_inbound", "subcon", "delivered",
                  "consumed")


@router.get("/inventory/roll-groups")
async def roll_groups(
    request: Request,
    level: str = "product",
    product_id: Optional[str] = None,
    lot: Optional[str] = None,
    warehouse_id: Optional[str] = None,
    owner_entity_id: Optional[str] = None,
    status: Optional[str] = None,
    line: str = "",
    check: str = "",
    q: str = "",
    location_view: bool = False,
    scope: str = "physical",
    page: int = 1,
    page_size: int = 50,
    warna: str = "",
    grade: str = "",
    bin_id: Optional[str] = None,
    keadaan: str = "",
) -> Dict[str, Any]:
    """FIX-5 (B4 §3.8 "penampil ribuan roll", B1b UI-46, pertanyaan pemilik 9 Nov) — roll DIKELOMPOKKAN di server:
    `level=product` (per produk) → `lot` (per lot satu produk) → `location` (per gudang & alamat bin satu lot);
    `level=address` (GUDANG-2) = per gudang & alamat bin untuk hasil cari apa pun, terbanyak dulu ("barang ini di rak mana saja"); roll
    satu alamat dibuka lewat `/inventory/rolls?page=…&product_id&lot&warehouse_id&bin_id`. Agregat per kelompok:
    jumlah roll, total panjang (satuan roll), min–maks panjang, jumlah lot & lokasi, rincian jumlah roll per STATUS
    roll (bukan angka "Tersedia" — itu tetap satu layanan `stock_figures`, FIX-2). Cakupan = saringan daftar roll
    yang sama (PT, lokasi kerja, lini, gudang, status cek). `scope=physical` (bawaan) = roll fisik di gudang
    (panjang > 0); `scope=all` = semua status termasuk terkirim/terpakai. Kelompok berhalaman (`page`, ≤ 200)."""
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    if level not in GROUP_LEVELS:
        raise HTTPException(status_code=400, detail="Tingkat kelompok: product, lot, location, atau address.")
    if level in ("lot", "location") and not product_id:
        raise HTTPException(status_code=400, detail="Pilih produk dulu untuk melihat lot/lokasinya.")
    if level == "location" and lot is None:
        raise HTTPException(status_code=400, detail="Pilih lot dulu untuk melihat lokasinya.")
    if level in ("location", "address"):
        await _pastikan_lihat_rak(actor, "Letak roll di rak dilihat oleh gudang.")
    from pagination import clamp_limit
    size, pg = clamp_limit(page_size, 50, 200), clamp_limit(page, 1, 10 ** 6)
    query = await _rolls_query(actor, ctx, product_id=product_id, warehouse_id=warehouse_id,
                               owner_entity_id=owner_entity_id, status=status, line=line, check=check,
                               location_view=location_view, physical=scope != "all", warna=warna, grade=grade,
                               bin_id=bin_id, stok=scope == "stok", keadaan=keadaan)
    if level == "location":
        query["lot"] = lot if lot else {"$in": [None, ""]}
    products = {p["id"]: p for p in await db.products.find(   # KODE M-1 — grade: cari nama tanpa akhiran grade
        {}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1, "kode_lama": 1, "grade": 1,
             "variant_attrs.grade": 1}).to_list(None)}
    from services.field_visibility import hidden_for_user
    query = await _roll_search(query, (q or "").strip(), products, await hidden_for_user(actor))
    lewat_lama = _pids_kode_lama(products, q)   # KODE — kelompok produk yang ditemukan lewat kode lamanya
    key = {"product": {"p": "$product_id"}, "lot": {"lot": {"$ifNull": ["$lot", ""]}},
           **dict.fromkeys(("location", "address"), {"w": "$warehouse_id", "b": {"$ifNull": ["$bin_id", ""]}})}[level]
    sort = {"product": {"rolls": -1, "_id.p": 1}, "lot": {"_id.lot": 1},
            "location": {"_id.w": 1, "_id.b": 1}, "address": {"rolls": -1, "_id.w": 1, "_id.b": 1}}[level]
    # jumlah roll per status lewat $cond (bukan $push status per roll — kelompok produk bisa puluhan ribu roll dan
    # keluaran $facet dibatasi 16 MB)
    group = {"_id": key, "rolls": {"$sum": 1}, "length": {"$sum": {"$ifNull": ["$length_remaining", 0]}},
             "min_len": {"$min": "$length_remaining"}, "max_len": {"$max": "$length_remaining"},
             "units": {"$addToSet": "$unit"}, "lots": {"$addToSet": {"$ifNull": ["$lot", ""]}},
             "dye_lots": {"$addToSet": "$dye_lot"}, "grades": {"$addToSet": "$grade"},
             "whs": {"$addToSet": "$warehouse_id"}, "bin_code": {"$first": "$bin_code"},
             "oldest": {"$min": "$created_at"},
             **{f"st_{st}": {"$sum": {"$cond": [{"$eq": ["$status", st]}, 1, 0]}} for st in GROUP_STATUSES}}
    if level != "product":   # alamat per lot/lokasi terbatas (≤ jumlah roll lot); per produk bisa ribuan bin
        group["locs"] = {"$addToSet": {"w": "$warehouse_id", "b": {"$ifNull": ["$bin_id", ""]}}}
    facet = await db.inventory_rolls.aggregate([
        {"$match": query}, {"$group": group},
        {"$facet": {"rows": [{"$sort": sort}, {"$skip": (pg - 1) * size}, {"$limit": size}],
                    "total": [{"$count": "n"}],
                    "sum": [{"$group": {"_id": None, "rolls": {"$sum": "$rolls"}, "length": {"$sum": "$length"}}}]}},
    ], allowDiskUse=True).to_list(1)
    f = facet[0] if facet else {"rows": [], "total": [], "sum": []}
    whs = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "city": 1}).to_list(500)}
    out = []
    for g in f["rows"]:
        counts = {st: g.get(f"st_{st}", 0) for st in GROUP_STATUSES if g.get(f"st_{st}")}
        other = g["rolls"] - sum(counts.values())
        if other > 0:
            counts["lainnya"] = other
        units = [u for u in g.get("units") or [] if u]
        row = {"roll_count": g["rolls"], "total_length": round(float(g["length"] or 0), 2),
               "min_length": round(float(g.get("min_len") or 0), 2), "max_length": round(float(g.get("max_len") or 0), 2),
               "unit": units[0] if len(units) == 1 else ("campuran" if units else ""),
               "status_counts": counts, "lot_count": len(g.get("lots") or []),
               "location_count": len(g["locs"]) if "locs" in g else None, "warehouse_count": len(g.get("whs") or []),
               "grades": sorted(x for x in g.get("grades") or [] if x),
               "dye_lots": sorted(x for x in g.get("dye_lots") or [] if x)[:5], "oldest_created_at": g.get("oldest")}
        if level == "product":
            p = products.get(g["_id"]["p"], {})
            row.update({"product_id": g["_id"]["p"], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
                        "base_unit": p.get("base_unit", "")})
            if g["_id"]["p"] in lewat_lama:
                row["ditemukan_lewat"] = "kode_lama"
        elif level == "lot":
            row.update({"product_id": product_id, "lot": g["_id"]["lot"],
                        "warehouses": sorted(whs.get(w, {}).get("name") or w for w in g.get("whs") or [] if w)[:5]})
        else:
            w = whs.get(g["_id"]["w"], {})
            row.update({"product_id": product_id, "lot": lot or "", "warehouse_id": g["_id"]["w"],
                        "warehouse_name": w.get("name", ""), "bin_id": g["_id"]["b"],
                        "bin_code": (g.get("bin_code") or "") if g["_id"]["b"] else ""})
        out.append(row)
    total = (f["total"] or [{"n": 0}])[0]["n"]
    sums = (f["sum"] or [{"rolls": 0, "length": 0}])[0]
    return {"level": level, "groups": out, "total": total, "page": pg, "page_size": size,
            "has_more": pg * size < total, "roll_total": sums["rolls"], "length_total": round(float(sums["length"] or 0), 2),
            "scope": "all" if scope == "all" or status else "physical"}


@router.get("/inventory/rolls/available")
async def list_rolls_available(
    request: Request,
    product_id: str,
    entity_id: Optional[str] = None,     # entitas penjual (untuk tandai lintas-entitas)
    all_entities: bool = False,          # SALES REVAMP V2 — picker boleh lihat semua entitas
    sort: str = "fefo",
    skip: int = 0,
    limit: int = 50,
    warehouse_id: Optional[str] = None,   # hanya roll di gudang ini (transfer/outbound)
    city: Optional[str] = None,           # hanya roll di kota ini (kota jualan sales); kosong = semua kota
    customer_id: str = "",                # toko yang dipilih: roll di bawah batas mutunya ditandai `di_bawah_batas` (LN-012)
) -> Dict[str, Any]:
    """SALES REVAMP V2 — Picker 'Beli per Roll': daftar roll available (paginasi + FEFO).
    all_entities=True → lintas-entitas (tiap roll diberi badge entitas + flag is_cross_entity).
    Mengembalikan {items, total} (objek picker, bukan array telanjang)."""
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    selling_entity = (entity_id or getattr(ctx, "active_entity_id", "") or "").strip()
    if ctx.lintas_pt_gudang and not entity_id:   # G3-A — pemilih roll gudang: semua PT, tanpa "lintas PT"
        selling_entity, all_entities = "", True
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(ctx, (warehouse_id or "").strip(), "memilih roll di gudang ini")
    owner_scope = "" if all_entities else (selling_entity or "")
    _allowed = list(getattr(ctx, "allowed_entity_ids", None) or [])
    data = await roll_service.list_available_rolls(
        product_id=product_id, owner_entity_id=owner_scope, all_entities=all_entities,
        sort=sort, skip=max(0, skip), limit=max(0, limit), warehouse_id=(warehouse_id or "").strip(),
        visible_entity_ids=_allowed or None,   # FIX-9 (B3a #7) — nomor MKO/PR kunci makloon hanya PT yang diizinkan
        warehouse_ids=ctx.warehouse_ids,       # G3-A — petugas berlokasi: roll di gudangnya; peran lain tanpa batas
        city=(city or "").strip(),
        penjual=selling_entity if all_entities else "", lokasi=actor.get("location_site_ids") or None,
    )
    for it in data["items"]:
        it["is_cross_entity"] = bool(selling_entity and it.get("owner_entity_id") != selling_entity)
    from services.repair_order_service import tandai_draf   # P1-B (S-10)
    await tandai_draf(data["items"], terlihat=_allowed or None)
    if customer_id:
        from services import owner_scope as cakupan
        from services.stok_pilih_roll import tandai_batas
        await cakupan.pagari_pelanggan(actor, customer_id)
        await tandai_batas(data["items"], customer_id)
    data["selling_entity_id"] = selling_entity
    return strip_cost_fields(data, actor.get("role"))


@router.get("/inventory/movements")
async def list_movements(request: Request, warehouse_id: Optional[str] = None,
                         product_id: Optional[str] = None,
                         movement_type: Optional[str] = None) -> Any:
    """Daftar mutasi stok. `movement_type` menyaring satu jenis mutasi.

    FASE F (US11) — gudang perlu menemukan **pengambilan bahan sample** (`sample_issue`)
    tanpa mengetik kode mentah; layar Mutasi memakai penyaring ini dengan label
    Bahasa Indonesia ("Ambil Bahan Sample (R&D)").

    FASE E-5 (E5.3) — mutasi **pindah-kepemilikan antar badan usaha** WAJIB tetap
    terlihat dari sisi pemiliknya masing-masing (jejak tidak boleh disembunyikan),
    tetapi badan usaha lawan hanya muncul sebagai **nama singkat**
    (`counterparty_entity_name`/`counterparty_label`). Untuk peran non-lintas, id
    teknis `from_owner_entity_id`/`to_owner_entity_id` dicabut dari respons.
    """
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    query = resolve_list_scope("inventory_movements", {"warehouse_id": warehouse_id} if warehouse_id else {}, ctx)
    if product_id:
        query["product_id"] = product_id
    if movement_type:
        query["movement_type"] = movement_type
    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            from services.field_visibility import hidden_for_user
            kolom = ["source_document", "movement_type", "lot", "batch"]
            if "supplier" not in await hidden_for_user(actor):   # G2-D — catatan bisa menyebut pemasok: bukan kata cari baginya
                kolom.append("notes")
            query = await saring_cari("inventory_movements", query, q, kolom)
        items, total = await fetch_page(db.inventory_movements, query, page, page_size,
                                        sort_field="timestamp", sort_dir=-1)
        data = envelope(items, total, page, page_size)
        data["items"] = await attach_counterparty_labels(
            await attach_source_labels(strip_cost_fields(data["items"], actor.get("role"))),
            cross_entity=ctx.is_cross_entity)
        return data
    movements = await db.inventory_movements.find(query, {"_id": 0}).sort("timestamp", -1).to_list(500)
    return await attach_counterparty_labels(
        await attach_source_labels(strip_cost_fields(movements, actor.get("role"))),
        cross_entity=ctx.is_cross_entity)


async def rollback_initial_stock(roll_id: str) -> None:
    """Kompensasi saga stok awal: hapus roll + mutasi yang sempat lahir."""
    await db.inventory_movements.delete_many({"roll_id": roll_id, "movement_type": "initial_stock"})
    await db.inventory_rolls.delete_one({"id": roll_id})


@router.post("/inventory/initial-stock")
async def add_initial_stock(payload: RollPayload, request: Request) -> Dict[str, Any]:
    """Tambah stok awal sebagai ROLL fisik (KN_15) + movement, lalu rebuild balance."""
    actor = await require_permission(request, "product", "create")
    if payload.quantity <= 0:
        raise HTTPException(status_code=400, detail="quantity harus > 0")
    if payload.unit_cost:   # GUDANG-1 (U08) — harga pokok ditetapkan Keuangan; tanpa harga, rollnya muncul di Harga Pokok Stok
        await require_permission(request, "costing", "set")
        raise HTTPException(status_code=400, detail="Tambah stok tidak memuat harga pokok. Isi harganya di Buku Besar, Harga Pokok Stok, supaya jurnalnya ikut terbit.")
    # FIX-3a (audit B3a keputusan 8 / SSOT-7) — pintu stok awal manual DITUTUP untuk gedung yang sudah memakai
    # Pendaftaran awal (sesi pendaftaran apa pun untuk gedung itu): stok gedung itu lahir dari fisik lewat sesi
    # pendaftaran, bukan ketikan manual yang bisa menggandakan rak yang sedang/sudah didaftarkan.
    _reg = await db.cycle_count_sessions.find_one({"mode": "registration", "warehouse_id": payload.warehouse_id},
                                                  {"_id": 0, "id": 1, "name": 1, "status": 1})
    if _reg:
        raise HTTPException(status_code=410, detail={
            "code": "INITIAL_STOCK_CLOSED", "session_id": _reg.get("id"),
            "message": (f"Stok awal manual untuk gedung ini sudah ditutup: gedung memakai Pendaftaran awal "
                        f"(sesi {_reg.get('name') or _reg.get('id')}). Daftarkan roll lewat menu Pendaftaran awal gedung.")})
    # FASE E-1 (E1.10) — stok awal dimiliki badan usaha KONTEKS, bukan default global.
    from services.lingkup_gudang import pt_isian   # G3-A — petugas gudang menyebut pemiliknya bila PT-nya lebih dari satu
    _ctx = await entity_ctx(request)
    owner = payload.owner_entity_id or (pt_isian(_ctx) if _ctx.lintas_pt_gudang else active_entity_or(DEFAULT_ENTITY_ID))
    if not await db.products.find_one({"id": payload.product_id}, {"_id": 0}):
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    # E4.1 — stok awal tidak boleh mendarat di gudang khusus badan usaha lain.
    from services import warehouse_scope_service as whscope
    _wh = await whscope.assert_melayani(payload.warehouse_id, [owner], action="menaruh stok awal di sini")
    lot = payload.lot or "LOT-MANUAL"
    _prod = await db.products.find_one({"id": payload.product_id}, {"_id": 0}) or {}
    # FIX-3a (B3b INP-05) — satuan, grade, dan bin divalidasi terhadap master (dulu "hasta"/"ZZ"/bin fiktif tersimpan).
    _base_unit = _prod.get("base_unit") or "meter"
    _qty = float(payload.quantity)
    if (payload.unit or "").strip() and (payload.unit or "").strip().lower() != _base_unit.lower():
        from services.receiving_roll_service import conv_qty, uom_engine
        try:
            _qty = round(conv_qty(_prod, _qty, payload.unit.strip(), _base_unit, await uom_engine()), 4)
        except Exception:  # noqa: BLE001 — satuan tak dikenal / tanpa faktor konversi
            raise HTTPException(status_code=400, detail=(
                f"Satuan '{payload.unit}' tidak dikenal untuk produk ini (satuan dasar {_base_unit}) — "
                "pakai satuan dasar produk atau satuan yang punya konversi di master satuan."))
        if _qty <= 0:
            raise HTTPException(status_code=400, detail="Panjang hasil konversi harus > 0")
    try:
        _grade = _dr.require_grade(payload.grade, "A")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    from services import placement_rules as _pr
    await _pr.tolak_bila_melanggar(payload.warehouse_id, [{"product_id": payload.product_id, "grade": _grade, "owner_entity_id": owner}], saran="Pilih gudang lain.")
    _bin_id, _bin_code = None, ""
    if (payload.bin_id or "").strip():
        from services import registration_freeze as _rfz
        _wh_doc = _wh or await db.warehouses.find_one({"id": payload.warehouse_id}, {"_id": 0}) or {}
        _node = _pr.resolve_bin(_wh_doc, payload.bin_id)
        if not _node:
            raise HTTPException(status_code=400, detail=(
                f"Bin '{payload.bin_id}' tidak ada di struktur gudang {_wh_doc.get('name') or ''} — pilih dari daftar lokasi."))
        await _rfz.assert_movable(action="menaruh stok awal", to_warehouse_id=payload.warehouse_id,
                                  to_bin_id=_node["bin"]["id"])
        _bin_id, _bin_code = _node["bin"]["id"], _node["bin"].get("code", "")
    _roll_no = (payload.roll_no or "").strip()
    if _roll_no and await db.inventory_rolls.find_one({"roll_no": _roll_no}, {"_id": 1}):
        raise HTTPException(status_code=409, detail=f"Nomor roll {_roll_no} sudah dipakai.")   # temuan lama #12
    _roll_no = _roll_no or await roll_service.next_roll_no()
    # FASE C (D-10/D-26) — stok awal manual juga WAJIB punya lot kelas satu.
    from services import lot_service as _lots
    _lot_doc = await _lots.resolve_or_create(
        product_id=payload.product_id, owner_entity_id=owner,
        warehouse_id=payload.warehouse_id, lot_code=lot, source="manual",
        source_ref={"type": "manual", "id": "initial_stock", "number": lot},
        dye_lot=getattr(payload, "dye_lot", "") or lot, status="released",
        actor=actor.get("name", "System"))
    roll = {
        "id": new_id("roll"), "product_id": payload.product_id, "owner_entity_id": owner,
        "ownership_type": payload.ownership_type, "consignor_ref": None,
        "warehouse_id": payload.warehouse_id, "bin_id": _bin_id, "bin_code": _bin_code,
        "lot": _lot_doc["lot_number"], "lot_id": _lot_doc["id"],
        "batch": payload.batch or lot.replace("LOT", "BATCH"),
        "dye_lot": getattr(payload, "dye_lot", "") or lot, "defects": [],
        "roll_no": _roll_no,
        "length_initial": _qty, "length_remaining": _qty,
        "unit": _base_unit, "grade": _grade, "status": "available",
        # Fase A · PS-02 — snapshot domain produk (INV-DOMAIN-05)
        **_dr.roll_domain_snapshot(_prod),
        "tracking_mode": payload.tracking_mode, "earmarked_for": None,
        "location_type": "warehouse_bin", "reserved_ref": None,
        # GUDANG-1 — belum berharga sampai Keuangan mengisinya di Harga Pokok Stok (dengan jurnalnya). Dulu harga dari data barang masuk
        # ke rollnya tanpa jurnal, jadi nilai stok dan buku berbeda sejak roll pertama.
        "unit_cost": None, "base_unit_cost": None, "cost_missing": True,
        "weight_kg": payload.weight_kg, "landed_cost_total": 0.0, "landed_cost_refs": [],
        "acquired": {"via": "initial", "ref_id": "manual", "date": now_iso()},
        "rfid_tag_id": None, "is_remnant": False,
        "created_at": now_iso(), "updated_at": now_iso(),
        "created_by": actor.get("id", "system"), "created_by_name": actor.get("name", "System"),
    }
    await db.inventory_rolls.insert_one(roll)
    # INV-ATOMIC-01 (kompensasi saga) — roll baru per permintaan (tak ada dokumen bersama);
    # bila mutasi/rebuild gagal, roll yang sudah lahir DIHAPUS lagi agar stok tidak
    # bertambah tanpa jejak mutasi.
    try:
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": payload.product_id, "warehouse_id": payload.warehouse_id,
            "owner_entity_id": owner, "movement_type": "initial_stock", "quantity": _qty,
            "unit": _base_unit, "batch": roll["batch"], "lot": _lot_doc["lot_number"],
            "lot_id": _lot_doc["id"], "roll_id": roll["id"],
            # FASE U — satu baris mutasi menunjuk SATU roll fisik.
            "qty_rolls": (1 if roll["id"] else None),
            "source_document": "initial_stock", "timestamp": now_iso(),
        })
        await rebuild_balance(payload.product_id, payload.warehouse_id, owner)
    except Exception:
        await rollback_initial_stock(roll["id"])
        raise
    await audit(actor["name"], "initial_stock_added", "inventory", payload.product_id,
                {"roll_id": roll["id"], "qty": payload.quantity, "owner": owner,
                 "lot": _lot_doc["lot_number"], "lot_id": _lot_doc["id"]})
    return {"message": "Stok awal (roll) berhasil ditambahkan", "roll_id": roll["id"],
            "lot": _lot_doc["lot_number"], "lot_id": _lot_doc["id"],
            "lot_number": _lot_doc["lot_number"]}


@router.get("/history/{product_id}")
async def product_history(product_id: str, request: Request) -> List[Dict[str, Any]]:
    """Kartu riwayat satu produk. Ikut ber-`source_document_label` supaya kolom
    Dokumen tidak pernah menampilkan id teknis (`so_…`/`wo_…`/`mko_…`).

    FASE E-5 (E5.3) — **KEBOCORAN YANG DITUTUP DI SINI.** Endpoint ini dulu
    mengambil SELURUH mutasi sebuah produk tanpa scope entitas sama sekali:
    sales CV Kanda Suka mengklik satu produk dan ikut membaca mutasi milik
    PT Kain Suka Cita lengkap dengan nomor lot & gudangnya (terbukti empiris:
    9 baris, 2 di antaranya milik badan usaha lain). Itu bertentangan langsung
    dengan Keputusan #1 pemilik ("sales: detail stok entitas sendiri saja").
    Sekarang daftarnya ter-scope `owner_entity_id`; mutasi pindah-kepemilikan
    tetap tampil **dari sisi badan usaha sendiri** dengan nama singkat lawannya.
    """
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    query = resolve_list_scope("inventory_movements", {"product_id": product_id}, ctx)
    movements = await db.inventory_movements.find(
        query, {"_id": 0}
    ).sort("timestamp", -1).to_list(200)
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    for m in movements:
        m["warehouse_name"] = warehouses.get(m.get("warehouse_id", ""), {}).get("name", "")
    return await attach_counterparty_labels(
        await attach_source_labels(strip_cost_fields(movements, actor.get("role"))),
        cross_entity=ctx.is_cross_entity)


class CutConfirmPayload(BaseModel):
    actual_length: Optional[float] = None
    waste: float = 0.0
    note: str = ""
    waste_reason: str = ""   # FIX-3b (K-B2b-06/K-B3b-07) — wajib bila susut melewati batas setelan


@router.get("/inventory/pending-cuts")
async def get_pending_cuts(request: Request, order_id: Optional[str] = None) -> Dict[str, Any]:
    """WM-02 — reservasi panjang di roll induk yang belum dipotong fisik."""
    await require_permission(request, "wms", "view")
    from services.lingkup_gudang import gudang_dilihat   # G3-A/T-41 — antrean potong gudang yang dilihat, semua PT
    ctx = await entity_ctx(request)
    return {"items": await roll_service.pending_cuts(order_id, resolve_scope_ids(ctx), gudang_dilihat(ctx))}


@router.post("/inventory/rolls/{roll_id}/reservations/{reservation_id}/cut")
async def post_confirm_cut(roll_id: str, reservation_id: str, payload: CutConfirmPayload,
                           request: Request) -> Dict[str, Any]:
    """WM-02 — konfirmasi potong fisik: roll anak lahir (tanpa tag) dari reservasi panjang."""
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "owner_entity_id": 1, "warehouse_id": 1})
    if not roll or roll.get("owner_entity_id") not in resolve_scope_ids(ctx):
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    from services.lingkup_gudang import wajib_di_gudang   # G3-A — PT mana pun, sepanjang rollnya di gudang tempat kerjanya
    await wajib_di_gudang(ctx, roll.get("warehouse_id"), "memotong roll di gudang ini")
    out = await roll_service.confirm_cut(roll_id, reservation_id, payload.actual_length, payload.waste,
                                         actor["name"], "manual", payload.note,
                                         waste_reason=payload.waste_reason or "")
    await audit(actor["name"], "roll_cut_confirmed", "inventory_roll", roll_id,
                {"reservation_id": reservation_id, "child_roll_id": out["child"]["id"], **out["cut"]})
    child = {k: out["child"].get(k) for k in (
        "id", "roll_no", "length_remaining", "status", "reserved_ref", "cut", "rfid_tag_id",
        "product_id", "warehouse_id", "unit", "lot", "grade", "dye_lot")}
    child.update(await roll_service.label_context(out["child"], out["parent"]))  # cetak label anak
    wg = out.get("waste_gl") or {}   # PK-18 — status jurnal susut potong (lencana / pesan layar)
    return {"parent_roll_id": roll_id, "child": child,
        "parent_length_remaining": out["parent"]["length_remaining"],
        "parent_length_reserved": out["parent"].get("length_reserved", 0),
        **({"waste_gl_status": wg.get("gl_status"), "waste_gl_error": wg.get("gl_error", "")} if wg else {})}


class LabelVerifyPayload(BaseModel):
    scanned_code: str


@router.get("/inventory/cut-children-unverified")
async def get_cut_children_unverified(request: Request) -> Dict[str, Any]:
    """WM-02 — roll anak hasil potong yang identitasnya belum terverifikasi (tag RFID / label)."""
    await require_permission(request, "wms", "view")
    from services.lingkup_gudang import gudang_dilihat
    ctx = await entity_ctx(request)
    return {"items": await roll_service.unverified_cut_list(resolve_scope_ids(ctx), gudang_dilihat(ctx))}


@router.post("/inventory/rolls/{roll_id}/verify-identity")
async def post_verify_identity(roll_id: str, payload: LabelVerifyPayload, request: Request) -> Dict[str, Any]:
    """WM-02 — verifikasi identitas roll anak lewat scan label/barcode (gudang tanpa RFID)."""
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "owner_entity_id": 1, "warehouse_id": 1})
    if not roll or roll.get("owner_entity_id") not in resolve_scope_ids(ctx):
        raise HTTPException(status_code=404, detail="Roll tidak ditemukan")
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(ctx, roll.get("warehouse_id"), "memeriksa label roll di gudang ini")
    out = await roll_service.verify_cut_identity_by_label(roll_id, payload.scanned_code, actor["name"])
    await audit(actor["name"], "roll_identity_verified", "inventory_roll", roll_id, out)
    return out
