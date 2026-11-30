"""Customers router: CRUD + addresses + CRM-lite (KN_17)."""
from typing import Any, Dict
from fastapi import APIRouter, HTTPException, Request
from pymongo import ReturnDocument
from db import db
from dependencies import require_permission, has_permission, audit
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID
from schemas import CustomerAddress, CustomerCreate, GenericPatch, PaymentProfile
from services.customer_service import (
    enrich_customer, scope_query, can_access_customer,
    normalize_sales_team, pic_of, resolve_team_names,
)
from entity_scope import entity_ctx, guard_doc, resolve_list_scope
from pagination import is_paged, get_page_params, build_search, merge_query, fetch_page, envelope, paginate_list
from request_context import active_entity_or
from services.text_normalize import nama_orang, nama_usaha, phone_id
from services.wilayah_service import normalize_location, LOCATION_KEYS
from role_registry import category_of, roles_in_category  # PR-T4 — kategori kerja dari sifat peran

router = APIRouter(prefix="/api")


async def _data_pajak(data: Dict[str, Any], entity_id: str) -> list:
    """TX-T1 (K-33) — periksa `npwp` dan `tax_profile` pada isian simpan pelanggan (di tempat); kembalikan peringatan
    bentuk (`tax_data_warnings`). Bentuk angka/huruf yang salah → 400; jumlah digit yang menyimpang hanya peringatan
    (konfirmasi konsultan pajak). Kode transaksi pelanggan harus ada di daftar kode PT pelanggan."""
    from services import tax_config_service as tcs
    peringatan: list = []
    try:
        if data.get("npwp"):
            data["npwp"], warn = tcs.periksa_npwp(data["npwp"])
            peringatan += warn
        if "tax_profile" in data:
            aturan = await tcs.tax_settings(entity_id or "")
            data["tax_profile"], warn = tcs.periksa_profil_pajak(
                data["tax_profile"], kode_diizinkan=aturan["kode_transaksi_diizinkan"])
            peringatan += warn
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return peringatan


@router.get("/customers")
async def list_customers(request: Request, entity_id: str = None,
                         segment: str = None, credit_status: str = None,
                         assigned_sales_id: str = None, with_credit: bool = True, for_order: bool = False) -> Any:
    actor = await require_permission(request, "customer", "view")
    ctx = await entity_ctx(request)
    base: Dict[str, Any] = {}
    if segment:
        base["segment"] = segment
    if assigned_sales_id:
        base["assigned_sales_id"] = assigned_sales_id
    base = resolve_list_scope("customers", base, ctx, entity_id)  # entity isolation
    query = scope_query(actor, base)  # row-level: sales -> own customers (+ walk-in PT)
    if for_order:
        # Pemilih pelanggan untuk membuat pesanan (POS / OD / harga khusus / sampel): field ringkas, tanpa kredit.
        # UAT 24 Okt (P14) — dulu sales mendapat SEMUA pelanggan PT di sini (commit b9135ff, menambal data
        # pelanggan tanpa sales) sehingga aturan pemilik E8.10 "sales hanya pelanggannya" bocor. Kini ikut
        # cakupan baris yang sama dengan daftar CRM; pelanggan tanpa sales masuk antrean Admin Sales.
        rows = await db.customers.find(query, {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1, "phone": 1, "entity_id": 1,
                                               "assigned_sales_id": 1, "sales_team": 1, "segment": 1, "addresses": 1,
                                               "default_payment_term": 1, "shared_walk_in": 1,
                                               # TX-T1 — checkout: "Selalu minta faktur pajak" mencentang permintaan
                                               "tax_profile.always_tax_invoice": 1}).sort("name", 1).to_list(3000)
        return rows

    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        if q:
            query = merge_query(query, build_search(q, ["name", "code", "pic_name", "city", "phone", "email"]))
        # credit_status memfilter SETELAH enrichment → tak bisa paginasi murni di DB;
        # ambil superset (bounded) lalu paginasi in-memory agar total akurat.
        if with_credit and credit_status:
            rows = await db.customers.find(query, {"_id": 0}).sort("created_at", -1).to_list(2000)
            enriched = []
            for c in rows:
                ec = await enrich_customer(c, with_credit=True)
                if ec.get("credit", {}).get("status") == credit_status:
                    enriched.append(ec)
            return paginate_list(enriched, page, page_size)
        items, total = await fetch_page(db.customers, query, page, page_size, sort_field="created_at", sort_dir=-1)
        if with_credit:
            items = [await enrich_customer(c, with_credit=True) for c in items]
        else:
            items = [safe_doc(c) for c in items]
        return envelope(items, total, page, page_size)

    rows = await db.customers.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    if with_credit:
        out = []
        for c in rows:
            ec = await enrich_customer(c, with_credit=True)
            if credit_status and ec.get("credit", {}).get("status") != credit_status:
                continue
            out.append(ec)
        return out
    return [safe_doc(c) for c in rows]


@router.post("/customers")
async def create_customer(payload: CustomerCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "create")
    if payload.entity_id:   # KN-E51 — pelanggan tidak boleh dibuat ke entitas yang tidak berhak
        _ctx = await entity_ctx(request)
        if not _ctx.can_access(payload.entity_id):
            raise HTTPException(status_code=403, detail="Tidak berwenang membuat pelanggan di badan usaha ini.")
    # FASE E-7 (E7.7) — keputusan pemilik: "JANGAN membuat pelanggan untuk PT sendiri".
    # Badan usaha grup muncul sebagai PEMASOK bertipe "Entitas grup" di sisi pembeli.
    from services import group_partner_service as _grp
    await _grp.assert_new_customer_allowed(payload.name, getattr(payload, "npwp", "") or "")
    from core_utils import next_doc_number as _ndn
    # REVISI KLIEN 17 Sep — PIC TOKO (pihak pelanggan) & alamat toko WAJIB; alamat "-" tidak diterima.
    if not (payload.pic_name or "").strip():
        raise HTTPException(status_code=400, detail="Nama PIC toko (pihak pelanggan) wajib diisi.")
    if not (payload.phone or "").strip():
        raise HTTPException(status_code=400, detail="Nomor HP/WhatsApp PIC toko wajib diisi.")
    if len((payload.address or "").strip().strip("-").strip()) < 3:
        raise HTTPException(status_code=400, detail="Alamat toko wajib diisi.")
    # TX-T1 — data pajak pelanggan (NPWP & profil pajak) diperiksa sebelum nomor pelanggan diambil.
    _pajak = {"npwp": payload.npwp or "", **({"tax_profile": payload.tax_profile}
                                           if payload.tax_profile is not None else {})}
    _peringatan_pajak = await _data_pajak(_pajak, payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID))
    cust_code = await _ndn("customers", "code", "CUST-", width=4)   # D-01: atomik, bukan count()+1
    # assigned_sales: sales pembuat SELALU jadi pemilik (login = identitas, tak perlu memilih);
    # peran lain (admin/manager/sales_admin) WAJIB memilih sales penanggung jawab.
    assigned_id = payload.assigned_sales_id
    if category_of(actor.get("role")) == "sales":   # PR-T4 — kategori kerja, bukan nama peran
        assigned_id = actor["id"]
    team_pic = pic_of(payload.sales_team and [m.model_dump() for m in payload.sales_team] or [])
    if not assigned_id and not (team_pic or {}).get("sales_id"):
        raise HTTPException(status_code=400, detail="Pilih Sales penanggung jawab (PIC internal) untuk pelanggan ini.")
    assigned_name = ""
    if assigned_id:
        su = await db.users.find_one({"id": assigned_id, "role": {"$in": roles_in_category("sales")}},
                                     {"_id": 0, "name": 1})
        assigned_name = (su or {}).get("name", "")
    # SALES REVAMP V2 — sales team (PIC + co-sales + split). PIC menentukan kepemilikan.
    from services.customer_service import group_sales_max   # KF-T7 — batas anggota tim per PT pelanggan
    sales_team = normalize_sales_team(payload.sales_team, assigned_id, assigned_name, max_members=await group_sales_max(
        payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID)))
    if sales_team:
        pic = pic_of(sales_team)
        if pic and pic.get("sales_id"):
            assigned_id = pic["sales_id"]
            su2 = await db.users.find_one({"id": assigned_id}, {"_id": 0, "name": 1})
            assigned_name = (su2 or {}).get("name", "") or pic.get("name", "")
    sales_team = await resolve_team_names(sales_team)
    profile = (payload.payment_profile or PaymentProfile()).model_dump()
    contacts = [c.model_dump() for c in payload.contacts]
    if not contacts and payload.pic_name:
        contacts = [{"name": payload.pic_name, "role": "PIC", "phone": payload.phone,
                     "email": payload.email, "is_primary": True}]
    customer = {
        "id": new_id("cust"),
        "code": cust_code,
        "name": nama_usaha(payload.name),          # K-1 — EYD otomatis (dokumen baru)
        "pic_name": nama_orang(payload.pic_name),
        "phone": payload.phone,
        "email": payload.email,
        "type": payload.type,
        "city": payload.city,
        **normalize_location(payload.model_dump()),
        "npwp": _pajak["npwp"],
        **({"tax_profile": _pajak["tax_profile"]} if "tax_profile" in _pajak else {}),
        # CR-T1 (K-28) — plafon TIDAK lagi di data pelanggan: selalu 0 (status selalu "active"). Usulan plafon > 0 →
        # pengajuan perubahan kredit atas nama pembuat (di bawah), diputus pemegang `credit_profile.approve`.
        "credit_limit": 0,
        "sales_pic": assigned_name or payload.sales_pic,
        # FASE E-1 (E1.10) — pelanggan milik badan usaha PEMBUATNYA. Dulu jatuh ke
        # DEFAULT_ENTITY_ID sehingga sales CV Kanda Suka membuat pelanggan yang
        # mendarat di PT Kain Suka Cita lalu hilang dari layarnya sendiri.
        "entity_id": payload.entity_id or active_entity_or(DEFAULT_ENTITY_ID),
        "enforce_single_dye_lot": bool(payload.enforce_single_dye_lot),  # P0-4
        "lot_policy": payload.lot_policy or "",                          # P0-4 / KN_15
        "allocation_policy": {},
        # --- CRM-lite (KN_17) ---
        "assigned_sales_id": assigned_id or "",
        "assigned_sales_name": assigned_name,
        "sales_team": sales_team,  # SALES REVAMP V2 — PIC + co-sales + split insentif
        "segment": payload.segment or payload.type or "Retail",
        "tags": payload.tags or [],
        "contacts": contacts,
        "payment_profile": profile,
        "customer_group_id": "",
        "status": "active",
        "created_by": actor["name"],
        "created_at": now_iso(),
        "addresses": [
            {**CustomerAddress(
                recipient_name=payload.pic_name, phone=payload.phone,
                city=payload.city, address=payload.address, is_primary=True
            ).model_dump(), **normalize_location(payload.model_dump())}
        ],
    }
    await db.customers.insert_one(customer)
    await audit(actor["name"], "customer_created", "customer", customer["id"], customer)
    out = await enrich_customer(customer, with_credit=True)
    if float(payload.credit_limit or 0) > 0:
        out["credit_profile_request"] = await _usulan_plafon(customer, float(payload.credit_limit), actor)
    out["tax_data_warnings"] = _peringatan_pajak   # TX-T1 — bentuk NPWP/NIK yang menyimpang (tidak menolak simpan)
    return out


async def _usulan_plafon(customer: Dict[str, Any], plafon: float, actor: Dict[str, Any]) -> Dict[str, Any]:
    """CR-T1 — plafon yang diisi saat pelanggan dibuat menjadi pengajuan `diajukan` (PT = PT pelanggan) atas nama
    pembuat, alasan "Plafon diusulkan saat pelanggan dibuat". Pengajuan yang tidak sah (mis. melebihi batas atas) tidak
    menggagalkan pembuatan pelanggan: jawabannya memuat `error` supaya layar bisa menyebutnya."""
    from services import credit_profile_service as cps
    if not await has_permission(actor, "credit_profile", "update"):
        return {"error": ("Plafon usulan tidak diajukan: Anda belum punya akses untuk mengajukan perubahan kredit. "
                          "Minta Admin menambahkan akses 'Uang Masuk, Piutang & Faktur Pajak'.")}
    try:
        return await cps.submit(customer, customer.get("entity_id") or "",
                                {"limit_mode": cps.MODE_KHUSUS, "credit_limit": round(plafon, 2)},
                                cps.ALASAN_DARI_BUAT, "", actor)
    except HTTPException as exc:
        return {"error": exc.detail}


@router.patch("/customers/{customer_id}")
async def update_customer(customer_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    existing = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not existing:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    if not await can_access_customer(actor, existing):
        raise HTTPException(status_code=403, detail="Customer ini bukan milik Anda")
    # PK-45 (CR-01, K-28) — `credit_limit` TIDAK lagi lewat sini (diabaikan seperti field tak dikenal). CR-T1 — plafon &
    # blokir kredit hanya lewat pengajuan profil kredit; `status` aktif/nonaktif kembali diterima (nilai lain, termasuk
    # "blocked", diabaikan).
    allowed = ["name", "pic_name", "phone", "email", "type", "city", "addresses", *LOCATION_KEYS,
               "npwp", "tax_profile", "sales_pic", "entity_id",   # TX-T1 — data pajak pelanggan (izin customer.update)
               "enforce_single_dye_lot", "lot_policy", "allocation_policy",
               # CRM-lite
               "segment", "tags", "contacts", "payment_profile", "customer_group_id",
               # SALES REVAMP V2 — tim sales (split insentif)
               "sales_team"]
    data = {k: v for k, v in payload.data.items() if k in allowed}
    # Hanya aktif ↔ nonaktif. Status lama "blocked" (blokir kredit sebelum migrasi profil kredit, dibaca sebagai blokir
    # manual oleh `credit_profile_service`) dan "merged" (P18 MASTER-05) tidak bisa dibuka lewat sini.
    if payload.data.get("status") in _STATUS_PELANGGAN and existing.get("status", "active") in _STATUS_PELANGGAN:
        data["status"] = payload.data["status"]
    # K-1/K-2 — EYD otomatis & validasi nomor WhatsApp pada suntingan baru.
    if "name" in data:
        data["name"] = nama_usaha(str(data["name"] or ""))
    if "pic_name" in data:
        data["pic_name"] = nama_orang(str(data["pic_name"] or ""))
    if "phone" in data:
        try:
            data["phone"] = phone_id(str(data["phone"] or ""))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if any(k in data for k in LOCATION_KEYS):
        data.update(normalize_location({**{k: existing.get(k, "") for k in LOCATION_KEYS}, **{k: v for k, v in data.items() if k in LOCATION_KEYS}}))
    if isinstance(data.get("addresses"), list):
        data["addresses"] = [{**a, **normalize_location(a)} if isinstance(a, dict) else a for a in data["addresses"]]
    # SALES REVAMP V2 — validasi tim sales; PIC tetap = pemilik (ubah owner via Reassign).
    if "sales_team" in data:
        aid = existing.get("assigned_sales_id", "")
        aname = existing.get("assigned_sales_name", "")
        from services.customer_service import group_sales_max   # KF-T7 — batas anggota tim per PT pelanggan
        team = normalize_sales_team(data.get("sales_team") or [], aid, aname, max_members=await group_sales_max(
            data.get("entity_id") or existing.get("entity_id")))
        if aid and team:
            if not any(m["sales_id"] == aid for m in team):
                raise HTTPException(status_code=400, detail="Tim sales harus menyertakan pemilik (PIC) saat ini. Ubah pemilik via Reassign.")
            for m in team:
                m["role"] = "pic" if m["sales_id"] == aid else "co"
            total = round(sum(m["split_pct"] for m in team), 2)
            if abs(total - 100.0) > 0.01:
                raise HTTPException(status_code=400, detail=f"Total split insentif harus 100% (saat ini {total}%).")
        data["sales_team"] = await resolve_team_names(team)
    _peringatan_pajak = await _data_pajak(data, data.get("entity_id") or existing.get("entity_id") or "")   # TX-T1
    data["updated_at"] = now_iso()
    # FASE E-7 (E7.7) — pintu belakang yang ditutup: mengganti NAMA/NPWP pelanggan biasa
    # menjadi identitas badan usaha grup akan membuat penjualan antar-PT lolos dari
    # eliminasi margin tanpa pernah melewati layar Antar Entitas.
    if "name" in data or "npwp" in data:
        from services import group_partner_service as _grp
        await _grp.assert_new_customer_allowed(
            data.get("name", existing.get("name", "")),
            data.get("npwp", existing.get("npwp", "")))
    # G5-A R1 (T1 I-1, keputusan M1) — ganti PT pemilik data: titipan lama (dibaca milik PT pemilik) dipindah ke buku PT
    # pemilik LAMA dalam tulisan yang sama (bersyarat), jadi tidak ikut pindah PT tanpa jurnal.
    from services import customer_deposit_service as _cds
    saring, ops = ({}, {})
    if "entity_id" in data:
        saring, ops = _cds.ganti_pemilik(existing, data.get("entity_id") or "", actor.get("name", ""))
    customer = await db.customers.find_one_and_update(
        {"id": customer_id, **saring}, {"$set": data, **ops},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER
    )
    if customer is None:
        raise HTTPException(status_code=409, detail=_cds.PESAN_GANTI_BERSAING)
    if ops:
        from services import customer_balance_service as _cbs   # titipan per PT di saldo tersimpan kedua PT
        await _cbs.refresh_safe(customer_id)
        # G5-A R2 — jejak khusus pemindahan titipan lama ke buku PT pemilik lama (nominal yang dipindah)
        jejak = (ops.get("$push") or {}).get("titipan_pemetaan") or {}
        await audit(actor["name"], "titipan_pindah_pemilik", "customer", customer_id,
                    {"pt_lama": jejak.get("pt") or existing.get("entity_id") or "", "pt_baru": jejak.get("pt_baru") or "",
                     "amount": jejak.get("amount") or 0, "sebab": jejak.get("sebab") or ""},
                    reason="Ganti PT pemilik data: titipan lama tetap di buku PT pemilik lama")
    await audit(actor["name"], "customer_updated", "customer", customer_id,
                {k: customer.get(k) for k in data}, before={k: existing.get(k) for k in data})
    out = await enrich_customer(customer, with_credit=True)
    out["tax_data_warnings"] = _peringatan_pajak   # TX-T1 — bentuk NPWP/NIK yang menyimpang (tidak menolak simpan)
    return out


#: CR-T1 — status pelanggan yang boleh diubah lewat PATCH (blokir kredit pindah ke profil kredit).
_STATUS_PELANGGAN = ("active", "inactive")
PESAN_JALUR_LAMA = "Plafon dan blokir kredit diubah lewat pengajuan perubahan kredit."


@router.put("/customers/{customer_id}/credit")
async def update_customer_credit(customer_id: str, request: Request) -> Dict[str, Any]:
    """CR-T1 (D8) — jalur sementara PK-45 dimatikan: plafon dan blokir kredit diubah lewat pengajuan perubahan kredit
    (`POST /api/customers/{id}/credit-profile-requests`). Pemanggil lama mendapat 410 berkalimat."""
    await require_permission(request, "customer", "view")
    raise HTTPException(status_code=410, detail=PESAN_JALUR_LAMA)


@router.post("/customers/{customer_id}/addresses")
async def add_customer_address(customer_id: str, payload: CustomerAddress, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    address = payload.model_dump()
    address["recipient_name"] = nama_orang(address.get("recipient_name") or "")
    address.update(normalize_location(address))
    customer = await db.customers.find_one_and_update(
        {"id": customer_id},
        {"$push": {"addresses": address}, "$set": {"updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER
    )
    if not customer:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    await audit(actor["name"], "customer_address_added", "customer", customer_id, address)
    return safe_doc(customer)


async def _merge_pair(customer_id: str, source_id: str, request: Request):
    from entity_scope import guard_doc
    actor = await require_permission(request, "customer", "delete")
    docs = []
    for cid in (source_id, customer_id):
        doc = safe_doc(await db.customers.find_one({"id": cid}, {"_id": 0}))
        await guard_doc(request, "customers", doc, not_found=f"Customer {cid} tidak ditemukan")
        docs.append(doc)
    return actor, docs[0], docs[1]


@router.get("/customers/{customer_id}/merge-preview")
async def merge_customer_preview(customer_id: str, source_id: str, request: Request) -> Dict[str, Any]:
    """P18 MASTER-05 — jumlah dokumen yang akan dipindah dari pelanggan duplikat (sumber)."""
    from services import customer_merge_service as cms
    _, src, tgt = await _merge_pair(customer_id, source_id, request)
    try:
        return await cms.preview(src, tgt)
    except cms.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.post("/customers/{customer_id}/merge")
async def merge_customer(customer_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    """P18 MASTER-05 / COMM-01 — gabung pelanggan duplikat `data.source_id` ke pelanggan ini."""
    from services import customer_merge_service as cms
    source_id = str(payload.data.get("source_id") or "")
    reason = str(payload.data.get("reason") or "").strip()
    if len(reason) < 5:
        raise HTTPException(status_code=400, detail="Alasan penggabungan wajib (min. 5 karakter).")
    actor, src, tgt = await _merge_pair(customer_id, source_id, request)
    try:
        res = await cms.merge(src, tgt, actor=actor["name"], reason=reason)
    except cms.MergeError as e:
        raise HTTPException(status_code=e.status, detail=str(e))
    await audit(actor["name"], "customer_merged", "customer", customer_id,
                {"source_id": source_id, "moved": res["moved"]}, before={"source": src.get("name")}, reason=reason)
    return res
