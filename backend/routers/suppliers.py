"""Suppliers router (Fase 3 — Procurement / Master Pemasok).

Master supplier menggantikan supplier sebagai STRING di purchase_orders.
Koleksi kanonik: `suppliers` (prefix sup_). Lihat ENTITY_REGISTRY.md.

KODE (spec kode produk baru §5.1) — `kode_singkat` = kode pemasok 3 huruf/angka di kode produk (`KF-WV26000001-L-ABC`),
unik, terkunci sesudah dipakai satu kode artikel (`kode_produk_service.kunci_bila_dipakai`). `code` (`SUP-NNNNN`) tetap.
P-10 — unik PER IDENTITAS pemasok (`kode_produk_service.identitas_pemasok`): semua salinan pemasok grup satu PT mitra
memakai SATU kode bersama; mengisi/mengubah kode di satu salinan → semua salinan ikut. Pada baris grup hanya kode singkat
yang diubah dari layar ini (identitas dari Profil PT).
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import ReturnDocument
from db import db
from dependencies import require_any_permission, require_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID
from entity_scope import entity_ctx, resolve_list_scope_inherit, assert_entity_access
from services import master_status, nama_pemasok, rekening_diganti, simpan_usang
from services.isi_tagihan import periksa_status_pkp
from services import owner_scope   # G1-E — satu pengambil dokumen lewat id (PT + pemilik)
from pagination import is_paged, get_page_params, build_search, merge_query, fetch_page, envelope
from schemas import SupplierCreate, SupplierPriceListCreate, GenericPatch
from services.supplier_service import compute_scorecard, supplier_360
from services.text_normalize import nama_orang, nama_usaha, phone_id
from services.wilayah_service import normalize_location, LOCATION_KEYS
from services.label_decoder_service import normalize_pattern as _normalize_label_pattern
from services.return_policy_service import (
    normalize_supplier_policy, resolve_supplier_return_policy, ORIGIN_TYPES,
)

router = APIRouter(prefix="/api")


async def _next_supplier_code() -> str:
    """KN-A12 / KN-D15 — satu pembuat nomor untuk seluruh pemanggil; G2-D — melewati nomor yang sudah dipakai."""
    from services.supplier_service import kode_pemasok_baru
    return await kode_pemasok_baru()


async def _boleh_non_produk(actor: Dict[str, Any]) -> bool:
    """G4-C (VB-1) — baris vendor non-produk hanya untuk pemegang `vendor_biaya.view` (F3: dikelola Keuangan)."""
    from dependencies import has_permission
    return await has_permission(actor, "vendor_biaya", "view")


async def _tolak_non_produk_tanpa_izin(actor: Dict[str, Any], sup: Optional[Dict[str, Any]], aksi: str = "view") -> None:
    """Rincian pemasok non-produk tanpa `vendor_biaya.view` → 404 (sama dengan pemasok yang tidak ada).
    G4-C R1 (T2b) — `aksi` tulis (`update` / `delete`) lewat pintu pemasok produk juga butuh `vendor_biaya.<aksi>`
    (403): pemegang `supplier.*` tidak otomatis mengelola pemasok non-produk (rekening, PT, status)."""
    from services import vendor_kind as _vk
    if not (sup and _vk.non_produk(sup)):
        return
    if not await _boleh_non_produk(actor):
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    if aksi != "view":
        from dependencies import has_permission
        if not await has_permission(actor, "vendor_biaya", aksi):
            kata = "menonaktifkan" if aksi == "delete" else "mengubah"
            raise HTTPException(status_code=403, detail=(f"Anda belum punya akses untuk {kata} pemasok non-produk. Minta "
                                                         "Admin menambahkan akses 'Pemasok Non-produk & Tagihan Biaya'."))


@router.get("/suppliers")
async def list_suppliers(request: Request, entity_id: str = None, status: str = None, jenis: str = "produk",
                         per_identitas: bool = False, pt: str = "", asal: bool = False) -> Any:
    """List supplier (optional filter entitas & status). Opt-in paginasi (?page/?page_size).

    KODE P-10 — `per_identitas=true` (pemilih pemasok induk artikel & tautan mitra makloon): pemasok dari SEMUA PT yang
    boleh dibaca akun ini (+ salinan pemasok grup PT-PT itu sendiri, di buku PT mana pun — supaya barang buatan sendiri
    PT X bisa memilih "X" dari sesi PT X), SATU baris per identitas (`pilih_salinan`: salinan di buku PT `pt` bila ada,
    selain itu id terkecil), urut nama, tiap baris membawa `identitas`. Tanpa halaman.

    G4-C (VB-1) — `jenis` = `produk` (bawaan, R1 T2d: semua pemilih pembelian — PO, RFQ, PR, blanket, kontrak, retur,
    makloon, katalog — memanggil tanpa `jenis`) · `non_produk` · `semua` (layar Keuangan, mis. kontrabon). Baris
    non-produk hanya dikirim ke pemegang `vendor_biaya.view`."""
    actor = await require_permission(request, "supplier", "view")
    ctx = await entity_ctx(request)
    from services import vendor_kind as _vk
    query: Dict[str, Any] = {}
    if jenis not in ("produk", "non_produk", "semua"):
        raise HTTPException(status_code=400, detail="Jenis pemasok harus produk, non_produk, atau semua.")
    if status:
        query["status"] = status
    if jenis == "non_produk":
        query.update(_vk.Q_NON_PRODUK if await _boleh_non_produk(actor) else {"id": {"$in": []}})
    elif jenis == "produk" or not await _boleh_non_produk(actor):
        query.update(_vk.Q_PRODUK)
    if per_identitas:
        from services import kode_produk_service as _kode
        scoped = resolve_list_scope_inherit("suppliers", dict(query), ctx, "all")
        sendiri = {**query, "group_entity_id": {"$in": list(ctx.allowed_entity_ids)}}
        proj = {"_id": 0, "id": 1, "name": 1, "kode_singkat": 1, "status": 1, "entity_id": 1, "group_entity_id": 1,
                "partner_kind": 1, "identitas_bersama": 1, **({"origin_type": 1} if asal else {})}   # pemilih lintas PT: hanya isian yang dibutuhkan pilihan
        rows = await db.suppliers.find({"$or": [scoped, sendiri]}, proj).to_list(5000)
        out = _kode.wakil_per_identitas(rows, pt.strip())
        for r in out:
            r["identitas"] = _kode.identitas_pemasok(r)
            r.pop("identitas_bersama", None)
        return sorted(out, key=lambda r: (str(r.get("name") or "").casefold(), r.get("id", "")))
    query = resolve_list_scope_inherit("suppliers", query, ctx, entity_id)
    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            query = merge_query(query, build_search(q, ["name", "code", "pic_name", "city", "npwp", "goods_type"]))
        items, total = await fetch_page(db.suppliers, query, page, page_size, sort_field="created_at", sort_dir=-1)
        # KODE (Task 3) — layar Master Pemasok (berhalaman) menampilkan kode singkat yang sudah dipakai sebagai terkunci.
        # Daftar tanpa halaman (±20 pemilih pembelian, s.d. 500 baris) tidak diberi: tidak membutuhkannya.
        await _dengan_kunci_kode(items)
        return envelope(items, total, page, page_size)
    rows = await db.suppliers.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    return rows


async def _dengan_kunci_kode(rows: List[Dict[str, Any]]) -> None:
    """KODE §5.1 — `kode_singkat_kunci = {terkunci, contoh, alasan}`: kode singkat sudah dipakai kode artikel → isian di
    layar non-aktif + alasan (aturan sama dengan penolakan 409 `KODE_SUDAH_DIPAKAI`)."""
    from services import kode_produk_service as _kode
    for row in rows:
        row["kode_singkat_kunci"] = await _kode.info_kunci("pemasok", row.get("id", ""))


async def _identitas_bersama(utama_id: str, pt: str, ctx: Any) -> Dict[str, Any]:
    """VP-2 — `{identitas_bersama, kode_singkat}` dari pemasok di PT lain; hanya yang boleh dibaca akun ini, selain itu 404."""
    from services import kode_produk_service as _kode
    if not _kode.pemasok_terbaca(await db.suppliers.find_one({"id": utama_id}, {"_id": 0, "entity_id": 1, "group_entity_id": 1}), ctx.allowed_entity_ids):
        raise HTTPException(status_code=404, detail={"code": "PEMASOK_TIDAK_ADA", "message": "Pemasok yang disamakan tidak ditemukan."})
    return await _kode.salinan_baru(utama_id, pt)


_BANK_FIELDS = ("bank_name", "branch", "account_no", "account_holder", "swift_code", "currency")


def _clean_bank(bank: Any) -> Dict[str, str]:
    """PB-02 — rekening bank supplier: simpan hanya kolom yang dikenal, rapikan SWIFT (huruf besar)."""
    if not isinstance(bank, dict):
        return {}
    out = {k: str(bank.get(k) or "").strip() for k in _BANK_FIELDS}
    out["swift_code"] = out["swift_code"].upper().replace(" ", "")
    out["currency"] = out["currency"].upper() or ("IDR" if out["bank_name"] else "")
    return out



@router.get("/suppliers/kembar")
async def pemasok_kembar(request: Request, nama: str = "", npwp: str = "", pt: str = "", kecuali: str = "") -> Dict[str, Any]:
    """VP-2 — pemasok bernama atau ber-NPWP sama di buku PT LAIN yang boleh dibaca akun ini: calon perusahaan yang sama, untuk ditawarkan
    memakai satu kode singkat. Hanya ditawarkan di PT yang artikelnya boleh dari beberapa pemasok; selain itu kosong."""
    await require_permission(request, "supplier", "view")
    ctx = await entity_ctx(request)
    from services import kode_produk_service as _kode
    from services.varian_pemasok_service import dibuka
    pt = pt.strip() or ctx.active_entity_id
    if not (nama.strip() or npwp.strip()) or not await dibuka(pt):
        return {"kembar": []}
    nama_pt = {e["id"]: e.get("short_name") or e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "short_name": 1})}
    return {"kembar": [{"id": s["id"], "name": s.get("name") or "", "kode_singkat": s.get("kode_singkat") or "",
                        "pt": nama_pt.get(str(s.get("entity_id")), "semua PT")}
                       for s in await _kode.pemasok_kembar(nama, npwp, pt, kecuali) if _kode.pemasok_terbaca(s, ctx.allowed_entity_ids)]}


@router.post("/suppliers")
async def create_supplier(payload: SupplierCreate, request: Request) -> Dict[str, Any]:
    """Buat master supplier baru."""
    actor = await require_permission(request, "supplier", "create")
    ctx = await entity_ctx(request)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama supplier wajib diisi")
    from services import kode_produk_service as _kode   # KODE §5.1 — diperiksa sebelum nomor SUP- dikonsumsi
    kode_singkat = _kode.normalisasi_kode("pemasok", payload.kode_singkat)
    bersama: Dict[str, Any] = {}
    if payload.sama_dengan:   # VP-2 — perusahaan yang sama di buku PT lain: identitas dan kodenya ikut, tidak diklaim lagi
        bersama = await _identitas_bersama(payload.sama_dengan, payload.entity_id or ctx.active_entity_id, ctx)
        kode_singkat = bersama["kode_singkat"]
    else:
        await _kode.tolak_kode_ganda("pemasok", kode_singkat)
    # FASE E-7 (E7.7) — pemasok bertipe "Entitas grup" DISIAPKAN OTOMATIS
    # (`services/group_partner_service.sync_group_entity_suppliers`). Membuat baris kedua
    # secara manual akan memecah hutang antar-PT menjadi dua dan membuat saldo pasangan
    # PT tidak lagi cocok — jadi ditolak dengan menunjuk baris yang benar.
    from services import group_partner_service as _grp
    await _grp.assert_new_supplier_allowed(
        payload.name, payload.npwp,
        host_entity_id=payload.entity_id or ctx.active_entity_id)

    sid = new_id("sup")
    # KODE P-10 — klaim atomik kode singkat (identitas baris baru = id-nya) sesudah semua validasi, sebelum nomor SUP-.
    prep = await _kode.siapkan_kode_pemasok({"id": sid}, kode_singkat) if kode_singkat and not bersama else None
    try:
        code = await _next_supplier_code()
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    origin_type = (payload.origin_type or "local").strip().lower()
    if origin_type not in ORIGIN_TYPES:
        origin_type = "local"
    return_policy = normalize_supplier_policy(
        payload.return_policy.dict() if payload.return_policy else None)
    doc = {
        "id": sid,
        "code": code,
        "kode_singkat": kode_singkat,
        **({"identitas_bersama": bersama["identitas_bersama"]} if bersama else {}),
        "name": nama_usaha(payload.name),          # K-1 — EYD otomatis (dokumen baru)
        "npwp": payload.npwp.strip(),
        "status_pkp": payload.status_pkp,
        "pic_name": nama_orang(payload.pic_name),
        "phone": payload.phone.strip(),
        "email": payload.email.strip(),
        "address": payload.address.strip(),
        "city": payload.city.strip(),
        "goods_type": payload.goods_type.strip(),
        "payment_term_code": payload.payment_term_code,
        "lead_time_days": int(payload.lead_time_days or 0),
        "entity_id": payload.entity_id or ctx.active_entity_id,
        "notes": payload.notes,
        "status": "active",
        # ── R0 — Origin + Return Policy ──
        "origin_type": origin_type,
        "country": (payload.country or "").strip(),
        **normalize_location(payload.model_dump()),
        "return_policy": return_policy,
        "bank": _clean_bank(payload.bank),
        "label_pattern": _normalize_label_pattern(payload.label_pattern),
        "created_by": payload.created_by,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    try:
        await db.suppliers.insert_one(doc)
    except Exception:   # KODE P-10 — baris tidak tertulis → klaim kode singkatnya dilepas
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    nama_pemasok.lupakan()
    await audit(actor["name"], "supplier_created", "supplier", doc["id"],
                {"code": code, "name": doc["name"], "npwp": doc["npwp"],
                 "origin_type": origin_type})
    return safe_doc(doc)


@router.get("/suppliers/{supplier_id}/rekening-tujuan")
async def rekening_tujuan(supplier_id: str, request: Request) -> Dict[str, Any]:
    """PP-14 (PG-806) — rekening yang akan ditransfer, untuk form bayar: `{bank_name, account_no, account_holder, baru_diganti}`."""
    await require_any_permission(request, [("vendor_bill", "pay"), ("contra_bon", "pay"), ("expense_bill", "pay"), ("landed_cost", "pay"), ("supplier_prepayment", "pay")])
    ctx = await entity_ctx(request)
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}) or {}
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan")
    assert_entity_access(sup, "suppliers", ctx)
    return {**{k: (sup.get("bank") or {}).get(k) or "" for k in ("bank_name", "account_no", "account_holder")},
            "baru_diganti": await rekening_diganti.masih_baru(sup, ctx.active_entity_id or "")}


@router.get("/suppliers/{supplier_id}")
async def get_supplier(supplier_id: str, request: Request) -> Dict[str, Any]:
    """Detail supplier + ringkasan PO terkait."""
    actor = await require_permission(request, "supplier", "view")
    ctx = await entity_ctx(request)
    sup = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}))
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    await _tolak_non_produk_tanpa_izin(actor, sup)   # G4-C (VB-1)
    assert_entity_access(sup, "suppliers", ctx)
    pos = await db.purchase_orders.find(
        {"supplier_id": supplier_id}, {"_id": 0}
    ).sort("created_at", -1).to_list(50)
    sup["purchase_orders"] = pos
    await _dengan_kunci_kode([sup])
    sup["po_count"] = len(pos)
    sup["po_total_value"] = round(sum(float(p.get("total_amount", 0) or 0) for p in pos), 2)
    return sup


async def _samakan(sup: Dict[str, Any], utama_id: str, actor: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    from services import kode_produk_service as _kode
    if utama_id:
        await _identitas_bersama(utama_id, sup.get("entity_id") or "", ctx)
        hasil = await _kode.satukan_identitas(utama_id, sup["id"])
    else:
        hasil = await _kode.lepaskan_identitas(sup["id"])
    nama_pemasok.lupakan()
    kini = await db.suppliers.find_one({"id": sup["id"]}, {"_id": 0}) or {}
    await audit(actor["name"], "supplier_identity_linked" if utama_id else "supplier_identity_unlinked", "supplier", sup["id"],
                {**hasil, "sama_dengan": utama_id}, before={k: sup.get(k) for k in ("identitas_bersama", "kode_singkat")})
    out = safe_doc(kini)
    await _dengan_kunci_kode([out])
    return out


@router.patch("/suppliers/{supplier_id}")
async def update_supplier(supplier_id: str, payload: GenericPatch, request: Request,
                          dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    """Update field supplier (whitelist)."""
    actor = await require_permission(request, "supplier", "update")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", await entity_ctx(request))   # P1-G: tulisan sama pagarnya dengan pembacaan
    await _tolak_non_produk_tanpa_izin(actor, sup, "update")   # G4-C R1 (T2b)
    allowed = {"name", "npwp", "status_pkp", "pic_name", "phone", "email", "address", "city",
               "goods_type", "payment_term_code", "lead_time_days", "entity_id", "notes", "status",
               "origin_type", "country", "return_policy", "bank", "label_pattern", "kode_singkat", *LOCATION_KEYS}
    if "sama_dengan" in (payload.data or {}):   # VP-2 — menyamakan dengan pemasok PT lain, atau melepasnya ("")
        return await _samakan(sup, str(payload.data["sama_dengan"] or "").strip(), actor, await entity_ctx(request))
    updates = {k: v for k, v in (payload.data or {}).items() if k in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
    updates = await simpan_usang.periksa(sup, updates, dilihat, uang=("bank", "payment_term_code"))   # P1-C (D2)
    if not updates:   # semua isian yang dikirim tidak diubah penyimpannya
        return safe_doc(sup)
    await master_status.periksa("suppliers", updates, supplier_id)
    if "name" in updates:
        updates["name"] = nama_usaha(str(updates["name"] or ""))
    if "pic_name" in updates:
        updates["pic_name"] = nama_orang(str(updates["pic_name"] or ""))
    if "phone" in updates:
        try:
            updates["phone"] = phone_id(str(updates["phone"] or ""))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    from services import kode_produk_service as _kode
    if "kode_singkat" in updates:   # KODE §5.1 — format dulu; kunci, keunikan & klaim sesudah semua validasi (di bawah)
        updates["kode_singkat"] = _kode.normalisasi_kode("pemasok", updates["kode_singkat"])
        salinan = await _kode.salinan_identitas(_kode.identitas_pemasok(sup))
        if all(str(s.get("kode_singkat") or "") == updates["kode_singkat"] for s in salinan or [sup]):
            updates.pop("kode_singkat")   # tidak berubah di baris ini maupun salinannya (P-10)
            if not updates:
                return safe_doc(sup)
    if "status_pkp" in updates:
        updates["status_pkp"] = periksa_status_pkp(updates["status_pkp"])
    if "bank" in updates:
        updates["bank"] = _clean_bank(updates["bank"])
        updates.update(rekening_diganti.tanda(sup.get("bank") or {}, updates["bank"], rekening_diganti.PEMASOK, actor))   # PP-14
    if "label_pattern" in updates:
        updates["label_pattern"] = _normalize_label_pattern(
            updates["label_pattern"] if isinstance(updates["label_pattern"], dict) else None)
    if any(k in updates for k in LOCATION_KEYS):
        updates.update(normalize_location({**{k: sup.get(k, "") for k in LOCATION_KEYS}, **{k: v for k, v in updates.items() if k in LOCATION_KEYS}}))
    from services import vendor_kind as _vk
    if _vk.non_produk(sup) and "entity_id" in updates and updates["entity_id"] != "all":   # G4-C R1 (T2b), F4
        raise HTTPException(status_code=409, detail=("Pemasok non-produk dipakai semua PT (tagihannya per PT), jadi PT-nya "
                                                     "tidak diubah. Ubah jenisnya dulu bila pemasok ini memang khusus satu "
                                                     "PT."))
    if _vk.non_produk(sup) and updates.get("status") == "inactive":
        await _tolak_non_produk_tanpa_izin(actor, sup, "delete")
    if "lead_time_days" in updates:
        try:
            updates["lead_time_days"] = int(updates["lead_time_days"] or 0)
        except (ValueError, TypeError):
            updates["lead_time_days"] = 0
    if "origin_type" in updates:
        ot = str(updates["origin_type"] or "local").strip().lower()
        updates["origin_type"] = ot if ot in ORIGIN_TYPES else "local"
    if "return_policy" in updates:
        updates["return_policy"] = normalize_supplier_policy(updates.get("return_policy"))
    # FASE E-7 (E7.7) — dua pagar pada PATCH:
    #  (a) baris pemasok bertipe "Entitas grup" adalah CERMIN `business_entities`;
    #      identitasnya diubah dari layar Badan Usaha, bukan dari layar Pemasok
    #      (kalau tidak, cermin dan aslinya berbeda dan pagar PO ikut salah menilai);
    #  (b) pemasok biasa tidak boleh "berubah menjadi" badan usaha grup lewat rename.
    if sup.get("partner_kind") == "entity" or sup.get("group_entity_id"):
        blocked = {"name", "npwp", "entity_id"} & set(updates.keys())
        if blocked:
            raise HTTPException(
                status_code=409,
                detail=(f"“{sup.get('name', '')}” adalah cermin badan usaha grup, jadi "
                        f"{', '.join(sorted(blocked))} diubah dari Pengaturan › Perusahaan (PT) › Profil PT "
                        f"(bukan dari layar Pemasok) supaya identitasnya tidak pernah "
                        f"berbeda dengan aslinya."))
    elif "name" in updates or "npwp" in updates:
        from services import group_partner_service as _grp
        await _grp.assert_new_supplier_allowed(
            updates.get("name", sup.get("name", "")),
            updates.get("npwp", sup.get("npwp", "")),
            host_entity_id=sup.get("entity_id", ""))
    # KODE P-10 — kode singkat unik PER IDENTITAS pemasok: salinan pemasok grup satu PT mitra memakai SATU kode bersama.
    # Sesudah semua validasi: kunci sesudah dipakai (per identitas) → dipakai identitas lain → klaim atomik; baris ini
    # ditulis, lalu semua salinannya ikut (`rampungkan_kode_pemasok`). Tulisan gagal → klaim baru dilepas.
    kode_baru = updates.get("kode_singkat")
    prep = await _kode.siapkan_kode_pemasok(sup, kode_baru) if kode_baru is not None else None
    updates["updated_at"] = now_iso()
    try:
        updated = await simpan_usang.tulis_isian("suppliers", sup, updates)
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_baru or "")
        raise
    nama_pemasok.lupakan()
    await rekening_diganti.kabari_pemasok(updated, updates)
    ikut = await _kode.rampungkan_kode_pemasok(prep, kode_baru or "") if prep else []
    await audit(actor["name"], "supplier_updated", "supplier", supplier_id,
                {**updates, **({"kode_singkat_salinan_ikut": ikut} if ikut else {})},
                before={k: sup.get(k) for k in updates})
    out = safe_doc(updated)
    await _dengan_kunci_kode([out])
    return out


@router.delete("/suppliers/{supplier_id}")
async def deactivate_supplier(supplier_id: str, request: Request) -> Dict[str, Any]:
    """Nonaktifkan supplier (soft delete → status inactive)."""
    actor = await require_permission(request, "supplier", "delete")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", await entity_ctx(request))   # P1-G: tulisan sama pagarnya dengan pembacaan
    await _tolak_non_produk_tanpa_izin(actor, sup, "delete")   # G4-C R1 (T2b)
    # FASE E-7 (E7.7) — baris pemasok bertipe "Entitas grup" adalah CERMIN
    # `business_entities`. Menonaktifkannya dari layar Pemasok akan membuat cermin
    # berbeda dengan aslinya: badan usahanya masih hidup, tetapi hutang-piutang
    # antar-PT-nya hilang dari layar pembelian. Status baris ini hanya ikut status
    # badan usahanya (disinkronkan `sync_group_entity_suppliers`).
    if sup.get("partner_kind") == "entity" or sup.get("group_entity_id"):
        raise HTTPException(
            status_code=409,
            detail=(f"“{sup.get('name', '')}” adalah cermin badan usaha di dalam grup, "
                    f"jadi tidak dinonaktifkan dari layar Pemasok. Status barisnya "
                    f"mengikuti status badan usahanya — ubah di "
                    f"**Pengaturan › Perusahaan (PT) › Profil PT** bila PT itu memang berhenti "
                    f"beroperasi."))
    updated = await db.suppliers.find_one_and_update(
        {"id": supplier_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER,
    )
    await audit(actor["name"], "supplier_deactivated", "supplier", supplier_id, {"status": "inactive"},
                before={"status": sup.get("status")})
    return safe_doc(updated)


# ─── Depth #3 — Supplier Price-List (koleksi supplier_price_lists, prefix spl_) ─

def _rupiah(mata_uang: Any) -> str:
    from services.supplier_service import periksa_mata_uang
    try:
        return periksa_mata_uang(mata_uang)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/suppliers/{supplier_id}/price-list")
async def list_supplier_price_list(supplier_id: str, request: Request,
                                   include_inactive: bool = False) -> List[Dict[str, Any]]:
    """Daftar harga (price-list) milik supplier."""
    await require_permission(request, "supplier", "view")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", await entity_ctx(request))   # P18 AUTH-02 IDOR
    query: Dict[str, Any] = {"supplier_id": supplier_id}
    if not include_inactive:
        query["status"] = "active"
    rows = await db.supplier_price_lists.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    return rows


@router.post("/suppliers/{supplier_id}/price-list")
async def create_supplier_price(supplier_id: str, payload: SupplierPriceListCreate,
                                request: Request) -> Dict[str, Any]:
    """Tambah entri harga beli untuk (supplier, product). Unit default = base_unit produk."""
    actor = await require_permission(request, "supplier", "update")
    supplier = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}))
    if not supplier:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(supplier, "suppliers", await entity_ctx(request))   # P1-G: tulisan sama pagarnya dengan pembacaan
    from services import vendor_kind as _vk   # G4-C (VB-1) — daftar harga beli hanya untuk pemasok produk
    if _vk.non_produk(supplier):
        raise HTTPException(status_code=409, detail=_vk.pesan_bukan_produk(supplier, "daftar harga pemasok"))
    product = safe_doc(await db.products.find_one({"id": payload.product_id}, {"_id": 0}))
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    if float(payload.price or 0) <= 0:
        raise HTTPException(status_code=400, detail="Harga harus lebih dari 0")
    currency = _rupiah(payload.currency)

    unit = (payload.unit or "").strip() or product.get("base_unit", "meter")
    ppn = payload.price_includes_ppn
    if ppn is None:   # PP-07 — disimpan pasti: pengaturan PT yang berubah belakangan tidak mengubah arti harga ini
        from services.harga_beli import aturan
        ppn = (await aturan(supplier.get("entity_id", DEFAULT_ENTITY_ID)))["termasuk_ppn"]
    doc = {
        "id": new_id("spl"),
        "supplier_id": supplier_id,
        "supplier_name": supplier.get("name", ""),
        "product_id": product["id"],
        "sku": product.get("sku", ""),
        "product_name": product.get("name", ""),
        "price": round(float(payload.price), 2),
        "unit": unit,
        "min_qty": round(float(payload.min_qty or 0), 2),
        "lead_time_days": int(payload.lead_time_days or 0),
        "valid_from": payload.valid_from or "",
        "valid_until": payload.valid_until or "",
        "currency": currency, "price_includes_ppn": ppn,
        "entity_id": supplier.get("entity_id", DEFAULT_ENTITY_ID),
        "notes": payload.notes or "",
        "status": "active",
        "created_by": payload.created_by or actor["name"],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.supplier_price_lists.insert_one(doc)
    await audit(actor["name"], "supplier_price_created", "supplier", supplier_id,
                {"product": product.get("sku"), "price": doc["price"], "unit": unit})
    return safe_doc(doc)


@router.patch("/supplier-price-list/{entry_id}")
async def update_supplier_price(entry_id: str, payload: GenericPatch, request: Request,
                                dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    """Update entri price-list (whitelist field)."""
    actor = await require_permission(request, "supplier", "update")
    entry = await owner_scope.ambil_dokumen(request, "supplier_price_lists", entry_id,
                                            tidak_ada="Entri price-list tidak ditemukan")
    allowed = {"price", "unit", "min_qty", "lead_time_days", "valid_from",
               "valid_until", "currency", "notes", "status", "price_includes_ppn"}
    updates = {k: v for k, v in (payload.data or {}).items() if k in allowed}
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
    jejak = {"entity_id": entry.get("supplier_id", ""), "after.entry_id": entry_id}
    updates = await simpan_usang.periksa(entry, updates, dilihat, uang=("price",), jejak=jejak)   # P1-C
    if not updates:
        return safe_doc(entry)
    await master_status.periksa("supplier_price_lists", updates, entry_id)
    if "price" in updates:
        updates["price"] = round(float(updates["price"] or 0), 2)
        if updates["price"] <= 0:   # sama dengan menambah
            raise HTTPException(status_code=400, detail="Harga harus lebih dari 0")
    if "currency" in updates:
        updates["currency"] = _rupiah(updates["currency"])
    if "price_includes_ppn" in updates and not isinstance(updates["price_includes_ppn"], bool):
        raise HTTPException(status_code=400, detail="Pilih harganya sudah termasuk PPN atau belum.")
    if "min_qty" in updates:
        updates["min_qty"] = round(float(updates["min_qty"] or 0), 2)
    if "lead_time_days" in updates:
        try:
            updates["lead_time_days"] = int(updates["lead_time_days"] or 0)
        except (ValueError, TypeError):
            updates["lead_time_days"] = 0
    updates["updated_at"] = now_iso()
    updated = await simpan_usang.tulis_isian("supplier_price_lists", entry, updates, jejak=jejak)
    await audit(actor["name"], "supplier_price_updated", "supplier",
                entry.get("supplier_id", ""), {"entry_id": entry_id, **updates})
    return safe_doc(updated)


@router.delete("/supplier-price-list/{entry_id}")
async def deactivate_supplier_price(entry_id: str, request: Request) -> Dict[str, Any]:
    """Nonaktifkan entri price-list (soft delete → status inactive)."""
    actor = await require_permission(request, "supplier", "update")
    entry = await owner_scope.ambil_dokumen(request, "supplier_price_lists", entry_id,
                                            tidak_ada="Entri price-list tidak ditemukan")
    updated = await db.supplier_price_lists.find_one_and_update(
        {"id": entry_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor["name"], "supplier_price_deactivated", "supplier",
                entry.get("supplier_id", ""), {"entry_id": entry_id})
    return safe_doc(updated)


@router.get("/suppliers/{supplier_id}/scorecard")
async def get_supplier_scorecard(supplier_id: str, request: Request) -> Dict[str, Any]:
    """Scorecard supplier dari data nyata (PO + penerimaan + retur)."""
    actor = await require_permission(request, "supplier", "view")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1, "vendor_kind": 1})
    if sup:
        await _tolak_non_produk_tanpa_izin(actor, sup)   # G4-C (VB-1)
        assert_entity_access(sup, "suppliers", await entity_ctx(request))   # P18 AUTH-02 IDOR
        from services import vendor_kind as _vk
        if _vk.non_produk(sup):   # G4-C R2 — tidak dinilai (U7), bukan "tidak ditemukan"
            return {"supplier_id": supplier_id, "has_data": False, "applicable": False,
                    "message": "Pemasok non-produk tidak dinilai skor: tanpa PO dan penerimaan barang."}
    card = await compute_scorecard(supplier_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    return card


@router.get("/suppliers/{supplier_id}/360")
async def get_supplier_360(supplier_id: str, request: Request) -> Dict[str, Any]:
    """Supplier 360 — profil + PO + tagihan + retur + scorecard (data nyata).

    MN-T3 (K-18) — kartu pemasok: + `payables`, `sections_allowed` (PT dari sesi; Semua PT = angka per PT). Bagian
    keuangan yang izin sumbernya tidak dipegang bernilai `null`. G4-A — daftar tagihan/kontrabon/pembayaran/biaya masuk
    dibaca berhalaman dari `GET /suppliers/{id}/card/{daftar}`; di sini hanya `counts` per daftar."""
    actor = await require_permission(request, "supplier", "view")
    ctx = await entity_ctx(request)
    from services import vendor_kind as _vk
    data = await supplier_360(supplier_id, ledgers=await _vk.jenis_terlihat(actor))   # G4-C (M25) per jenis hutang
    if not data:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    await _tolak_non_produk_tanpa_izin(actor, data)   # G4-C (VB-1)
    assert_entity_access(data, "suppliers", ctx)
    from entity_scope import resolve_scope_ids
    from services.party_card import supplier_card
    return await supplier_card(data, actor, resolve_scope_ids(ctx, None), ctx)


@router.get("/suppliers/{supplier_id}/return-policy")
async def get_supplier_return_policy(supplier_id: str, request: Request) -> Dict[str, Any]:
    """R0 — Kebijakan retur supplier efektif (origin + policy + rekomendasi regrade lokal)."""
    await require_permission(request, "supplier", "view")
    ctx = await entity_ctx(request)
    sup = safe_doc(await db.suppliers.find_one({"id": supplier_id}, {"_id": 0}))
    if not sup:
        raise HTTPException(status_code=404, detail="Supplier tidak ditemukan")
    assert_entity_access(sup, "suppliers", ctx)
    return resolve_supplier_return_policy(sup)
