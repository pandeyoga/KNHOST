"""Customer/CRM service (KN_17 CRM-lite).

Derivasi kredit (AR/overdue/status), Customer 360, dan row-level scoping.
SSOT tunggal `customers`. KPI & kredit = DERIVED dari sales_orders/payments/price_approvals.
"""
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from db import db
from core_utils import safe_doc, DEFAULT_ENTITY_ID, rupiah, to_cents, from_cents
# PR-T6 — lintas PT dari himpunan HIDUP `CROSS_ENTITY_ROLES` (pengaturan per peran), bukan daftar nama admin/manager.
from role_registry import CROSS_ENTITY_ROLES
from services.definisi_penjualan import STATUS_TIDAK_DIHITUNG
from services.data_scope import in_clause, own_scoped, owner_ids, owner_ids_now   # PR-T4 — cakupan data peran

# KF-T7 (CR-03) — ambang kontrol kredit (KN_17 §5.2) dulu dua salinan konstanta di sini dan di `ar_aging_service`
# (80 % plafon → peringatan; telat terlama > 14 hari → diblokir). Kini pengaturan `ar.credit_warning_pct` dan
# `ar.overdue_block_days` per PT, dibaca SATU fungsi (`credit_thresholds`). CR-T1 — fungsi itu dibaca
# `credit_profile_service.effective` (ditimpa profil kredit pelanggan per PT); status = `credit_profile_service.status_from`.
NON_AR_METHODS = {"kontan", "tunai", "cash"}
DEAD_STATUSES = set(STATUS_TIDAK_DIHITUNG)   # G5-A — satu daftar dengan angka Pesanan


# ─── SALES REVAMP V2 — Sales team (PIC + co-sales + split) di level CUSTOMER ───
async def group_sales_max(entity_id: Optional[str]) -> int:
    """KF-T7 — maksimum anggota tim sales per pelanggan/pesanan (`sales.group_sales_max_members`, per PT; dulu
    konstanta 2). Dipanggil pemanggil asinkron lalu dikirim ke `apply_group_sales_rule`."""
    from services.nilai_pengaturan import nilai
    return int(await nilai("sales.group_sales_max_members", entity_id))


def apply_group_sales_rule(members: List[Dict[str, Any]], max_members: int) -> None:
    """K-5 (feedback klien 2026-09) — group sales maksimal `max_members` orang (KF-T7: pengaturan
    `sales.group_sales_max_members`, bawaan 2); bila split tidak diisi (semua 0) dibagi rata otomatis
    (2 orang → 50-50, 1 orang → 100)."""
    if len(members) > max_members:
        raise HTTPException(status_code=400, detail=f"Group sales maksimal {max_members} orang "
                                                    f"(1 PIC + {max(max_members - 1, 0)} co-sales).")
    if members and all(m["split_pct"] <= 0 for m in members):
        share = round(100.0 / len(members), 2)
        for m in members:
            m["split_pct"] = share
        members[-1]["split_pct"] = round(100.0 - share * (len(members) - 1), 2)


def normalize_sales_team(raw: Any, assigned_sales_id: str = "", assigned_sales_name: str = "", *,
                         max_members: int) -> List[Dict[str, Any]]:
    """Validasi + normalisasi tim sales customer/order (join/group sales).

    - PIC.sales_id = kunci kepemilikan (== assigned_sales_id).
    - Kosong + ada assigned_sales_id → PIC tunggal 100%.
    - Bila diisi: tepat 1 PIC, Σ split_pct == 100 (toleransi 0.01), tak duplikat, tiap split > 0.
    """
    members: List[Dict[str, Any]] = []
    for m in (raw or []):
        d = m.model_dump() if hasattr(m, "model_dump") else dict(m)
        sid = (d.get("sales_id") or "").strip()
        if not sid:
            continue
        members.append({
            "sales_id": sid,
            "name": (d.get("name") or "").strip(),
            "role": "pic" if d.get("role") == "pic" else "co",
            "split_pct": round(float(d.get("split_pct") or 0), 2),
        })
    if not members:
        if assigned_sales_id:
            return [{"sales_id": assigned_sales_id, "name": assigned_sales_name or "", "role": "pic", "split_pct": 100.0}]
        return []
    apply_group_sales_rule(members, max_members)
    ids = [m["sales_id"] for m in members]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail="Anggota sales tim tidak boleh duplikat.")
    if any(m["split_pct"] <= 0 for m in members):
        raise HTTPException(status_code=400, detail="Setiap anggota sales tim harus punya split insentif > 0%.")
    pic_members = [m for m in members if m["role"] == "pic"]
    if len(pic_members) == 0:
        members[0]["role"] = "pic"
    elif len(pic_members) > 1:
        raise HTTPException(status_code=400, detail="Sales tim harus punya tepat 1 PIC (penanggung jawab).")
    total = round(sum(m["split_pct"] for m in members), 2)
    if abs(total - 100.0) > 0.01:
        raise HTTPException(status_code=400, detail=f"Total split insentif harus 100% (saat ini {total}%).")
    return members


def pic_of(team: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for m in (team or []):
        if m.get("role") == "pic":
            return m
    return (team or [None])[0]


def resolve_customer_sales_team(customer: Dict[str, Any]) -> List[Dict[str, Any]]:
    """SO mewarisi tim sales dari customer; fallback PIC tunggal dari assigned_sales_id."""
    team = customer.get("sales_team") or []
    if team:
        return team
    aid = customer.get("assigned_sales_id") or ""
    if aid:
        return [{"sales_id": aid, "name": customer.get("assigned_sales_name") or "", "role": "pic", "split_pct": 100.0}]
    return []


async def resolve_team_names(team: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Isi `name` tiap anggota dari koleksi users (bila kosong)."""
    out = []
    for m in (team or []):
        nm = m.get("name") or ""
        if not nm and m.get("sales_id"):
            u = await db.users.find_one({"id": m["sales_id"]}, {"_id": 0, "name": 1})
            nm = (u or {}).get("name", "")
        out.append({**m, "name": nm})
    return out


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        s = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            dt = datetime.strptime(str(value)[:10], "%Y-%m-%d")
            return dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None


def _order_grand_total(o: Dict[str, Any]) -> float:
    """NILAI TAGIHAN pesanan = grand total + Σ tagihan tambahan nota debit (`extra_billing_lines[].gross`, PK-32 · K-14).
    Satu-satunya pembaca nilai tagihan untuk sisa tagihan, status bayar, alokasi, dan umur piutang; `grand_total` dan
    `items[]` pesanan sendiri tidak pernah diubah nota."""
    base = float(o.get("grand_total", o.get("total_amount", 0)) or 0)
    extra = sum(float(x.get("gross") or 0) for x in (o.get("extra_billing_lines") or []) if isinstance(x, dict))
    return round(base + extra, 2) if extra else base


def ongkir_ditagih(o: Dict[str, Any]) -> float:
    """Ongkir yang ditagihkan di atas nilai pesanannya (baris `extra_billing_lines` berjenis ongkir)."""
    return round(sum(float(x.get("gross") or 0) for x in (o.get("extra_billing_lines") or []) if isinstance(x, dict) and x.get("jenis") == "ongkir"), 2)


def _order_paid(o: Dict[str, Any]) -> float:
    return sum(float(p.get("amount", 0) or 0) for p in (o.get("payments") or []))


def order_payment_method(o: Dict[str, Any]) -> str:
    """SSOT tunggal deteksi metode bayar order (P3-7).

    Selalu cek `payment_profile_method` DAN `payment_term_code` agar konsisten di
    credit engine, collection worklist, dan AR receipt (hindari drift NON_AR).
    """
    return str((o.get("payment_profile_method") or o.get("payment_term_code") or "")).lower()


# CR-T2 (D8) — `_term_days` dipindah ke `report_basis.hari_termin` (satu aturan hari termin untuk umur piutang, jadwal
# tagihan, proyeksi kas, nota debit, denda lama, selisih bayar); pencarian membuktikan tanpa pemanggil lain.


async def credit_thresholds(entity_id: Optional[str],
                            cache: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """KF-T7 (CR-03) — SATU-SATUNYA pembaca dua ambang kredit untuk PT `entity_id`:
    `{"block_days": ar.overdue_block_days, "warning_ratio": ar.credit_warning_pct ÷ 100}`. CR-T1 — dibaca
    `credit_profile_service.effective` (nilai bawaan PT; profil kredit pelanggan boleh menimpa hari blokir), yang
    hasilnya dipakai `status_from` (kartu pelanggan, pemeriksaan kredit pesanan, umur piutang, beranda).
    `cache` (opsional, per panggilan daftar) = satu kali baca per PT."""
    key = entity_id if entity_id and entity_id != "all" else ""
    if cache is not None and key in cache:
        return cache[key]
    from services.nilai_pengaturan import nilai
    out = {"block_days": int(await nilai("ar.overdue_block_days", key)),
           "warning_ratio": round(float(await nilai("ar.credit_warning_pct", key)) / 100.0, 6)}
    if cache is not None:
        cache[key] = out
    return out


async def compute_customer_credit(customer: Dict[str, Any], entity_id: Optional[str] = None,
                                  cache: Optional[Dict[str, Any]] = None, *, tunai: bool = False) -> Dict[str, Any]:
    """AR outstanding, overdue, dan status kredit (active|warning|blocked).
    `entity_id` (opsional) membatasi AR ke SO badan usaha itu (KPI per entitas = AR Aging).
    CR-T1 — plafon, hari blokir, dan blokir manual dari profil kredit (pelanggan, PT) yang BERLAKU
    (`credit_profile_service.effective`; PT = `entity_id`, atau PT pemilik data pelanggan bila tidak diberikan), status
    dari `credit_profile_service.status_from`. `cache` (opsional, `credit_profile_service.cache_baru()`) = pemanggil daftar
    membaca ambang & plafon bawaan sekali per PT.
    PLG-T10 (KP-5) — tanpa `entity_id`: plafon DAN saldo sama-sama PT pengelola (dulu plafon PT pengelola dibanding
    Σ piutang semua PT → toko yang pindah PT tampil "diblokir" karena piutang lama PT lain). Pelanggan lama tanpa PT
    pengelola: semua PT (perilaku lama)."""
    from services import credit_profile_service as cps
    pt = entity_id if entity_id and entity_id != "all" else (customer.get("entity_id") or "")
    eff = await cps.effective(customer["id"], pt, customer=customer, cache=cache)
    cid = customer["id"]
    credit_limit = float(eff["credit_limit"] or 0)
    # CR-T2 (b) — angka piutang dari SALDO TERSIMPAN per (pelanggan, PT) (`customer_balance_service.get`, disegarkan bila
    # basi atau dihitung untuk tanggal lain), bukan hitung ulang dari semua pesanan tiap dibuka. Lewat tempo & telat
    # terlama dari baris jadwal tagihan (surat jalan, uang muka, baris rencana cicilan — K-16); bagian belum dikirim
    # tidak pernah telat. Pesanan bertermin tunai tanpa DP tetap DILEWATI (perilaku hari ini; CR-T3 yang mengubahnya):
    # tercatat = `ar_delivered − cash_term_amount`, belum dikirim = `open_orders_amount − cash_term_open_amount`.
    from services import customer_balance_service as cbs
    tot = await cbs.get_many(cid, [pt] if pt else None, siap=(cache or {}).get("saldo"))
    ledger = to_cents(tot["ar_delivered"]) - to_cents(tot["cash_term_amount"])
    ar = ledger + to_cents(tot["open_orders_amount"]) - to_cents(tot["cash_term_open_amount"])
    overdue = to_cents(tot["overdue_amount"])
    # Keputusan pemilik K-01 (26 Okt) — "lewat tempo" mulai 1 hari PENUH setelah jatuh tempo (tanggal WIB).
    max_overdue_days = int(tot["days_overdue"] or 0)
    open_orders = int(tot["open_orders_count"] or 0)
    ar, ledger, overdue = from_cents(ar), from_cents(ledger), from_cents(overdue)
    # CR-T1 — blokir manual kini di profil kredit (dulu `customers.status == "blocked"`); telat > 0 hari ⇔ overdue > 0
    status = cps.status_from(eff, ar, max_overdue_days)
    return {
        "credit_limit": credit_limit,
        "ar_outstanding": ar,
        "ar_ledger": ledger,
        "exposure": from_cents(to_cents(ar) - to_cents(ledger)),
        # Pesanan tunai yang sudah dikirim tetapi belum dibayar (sama dengan Umur Piutang): tidak dihitung ke batas kredit. Hanya daftar pelanggan yang
        # memintanya (`tunai`), dan jalurnya terdaftar di `nominal_registry.JALUR`.
        **({"tunai_belum_dibayar": from_cents(to_cents(tot["cash_term_amount"]))} if tunai else {}),
        "overdue_amount": overdue,
        "max_overdue_days": max_overdue_days,
        "open_orders": open_orders,
        "available_credit": round(max(credit_limit - ar, 0), 2) if credit_limit > 0 else None,
        "deposit_balance": round(float(tot["deposit_balance"] or 0), 2),   # CR-T2 — cermin titipan di saldo tersimpan
        "status": status,
        # CR-T1 (L6) — asal nilai yang dipakai mesin: kartu pelanggan & pemeriksaan kredit pesanan menuliskannya.
        "limit_source": eff["limit_source"], "profile_entity_id": eff["entity_id"],
        "overdue_block_days": eff["overdue_block_days"], "block_days_source": eff["block_days_source"],
        "warning_ratio": eff["warning_ratio"], "credit_status_manual": eff["credit_status"],
        "block_reason": eff["block_reason"],
    }


async def _nama_akun(uid: str, cache: Optional[Dict[str, Any]] = None) -> str:
    nama = (cache or {}).setdefault("nama_akun", {}) if cache is not None else {}
    if uid not in nama:
        nama[uid] = ((await db.users.find_one({"id": uid}, {"_id": 0, "name": 1})) or {}).get("name", "")
    return nama[uid]


async def siapkan_kredit(customers: List[Dict[str, Any]], entity_id: Optional[str] = None, *, periksa: bool = True) -> Dict[str, Any]:
    """G5-D — cache untuk menghitung kredit BANYAK pelanggan: profil kredit dan saldo tersimpan diambil massal, ambang &
    plafon bawaan sekali per PT. Diteruskan ke `compute_customer_credit(..., cache=)` / `enrich_customer(..., cache=)`.
    `periksa` = lihat `customer_balance_service.muat` (ringkasan beranda: False)."""
    from services import credit_profile_service as cps
    from services import customer_balance_service as cbs
    cache = cps.cache_baru()
    await cps.muat_profil(cache, [c.get("id") for c in customers])
    pt = entity_id if entity_id and entity_id != "all" else ""
    await cbs.muat(cache, [(c.get("id") or "", pt or c.get("entity_id") or "") for c in customers], periksa=periksa)
    return cache


async def enrich_banyak(customers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`enrich_customer` (dengan kredit) untuk daftar — kueri massal, hasil sama dengan satu per satu (+ `tunai_belum_dibayar`)."""
    cache = await siapkan_kredit(customers)
    return [await enrich_customer(c, cache=cache, tunai=True) for c in customers]


async def enrich_customer(customer: Dict[str, Any], with_credit: bool = True,
                          cache: Optional[Dict[str, Any]] = None, *, tunai: bool = False) -> Dict[str, Any]:
    """Tambah assigned_sales_name + ringkasan kredit ke dokumen customer. `cache` = lihat `siapkan_kredit`."""
    c = safe_doc(customer)
    if c.get("assigned_sales_id") and not c.get("assigned_sales_name"):
        c["assigned_sales_name"] = await _nama_akun(c["assigned_sales_id"], cache)
    if not c.get("assigned_sales_name"):
        # M19 (pemilik 16 Nov) — sales penanggung jawab tampil "—" walau pelanggan punya tim sales: jatuh ke PIC tim.
        pic = pic_of(c.get("sales_team") or [])
        if pic:
            nm = pic.get("name") or ""
            if not nm and pic.get("sales_id"):
                nm = await _nama_akun(pic["sales_id"], cache)
            c["assigned_sales_name"] = nm
    if with_credit:
        c["credit"] = await compute_customer_credit(c, cache=cache, tunai=tunai)
    return c


# CR-T3 (D8) — `check_credit_for_order` dan `evaluate_credit_gate` DIHAPUS: satu mesin gerbang kredit di
# `services/credit_gate.evaluate` (pesanan dibuat/diubah, lepas gudang, surat jalan, pratinjau checkout).


async def customer_360(customer_id: str) -> Optional[Dict[str, Any]]:
    """Profil lengkap + riwayat order/dokumen/special price + kredit."""
    customer = safe_doc(await db.customers.find_one({"id": customer_id}, {"_id": 0}))
    if not customer:
        return None
    customer = await enrich_customer(customer, with_credit=True)
    orders = await db.sales_orders.find(
        {"customer_id": customer_id},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "payment_status": 1,
         "grand_total": 1, "total_amount": 1, "created_at": 1, "sales_name": 1, "payments": 1,
         "extra_billing_lines": 1,   # PK-32 — nilai tagihan
         "entity_id": 1, "payment_profile_method": 1, "payment_term_code": 1},   # G1-C — piutang atau tunai
    ).sort("created_at", -1).to_list(100)
    from services.customer_activity import aktivitas_toko
    from services.credit_note_service import outstanding
    from services.report_basis import pesanan_piutang
    order_history = []
    for o in orders:
        sisa = 0.0 if o.get("status") in DEAD_STATUSES else outstanding(o)
        order_history.append({
            "id": o.get("id"), "number": o.get("number"), "status": o.get("status"),
            "payment_status": o.get("payment_status"), "grand_total": _order_grand_total(o),
            "paid": _order_paid(o), "created_at": o.get("created_at"), "sales_name": o.get("sales_name", ""),
            # G1-C — sisa RESMI per pesanan: pesanan yang tidak jadi (batal, ditolak, draf, kedaluwarsa) tidak bersisa;
            # `is_receivable` = ikut piutang (bukan tunai), aturan yang sama dengan `credit.ar_outstanding`.
            "entity_id": o.get("entity_id", ""), "outstanding": sisa, "is_open": sisa > 0.01,
            "is_receivable": pesanan_piutang(o),
        })
    docs = await db.generated_documents.find(
        {"customer_id": customer_id}, {"_id": 0}
    ).sort("created_at", -1).to_list(100)
    if not docs:  # fallback: dokumen tertaut via order
        oids = [o.get("id") for o in orders]
        if oids:
            docs = await db.generated_documents.find(
                {"order_id": {"$in": oids}}, {"_id": 0}
            ).sort("created_at", -1).to_list(100)
    special_prices = await db.price_approvals.find(
        {"customer_id": customer_id}, {"_id": 0}
    ).sort("created_at", -1).to_list(100)
    followups = await db.collection_followups.find(
        {"customer_id": customer_id}, {"_id": 0}
    ).sort("created_at", -1).to_list(100)
    overrides = await db.credit_overrides.find(
        {"customer_id": customer_id}, {"_id": 0}
    ).sort("created_at", -1).to_list(50)
    # §3-C — riwayat sample yang pernah dipotong untuk pelanggan ini (baris SO ber-is_sample)
    sample_orders = await db.sales_orders.find(
        {"customer_id": customer_id, "has_sample": True},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "items": 1, "created_at": 1}
    ).sort("created_at", -1).to_list(100)
    samples = [{"id": o["id"], "number": o.get("number"), "product_name": it.get("product_name"), "sku": it.get("sku"),
                "length": it.get("base_quantity") or it.get("quantity"), "unit": it.get("base_unit") or it.get("unit"),
                "amount": it.get("line_total") or it.get("subtotal"), "status": it.get("sample_cut_status") or o.get("status"),
                "child_roll_no": it.get("child_roll_no"), "created_at": o.get("created_at"), "cut_at": it.get("cut_at")}
               for o in sample_orders for it in o.get("items", []) if it.get("is_sample")]
    # Sesi 16 — kwitansi penerimaan pelanggan (HP sales: tab Kwitansi)
    payments = await db.ar_receipts.find(
        {"customer_id": customer_id, "status": {"$ne": "void"}},
        {"_id": 0, "id": 1, "number": 1, "amount": 1, "method": 1, "receipt_date": 1, "created_at": 1, "notes": 1}
    ).sort("created_at", -1).to_list(50)
    # UAT 24 Okt (audit UI tahap 2) — G2-08: jumlah pesanan & LTV dulu ikut menghitung SO batal/kedaluwarsa
    # ("1 order · LTV Rp 224.573" untuk pelanggan yang satu-satunya pesanannya dibatalkan). Riwayat tetap utuh.
    # PLG-T7 — jumlah pesanan & LTV memakai SATU definisi belanja (`customer_activity.adalah_belanja`: tanpa draf, sampel,
    # pengganti retur); belanja terakhir = `aktivitas_toko` (sama dengan top pelanggan, Tanya KN, tindak lanjut).
    # G5-A — dihitung atas SELURUH pesanan toko (dulu 100 terbaru) dengan angka Pesanan: tanpa PPN, tanpa batal.
    from services.definisi_penjualan import total_pesanan
    belanja = await total_pesanan({"customer_id": customer_id})
    semua = await db.sales_orders.count_documents({"customer_id": customer_id})
    akt = (await aktivitas_toko([customer_id]))[customer_id]
    return {
        **customer,
        "payments": payments,
        "order_history": order_history,
        "document_history": [safe_doc(d) for d in docs],
        "special_price_history": [safe_doc(s) for s in special_prices],
        # CR-T5 — janji bayar berlencana status (dihitung saat dibaca: menunggu · ditepati · ingkar)
        "collection_followups": await _janji_berstatus([safe_doc(f) for f in followups]),
        "credit_overrides": [safe_doc(o) for o in overrides],
        "sample_history": [safe_doc(s) for s in samples],
        "stats": {
            "total_orders": belanja["jumlah"],
            "lifetime_value": belanja["nilai"],
            # PLG-AKHIR (M2) — nama kunci lama; isinya = pesanan BUKAN belanja (batal/draf/kedaluwarsa/ditolak/sampel/pengganti)
            "cancelled_orders": semua - belanja["jumlah"],
            "first_order_date": akt["first_order_at"], "last_order_date": akt["last_order_at"],
            "last_order_number": akt["last_order_number"], "last_shipped_date": akt["last_shipped_at"],
            "samples_cut": sum(1 for s in samples if s.get("status") == "done"),
        },
    }


async def _janji_berstatus(followups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from services.credit_desk_service import with_promise_status   # CR-T5
    return await with_promise_status(followups)


def own_customer_clause(user: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanggan "milik" sales: PIC (`assigned_sales_id`), anggota tim sales, atau pelanggan umum/walk-in PT
    (`shared_walk_in`, keputusan pemilik P14-K2 24 Okt: satu per PT, boleh dipakai semua sales).
    PR-T4 — pemilik = `owner_ids` pengguna (cakupan "tim" ikut memuat anggota timnya)."""
    v = in_clause(owner_ids_now(user) or [(user or {}).get("id") or "__tanpa_pemilik__"])
    return {"$or": [{"assigned_sales_id": v}, {"sales_team.sales_id": v}, {"shared_walk_in": True}]}


def scope_query(user: Dict[str, Any], base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Row-level scoping (KN_17 §4, E8.10): cakupan data bukan "semua" (bawaan Sales) → hanya pelanggan
    miliknya/timnya (+ walk-in PT). PR-T4: dibaca dari sifat peran `data_scope`."""
    q = dict(base or {})
    if user and own_scoped(user):
        ands = list(q.pop("$and", []) or [])
        ands.append(own_customer_clause(user))
        q["$and"] = ands
    return q


#: Tujuan akses pelanggan (`can_access_customer(..., untuk=…)`) — PLG-T10, ruling R-T10a dan putaran tinjauan 1:
#:   PENGELOLA (bawaan) — data TINGKAT TOKO / agregat lintas PT (kartu 360, riwayat pemilik, …): PT pengelola;
#:   BACA_PT  — bacaan yang SUDAH disaring ke PT pengguna (rekening koran per PT, rincian umur piutang per PT, daftar
#:              kartu per PT, posisi bersih per PT, jadwal tagihan per PT, laporan titipan per PT, penagihan): juga PT
#:              tempat toko punya dokumen NYATA (spec F5 — akses baca PT lama);
#:   UBAH     — tulis atas nama toko (ubah data, alamat, pengajuan kredit, pesanan, kwitansi, konversi lead): PT
#:              pengelola.
PENGELOLA, BACA_PT, UBAH = "pengelola", "baca_pt", "ubah"


async def can_access_customer(user: Dict[str, Any], customer: Dict[str, Any], *, untuk: str = PENGELOLA) -> bool:
    """Boleh pelaku membuka/menulis pelanggan ini untuk tujuan `untuk` (lihat `PENGELOLA`/`BACA_PT`/`UBAH`)?
    Peran lintas PT: selalu. Peran ber-cakupan sendiri (bawaan Sales): PT pengelola di PT pengguna DAN
    pemegang/anggota tim/pelanggan umum — sama untuk semua tujuan. Peran lain: `BACA_PT` = PT pengelola ATAU PT tempat
    toko punya dokumen nyata (`_pt_dokumen_diizinkan`); `PENGELOLA` dan `UBAH` = PT pengelola saja."""
    if untuk not in (PENGELOLA, BACA_PT, UBAH):
        raise ValueError(f"untuk tidak dikenal: {untuk}")
    if not user or not customer:
        return False
    role = user.get("role")
    # Peran lintas PT (bawaan: Admin & Manajer; diatur per peran) → oversight semua entitas.
    if role in CROSS_ENTITY_ROLES:
        return True
    if own_scoped(user):   # PR-T4 — cakupan data peran (bawaan Sales: milik sendiri)
        # INV-ENTITY-01 (KN-076-IDOR-READ-SUBRES P0): isolasi lintas-entitas untuk role ter-scope.
        # Dokumen customer di luar entitas yang diizinkan aktor → TOLAK, walau assigned_sales_id cocok
        # (seed bisa meng-assign sales ke customer entitas lain — tetap tak boleh diakses lintas-PT).
        if not _entity_allowed(user, customer):
            return False
        ids = await owner_ids(user) or []
        return (customer.get("assigned_sales_id") in ids or bool(customer.get("shared_walk_in"))
                or any(m.get("sales_id") in ids for m in customer.get("sales_team") or []))
    # PLG-T10 (KP-5) — bacaan per PT: keuangan PT lama tetap membuka rekening koran & piutang lama toko yang pindah.
    if untuk == BACA_PT:
        return await _pt_dokumen_diizinkan(user, customer)
    return _entity_allowed(user, customer)


def _pt_pengguna(user: Dict[str, Any]) -> List[str]:
    return user.get("allowed_entity_ids") or ([user.get("home_entity_id")] if user.get("home_entity_id") else [])


def _entity_allowed(user: Dict[str, Any], customer: Dict[str, Any]) -> bool:
    ent = customer.get("entity_id")
    allowed = _pt_pengguna(user)
    return not (ent and allowed and ent not in allowed)


#: Kolom uang baris saldo tersimpan yang menandai dokumen NYATA di PT itu (piutang, pesanan terbuka, giro, titipan,
#: saldo kredit, denda). Baris nol tercipta oleh bacaan biasa (`customer_balance_service.get` → `refresh`), jadi
#: keberadaan baris saja BUKAN dasar akses (tinjauan Task 10, I1).
_UANG_SALDO = ("ar_delivered", "open_orders_amount", "giro_outstanding", "deposit_balance", "store_credit_balance",
               "penalty_outstanding")


async def _pt_dokumen_diizinkan(user: Dict[str, Any], customer: Dict[str, Any]) -> bool:
    """PLG-T10 (KP-5) — `_entity_allowed`, ATAU pelanggan punya dokumen NYATA di salah satu PT pengguna: pesanan hidup
    di PT itu (aturan yang sama dengan cakupan umur piutang `ar_aging_service._load_scope`), atau baris saldo
    tersimpan PT itu dengan nominal ≠ 0 (`_UANG_SALDO`). `customers.entity_id` hanya pemilik data master; uang per
    (pelanggan, PT dokumen)."""
    if _entity_allowed(user, customer):
        return True
    pts, cid = _pt_pengguna(user), customer.get("id")
    if not cid or not pts:
        return False
    if await db.sales_orders.find_one({"customer_id": cid, "entity_id": {"$in": pts},
                                       "status": {"$nin": sorted(DEAD_STATUSES)}}, {"_id": 1}):
        return True
    bernominal = [{k: {"$gt": 0}} for k in _UANG_SALDO] + [{k: {"$lt": 0}} for k in _UANG_SALDO]
    return bool(await db.customer_balances.find_one({"customer_id": cid, "entity_id": {"$in": pts}, "$or": bernominal},
                                                    {"_id": 1}))


async def can_collect_customer(user: Dict[str, Any], customer: Dict[str, Any]) -> bool:
    """Penagihan: pelanggan milik sales ATAU pelanggan yang pernah ia pesankan (pesanan buatannya) ATAU — G2-B putaran 1
    (b2-I3, O1-6) — pelanggan yang salah satu pesanan terbukanya ia tagih (`penanggung_tagih`: pemilik pesanan nonaktif →
    sales pelanggan sekarang). Co-sales tidak menagih (hanya melihat). PLG-T10 — PT: pengelola ATAU PT tempat toko
    punya dokumen (`_pt_dokumen_diizinkan`), jadi sales lama tetap menagih pesanan lamanya sesudah toko pindah PT.
    Tingkat `BACA_PT`: penagihan = pesanan per PT (daftar tagih disaring PT pesanan)."""
    if await can_access_customer(user, customer, untuk=BACA_PT):
        return True
    if not own_scoped(user) or not await _pt_dokumen_diizinkan(user, customer):
        return False
    ids = await owner_ids(user) or [user.get("id")]
    if await db.sales_orders.find_one({"customer_id": customer.get("id"), "sales_id": in_clause(ids)}, {"_id": 1}):
        return True
    from services import penanggung_tagih as ptg
    terbuka = [o async for o in db.sales_orders.find(
        {"customer_id": customer.get("id"), "status": {"$nin": sorted(DEAD_STATUSES)}, "payment_status": {"$ne": "paid"}},
        {"_id": 0, "id": 1, "customer_id": 1, "sales_team": 1, "sales_id": 1})]
    penilai = ptg.Penilai({customer.get("id"): customer})
    await penilai.muat(terbuka)
    return any(penilai.peran(o, ids) == ptg.PERAN_PJ for o in terbuka)


async def can_read_customer_orders(user: Dict[str, Any], customer: Dict[str, Any]) -> bool:
    """G1-E (O1-6) — MEMBACA tagihan & kredit satu toko: yang menagihnya (`can_collect_customer`) ATAU yang punya pesanan
    di toko itu menurut aturan "Pesanan Saya" (`sales_ownership.owner_clause`), termasuk co-sales pesanan: ia melihat,
    tidak menagih. Menagih dan mencatat tetap `can_collect_customer`."""
    if await can_collect_customer(user, customer):
        return True
    pts = _pt_pengguna(user)
    if not own_scoped(user) or not customer.get("id") or not pts:
        return False
    from services.sales_ownership import merge, owner_clause
    return bool(await db.sales_orders.find_one(
        merge({"customer_id": customer["id"], "entity_id": {"$in": pts}}, owner_clause(user)), {"_id": 1}))


async def can_view_credit(user: Dict[str, Any], customer: Dict[str, Any]) -> bool:
    """Plafon, eksposur, saldo piutang, dan aturan denda satu pelanggan. G1-E — peran bercakupan terbatas (bawaan Sales):
    toko yang ia pegang / ia tagih / yang punya pesanannya (`can_read_customer_orders`); toko sales lain "terkunci" tanpa
    piutang dan harga (rancangan toko §6.4, 11 Des; sejak itu checkout toko sales lain memang ditolak). Peran lain:
    PT pengelola, seperti sebelumnya."""
    if user.get("role") in CROSS_ENTITY_ROLES:   # PR-T6
        return True
    if own_scoped(user):
        return await can_read_customer_orders(user, customer)
    return _entity_allowed(user, customer)


async def collection_worklist(
    user: Dict[str, Any], sales_id: Optional[str] = None, entity_id: Optional[str] = None,
    entity_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Daftar tagihan (order outstanding) untuk follow-up penagihan (KN_17 paragraf 7).

    `entity_ids` (bukan `None`) = cakupan PT yang boleh dibaca pengguna: PESANAN dibatasi ke PT itu (gate Meja
    gelombang 1 — sales PT-A tak boleh melihat baris PT lain). PLG-T10 (KP-5) — `entity_id` kini juga menyaring PT
    PESANAN (dulu PT pelanggan): pelanggan dipilih lewat pesanannya di PT itu, jadi pesanan PT lama milik toko yang
    sudah pindah PT tetap ada di daftar tagih PT lama — sama dengan umur piutang & papan tagih beranda.

    G2-B (10-DP-02/03; keputusan pemilik M2, O1-6) — daftar milik sales (cakupan data terbatas, atau `sales_id`) =
    pesanan yang PENANGGUNG JAWAB TAGIH-nya sales itu (`penanggung_tagih`: pemilik pesanan; bila pemilik nonaktif →
    sales pelanggan sekarang) DITAMBAH pesanan bersama tempat ia co-sales (baris `peran_tagih = "co_sales"`: melihat,
    tidak menagih). Dulu: semua pesanan pelanggan yang kini dipegangnya + pesanan buatannya."""
    from services import penanggung_tagih as ptg
    # PR-T4 — cakupan data peran: pemilik = `owner_ids` (bawaan Sales: dirinya; "tim": + anggota timnya).
    own = (await owner_ids(user) or None) if own_scoped(user) else None
    ids = list(own) if own else ([sales_id] if sales_id else None)
    orders, cmap, penilai, peran = await pesanan_tagih(ids, entity_id=entity_id, entity_ids=entity_ids)
    rows: List[Dict[str, Any]] = []
    # PK-41 (RP-03) — yang ditagih = BARIS TERKIRIM (per surat jalan) yang masih bersisa: jatuh tempo = jatuh tempo
    # tertua, `days_late` = telat terlama, `outstanding` = sisa bagian terkirim; bagian belum dikirim (`exposure`) belum
    # punya jatuh tempo (F-16) dan tidak ditagih.
    from services import report_basis as rb
    from services.book_date import tanggal_buku
    lines_by_order = await rb.baris_tagihan(orders, cmap, per=tanggal_buku())
    for o in orders:
        sm = rb.ringkas_baris(lines_by_order.get(o["id"]) or [])
        if sm["due_date"] is None:
            continue   # F-16 — belum dikirim: belum punya jatuh tempo (bukan "30 hari lagi")
        c = cmap.get(o["customer_id"], {})
        rows.append({
            "order_id": o.get("id"), "order_number": o.get("number"),
            "customer_id": o.get("customer_id"), "customer_name": o.get("customer_name"),
            "customer_phone": c.get("phone", ""),   # G7-L1 — tombol WhatsApp di daftar tagih HP
            "assigned_sales_id": c.get("assigned_sales_id", ""),
            "outstanding": sm["tagih"],   # CR-T2 — sisa baris berjatuh tempo (surat jalan, uang muka, rencana)
            "overdue_amount": sm["overdue"],   # U-17 — hanya bagian yang jatuh temponya sudah lewat (= Umur Piutang)
            "exposure": sm["exposure"],
            "due_date": sm["due_date"],
            "days_late": sm["max_days"],
            "overdue": sm["max_days"] > 0,
            "tunai": rb.pesanan_tunai(o),
            "sales_name": o.get("sales_name", ""),
            "entity_id": o.get("entity_id", ""),
            # putaran 1 (b2-I3) — "pesanan Anda · pelanggan sales lain" hanya untuk baris yang ia tagih (bukan co-sales)
            "via_own_order": bool(ids and c.get("assigned_sales_id") not in ids
                                  and (peran.get(o["id"]) or ptg.PERAN_PJ) == ptg.PERAN_PJ),
            # G2-B (O1-6) — penanggung jawab tagih pesanan & peran pelaku (penagih / co-sales yang melihat)
            "penanggung_jawab_id": penilai.penanggung_jawab(o),
            "peran_tagih": peran.get(o["id"]) or ptg.PERAN_PJ,
        })
    rows.sort(key=lambda r: (-r["days_late"], str(r["order_number"] or "")))   # G5-D — telat sama: nomor pesanan, urutannya tetap
    return rows


async def pesanan_tagih(ids: Optional[List[str]], *, entity_id: Optional[str] = None,
                        entity_ids: Optional[List[str]] = None) -> tuple:
    """Pemilihan pesanan daftar tagih (`collection_worklist`; PLG-AKHIR: juga Tanya KN `ai_tools._ar_orders`) →
    `(pesanan, peta pelanggan, Penilai, peran per pesanan)`. Pesanan hidup & belum lunas; `entity_id`/`entity_ids` = PT
    PESANAN; `ids` (pemilik) → hanya pesanan yang ia tagih atau ikut lihat sebagai co-sales (O1-6, `peran`). Kursor
    tanpa batas (RP-01)."""
    from services import penanggung_tagih as ptg
    proj_cus = {"_id": 0, "id": 1, "name": 1, "phone": 1, "assigned_sales_id": 1, "payment_profile": 1}
    syarat: List[Dict[str, Any]] = [{"status": {"$nin": sorted(DEAD_STATUSES)}, "payment_status": {"$ne": "paid"}}]
    if entity_id and entity_id != "all":
        syarat.append({"entity_id": entity_id})
    if entity_ids is not None:
        syarat.append({"entity_id": {"$in": list(entity_ids)}})
    # PK-41 (RP-01) — pelanggan & pesanan dibaca dengan kursor tanpa batas (dulu 3.000 / 8.000).
    cmap: Dict[str, Dict[str, Any]] = {}
    if ids:
        v = in_clause(ids)
        cmap = {c["id"]: c async for c in db.customers.find({"assigned_sales_id": v}, proj_cus)}
        syarat.append({"$or": [{"customer_id": {"$in": list(cmap)}}, {"sales_team.sales_id": v}, {"sales_id": v}]})
    oq: Dict[str, Any] = {"$and": syarat}
    orders = [o async for o in db.sales_orders.find(
        oq,
        {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1,
         "status": 1, "payment_status": 1, "grand_total": 1, "total_amount": 1, "extra_billing_lines": 1,
         "payments": 1, "created_at": 1, "sales_name": 1, "payment_term_code": 1,
         "payment_term_days": 1, "payment_profile_method": 1, "entity_id": 1, "sales_team": 1, "sales_id": 1})]
    # G2-B — pelanggan pesanan di luar daftar pelanggan sales itu (pesanan miliknya / co-sales) ikut dimuat;
    # PLG-T10 — tanpa saringan sales: semua pelanggan pesanan di PT itu
    lain = sorted({o.get("customer_id") or "" for o in orders} - set(cmap) - {""})
    if lain:
        async for c in db.customers.find({"id": {"$in": lain}}, proj_cus):
            cmap[c["id"]] = c
    penilai = ptg.Penilai(cmap)
    await penilai.muat(orders)
    peran: Dict[str, str] = {}
    if ids:
        for o in orders:
            peran[o["id"]] = penilai.peran(o, ids)
        orders = [o for o in orders if peran.get(o["id"])]
    return orders, cmap, penilai, peran


async def collection_reminders(
    user: Dict[str, Any], days_ahead: int = 7, sales_id: Optional[str] = None, entity_id: Optional[str] = None,
    entity_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Reminder penagihan (KN_17 §7 / 4b): overdue + akan jatuh tempo <= days_ahead, + flag reminded."""
    rows = await collection_worklist(user, sales_id=sales_id, entity_id=entity_id, entity_ids=entity_ids)
    span = abs(int(days_ahead or 0))
    sel = [r for r in rows if r["days_late"] >= -span]
    if not sel:
        return []
    order_ids = [r["order_id"] for r in sel]
    # G2-D (4a, audit 05-A2-8) — masa tenang sesudah "sudah ditagih" = `ar.followup_cooldown_days` PT pesanan (bawaan 7).
    from services.nilai_pengaturan import nilai
    tenang = {e: int(await nilai("ar.followup_cooldown_days", e)) for e in {r.get("entity_id") or "" for r in sel}}
    from services.ar_aging_service import dalam_jeda_tunai, pembaca_jeda_tunai
    jeda = pembaca_jeda_tunai()
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=max(tenang.values(), default=0))).isoformat()
    fus = await db.collection_followups.find(
        {"order_id": {"$in": order_ids}, "outcome": "reminded", "created_at": {"$gte": cutoff}},
        {"_id": 0, "order_id": 1, "created_at": 1},
    ).to_list(4000)
    terakhir: Dict[str, str] = {}
    for f in fus:
        terakhir[f["order_id"]] = max(terakhir.get(f["order_id"], ""), str(f.get("created_at") or ""))
    for r in sel:
        batas = (now - timedelta(days=tenang.get(r.get("entity_id") or "", 0))).isoformat()
        r["reminded"] = terakhir.get(r["order_id"], "") >= batas if r["order_id"] in terakhir else False
        r["due_soon"] = (not r["overdue"]) and r["days_late"] >= -span
        # Pesanan tunai yang baru dikirim: tetap di daftar tagih, belum waktunya diingatkan (uangnya sering sudah di kasir).
        r["dalam_jeda"] = await dalam_jeda_tunai(r.get("tunai"), r.get("entity_id"), r["days_late"], jeda)
    return sel
