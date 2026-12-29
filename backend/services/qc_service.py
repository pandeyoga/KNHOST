"""Depth #3a — QC Hold / Quarantine saat Goods Receipt.

Alur: barang masuk (GR) → roll `quarantine` (BUKAN langsung available) → inspektur
QC memutuskan per task:
  - ACCEPT (qty): quarantine → available, lalu auto-fulfill backorder.
  - REJECT (qty): pilih disposisi
      • "damaged"  → quarantine → `damaged` (tetap di gudang, tercatat)
      • "return"   → quarantine → `returned_supplier` (keluar on_hand) + buat
                      Purchase Return / Nota Debit (stock_adjusted=True) ke supplier.

SSOT-safe (KN_15 §3.4): semua transisi di LEVEL ROLL (split bila parsial); balance
di-rebuild dari rolls sehingga invarian `on_hand == Σ bucket` & `balance == Σ rolls`
tetap utuh. TIDAK pernah $inc balance langsung.
"""
import logging
from typing import Any, Callable, Dict, List, Optional, Tuple
from db import db
from services import harga_roll
from services import pintu_status
from core_utils import now_iso, new_id, DEFAULT_ENTITY_ID, safe_doc
from services.roll_service import insert_child_roll, rebuild_balance, tanda_belah
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll

logger = logging.getLogger(__name__)

RETURNED_STATUS = "returned_supplier"  # terminal — tidak masuk bucket fisik manapun


async def get_quarantine_rolls(task_id: str) -> List[Dict[str, Any]]:
    return await db.inventory_rolls.find(
        {"qc_task_id": task_id, "status": "quarantine", "length_remaining": {"$gt": 0}},
        {"_id": 0},
    ).to_list(None)


async def quarantine_qty_for_task(task_id: str) -> float:
    rolls = await get_quarantine_rolls(task_id)
    return round(sum(float(r.get("length_remaining", 0) or 0) for r in rolls), 2)


async def quarantine_breakdown(task_id: str, task_unit: str = "") -> Dict[str, Any]:
    """FE-10 — qty karantina per SATUAN SUMBER roll (yard/kg). Tidak ada konversi: kg dan yard tidak
    pernah dijumlahkan. `unit` = satuan tunggal tugas; kosong bila roll karantina bersatuan campuran.
    `grades` (PP-17) = [{grade, rolls}] hasil hitungan petugas, yang diikuti bila keputusan QC tidak memilih grade."""
    by_unit: Dict[str, float] = {}
    grades: Dict[str, int] = {}
    for r in await get_quarantine_rolls(task_id):
        g = r.get("grade") or "A"
        grades[g] = grades.get(g, 0) + 1
        u = (r.get("unit") or task_unit or "").strip()
        by_unit[u] = round(by_unit.get(u, 0.0) + float(r.get("length_remaining", 0) or 0), 2)
    units = [u for u in by_unit if u]
    single = units[0] if len(by_unit) == 1 and units else ""
    return {"by_unit": by_unit, "unit": single or ("" if by_unit else task_unit), "mixed": len(by_unit) > 1,
            "grades": [{"grade": g, "rolls": n} for g, n in sorted(grades.items())]}


async def _consume_quarantine(
    qrolls: List[Dict[str, Any]], qty: float, target_status: str,
    owner: str, ref: Dict[str, Any], mov_type: str, extra_set: Optional[Dict[str, Any]] = None, op: str = "",
    mutu: Optional[Callable[[Dict[str, Any]], Tuple[Dict[str, Any], Optional[Dict[str, Any]]]]] = None,
) -> Dict[str, Any]:
    """Pindahkan `qty` dari roll quarantine (in-place list) → `target_status`. `mutu(roll)` (PP-17) = kolom dan riwayat mutunya
    (`grade_service.tulisan`), ditulis bersama statusnya.
    Split roll bila parsial. Catat movement. Return {moved_qty, rolls:[...]}.

    G7-T (KB-12) — `op` = id tetap keputusan ini: roll yang sudah dipindahkannya (proses mati di tengah) bertanda `qc_op`,
    dihitung dan mutasinya dilengkapi, bukan dipindah lagi.
    `grades` = mutu per roll dari SPK (G5-B): ditulis bersama perpindahannya, supaya roll BS tidak sempat tersedia sebagai grade A."""
    remaining = round(float(qty), 2)
    moved_rolls: List[Dict[str, Any]] = []

    async def mutasi(roll: Dict[str, Any], moved_id: str, moved_len: float) -> None:
        mid = f"mov_{op}_{moved_id}" if op else new_id("mov")
        await db.inventory_movements.update_one({"id": mid}, {"$setOnInsert": {
            "id": mid,
            "product_id": roll["product_id"],
            "warehouse_id": roll["warehouse_id"],
            "owner_entity_id": owner,
            "movement_type": mov_type,
            "quantity": round(moved_len, 2),
            "unit": roll.get("unit", "meter"),
            "lot": roll.get("lot", ""),
            "roll_id": moved_id,
            # FASE U — satu baris mutasi menunjuk SATU roll fisik.
            "qty_rolls": (1 if moved_id else None),
            "ref_type": ref.get("type"),
            "ref_id": ref.get("id"),
            "source_document": ref.get("doc", ""),
            "timestamp": now_iso(),
        }}, upsert=True)
        moved_rolls.append({"roll_id": moved_id, "lot": roll.get("lot", ""), "length": round(moved_len, 2),
                            "parent_roll_id": roll["id"] if moved_id != roll["id"] else roll.get("parent_roll_id") or ""})

    if op:
        async for r in db.inventory_rolls.find({"qc_op.id": op}, {"_id": 0}):
            if r["qc_op"].get("roll") == r["id"]:   # potongan dari roll ini (alokasi pesanan) ikut menyalin tandanya
                await mutasi({**r, "product_id": r["qc_op"]["product_id"]}, r["id"], r["qc_op"]["len"])
                remaining = round(remaining - r["qc_op"]["len"], 2)
    for roll in qrolls:
        if remaining <= 0.01:
            break
        rlen = float(roll.get("length_remaining", 0) or 0)
        if rlen <= 0.01:
            continue
        take = round(min(rlen, remaining), 2)
        set_doc = {"status": target_status, "updated_at": now_iso()}
        if extra_set:
            set_doc.update(extra_set)
        kolom_mutu, riwayat_mutu = mutu(roll) if mutu else ({}, None)
        set_doc.update({**kolom_mutu, **({"qc_grade": kolom_mutu["grade"]} if kolom_mutu else {})})

        def tanda(rid: str, panjang: float) -> Dict[str, Any]:
            return {"qc_op": {"id": op, "roll": rid, "len": panjang, "product_id": roll["product_id"]}} if op else {}
        if take >= rlen - 0.01:
            # seluruh roll bertransisi — FIX-10: CAS karantina (dulu `{id}` saja sesudah dibaca) + jejak status roll.
            ok = await _rs.transition(
                roll["id"], target_status, from_="quarantine", reason=f"keputusan QC ({mov_type})",
                action=mov_type, ref={"type": ref.get("type"), "id": ref.get("id"), "no": ref.get("doc", "")},
                extra_set={**{k: v for k, v in set_doc.items() if k not in ("status", "updated_at")}, **tanda(roll["id"], rlen)},
                push={"grade_history": riwayat_mutu} if riwayat_mutu else None, rebuild=False)
            if not ok:
                raise ValueError(f"Roll {roll.get('roll_no') or roll['id']} tidak lagi berstatus karantina "
                                 "(berubah bersamaan) — muat ulang lalu ulangi keputusan QC.")
            roll["length_remaining"] = 0.0
            moved_id, moved_len = roll["id"], rlen
        else:
            # parsial → kurangi parent (tetap quarantine), buat child target_status
            child = dict(roll)
            child.pop("_id", None)
            child.update({
                "id": new_id("roll"),
                "length_initial": round(take, 2),
                "length_remaining": round(take, 2),
                "is_remnant": False,
                "created_at": now_iso(), "updated_at": now_iso(),
                **set_doc, **({"grade_history": [*(roll.get("grade_history") or []), riwayat_mutu]} if riwayat_mutu else {}),
            })
            child.update(tanda(child["id"], take))

            async def tulis(r: Dict[str, Any], child=child, rlen=rlen, take=take) -> int:
                child.update(harga_roll.foto(r))
                return (await db.inventory_rolls.update_one(
                    {"id": r["id"], **harga_roll.syarat(r)},
                    {"$set": {"length_remaining": round(rlen - take, 2),
                              "length_initial": round(float(r["length_initial"]) - take, 2),
                              "updated_at": now_iso()},
                     "$push": {"belah_tertunda": tanda_belah(child, r, ref.get("id") or "")}})).matched_count   # G7-T
            ok, _ = await harga_roll.dengan_harga_terbaru(roll, tulis)
            if not ok:
                raise ValueError(f"Roll {roll.get('roll_no') or roll['id']} berubah bersamaan. Muat ulang lalu ulangi keputusan QC.")
            child = await insert_child_roll(child, roll)
            roll["length_remaining"] = round(rlen - take, 2)
            moved_id, moved_len = child["id"], take
        await mutasi(roll, moved_id, moved_len)
        remaining = round(remaining - take, 2)
    return {"moved_qty": round(qty - max(remaining, 0.0), 2), "rolls": moved_rolls}


async def _next_return_number(entity_id: Optional[str] = None) -> str:
    from services.purchase_return_service import next_return_number
    return await next_return_number(entity_id)


async def _purchase_qty_of_pieces(product: Dict[str, Any], qrolls: List[Dict[str, Any]], base_qty: float,
                                  po_unit: str) -> float:
    """W2-014 — qty dasar QC (panjang roll) → qty SATUAN HARGA PO, per potongan yg akan ditolak
    (urutan sama dgn _consume_quarantine). Berat potongan = berat terukur roll proporsional panjang."""
    from services.uom_service import load_fixed_factors, convert, kg_per_base_unit, _norm
    factors = await load_fixed_factors()
    base_u = product.get("base_unit", "meter")
    if _norm(po_unit) == _norm(base_u):
        return round(base_qty, 3)
    remaining, total = round(float(base_qty), 2), 0.0
    for r in qrolls:
        if remaining <= 0.01:
            break
        rlen = float(r.get("length_remaining", 0) or 0)
        if rlen <= 0.01:
            continue
        take = round(min(rlen, remaining), 2)
        if _norm(po_unit) == "kg":
            w = float(r.get("weight_kg") or 0)
            total += (w * take / rlen) if w > 0 else take * kg_per_base_unit(product, factors)
        else:
            total += convert(product, take, base_u, po_unit, factors, precision=4)
        remaining = round(remaining - take, 2)
    return round(total, 3)


async def _create_qc_return(task: Dict[str, Any], po: Optional[Dict[str, Any]], qty: float,
                            reason: str, created_by: str,
                            qrolls: Optional[List[Dict[str, Any]]] = None, op: str = "") -> Dict[str, Any]:
    """Buat dokumen Purchase Return (Nota Debit) untuk barang QC-reject yang
    dikembalikan ke supplier. stock_adjusted=True karena roll SUDAH dipindah
    ke returned_supplier oleh QC (approval hanya menerbitkan DN + kurangi AP).
    G7-T (KB-12) — `op`: satu keputusan QC = satu retur (id tetap); yang sudah lahir sebelum prosesnya mati dipakai."""
    ada = await db.purchase_returns.find_one({"id": f"pret_{op}"}, {"_id": 0}) if op else None
    if ada:
        return safe_doc(ada)
    product = safe_doc(await db.products.find_one({"id": task["product_id"]}, {"_id": 0})) or {}
    product.setdefault("id", task["product_id"])
    from services import harga_beli, retur_tanpa_harga
    from services import nilai_retur_beli as _nilai
    di_po = await retur_tanpa_harga.barang_di_po(po, task["product_id"])   # roll yang mutunya turun: barang di PO-nya
    baris_po = next((it for it in (po or {}).get("items") or [] if di_po and it.get("product_id") == di_po), {})
    base_unit = product.get("base_unit", "meter")
    unit = baris_po.get("unit") or task.get("unit") or base_unit
    # PP-07 — PO-nya tidak berharga = biaya beli rollnya atau harga beli terakhir, bukan harga jual; tidak ada juga = kosong dan menunggu diisi.
    asal = await _nilai.sumber_harga(product, po=po, supplier_id=(po or {}).get("supplier_id") or "", entity_id=(po or {}).get("entity_id") or DEFAULT_ENTITY_ID, rolls=qrolls)
    try:
        price = await harga_beli.ke_satuan(product, asal.get("price") or 0.0, base_unit, unit)
    except ValueError:   # aturan satuannya belum ada
        price = 0.0
    qty_base = round(qty, 2)
    qty_purchase = await _purchase_qty_of_pieces(product, list(qrolls or []), qty_base, unit) if qrolls else qty_base
    ret_id = f"pret_{op}" if op else new_id("pret")
    # P19 QC-04 — PPN ikut dibalik seperti retur manual (KN-B21). PP-12 — nilainya dari hitungan yang sama dengan retur manual.
    nilai = await _nilai.hargai([{
        "product_id": task["product_id"], "sku": product.get("sku", ""), "product_name": product.get("name", task.get("product_name", "")),
        "quantity": qty_purchase, "unit": unit, "qty_base": qty_base, "unit_base": base_unit,
        "price": price, "price_source": asal.get("source") or "", "price_ref": asal.get("ref") or "",
        "reason": reason or "QC reject", "condition": "rejected_qc"}], po, kecuali=ret_id)
    number = await _next_return_number((po or {}).get("entity_id", DEFAULT_ENTITY_ID))   # KP-T5 — PT dokumen (N1)
    now = now_iso()
    doc = {
        "id": ret_id, "number": number,
        "supplier_id": (po or {}).get("supplier_id", ""),
        "supplier_name": (po or {}).get("supplier_name", ""),
        "po_id": (po or {}).get("id", task.get("po_id")),
        "po_number": (po or {}).get("po_number", task.get("po_number", "")),
        "warehouse_id": task["warehouse_id"],
        "warehouse_name": task.get("warehouse_name", ""),
        "entity_id": (po or {}).get("entity_id", DEFAULT_ENTITY_ID),
        **nilai,
        "reason": reason or "Ditolak saat inspeksi QC penerimaan",
        "notes": f"Auto dari QC penerimaan task {task['id']}",
        "source": "qc_reject",
        "status": "pending_approval", "stock_adjusted": True,
        "debit_note_number": "",
        "created_by": created_by, "approved_by": None, "approved_at": None,
        "rejected_by": None, "rejected_at": None, "reject_reason": None,
        "created_at": now, "updated_at": now,
    }
    from services import line_scope as _lines
    await _lines.stamp_doc(db, doc)   # INV-LINE-01: tanpa ini retur dari QC hilang dari saringan lini
    await db.purchase_returns.insert_one(dict(doc))
    from services import doc_refs_service as _refs
    if doc.get("po_id"):
        await _refs.safe_link(("purchase_return", doc["id"]), ("purchase_order", doc["po_id"]),
                              "reverses", note="retur hasil penolakan QC")
    return safe_doc(doc)


# Trial 22 Okt (E9) — "none" = QC 4-point TIDAK wajib sebelum lepas karantina (dikerjakan kapan saja di SPK QC 4-point
# tersendiri; roll yang ditolak ditahan). Bawaan untuk kedatangan ber-SPK MD Quality baru (`inspections.md_only`).
QC_MODES = ("all", "sampling", "none")


def plan_sample_size(n_rolls: int, pct: float, min_rolls: int) -> int:
    """PG01 — ukuran sample = max(min, ceil(pct% × n)), dibatasi jumlah roll."""
    import math
    if n_rolls <= 0:
        return 0
    return max(1, min(n_rolls, max(int(min_rolls or 1), math.ceil(n_rolls * float(pct or 0) / 100.0))))


def roll_inspected(r: Dict[str, Any]) -> bool:
    return bool((r.get("inspection") or {}).get("inspected_at")) or r.get("grade_source") == "manager_override"


async def qc_coverage(task: Dict[str, Any]) -> Dict[str, Any]:
    """PG01 — rencana (Cek semua / Sampling) + cakupan inspeksi aktual per task QC."""
    plan = task.get("qc_plan")
    if not plan:
        md_only = await db.inspections.find_one({"task_id": task["id"], "md_only": True}, {"_id": 0, "id": 1})
        plan = {"mode": "none" if md_only else "all"}
    rolls = await db.inventory_rolls.find({"qc_task_id": task["id"]},
                                          {"_id": 0, "id": 1, "inspection": 1, "grade_source": 1}).to_list(None)
    n = len(rolls)
    inspected = sum(1 for r in rolls if roll_inspected(r))
    if plan.get("mode") == "sampling":
        required = plan_sample_size(n, plan.get("sample_pct", 10), plan.get("sample_min", 1))
    elif plan.get("mode") == "none":
        required = 0
    else:
        required = n
    return {"mode": plan.get("mode", "all"), "sample_pct": plan.get("sample_pct"), "sample_min": plan.get("sample_min"),
            "planned_by": plan.get("planned_by"), "planned_at": plan.get("planned_at"),
            "total_rolls": n, "inspected_rolls": inspected, "required_rolls": required,
            "coverage_pct": round(100.0 * inspected / n, 1) if n else 0.0, "met": inspected >= required}


async def set_qc_plan(task: Dict[str, Any], mode: str, sample_pct: float, sample_min: int,
                      actor: Dict[str, Any]) -> Dict[str, Any]:
    if task.get("status") != "qc_pending":
        raise ValueError("Rencana QC hanya dapat diubah selama task menunggu QC.")
    if mode not in QC_MODES:
        raise ValueError("Mode QC harus 'all' (Cek semua), 'sampling', atau 'none' (tidak wajib — QC kapan saja).")
    plan: Dict[str, Any] = {"mode": mode, "planned_by": actor.get("name", ""), "planned_at": now_iso()}
    if mode == "sampling":
        if not (0 < float(sample_pct or 0) <= 100):
            raise ValueError("Persentase sample harus 1–100%.")
        if int(sample_min or 0) < 1:
            raise ValueError("Minimal roll sample harus ≥ 1.")
        plan.update(sample_pct=float(sample_pct), sample_min=int(sample_min))
    await db.wms_tasks.update_one({"id": task["id"], "status": "qc_pending"},
                                  {"$set": {"qc_plan": plan, "updated_at": now_iso()},
                                   "$push": {"qc_plan_history": plan}})
    return await qc_coverage({**task, "qc_plan": plan})


async def process_qc_decision(
    task: Dict[str, Any], accept_qty: float, reject_qty: float,
    reject_disposition: str, reason: str, actor: Dict[str, Any],
    accept_grade: str = "", defects: Optional[List[str]] = None,
    roll_order: Optional[List[str]] = None, roll_grades: Optional[Dict[str, str]] = None,
    reject_held_roll_ids: Optional[List[str]] = None,
    return_remedy: str = "", return_remedy_reason: str = "",
) -> Dict[str, Any]:
    """Proses keputusan QC untuk 1 inbound task. Lihat docstring modul.

    P0-4 — `accept_grade` & `defects` ditanam ke roll yang lolos (available)
    sebagai grade aktual hasil inspeksi tekstil. PP-17 (PG-1023) — kosong = tiap roll tetap memakai grade yang dihitung saat datang (dulu dianggap A,
    jadi roll yang dihitung B diam-diam menjadi A).
    F-14 (keputusan SPK) — `roll_order`: roll yang diterima didahulukan sehingga terima/tolak mengenai roll
    yang tepat (konsumsi karantina berurutan); `roll_grades`: grade per roll hasil 4-point menggantikan
    `accept_grade` untuk roll itu.
    FIX-3a (B2a FLW-IN-03, keputusan koordinator D3) — roll yang DITAHAN tidak lagi mengunci keputusan: roll lain
    diputuskan (peringatan tercatat), roll yang ditahan TETAP ditahan; `reject_held_roll_ids` = roll ditahan yang
    sengaja DITOLAK (rusak/retur) — tahanannya dilepas lalu ikut penolakan. Selama masih ada roll ditahan, tugas
    tetap `qc_pending` (keputusan sebagian) supaya roll itu tidak yatim saat dilepas kelak.
    FIX-6 (keputusan pemilik 10 Nov, D2) — tolak + "retur ke supplier" WAJIB memilih penyelesaian per kasus
    (`return_remedy`: `replace` ganti barang | `bill_cut` potong tagihan) beralasan K-14 (`return_remedy_reason`, bila
    kosong memakai alasan tolak); pilihannya tercatat & diaudit di retur beli, dieksekusi saat retur beli disetujui."""
    task_id = task["id"]
    product_id = task["product_id"]
    warehouse_id = task["warehouse_id"]
    from services import atomic_claim as _saga
    lk = await _saga.ambil_alih("wms_tasks", task_id, "qc_decision")
    if lk:   # G7-T (KB-12) — keputusan sebelumnya terputus: diteruskan menurut isian pertamanya
        return await _jalankan_qc(lk)

    po = None
    # Tugas QC hasil makloon (tanpa PO) membawa pemilik barangnya sendiri; dulu jatuh ke entitas bawaan sehingga
    # saldo segmen pemilik yang sebenarnya tidak di-rebuild sesudah keputusan QC.
    owner = task.get("owner_entity_id") or DEFAULT_ENTITY_ID
    if task.get("po_id"):
        po = safe_doc(await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0}))
        owner = (po or {}).get("entity_id") or DEFAULT_ENTITY_ID

    # Fase A · PS-09/D-01 — grade hasil inspeksi WAJIB nilai enum resmi (A|A1|A2|B|BS).
    from services import grade_service
    accept_grade = grade_service.normalize_or_raise(accept_grade, "Grade diterima") if (accept_grade or "").strip() else ""

    # QC-06 + FIX-3a (D3) — roll yang DITAHAN tidak ikut keputusan (tetap ditahan), kecuali yang sengaja ditolak.
    from services.roll_hold_service import held_rolls_for_task
    held = await held_rolls_for_task(task_id)
    held_ids = {h["id"] for h in held}
    reject_held = set(reject_held_roll_ids or [])
    if reject_held - held_ids:
        raise ValueError("Roll yang ditandai 'tolak walau ditahan' tidak sedang ditahan di tugas ini — muat ulang.")
    held_keep = [h for h in held if h["id"] not in reject_held]
    held_reject_docs = [r for r in await db.inventory_rolls.find(
        {"id": {"$in": sorted(reject_held)}, "qc_task_id": task_id, "status": "blocked",
         "length_remaining": {"$gt": 0}}, {"_id": 0}).to_list(None)] if reject_held else []
    if reject_held and len(held_reject_docs) != len(reject_held):
        raise ValueError("Sebagian roll ditahan yang akan ditolak sudah berubah — muat ulang lalu ulangi keputusan.")

    qrolls = await get_quarantine_rolls(task_id) + [{**r, "status": "quarantine"} for r in held_reject_docs]
    if held_keep and not qrolls:
        raise ValueError("Semua roll tugas ini sedang DITAHAN — lepas tahanan, atau tandai roll ditahan yang ditolak.")
    from services import retur_beli_roll
    await retur_beli_roll.tolak_bila_dipegang(qrolls)   # P2-A — sedang diretur ke pemasok: ditolak sebelum ada yang tertulis
    if roll_order:
        rank = {rid: i for i, rid in enumerate(roll_order)}
        qrolls.sort(key=lambda r: rank.get(r.get("id"), len(rank)))
    total_q = round(sum(float(r.get("length_remaining", 0) or 0) for r in qrolls), 2)
    if total_q <= 0.01:
        raise ValueError("Tidak ada stok karantina untuk task ini.")

    accept_qty = round(float(accept_qty or 0), 2)
    reject_qty = round(float(reject_qty or 0), 2)
    if accept_qty < 0 or reject_qty < 0:
        raise ValueError("Qty tidak boleh negatif.")
    if accept_qty + reject_qty <= 0.01:
        raise ValueError("Tentukan qty terima dan/atau tolak.")
    if accept_qty + reject_qty > total_q + 0.05:
        raise ValueError(
            f"Total terima+tolak ({round(accept_qty + reject_qty, 2)}) melebihi qty karantina ({total_q}).")
    if reject_qty > 0.01 and reject_disposition not in ("damaged", "return"):
        raise ValueError("Disposisi reject harus 'damaged' atau 'return'.")
    if reject_qty > 0.01 and reject_disposition == "return" and task.get("source_type") == "makloon_order":
        raise ValueError("Hasil makloon yang ditolak dicatat sebagai barang rusak — tuntutan ke mitra lewat Klaim "
                         "Selisih di Order Makloon. Retur ke supplier (Nota Debit) hanya untuk barang PO.")
    if reject_qty > 0.01 and reject_disposition == "return" and task.get("source_type") == "work_order":   # PP-06
        raise ValueError("Hasil produksi sendiri tidak punya pemasok untuk diretur. Catat yang ditolak sebagai barang rusak.")
    remedy = None
    if reject_qty > 0.01 and reject_disposition == "return":
        from services import purchase_return_remedy as _prr
        remedy = _prr.validate_choice(return_remedy, return_remedy_reason or reason)
    # IX-15 — task QC terminal hanya bila SELURUH qty karantina punya disposisi
    if accept_qty + reject_qty < total_q - 0.05:
        raise ValueError(
            f"Keputusan QC wajib mencakup seluruh qty karantina ({total_q}); "
            f"sisa {round(total_q - accept_qty - reject_qty, 2)} belum diputuskan.")
    # PG01 — cakupan inspeksi sesuai rencana (Cek semua / Sampling) sebelum mutasi apa pun
    coverage = await qc_coverage(task)
    if not coverage["met"]:
        raise ValueError(
            f"Inspeksi belum memenuhi rencana '{'Cek semua' if coverage['mode'] == 'all' else 'Sampling'}': "
            f"{coverage['inspected_rolls']}/{coverage['required_rolls']} roll wajib diinspeksi.")

    doc_ref = task.get("po_number") or task_id
    result: Dict[str, Any] = {
        "task_id": task_id, "product_id": product_id, "warehouse_id": warehouse_id,
        "accepted_qty": 0.0, "rejected_qty": 0.0,
        "reject_disposition": reject_disposition if reject_qty > 0.01 else None,
        "purchase_return": None,
    }

    # BSK-T5 (spec §7.3) — tugas ber-PO yang menerima grade BS (grade terima / per roll): bawaan diklaim ke pemasok;
    # terima sebagai BS butuh `bs.approve` + alasan (403 `BS_PO_PERLU_PERSETUJUAN` / 400), sebelum tulisan apa pun.
    from services import bs_po
    diterima = []
    mutu_terima, sisa = {}, accept_qty      # PP-17 — grade akhir roll yang diterima, urutannya sama dengan `_consume_quarantine`
    for r in qrolls:
        if sisa <= 0.01:
            break
        mutu_terima[r["id"]] = (roll_grades or {}).get(r["id"]) or accept_grade or r.get("grade") or "A"
        diterima.append(r)
        sisa -= float(r.get("length_remaining") or 0)
    bs_po_terima = await bs_po.gerbang_qc(task, accept_qty=accept_qty, accept_grade=accept_grade,
                                          roll_grades=mutu_terima, alasan=reason, actor=actor, rolls=diterima)
    # Sesi 12 — klaim saga SESUDAH semua validasi, SEBELUM roll karantina dikonsumsi/retur/balance. G7-T (KB-12) — kunci
    # menyimpan seluruh keputusannya supaya yang mati di tengah diteruskan, bukan diulang dari nol.
    lk = await _saga.claim("wms_tasks", task_id, "qc_decision", actor=actor.get("name", ""),
                           precondition={"status": "qc_pending"}, niat={
                               "op": f"qc_{task_id}_{len(task.get('qc_decisions') or [])}",
                               "accept_qty": accept_qty, "reject_qty": reject_qty, "reject_disposition": reject_disposition,
                               "reason": reason, "accept_grade": accept_grade, "defects": list(defects or []),
                               "urutan": [r["id"] for r in qrolls], "roll_grades": roll_grades or {}, "remedy": remedy,
                               "coverage": coverage, "tahan_ditolak": [r["id"] for r in held_reject_docs],
                               "tahan_tetap": [h.get("roll_no") or h["id"] for h in held_keep],
                               "doc_ref": doc_ref, "owner": owner, "hasil": result, "bs_po_terima": bool(bs_po_terima),
                               "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    return await _jalankan_qc(lk)


async def lanjutkan_qc(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (KB-12) — teruskan keputusan QC yang prosesnya mati."""
    from services import niat as _niat
    return await _jalankan_qc(await _niat.ambil_kunci("wms_tasks", doc, "qc_decision"))


async def _jalankan_qc(task: Dict[str, Any]) -> Dict[str, Any]:
    """Semua tulisan sesudah klaim keputusan QC; aman diulang (isinya dari niat di kunci)."""
    from services import atomic_claim as _saga
    from services import bs_po
    n = task[_saga.LOCK]["niat"]
    task_id, owner, reason, doc_ref = task["id"], n["owner"], n["reason"], n["doc_ref"]
    coverage, result, held_keep = n["coverage"], dict(n["hasil"]), n["tahan_tetap"]
    pelaku = await db.users.find_one({"id": n["pelaku"].get("id") or "__none__"}, {"_id": 0, "password_hash": 0}) or {}
    actor = {**pelaku, **{k: v for k, v in n["pelaku"].items() if v}}
    po = safe_doc(await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0})) if task.get("po_id") else None
    held_reject_docs = await db.inventory_rolls.find({"id": {"$in": n["tahan_ditolak"]}, "qc_task_id": task_id, "status": "blocked"},
                                                     {"_id": 0}).to_list(None)
    if held_reject_docs:
        # D3 — roll ditahan yang DITOLAK: tahanan dilepas (berjejak) → karantina → ikut konsumsi penolakan di bawah.
        # Tahanan MD Quality tetap tercatat, supaya barang yang batal diretur tidak kembali sebagai stok bebas.
        from services.roll_hold_service import HOLD_STATUS, kolom_ditolak
        for r in held_reject_docs:
            kolom, rev = kolom_ditolak(r, actor, "Ditolak lewat keputusan QC")
            _ok = await _rs.transition(
                r["id"], "quarantine", from_=HOLD_STATUS, reason="roll ditahan ditolak lewat keputusan QC",
                actor=actor.get("name", ""), action="qc_reject_held", ref={"type": "qc_inspection", "id": task_id},
                extra_filter={"qc_task_id": task_id, **rev}, extra_set=kolom,
                push={"hold_history": {"action": "release_rejected_by_qc", "reason": reason or "Ditolak QC",
                                       "by": actor.get("name", ""), "by_id": actor.get("id", ""),
                                       "at": now_iso(), "status_from": HOLD_STATUS, "status_to": "quarantine"}},
                rebuild=False)   # saldo segmen dibangun ulang sesudah keputusan QC
            if not _ok:
                await _saga.mark_failed("wms_tasks", task_id, "roll ditahan berubah")
                raise ValueError(f"Roll {r.get('roll_no') or r['id']} berubah bersamaan — muat ulang lalu ulangi.")
    try:
        from services.roll_service import lanjutkan_belah
        await lanjutkan_belah(task_id)
        await lanjutkan_belah(f"pret_{n['op']}")
        urutan = {rid: i for i, rid in enumerate(n["urutan"])}
        qrolls = sorted(await get_quarantine_rolls(task_id), key=lambda r: urutan.get(r["id"], len(urutan)))
        result, set_fields = await _apply_qc_decision(task, po, owner, qrolls, n["accept_qty"], n["reject_qty"],
                                                      n["reject_disposition"], reason, actor, n["accept_grade"], n["defects"], result,
                                                      doc_ref, roll_grades=n["roll_grades"], remedy=n["remedy"], op=n["op"])
    except Exception as e:
        await _saga.mark_failed("wms_tasks", task_id, str(e))
        raise
    # PG01 — cakupan tercatat: keputusan sample berlaku eksplisit untuk sisa lot
    set_fields["qc_coverage"] = {**coverage, "decision_applies_to_uninspected": coverage["inspected_rolls"] < coverage["total_rolls"]}
    result["qc_coverage"] = set_fields["qc_coverage"]
    if set_fields["qc_coverage"]["decision_applies_to_uninspected"] and result.get("roll_ids"):
        # QC-06 — tandai roll yang diputuskan lewat hasil sample (tidak diinspeksi langsung)
        await db.inventory_rolls.update_many(
            {"id": {"$in": result["roll_ids"]}, "inspection.inspected_at": {"$exists": False}},
            {"$set": {"qc_via_sampling": {"task_id": task_id, "at": now_iso(),
                                          "inspected_rolls": coverage["inspected_rolls"],
                                          "total_rolls": coverage["total_rolls"]},
                      # UAT 24 Okt (P11.3) — makna yang jelas: roll ini BELUM diinspeksi 4-point (keputusan lewat
                      # sampel). `qc_via_sampling` dipertahankan untuk pembaca lama.
                      "four_point_pending": True}})
    # FIX-3a (D3) — roll yang masih DITAHAN: keputusan ini sebagian; tugas tetap menunggu QC untuk roll itu.
    prior = list(task.get("qc_decisions") or [])
    this_dec = {"at": now_iso(), "by": actor.get("name", ""), "accepted_qty": result.get("accepted_qty", 0.0),
                "rejected_qty": result.get("rejected_qty", 0.0), "disposition": result.get("reject_disposition"),
                "held_kept": held_keep,
                "held_rejected": [r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find(
                    {"id": {"$in": n["tahan_ditolak"]}}, {"_id": 0, "id": 1, "roll_no": 1})]}
    if held_keep or prior:
        acc_total = round(sum(float(d.get("accepted_qty") or 0) for d in prior) + this_dec["accepted_qty"], 2)
        rej_total = round(sum(float(d.get("rejected_qty") or 0) for d in prior) + this_dec["rejected_qty"], 2)
        set_fields.update({"qc_accept_qty": acc_total, "qc_reject_qty": rej_total})
        if held_keep:
            set_fields.update({"status": "qc_pending", "qc_status": "partial_held",
                               "qc_held_rolls": this_dec["held_kept"]})
        else:
            set_fields["status"] = "completed" if acc_total > 0.01 else "qc_rejected"
            set_fields["qc_status"] = ("passed" if rej_total <= 0.01 else ("rejected" if acc_total <= 0.01 else "partial"))
            set_fields["qc_held_rolls"] = []
        result["task_status"], result["qc_status"] = set_fields["status"], set_fields["qc_status"]
    if held_keep:
        result["held_rolls_kept"] = this_dec["held_kept"]
        result["warnings"] = [f"{len(held_keep)} roll sedang DITAHAN ({', '.join(this_dec['held_kept'][:6])}) — tidak ikut "
                              "keputusan ini dan tetap ditahan; putuskan sesudah tahanan dilepas (atau tolak)."]
    # G1-H — barang yang ditahan QC belum "tersedia"; keputusan inilah yang bisa melengkapi pesanan khususnya. Selagi tugasnya masih
    # terkunci: proses yang mati di sini diteruskan `lanjutkan_qc`, jadi pesanannya tidak tertinggal "Dalam produksi".
    from services.special_order_fulfillment import pesanan_khusus_po
    for _od_id in pesanan_khusus_po(po or {}) or ([task["special_order_id"]] if task.get("special_order_id") else []):
        try:
            from services.special_order_phase2 import mark_ready_if_all_received
            await mark_ready_if_all_received(_od_id, "Sistem (lulus QC)")
        except Exception as exc:  # noqa: BLE001 — keputusan QC tidak boleh gagal karena status pesanan
            logger.warning("[process_qc_decision] status pesanan khusus %s belum diperbarui: %s", _od_id, exc)
    # MP-T4a — hasil makloon ditolak QC → klaim langkah itu terbuka ke mitra (dulu tidak tersambung sama sekali).
    # G7-T3 — selagi tugasnya terkunci: proses yang mati di sini diteruskan, dan `putusan` menjaganya tercatat sekali.
    if task.get("source_type") == "makloon_order" and task.get("mko_id") and float(result.get("rejected_qty") or 0) > 0.01:
        try:
            from services import makloon_claim_service as _mclaim
            await _mclaim.open_from_qc(task["mko_id"], int(task.get("step_seq") or 1),
                                       rejected_qty=float(result.get("rejected_qty") or 0),
                                       unit=task.get("unit") or task.get("base_unit") or "", reason=reason or "",
                                       task_id=task_id, putusan=len(prior), actor=actor.get("name", ""))
        except Exception as exc:  # noqa: BLE001 — keputusan QC tetap jalan; klaim bisa dibuka manual
            logger.warning("[process_qc_decision] klaim makloon dari tolak QC gagal dibuka: %s", exc)
    # 5) Update task — status + jejak QC + cabut kunci (tulisan akhir saga)
    from services import inbound_task_state as _its
    _fin = _saga.finish_set(set_fields)
    _fin.setdefault("$push", {})
    _fin["$push"]["qc_decisions"] = this_dec
    if set_fields.get("status") != "qc_pending":
        _fin["$push"]["status_history"] = _its.history_entry(set_fields["status"], actor.get("name", ""), "qc_decision")
    await pintu_status.tulis("wms_tasks", {"id": task_id, f"{_saga.LOCK}.token": task[_saga.LOCK].get("token")}, _fin, aktor=actor)
    if n["bs_po_terima"]:   # BSK-T5 — roll BS yang diterima → `bs_po.keputusan = "terima"` (keputusan sudah tersimpan)
        try:
            await bs_po.tandai_qc(task, result.get("roll_ids") or [], actor, reason)
        except Exception:  # noqa: BLE001
            logger.exception("[process_qc_decision] penanda bs_po tugas %s gagal", task_id)
    # PREP-C (K-GDG-10) — QC lulus → DRAF Putaway Order per gedung tujuan (best-effort, idempoten per keputusan).
    if result.get("accepted_qty", 0) > 0.01:
        from services import inbound_qc_common as _iqc
        result["putaway_draft"] = await _iqc.auto_draft_after_release(
            result.get("roll_ids"), {"type": "qc_decision", "id": task_id, "number": doc_ref}, actor.get("name", ""))
    from services.special_order_perkiraan import segarkan_dokumen
    await segarkan_dokumen(po or task)   # G6-A — tahap QC pesanan khususnya selesai
    from services.alokasi_pesanan import kedatangan_berubah   # G5-B — yang ditolak bukan lagi janji ke pesanan yang menunggu
    await kedatangan_berubah(po or {"id": task.get("mko_id") or "", "entity_id": owner}, task["product_id"])
    return result


async def _apply_qc_decision(task, po, owner, qrolls, accept_qty, reject_qty,
                             reject_disposition, reason, actor, accept_grade, defects, result, doc_ref,
                             roll_grades=None, remedy=None, op=""):
    from services import grade_service
    task_id = task["id"]
    product_id = task["product_id"]
    warehouse_id = task["warehouse_id"]

    # 1) ACCEPT → available
    if accept_qty > 0.01:
        def mutu(r: Dict[str, Any]) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
            """F-14 — grade per roll dari SPK (4-point) bila ada; PS-09 — riwayatnya ditulis bersama statusnya."""
            return grade_service.tulisan(r, (roll_grades or {}).get(r["id"]) or accept_grade or r.get("grade") or "A", "qc_inspection",
                                         f"Keputusan QC {doc_ref}: diterima {accept_qty:g}", actor, {"lot": r.get("lot", "")})
        acc = await _consume_quarantine(
            qrolls, accept_qty, "available", owner,
            {"type": "qc_inspection", "id": task_id, "doc": doc_ref},
            mov_type="qc_accept",
            extra_set={"qc_task_id": None, "qc_passed_at": now_iso(),
                       "grade_source": "qc_inspection", "grade_updated_at": now_iso(),
                       "defects": list(defects or [])},
            op=f"{op}_terima" if op else "", mutu=mutu)
        result["accepted_qty"] = acc["moved_qty"]
        result["accept_grade"] = accept_grade
        result.setdefault("roll_ids", []).extend(r["roll_id"] for r in acc.get("rolls", []) if r.get("roll_id"))
        # BSK (spec §7.2/§7.3) — roll yang diterima dengan grade akhir BS → nilai diturunkan (mode kait, sesudah grade
        # terima tersimpan; tidak pernah menggagalkan keputusan QC). Gerbang izin BS dari PO: Task BSK-T5.
        from services import bs_regrade
        await bs_regrade.kait_qc(task_id, [r.get("roll_id") for r in acc.get("rolls", []) or []], actor,
                                 nomor=doc_ref)
        # KODE Task 7 (P-13) — roll yang diterima ber-grade lain dari grade kode produknya (`…-002` diterima B) PINDAH ke
        # varian grade-nya (`…-002-B`) SEBELUM isi ulang backorder di bawah (roll grade B tidak dialokasikan ke pesanan
        # grade A). Mode kait: tidak pernah menggagalkan keputusan QC; roll yang tidak bisa pindah dilaporkan.
        from services import grade_variant_service as _gvs
        _gv = await _gvs.selaraskan_roll([r.get("roll_id") for r in acc.get("rolls", []) or []], actor=actor,
                                         reason=f"Keputusan QC {doc_ref}", source="qc_inspection")
        if _gv["pindah"]:
            result["varian_grade"] = _gv["pindah"]
        if _gv["peringatan"]:
            result["varian_grade_peringatan"] = _gv["peringatan"]

    # 2) REJECT → damaged | returned_supplier (+ Nota Debit)
    if reject_qty > 0.01:
        if reject_disposition == "damaged":
            rej = await _consume_quarantine(
                qrolls, reject_qty, "damaged", owner,
                {"type": "qc_inspection", "id": task_id, "doc": doc_ref},
                mov_type="qc_reject_damaged",
                extra_set={"qc_task_id": None, "qc_rejected_at": now_iso(),
                           "reject_reason": reason or "QC reject"},
                op=f"{op}_tolak" if op else "")
            result["rejected_qty"] = rej["moved_qty"]
            result.setdefault("roll_ids", []).extend(r["roll_id"] for r in rej.get("rolls", []) if r.get("roll_id"))
        else:  # return
            pret = await _create_qc_return(task, po, reject_qty, reason, actor.get("name", "system"), qrolls=qrolls, op=op)
            if remedy and not pret.get("remedy"):   # FIX-6 (D2) — pilihan per kasus tercatat + diaudit di retur beli
                from services import purchase_return_remedy as _prr
                pret["remedy"] = await _prr.record_choice(pret, remedy, actor, task)
            rej = await _consume_quarantine(
                qrolls, reject_qty, RETURNED_STATUS, owner,
                {"type": "purchase_return", "id": pret["id"], "doc": pret["number"]},
                mov_type="qc_reject_return",
                extra_set={"qc_task_id": None, "qc_rejected_at": now_iso(),
                           "returned_ref": {"type": "purchase_return", "id": pret["id"]},
                           "reject_reason": reason or "QC reject"},
                op=f"{op}_tolak" if op else "")
            result["rejected_qty"] = rej["moved_qty"]
            result.setdefault("roll_ids", []).extend(r["roll_id"] for r in rej.get("rolls", []) if r.get("roll_id"))
            result["purchase_return"] = {"id": pret["id"], "number": pret["number"],
                                         "supplier_name": pret.get("supplier_name", ""),
                                         "remedy": (pret.get("remedy") or {}).get("choice", ""),
                                         "remedy_label": (pret.get("remedy") or {}).get("label", "")}

    # G1-H — dicatat sebelum pesanan khususnya dinilai di bawah: yang ditolak bukan barang yang tersedia.
    if result["rejected_qty"] > 0.01:
        ditolak = round(sum(float(d.get("rejected_qty") or 0) for d in task.get("qc_decisions") or []) + result["rejected_qty"], 2)
        await db.wms_tasks.update_one({"id": task_id}, {"$set": {"qc_reject_qty": ditolak}})

    # 3) Rebuild balance segmen terdampak
    await rebuild_balance(product_id, warehouse_id, owner)

    # 4) Auto-fulfill backorder bila ada stok baru available
    if result["accepted_qty"] > 0.01:
        from services.backorder_service import auto_fulfill_backorders
        await auto_fulfill_backorders(product_id, owner)
        for _pid in sorted({v["product_id"] for v in result.get("varian_grade") or []} - {product_id}):
            await auto_fulfill_backorders(_pid, owner)   # KODE Task 7 — stok baru di varian grade tujuan
        # Fase 4 OD — stok pesanan khusus lolos QC → lanjutkan otomatisasi pengiriman OD.
        try:
            from services import special_order_phase2 as _p2
            # L03 LN-033 — korelasi deterministik lewat PO→OD; SKU saja hanya bila kandidat tunggal.
            ods = []
            _od_q = {"status": {"$in": ["in_production", "ready"]}}
            from services.special_order_fulfillment import pesanan_khusus_po
            _od_ids = pesanan_khusus_po(po or {}) or [x for x in [task.get("special_order_id")] if x]   # + hasil makloon (MKO→OD)
            if _od_ids:   # G6-A — PO gabungan melayani beberapa pesanan khusus
                ods = await db.special_orders.find({"id": {"$in": _od_ids}, **_od_q}, {"_id": 0, "id": 1}).to_list(50)
            elif not (po or {}).get("id") and task.get("source_type") != "makloon_order":   # MKO: hanya tautan pasti
                _cands = await db.special_orders.find({"$or": [{"pricing.product_id": product_id}, {"linked_product_id": product_id},
                                                               {"pricing.items.product_id": product_id}],   # FE-01 multi-item
                                                       **_od_q}, {"_id": 0, "id": 1}).to_list(2)
                if len(_cands) == 1:
                    ods = _cands
                elif _cands:
                    await db.special_order_reconciliation.update_one(
                        {"task_id": task.get("id"), "product_id": product_id},
                        {"$setOnInsert": {"task_id": task.get("id"), "product_id": product_id, "reason": "ambiguous_sku",
                                          "candidates": [c["id"] for c in _cands], "created_at": now_iso()}}, upsert=True)
            for od in ods:
                try:
                    await _p2.on_goods_received(od["id"])
                except Exception as exc:  # noqa: BLE001 — satu pesanan gagal tidak menahan pesanan lain di PO yang sama
                    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"shipping_error": str(exc)}})
        except Exception as exc:  # noqa: BLE001
            logger.warning("[qc] kelanjutan pesanan khusus diabaikan: %s", exc)

    # 5) Update task — status + jejak QC
    if result["accepted_qty"] > 0.01:
        new_status = "completed"
    else:
        new_status = "qc_rejected"
    qc_result = ("passed" if result["rejected_qty"] <= 0.01
                 else ("rejected" if result["accepted_qty"] <= 0.01 else "partial"))
    result["task_status"] = new_status
    result["qc_status"] = qc_result
    return result, {
        "status": new_status,
        "qc_status": qc_result,
        "qc_accept_qty": result["accepted_qty"],
        "qc_reject_qty": result["rejected_qty"],
        "qc_reject_disposition": result["reject_disposition"],
        "qc_reason": reason or "",
        "qc_by": actor.get("name", "system"),
        "qc_at": now_iso(),
        "updated_at": now_iso(),
    }
