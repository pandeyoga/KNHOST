"""Products router: CRUD products."""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pymongo import ReturnDocument
import domain_registry as dr
from db import db
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, parse_decimal, safe_doc
from schemas import GenericPatch, ProductPayload
from services.inventory_service import expire_old_reservations  # noqa: F401 — dipakai penjadwal (FIX-3b)
from services import master_status, simpan_usang
from services import pricelist_service
from services import rnd_gate
from services import product_exclusivity as pexcl
from services import line_scope
from services import supplier_item_service as _sis   # MD-08 — kode ganda KN ↔ supplier
from services.uom_service import lebar_isian
from entity_scope import entity_ctx

router = APIRouter(prefix="/api")


@router.get("/products")
async def list_products(request: Request, orderable_only: bool = False,
                        line: str = "", stage: str = "", include_superseded: bool = False,
                        q: str = "", ids: str = "", category: str = "", fabric_type: str = "", base_unit: str = "",
                        induk: str = "", bukan_induk: str = "", tanpa_rnd: bool = False,
                        aktif: bool = False, response: Response = None) -> Any:
    """Daftar barang untuk pemilih dokumen. Dengan `page`/`page_size` → amplop berhalaman (dipakai pemilih barang; cari,
    tahap, dan urutan dikerjakan server). Tanpa halaman → larik paling banyak 500 baris; jumlah sebenarnya dan tanda
    terpotong ada di header `X-Total-Count` / `X-Truncated` (G5-D: dulu berhenti di 500 tanpa tanda)."""
    # INV-AUTH-01 (KN-076-AUTH-MASTER-LEAK P1): katalog WAJIB login — auth di LUAR try/except.
    actor = await require_permission(request, "product", "view")
    # FIX-3b (STK-11) — kedaluwarsa reservasi dijalankan job penjadwal `reservation_expiry` (GET tidak menulis).
    # PS-20 — visibilitas eksklusif per sales DIPAKSA DI BACKEND (query Mongo), bukan di UI,
    # agar sales lain tidak bisa menembusnya lewat API.
    # FASE L — pagar lini ditambahkan pada query yang SAMA (bukan penyaringan di
    # memori) supaya `?line=` dari staf berpagar tidak bisa dipakai sebagai jalan
    # belakang, dan produk tanpa lini (data lama) tetap terlihat.
    query = line_scope.narrow(pexcl.visibility_query(actor), actor, line)
    if stage:  # temuan 2026-10-19D — `?stage=` sebelumnya diabaikan
        tahap: List[Any] = [s.strip() for s in stage.split(",") if s.strip()]
        query = {"$and": [query, {"stage": {"$in": tahap + ([None, ""] if "finished" in tahap else [])}}]}   # data lama tanpa tahap = kain jadi
    # PREP-A (K-OPN-06) — produk "digantikan oleh" (kode salah/duplikat) tidak ditawarkan ke pemilih dokumen BARU.
    # Daftar ini adalah sumber ±20 pemilih (PR/PO/RFQ/transfer/MKO/ProductSelect …). Laporan/riwayat tidak
    # memakai daftar ini; layar yang butuh semua SKU memanggil `?include_superseded=true`.
    if not include_superseded:
        from services.product_supersede import exclude_superseded
        query = exclude_superseded(query)
    # KODE (spec §5.7, R-11) — `?q=`: SKU (seperti TERLIHAT pelaku) / nama memuat teks, ATAU salah satu kode lama sama
    # PERSIS → produk itu, ditandai `ditemukan_lewat: "kode_lama"`. Kueri Mongo hanya saringan lebar; keputusan akhir di
    # `kode_produk_service.cocok_cari_produk` atas SKU TERSAMAR — sales tidak bisa menyaring asal/pemasok lewat `-I-`/`-ABC-`.
    from services import kode_produk_service as _kps
    from pagination import envelope, get_page_params, is_paged, window_headers, window_meta
    cari = (q or "").strip()
    pilih = [i for i in ids.split(",") if i.strip()]
    if pilih:
        query = {"$and": [query, {"id": {"$in": pilih}}]}
    for kolom, nilai in (("category", category), ("fabric_type", fabric_type), ("base_unit", base_unit)):
        if nilai:
            query = {"$and": [query, {kolom: {"$in": nilai.split("|")}}]}
    if bukan_induk:      # penautan SKU lama: hanya barang di luar induk ini
        query = {"$and": [query, {"template_id": {"$ne": bukan_induk}}]}
    if induk:            # warna/varian lain dari satu induk artikel
        query = {"$and": [query, {"template_id": induk}]}
    if aktif:
        query = {"$and": [query, {"status": {"$ne": "inactive"}}]}
    if tanpa_rnd:
        query = {"$and": [query, {"spec_id": {"$in": [None, ""]}}]}
    if orderable_only:   # FASE F (PS-12) — hanya yang SAH dipesan; disaring server supaya hitungan halaman benar
        berharga = await _varian_berharga(request)
        query = {"$and": [query, rnd_gate.kueri_orderable(berharga)]}
    berhalaman = is_paged(request)
    if berhalaman:
        from services.katalog_service import lewat_cari
        page, page_size, _, _ = get_page_params(request, default_size=30)
        if cari:
            query = await lewat_cari(query, cari, actor)
        total = await db.products.count_documents(query)
        products = await db.products.find(query, {"_id": 0}).sort([("name", 1), ("id", 1)]).skip((page - 1) * page_size) \
            .limit(page_size).to_list(page_size)
    elif cari:
        from pagination import search_pattern
        luas = {"$regex": _kps.pola_cari_luas(cari), "$options": "i"}
        query = {"$and": [query, {"$or": [{"sku": luas}, {"name": {"$regex": search_pattern(cari), "$options": "i"}},
                                          _kps.kueri_kode_lama(cari)]}]}
    if not berhalaman:
        products = await db.products.find(query, {"_id": 0}).limit(500).to_list(500)
        total = len(products) if len(products) < 500 else await db.products.count_documents(query)
        if response is not None:
            response.headers.update(window_headers(window_meta(total, len(products), 0, 500)))
    if cari:
        from services.field_visibility import hidden_for_user
        tersembunyi = await hidden_for_user(actor)
        cocok = [(p, _kps.cocok_cari_produk(p, cari, tersembunyi)) for p in products]
        if not berhalaman:   # berhalaman: sudah disaring `lewat_cari`
            products = [p for p, lewat in cocok if lewat]
        for p, lewat in cocok:
            if lewat == _kps.LEWAT_KODE_LAMA:
                p["ditemukan_lewat"] = lewat
    # FASE F (PS-12) — katalog jual/beli hanya menampilkan produk yang SAH dipesan.
    # Dipakai POS/Sales Portal (`orderable_only=true`); Master Produk tetap melihat semua.
    if orderable_only:
        products = [p for p in products if rnd_gate.is_orderable(p) or p["id"] in berharga]
    # F1a — harga jual per-entitas: tampilkan harga efektif entitas aktif (fallback global).
    role = actor.get("role")
    try:
        ctx = await entity_ctx(request)
        active = ctx.active_entity_id
    except Exception:
        ctx, active = None, None
    pmap = {p["id"]: p for p in products}
    price_map = await pricelist_service.resolve_many(active, [p["id"] for p in products], pmap)
    # MD-08 — kode/nama versi SUPPLIER ikut dibawa agar pencarian katalog/PR/PO cocok di kedua sisi.
    await _sis.attach_supplier_codes(products)
    # 2026-10 — stok GLOBAL lintas entitas (minus cadangan makloon) + barang datang untuk SO vs restock.
    # FIX-2 — angka dari SATU layanan (`stock_figures`) + dua angka {LOKAL, GLOBAL} per produk (`stock_figures`).
    from services import sales_stock_service
    from services import stock_figures as _sf
    _scope = await _sf.viewer_scope(ctx) if ctx is not None else None
    await sales_stock_service.apply_global(products, active or "", scope=_scope)
    for product in products:
        info = price_map.get(product["id"], {})
        product["global_price"] = float(product.get("price", 0) or 0)
        if info.get("source") == "entity":
            product["price"] = info["price"]
        product["price_source"] = info.get("source", "global")
    # S#096 — HPP bukan isian manual: turunan biaya PO/penerimaan (WAC roll) ditampilkan
    # sebagai `hpp` + `hpp_source`; `harga_pokok` lama hanya cadangan bila belum ada roll.
    from services import costing_service as _cs
    wacs = await _cs.wac_for_products(products)   # G5-D — sekali baca untuk semua baris (dulu satu kueri per barang)
    for product in products:
        w = wacs.get(product["id"])
        product["hpp"] = float((w or {}).get("wac") or 0) if w else float(product.get("harga_pokok") or 0)
        product["hpp_source"] = w.get("source", "") if w else "harga_pokok"
    from services.catalog_access import public_product
    from dependencies import permission_matrix
    matrix = await permission_matrix()
    manage = 'update' in matrix.get(role, {}).get('product', [])
    from services.muat_data import peta_dokumen
    parent_names = {i: t.get('name') for i, t in (await peta_dokumen(
        "product_templates", (p.get('template_id') for p in products), ("name",))).items()}
    for p in products:
        if p.get('template_id') in parent_names:
            p['template_name'] = parent_names[p['template_id']]
    from services.warna_varian import pasang_warna   # G5-B (S16) — `warna_hex` dari Pustaka Warna, dihitung saat dibaca
    await pasang_warna(products)
    from services import versi_warna   # VP-3 — pemilih barang menyebut versinya bila warnanya datang dari beberapa pemasok
    await versi_warna.tandai(products)
    rows = [public_product(p, actor, manage=manage) for p in products]
    return envelope(rows, total, page, page_size) if berhalaman else rows


def _apply_domain(data: Dict[str, Any], existing: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Fase A (PS-01/02/03/09) — normalisasi + validasi domain tekstil.

    Melempar HTTP 400 (pesan Indonesia) bila stage/fabric_type/grade tidak sah atau
    kelengkapan wajib per stage belum terpenuhi (GSM/lebar ≥ grey, yarn_count utk yarn).
    Mengembalikan hasil validasi (berisi `warnings` & `needs_review*`).
    """
    dr.apply_normalization(data)
    check = dr.validate_product(data, existing)
    if check["errors"]:
        raise HTTPException(status_code=400, detail=" ".join(check["errors"]))
    return check


def _pajak_produk(data: Dict[str, Any]) -> None:
    """TX-T1 — `tax_treatment` (kena · dibebaskan · tidak_dipungut) dan `tax_item_code`; tidak sah → 400."""
    from services.tax_config_service import periksa_pajak_produk
    try:
        periksa_pajak_produk(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


async def _varian_berharga(request: Request) -> set:
    try:
        return await rnd_gate.varian_berharga((await entity_ctx(request)).active_entity_id)
    except HTTPException:   # tanpa konteks PT: tidak ada pengecualian
        return set()


@router.post("/products")
async def create_product(payload: ProductPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "create")
    # KODE (spec 2026-12-22 §5.4, satu pintu) — produk biasa lahir dari induk artikel; produk khusus sistem (MTO/BSK)
    # dibuat jalurnya sendiri, tidak lewat endpoint ini. Induk berkode baru: SKU dibuat penyusun kode di
    # `save_product`; induk format lama: SKU diketik seperti dulu sampai diganti kodenya.
    tid = (payload.template_id or "").strip()
    if not tid:
        raise HTTPException(status_code=400, detail={"code": "INDUK_WAJIB", "message": (
            "Buat induk artikel dulu (PT, kategori, asal, pemasok), lalu tambahkan varian dari induk itu — kode produk "
            "dibuat otomatis dari induknya.")})
    from services.catalog_access import template_for
    from services.product_template_service import induk_kode_baru
    parent = await template_for(actor, tid, manage=True)
    sku = (payload.sku or "").strip()
    if induk_kode_baru(parent):
        if sku:
            raise HTTPException(status_code=400, detail={"code": "KODE_OTOMATIS", "message": (
                f"Kode SKU dibuat otomatis dari kode artikel {parent.get('sku_prefix')} + nomor warna; kosongkan "
                "isian Kode SKU.")})
    elif not sku:
        raise HTTPException(status_code=400, detail="Kode SKU wajib diisi untuk induk format lama.")
    elif await db.products.find_one({"sku": sku}, {"_id": 0}):
        raise HTTPException(status_code=409, detail="SKU sudah digunakan")
    product = payload.model_dump()
    from services import varian_pemasok_service as vps
    if not vps.pemasok_di_varian(parent):   # VP-1 — pemasoknya milik artikel: pemasok lain ditolak, isiannya tidak disimpan
        await vps.tolak_pemasok_lain(parent, product["supplier_id"])
        product.pop("supplier_id"), product.pop("asal")
    await master_status.periksa("products", product)
    product.setdefault("status", "active")
    product["sku"] = sku
    product["harga_pokok"] = 0.0   # S#096 — HPP tidak diisi manual; terbentuk dari PO/penerimaan (WAC roll)
    _pajak_produk(product)         # TX-T1 — perlakuan PPN & kode barang pajak (disimpan, belum dipakai mesin)
    # FASE G-0 — `inventory.default_uom` DULU tidak dibaca kode mana pun. Sekarang benar-benar
    # menjadi satuan dasar bawaan produk baru bila pengguna tidak mengisinya.
    if not (product.get("base_unit") or "").strip():
        # KF-T3 (KF-10) — satuan bawaan PT AKTIF pembuatnya (lapisan PT Pusat Pengaturan berlaku).
        from config_registry import default_of
        from services.config_resolver import value_of
        try:
            _pt_pembuat = getattr(await entity_ctx(request), "active_entity_id", "") or ""
        except Exception:                   # noqa: BLE001 — tanpa konteks = nilai grup
            _pt_pembuat = ""
        product["base_unit"] = str(await value_of("inventory.default_uom", {"entity_id": _pt_pembuat})
                                   or default_of("inventory.default_uom"))
    try:
        product["lebar"] = lebar_isian(product.get("lebar"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    check = _apply_domain(product)
    # PS-20 — normalisasi + validasi eksklusivitas (owner wajib sales aktif bila eksklusif).
    await pexcl.normalize(db, product)
    # FASE L — lini divalidasi terhadap MASTER (bukan daftar hardcode) + INV-LINE-02.
    # Staf berpagar lini hanya boleh membuat produk di lininya sendiri, kalau tidak
    # pagar bacanya bisa dilewati hanya dengan membuat produk baru.
    ctx_l = None
    try:
        ctx_l = await entity_ctx(request)
    except Exception:                       # noqa: BLE001 — tanpa konteks = master global
        ctx_l = None
    await line_scope.normalize_product(
        product, entity_id=getattr(ctx_l, "active_entity_id", "") or "")
    line_scope.assert_can_order(actor, product)
    # FASE F (PS-12) — produk yang dibuat LANGSUNG dari Master Produk mengikuti kebijakan
    # `rnd.new_product_default_lifecycle` (bawaan `produksi` agar cara kerja lama tetap sama).
    if not (product.get("lifecycle") or "").strip():
        product["lifecycle"] = await rnd_gate.default_new_lifecycle()
    product.update({"id": new_id("prod"), "batch_lot_rolls": [],
                    "needs_review": check["needs_review"],
                    "needs_review_reasons": check["needs_review_reasons"],
                    "created_at": now_iso(), "updated_at": now_iso()})
    from services import product_variant_service as pvs
    product = await pvs.save_product(product, actor=actor.get('name', 'System'), entity_id=getattr(ctx_l, 'active_entity_id', '') or '')
    await audit(actor["name"], "product_created", "product", product["id"], product)
    out = safe_doc(product)
    out["domain_warnings"] = check["warnings"]
    return out


@router.patch("/products/{product_id}")
async def update_product(product_id: str, payload: GenericPatch, request: Request,
                         dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    allowed = ["sku", "name", "category", "variant", "color", "motif", "supplier",
               "color_code", "color_name", "color_hex",
               "base_unit", "price", "image", "description", "status", "uom_conversions",
               # "harga_pokok" SENGAJA tidak boleh di-PATCH: HPP datang dari PO/penerimaan (S#096). Yang belum punya
               # harga pokok punya `hpp_perkiraan` (diperiksa di bawah, `services/hpp_perkiraan`).
               "kg_per_meter", "reorder_point", "reorder_qty", "template_id", "variant_attrs", "variant_options",
               "lifecycle", "spec_id", "design_id", "design_version",
               "source_name", "source_color"] \
        + dr.PRODUCT_DOMAIN_FIELDS   # Fase A — stage/fabric_type/grade/gramasi/lebar/yarn_count*
    allowed += ["exclusivity", "owner_sales_ids"]   # PS-20 — kepemilikan/visibilitas produk
    allowed += ["line_code"]                        # FASE L — pembagian kerja MD
    allowed += ["base_fabric_template_id", "origin"]  # kain dasar master data · asal impor/lokal
    allowed += ["tax_treatment", "tax_item_code"]     # TX-T1 — disimpan & ditampilkan, belum dipakai mesin (L5)
    from services import catatan_artikel, hpp_perkiraan as hpp
    from services.catalog_access import product_for, template_for
    existing = await product_for(actor, product_id)
    hpp.tolak_yang_tidak_disimpan(payload.data, [*allowed, "hpp_perkiraan"], existing)
    kiriman = await simpan_usang.periksa(catatan_artikel.seperti_dilihat(existing), {k: v for k, v in payload.data.items() if k in allowed or k == "hpp_perkiraan"}, dilihat,
                                         uang=("price", "hpp_perkiraan"))   # P1-C (D3)
    if payload.data and not kiriman:   # semua isian yang dikirim tidak diubah penyimpannya
        return catatan_artikel.untuk_layar(safe_doc(existing), manage=True)
    pricelist_service.tolak_ganti_harga(existing, kiriman)   # A13 — harga barang yang sudah ada diganti di Harga per PT
    data = {k: v for k, v in kiriman.items() if k in allowed and k != "price"}
    data.update(catatan_artikel.susun_simpanan(existing, data))
    await master_status.periksa("products", data, product_id)
    _pajak_produk(data)
    if "lifecycle" in data:
        lc = str(data["lifecycle"] or "").strip().lower()
        if lc and not dr.is_valid("lifecycle", lc):
            raise HTTPException(status_code=400, detail=(
                f"Tahap produk (lifecycle) '{lc}' tidak dikenal. "
                f"Pilihan: {', '.join(dr.values_of('lifecycle'))}."))
        data["lifecycle"] = lc
    if 'template_id' in data and not data['template_id']:
        raise HTTPException(400, 'SKU wajib memiliki induk.')
    if data.get('template_id'):
        await template_for(actor, data['template_id'], manage=True)
    if existing.get('spec_id') and any(k in data and data[k] != existing.get(k) for k in ('lifecycle', 'spec_id', 'design_id', 'design_version', 'variant_attrs', 'variant_options', 'template_id', 'color', 'color_code', 'grade', 'lebar', 'fabric_type', 'stage')):
        raise HTTPException(409, 'Spesifikasi/identitas varian R&D dikunci. Gunakan alur R&D untuk keputusan dan rilis, atau buat spesifikasi baru.')
    if 'sku' in data and data['sku'] != existing.get('sku'):
        raise HTTPException(409, 'Kode SKU yang sudah dibuat tidak dapat diganti; riwayat transaksi harus tetap konsisten.')
    if existing.get('media') and 'image' in data:   # cover dikelola atomik oleh galeri, bukan URL editor lama
        if (data.pop('image') or None) != (existing.get('image') or None):
            raise HTTPException(400, 'Foto sampul SKU ini diatur di galeri foto variannya, bukan lewat URL gambar.')
    # PS-15/R5 — angka boleh dikirim sebagai teks berkoma ("10,5").
    for num_field in ("gramasi", "lebar", "kg_per_meter",
                      "reorder_point", "reorder_qty"):
        if num_field in data:
            try:
                data[num_field] = lebar_isian(data[num_field], existing.get("lebar")) if num_field == "lebar" else parse_decimal(data[num_field])
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc) if num_field == "lebar" else f"{num_field}: {exc}")
    if "reorder_point" in data or "reorder_qty" in data:   # G1-I (X1-12) — titik sendiri, tidak lagi ikut bawaan PT
        data["titik_pesan_sendiri"] = True
    check = _apply_domain(data, existing)
    data["needs_review_reasons"] = [*rnd_gate.alasan_menunggu_harga(existing), *check["needs_review_reasons"]]   # PG-085 — hanya lepas lewat harganya
    data["needs_review"] = bool(data["needs_review_reasons"])
    data["updated_at"] = now_iso()
    # PS-20 — normalisasi eksklusivitas bila field dikirim pada patch ini.
    await pexcl.normalize(db, data)
    # FASE L — pagar lini dua arah: staf berpagar tidak boleh menyentuh produk lini
    # lain, dan tidak boleh MEMINDAHKAN produk ke lini di luar aksesnya.
    line_scope.assert_can_touch(actor, existing, what=f"Produk '{existing.get('name', product_id)}'")
    try:
        ctx_l = await entity_ctx(request)
        active_eid = getattr(ctx_l, "active_entity_id", "") or ""
    except Exception:                       # noqa: BLE001
        active_eid = ""
    if "hpp_perkiraan" in kiriman and (kiriman["hpp_perkiraan"] or 0) != (existing.get("hpp_perkiraan") or 0):
        data.update(await hpp.isian(actor, existing, kiriman["hpp_perkiraan"], active_eid))
    await line_scope.normalize_product(data, existing, entity_id=active_eid)
    if "line_code" in data:
        line_scope.assert_can_order(actor, {**existing, **data})
    from services import product_variant_service as pvs
    merged = {**existing, **data}
    if 'variant_attrs' not in data and 'variant_options' not in data:
        attrs = dict(existing.get('variant_attrs') or {})
        codes = dict(existing.get('variant_options') or {})
        for key in ('color', 'grade', 'lebar', 'origin'):
            if key in data and data[key] != existing.get(key):
                attrs[key] = data[key]
                codes.pop(key, None)
        merged.update(variant_attrs=attrs, variant_options=codes)
    product = await pvs.save_product(merged, actor=actor['name'], existing=existing, entity_id=active_eid)
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    _changed = [k for k in data if k != "updated_at"]
    await audit(actor["name"], "product_updated", "product", product_id,
                {k: product.get(k) for k in _changed}, before={k: existing.get(k) for k in _changed})
    product["domain_warnings"] = check["warnings"]
    return catatan_artikel.untuk_layar(product, manage=True)


@router.get("/products/sales-owners")
async def list_sales_owners(request: Request) -> List[Dict[str, Any]]:
    """PS-20 — daftar user sales (id + nama) untuk memilih pemilik produk eksklusif.

    Dipakai form Master Produk. Digerbang izin `product:update` (yang punya hanya admin),
    jadi tidak membocorkan daftar user ke role lain.
    """
    await require_permission(request, "product", "update")
    from role_registry import roles_in_category   # PR-T4 — kategori kerja "sales" (bukan nama peran persis)
    users = await db.users.find(
        {"role": {"$in": roles_in_category("sales")}, "status": "active"}, {"_id": 0, "id": 1, "name": 1, "email": 1}
    ).sort("name", 1).to_list(200)
    return users


# PK-47 (MB-01) — baca SATU master barang. Didaftarkan SESUDAH `/products/sales-owners` (dan rute ber-kata tetap
# lain) supaya tidak menelannya. Hanya master barang: harga per PT, HPP hitung, dan stok tetap milik daftar atau
# `stock-breakdown` (02_STANDAR §5 D1 — satu rumus per angka).
@router.get("/products/{product_id}")
async def get_product(product_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "view")
    product = await db.products.find_one({"$and": [pexcl.visibility_query(actor), {"id": product_id}]}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    line_scope.assert_can_touch(actor, product, what=f"Produk '{product.get('name', product_id)}'")
    from dependencies import has_permission
    from services.catalog_access import public_product
    from services.warna_varian import pasang_warna
    await pasang_warna([product])
    return public_product(safe_doc(product), actor, manage=await has_permission(actor, "product", "update"))


@router.get("/products/{product_id}/hpp-perkiraan")
async def info_hpp_perkiraan(product_id: str, request: Request) -> Dict[str, Any]:
    """G1-H — isi kotak harga pokok di formulir barang: HPP nyata, HPP perkiraan, dan sumber yang dipakai menilai order."""
    actor = await require_permission(request, "product", "view")
    from dependencies import denied, has_permission
    from services import hpp_perkiraan as hpp
    from services.catalog_access import product_for
    if not await has_permission(actor, *hpp.IZIN[1]):
        raise denied([hpp.IZIN[1]])
    # tanpa-pagar: barang berlaku di semua PT, pagarnya lini dan eksklusivitas (`product_for`); harganya menurut PT aktif sesi
    prod = await product_for(actor, product_id)
    line_scope.assert_can_touch(actor, prod, what=f"Produk '{prod.get('name', product_id)}'")
    out = await hpp.info(prod, getattr(await entity_ctx(request), "active_entity_id", "") or "")
    return {**out, "boleh_isi": out["boleh_isi"] and await hpp.boleh_isi(actor)}


@router.delete("/products/{product_id}")
async def delete_product(product_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "delete")
    from services.master_usage_service import assert_lifecycle_role
    await assert_lifecycle_role(actor, "menonaktifkan SKU")
    from services.catalog_access import product_for
    existing = await product_for(actor, product_id)
    if existing.get('saga_lock'):
        raise HTTPException(409, 'SKU sedang diproses. Tunggu sebelum menonaktifkan.')
    product = await db.products.find_one_and_update(
        {"id": product_id},
        {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER
    )
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    await audit(actor["name"], "product_deactivated", "product", product_id, {"status": product.get("status")},
                before={"status": existing.get("status")})
    from services import catatan_artikel
    return catatan_artikel.untuk_layar(product, manage=await catatan_artikel.boleh_lihat(actor))
