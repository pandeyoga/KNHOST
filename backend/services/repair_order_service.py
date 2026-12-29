"""UAT 24 Okt (P7) — dokumen Perbaikan (`repair_orders`, nomor RPR-…): roll jadi yang cacat / warnanya meleset
diperbaiki, dicelup ulang, atau di-finishing ulang — di dalam (internal) atau di mitra makloon — lalu kembali ke stok.

Alur: Draf → Dikirim (roll keluar dari ATP: status `wip` ber-`bucket_ref` perbaikan, fisik dicatat di mitra bila
eksternal) → Diterima (qty hasil per roll, susut, grade baru, dye lot baru) → Selesai. Batal: dari Draf, atau dari
Dikirim (roll kembali ke status semula).

Keputusan pemilik (usulan bawaan §4):
* P7-K1 — biaya perbaikan **dikapitalisasi** ke nilai persediaan roll hasil (HPP per satuan naik; susut ikut terserap).
  Jurnal: Dr Persediaan / Cr Belum Ditagih atau Hutang (mitra; tagihannya lahir bersamaan, `repair_tagihan_service`);
  perbaikan internal: Cr Overhead produksi diserap.
* P7-K2 — celup ulang **boleh berganti SKU** (warna lain): roll ANAK lahir ber-SKU baru, roll induk ditutup.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from db import db
from services import hak_roll
from core_utils import new_id, next_doc_number, now_iso, rupiah
from pagination import search_pattern

KINDS = {"perbaikan": "Perbaikan cacat", "celup_ulang": "Celup ulang (re-dye)", "finishing_ulang": "Finishing ulang"}
COST_BASIS = {"per_unit": "per satuan", "per_roll": "per roll", "lumpsum": "borongan"}
STATUS_LABEL = {"draft": "Draf", "sent": "Dikirim", "done": "Selesai", "cancelled": "Dibatalkan",
                "returning": "Batal — menunggu barang kembali"}   # FIX-3b (FLW-OUT-11, K-B2b-03)
ELIGIBLE_STATUSES = ("available", "quarantine", "damaged", "blocked", "hold")
REPAIR_STATUS = "wip"     # bucket WIP: tidak tersedia dijual (ATP), tetap dimiliki & dihitung persediaan
EPS = 0.005
#: G5-B — kain yang ternyata cacat boleh diperbaiki walau sudah dijanjikan: ditahan dulu, jadi janjinya pindah dan salesnya tahu.
SARAN_CACAT = "Pilih roll lain. Bila kainnya memang cacat, tahan dulu rollnya, lalu kirim dari yang ditahan."


class RepairError(ValueError):
    pass


def _label(ro: Dict[str, Any]) -> str:
    return f"Perbaikan {ro.get('number') or ro.get('id')}"


async def _tertulis_di_draf() -> Dict[str, str]:
    draf: Dict[str, str] = {}
    async for ro in db.repair_orders.find({"status": "draft"}, {"_id": 0, "number": 1, "lines.roll_id": 1}).sort("created_at", 1):
        draf.update({ln["roll_id"]: ro.get("number") or "" for ln in ro.get("lines") or [] if ln.get("roll_id")})
    return draf


async def di_draf(roll_ids: Iterable[str]) -> Dict[str, str]:
    """P1-B (S-10) — {roll: nomor perbaikan} untuk roll yang sudah ditulis di draf perbaikan. Rollnya baru keluar dari stok jual saat
    Dikirim, jadi sampai saat itu orang yang memilih roll harus tahu, dan tidak ada yang menyarankannya sendiri."""
    cari = {x for x in roll_ids if x}
    return {r: n for r, n in (await _tertulis_di_draf()).items() if r in cari} if cari else {}


async def draf_barang(product_ids: Optional[Iterable[str]]) -> Dict[str, str]:
    """P2-B — {roll: nomor perbaikan} untuk semua roll barang-barang ini (None = semua barang) yang tertulis di draf perbaikan."""
    draf = await _tertulis_di_draf()
    if not draf or product_ids is None:
        return draf
    milik = await db.inventory_rolls.distinct("id", {"id": {"$in": list(draf)}, "product_id": {"$in": [p for p in product_ids if p]}})
    return {r: draf[r] for r in milik}


def kalimat_draf(qty: float, nomor: Iterable[str], satuan: str = "") -> str:
    """Kenapa kain yang terlihat ada tidak ikut dihitung; "" bila tidak ada yang di draf."""
    n = sorted({x for x in nomor if x})
    if qty <= 0 or not n:
        return ""
    return (f"{qty:g} {satuan}".strip() + f" lagi tertulis di draf perbaikan {', '.join(n[:3])}{' dan lainnya' if len(n) > 3 else ''}; "
            "batalkan drafnya bila kainnya jadi dijual.")


async def tandai_draf(rows: List[Dict[str, Any]], kunci: str = "id", terlihat: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Isi `di_perbaikan` = {number} atau None di baris pemilih roll (`kunci` = kolom id rollnya). `terlihat` = PT yang boleh dibaca;
    roll PT lain tetap bertanda, tanpa nomor dokumennya."""
    draf = await di_draf(r.get(kunci) for r in rows)
    for r in rows:
        boleh = terlihat is None or r.get("owner_entity_id") in terlihat
        r["di_perbaikan"] = {"number": draf[r[kunci]] if boleh else ""} if r.get(kunci) in draf else None
    return rows


async def candidate_rolls(entity_id: str, q: str = "", limit: int = 50, *,
                          cakupan: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Roll yang boleh dikirim ke perbaikan: milik PT ini, di gudang (tersedia / karantina / rusak / ditahan), tanpa
    pesanan yang mencadangkannya, dan belum ada di dokumen perbaikan lain yang masih berjalan."""
    query: Dict[str, Any] = {**(cakupan or {"owner_entity_id": entity_id}), "status": {"$in": list(ELIGIBLE_STATUSES)},
                             "length_remaining": {"$gt": EPS}, "reserved_ref": {"$in": [None, ""]},
                             "length_reserved": {"$in": [None, 0, 0.0]}, "repair_open": {"$in": [None, ""]}}
    if q.strip():
        rx = {"$regex": search_pattern(q), "$options": "i"}
        from services.cari_dokumen import id_barang
        from services.field_visibility import pelaku_boleh_lihat
        query["$or"] = [{"roll_no": rx}, *([{"lot": rx}] if await pelaku_boleh_lihat("lot") else []),
                        {"product_id": {"$in": await id_barang(q)}}]
    from services import pemegang_roll   # PP-06 — yang dipegang pihak lain tidak ditawarkan; syaratnya sama dengan saat dibuat (`_rolls_for_lines`)
    semua = await db.inventory_rolls.find(query, {"_id": 0}).sort("roll_no", 1).to_list(limit * 3)
    dipegang = await pemegang_roll.kalimat(semua, abaikan=("tahanan", "qc_datang"))
    kolom = ("id", "roll_no", "product_id", "lot", "grade", "length_remaining", "unit", "status", "warehouse_id", "owner_entity_id")
    rows = [{k: r[k] for k in kolom if k in r} for r in semua if r["id"] not in dipegang][:limit]
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": list({r["product_id"] for r in rows})}},
                                                         {"_id": 0, "id": 1, "sku": 1, "name": 1})}
    for r in rows:
        p = prods.get(r["product_id"]) or {}
        r.update({"sku": p.get("sku", ""), "product_name": p.get("name", "")})
    await hak_roll.tandai(r for r in rows if r["status"] == "available")
    return rows


async def _rolls_for_lines(entity_id: str, roll_ids: List[str]) -> List[Dict[str, Any]]:
    ids = list(dict.fromkeys([r for r in roll_ids if r]))
    if not ids:
        raise RepairError("Pilih minimal satu roll.")
    rows = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0})}
    out = []
    for rid in ids:
        r = rows.get(rid)
        if not r:
            raise RepairError(f"Roll {rid} tidak ditemukan.")
        tag = r.get("roll_no") or rid
        if r.get("owner_entity_id") != entity_id:
            raise RepairError(f"Roll {tag} milik badan usaha lain.")
        if r.get("status") not in ELIGIBLE_STATUSES:
            from services import pemegang_roll
            raise RepairError(await pemegang_roll.alasan([r]) or f"Roll {tag} berstatus {r.get('status')} — hanya roll di gudang (tersedia/karantina/"
                              "rusak/ditahan) yang bisa dikirim ke perbaikan.")
        out.append(r)
    from services import pemegang_roll   # PP-06 — kain cacat boleh diperbaiki walau ditahan atau menunggu QC kedatangan; selain itu tidak
    if sebab := await pemegang_roll.alasan(out, abaikan=("tahanan", "qc_datang")):
        raise RepairError(sebab)
    await hak_roll.tolak({r["id"]: 0 for r in out if r["status"] == "available"}, saran=SARAN_CACAT)
    return out


def _menunggu_qc(roll: Dict[str, Any]) -> bool:
    """Roll yang belum diputus QC (barang datang atau retur): sesudah diperbaiki kembali ke antrean keputusannya, bukan ke stok jual."""
    from services import pemegang_roll
    return any(c["jenis"] in ("qc_datang", "retur") for c in pemegang_roll.catatan({**roll, "status": "quarantine"}))


def _cost_total(cost: Dict[str, Any], lines: List[Dict[str, Any]], qty_key: str = "qty_sent") -> float:
    basis, rate = cost.get("basis") or "lumpsum", float(cost.get("rate") or 0)
    if basis == "per_unit":
        main = rate * sum(float(ln.get(qty_key) or 0) for ln in lines)
    elif basis == "per_roll":
        main = rate * len(lines)
    else:
        main = rate
    other = sum(float(o.get("amount") or 0) for o in cost.get("other_costs") or [])
    return round(main + other, 2)


def _norm_cost(raw: Dict[str, Any]) -> Dict[str, Any]:
    basis = (raw or {}).get("basis") or "lumpsum"
    if basis not in COST_BASIS:
        raise RepairError("Dasar biaya harus per_unit / per_roll / lumpsum.")
    rate = float((raw or {}).get("rate") or 0)
    if rate < 0:
        raise RepairError("Tarif tidak boleh negatif.")
    other = [{"label": (o.get("label") or "Biaya lain").strip(), "amount": round(float(o.get("amount") or 0), 2)}
             for o in (raw or {}).get("other_costs") or [] if float(o.get("amount") or 0) > 0]
    return {"basis": basis, "rate": rate, "other_costs": other, "contract_id": (raw or {}).get("contract_id") or ""}


async def create(data: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    kind = data.get("kind") or "perbaikan"
    if kind not in KINDS:
        raise RepairError("Jenis perbaikan tidak dikenal.")
    ptype = data.get("partner_type") or "internal"
    if ptype not in ("internal", "makloon"):
        raise RepairError("Pelaksana harus internal atau mitra makloon.")
    partner = {"partner_type": ptype, "partner_id": "", "partner_name": "Internal (gudang/produksi sendiri)"}
    if ptype == "makloon":
        pid = (data.get("partner_id") or "").strip()
        m = await db.makloons.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1}) if pid else None
        if not m:
            m = await db.suppliers.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1}) if pid else None
        if not m:
            raise RepairError("Pilih mitra makloon pelaksana perbaikan.")
        partner.update({"partner_id": m["id"], "partner_name": m.get("name", "")})
    target = {"product_id": "", "product_sku": "", "color_name": (data.get("target_color") or "").strip(),
              "dye_lot": (data.get("target_dye_lot") or "").strip()}
    if kind == "celup_ulang":
        if not (target["color_name"] or data.get("target_product_id")):
            raise RepairError("Celup ulang wajib menyebut warna tujuan (atau SKU tujuan).")
        if data.get("target_product_id"):
            tp = await db.products.find_one({"id": data["target_product_id"]}, {"_id": 0, "id": 1, "sku": 1, "status": 1})
            if not tp or tp.get("status") == "inactive":
                raise RepairError("SKU tujuan celup ulang tidak ditemukan / nonaktif.")
            target.update({"product_id": tp["id"], "product_sku": tp.get("sku", "")})
    rolls = await _rolls_for_lines(entity_id, data.get("roll_ids") or [])
    if target["product_id"] and (menunggu := [r for r in rolls if _menunggu_qc(r) and r["product_id"] != target["product_id"]]):
        raise RepairError(f"Roll {menunggu[0].get('roll_no')} masih menunggu keputusan QC barang datang. Putuskan di SPK Inspeksi dulu, baru dicelup "
                          "menjadi barang lain.")
    lines = [{"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "product_id": r["product_id"],
              "qty_sent": round(float(r.get("length_remaining") or 0), 2), "unit": r.get("unit") or "",
              "grade_before": r.get("grade", ""), "lot_before": r.get("lot", ""), "prev_status": r.get("status"),
              "warehouse_id": r.get("warehouse_id", ""), "unit_cost_before": float(r.get("unit_cost") or r.get("base_unit_cost") or 0)}
             for r in rolls]
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": list({ln["product_id"] for ln in lines})}},
                                                         {"_id": 0, "id": 1, "sku": 1, "name": 1})}
    for ln in lines:
        ln.update({"sku": (prods.get(ln["product_id"]) or {}).get("sku", ""),
                   "product_name": (prods.get(ln["product_id"]) or {}).get("name", "")})
    cost = _norm_cost(data.get("cost") or {})
    ro = {"id": new_id("rpr"), "number": await next_doc_number("repair_orders", "number", "RPR-", entity_id=entity_id),
          "entity_id": entity_id, "kind": kind, "kind_label": KINDS[kind], **partner, "target": target,
          "lines": lines, "cost": cost, "cost_estimate": _cost_total(cost, lines), "status": "draft",
          "status_label": STATUS_LABEL["draft"], "notes": (data.get("notes") or "").strip(),
          "source_type": (data.get("source_type") or "").strip(), "source_id": (data.get("source_id") or "").strip(),
          "created_by": actor.get("name", ""), "created_by_id": actor.get("id", ""), "created_at": now_iso(),
          "updated_at": now_iso(),
          "timeline": [{"at": now_iso(), "by": actor.get("name", ""), "status": "draft",
                        "note": f"Dibuat · {len(lines)} roll · {KINDS[kind]}"}]}
    await db.repair_orders.insert_one(dict(ro))
    if ro["source_type"] and ro["source_id"]:
        from services import doc_refs_service as refs
        await refs.safe_link(("repair_order", ro["id"]), (ro["source_type"], ro["source_id"]), "parent",
                             note="Roll dikirim ke perbaikan")
    ro.pop("_id", None)
    return ro


async def get(ro_id: str) -> Dict[str, Any]:
    ro = await db.repair_orders.find_one({"id": ro_id}, {"_id": 0})
    if not ro:
        raise LookupError("Dokumen perbaikan tidak ditemukan.")
    return ro


async def _push(ro: Dict[str, Any], status: str, actor: Dict[str, Any], note: str, sets: Dict[str, Any],
                expect: str, token: str = "") -> Dict[str, Any]:
    """Pindah status (CAS `expect`). `token` = kunci milik pemanggil (terima hasil), ikut dicabut; tanpa token dokumen
    yang sedang diterima tidak bisa dipindah (mis. dibatalkan) oleh aksi lain."""
    kunci = {"saga_lock.token": token} if token else {"saga_lock": {"$exists": False}}
    res = await db.repair_orders.update_one(
        {"id": ro["id"], "status": expect, **kunci},
        {"$set": {**sets, "status": status, "status_label": STATUS_LABEL[status], "updated_at": now_iso()},
         **({"$unset": {"saga_lock": ""}} if token else {}),
         "$push": {"timeline": {"at": now_iso(), "by": actor.get("name", ""), "status": status, "note": note}}})
    if res.matched_count == 0:
        raise RepairError("Dokumen perbaikan baru saja diubah pengguna lain — muat ulang.")
    return await get(ro["id"])


async def _lot_hasil(roll: Dict[str, Any], product_id: str, teks: str, ro: Dict[str, Any],
                     actor: Dict[str, Any]) -> Tuple[str, str]:
    """G1-I (X1-11) — lot roll hasil perbaikan → `(kode lot, id lot)`. Yang diisi penerima = teks dye lot; dulu teks itu
    langsung menjadi kode lot roll tanpa master lot (laporan per lot selisih, silsilah putus). Teks = lot/dye lot roll
    sendiri di produk yang sama → lot tidak berubah; selain itu lot anak dari lot lama."""
    if product_id == roll["product_id"] and teks in ("", roll.get("lot") or "", roll.get("dye_lot") or ""):
        return roll.get("lot") or "", roll.get("lot_id") or ""
    from services import lot_service
    dye = (roll.get("dye_lot") or "") if teks == (roll.get("lot") or "") else teks
    baru = await lot_service.resolve_or_create(
        product_id=product_id, owner_entity_id=roll.get("owner_entity_id") or "",
        warehouse_id=roll.get("warehouse_id") or "", lot_code=teks, source="rework",
        source_ref={"type": "repair_order", "id": ro["id"], "number": ro.get("number", "")}, dye_lot=dye,
        supplier_lot=roll.get("supplier_lot") or "", actor=actor.get("name") or "System",
        parent_lot_ids=[roll["lot_id"]] if roll.get("lot_id") else None)
    return baru["lot_number"], baru["id"]


async def _movement(r: Dict[str, Any], mtype: str, qty: float, ro: Dict[str, Any], note: str = "",
                    lot_lama: Optional[Dict[str, Any]] = None, sekali: bool = False) -> None:
    """`lot_lama` (roll sebelum ganti lot) → baris membawa pindah lot yang dibelah laporan tingkat lot (`tahap_lot`).
    `sekali` (G7-T3) = proses yang diteruskan: baris yang sudah tertulis tidak diulang."""
    if sekali and await db.inventory_movements.find_one({"roll_id": r["id"], "source_document": ro["id"], "movement_type": mtype}, {"_id": 1}):
        return
    pindah = {"lot_move_qty": round(qty, 4),
              "from_lot_code": lot_lama.get("lot") or "", "to_lot_code": r.get("lot") or "",
              "from_lot_id": lot_lama.get("lot_id") or "", "to_lot_id": r.get("lot_id") or ""} \
        if lot_lama and (lot_lama.get("lot") or "") != (r.get("lot") or "") else {}
    await db.inventory_movements.insert_one({
        "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": r.get("warehouse_id", ""),
        "owner_entity_id": r.get("owner_entity_id", ""), "movement_type": mtype, "quantity": round(qty, 2),
        "unit": r.get("unit", "meter"), "lot": r.get("lot", ""), "roll_id": r["id"], "qty_rolls": 1,
        "lot_id": r.get("lot_id") or "", "source_document": ro["id"], "source_number": ro.get("number", ""),
        "note": note, "timestamp": now_iso(), **pindah})


async def send(ro_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Roll keluar dari ATP (status `wip`, `bucket_ref` = perbaikan) — tetap persediaan milik PT (tanpa jurnal)."""
    from services.roll_service import rebuild_balance
    ro = await get(ro_id)
    if ro["status"] != "draft":
        raise RepairError("Hanya perbaikan berstatus Draf yang bisa dikirim.")
    ref = {"type": "repair", "id": ro["id"], "number": ro["number"], "partner": ro.get("partner_name", "")}
    moved, segs = [], set()
    from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
    # G5-B — rollnya bisa tiba untuk pesanan sesudah drafnya dibuat.
    janji = await hak_roll.tolak({ln["roll_id"]: 0 for ln in ro["lines"] if ln["prev_status"] == "available"}, saran=SARAN_CACAT)

    async def kembalikan() -> None:   # yang sudah terpindah — semua atau tidak sama sekali; saldonya dibangun ulang (`_pulang`)
        for done in moved:
            await _pulang(done, "repair_send_rollback", reason=f"{_label(ro)} batal kirim — roll lain berubah", ref=ref,
                          extra_filter={"repair_open": ro["id"]}, extra_set={"bucket_ref": None, "repair_open": ""})

    for ln in ro["lines"]:
        ok = await _rs.transition(ln["roll_id"], REPAIR_STATUS, from_=ln["prev_status"], actor=actor.get("name", ""),
                                  action="repair_send", reason=f"{_label(ro)} dikirim ke {ro.get('partner_name', '')}",
                                  ref=ref, extra_filter={"reserved_ref": {"$in": [None, ""]},
                                                         "length_reserved": {"$not": {"$gt": 0}},
                                                         "repair_open": {"$in": [None, ""]}, "active_movement": None,
                                                         "bs_hapus_id": {"$in": [None, ""]}},
                                  extra_set={"bucket_ref": ref, "repair_open": ro["id"]}, rebuild=False)
        if not ok:
            await kembalikan()
            from services import pemegang_roll
            kini = await db.inventory_rolls.find_one({"id": ln["roll_id"]}, {"_id": 0}) or {"id": ln["roll_id"], "roll_no": ln.get("roll_no")}
            sebab = await pemegang_roll.inti(kini, abaikan=("qc_datang",)) or "berubah sejak dokumen ini dibuat"
            raise RepairError(f"Roll {ln.get('roll_no') or ln['roll_id']} {sebab}. Batalkan perbaikan ini, lalu buat lagi menurut keadaan rollnya sekarang.")
        moved.append(ln)
    kirim = [r async for r in db.inventory_rolls.find({"id": {"$in": [x for x in janji]}}, {"_id": 0})] if janji else []
    for pid, pt in dict.fromkeys((r["product_id"], r["owner_entity_id"]) for r in kirim):
        if not await hak_roll.masih_boleh(pid, pt, {r["id"]: float(r["length_remaining"]) for r in kirim if r["product_id"] == pid}):
            await kembalikan()
            raise RepairError(f"Rollnya baru saja menjadi bagian pesanan yang menunggu. {SARAN_CACAT}")
    for ln in moved:
        r = await db.inventory_rolls.find_one({"id": ln["roll_id"]}, {"_id": 0})
        await _movement(r, "repair_send", ln["qty_sent"], ro, f"Kirim ke {ro.get('partner_name', '')}")
        segs.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segs:
        await rebuild_balance(p, w, o)
    return await _push(ro, "sent", actor, f"Dikirim ke {ro.get('partner_name', '')} · {len(moved)} roll keluar dari stok jual",
                       {"sent_at": now_iso(), "sent_by": actor.get("name", "")}, "draft")


async def cancel(ro_id: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    from input_rules import reason_problem   # FIX-3b — K-14 dihitung HURUF
    ro = await get(ro_id)
    if ro["status"] not in ("draft", "sent"):
        raise RepairError("Perbaikan yang sudah selesai/batal tidak bisa dibatalkan.")
    if reason_problem(reason, label="Alasan batal"):
        raise RepairError(reason_problem(reason, label="Alasan batal"))
    if ro["status"] == "sent":
        # FIX-3b (FLW-OUT-11, keputusan K-B2b-03) — barang masih di bengkel/vendor: roll TIDAK langsung tersedia di
        # gudang asal. Dokumen → `returning`; roll tetap `wip` (perbaikan) sampai diterima kembali ("Terima kembali"),
        # baru status asal. Dulu roll yang masih di bengkel langsung `available` dan bisa dialokasikan.
        return await _push(ro, "returning", actor, f"Dibatalkan saat barang di luar: {reason.strip()} — menunggu barang kembali",
                           {"cancel_reason": reason.strip(), "cancel_requested_by": actor.get("name", ""),
                            "cancel_requested_at": now_iso()}, "sent")
    hasil = await _push(ro, "cancelled", actor, f"Dibatalkan: {reason.strip()}", {"cancel_reason": reason.strip()}, ro["status"])
    from services.backorder_service import auto_fulfill_backorders   # P1-B (S-10) — rollnya boleh dibagi lagi: pesanan yang menunggu diisi
    for pid in dict.fromkeys(ln["product_id"] for ln in ro["lines"]):
        await auto_fulfill_backorders(pid, ro["entity_id"])
    return hasil


async def _pulang(ln: Dict[str, Any], action: str, **isi: Any) -> int:
    """Roll kembali ke status sebelum dikirim. Tahanan yang dipasang atau dilepas selagi di luar ikut dihitung."""
    from services import roll_hold_service as rh, roll_state as _rs   # FIX-10 (SSOT-1)
    kini = await db.inventory_rolls.find_one({"id": ln["roll_id"]}, rh.KOLOM_BACA) or {}
    n = await _rs.transition(ln["roll_id"], rh.status_kembali(kini, ln["prev_status"]), from_=REPAIR_STATUS, action=action, **isi)
    if n:
        await rh.selaraskan(ln["roll_id"])
    return n


async def receive_back(ro_id: str, actor: Dict[str, Any], roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """FIX-3b (FLW-OUT-11) — perbaikan yang dibatalkan saat barang di luar: roll DITERIMA KEMBALI (fisik tiba) →
    status asal (tanpa perubahan grade/panjang, tanpa jurnal). Semua roll kembali → dokumen `cancelled`."""
    from services.roll_service import rebuild_balance
    ro = await get(ro_id)
    if ro["status"] != "returning":
        raise RepairError("Terima kembali hanya untuk perbaikan yang dibatalkan saat barang di luar.")
    want = set(roll_ids or [ln["roll_id"] for ln in ro["lines"]])
    segs, back = set(), []
    for ln in ro["lines"]:
        if ln["roll_id"] not in want:
            continue
        if await _pulang(ln, "repair_receive_back", actor=actor.get("name", ""), reason=f"{_label(ro)} dibatalkan — roll diterima kembali",
                                ref={"type": "repair", "id": ro["id"], "no": ro.get("number", "")},
                                extra_filter={"repair_open": ro["id"]},
                                extra_set={"bucket_ref": None, "repair_open": "",
                                           "returned_from_repair": {"ref_id": ro["id"], "at": now_iso(),
                                                                    "by": actor.get("name", "")}},
                                rebuild=False):   # saldo segmen di bawah
            r = await db.inventory_rolls.find_one({"id": ln["roll_id"]}, {"_id": 0})
            await _movement(r, "repair_cancel", ln["qty_sent"], ro, "Perbaikan dibatalkan — roll diterima kembali")
            segs.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
            back.append(ln["roll_id"])
    for p, w, o in segs:
        await rebuild_balance(p, w, o)
    await hak_roll.sesudah_fakta({"product_id": p, "owner_entity_id": o} for p, _, o in segs)
    left = await db.inventory_rolls.count_documents({"repair_open": ro["id"]})
    if left:
        await db.repair_orders.update_one({"id": ro["id"]}, {"$push": {"timeline": {
            "at": now_iso(), "by": actor.get("name", ""), "status": "returning",
            "note": f"{len(back)} roll diterima kembali · {left} masih di luar"}}})
        return await get(ro["id"])
    out = await _push(ro, "cancelled", actor, f"Semua roll diterima kembali ({len(back)})",
                      {"returned_at": now_iso()}, "returning")
    try:   # B2b RFID-11 — sesi dokumen gate perbaikan ikut dinilai/ditutup (best-effort)
        from services import gate_txn_service as _gt
        await _gt.safe_close("repair_order", ro["id"], ("out", "in"), "repair_cancelled")
    except Exception:  # noqa: BLE001
        pass
    return out


async def receive(ro_id: str, data: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Terima hasil: qty hasil per roll (susut), grade & dye lot baru; biaya (aktual atau perkiraan) DIKAPITALISASI ke
    roll hasil sebanding qty hasil. Celup ulang ke SKU lain → roll ANAK ber-SKU baru, roll induk ditutup."""
    ro = await get(ro_id)
    if ro["status"] != "sent":
        raise RepairError("Hanya perbaikan berstatus Dikirim yang bisa diterima.")
    got = {x.get("roll_id"): x for x in data.get("lines") or []}
    if set(got) != {ln["roll_id"] for ln in ro["lines"]}:
        raise RepairError("Isi hasil untuk SEMUA roll di dokumen ini.")
    results = []
    for ln in ro["lines"]:
        x = got[ln["roll_id"]]
        q_out = round(float(x.get("qty_out") or 0), 2)
        if q_out < 0 or q_out > ln["qty_sent"] + EPS:
            raise RepairError(f"Qty hasil roll {ln.get('roll_no')} harus 0–{ln['qty_sent']}.")
        results.append({**ln, "qty_out": q_out, "shrink": round(ln["qty_sent"] - q_out, 2),
                        "grade_after": (x.get("grade") or ln.get("grade_before") or "").strip(),
                        "lot_after": (x.get("dye_lot") or ro.get("target", {}).get("dye_lot") or ln.get("lot_before") or "").strip()})
    cost = _norm_cost({**ro.get("cost", {}), **(data.get("cost") or {})}) if data.get("cost") else ro.get("cost", {})
    total_cost = round(float(data["actual_cost"]), 2) if data.get("actual_cost") not in (None, "") else _cost_total(cost, results)
    if total_cost < 0:
        raise RepairError("Biaya aktual tidak boleh negatif.")
    from services import atomic_claim as _saga, gl_service as gl, niat as _niat
    from services import repair_tagihan_service as _tagih
    biaya: List[Dict[str, Any]] = []
    tagihan = await _tagih.rencana(ro, total_cost)   # P1-A (RP1) — ongkos mitra selalu bertagihan
    if total_cost > EPS:   # P7-K1 — kapitalisasi biaya: Dr Persediaan / Cr Belum Ditagih atau Hutang (mitra) | Overhead diserap (internal)
        await gl.seed_default_coa()
        biaya = gl._balanced_pair(gl.ACC_PERSEDIAAN, _tagih.akun_lawan(tagihan), total_cost,  # noqa: SLF001
                                  f"Kapitalisasi biaya {_label(ro)}")
        try:   # diperiksa sebelum roll berubah (akun, periode tertutup)
            await gl.preflight_entry(lines=biaya, entity_id=ro["entity_id"], source_type="repair_order")
        except ValueError as exc:
            raise RepairError(str(exc)) from exc
    # G1-I (INV-ATOMIC-01) — dokumen diklaim SESUDAH validasi, sebelum mutasi/roll/jurnal: dua penerimaan bersamaan
    # tidak boleh mencatat susut dua kali. Gagal sebelum ada roll yang berubah → kunci dilepas; sesudahnya → tampil di
    # Kunci Saga.
    kunci = await _saga.claim("repair_orders", ro["id"], "repair_receive", precondition={"status": "sent"},
                              actor=actor.get("name", ""), niat={"pelaku": actor.get("name", "")})
    token, milik = kunci["saga_lock"]["token"], {"repair_open": ro["id"]}
    n_awal = await db.inventory_rolls.count_documents(milik)
    try:
        hasil = await _nilai_hasil(ro, results, total_cost)
        n = {"hasil": hasil, "biaya": cost, "total": total_cost, "jurnal": [*biaya, *await _baris_hilang(ro, hasil, total_cost)], "tagihan": tagihan,
             "tanggal": now_iso(), "pelaku": {"name": "", **_niat.pelaku(actor)}}
        await _saga.rencanakan("repair_orders", kunci, n)   # G7-T3 — sebelum roll pertama berubah
        return await _terapkan_hasil(kunci, n)
    except Exception as exc:
        if await db.inventory_rolls.count_documents(milik) == n_awal:
            await _saga.release("repair_orders", ro["id"], token)
        else:
            await _saga.mark_failed("repair_orders", ro["id"], str(exc))
        raise


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `repair_receive`."""
    from services import niat
    return await niat.teruskan_rencana("repair_orders", doc, "repair_receive", _terapkan_hasil)


async def _nilai_hasil(ro: Dict[str, Any], results: List[Dict[str, Any]], total_cost: float) -> List[Dict[str, Any]]:
    """Biaya, harga pokok, dan riwayat tiap roll dihitung sekali sebelum rollnya berubah; `id_hasil` = roll celup ulangnya."""
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [r["roll_id"] for r in results]}, "repair_open": ro["id"]}, {"_id": 0})}
    sum_out, out = sum(r["qty_out"] for r in results), []
    for r in results:
        roll = rolls.get(r["roll_id"])
        if not roll:
            raise RepairError(f"Roll {r.get('roll_no')} tidak lagi tercatat di perbaikan ini.")
        if roll.get("status") != REPAIR_STATUS:     # PP-06 — data lama: dikeluarkan dari perbaikan lewat Stok terinci, lalu mungkin sudah dipesan
            from services import pemegang_roll
            sebab = await pemegang_roll.alasan([roll], abaikan=("perbaikan",))
            if sebab:
                raise RepairError(sebab)
        old_val = float(roll.get("length_remaining") or 0) * float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
        alloc = round(total_cost * r["qty_out"] / sum_out, 2) if sum_out > EPS else 0.0
        baris = {**r, "cost_allocated": alloc, "value_before": round(old_val, 2),
                 "unit_cost_after": round((old_val + alloc) / r["qty_out"], 4) if r["qty_out"] > EPS else 0.0,
                 # GUDANG-1 — rollnya belum berharga: yang tercatat baru ongkosnya, harga barangnya masih diisi Keuangan
                 "tanpa_harga": bool(roll.get("cost_missing")) or old_val <= 0}
        out.append({"baris": baris, "id_hasil": new_id("roll"), "asal": {k: roll.get(k) or "" for k in ("product_id", "warehouse_id", "owner_entity_id", "lot", "lot_id")}, "riwayat": {
            "order_id": ro["id"], "number": ro["number"], "kind": ro["kind"], "at": now_iso(), "qty_before": r["qty_sent"], "qty_after": r["qty_out"],
            "grade_before": r.get("grade_before", ""), "grade_after": r["grade_after"], "lot_before": r.get("lot_before", ""), "lot_after": r["lot_after"],
            "cost_allocated": alloc}})
    return out


async def _baris_hilang(ro: Dict[str, Any], hasil: List[Dict[str, Any]], total_cost: float) -> List[Dict[str, Any]]:
    """P1-A — nilai yang tidak lagi punya barang: roll yang rusak total (hasil 0), ditambah ongkosnya bila tidak ada hasil sama sekali.
    Dihapus dari persediaan di jurnal perbaikannya; dulu nilainya tertinggal di akun persediaan. Diperiksa sebelum roll pertama berubah."""
    from services import adaptasi_service, gl_service as gl
    nilai = round(sum(h["baris"]["value_before"] for h in hasil if h["baris"]["qty_out"] <= EPS)
                  + (total_cost if all(h["baris"]["qty_out"] <= EPS for h in hasil) else 0), 2)
    if nilai <= EPS or await adaptasi_service.mode_aktif(ro["entity_id"]):
        return []
    await gl.seed_default_coa()
    baris = gl._balanced_pair(gl.ACC_WRITEOFF, gl.ACC_PERSEDIAAN, nilai, f"Rusak total di perbaikan {ro['number']}")  # noqa: SLF001
    try:
        await gl.preflight_entry(lines=baris, entity_id=ro["entity_id"], source_type="repair_order")
    except ValueError as exc:
        raise RepairError(str(exc)) from exc
    return baris


async def _susut(roll: Dict[str, Any], r: Dict[str, Any], ro: Dict[str, Any], sekali: bool) -> None:
    if r["shrink"] > EPS:
        await _movement(roll, "repair_loss", r["shrink"], ro, "Susut perbaikan", sekali=sekali)


def _roll_ganti(ro: Dict[str, Any], roll: Dict[str, Any], isi: Dict[str, Any], hist: Dict[str, Any], siapa: str) -> Dict[str, Any]:
    """Roll hasil celup ulang ke barang lain, disusun dari roll asalnya (sebelum maupun sesudah roll asal ditutup)."""
    from services import roll_hold_service as rh, roll_state as rs
    child = rh.lahirkan({**{k: v for k, v in roll.items() if k not in ("_id", "consumed_ref", "child_roll_ids")}, **isi,
                         "roll_no": f"{roll.get('roll_no') or 'ROLL'}-C",
                         "parent_roll_id": roll["id"], "status": "available", "created_at": now_iso(), "updated_at": now_iso(),
                         "repair_history": [h for h in roll.get("repair_history") or [] if h.get("order_id") != ro["id"]] + [hist]})
    child["status_history"] = [rs.history_entry(child["status"], "", reason=f"{_label(ro)}: hasil celup ulang", actor=siapa, action="repair_receive",
                                                ref={"type": "repair", "id": ro["id"], "no": ro.get("number", "")})]
    return child


async def _ganti_barang(ro: Dict[str, Any], roll: Dict[str, Any], isi: Dict[str, Any], hist: Dict[str, Any],
                        actor: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Celup ulang ke barang lain: roll asal ditutup dan roll hasilnya disusun dari bacaan yang SAMA. Hasil mutu atau tahanan yang
    masuk di antara baca dan tutup (`tahanan_rev` berubah) membuat rollnya dibaca lagi, sehingga ikut ke roll hasil. → (roll asal,
    roll hasil yang belum disimpan)."""
    from services import roll_hold_service as rh, roll_state as rs
    ref = {"type": "repair", "id": ro["id"], "no": ro.get("number", "")}
    siapa = actor.get("name", "")
    for _ in range(rh.COBA):
        if await rs.transition(roll["id"], "consumed", from_=roll.get("status"), actor=siapa, action="repair_receive",
                               reason=f"{_label(ro)}: celup ulang → SKU baru", ref=ref,
                               extra_filter={"repair_open": ro["id"], "tahanan_rev": roll.get("tahanan_rev")},
                               extra_set={"length_remaining": 0.0, "consumed_ref": ro["id"], "bucket_ref": None, "repair_open": "",
                                          "child_roll_ids": [isi["id"]]}, push={"repair_history": hist}, rebuild=False):
            return roll, _roll_ganti(ro, roll, isi, hist, siapa)
        kini = await db.inventory_rolls.find_one({"id": roll["id"], "repair_open": ro["id"], "status": roll.get("status")}, {"_id": 0})
        if not kini or kini.get("tahanan_rev") == roll.get("tahanan_rev"):
            break
        roll = kini
    raise RepairError(f"Roll {roll.get('roll_no')} berubah bersamaan — muat ulang lalu terima lagi.")


async def _mutu_hasil(ro: Dict[str, Any], results: List[Dict[str, Any]], actor: Dict[str, Any]) -> List[str]:
    """Akibat mutu baru tiap roll hasil (`grade_service.tuntaskan`): pindah kode grade, nilai BS turun, sales sisihannya dikabari. Aman diulang.
    → kalimat untuk roll yang tidak bisa pindah kode."""
    from services import grade_service
    out: List[str] = []
    for r in results:
        if r["qty_out"] <= EPS:
            continue
        rid = r.get("result_roll_id") or r["roll_id"]
        roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "grade_history": 1}) or {}
        riwayat = next((e for e in reversed(roll.get("grade_history") or []) if e.get("source") == "repair_receive" and e.get("order_id") == ro["id"]), None)
        if not riwayat:
            continue
        out += (await grade_service.tuntaskan(rid, riwayat, actor))["peringatan"]
        r["result_product_id"] = (await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "product_id": 1}) or {}).get("product_id") or r.get("result_product_id") or ""
    return out


async def _terapkan_hasil(lk: Dict[str, Any], n: Dict[str, Any], *, lanjut: bool = False) -> Dict[str, Any]:
    """Langkah tulis `receive` di bawah kunci `lk` menurut rencana `n`: roll hasil, mutasi, jurnal biaya, status selesai. Aman
    diulang: roll yang sudah lepas dari perbaikan ini tinggal dilengkapi mutasi dan roll hasilnya."""
    from services import gl_service as gl, repair_tagihan_service as _tagih
    from services.roll_service import rebuild_balance
    from services import grade_service, roll_hold_service as _rh, roll_state as _rs   # FIX-10 (SSOT-1)
    ro, token, actor = lk, lk["saga_lock"]["token"], n["pelaku"]
    target_pid = (ro.get("target") or {}).get("product_id") or ""
    segs, lots, results, total_cost = set(), set(), [], n["total"]
    _ref = {"type": "repair", "id": ro["id"], "no": ro.get("number", "")}
    for h in n["hasil"]:
        r, hist, new_uc = dict(h["baris"]), h["riwayat"], h["baris"]["unit_cost_after"]
        belum = {"cost_missing": True} if r.pop("tanpa_harga", False) else {}
        results.append(r)
        roll = await db.inventory_rolls.find_one({"id": r["roll_id"]}, {"_id": 0}) or {}
        sudah = lanjut and any(x.get("order_id") == ro["id"] for x in roll.get("repair_history") or [])
        if not sudah and roll.get("repair_open") != ro["id"]:
            raise RepairError(f"Roll {r.get('roll_no')} tidak lagi tercatat di perbaikan ini.")
        # Perbaikan menyelesaikan tahanan QC dan gudang (hasilnya digrade ulang di sini); tahanan MD Quality tetap berlaku.
        if not sudah and (lain := [p for p in _rh.aktif(roll) if p != _rh.MD]):
            roll = await _rh.lepas(roll["id"], lain, f"Selesai diperbaiki ({ro['number']})", actor)
        # PP-17 (PG-414) — mutu hasilnya lewat pintu mutu: riwayat, kode barang grade itu, dan nilai BS-nya ikut (`_mutu_hasil` di bawah)
        kolom_mutu, riwayat_mutu = grade_service.tulisan(roll, r["grade_after"] or roll.get("grade"), "repair_receive", f"Hasil perbaikan {ro.get('number', '')}",
                                                         actor, {"order_id": ro["id"]})
        asal = {**roll, **h["asal"]}   # roll yang sudah kembali ke stok bisa sudah berganti lot atau tempat
        segs.add((asal["product_id"], asal["warehouse_id"], asal["owner_entity_id"]))
        if r["qty_out"] <= EPS:   # roll habis/rusak total di perbaikan
            # FIX-10 — CAS status seperti dibaca + roll milik perbaikan ini (dulu `{id}` saja).
            if not sudah and not await _rs.transition(
                    roll["id"], "consumed", from_=roll.get("status"), actor=actor["name"], action="repair_receive",
                    reason=f"{_label(ro)}: roll habis/rusak total", ref=_ref, extra_filter={"repair_open": ro["id"]},
                    extra_set={"length_remaining": 0.0, "consumed_ref": ro["id"], "bucket_ref": None, "repair_open": ""},
                    push={"repair_history": hist}, rebuild=False):
                raise RepairError(f"Roll {r.get('roll_no')} berubah bersamaan — muat ulang lalu terima lagi.")
            await _susut(asal, r, ro, lanjut)
            continue
        sku_baru = ro["kind"] == "celup_ulang" and target_pid and target_pid != asal["product_id"]
        if sudah and not sku_baru:
            lot, lot_id = roll.get("lot") or "", roll.get("lot_id") or ""
        else:
            lot, lot_id = await _lot_hasil(asal, target_pid if sku_baru else asal["product_id"], r["lot_after"], ro, actor)
        lots |= {asal["lot_id"], lot_id}
        ganti_lot = {"lot": lot, "lot_id": lot_id, **({"dye_lot": r["lot_after"]} if lot_id != asal["lot_id"] and r["lot_after"] != asal["lot"] else {})}
        if sku_baru:
            isi = {"id": h["id_hasil"], "product_id": target_pid, "bucket_ref": None, "repair_open": "", "length_remaining": r["qty_out"],
                   "length_initial": r["qty_out"], "length_reserved": 0, "length_reservations": [], "reserved_ref": None,
                   **kolom_mutu, **({"grade_history": [*(roll.get("grade_history") or []), riwayat_mutu]} if riwayat_mutu else {}),
                   **ganti_lot, "unit_cost": new_uc, "base_unit_cost": new_uc, **belum, "source": "repair"}
            child = await db.inventory_rolls.find_one({"id": h["id_hasil"]}, {"_id": 0}) if sudah else None
            if not child:
                if sudah:
                    child = _roll_ganti(ro, roll, isi, hist, actor["name"])
                else:
                    roll, child = await _ganti_barang(ro, roll, isi, hist, actor)
                await db.inventory_rolls.insert_one(dict(child))
            await _susut(roll, r, ro, lanjut)
            await _rh.ikutkan(roll["id"], child["id"], actor)   # tolakan yang masuk sesudah roll asalnya ditutup
            # G1-I — saldo pindah barang: keluar dari barang asal, masuk ke barang tujuan (dulu hanya `repair_receive`
            # di roll baru, sehingga laporan mutasi kedua barang selisih sebesar hasilnya).
            await _movement(roll, "repair_ganti_keluar", r["qty_out"], ro,
                            f"Celup ulang → SKU {ro['target'].get('product_sku', '')}", sekali=lanjut)
            await _movement({**child, **{k: isi[k] for k in ("lot", "lot_id")}}, "repair_ganti_masuk", r["qty_out"], ro,
                            f"Celup ulang dari SKU {r.get('sku') or roll.get('roll_no') or ''}", sekali=lanjut)
            r.update({"result_roll_id": child["id"], "result_roll_no": child["roll_no"], "result_product_id": target_pid})
            segs.add((target_pid, child["warehouse_id"], child["owner_entity_id"]))
        else:
            ke = "quarantine" if roll.get("status") == REPAIR_STATUS and _menunggu_qc(roll) else "available"   # PP-06 — QC-nya belum memutus
            if not sudah and not await _rs.transition(
                    roll["id"], ke, from_=roll.get("status"), actor=actor["name"], action="repair_receive",
                    reason=f"{_label(ro)}: hasil perbaikan kembali ke {'antrean QC' if ke == 'quarantine' else 'stok'}", ref=_ref,
                    extra_filter={"repair_open": ro["id"], **_rs.TIDAK_DIPESAN},
                    extra_set={"bucket_ref": None, "repair_open": "", "length_remaining": r["qty_out"],
                               **kolom_mutu, "unit_cost": new_uc, "base_unit_cost": new_uc, **belum, **ganti_lot},
                    push={"repair_history": hist, **({"grade_history": riwayat_mutu} if riwayat_mutu else {})}, rebuild=False):
                raise RepairError(f"Roll {r.get('roll_no')} berubah bersamaan — muat ulang lalu terima lagi.")
            await _susut(asal, r, ro, lanjut)
            await _movement({**asal, **ganti_lot}, "repair_receive", r["qty_out"], ro,
                            "Hasil perbaikan kembali ke stok", lot_lama=asal, sekali=lanjut)
            r.update({"result_roll_id": roll["id"], "result_roll_no": roll.get("roll_no", ""), "result_product_id": roll["product_id"]})
    for p, w, o in segs:
        await rebuild_balance(p, w, o)
    from services import lot_service
    await lot_service.recompute_many(sorted(lots))
    je = None
    if n["jurnal"]:
        je = await db.journal_entries.find_one({"source_type": "repair_order", "source_id": ro["id"], "status": {"$ne": "void"}}, {"_id": 0}) if lanjut else None
        je = je or await gl._insert_entry(  # noqa: SLF001 — pola posting dokumen operasional (lihat post_landed_cost)
            lines=n["jurnal"],
            description=f"{_label(ro)} · {ro.get('partner_name', '')}", date=n["tanggal"], source_type="repair_order",
            source_id=ro["id"], entity_id=ro["entity_id"], created_by=actor["name"], source_label=ro["number"],
            ref=_tagih.ref_jurnal(ro, n.get("tagihan")))
    # P1-A (RP1) — rencana dari sebelum aturan ini tidak punya tagihan: dokumennya tampil di daftar "perlu tagihan"
    kolom_tagihan = await _tagih.terbitkan(ro, n["tagihan"], total_cost, n["tanggal"], actor["name"]) if n.get("tagihan") else {}
    peringatan = await _mutu_hasil(ro, results, actor)      # sesudah biayanya masuk jurnal, sebelum rollnya ditawarkan ke pesanan yang menunggu
    total_shrink = round(sum(r["shrink"] for r in results), 2)
    sum_out = round(sum(r["qty_out"] for r in results), 2)
    await hak_roll.sesudah_fakta({"product_id": p, "owner_entity_id": o} for p, _, o in segs)   # bisa dipakai lagi
    out = await _push(ro, "done", actor,
                      f"Diterima · hasil {sum_out} (susut {total_shrink}) · biaya {rupiah(total_cost)} dikapitalisasi",
                      {"lines": results, "received_at": now_iso(), "received_by": actor["name"],
                       "actual_cost": total_cost, "cost": n["biaya"], "total_shrink": total_shrink,
                       "journal_id": (je or {}).get("id", ""), "journal_number": (je or {}).get("number", ""), **kolom_tagihan,
                       **({"peringatan_mutu": peringatan} if peringatan else {})},
                      "sent", token)
    from services import gate_txn_service as _gt   # PREP-D2 (K-RFID-10) — hasil diterima → sesi gate perbaikan dinilai
    await _gt.safe_close("repair_order", ro["id"], ("out", "in"), "repair_received")
    return out


async def _list_query(entity_ids: List[str], status: str = "", q: str = "", cakupan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`cakupan` (G3-A) — saringan jadi dari `entity_scope.cakupan_daftar` menggantikan daftar PT."""
    from services import repair_tagihan_service as _tagih
    query: Dict[str, Any] = dict(cakupan) if cakupan else {"entity_id": {"$in": entity_ids}}
    if status == _tagih.PERLU_TAGIHAN:
        query.update(_tagih.Q_PERLU_TAGIHAN)
    elif status:
        query["status"] = status
    if q.strip():
        # FIX-7 (B3b matriks B.2 "regex tanpa escape") — kata kunci dicari apa adanya (karakter khusus di-escape);
        # dulu "(" atau "[" di kotak cari → galat 500 regex.
        from services.cari_dokumen import saring_cari
        query = await saring_cari("repair_orders", query, q, ("number", "partner_name", "lines.roll_no", "lines.sku"))
    return query


async def list_orders(entity_ids: List[str], status: str = "", q: str = "", limit: int = 200,
                      skip: int = 0, cakupan: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    return await (db.repair_orders.find(await _list_query(entity_ids, status, q, cakupan), {"_id": 0, "timeline": 0})
                  .sort([("created_at", -1), ("id", -1)]).skip(max(0, int(skip or 0))).limit(limit).to_list(limit))


async def count_orders(entity_ids: List[str], status: str = "", q: str = "",
                       cakupan: Optional[Dict[str, Any]] = None) -> int:
    return await db.repair_orders.count_documents(await _list_query(entity_ids, status, q, cakupan))


async def status_counts(entity_ids: List[str], cakupan: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """FIX-7 — jumlah per status lewat `$group` (dulu memuat 2.000 dokumen perbaikan utuh hanya untuk menghitung)."""
    out: Dict[str, int] = {}
    async for g in db.repair_orders.aggregate([{"$match": await _list_query(entity_ids, cakupan=cakupan)},
                                               {"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
        out[g["_id"]] = int(g["n"])
    from services.repair_tagihan_service import PERLU_TAGIHAN
    out[PERLU_TAGIHAN] = await db.repair_orders.count_documents(await _list_query(entity_ids, PERLU_TAGIHAN, cakupan=cakupan))
    return out


async def roll_repairs(roll_id: str) -> List[Dict[str, Any]]:
    return await db.repair_orders.find({"lines.roll_id": roll_id}, {"_id": 0, "id": 1, "number": 1, "kind_label": 1,
                                                                   "status_label": 1, "partner_name": 1, "created_at": 1}
                                       ).sort("created_at", -1).to_list(50)
