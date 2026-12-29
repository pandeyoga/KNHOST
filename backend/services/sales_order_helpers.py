"""Helper functions extracted from routers/sales_orders.py.

Rationale: keep `routers/sales_orders.py` within the ≤800-line router guardrail
(validate_compliance). These are pure orchestration / reservation / lifecycle
helpers — NO routing, NO @router decorators. Behaviour is byte-for-byte
identical to the originals; only their home moved.
"""
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from db import db
from dependencies import audit
from core_utils import now_iso, safe_doc, strip_cost_fields
from services import alokasi_pesanan as ap   # G1-D — pencadangan roll pesanan lewat satu pintu
from services import product_exclusivity as pexcl
from services.roll_service import (
    allocations_from_reserved_rolls, record_reservation_movements,
)
from services.so_status import (
    stage_fields, derive_stage_substatus, SUBSTATUS_LABELS, allowed_action_hint, read_sub_status,
)
from services import so_approvals


def normalize_sales_team(raw: List[Any], *, max_members: int) -> List[Dict[str, Any]]:
    """F-4c — validasi & normalisasi tim sales (join/group sales). KF-T7 — `max_members` = pengaturan
    `sales.group_sales_max_members` PT pesanan (`customer_service.group_sales_max`).
    Kosong → [] (atribusi insentif default via assigned_sales). Bila diisi:
    Σ split_pct == 100 (toleransi 0.01), tepat 1 PIC, tiap anggota punya sales_id & split_pct > 0."""
    members = []
    for m in raw:
        d = m.model_dump() if hasattr(m, "model_dump") else dict(m)
        sid = (d.get("sales_id") or "").strip()
        if not sid:
            continue
        members.append({
            "sales_id": sid,
            "name": (d.get("name") or "").strip(),
            "role": "pic" if (d.get("role") == "pic") else "co",
            "split_pct": round(float(d.get("split_pct") or 0), 2),
        })
    if not members:
        return []
    from services.customer_service import apply_group_sales_rule
    apply_group_sales_rule(members, max_members)   # K-5 — maks anggota per PT, split rata otomatis bila kosong
    ids = [m["sales_id"] for m in members]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=400, detail="Anggota sales tim tidak boleh duplikat.")
    if any(m["split_pct"] <= 0 for m in members):
        raise HTTPException(status_code=400, detail="Setiap anggota sales tim harus punya split insentif > 0%.")
    pic_count = sum(1 for m in members if m["role"] == "pic")
    if pic_count != 1:
        raise HTTPException(status_code=400, detail="Sales tim harus punya tepat 1 PIC (penanggung jawab).")
    total = round(sum(m["split_pct"] for m in members), 2)
    if abs(total - 100.0) > 0.01:
        raise HTTPException(status_code=400, detail=f"Total split insentif harus 100% (saat ini {total}%).")
    return members


PESAN_TIM_NONAKTIF = ("Sales {nama} pada tim pelanggan ini sudah nonaktif. Tetapkan sales aktif untuk pelanggan ini "
                      "dulu (Meja Admin Sales › Pelanggan tanpa sales aktif), lalu buat pesanan.")
PESAN_ANGGOTA_NONAKTIF = "Anggota tim sales {nama} sudah nonaktif. Pilih sales yang masih aktif."
PESAN_BUKAN_PENERIMA = "{nama} bukan penerima komisi penjualan, jadi tidak bisa menjadi anggota tim sales pesanan."
PESAN_BUKAN_PT = "{nama} tidak ditugaskan di PT pesanan ini, jadi tidak bisa menjadi anggota tim sales pesanan."


async def tim_pesanan(raw: List[Any], customer: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *,
                      dari_checkout: bool = True) -> List[Dict[str, Any]]:
    """G2-B (KB-0, 11-D-01/D-08; keputusan pemilik M31) — tim sales pesanan baru.

    * Isian tim checkout dipakai HANYA bila pelaku memegang izin `order.set_sales_team` ("Atur tim sales pesanan");
      tanpa izin itu tim = tim pelanggan (`resolve_customer_sales_team`), isian diabaikan.
    * Anggota isian wajib akun aktif, penerima komisi (`commission_earner.receive`), dan ditugaskan di PT pesanan → 400
      berkalimat.
    * Checkout (`dari_checkout`) menolak anggota NONAKTIF, juga pada tim warisan pelanggan (pesanan baru tidak lagi
      mewarisi PIC yang sudah keluar). Pesanan buatan sistem (pengganti retur, konversi pesanan khusus) tidak ditolak.
    Batas anggota = pengaturan PT (`sales.group_sales_max_members`)."""
    from dependencies import has_permission, permission_matrix
    from services.customer_service import group_sales_max, resolve_customer_sales_team
    from services.incentive_targets import _assigned
    from services.komisi_kb0 import penerima_dari_matriks
    isian: List[Dict[str, Any]] = []
    # putaran 1 (M6) — izin diperiksa dulu: isian pelaku tanpa izin diabaikan tanpa divalidasi (tidak ada 400 untuk isian
    # yang toh dibuang)
    if raw and await has_permission(actor, "order", "set_sales_team"):
        isian = normalize_sales_team(raw, max_members=await group_sales_max(entity_id))
    team = isian or resolve_customer_sales_team(customer)
    if not team or not (isian or dari_checkout):
        return team
    users = {u["id"]: u async for u in db.users.find(
        {"id": {"$in": [m["sales_id"] for m in team]}},
        {"_id": 0, "id": 1, "name": 1, "role": 1, "status": 1, "allowed_entity_ids": 1, "home_entity_id": 1,
         "entity_id": 1})}
    matrix = await permission_matrix() if isian else {}
    for m in team:
        u = users.get(m["sales_id"]) or {}
        nama = u.get("name") or m.get("name") or m["sales_id"]
        if u.get("status") != "active":
            raise HTTPException(status_code=400, detail=(PESAN_ANGGOTA_NONAKTIF if isian else PESAN_TIM_NONAKTIF)
                                .format(nama=nama))
        if isian and not penerima_dari_matriks(matrix, u.get("role")):
            raise HTTPException(status_code=400, detail=PESAN_BUKAN_PENERIMA.format(nama=nama))
        if isian and not _assigned(u, entity_id):
            raise HTTPException(status_code=400, detail=PESAN_BUKAN_PT.format(nama=nama))
    return team


def norm_backorder(o: Dict[str, Any]) -> Dict[str, Any]:
    """Pastikan field backorder (Sub-fase 1.6) selalu ada di respons SO — jaga
    kontrak FE↔BE konsisten untuk order lama yang dibuat sebelum fitur backorder.
    F4 — fallback: turunkan `stage`+`sub_status` bila belum ada (order legacy)."""
    if not o:
        return o
    o.setdefault("has_backorder", False)
    o.setdefault("backorders", [])
    o.setdefault("has_mixed_lot", False)
    o.setdefault("allocation_policy", {})
    # F4 — stage/sub_status SSOT (derivasi dari status + konteks). Selalu segarkan
    # pada respons agar order legacy/yang belum ter-backfill tetap konsisten.
    if not o.get("stage"):
        o.update(stage_fields(o))
    elif isinstance(o.get("sub_status"), list):
        # Fase 4 · R8 — `menunggu_stok` tersimpan untuk SO tahap lain dibaca "sebagian menunggu stok" (keputusan #2).
        o["sub_status"] = read_sub_status(o)
    return o


ROUNDING_CHOICES = ("exact", "exact_whole", "round_up", "round_down", "exact_cut", "take_all")


async def assert_roll_rounding(it_in: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    """W2-REQ-09 — finalisasi genapkan roll wajib pilihan eksplisit; potong roll hanya berizin."""
    from dependencies import has_permission
    from services.pdf_resolvers import fmt_num   # P1-D — angka pesan bergaya Indonesia (233,37)
    lines = [rl.model_dump() for rl in (it_in.roll_lines or [])]
    rolls = {r["id"]: r for r in await db.inventory_rolls.find(
        {"id": {"$in": [ln["roll_id"] for ln in lines]}},
        {"_id": 0, "id": 1, "length_remaining": 1, "length_reserved": 1}).to_list(len(lines) + 1)}
    final, cut = 0.0, False
    for ln in lines:
        r = rolls.get(ln["roll_id"]) or {}
        free = round(float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0), 2)
        take = round(float(ln.get("take_qty") or 0), 2) or free
        cut = cut or take < free - 0.01
        final += take
    final = round(final, 2)
    choice = (it_in.rounding_choice or "").strip()
    target = it_in.target_quantity
    if choice and choice not in ROUNDING_CHOICES:
        raise HTTPException(status_code=422, detail="Pilihan jumlah roll tidak dikenal. Pilih ulang jumlahnya di layar pesanan.")
    if cut:
        if choice != "exact_cut":
            raise HTTPException(status_code=422, detail=(
                "Barang ini memotong roll. Pilih 'Potong roll (pas)' dulu."))
        if not await has_permission(actor, "order", "exact_cut"):
            from dependencies import denied   # PR-T6 (Z6)
            raise denied([("order", "exact_cut")])
    if target is not None and target > 0:
        delta = round(final - float(target), 2)
        if not choice:
            raise HTTPException(status_code=422, detail=(
                f"Jumlah roll yang dipilih {fmt_num(final)}, yang diminta {fmt_num(target)}. Pilih dulu: genapkan ke atas, ke bawah, atau pas."))
        want = ("exact", "exact_whole", "exact_cut") if abs(delta) <= 0.01 else (
            ("round_up",) if delta > 0 else ("round_down", "take_all"))
        if choice not in want:
            raise HTTPException(status_code=422, detail=(
                f"Cara menggenapkan tidak sesuai dengan roll yang dipilih (jumlah roll {fmt_num(final)}, diminta {fmt_num(target)}). "
                "Pilih ulang jumlahnya."))
    else:
        target, delta = final, 0.0
    qty = round(float(it_in.base_quantity or it_in.quantity or 0), 2)
    if choice and abs(qty - final) > 0.01:
        raise HTTPException(status_code=422, detail=(
            f"Jumlah barang ini harus sama dengan jumlah roll yang dipilih ({fmt_num(final)}), sekarang {fmt_num(qty)}. "
            "Untuk mengubahnya, pilih ulang rollnya."))
    return {"target_qty": round(float(target), 2), "final_qty": final, "delta": delta,
            "choice": choice or "explicit_rolls", "roll_count": len(lines), "cut": cut,
            "confirmed_by": actor.get("name", ""), "confirmed_at": now_iso()}


async def _makloon_locked_pick(roll: Dict[str, Any], take: float, policy: Dict[str, Any],
                               makloon_override: bool, order_id: str) -> None:
    """FIX-9 (B3a SSOT-4) — roll pilihan sales yang panjangnya DIKUNCI cadangan makloon: mode Blokir → 409 menyebut
    MKO/PR pemiliknya; mode approve → minta persetujuan manajer (409 `MAKLOON_RESERVED_APPROVAL`), lalu sesudah
    disetujui kunci di roll itu DIPINJAM sebanyak kekurangannya."""
    from services import makloon_roll_lock as _mlk
    free = round(float(roll.get("length_remaining", 0) or 0) - float(roll.get("length_reserved") or 0), 2)
    need = round(float(take) - free, 2)
    locked = _mlk.roll_locked_qty(roll)
    if need <= 0.01 or locked <= 0:
        return
    tag = roll.get("roll_no") or roll.get("id")
    why = _mlk.hold_text(roll)
    if (policy or {}).get("makloon_reserve_mode") == "approve":
        if makloon_override:
            await _mlk.borrow_for_order(roll["product_id"], roll["owner_entity_id"], min(need, locked), order_id,
                                        actor="Persetujuan manajer (mode approve)", roll_ids=[roll["id"]])
            return
        raise HTTPException(status_code=409, detail={
            "code": "MAKLOON_RESERVED_APPROVAL",
            "message": (f"Roll {tag}: {why}. Panjang bebasnya hanya {free:g}. Lanjutkan memakai stok cadangan makloon "
                        "dengan persetujuan manajer?"),
            "product_id": roll.get("product_id"), "free_qty": free, "makloon_reserved_qty": locked,
            "requested_qty": round(float(take), 2)})
    raise HTTPException(status_code=409, detail={
        "code": "MAKLOON_RESERVED",
        "message": (f"Roll {tag}: {why} — panjang itu tidak bisa dijual. Panjang bebas roll ini {free:g}; pilih roll "
                    "lain atau kurangi jumlah."),
        "product_id": roll.get("product_id"), "free_qty": free, "makloon_reserved_qty": locked,
        "requested_qty": round(float(take), 2)})


async def reserve_roll_mode_item(
    order_id: str, product_id: str, roll_lines: List[Dict[str, Any]], selling_entity_id: str,
    requested_by: str, warehouses: Dict[str, Any], products: Dict[str, Any],
    policy: Dict[str, Any] = None, makloon_override: bool = False, *, ctx: "ap.KonteksPesanan", campur: bool = False,
) -> Dict[str, Any]:
    """SALES REVAMP V2 — reservasi 1 baris SO mode 'roll' (pilihan roll eksplisit).

    - Roll milik ENTITAS PENJUAL → reserve langsung untuk SO (reserved_ref=sales_order).
    - Roll milik ENTITAS LAIN (1.b) → 2026-10: TIDAK lagi auto-transfer. Qty-nya jadi
      backorder + USULAN sumber (`proposals`) — Admin Sales yang memutuskan pemenuhan.
    Returns: {allocations, reserved_qty, pending_qty, intercompany[], transfer_ids[], proposals[]}.
    """
    norm: List[Dict[str, Any]] = []
    from services import return_identity_service as _rid
    _cust = ctx.customer_id   # G1-D — dulu dibaca dari pesanan yang belum tersimpan → selalu kosong saat checkout
    for ln in (roll_lines or []):
        rid = ln.get("roll_id")
        take = round(float(ln.get("take_qty") or 0), 2)
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        if not roll:
            raise HTTPException(status_code=404, detail=f"Roll {rid} tidak ditemukan.")
        if roll.get("product_id") != product_id:
            raise HTTPException(status_code=400, detail=f"Roll {roll.get('roll_no', rid)} bukan milik produk ini.")
        if roll.get("status") != "available":
            from services import pemegang_roll   # PP-06 — kalimat yang sama dengan layar lain
            raise HTTPException(status_code=409, detail=await pemegang_roll.alasan([roll], milik=[order_id, _cust])
                                or f"Roll {roll.get('roll_no', rid)} sudah tidak tersedia. Pilih roll lain.")
        try:
            await _rid.assert_not_origin_customer(roll, _cust, selling_entity_id)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))
        if take <= 0:  # WM-02 — "roll utuh" = panjang BEBAS (sisa − reservasi potong tertunda)
            take = round(float(roll.get("length_remaining", 0) or 0) - float(roll.get("length_reserved") or 0), 2)
        if roll.get("owner_entity_id") == selling_entity_id:
            await _makloon_locked_pick(roll, take, policy, makloon_override, order_id)
        norm.append({"roll_id": rid, "take_qty": take, "owner": roll.get("owner_entity_id")})

    # G1-D — kota tempat ambil + aturan lot toko atas SEMUA roll pilihan sebelum ada yang dicadangkan.
    await ap.periksa_roll(ctx, product_id, [n["roll_id"] for n in norm], campur=campur)
    own_lines = [{"roll_id": n["roll_id"], "take_qty": n["take_qty"]} for n in norm if n["owner"] == selling_entity_id]
    cross_by_owner: Dict[str, List[Dict[str, Any]]] = {}
    for n in norm:
        if n["owner"] != selling_entity_id:
            cross_by_owner.setdefault(n["owner"], []).append({"roll_id": n["roll_id"], "take_qty": n["take_qty"]})

    result: Dict[str, Any] = {"allocations": [], "reserved_qty": 0.0, "pending_qty": 0.0,
                              "intercompany": [], "transfer_ids": [], "makloon_overlap_qty": 0.0,
                              "proposals": []}
    # OWN — reservasi langsung untuk SO
    if own_lines:
        # W2-REQ-07 — roll pilihan sales tidak boleh memakan stok yang dicadangkan untuk makloon.
        from services.roll_service import _available_rolls_for_order, makloon_guard, makloon_block_detail
        own_take = round(sum(float(n["take_qty"]) for n in own_lines), 2)
        free_total = sum(float(r["length_remaining"]) for r in
                         await _available_rolls_for_order(product_id, selling_entity_id, order_id))
        guard = await makloon_guard(product_id, selling_entity_id, free_total, own_take, policy,
                                    override=makloon_override, prompt=True)
        if guard["blocked"]:
            raise HTTPException(status_code=409, detail=makloon_block_detail(product_id, guard, own_take))
        result["makloon_overlap_qty"] = guard["overlap"]
        reserved = await ap.cadangkan_roll(ctx, product_id, own_lines, campur=campur)
        result["allocations"].extend(allocations_from_reserved_rolls(product_id, reserved, warehouses, status="allocated"))
        await record_reservation_movements(product_id, reserved, order_id, warehouses)
        result["reserved_qty"] += round(sum(float(r.get("length_remaining", 0) or 0) for r in reserved), 2)
    # CROSS (1.b) — 2026-10: roll PT lain = USULAN sumber untuk Admin Sales (tanpa transfer otomatis).
    for source_entity, lines in cross_by_owner.items():
        result["proposals"].append({
            "entity_id": source_entity,
            "qty": round(sum(float(n["take_qty"]) for n in lines), 2),
            "roll_ids": [n["roll_id"] for n in lines]})
    return result


TRANSITION_STAMPS = {"approved": (("approved_at", "approved_by"),),
                     "confirmed": (("confirmed_at", "confirmed_by"),),
                     "done": (("delivered_at", "delivered_by"),)}


async def so_transition(
    order_id: str, expected_from: List[str], new_status: str,
    actor_name: str, action: str, extra_data: Dict[str, Any] = {}, *, lepas_kunci: bool = True,
    rincian: Optional[Dict[str, Any]] = None, kunci: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Transisi status SO terkontrol + audit. 409 yang MEMANDU bila status tak sesuai.
    `lepas_kunci=False` (G7-T): kunci saga pemanggil dibiarkan, langkahnya masih ada sesudah status berganti.
    `rincian` (G2-C) = isi tambahan catatan auditnya; pemanggil tidak menulis catatan kedua untuk peristiwa yang sama.
    `kunci` (P2-B) = `atomic_claim.kunci_baru(…)` yang dipasang di tulisan status ini juga: akibatnya diteruskan penyapu bila
    servernya mati. Menggantikan kunci permintaan ini sendiri; pesanan yang dipegang proses lain → 409."""
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Order tidak ditemukan")
    if order["status"] not in expected_from:
        # Bug poin 14 — pesan 409 yang MEMANDU (sebut tahap saat ini + aksi yang boleh),
        # bukan error mentah. FE memakai ini untuk guard tombol per-stage.
        cur_stage, cur_subs = derive_stage_substatus(order)
        sub_label = ", ".join(SUBSTATUS_LABELS.get(s, s) for s in cur_subs) if cur_subs else ""
        hint = allowed_action_hint(order["status"])
        raise HTTPException(status_code=409, detail={
            "code": "INVALID_TRANSITION",
            "message": (
                f"Pesanan ada di tahap '{cur_stage}'"
                + (f" ({sub_label})" if sub_label else "")
                + f" sehingga aksi '{action}' belum bisa dijalankan. {hint}"
            ),
            "current_status": order["status"],
            "current_stage": cur_stage,
            "current_sub_status": cur_subs,
            "attempted_action": action,
            "allowed_from": expected_from,
        })
    update_data = {"status": new_status, "updated_at": now_iso(), **extra_data}
    # Fase 4 · R8 — SO MATI (batal/kedaluwarsa): entri persetujuan yang masih MENUNGGU ditutup & penanda baris
    # pendingan (`has_backorder`) dibersihkan di tulisan CAS yang sama dengan perubahan status. Dulu keduanya basi:
    # entri muncul di antrean ("Reservasi kedaluwarsa — buat pesanan baru") & SO batal berlabel Backorder.
    why = str(extra_data.get("cancel_reason") or extra_data.get("reason") or "").strip()
    dead_patch, closed = so_approvals.dead_order_patch(
        order, new_status, f"Pesanan dibatalkan: {why}" if why else "", actor_name)
    update_data.update(dead_patch)
    # F-07 (uji pra-UAT 2026-10-21) — tahap kunci SELALU berstempel waktu & pelaku (Perjalanan SO menampilkannya);
    # dulu "Disetujui/Dikonfirmasi" tanpa waktu & pelaku. Nilai dari pemanggil tetap menang.
    for _at, _by in TRANSITION_STAMPS.get(new_status, ()):
        update_data.setdefault(_at, now_iso())
        update_data.setdefault(_by, actor_name)
    # F4 — sinkronkan stage + sub_status (turunan dari status final + konteks).
    update_data.update(stage_fields({**order, **update_data}))
    # INV-ATOMIC-01 — CAS: tulisan akhir berprasyarat status yang tadi dibaca, dan sekaligus
    # mencabut `saga_lock` bila endpoint pemanggil mengklaimnya (T-01 Opsi B).
    from services import alokasi_pesanan as ap   # G1-D — batal / tutup sisa: roll tahanan lot ikut dilepas
    # G2-C — entri yang ikut ditutup harus masih menunggu: putusan yang baru masuk tidak ditimpa "dibatalkan".
    syarat = {"id": order_id, "status": {"$in": expected_from}, **so_approvals.masih_seperti(order if closed else {})}
    if kunci:
        from services import atomic_claim, pegangan
        syarat[f"{atomic_claim.LOCK}.token"] = {"$in": [None, pegangan.token("sales_orders", order_id) or None]}
        update_data[atomic_claim.LOCK] = kunci
        lepas_kunci = False
    order = await ap.simpan_pesanan(syarat, {"$set": update_data, **({"$unset": {"saga_lock": ""}} if lepas_kunci else {})})
    if not order and kunci and await db.sales_orders.find_one({"id": order_id, "status": {"$in": expected_from}}, {"_id": 1}):
        await atomic_claim.tolak_kalah("sales_orders", order_id)
    if not order:
        raise HTTPException(status_code=409, detail={
            "code": "INVALID_TRANSITION",
            "message": f"Pesanan berubah status oleh proses lain sebelum aksi '{action}' selesai. Muat ulang layar.",
            "attempted_action": action, "allowed_from": expected_from})
    if closed:
        await so_approvals.close_detail_docs(db, closed, closed[0].get("cancel_reason", ""), actor_name)
    await audit(actor_name, action, "sales_order", order_id, {"status": new_status, **(rincian or {})})
    from services.customer_service import DEAD_STATUSES as _mati
    if new_status in _mati:   # CR-T2 — pesanan mati: jadwal tagihan di-void, saldo piutang tersimpan dihitung ulang
        from services import billing_schedule_service as _bss
        await _bss.kait_aman("pesanan berubah", _bss.on_order_changed, order_id)
    return order


async def compute_frequent_products(customer_id: str, limit: int, actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """EPIC5 — "Sering dibeli customer ini" (reorder).

    Agregasi item dari order historis customer → produk paling sering dipesan
    (frekuensi order + total qty), digabung data produk terkini (harga, stok,
    gambar) agar bisa langsung di-reorder dari POS. Logika dipindah dari
    routers/sales_orders.py agar router tetap ≤800 baris (guardrail).
    """
    if not customer_id:
        return []
    orders = await db.sales_orders.find(
        {"customer_id": customer_id},
        {"_id": 0, "items": 1, "created_at": 1},
    ).to_list(500)
    stats: Dict[str, Dict[str, Any]] = {}
    for o in orders:
        for it in (o.get("items") or []):
            pid = it.get("product_id")
            if not pid:
                continue
            s = stats.setdefault(pid, {"product_id": pid, "order_count": 0, "total_qty": 0.0,
                                       "last_unit": it.get("unit"), "last_ordered": o.get("created_at")})
            s["order_count"] += 1
            s["total_qty"] += float(it.get("base_quantity", it.get("quantity", 0)) or 0)
            if str(o.get("created_at") or "") > str(s["last_ordered"] or ""):
                s["last_ordered"] = o.get("created_at")
                s["last_unit"] = it.get("unit")
    if not stats:
        return []
    ranked = sorted(stats.values(), key=lambda s: (s["order_count"], s["total_qty"]), reverse=True)[:max(1, min(limit, 24))]
    pids = [s["product_id"] for s in ranked]
    prods = {p["id"]: p for p in await db.products.find({"id": {"$in": pids}}, {"_id": 0}).to_list(100)}
    out: List[Dict[str, Any]] = []
    for s in ranked:
        p = prods.get(s["product_id"])
        if not p or p.get("status") == "inactive":
            continue
        # PS-20 — jangan bocorkan produk eksklusif milik sales lain di daftar reorder.
        if not pexcl.can_view(actor, p):
            continue
        out.append({
            **p,
            "reorder_count": s["order_count"],
            "reorder_total_qty": round(s["total_qty"], 2),
            "reorder_last_unit": s["last_unit"],
        })
    from services import versi_warna   # VP-3 — warna yang sama dari pemasok lain cukup satu kartu
    out = await versi_warna.tandai(versi_warna.satu_kartu(out))
    # F-02 (uji pra-UAT 2026-10-21) — stok kartu "Sering dibeli" = helper yang SAMA dengan katalog Kasir
    # (stok global: tersedia, roll, dipesan, incoming). Dulu dokumen produk mentah tanpa `roll_count`
    # → kartu checkout menulis "0 roll tersedia" padahal stoknya ada.
    from services import sales_stock_service
    from services.warna_varian import pasang_warna   # G5-B (S16)
    await sales_stock_service.apply_global(out)
    await pasang_warna(out)
    return strip_cost_fields([safe_doc(x) for x in out], (actor or {}).get("role"))
