"""Penyelesaian penerimaan tugas inbound — SATU-SATUNYA jalur yang memposting stok, `received_qty` PO,
HPP, dan jurnal penerimaan (GRN Fase 1: dipindah apa adanya dari `routers/inbound_receiving.py`).

Router lama menjadi pembungkus tipis; layanan GRN (Fase 2) memanggil `complete_task(..., via_grn=grn)`.
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import domain_registry as _dr
from core_utils import DEFAULT_ENTITY_ID, new_id, now_iso, qty_num_id, safe_doc
from db import db
from services import pintu_status
from dependencies import audit, has_permission
from entity_scope import EntityContext, assert_entity_access
from schemas import GRCompletePayload


def grade_or_400(raw: Any, default: str = "A") -> str:
    """Grade masukan → enum SSOT (A+→A, C→BS); tak dikenal → 400."""
    try:
        return _dr.require_grade(raw, default)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


_grade_or_400 = grade_or_400


async def resolve_task_bin(task: Dict[str, Any], ref: Any, *, action: str = "penerimaan barang ke bin"
                           ) -> Optional[Dict[str, str]]:
    """FIX-3a (B3b INP-01, B2a FLW-IN-08/OPN-01) — isian bin penerimaan = rujukan struktur gudang TUGAS.

    Kosong → None. Diisi → dicari di struktur gudang lewat resolver tunggal `placement_rules.resolve_bin` (id ATAU
    kode rak, tanpa beda besar-kecil) → {id, code, path}; tidak ditemukan → 400 (dulu teks bebas tersimpan apa adanya
    dan roll lahir di "bin" yang tidak ada). Bin di area yang sedang DIBEKUKAN pendaftaran awal → 409."""
    key = str(ref or "").strip()
    if not key:
        return None
    from services import placement_rules as _pr
    from services import registration_freeze as _rfz
    wh = await db.warehouses.find_one({"id": task.get("warehouse_id")}, {"_id": 0}) or {}
    node = _pr.resolve_bin(wh, key)
    if not node:
        raise HTTPException(status_code=400, detail=(
            f"Bin '{key}' tidak ada di struktur gudang {wh.get('name') or task.get('warehouse_name') or ''} — "
            "pilih bin dari daftar lokasi gudang (atau kosongkan; roll bisa ditempatkan ke rak sesudah diterima)."))
    await _rfz.assert_movable(action=action, to_warehouse_id=task.get("warehouse_id") or "",
                              to_bin_id=node["bin"]["id"])
    return {"id": node["bin"]["id"], "code": node["bin"].get("code", ""), "path": node.get("path", "")}


async def complete_task(task_id: str, payload: Optional[GRCompletePayload], actor: Dict[str, Any], *,
                        ctx: Optional[EntityContext] = None,
                        via_grn: Optional[Dict[str, Any]] = None,
                        _lanjut: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Complete inbound receiving and update inventory (qc_check/put_away → completed | qc_pending).

    P0-4 — `payload.rolls` diisi → multi-roll; kosong → roll hasil scan label, atau satu roll default.
    `ctx` diisi router (cek entitas); `via_grn` diisi layanan GRN.

    G7-T (UANG-05) — klaimnya menyimpan niat: isian, jumlah, dan rincian roll dengan id roll & id mutasi yang sudah
    ditetapkan. `_lanjut` = tugas yang kuncinya diambil alih (`lanjutkan_terima`): langkah yang sama dijalankan lagi, dan
    yang sudah tertulis dipakai, jadi roll, stok, PO, dan jurnalnya tetap satu.
    """
    niat = (_lanjut or {}).get("saga_lock", {}).get("niat") or {}
    langkah = (_lanjut or {}).get("saga_lock", {}).get("langkah") or {}
    if payload:  # GRN Fase 0.4 — grade lama (A+/C) dinormalisasi ke SSOT; tak dikenal → 400
        payload.grade = _grade_or_400(payload.grade, "")
        for _r in payload.rolls or []:
            _r.grade = _grade_or_400(_r.grade, "")
    
    task = safe_doc(await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}))
    if not task:
        raise HTTPException(status_code=404, detail="Inbound task tidak ditemukan")
    # INV-ENTITY-01 (KN-076-IDOR-WRITE-INBOUND P1): cegah mutasi task lintas-entitas.
    if ctx is not None:
        assert_entity_access(task, "wms_tasks", ctx)
    
    # `via_grn` (Fase 2): GRN boleh menutup tugas `receiving` (kiriman parsial sah, tanpa eskalasi).
    # FIX-3a — daftar-izin dari tabel transisi tunggal (`services/inbound_task_state.py`).
    from services import inbound_task_state as _its
    _action = "complete_grn" if via_grn else "complete"
    if not _lanjut and task["status"] not in _its.allowed_from(_action):
        raise HTTPException(
            status_code=400,
            detail=f"Task harus dalam status qc_check atau put_away (current: {task['status']})"
        )
    if not _lanjut and not via_grn:   # ATURAN-GUDANG — lewat Kedatangan sudah dinilai saat mulai dihitung
        from services.goods_receipt_service import bereskan_tertinggal, wajib_gudang_mau
        await wajib_gudang_mau(task)
        await bereskan_tertinggal({"grn_task_id": task_id})   # BM-1
        task = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}) or task
        if task["status"] not in _its.allowed_from(_action):      # sesudah dihitung ulang ternyata masih kurang
            raise HTTPException(status_code=400, detail=f"Barang yang diterima baru {qty_num_id(task.get('received_qty') or 0)} dari {qty_num_id(task.get('expected_qty') or 0)} {task.get('unit') or ''}. Catat roll yang belum tercatat, atau laporkan kekurangannya.")
        from services import hitung_lantai
        lantai = hitung_lantai.periksa(await db.inventory_rolls.find({"grn_task_id": task_id, "status": "receiving"}, {"_id": 0}).to_list(None),
                                       payload.roll_di_lantai if payload else None, actor)
        if lantai:
            await db.wms_tasks.update_one({"id": task_id}, {"$set": {"hitung_lantai": lantai}})
    # PK-37 (K-03) — PERIKSA periode buku hari ini (jurnal penerimaan PT pemilik = PT PO) sebelum stok/roll berubah.
    from services.book_date import periksa_periode_dokumen_409
    _po_ent = ((await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0, "entity_id": 1}) or {})
               .get("entity_id") if task.get("po_id") else "")
    await periksa_periode_dokumen_409(_po_ent or DEFAULT_ENTITY_ID, None, jenis="penerimaan barang")
    # FIX-3a (B2a OPN-01/STM-IN-01) — kait pembekuan pendaftaran awal di jalur PENERIMAAN: gudang yang dibekukan penuh
    # menolak barang masuk; bin di zona beku ditolak. Dulu jalur ini tanpa kait -> roll lahir di rak beku -> stok ganda.
    # Bin tugas data lama yang tidak ada di struktur gudang tidak dipakai (roll lahir tanpa bin + peringatan).
    from services import registration_freeze as _rfz
    _place_warnings: List[str] = []
    _task_bin: Optional[Dict[str, str]] = None
    if task.get("bin_id"):
        try:
            _task_bin = await resolve_task_bin(task, task.get("bin_id"), action="menyelesaikan penerimaan ke bin")
        except HTTPException as exc:
            if exc.status_code == 409:
                raise
            _place_warnings.append(f"Bin '{task.get('bin_id')}' tidak ada di struktur gudang — roll masuk antrean "
                                   "Penempatan Rak tanpa bin.")
    await _rfz.assert_movable(action="menyelesaikan penerimaan barang", to_warehouse_id=task.get("warehouse_id") or "",
                              to_bin_id=(_task_bin or {}).get("id", ""))
    # FIX-3a (B2a FLW-IN-04, B3b FRM-02) — rencana > 1 roll tanpa rincian roll (jalur cepat HP "qty saja") dulu
    # melahirkan SATU roll untuk seluruh qty dan mencatat "roll kurang" palsu. Sekarang rincian per roll wajib.
    _exp_rolls_plan = int(task.get("expected_rolls") or 0)
    if not _lanjut and not via_grn and _exp_rolls_plan > 1 and not (payload and payload.rolls) and not await db.inventory_rolls.count_documents(
            {"grn_task_id": task_id, "status": "receiving"}):
        raise HTTPException(status_code=400, detail=(
            f"Rencana penerimaan {_exp_rolls_plan} roll — isi rincian panjang/berat PER ROLL (atau pindai label tiap roll) "
            "sebelum menyelesaikan. Satu roll data untuk banyak roll fisik membuat label, tag, dan opname per roll salah."))
    
    # LN-014 — SJ supplier: dari form, atau sudah tercatat lewat Kedatangan Barang.
    _sj_missing_warning = ""
    _sj_in = ((payload.supplier_dn if payload else "") or "").strip()
    if task.get("po_id") and not (_sj_in or task.get("supplier_dn_number") or task.get("supplier_dn_numbers")):
        from services.config_resolver import value_of as _cfg_value
        _sj_mode = await _cfg_value("receiving.supplier_dn_mode", {"entity_id": task.get("entity_id")}) or "warn"
        if _sj_mode == "block":
            raise HTTPException(status_code=400, detail=(
                "Nomor SJ supplier wajib diisi sebelum menyelesaikan penerimaan "
                "(Pengaturan › Gudang, Pembelian & Produksi › Aturan Gudang & Mutu › Nomor SJ supplier)."))
        if _sj_mode == "warn":
            _sj_missing_warning = "Nomor SJ supplier belum diisi — lot baru tidak membawa SJ asal."
    if _sj_in and not _lanjut and not via_grn and task.get("po_id"):   # PP-15 (PG-299) — sebelum stoknya masuk
        from services import mungkin_kembar
        _po = await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0, "supplier_id": 1, "supplier_name": 1}) or {}
        await mungkin_kembar.tanya_surat_jalan(task.get("entity_id") or "", _po.get("supplier_id") or "", _sj_in, nama=_po.get("supplier_name") or "", kecuali=[task_id],
                                               product_id=task.get("product_id") or "")

    # Check if qty is finalized
    final_qty = task.get("quantity", 0.0)
    if final_qty <= 0:
        # Fallback: if quantity wasn't explicitly set, use received_qty
        final_qty = task.get("received_qty", 0.0)
    if final_qty <= 0:
        raise HTTPException(status_code=400, detail="Quantity harus lebih dari 0 untuk complete")
    
    # Advance status — Depth #3a (QC Hold) menentukan tujuan barang.
    # Operator menekan "Selesaikan Penerimaan" → barang masuk inventory.
    # Sub-fase 1.6 — Roll-as-SSOT + Depth #3a — QC Hold/Quarantine.
    from services.roll_service import rebuild_balance
    from services.backorder_service import auto_fulfill_backorders
    from services import inbound_qc_common as _iqc   # aturan bersama PO & hasil akhir makloon

    # Owner entity diturunkan dari PO (default entitas utama)
    owner_entity_id = DEFAULT_ENTITY_ID
    po_doc = None
    if task.get("po_id"):
        po_doc = await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0})
        owner_entity_id = (po_doc or {}).get("entity_id") or DEFAULT_ENTITY_ID

    # Depth #3a — bila qc_on_receipt: barang masuk → roll `quarantine` (BUKAN available),
    # task → `qc_pending` (menunggu inspeksi QC). Bila non-aktif: legacy available+completed.
    qc_on_receipt = await _iqc.qc_on_receipt_enabled(owner_entity_id)
    roll_status = "quarantine" if qc_on_receipt else "available"
    _created_rolls: List[Dict[str, Any]] = []
    next_stage = "qc_pending" if qc_on_receipt else "completed"

    # Buat roll + update PO untuk kedua jalur (available langsung / karantina)
    _uom_trail: Dict[str, Any] = {}
    _variance: Dict[str, Any] = {}
    _receipt_variance: Dict[str, Any] = {}
    if next_stage in ("completed", "qc_pending"):

        lot = task.get("lot") or f"LOT-{task.get('po_number', task_id)}"
        # P0-4 — dye_lot & grade aktual (default backward-compatible: dye_lot=lot, grade=A)
        default_dye_lot = (payload.dye_lot if payload else "") or task.get("dye_lot") or lot
        default_grade = (payload.grade if payload else "") or _grade_or_400(task.get("grade"), "A")

        # Fase 8 (Catch-weight) — roll length dlm BASE unit (meter) + weight_kg AKTUAL.
        from services.receiving_uom_service import barang_tugas
        product_doc = await barang_tugas(task)   # PP-11 — isi satuannya menurut PO-nya, bukan isi hari ini
        gr_base_unit = product_doc.get("base_unit", "meter")
        gr_task_unit = task.get("unit", "meter")
        from services.uom_service import load_fixed_factors, resolve_roll_measures
        _factors = await load_fixed_factors()
        _is_weight_task = (gr_task_unit or "").strip().lower() == "kg"

        # P0-4 + Fase 8 — payload.rolls → MULTI roll (panjang m + berat kg + dye_lot/grade per roll).
        # Validasi Σ kontribusi (task_qty) ≈ qty diterima (SATUAN task). Bila kosong → satu roll.
        # FASE SL — roll yang SUDAH lahir dari scan label supplier (status `receiving`)
        # adalah SSOT: GR tidak melahirkan roll baru, melainkan MEMFINALKAN roll itu.
        _scanned_rolls = await db.inventory_rolls.find(
            {"grn_task_id": task_id, "status": "receiving"}, {"_id": 0}).sort("created_at", 1).to_list(None)  # W2-013 — manifest utuh, tanpa cap diam-diam
        roll_specs: List[Dict[str, Any]] = []
        if _lanjut:
            _lama = {r["id"]: r for r in await db.inventory_rolls.find(
                {"id": {"$in": [s["roll_id"] for s in niat["roll"]]}}, {"_id": 0}).to_list(None)}
            roll_specs = [{**s, **({"existing": _lama[s["roll_id"]]} if s["dipindai"] else {})} for s in niat["roll"]]
            _scanned_rolls = [s["existing"] for s in roll_specs if s.get("existing")]
            final_qty, qc_on_receipt = niat["qty"], niat["qc"]
            roll_status, next_stage = ("quarantine", "qc_pending") if qc_on_receipt else ("available", "completed")
        elif _scanned_rolls:
            for r in _scanned_rolls:
                roll_specs.append({
                    "existing": r,
                    "length_base": round(float(r.get("length_initial") or 0), 2),
                    "weight_kg": round(float(r.get("weight_kg") or 0), 3),
                    "dye_lot": r.get("dye_lot") or r.get("supplier_lot") or default_dye_lot,
                    "grade": _grade_or_400(r.get("grade"), default_grade),
                    "defects": list(r.get("defects") or []),
                })
            final_qty = round(sum(float(r.get("actual_task_qty") if r.get("actual_task_qty") is not None
                                        else r.get("declared_task_qty") or 0) for r in _scanned_rolls), 2)
            if final_qty <= 0:
                final_qty = task.get("received_qty", 0.0)
        elif payload and payload.rolls:
            measures = [resolve_roll_measures(product_doc, gr_task_unit,
                                              float(r.length or 0), float(r.weight or 0), _factors)
                        for r in payload.rolls]
            total_task = round(sum(m["task_qty"] for m in measures), 2)
            if total_task <= 0:
                raise HTTPException(status_code=400, detail="Total ukuran roll harus lebih dari 0.")
            # GRN Fase 0.3 — toleransi Σ roll vs qty diterima dari konfigurasi (dulu 2% tertulis mati).
            from services.config_resolver import value_of
            _tol_pct = float(await value_of("receiving.line_qty_tolerance_pct",
                                            {"entity_id": task.get("entity_id") or ""}) or 0)
            tol_line = max(0.5, round(final_qty * _tol_pct / 100.0, 2))
            if abs(total_task - final_qty) > tol_line:
                raise HTTPException(
                    status_code=400,
                    detail=(f"Total roll ({total_task:g} {gr_task_unit}) tidak cocok dengan qty diterima "
                            f"({final_qty:g} {gr_task_unit}, toleransi ±{tol_line:g} {gr_task_unit} · aturan {_tol_pct:g}%, min 0,5)."))
            for r, m in zip(payload.rolls, measures):
                roll_specs.append({
                    "length_base": m["length_base"],
                    "weight_kg": m["weight_kg"],
                    "dye_lot": (r.dye_lot or default_dye_lot),
                    "grade": (r.grade or default_grade),
                    "defects": list(r.defects or []),
                })
        elif via_grn:
            # KN-E15 — GRN tidak boleh melahirkan roll bawaan dari qty tugas (roll fiktif saat ulang close).
            raise HTTPException(status_code=409, detail="Tidak ada roll hitungan GRN untuk tugas ini — "
                                                        "kemungkinan sudah terposting. Muat ulang kedatangan.")
        else:
            m = resolve_roll_measures(
                product_doc, gr_task_unit,
                0.0 if _is_weight_task else final_qty,   # length_in (m) utk PO per-panjang
                final_qty if _is_weight_task else 0.0,   # weight_in (kg) utk PO per-berat
                _factors)
            roll_specs.append({
                "length_base": m["length_base"],
                "weight_kg": m["weight_kg"],
                "dye_lot": default_dye_lot,
                "grade": default_grade,
                "defects": [],
            })

        # ── FASE B (D-06/D-07) — jejak konversi + toleransi selisih timbang/ukur ──
        # Bila panjang (base) DAN berat (kg) aktual sama-sama ada, sistem membandingkan
        # berat AKTUAL vs berat hasil konversi (GSM × lebar). Selisih di atas toleransi
        # → peringatan (needs_review) atau DITOLAK (block) sesuai pengaturan user.
        from services import uom_rules_service as _uomr
        # FASE E-4 (E4.5) — toleransi mengikuti badan usaha PEMILIK tugas penerimaan,
        # bukan satu angka untuk seluruh grup.
        _uom_settings = await _uomr.get_settings(str(task.get("entity_id") or ""))
        _sum_len_base = round(sum(s["length_base"] for s in roll_specs), 4)
        _sum_weight = round(sum(s.get("weight_kg") or 0 for s in roll_specs), 4)
        try:
            _uom_trail = await _uomr.convert_with_trail(
                product_doc, final_qty, gr_task_unit, gr_base_unit,
                context="goods_receipt", line=task)
        except _uomr.UomRuleError:
            _uom_trail = {"doc_uom": gr_task_unit, "doc_qty": final_qty,
                          "base_uom": gr_base_unit, "base_qty": _sum_len_base,
                          "factor": None, "source": "unresolved", "rule_id": "",
                          "context": "goods_receipt", "converted_at": now_iso()}
        if _sum_len_base > 0 and _sum_weight > 0:
            try:
                _wt = await _uomr.convert_with_trail(
                    product_doc, _sum_len_base, gr_base_unit, "kg", context="goods_receipt_weight")
                _variance = await _uomr.check_variance(
                    _wt["base_qty"], _sum_weight, _uom_settings,
                    label=f"berat hasil konversi ({_wt['base_qty']:g} kg)")
                _variance["expected_kg"] = _wt["base_qty"]
                _variance["actual_kg"] = _sum_weight
                _variance["factor"] = _wt.get("factor")
            except _uomr.UomRuleError:
                _variance = {}
        _ovr = (getattr(payload, "variance_override_reason", "") or "").strip() if payload else ""
        if _variance.get("level") == "block" and _scanned_rolls:
            # FASE SL — berat roll hasil scan sudah DIKONFIRMASI per roll terhadap label
            # (toleransi label vs aktual → flag QC). Selisih vs konversi GSM×lebar tetap
            # DICATAT (needs_review) tetapi tidak memblokir gudang.
            _variance["level"] = "warn"
            _variance["downgraded_from"] = "block"
            _variance["message"] += " (mode scan label: dicatat untuk tinjauan, tidak memblokir)"
        if _variance.get("level") == "block":
            if not _lanjut and not (bool(_uom_settings.get("allow_override")) and _ovr
                                    and await has_permission(actor, "wms", "approve")):
                raise HTTPException(status_code=400, detail=(
                    f"{_variance['message']} Perbaiki data, atau lanjutkan dengan mengisi "
                    "alasan override (butuh izin & tercatat di audit)."))
            _variance["override_reason"] = _ovr
            _variance["overridden"] = True

        # ── FASE C (D-10/D-26/D-27) — pagar LOT (400 mode `block`) SEBELUM klaim ──────
        # Sesi 4 (2026-09): dulu pagar ini di bawah klaim → 400 meninggalkan `saga_lock`
        # dan percobaan ulang yang sudah benar ditolak 409 SAGA_IN_PROGRESS (bukti:
        # test_fase_c_lot_poc TEST 3). Klaim wajib SESUDAH semua validasi 400.
        from services import lot_service as _lots
        # FASE E-4 (E4.5) — ketatnya nomor lot juga per badan usaha.
        _lot_settings = await _lots.get_settings(str(task.get("entity_id") or ""))
        _diketik = (payload.supplier_lot if payload and not via_grn else "") or ""   # lewat Kedatangan isinya lot di surat jalan, bukan ketikan
        _supplier_lot = ((payload.supplier_lot if payload else "") or
                         task.get("supplier_lot") or
                         next((r.get("supplier_lot") for r in _scanned_rolls if r.get("supplier_lot")), "") or
                         "").strip()
        _shade_ref = ((payload.shade_ref if payload else "") or "").strip()
        _lot_warnings: List[str] = []
        _distinct_dye = list(dict.fromkeys(s["dye_lot"] for s in roll_specs))
        _lot_pemasok = _lots.lot_pemasok_per_celup(((s["dye_lot"], (s.get("existing") or {}).get("supplier_lot")) for s in roll_specs), _diketik, _supplier_lot)
        for _dl in _distinct_dye:
            try:
                _lot_warnings.extend(await _lots.guard_capture(_lot_pemasok[_dl], _dl, _lot_settings))
            except _lots.LotError as exc:
                if _lanjut:   # sudah lolos saat dimulai
                    continue
                # D-27 mode `block`: tolak dengan pesan yang bisa ditindak petugas gudang
                _roll = _lots.sebut_roll(s["existing"] for s in roll_specs if s.get("existing") and s["dye_lot"] == _dl)
                raise HTTPException(status_code=400, detail=f"{_roll + ': ' if _roll else ''}{exc} Isi Nomor lot supplier saat menekan Selesaikan Penerimaan"
                                    + (", atau batalkan roll itu lalu catat lagi beserta lotnya." if _roll else ".")) from exc

        # T-01 Opsi B (INV-ATOMIC-01) — klaim tugas SESUDAH semua validasi 400 dan
        # SEBELUM roll/mutasi/PO ditulis: dua klik "Selesaikan" bersamaan tidak boleh
        # melahirkan roll dobel. Kunci dicabut oleh tulisan status akhir di bawah.
        from services import atomic_claim as _saga
        for s in roll_specs:
            s.setdefault("roll_id", (s.get("existing") or {}).get("id") or new_id("roll"))
            s.setdefault("mov_id", new_id("mov"))
        _kunci = _lanjut or await _saga.claim(
            "wms_tasks", task_id, "inbound_complete", precondition={"status": {"$in": list(_its.allowed_from(_action))}},
            actor=actor["name"], niat={
                "terima_id": new_id("trm"), "isian": payload.model_dump() if payload else None, "via_grn": bool(via_grn),
                "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}, "qty": final_qty, "qc": qc_on_receipt,
                "roll": [{**{k: v for k, v in s.items() if k != "existing"}, "dipindai": bool(s.get("existing"))}
                         for s in roll_specs]})
        _terima_id = _kunci["saga_lock"]["niat"]["terima_id"]   # penanda "sudah dihitung" di PO
        _milik = {"id": task_id, "saga_lock.token": _kunci["saga_lock"]["token"]}

        # P0-5 — base HPP roll dari harga PO saat GR (per BASE unit). Landed cost
        # (Fase 5.4) menambah di atas base ini. Fallback: harga_pokok produk.
        _po_doc = None
        if task.get("po_id"):
            # PP-07 — harga dan dasar PPN-nya dibaca SESUDAH PO ditandai berubah: revisi yang dibuka sebelum ini kalah (CAS `updated_at`), dan
            # revisi yang dibuka sesudahnya melihat penerimaan ini sedang berjalan (`po_amendment_service._terapkan`).
            await db.purchase_orders.update_one({"id": task["po_id"]}, {"$set": {"updated_at": now_iso()}})
            _po_doc = safe_doc(await db.purchase_orders.find_one({"id": task["po_id"]}, {"_id": 0}))
        _po_unit_price = 0.0
        if _po_doc:
            # KN-A09 — HPP memakai harga NETO baris (line_total ÷ qty), bukan `price` bruto: diskon pembelian ikut
            # menurunkan nilai persediaan; diskon header PO dibagi proporsional ke tiap baris. PK-28 — hitungannya satu
            # fungsi bersama dengan nilai GR/IR yang dihapus faktur pemasok (`services/po_pricing.py`).
            from services.po_pricing import po_line_net_unit_price
            _po_unit_price = po_line_net_unit_price(_po_doc, product_id=task["product_id"])
        if _po_unit_price <= 0:
            _po_unit_price = float(product_doc.get("harga_pokok", 0) or 0)
        _total_base = round(sum(s["length_base"] for s in roll_specs), 4)
        if _po_unit_price > 0 and _total_base > 0:
            # total cost (task unit × harga) dibagi total base qty → HPP per base unit
            base_unit_cost = round((final_qty * _po_unit_price) / _total_base, 4)
        else:
            base_unit_cost = None

        # Granularitas D-10: 1 batch penerimaan × 1 dye lot = 1 dokumen `inventory_lots`
        # (satu lot menaungi banyak roll). Idempoten: menyelesaikan GR yang sama tidak
        # membuat lot ganda. Mode penegakan default `warn` → TIDAK memblokir gudang.
        _lot_by_dye: Dict[str, Dict[str, Any]] = {}
        for _dl in _distinct_dye:
            _lot_by_dye[_dl] = await _lots.resolve_or_create(
                product_id=task["product_id"], owner_entity_id=owner_entity_id,
                warehouse_id=task["warehouse_id"],
                lot_code=((payload.lot_number if payload else "") or
                          (task.get("lot") or "") if len(_distinct_dye) == 1 else ""),
                source="receiving",
                source_ref={"type": "wms_task", "id": task_id,
                            "number": task.get("po_number", "")},
                supplier_lot=_lot_pemasok[_dl], dye_lot=_dl,
                supplier_id=(po_doc or {}).get("supplier_id", ""),
                supplier_name=((po_doc or {}).get("supplier_name", "") or
                               task.get("supplier_name", "")),
                status=(_lot_settings.get("status_on_receipt", "karantina")
                        if qc_on_receipt else "released"),
                actor=actor.get("name", "System"))
        if _shade_ref:
            for _lt in _lot_by_dye.values():
                await _lots.patch_lot(_lt["id"], {"shade_ref": _shade_ref},
                                      actor.get("name", "System"))
        if _sj_missing_warning:
            _lot_warnings.append(_sj_missing_warning)
        _lot_warnings = list(dict.fromkeys(_lot_warnings))

        # FASE SL — CATATAN SELISIH vs PO (roll & qty): dibaca purchasing + finance.
        _exp_qty = float(task.get("expected_qty") or 0)
        _exp_rolls = task.get("expected_rolls")
        _diff_qty = round(final_qty - _exp_qty, 2) if _exp_qty > 0 else 0.0
        _diff_rolls = (len(roll_specs) - int(_exp_rolls)) if _exp_rolls not in (None, "", 0) else None
        _flagged_rolls = [s["existing"].get("roll_no") for s in roll_specs
                          if s.get("existing") and (s["existing"].get("label_variance") or {}).get("flagged")]
        _receipt_variance = {}
        if _diff_qty or _diff_rolls or _flagged_rolls:
            _receipt_variance = {
                "expected_qty": _exp_qty, "received_qty": final_qty, "diff_qty": _diff_qty,
                "diff_pct": round(_diff_qty / _exp_qty * 100, 2) if _exp_qty > 0 else None,
                "unit": gr_task_unit, "expected_rolls": _exp_rolls, "received_rolls": len(roll_specs),
                "diff_rolls": _diff_rolls, "label_variance_rolls": _flagged_rolls,
                "note": " · ".join(filter(None, [
                    (f"qty {'lebih' if _diff_qty > 0 else 'kurang'} {abs(_diff_qty):g} {gr_task_unit}" if _diff_qty else ""),
                    (f"roll {'lebih' if _diff_rolls > 0 else 'kurang'} {abs(_diff_rolls)}" if _diff_rolls else ""),
                    (f"{len(_flagged_rolls)} roll selisih label vs aktual" if _flagged_rolls else ""),
                ])), "po_number": task.get("po_number", ""), "task_id": task_id,
                "recorded_at": now_iso(), "recorded_by": actor["name"], "terima_id": _terima_id,
            }
            if task.get("po_id"):
                await db.purchase_orders.update_one(
                    {"id": task["po_id"], "receipt_variances.terima_id": {"$ne": _terima_id}},
                    {"$push": {"receipt_variances": _receipt_variance}})

        # INV-ROLL-01 — nomor dari sequence atomik bersama (dulu `count_documents()+1`,
        # yang menabrak nomor lama begitu ada roll di-consume/dihapus atau ber-prefix lain).
        from services.roll_service import next_roll_no as _next_roll_no
        is_multi = len(roll_specs) > 1
        # UAT 24 Okt (P9.3) — tahap awal mengikuti PERAN gudang penerima: gudang penerimaan (transit/penerimaan
        # pusat) → "received_transit"; gudang simpan murni → langsung "stored". Dulu selalu "received_transit"
        # sehingga roll di gudang simpan (WH-JKT) tercatat "di transit" selamanya.
        _stage0 = await _iqc.initial_journey_stage(task["warehouse_id"])
        for spec in roll_specs:
            spec_len = spec["length_base"]
            _lot_doc = _lot_by_dye.get(spec["dye_lot"]) or {}
            _ex = spec.get("existing") or {}
            # G7-T — roll yang sudah tertulis sebelum proses mati dipakai apa adanya (tanpa nomor roll baru).
            _sudah = (_ex if _ex.get("status") != "receiving" else None) if _ex else (
                await db.inventory_rolls.find_one({"id": spec["roll_id"]}, {"_id": 0}) if _lanjut else None)
            roll_doc = _sudah or {
                "id": spec["roll_id"],
                "product_id": task["product_id"],
                "owner_entity_id": owner_entity_id,
                "ownership_type": "internal",
                "consignor_ref": None,
                "warehouse_id": task["warehouse_id"],
                # FIX-3a (FLW-IN-08) — roll baru lahir TANPA bin; bin isian ditulis sesudahnya lewat evaluator
                # penempatan tunggal `place_roll` (struktur, aturan zona, kapasitas, pembekuan) — bukan teks bebas.
                "bin_id": _ex.get("bin_id") or None,
                "lot": _lot_doc.get("lot_number") or lot,
                "lot_id": _lot_doc.get("id") or "",
                "supplier_lot": _ex.get("supplier_lot") or _lot_pemasok[spec["dye_lot"]],
                "dye_lot": spec["dye_lot"],
                "batch": task.get("batch") or (lot.replace("LOT", "BATCH") if lot else ""),
                "roll_no": _ex.get("roll_no") or await _next_roll_no(),
                "length_initial": spec_len,
                "length_remaining": spec_len,
                "unit": gr_base_unit,
                "weight_kg": spec.get("weight_kg", 0.0),   # Fase 8 — catch-weight aktual roll
                "weight_unit": "kg",
                # FASE U (U6) — roll ber-yard yang JUGA ditimbang menyimpan ukuran kedua
                # di field yang sudah ada tapi belum pernah diisi. Kartu roll menampilkan
                # keduanya; tidak ada field kembar yang perlu disinkronkan.
                "secondary_measures": ({"kg": round(float(spec.get("weight_kg") or 0), 3)}
                                       if float(spec.get("weight_kg") or 0) > 0 else None),
                "grade": spec["grade"],
                "defects": spec["defects"],
                # Fase A · PS-02 — snapshot domain produk (INV-DOMAIN-05)
                **_dr.roll_domain_snapshot(product_doc),
                "status": roll_status,
                "qc_task_id": task_id if qc_on_receipt else None,
                "tracking_mode": "barcode",
                "earmarked_for": None,
                "location_type": "warehouse_bin",
                "reserved_ref": None,
                "unit_cost": base_unit_cost,
                "base_unit_cost": base_unit_cost,
                "landed_cost_total": 0.0,
                "landed_cost_refs": [],
                "acquired": {"via": "inbound", "ref_id": task.get("po_id") or task_id, "date": now_iso()},
                # ── Traceability asal barang (denormalisasi, S#2026-07-21) ──────
                "supplier_id": (_po_doc or {}).get("supplier_id", ""),
                "supplier_name": (_po_doc or {}).get("supplier_name", "") or task.get("supplier_name", ""),
                "po_id": task.get("po_id") or "",
                "po_number": task.get("po_number", ""),
                "grn_task_id": task_id,
                # LN-014 — nomor SJ supplier ikut di roll (label & detail lot tanpa menelusur)
                "supplier_dn_number": ((payload.supplier_dn or "").strip() if payload else "")
                                      or task.get("supplier_dn_number", ""),
                "received_date": now_iso(),
                "vendor_bill_id": "",          # diisi saat Vendor Bill di-posting
                "supplier_invoice_no": "",     # diisi saat Vendor Bill di-posting
                # FIX-3a (B3b INP-01) — isian "Roll ID" bukan tag RFID (tag lewat encode/`/inbound/rolls/{id}/tag`);
                # nilainya disimpan sebagai nomor roll supplier (dipakai pencocokan & cegah terima ganda).
                "rfid_tag_id": None,
                **({"supplier_roll_no": str(task.get("roll_id")).strip()}
                   if (task.get("roll_id") and not is_multi and not _ex) else {}),
                # FIX-6 (keputusan pemilik 10 Nov) — penanda "minta inspeksi" (baris PO / saat penerimaan) → roll;
                # dibaca `putaway_draft_service.inspection_requested` → draf PA ke gedung inspeksi.
                **({"inspection_request": task["inspection_request"]}
                   if (task.get("inspection_request") or {}).get("requested") else {}),
                "is_remnant": False,
                # FASE R0 — journey (jejak fisik, terpisah dari status bucket stok)
                "journey": {"stage": _stage0, "routing": "store",
                            "updated_at": now_iso()},
                "created_at": now_iso(), "updated_at": now_iso(),
                "created_by": actor.get("id") or "system", "created_by_name": actor["name"],
            }
            if _sudah:
                pass
            elif _ex:
                # FASE SL — finalkan roll hasil scan: identitas supplier/deklarasi/alias TETAP,
                # hanya field stok (status, lot, HPP, jejak) yang ditulis.
                _keep = {"id", "roll_no", "created_at", "created_by", "created_by_name", "rfid_tag_id",
                         "tracking_mode", "received_date", "acquired"}
                _final = {k: v for k, v in roll_doc.items() if k not in _keep}
                _final["journey"] = {"stage": _stage0, "routing": "store", "updated_at": now_iso()}
                # FIX-10 (SSOT-1) — `receiving → karantina/tersedia` lewat roll_state: CAS status pindai (dulu `{id}`
                # saja) + jejak status roll; saldo segmen dibangun ulang sesudah semua roll (di bawah).
                from services import roll_state as _rs
                _st = _final.pop("status")
                _final.pop("updated_at", None)
                if not await _rs.transition(_ex["id"], _st, from_="receiving", actor=actor["name"],
                                            reason="penerimaan diposting" + (" — menunggu QC" if qc_on_receipt else ""),
                                            action="inbound_post", ref={"type": "wms_task", "id": task_id,
                                                                        "no": task.get("po_number", "")},
                                            extra_set=_final, rebuild=False):
                    raise HTTPException(status_code=409, detail=(
                        f"Roll {_ex.get('roll_no') or _ex['id']} berubah bersamaan (bukan lagi 'sedang diterima') — "
                        "muat ulang lalu selesaikan lagi."))
                roll_doc = {**_ex, **_final, "status": _st}
            else:
                from services import roll_state as _rs
                _rs.assert_known(roll_doc["status"])   # FIX-10 — status lahir roll wajib dikenal
                roll_doc["status_history"] = [_rs.history_entry(
                    roll_doc["status"], "", reason="penerimaan diposting", actor=actor["name"], action="inbound_post",
                    ref={"type": "wms_task", "id": task_id, "no": task.get("po_number", "")})]
                await db.inventory_rolls.insert_one(dict(roll_doc))
            _created_rolls.append({"id": roll_doc["id"], "roll_no": roll_doc.get("roll_no"), "length": roll_doc.get("length_initial"),
                                   "unit": roll_doc.get("unit"), "grade": roll_doc.get("grade"), "lot": roll_doc.get("lot"), "dye_lot": roll_doc.get("dye_lot"),
                                   "sku": (product_doc or {}).get("sku", "")})   # KODE Task 7 — label: grade lewat kode

            # Log movement (owner-scoped, link roll)
            await db.inventory_movements.update_one({"id": spec["mov_id"]}, {"$setOnInsert": {
                "id": spec["mov_id"],
                "product_id": task["product_id"],
                "warehouse_id": task["warehouse_id"],
                "owner_entity_id": owner_entity_id,
                "movement_type": "inbound_receiving",
                "quantity": spec_len,
                "unit": gr_base_unit,
                # FASE U — satu baris mutasi = SATU roll fisik. Dicatat eksplisit supaya
                # kartu stok bisa menyebut dua satuan tanpa menghitung ulang dari mana pun.
                "qty_rolls": 1,
                "weight_kg": spec.get("weight_kg", 0.0),   # Fase 8 — catch-weight
                "batch": task.get("batch", ""),
                "lot": _lot_doc.get("lot_number") or lot,
                "lot_id": _lot_doc.get("id") or "",
                "roll_id": roll_doc["id"],
                "source_document": f"PO_{task.get('po_number', '')}",
                "timestamp": now_iso()
            }}, upsert=True)

        # FIX-3a (FLW-IN-08/INP-01) — bin isian penerimaan -> evaluator penempatan tunggal per roll baru. Ditolak aturan
        # (mis. roll karantina hanya ke area QC, bin penuh) -> roll tetap tanpa bin (antrean Penempatan Rak) + peringatan.
        if _task_bin:
            from services.location_service import place_roll as _place_roll
            from services import placement_rules as _pr
            _wh_doc = await db.warehouses.find_one({"id": task["warehouse_id"]}, {"_id": 0}) or {}
            _node = _pr.resolve_bin(_wh_doc, _task_bin["id"])
            for _cr in _created_rolls:
                _rdoc = await db.inventory_rolls.find_one({"id": _cr["id"]}, {"_id": 0}) or {}
                if not _node or _rdoc.get("bin_id"):
                    continue
                try:
                    _pl = await _place_roll(_rdoc, _wh_doc, _node, actor=actor, cas={"status": _rdoc.get("status")})
                    _cr["bin_code"] = _pl.get("bin_code")
                except HTTPException as exc:
                    _d = exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message", "")
                    _place_warnings.append(f"Roll {_cr.get('roll_no')} belum ditempatkan di bin {_task_bin['code']}: {_d}")

        # FASE U — jumlah roll yang BENAR-BENAR dibuat (bukan diketik ulang petugas):
        # tersimpan di tugas penerimaan, lalu diakumulasi ke baris PO sebagai turunan.
        # `$inc` TIDAK dipakai di sini: `qty_rolls` sengaja lahir `None` ("belum ada roll
        # yang diterima" ≠ "0 roll"), dan `$inc` pada `None` ditolak MongoDB. Jadi nilai
        # sebelumnya dibaca lalu ditulis — tetap akumulatif untuk penerimaan bertahap.
        _rolls_made = len(roll_specs)
        _fresh = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0, "qty_rolls": 1}) or {}
        await db.wms_tasks.update_one(
            {**_milik, "saga_lock.langkah.qty_rolls": {"$exists": False}},   # G7-T — sekali, ditandai di tulisan yang sama
            {"$set": {"qty_rolls": int(_fresh.get("qty_rolls") or 0) + _rolls_made,
                      "saga_lock.langkah.qty_rolls": _rolls_made, "updated_at": now_iso()}})

        # Update PO item received_qty (akumulatif) + status
        if task.get("po_id"):
            # KN-D01 — jangan menghidupkan kembali PO terminal (cancelled/closed_short/
            # completed) menjadi 'receiving'; received_qty tetap dicatat, status hanya
            # bergeser bila PO memang masih terbuka (recompute_po_status menutupnya lagi).
            # G1-H — PO yang menunggu persetujuan juga tidak dipindah: barangnya tercatat, persetujuannya tetap berjalan.
            _PO_DIAM = ["cancelled", "closed_short", "completed", "rejected", "waiting_approval"]
            # G7-T — `terima_ids`: penerimaan ini sudah ditambahkan ke PO (ditulis bersama `$inc`-nya).
            _po_pred = {"id": task["po_id"], "items.product_id": task["product_id"], "terima_ids": {"$ne": _terima_id}}
            _tandai = {"$addToSet": {"terima_ids": _terima_id}}
            _res = await pintu_status.tulis("purchase_orders",
                # G7-T3 — yang sudah "sedang diterima"/"sebagian" tidak ditulis mundur lalu maju lagi: riwayatnya satu baris.
                {**_po_pred, "status": {"$nin": [*_PO_DIAM, "receiving", "partial"]}},
                {
                    **_tandai, "$inc": {"items.$.received_qty": final_qty},
                    "$set": {
                        "status": "receiving",
                        "last_received_at": now_iso(),
                        "updated_at": now_iso()
                    }
                }, aktor=actor
            )
            if _res.matched_count == 0:
                await db.purchase_orders.update_one(
                    _po_pred,
                    {**_tandai, "$inc": {"items.$.received_qty": final_qty},
                     "$set": {"last_received_at": now_iso(), "updated_at": now_iso()}})
            # FASE U — "berapa roll sudah diterima" = TURUNAN dari roll yang lahir.
            # Ditulis dengan $set (bukan $inc) karena nilai awalnya `None` — lihat alasan
            # di atas. Papan PO & layar PO memakainya tanpa menghitung ulang.
            _po_fresh = await db.purchase_orders.find_one(
                {"id": task["po_id"]}, {"_id": 0, "items": 1}) or {}
            for _ix, _it in enumerate(_po_fresh.get("items", [])):
                if _it.get("product_id") == task["product_id"]:
                    await db.purchase_orders.update_one(
                        {"id": task["po_id"], "terima_roll_ids": {"$ne": _terima_id}},
                        {"$addToSet": {"terima_roll_ids": _terima_id}, "$set": {f"items.{_ix}.received_rolls":
                                  int(_it.get("received_rolls") or 0) + _rolls_made}})
                    break

            # Depth 1A — hitung ulang status PO (partial/completed) dari received_qty
            from routers.purchase_orders import recompute_po_status
            await recompute_po_status(task["po_id"])

        # Rebuild proyeksi balance segmen (jaga invarian balance == Σ rolls)
        await rebuild_balance(task["product_id"], task["warehouse_id"], owner_entity_id)

        # Gelombang 1 F-3 — GR → GL: Dr Persediaan / Cr GR-IR (best-effort, idempotent per task).
        _gr_value = round(final_qty * _po_unit_price, 2) if _po_unit_price > 0 else 0.0
        if _gr_value > 0:
            # IX-14 — status posting finansial DISIMPAN di tugas (terpisah dari finalitas fisik);
            # GRN tidak boleh closed selama gl_posting.status == failed (lihat goods_receipt_close).
            _glp = {"amount": _gr_value, "entity_id": owner_entity_id,
                    "label": task.get("po_number", "") or task_id, "at": now_iso()}
            try:
                from services import gl_service
                _je = await gl_service.post_goods_receipt(
                    task_id=task_id, entity_id=owner_entity_id, amount=_gr_value, label=_glp["label"],
                    po_id=task.get("po_id") or "")   # PK-28 — `ref.po_id` (sisa GR/IR per PO)
                _glp.update({"status": "posted", "je_id": (_je or {}).get("id", ""), "error": ""})
            except Exception as exc:  # noqa: BLE001
                import logging
                logging.getLogger(__name__).error("Gagal posting GL GR task %s: %s", task_id, exc)
                _glp.update({"status": "failed", "error": str(exc)[:300]})
            await db.wms_tasks.update_one({"id": task_id}, {"$set": {"gl_posting": _glp}})

        # AUTO-FULFILL backorder hanya bila stok LANGSUNG available (QC non-aktif).
        # Bila qc_on_receipt: barang di karantina → tunggu keputusan QC accept (qc_service).
        if not qc_on_receipt and _created_rolls:
            # KODE Task 7 (P-13) — QC kedatangan mati: roll terhitung ber-grade lain dari grade kode produknya PINDAH ke
            # varian grade-nya sebelum isi ulang backorder (mode kait). QC aktif → saat keputusan QC (`qc_service`).
            from services import grade_variant_service as _gvs
            _gv = await _gvs.selaraskan_roll([r["id"] for r in _created_rolls], actor=actor,
                                             reason=f"Penerimaan {task.get('po_number') or task_id}", source="grn")
            _pindah = {v["roll_id"]: v for v in _gv["pindah"]}
            for _cr in _created_rolls:   # label roll baru (HP gudang) mencetak kode varian yang benar
                if _cr["id"] in _pindah:
                    _cr.update(sku=_pindah[_cr["id"]]["kode_baru"], grade_kode=_pindah[_cr["id"]]["grade"])
            for _pid in sorted({v["product_id"] for v in _gv["pindah"]}):
                await auto_fulfill_backorders(_pid, owner_entity_id)
        if not qc_on_receipt:
            await auto_fulfill_backorders(task["product_id"], owner_entity_id)

        # FASE C — hitung ulang agregat lot (turunan roll, bukan $inc) + simpan jejak
        # lot pada tugas GR agar layar penerimaan & QC bisa menampilkannya.
        await _lots.recompute_many([l["id"] for l in _lot_by_dye.values()])
        _sj = ((payload.supplier_dn or "").strip() if payload else "") or task.get("supplier_dn_number", "")
        if _sj and _lot_by_dye:
            await db.inventory_lots.update_many({"id": {"$in": [l["id"] for l in _lot_by_dye.values()]}},
                                                {"$addToSet": {"supplier_dn_numbers": _sj}})
        _lot_summary = [{"id": l["id"], "lot_number": l["lot_number"],
                         "dye_lot": l.get("dye_lot", "")} for l in _lot_by_dye.values()]
        await db.wms_tasks.update_one({"id": task_id}, {"$set": {
            "lot_ids": [l["id"] for l in _lot_by_dye.values()],
            "lot_numbers": [l["lot_number"] for l in _lot_by_dye.values()],
            "supplier_lot": _supplier_lot,
            "lot_warnings": _lot_warnings,
            "updated_at": now_iso()}})
    
    # G7-T — kuncinya baru dilepas sesudah SPK inspeksi / draf penempatan lahir (`finally` di bawah).
    updated_task = await db.wms_tasks.find_one({"id": task_id}, {"_id": 0}) if langkah.get("selesai") else \
        await pintu_status.ambil("wms_tasks",
        _milik,
        {"$set": {
            "saga_lock.langkah.selesai": True,
            "status": next_stage,
            "updated_at": now_iso(),
            # FASE B (D-07) — jejak konversi + hasil cek toleransi tersimpan di tugas GR
            **({"uom_trail": _uom_trail} if _uom_trail else {}),
            **({"conversion_variance": _variance,
                "needs_review": _variance.get("level") in ("warn", "block")}
               if _variance else {}),
            **({"qc_status": "pending", "quarantine_qty": final_qty} if qc_on_receipt else {}),
            **({"supplier_dn_number": payload.supplier_dn.strip()}
               if (payload and payload.supplier_dn and payload.supplier_dn.strip()) else {}),
            "supplier_dn_missing": bool(_sj_missing_warning),
            **({"receipt_variance": _receipt_variance, "needs_review": True} if _receipt_variance else {}),
        },
           # FIX-3a (B2a STM-IN-07) — jejak status seragam (bentuk SSOT `status_history`).
           "$push": {"status_history": _its.history_entry(next_stage, actor["name"], _action)}},
        aktor=actor
    )
    if not updated_task:
        raise HTTPException(status_code=409, detail="Penerimaan ini sudah diteruskan proses lain. Muat ulang.")
    
    await audit(actor["name"], "inbound_completed", "wms_task", task_id, {
        "final_qty": final_qty,
        "status": next_stage,
        "uom_trail": _uom_trail or None,
        "conversion_variance": _variance or None,
    })
    if _variance.get("level") in ("warn", "block"):
        await audit(actor["name"], "uom_variance_flagged", "wms_task", task_id, _variance,
                    "Fase B — selisih konversi vs timbang/ukur aktual di luar toleransi")

    # PS-21 — notifikasi "barang PO datang" SEKETIKA (job po_arrival = jaring pengaman;
    # dedupe harian mencegah pesan dobel). Best-effort: tidak boleh menggagalkan GR.
    try:
        from services import alert_ops_service as _ops
        await _ops.notify_po_arrival({**(updated_task or {}), "received_qty": final_qty})
    except Exception as exc:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).warning("PS-21 notifikasi po_arrival gagal: %s", exc)

    out = {k: v for k, v in (safe_doc(updated_task) or {}).items() if k != "saga_lock"}
    out["created_rolls"] = _created_rolls   # label roll baru (HP gudang) — nomor, panjang, grade, lot
    if _receipt_variance:
        out["receipt_variance"] = _receipt_variance
    # FASE I — SPK INSPEKSI LAHIR OTOMATIS begitu barang masuk antrean QC (user story
    # I.1: kepala gudang hanya menugaskan petugas, tidak membuat dokumen dari nol).
    # Idempotent (`ensure_for_qc_task` memeriksa `task_id`), jadi penyelesaian ulang
    # tidak melahirkan SPK kedua atas barang yang sama. Kegagalannya DICATAT dan
    # ikut terlihat sebagai temuan `INV-QC-02` (tugas qc_pending tanpa SPK) — bukan
    # ditelan diam-diam, karena "diam" pada langkah otomatis adalah kelas cacat yang
    # paling mahal di repo ini.
    try:
        if next_stage == "qc_pending":
            out.update(await _iqc.ensure_inspection(out, actor))
        elif _created_rolls:   # PREP-C (K-GDG-10) — GRN tanpa QC: barang langsung tersedia → draf Putaway Order otomatis
            out["putaway_draft"] = await _iqc.auto_draft_after_release(
                [r["id"] for r in _created_rolls], {"type": "grn", "id": task_id, "number": task.get("po_number", "")},
                actor.get("name", ""))
    finally:   # INV-ATOMIC-01 — klaim dicabut
        await _saga.release("wms_tasks", task_id, _kunci["saga_lock"]["token"])
    from services.alokasi_pesanan import kedatangan_berubah   # G5-B — jumlah yang tiba bisa berbeda dari yang dipesan
    await kedatangan_berubah({"id": task.get("po_id") or task.get("mko_id") or "", "entity_id": owner_entity_id}, task["product_id"])
    # FASE C — kembalikan lot yang terbentuk + peringatan kelengkapan (mode `warn`)
    if next_stage in ("completed", "qc_pending"):
        out["lots"] = _lot_summary
        out["lot_warnings"] = _lot_warnings
    if _place_warnings:
        out["placement_warnings"] = _place_warnings
    return out


async def lanjutkan_terima(doc: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (UANG-05) — teruskan penerimaan yang prosesnya mati (kunci `inbound_complete` terhenti)."""
    from services import niat as _niat
    lk = await _niat.ambil_kunci("wms_tasks", doc, "inbound_complete")
    n = lk["saga_lock"]["niat"]
    try:
        return await complete_task(doc["id"], GRCompletePayload(**n["isian"]) if n["isian"] is not None else None,
                                   {**actor, **{k: v for k, v in n["pelaku"].items() if v}},
                                   via_grn={"lanjut": True} if n["via_grn"] else None, _lanjut=lk)
    except Exception as exc:
        from services import atomic_claim as _saga
        await _saga.mark_failed("wms_tasks", doc["id"], getattr(exc, "detail", None) or exc)
        raise
