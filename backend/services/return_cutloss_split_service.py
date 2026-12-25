"""CUT-01..05 — pemecahan fisik roll cutloss setelah QC: potongan baik / BS / dibuang.

Owner 2026-10-19D: yang memilih BS/Dibuang = pemegang izin `sales_return.treat_cutloss` (PR-T2; bawaan admin, manajer,
MD, MD Quality — dulu daftar peran `returns.cutloss_treatment_roles`);
BS dicatat per satuan dasar (kg/yard), bukan per roll, nilai = HPP proporsional (CUT-03); dipecah setelah QC
selesai (CUT-04); potongan baik dikirim balik dengan Surat Jalan baru yang merujuk SJ & SO asal (CUT-05).

RQC-T8 (retur pemeriksaan dua tahap `flow="qc2"`, spec §5.5(7)(c)) — `execute(..., good_to_stock=True)` dipanggil HANYA
dari "Terapkan nasib" (`return_qc2_nasib`, entri cutloss sintetis `source="qc2"`): potongan baik MASUK STOK
(`available`, grade QC = `good_grade` entri; bukan `hold`/kirim balik), potongan BS `available` grade BS; tiap potongan
yang masuk stok diturunkan nilainya lewat `return_grade_impairment.record` bila grade-nya di bawah grade saat dijual
(`sold_grade` entri → BS / grade QC), potongan dibuang = jalur lama. Grade
ditulis dengan semantik pelepasan karantina (`grade_source="quarantine_release"`, tanpa `grade_service.set_roll_grade`).
Status retur qc2 yang boleh dipecah = status uang selesai (`SPLIT_STATUSES_QC2`). Jurnal (potongan dibuang, reklas BS)
dan penurunan nilai potongan qc2 ditulis SESUDAH semua potongan tertulis dan pecah `done` (`post_split_values`,
idempoten — gagal di tengah diulang tanpa pecah ulang). Retur lama: perilaku persis seperti sebelumnya (bawaan
`good_to_stock=False`); retur qc2 lewat pintu lama (`good_to_stock=False`) ditolak.

G7-T2 — rencana potongannya (id roll anak, potret induk) tersimpan di `cutloss[].split` berstatus `proses` SEBELUM induknya
dipendekkan, dan tiap langkah aman diulang di bawah kunci returnya: server yang mati di tengah diteruskan dari rencana itu.
"""
from typing import Any, Dict, List

from core_utils import new_id, now_iso
from db import db
from services import atomic_claim as _saga
from services import gl_service
from services import niat as _niat
from services import return_intake_service as _ri
from services import return_state as _st
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
from services.adaptasi_service import penyesuaian_tanpa_jurnal
from services.doc_events import catat_dibuat
from services.return_intake_service import catat_mutasi as _catat_mutasi
from services.roll_service import PHYSICAL_ROLL_STATUSES, lahirkan_potongan, rebuild_balance, to_base_qty

TREATMENTS = {"bs": "Masuk stok BS", "dispose": "Dibuang"}
# UAT 23 Okt — pecah roll juga sesudah retur diselesaikan Nego: kerja fisik MD boleh menyusul keputusan uang.
SPLIT_STATUSES = ("inspected", "nego_settled", "settled")
# RQC-T8 — retur qc2: uang pelanggan sudah diproses Finance sebelum QC (roll bernilai sejak nota kredit).
SPLIT_STATUSES_QC2 = tuple(sorted(_st.SETTLED_STATES))
PESAN_QC2_PINTU_LAMA = ("Retur pemeriksaan dua tahap: potong bagian cacat lewat Terapkan nasib di panel Nasib barang "
                        "(potongan baik masuk stok).")
PESAN_SEDANG_DIPECAH = "Roll ini sedang dipecah. Tunggu sebentar lalu muat ulang."
AKSI_PECAH, AKSI_SJ = "sales_return_cutloss_split", "sales_return_cutloss_sj"
EPS = 0.001
#: G1-I — jurnal pecah yang hanya persediaan lawan beban/persediaan BS; PT mode adaptasi tidak menulisnya. Masuk gudang
#: (persediaan / HPP) dan kirim balik membalik nilai penjualan, jadi tetap berjurnal.
PENYESUAIAN = ("retur.cutloss_dibuang", "retur.cutloss_bs")


def _is_qc2(ret: Dict[str, Any]) -> bool:
    from services.return_qc2_flow import is_qc2
    return is_qc2(ret)


async def assert_can_choose(actor: Dict[str, Any], entity_id: str) -> None:
    """PR-T2 — izin `sales_return.treat_cutloss` (`entity_id` dipertahankan untuk pemanggil; izin berlaku semua PT)."""
    from dependencies import has_permission
    if await has_permission(actor, "sales_return", "treat_cutloss"):
        return
    raise PermissionError("Anda belum punya akses untuk memilih potongan cacat masuk BS atau dibuang. Minta Admin "
                          "menambahkan akses 'Pesanan Penjualan'.")


def _entry(ret: Dict[str, Any], ctl_id: str) -> Dict[str, Any]:
    e = next((c for c in ret.get("cutloss") or [] if c.get("id") == ctl_id), None)
    if not e:
        raise LookupError("Catatan cutloss tidak ditemukan")
    return e


async def _to_roll_unit(prod: Dict[str, Any], roll: Dict[str, Any], yards: float) -> float:
    unit = (roll.get("unit") or prod.get("base_unit") or "yard").lower()
    if unit == "yard":
        return round(yards, 4)
    return round(await to_base_qty(prod, yards, "yard"), 4)


async def _plan(ret: Dict[str, Any], e: Dict[str, Any], good_to_stock: bool = False) -> Dict[str, Any]:
    if ret.get("status") not in (SPLIT_STATUSES_QC2 if _is_qc2(ret) else SPLIT_STATUSES):
        raise ValueError("Roll dipecah setelah QC selesai (status retur: inspeksi selesai).")
    if not e.get("roll_id"):
        raise ValueError("Cutloss tanpa roll di gudang (customer menyimpan kain) tidak memecah roll.")
    if e.get("treatment") not in TREATMENTS:
        raise ValueError("Pilih perlakuan potongan cacat dulu: Masuk stok BS atau Dibuang.")
    roll = await db.inventory_rolls.find_one({"id": e["roll_id"]}, {"_id": 0})
    if roll and roll.get("status") == "delivered" and not _received_at(ret, roll["id"]):
        raise ValueError("Roll belum diterima gudang — scan Terima/Tiba di panel Perjalanan Retur dulu.")
    if not roll or (roll.get("status") not in PHYSICAL_ROLL_STATUSES and not _received_at(ret, roll["id"])):
        raise ValueError("Roll tidak ada di gudang — tidak bisa dipecah.")
    prod = await db.products.find_one({"id": roll["product_id"]}, {"_id": 0}) or {}
    length = float(roll.get("length_remaining") or 0)
    if e.get("defect_from") is not None and e.get("defect_to") is not None:
        f, t = await _to_roll_unit(prod, roll, e["defect_from"]), await _to_roll_unit(prod, roll, e["defect_to"])
    else:
        t, f = length, max(0.0, length - await _to_roll_unit(prod, roll, e["defect_yard"]))
    if not (0 <= f < t <= length + EPS):
        raise ValueError(f"Posisi cacat di luar panjang roll ({length:g} {roll.get('unit', '')}).")
    t = min(t, length)
    cost = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
    pieces = []
    # RQC-T8 — potongan baik retur qc2 masuk stok dengan grade QC (`good_grade` entri sintetis), bukan dikirim balik.
    good_treat, good_label = ("stock", "Baik — masuk stok") if good_to_stock else (
        "return_customer", "Baik — kirim balik ke customer")
    good_grade = (e.get("good_grade") if good_to_stock else "") or roll.get("grade") or ""
    for kind, a, b in (("good", 0.0, f), ("defect", f, t), ("good", t, length)):
        q = round(b - a, 4)
        if q > EPS:
            treat = e["treatment"] if kind == "defect" else good_treat
            pieces.append({"kind": kind, "treatment": treat, "from": round(a, 2), "to": round(b, 2), "qty": q,
                           "unit": roll.get("unit", ""), "grade": "BS" if kind == "defect" else good_grade,
                           "value": round(q * cost, 2),
                           "label": good_label if kind == "good" else TREATMENTS[e["treatment"]]})
    summary = " · ".join(f"{p['qty']:g} {p['unit']} {'baik' if p['kind'] == 'good' else TREATMENTS[p['treatment']].lower()}" for p in pieces)
    return {"roll": roll, "pieces": pieces, "summary": summary, "unit_cost": cost}


def _received_at(ret: Dict[str, Any], roll_id: str) -> str:
    """Gudang tempat roll retur discan Terima/Tiba (Perjalanan Retur); kosong = belum di gudang."""
    from services.return_journey_service import physical_warehouse
    return physical_warehouse(ret, roll_id)


async def _intake(ret: Dict[str, Any], e: Dict[str, Any], roll: Dict[str, Any]) -> None:
    """UAT 23 Okt — roll cutloss yang SUDAH diterima gudang lewat Perjalanan Retur masih berstatus `delivered`
    (milik pelanggan: penyelesaian Nego tidak me-restock), sehingga dulu tidak pernah bisa dipecah. Sebelum dipecah,
    roll masuk gudang di lokasi fisik hasil scan (status hold) dan nilainya kembali ke persediaan:
    Dr Persediaan / Cr HPP (qty × biaya roll). Jurnal pecah yang sudah ada lalu tepat: potongan baik dikirim balik
    (Dr HPP / Cr Persediaan → netto nol), potongan BS tetap di persediaan (HPP qty cacat dibalik), potongan dibuang
    (netto Dr Beban cutloss dibuang / Cr HPP)."""
    masuk = roll.get("cutloss_intake") or {}
    if roll.get("status") != "delivered" and masuk.get("ctl_id") != e["id"]:
        return
    wh = masuk["warehouse_id"] if masuk.get("ctl_id") == e["id"] else _received_at(ret, roll["id"])
    entity = roll.get("owner_entity_id") or ret.get("entity_id", "")
    qty = float(roll.get("length_remaining") or 0)
    cost = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
    value = round(qty * cost, 2)
    claim = masuk.get("ctl_id") == e["id"] or await _rs.transition(   # sudah masuk sebelum prosesnya mati: tinggal catatannya
        roll["id"], "hold", from_="delivered", action="cutloss_intake",
        reason=f"roll cutloss retur {ret.get('number', '')} masuk gudang untuk dipecah",
        ref={"type": "sales_return", "id": ret["id"], "no": ret.get("number", "")},
        extra_set={"warehouse_id": wh, "cutloss_intake": {"return_id": ret["id"], "ctl_id": e["id"], "warehouse_id": wh,
                                                          "qty": qty, "value": value, "at": now_iso()}},
        rebuild=False, return_doc=True)   # saldo segmen dibangun ulang sesudah pecah (execute)
    if not claim:
        raise ValueError("Roll sedang diubah proses lain — muat ulang.")
    await _catat_mutasi({
        "product_id": roll["product_id"], "warehouse_id": wh, "owner_entity_id": entity,
        "type": "return_cutloss_intake", "movement_type": "return_cutloss_intake", "direction": "in",
        "quantity": qty, "unit": roll.get("unit", ""), "roll_id": roll["id"], "qty_rolls": 1, "ref_type": "sales_return",
        "ref_id": ret["id"], "source_document": ret["id"], "timestamp": now_iso(),
        "notes": f"Roll cutloss masuk gudang untuk dipecah (retur {ret.get('number', '')})"}, (e["id"], roll["id"], "masuk"))
    if value > 0:
        await _post_once(("persediaan.persediaan", "persediaan.hpp"), value, f"{e['id']}:{roll['id']}:intake", entity,
                         f"Roll cutloss masuk gudang · retur {ret.get('number', '')} · {roll.get('roll_no', '')}", False)


async def preview(ret: Dict[str, Any], ctl_id: str) -> Dict[str, Any]:
    e = _entry(ret, ctl_id)
    if (e.get("split") or {}).get("status") == "proses":
        raise ValueError(PESAN_SEDANG_DIPECAH)
    p = await _plan(ret, e, e.get("source") == "qc2")   # RQC-T8 — entri nasib qc2: potongan baik masuk stok
    return {"roll_no": p["roll"].get("roll_no", ""), "length": p["roll"].get("length_remaining"),
            "pieces": p["pieces"], "summary": p["summary"]}


def _child(parent: Dict[str, Any], piece: Dict[str, Any], ret: Dict[str, Any], status: str, ctl_id: str) -> Dict[str, Any]:
    c = {**parent, "id": piece["roll_id"], "length": piece["qty"], "length_initial": piece["qty"],
         "length_remaining": piece["qty"], "grade": piece["grade"], "status": status, "updated_at": now_iso(),
         "created_at": now_iso(), "cutloss_piece": {"return_id": ret["id"], "ctl_id": ctl_id, "kind": piece["kind"],
                                                    "treatment": piece["treatment"], "from": piece["from"], "to": piece["to"]}}
    for k in ("return_history", "acquired_history", "return_restore", "cutloss_split_lock"):
        c.pop(k, None)
    return c


async def _post(lines_keys: List[tuple], amount: float, sid: str, entity: str, label: str,
                tanpa: bool = False) -> Dict[str, Any]:
    (dr, cr) = lines_keys
    if dr in PENYESUAIAN and tanpa:   # G1-I — PT mode adaptasi (keputusan tersimpan di `split.tanpa_jurnal`)
        return {}
    return await gl_service._insert_entry(
        lines=[{"account_key": dr, "debit": amount, "credit": 0.0, "description": label},
               {"account_key": cr, "debit": 0.0, "credit": amount, "description": label}],
        description=label, date=now_iso(), source_type="return_cutloss", source_id=sid, entity_id=entity,
        created_by="system", source_label=label)


def _piece_status(pc: Dict[str, Any]) -> str:
    """Potongan BS dan potongan baik yang masuk stok (RQC-T8) → `available`; potongan lain → `hold` (kirim balik /
    dibuang)."""
    return "available" if pc["treatment"] in ("bs", "stock") else "hold"


def _release_fields(parent: Dict[str, Any], pc: Dict[str, Any], actor: str, now: str) -> Dict[str, Any]:
    """RQC-T8 — potongan qc2 yang masuk stok: field pelepasan karantina (semantik `release_quarantine`, sumber grade
    `quarantine_release`) — tanpa `grade_service.set_roll_grade`."""
    out = {"qc_status": "released", "released_by": actor, "released_at": now, "grade_source": "quarantine_release",
           "grade_updated_at": now}
    if pc["grade"] != (parent.get("grade") or ""):
        out.update(regraded_from=parent.get("grade") or "", regraded_at=now)
    return out


def _grade_entry(parent: Dict[str, Any], pc: Dict[str, Any], num: str, actor: str) -> Any:
    if pc["grade"] == (parent.get("grade") or ""):
        return None
    from services import grade_service
    return grade_service.history_entry(parent.get("grade") or "", pc["grade"], "quarantine_release",
                                       f"Nasib QC retur {num}: potong bagian cacat", {"name": actor},
                                       {"roll_no": parent.get("roll_no", "")})


async def _impair_piece(ret: Dict[str, Any], e: Dict[str, Any], doc: Dict[str, Any], pc: Dict[str, Any],
                        actor: str, tanpa: bool) -> float:
    """RQC-T8 — potongan retur qc2 yang masuk stok (BS, atau potongan baik bila grade QC-nya di bawah grade jual):
    penurunan nilai grade saat dijual (`sold_grade` entri) → grade potongan lewat `return_grade_impairment.record`
    (faktor `returns.grade_price_factors`, dibatasi nilai buku; grade tidak turun → tanpa jurnal). → nominal."""
    from services import return_grade_impairment as _rgi
    sold = e.get("sold_grade") or "A"
    if sold == pc["grade"]:
        return 0.0
    imp = await _rgi.record(ret, {**doc, "length_remaining": pc["qty"]}, sold, pc["grade"], actor, tanpa=tanpa)
    pc["impairment_amount"] = float((imp or {}).get("amount") or 0)
    return pc["impairment_amount"]


async def execute(ret: Dict[str, Any], ctl_id: str, actor: Dict[str, Any],
                  good_to_stock: bool = False) -> Dict[str, Any]:
    """Pintu pecah roll. `good_to_stock` (nasib retur qc2) berjalan di bawah kunci returnya yang sudah dipegang pemanggil."""
    e = _entry(ret, ctl_id)
    if (e.get("split") or {}).get("status") == "done" and not good_to_stock:
        raise ValueError("Roll cutloss ini sudah dipecah.")
    if _is_qc2(ret) and not good_to_stock:   # RQC-T8 — retur qc2 dipotong lewat Terapkan nasib saja
        raise ValueError(PESAN_QC2_PINTU_LAMA)
    await assert_can_choose(actor, ret.get("entity_id", ""))
    if good_to_stock:
        return await _pecah(ret, ctl_id, actor, True)
    if not e.get("split"):
        await _plan(ret, e)   # ditolak aturan sebelum returnya dikunci
    kunci = await _saga.claim("sales_returns", ret["id"], AKSI_PECAH, precondition={"status": ret["status"]}, actor=actor.get("name", ""),
                              niat={"ctl": ctl_id, "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    return await _niat.jalankan("sales_returns", kunci, _kerja_pecah)


async def _kerja_pecah(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    return await _pecah(ret, n["ctl"], n["pelaku"], False)


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut pecah roll dan surat jalan potongan baik yang servernya mati di tengah."""
    aksi = doc[_saga.LOCK]["action"]
    return await _niat.teruskan("sales_returns", doc, aksi, _kerja_pecah if aksi == AKSI_PECAH else _terbitkan_sj)


async def _rencanakan(ret: Dict[str, Any], e: Dict[str, Any], actor: Dict[str, Any], good_to_stock: bool) -> Dict[str, Any]:
    """Roll masuk gudang bila perlu, dikunci, lalu rencana potongannya disimpan di returnya. → `split` berstatus `proses`."""
    plan = await _plan(ret, e, good_to_stock)
    # FIX-6 (D5) — roll yang sudah masuk KARANTINA RETUR (nilai nol) saat dipindai: karantina dibalik dulu supaya
    # pemecahan memakai jalur nilai yang sudah ada (`_intake` → Dr Persediaan / Cr HPP sebesar biaya roll).
    if (await _ri.reverse(ret, [e["roll_id"]], actor.get("name", ""), "Roll dipecah cutloss"))["reversed"]:
        plan = await _plan(ret, e, good_to_stock)
    await _intake(ret, e, plan["roll"])
    plan = await _plan(ret, e, good_to_stock)
    parent, pieces = plan["roll"], plan["pieces"]
    # FIX-10 — semua perubahan status potongan diperiksa tabel roll_state SEBELUM roll dikunci / jurnal ditulis.
    for i, pc in enumerate(pieces):
        st_pc = _piece_status(pc)
        _rs.assert_allowed([parent.get("status") if i == 0 else st_pc], st_pc)
        if pc["treatment"] == "dispose":
            _rs.assert_allowed([st_pc], "damaged")
        pc["roll_id"] = parent["id"] if i == 0 else _ri.id_tetap("roll", ret["id"], e["id"], i)
    # G1-I — PT mode adaptasi: mutasi potongan dibuang bertanda, jurnalnya tidak ada (dibaca sebelum roll dikunci)
    # Pecah dari nasib retur qc2 memakai keputusan nasibnya (`tanpa_jurnal` entri).
    tanpa = e["tanpa_jurnal"] if "tanpa_jurnal" in e else \
        await penyesuaian_tanpa_jurnal(parent.get("owner_entity_id") or ret.get("entity_id", ""))
    claim = await db.inventory_rolls.find_one_and_update(
        {"id": parent["id"], "length_remaining": parent.get("length_remaining"), "cutloss_split_lock": {"$in": [None, e["id"]]}},
        {"$set": {"cutloss_split_lock": e["id"]}})
    if not claim:
        raise ValueError("Roll sedang diubah proses lain — muat ulang.")
    split = {"status": "proses", "pieces": pieces, "summary": plan["summary"], "by": actor.get("name", ""), "at": now_iso(),
             "tanpa_jurnal": tanpa, "induk": {k: v for k, v in parent.items() if k != "cutloss_split_lock"}}
    if good_to_stock:   # RQC-T8 — potongan baik sudah masuk stok (tanpa Surat Jalan kirim balik)
        split.update(good_to_stock=True, source="qc2")
    await _simpan_pecah(ret, e["id"], split)
    return split


async def _simpan_pecah(ret: Dict[str, Any], ctl_id: str, split: Dict[str, Any]) -> None:
    await db.sales_returns.update_one({"id": ret["id"], "cutloss.id": ctl_id},
                                      {"$set": {"cutloss.$.split": split, "updated_at": now_iso()}})


async def _potongan(ret: Dict[str, Any], ctl_id: str, split: Dict[str, Any], i: int, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Satu potongan: rollnya (induk dipendekkan atau roll anak lahir), yang dibuang keluar stok, dan jurnalnya. Aman diulang."""
    parent, pc, num, tanpa = split["induk"], split["pieces"][i], ret.get("number", ""), split["tanpa_jurnal"]
    entity, who = parent.get("owner_entity_id") or ret.get("entity_id", ""), actor.get("name", "")
    gts, status = bool(split.get("good_to_stock")), _piece_status(pc)
    # RQC-T8 — potongan qc2 yang masuk stok: field & jejak grade pelepasan karantina
    rel = _release_fields(parent, pc, who, split["at"]) if gts and status == "available" else {}
    gh = _grade_entry(parent, pc, num, who) if rel else None
    ref = {"type": "sales_return", "id": ret["id"], "no": num}
    child = {**_child(parent, pc, ret, status, ctl_id), **rel}
    if i == 0:
        kini = await db.inventory_rolls.find_one({"id": parent["id"]}, {"_id": 0}) or {}
        # FIX-10 — CAS status induk seperti dibaca + kunci pecah milik operasi ini (dulu `{id}` saja).
        if (kini.get("cutloss_piece") or {}).get("ctl_id") != ctl_id and not await _rs.transition(
                parent["id"], status, from_=parent.get("status"), actor=who, action="cutloss_split",
                reason=f"cutloss retur {num} dipecah — potongan {pc.get('kind') or pc['treatment']}", ref=ref,
                extra_filter={"cutloss_split_lock": ctl_id},
                extra_set={"length_remaining": pc["qty"], "length": pc["qty"], "grade": pc["grade"],
                           "cutloss_piece": child["cutloss_piece"], **rel},
                push={"grade_history": gh} if gh else None, rebuild=False):   # saldo segmen di bawah
            raise ValueError("Roll sedang diubah proses lain — muat ulang.")
        doc = {**parent, "length_remaining": pc["qty"], "status": status, "grade": pc["grade"]}
    else:
        if gh:
            child["grade_history"] = list(parent.get("grade_history") or []) + [gh]
        doc = await lahirkan_potongan(child, dict(parent), {"w": float(parent.get("weight_kg") or 0),
                                                      "len": float(parent.get("length_remaining") or 0)})
    pc.update(roll_no=doc.get("roll_no", ""), status=status)
    lbl = f"Cutloss {num} · {doc.get('roll_no', '')}"
    if pc["treatment"] == "dispose":
        if pc["value"] > 0 and not gts:   # qc2: `post_split_values`
            je = await _post_once(("retur.cutloss_dibuang", "persediaan.persediaan"), pc["value"], f"{ctl_id}:{doc['id']}:dispose",
                                  entity, f"Potongan cacat dibuang · {lbl}", tanpa)
            pc["journal_entry_number"] = je.get("number", "")
        await _rs.transition(doc["id"], "damaged", from_=status, actor=who, action="cutloss_dispose",
                             reason=f"potongan cacat cutloss dibuang (retur {num})", ref=ref,
                             extra_filter={"cutloss_piece.ctl_id": ctl_id},
                             extra_set={"length_remaining": 0, "disposed_qty": pc["qty"], "disposed_at": now_iso(),
                                        "writeoff_amount": pc["value"]}, rebuild=False)   # saldo di bawah
        pc["status"] = "damaged"
        await _catat_mutasi({
            "product_id": parent["product_id"], "warehouse_id": parent.get("warehouse_id", ""),
            "owner_entity_id": entity, "type": "return_disposal", "movement_type": "return_disposal", "direction": "out",
            "quantity": pc["qty"], "unit": pc["unit"], "roll_id": doc["id"], "qty_rolls": 1, "ref_type": "sales_return",
            "ref_id": ret["id"], "source_document": ret["id"], "timestamp": now_iso(),
            "notes": f"Potongan cacat cutloss dibuang (retur {num})", **({"adaptasi": True} if tanpa else {})},
            (ctl_id, doc["id"], "dibuang"))
    if pc["treatment"] == "bs" and pc["value"] > 0 and not gts and \
            await gl_service.account_for("retur.cutloss_bs", entity) != await gl_service.account_for("persediaan.persediaan", entity):
        je = await _post_once(("retur.cutloss_bs", "persediaan.persediaan"), pc["value"], f"{ctl_id}:{doc['id']}:bs",
                              entity, f"Reklas potongan BS · {lbl}", tanpa)
        pc["journal_entry_number"] = je.get("number", "")
    return pc


async def _pecah(ret: Dict[str, Any], ctl_id: str, actor: Dict[str, Any], good_to_stock: bool) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
    e = _entry(ret, ctl_id)
    split = dict(e.get("split") or {}) or await _rencanakan(ret, e, actor, good_to_stock)
    if split["status"] != "done":
        parent = split["induk"]
        out = [await _potongan(ret, ctl_id, split, i, actor) for i in range(len(split["pieces"]))]
        await db.inventory_rolls.update_one({"id": parent["id"], "cutloss_split_lock": ctl_id}, {"$unset": {"cutloss_split_lock": ""}})
        await rebuild_balance(parent["product_id"], parent.get("warehouse_id", ""),
                              parent.get("owner_entity_id") or ret.get("entity_id", ""))
        split = {**{k: v for k, v in split.items() if k != "induk"}, "status": "done", "pieces": out}
        await _simpan_pecah(ret, ctl_id, split)
    # KODE Task 7 (P-13) — potongan yang MASUK STOK (`available`: BS & potongan baik qc2) ber-grade lain dari grade kode
    # produknya pindah ke varian grade-nya (mode kait). Potongan baik yang ditahan untuk SJ kirim balik ke customer
    # (`hold`) dan potongan dibuang tidak dipindah — saringan sama dengan pengarahan (`return_qc2_nasib._route`).
    from services import grade_variant_service as _gvs
    await _gvs.selaraskan_roll([pc["roll_id"] for pc in split["pieces"] if pc.get("roll_id") and pc.get("status") == "available"],
                               actor=actor, reason=f"Pecah cutloss retur {ret.get('number', '')}", source="quarantine_release")
    if good_to_stock:   # RQC-T8 — nilai potongan SESUDAH semua potongan tertulis (bisa diulang bila gagal)
        return await post_split_values(ret, ctl_id, actor)
    return split


async def _post_once(keys: tuple, amount: float, sid: str, entity: str, label: str, tanpa: bool) -> Dict[str, Any]:
    prior = await db.journal_entries.find_one({"source_type": "return_cutloss", "source_id": sid,
                                               "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1})
    return prior or await _post(keys, amount, sid, entity, label, tanpa)


async def post_split_values(ret: Dict[str, Any], ctl_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """RQC-T8 — langkah nilai pecah qc2 (`good_to_stock`) SESUDAH semua potongan tertulis dan pecah `done`: jurnal
    potongan dibuang, penurunan nilai tiap potongan yang masuk stok (`_impair_piece`; `record` idempoten per (retur,
    roll)), reklas BS sisa nilainya bila `retur.cutloss_bs` ≠ persediaan. Tiap jurnal idempoten per sumbernya, jadi
    gagal di tengah → diulang ("Terapkan nasib" lagi) tanpa pecah ulang dan tanpa jurnal ganda. → pecah (potongan)."""
    ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
    e = _entry(ret, ctl_id)
    split = dict(e.get("split") or {})
    if split.get("status") != "done":
        raise ValueError("Pecah roll dulu sebelum menilai potongannya.")
    num, who, pieces = ret.get("number", ""), actor.get("name", ""), [dict(p) for p in split.get("pieces") or []]
    for pc in pieces:
        doc = await db.inventory_rolls.find_one({"id": pc["roll_id"]}, {"_id": 0}) or {"id": pc["roll_id"]}
        entity, lbl = doc.get("owner_entity_id") or ret.get("entity_id", ""), f"Cutloss {num} · {pc.get('roll_no', '')}"
        # G1-I — keputusan saat pecah; pecah lama (tanpa field) diputuskan sekarang
        tanpa = split["tanpa_jurnal"] if "tanpa_jurnal" in split else await penyesuaian_tanpa_jurnal(entity)
        if pc["treatment"] == "dispose" and pc["value"] > 0:
            je = await _post_once(("retur.cutloss_dibuang", "persediaan.persediaan"), pc["value"],
                                  f"{ctl_id}:{pc['roll_id']}:dispose", entity, f"Potongan cacat dibuang · {lbl}", tanpa)
            pc["journal_entry_number"] = je.get("number", "")
        if pc.get("status") != "available":
            continue
        # penurunan nilai DULU (keluar dari 1-1300), reklas BS hanya sisa nilainya
        reklas = round(pc["value"] - await _impair_piece(ret, e, doc, pc, who, tanpa), 2)
        beda = (await gl_service.account_for("retur.cutloss_bs", entity)
                != await gl_service.account_for("persediaan.persediaan", entity))
        if pc["treatment"] == "bs" and reklas > 0 and beda:
            je = await _post_once(("retur.cutloss_bs", "persediaan.persediaan"), reklas, f"{ctl_id}:{pc['roll_id']}:bs",
                                  entity, f"Reklas potongan BS · {lbl}", tanpa)
            pc["journal_entry_number"] = je.get("number", "")
    split.update(pieces=pieces, values_at=now_iso())
    await db.sales_returns.update_one({"id": ret["id"], "cutloss.id": ctl_id},
                                      {"$set": {"cutloss.$.split": split, "updated_at": now_iso()}})
    return split


async def _orig_shipment(ret: Dict[str, Any], roll_id: str) -> Dict[str, Any]:
    root = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "root_roll_id": 1, "parent_roll_id": 1})
    ids = [x for x in {roll_id, (root or {}).get("root_roll_id"), (root or {}).get("parent_roll_id")} if x]
    return await db.shipments.find_one({"order_id": ret.get("order_id"), "rolls.roll_id": {"$in": ids}, "status": {"$ne": "cancelled"}},
                                       {"_id": 0, "id": 1, "shipment_no": 1}) or {}


async def create_return_sj(ret: Dict[str, Any], ctl_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """CUT-05 — SJ baru untuk potongan baik, merujuk SJ & SO asal. Roll keluar stok saat SJ dibuat."""
    e = _entry(ret, ctl_id)
    split = e.get("split") or {}
    if split.get("status") != "done":
        raise ValueError("Pecah roll dulu sebelum membuat Surat Jalan potongan baik.")
    if split.get("shipment_no"):
        raise ValueError(f"Surat Jalan sudah dibuat: {split['shipment_no']}")
    if split.get("good_to_stock"):   # RQC-T8 — potongan baik retur qc2 sudah masuk stok
        raise ValueError("Potongan baik retur ini sudah masuk stok — tidak dikirim balik ke pelanggan.")
    good = [p for p in split.get("pieces", []) if p["kind"] == "good"]
    if not good:
        raise ValueError("Tidak ada potongan baik untuk dikirim balik.")
    kunci = await _saga.claim("sales_returns", ret["id"], AKSI_SJ, precondition={"status": ret["status"]}, actor=actor.get("name", ""),
                              niat={"ctl": ctl_id, "waktu": now_iso(), "sj": new_id("shp"),
                                    "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    return await _niat.jalankan("sales_returns", kunci, _terbitkan_sj)


async def _terbitkan_sj(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah surat jalan potongan baik di bawah kunci returnya; tiap langkah aman diulang."""
    from services.alamat_cetak import potret_kiriman
    from services.shipment_service import _next_shipment_no, catat_kirim_balik
    ctl_id, actor, waktu = n["ctl"], n["pelaku"], n["waktu"]
    e = _entry(ret, ctl_id)
    split = e["split"]
    if split.get("shipment_no") and split.get("shipment_id") != n["sj"]:   # terbit lebih dulu lewat permintaan lain
        raise _niat.belum_berubah(ValueError(f"Surat Jalan sudah dibuat: {split['shipment_no']}"))
    good, entity = [p for p in split["pieces"] if p["kind"] == "good"], ret.get("entity_id", "")
    orig = await _orig_shipment(ret, e["roll_id"])
    if not (ret[_saga.LOCK].get("langkah") or {}).get("nomor"):
        siap = await db.inventory_rolls.count_documents({"id": {"$in": [p["roll_id"] for p in good]}, "status": "hold"})
        if siap != len(good):
            raise _niat.belum_berubah(ValueError("Potongan baiknya tidak lagi menunggu kirim balik. Muat ulang."))
        await _saga.catat("sales_returns", ret, nomor=await _next_shipment_no(entity))
    no = ret[_saga.LOCK]["langkah"]["nomor"]
    rolls, total_val = [], 0.0
    for p in good:
        kini = await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0}) or {}
        r = kini if _rs.sudah(kini, "cutloss_return_sj", ret["id"], waktu) else \
            await _rs.transition(p["roll_id"], "delivered", from_="hold", actor=actor.get("name", ""),
                                 action="cutloss_return_sj", reason=f"potongan baik cutloss dikirim balik — SJ {no}",
                                 ref={"type": "sales_return", "id": ret["id"], "no": ret.get("number", "")},
                                 extra_set={"delivered_at": now_iso()}, rebuild=False,
                                 return_doc=True)   # saldo segmen dibangun ulang di bawah
        if not r:
            raise ValueError(f"Roll {p.get('roll_no')} tidak lagi menunggu kirim balik.")
        rolls.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "qty": p["qty"], "unit": p["unit"]})
        total_val += p["value"]
        await _catat_mutasi({
            "product_id": r["product_id"], "warehouse_id": r.get("warehouse_id", ""),
            "owner_entity_id": r.get("owner_entity_id", ""), "type": "cutloss_return_customer",
            "movement_type": "cutloss_return_customer", "direction": "out", "quantity": p["qty"], "unit": p["unit"],
            "roll_id": r["id"], "qty_rolls": 1, "ref_type": "sales_return", "ref_id": ret["id"], "source_document": no,
            "timestamp": now_iso(), "notes": f"Potongan baik cutloss dikirim balik (retur {ret.get('number', '')})"},
            (ctl_id, r["id"], "kirim_balik"))
        await rebuild_balance(r["product_id"], r.get("warehouse_id", ""), r.get("owner_entity_id", ""))
    if total_val > 0:
        await _post_once(("persediaan.hpp", "persediaan.persediaan"), round(total_val, 2), f"{ctl_id}:sj", entity,
                         f"Potongan baik cutloss dikirim balik · {no}", False)
    doc = {"id": n["sj"], "shipment_no": no, "kind": "cutloss_return", "entity_id": entity, "order_id": "",
           "ref_order_id": ret.get("order_id", ""), "ref_order_number": ret.get("order_number", ""),
           "ref_shipment_id": orig.get("id", ""), "ref_shipment_no": orig.get("shipment_no", ""),
           "return_id": ret["id"], "return_number": ret.get("number", ""), "customer_id": ret.get("customer_id", ""),
           "customer_name": ret.get("customer_name", ""), "rolls": rolls, "quantity": round(sum(x["qty"] for x in rolls), 2),
           "ship_to": await potret_kiriman(ret.get("order_id", ""), ret.get("customer_id", "")),
           "status": "dispatched", "created_by": actor.get("name", ""), "created_at": waktu, "logistics_id": ""}
    await db.shipments.update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    await catat_dibuat("shipments", doc, actor)
    await catat_kirim_balik(doc, "potongan baik")
    await db.sales_returns.update_one({"id": ret["id"], "cutloss.id": ctl_id}, {"$set": {
        "cutloss.$.split.shipment_no": no, "cutloss.$.split.shipment_id": doc["id"], "updated_at": now_iso()}})
    doc.pop("_id", None)
    return doc
