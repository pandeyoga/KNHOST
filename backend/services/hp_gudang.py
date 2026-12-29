"""HP GUDANG — kartu roll hasil pindai dan jumlah pekerjaan di menu (G3-B).

`tindakan_roll` = SATU sumber "apa yang boleh dilakukan pada roll ini": dipakai kartu hasil pindai di HP (gudang; pemeriksa
mutu memakai kartu yang sama). Tiap tindakan `{key, label, boleh, alasan?, ref?}`:
  · hanya tindakan yang IZINNYA dipegang pembaca yang ikut (izin, bukan nama peran);
  · `boleh=False` + `alasan` = izinnya ada tetapi keadaan rollnya belum memungkinkan, supaya petugas tahu sebabnya;
  · aturan yang sebenarnya tetap di pintu masing-masing (penempatan, tahanan, pindah gudang, BS). Di sini hanya penanda.

`ringkas` = jumlah pekerjaan yang menunggu per menu HP; yang tidak boleh dibuka pembaca tidak ikut. Tanpa nilai uang.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from db import db
from dependencies import has_permission

#: Tugas masuk yang menunggu keputusan orang lain (pemeriksa mutu, manajer) = bukan pekerjaan terima.
TUNGGU_QC = ["qc_pending", "qc_rejected", "escalated"]
TUGAS_SELESAI = ["completed", "cancelled", "dispatched"]
TRANSFER_JALAN = ["waiting_approval", "approved", "picking", "staging", "dispatched", "partially_received", "returning"]
KEDATANGAN_SELESAI = ["closed", "rejected", "cancelled"]
KIRIMAN_JALAN = ["draft", "dispatched", "partially_arrived"]
PERBAIKAN_JALAN = ["draft", "sent"]


def _dokumen_pemesan(roll: Dict[str, Any]) -> str:
    ref = roll.get("reserved_ref") or {}
    nomor = ref.get("number") if isinstance(ref, dict) else ""
    return f"Sudah dipesan untuk {nomor}." if nomor else "Sudah dipesan untuk pesanan lain."


async def _nomor_pemesan(roll: Dict[str, Any], tugas: List[Dict[str, Any]]) -> str:
    ref = roll.get("reserved_ref") or {}
    if isinstance(ref, dict) and ref.get("id") and not ref.get("number"):
        koleksi = {"sales_order": "sales_orders", "wh_transfer": "warehouse_transfers"}.get(ref.get("type") or "sales_order")
        doc = await db[koleksi].find_one({"id": ref["id"]}, {"_id": 0, "number": 1, "code": 1}) if koleksi else None
        nomor = (doc or {}).get("number") or (doc or {}).get("code") or next((t.get("order_number") for t in tugas if t.get("order_number")), "")
        return _dokumen_pemesan({"reserved_ref": {"number": nomor}})
    return _dokumen_pemesan(roll)


async def tindakan_roll(roll: Dict[str, Any], actor: Dict[str, Any], tugas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tindakan pada satu roll, urut dari yang paling mungkin dikerjakan sekarang."""
    from services import placement_rules as pr
    from services.bs_regrade import _tolak as tolak_bs
    from services.repair_order_service import ELIGIBLE_STATUSES
    from services import pemegang_roll
    from services.roll_hold_service import PESAN_MILIK_MD, bisa_ditahan, boleh_lepas_mutu, cara_lama, yang_bisa_dilepas
    from services.roll_service import ORDER_HELD_STATUSES
    from services.roll_correction_service import ATURAN as ATURAN_KOREKSI
    izin = {k: await has_permission(actor, *k) for k in (
        ("wms", "update"), ("wms", "approve"), ("wms", "print"), ("warehouse", "update"), ("transfer", "create"), ("transfer", "update"),
        ("inventory", "view"), ("inventory", "correct_roll"), ("bs", "create"), ("repair_order", "create"), ("qc", "inspect"))}
    st = roll.get("status") or ""
    dipesan = st in ORDER_HELD_STATUSES or float(roll.get("length_reserved") or 0) > 0
    sebab_pesan = await _nomor_pemesan(roll, tugas) if dipesan else ""
    dipegang = (await pemegang_roll.kalimat([roll], abaikan=("tahanan", "qc_datang"))).get(roll["id"], "")   # PP-06 — kalimat yang sama di semua layar
    ditahan = st == "blocked" or cara_lama(roll) or ((roll.get("inspection") or {}).get("hold") or {}).get("held")
    out: List[Dict[str, Any]] = []

    def tambah(key: str, label: str, boleh: bool = True, alasan: str = "", ref: Optional[Dict[str, Any]] = None) -> None:
        out.append({"key": key, "label": label, "boleh": bool(boleh), **({} if boleh else {"alasan": alasan}), **({"ref": ref} if ref else {})})

    if izin[("wms", "update")]:
        for t in tugas:
            ref = {"id": t["id"], "nomor": t.get("order_number") or t.get("po_number") or "", "nama": t.get("customer_name") or t.get("product_name") or ""}
            if t.get("task_subtype") == "sample_cut":
                tambah("potong_sample", "Potong sample", ref=ref)
            elif t.get("flow_type") == "outbound":
                tambah("ambil", f"Ambil untuk {ref['nomor'] or 'pesanan'}", ref=ref)
            elif t.get("flow_type") == "inbound" and t.get("status") not in TUNGGU_QC:
                tambah("terima", f"Terima untuk {ref['nomor'] or 'pembelian'}", ref=ref)
        for r in roll.get("length_reservations") or []:
            if (r.get("ref") or {}).get("type") != "makloon":
                tambah("potong", f"Potong {float(r.get('qty') or 0):g} {roll.get('unit') or ''}".strip(), ref={"id": r["id"], "qty": r.get("qty")})
    if st == "in_transit_transfer":
        tid = (roll.get("transfer_ref") or {}).get("id") or (roll.get("reserved_ref") or {}).get("id") or ""
        trf = await db.warehouse_transfers.find_one({"id": tid}, {"_id": 0, "id": 1, "code": 1, "jenis": 1}) if tid else None
        from services import bawa_transit
        b = await bawa_transit.menuju(roll, actor)
        if b and izin[("wms", "update")]:      # ALUR-KIRIM — barang pesanan yang dibawa ke Transit
            tambah("terima_bawaan", "Terima kembali di gudang asal" if b["status"] == "returning" else "Terima di Transit", ref={"id": b["id"], "nomor": b.get("code") or ""})
        elif trf and trf.get("jenis") != "bawa_transit" and izin[("transfer", "update")]:
            tambah("terima_transfer", f"Terima dari transfer {trf.get('code') or ''}".strip(), ref={"id": trf["id"], "nomor": trf.get("code") or ""})
    if izin[("warehouse", "update")] and st != "in_transit_transfer":
        tambah("rak", "Pindah rak", st in pr.PLACEABLE, "Roll ini tidak sedang berada di rak gudang.")
    if izin[("transfer", "create")] and st != "in_transit_transfer":
        tambah("transfer", "Transfer ke gudang lain", st == "available" and not dipesan, sebab_pesan or "Hanya roll yang tersedia yang bisa ditransfer.")
    if izin[("qc", "inspect")] and st in pr.PLACEABLE:
        tambah("periksa", "Periksa mutu")
    if ditahan:
        if izin[("wms", "approve")]:
            from services.inspection_service import min_reason_len
            tambah("lepas", "Lepas tahanan", bool(yang_bisa_dilepas(roll, await boleh_lepas_mutu(actor))), PESAN_MILIK_MD)
            out[-1]["minimal"] = await min_reason_len()
    elif izin[("wms", "update")] and st != "in_transit_transfer":
        tambah("tahan", "Tahan roll", bisa_ditahan(roll), dipegang or "Roll ini tidak sedang berada di gudang.")
    if izin[("bs", "create")] and st != "in_transit_transfer":
        kode = tolak_bs(roll, "roll")
        if kode != "SUDAH_BS":
            tambah("bs", "Turunkan ke BS", not kode, dipegang or sebab_pesan or "Keadaan roll belum memungkinkan diturunkan ke BS.")
    if izin[("repair_order", "create")]:
        tambah("perbaikan", "Kirim ke perbaikan", st in ELIGIBLE_STATUSES and not dipegang, dipegang or "Roll ini tidak sedang berada di gudang.")
    if izin[("inventory", "correct_roll")]:
        boleh = st in (ATURAN_KOREKSI.get("status_boleh") or [])
        tambah("koreksi", "Ubah data roll", boleh, sebab_pesan or "Data roll hanya bisa diubah saat rollnya ada di gudang.")
    if izin[("wms", "print")]:
        tambah("cetak", "Cetak ulang label")
    if izin[("inventory", "view")]:
        tambah("riwayat", "Riwayat roll")
    return out


async def tempat_roll(roll: Dict[str, Any]) -> Dict[str, str]:
    """Nama gudang dan kode rak untuk dibaca orang ("" bila belum ada)."""
    from services import placement_rules as pr
    wh = await db.warehouses.find_one({"id": roll.get("warehouse_id")}, {"_id": 0}) or {}
    node = pr.resolve_bin(wh, roll.get("bin_id") or "") if roll.get("bin_id") else None
    return {"gudang": wh.get("name") or "", "rak": ((node or {}).get("bin") or {}).get("code") or ""}


async def ringkas(actor: Dict[str, Any], ctx: Any) -> Dict[str, int]:
    """Jumlah pekerjaan yang menunggu, per menu HP gudang."""
    from entity_scope import cakupan_daftar, resolve_list_scope, resolve_work_scope
    from services import location_scope, line_scope
    from services import saringan_gudang as sg
    out: Dict[str, int] = {}

    async def boleh(*izin: str) -> bool:
        return await has_permission(actor, *izin)

    async def hitung(kunci: str, koleksi: str, q: Dict[str, Any]) -> None:
        out[kunci] = await db[koleksi].count_documents(q)

    if await boleh("wms", "view"):
        dasar = line_scope.narrow(await resolve_work_scope("wms_tasks", {}, ctx), actor, "")
        for jenis, lewat in (("inbound", TUGAS_SELESAI + TUNGGU_QC), ("sample_cut", TUGAS_SELESAI)):
            await hitung(jenis, "wms_tasks", {"$and": [dasar, sg.JENIS[jenis], {"status": {"$nin": lewat}}]})
        # ALUR-KIRIM — picking list yang belum selesai; di Transit: bawaan yang ditunggu dan kiriman yang siap dimuat
        from services import bawa_transit, picking_list, siap_dimuat
        from services.lingkup_gudang import gudang_dilihat
        lihat = gudang_dilihat(ctx)
        out["outbound"] = sum(g["jumlah"] for g in await picking_list.daftar(dasar, lihat=lihat))
        out["pengiriman"] = await db.warehouse_transfers.count_documents({"jenis": bawa_transit.BAWA, "status": {"$in": list(bawa_transit.JALAN)}, "entity_id": {"$in": list(ctx.allowed_entity_ids)},
                                                                          **({"dest_warehouse_id": {"$in": lihat}} if lihat is not None else {})})
        if await boleh("logistics", "view"):
            out["pengiriman"] += sum(t["jumlah"] for t in await siap_dimuat.daftar(dasar, await cakupan_daftar("shipments", {}, ctx), surat_lama=await boleh("logistics", "manage")))
            # yang sudah dibuatkan pengiriman tetapi truknya belum jalan: masih harus dimuat dan diberangkatkan
            pj = await db.perjalanan_kirim.find({"status": "disusun", "muatan.surat": {"$exists": True}, "entity_ids": {"$in": list(ctx.allowed_entity_ids)}, **({"warehouse_id": {"$in": lihat}} if lihat is not None else {})}, {"_id": 0, "id": 1}).to_list(None)
            out["pengiriman"] += len(pj)
    if await boleh("goods_receipt", "view"):
        await hitung("kedatangan", "goods_receipts", await resolve_work_scope("goods_receipts", {"status": {"$nin": KEDATANGAN_SELESAI}}, ctx))
    if await boleh("transfer", "view"):
        from routers.transfers import _transfer_scope_clause   # cakupan PT yang sama dengan daftar transfer
        q = location_scope.narrow_view("warehouse_transfers", dict(_transfer_scope_clause(list(ctx.allowed_entity_ids))),
                                       await location_scope.view_for(ctx))
        await hitung("transfer", "warehouse_transfers", {"$and": [q, {"status": {"$in": TRANSFER_JALAN}}, {"jenis": {"$ne": "bawa_transit"}}]})
    if await boleh("inventory", "cycle_count"):
        await hitung("opname", "cycle_count_sessions", await resolve_work_scope(
            "cycle_count_sessions", {"mode": {"$ne": "registration"}, "status": {"$in": ["open", "submitted"]}}, ctx))
    if await boleh("product", "view") and await boleh("warehouse", "update"):
        from services.location_service import _unbinned_query
        await hitung("rak", "inventory_rolls", resolve_list_scope("inventory_rolls", _unbinned_query(None), ctx, None))
    if await boleh("repair_order", "view"):
        await hitung("perbaikan", "repair_orders", await cakupan_daftar("repair_orders", {"status": {"$in": PERBAIKAN_JALAN}}, ctx))
    if await boleh("task", "view"):
        from services.todo_service import STATUS_TERBUKA
        await hitung("tugas", "todo_tasks", {"assignee_id": actor.get("id"), "status": STATUS_TERBUKA})
    return out


async def bekerja_di_transit(ctx: Any) -> bool:
    """Semua gudang tugas akun ini gedung Transit: pekerjaannya Masuk dan Pengiriman, bukan picking list. Tab bawah HP-nya mengikuti."""
    from services.lingkup_gudang import lingkup_gudang
    from services.warehouse_profile_service import GEDUNG_TRANSIT
    ids = await lingkup_gudang(ctx)
    return bool(ids) and await db.warehouses.count_documents({"id": {"$in": list(ids)}, **GEDUNG_TRANSIT}) == len(set(ids))


async def lengkapi_papan_transfer(papan: List[Dict[str, Any]]) -> None:
    """Baris transfer di papan "menunggu keputusan" membawa `rute` (asal ke tujuan) dan `jumlah_roll`, supaya bisa diputuskan
    tanpa membuka dokumennya."""
    baris = {r["id"]: r for b in papan if b.get("key") == "transfer" for r in b.get("rows") or [] if r.get("id")}
    if not baris:
        return
    dok = await db.warehouse_transfers.find({"id": {"$in": list(baris)}}, {"_id": 0, "id": 1, "source_warehouse_id": 1, "dest_warehouse_id": 1,
                                                                           "items.roll_ids": 1, "items.roll_id": 1}).to_list(len(baris))
    ids = {d.get(k) for d in dok for k in ("source_warehouse_id", "dest_warehouse_id")} - {None, ""}
    nama = {w["id"]: w.get("name") or "" async for w in db.warehouses.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "name": 1})}
    for d in dok:
        dari, ke = (nama.get(d.get(k) or "", "") for k in ("source_warehouse_id", "dest_warehouse_id"))
        rute = f"{dari} ke {ke}" if dari and ke else ""
        baris[d["id"]].update({"rute": f"Pindah pemilik di {dari}" if rute and dari == ke else rute,   # antar-PT: barangnya tetap di tempat
                               "jumlah_roll": sum(len(i.get("roll_ids") or ([i["roll_id"]] if i.get("roll_id") else [])) for i in d.get("items") or [])})
