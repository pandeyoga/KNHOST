"""L10 LN-101 — opname per roll: snapshot scope node → scan → rekonsiliasi → finalisasi.

Memakai sesi `cycle_count_sessions` yang sama (field `roll_count`), bukan engine kedua.
Cutoff/delta: snapshot dibekukan saat scope dipilih; tiap scan menyimpan saldo LIVE roll saat
discan. Selisih = fisik − live-saat-scan, sehingga gerakan yang sudah diposting tidak diulang.
Roll yang berubah sesudah discan → wajib hitung ulang (CAS gagal), bukan ditimpa.
Hilang / roll asing mengikuti SOP OPS-01 (hitung ulang → ACC); tanpa batas nilai kerugian (owner 2026-10-19).
"""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Set

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import harga_roll
from services import adaptasi_service
from services import cycle_count_state as _ccs   # FIX-10 — riwayat status sesi turunan
from services import opname_aturan as aturan   # PP-18
from services import isi_opname as isi_op   # PP-05 — tempat menyimpan isinya (sesi besar: satu dokumen per roll)
from services import roll_adjust_service as _adj   # ADAPTASI P4 — fungsi inti penyesuaian qty roll (satu rumus)
from services.location_service import flatten_bins
from services.muat_data import peta_dokumen
from services.opname_per_pt import PROSES, diminta_ulang
from services.roll_adjust_service import retire_tags_of_roll  # noqa: F401 — nama lama (stock_count_service, pendaftaran)
from services.roll_service import PHYSICAL_ROLL_STATUSES, rebuild_balance

EPS = 0.001
TAGS = ("ok", "damaged", "unreadable")
KIND_LABEL = {
    "matched": "Cocok", "missing": "Tidak ditemukan (hilang)", "wrong_address": "Salah alamat/rak",
    "qty_diff": "Qty fisik berbeda", "tag_damaged": "Tag rusak", "unreadable": "Tag tidak terbaca (input manual)",
    "foreign": "Roll asing (bukan scope)", "unknown": "Kode tidak dikenal", "moved_after_cutoff": "Bergerak setelah snapshot",
    "delta_in": "Masuk scope setelah snapshot", "tercatat_keluar": "Tercatat sudah keluar dari gudang",
}
# OPS-01 (keputusan owner 2026-10-18): hilang → wajib hitung ulang lalu dihapus saat ACC; roll asing gudang
# yang sama → alamat dipindah ke tempat ditemukan; kode tak dikenal → roll baru saat ACC; penyetuju =
# inventory.approve_count; belum ada batas nilai kerugian tambahan.
APPLY_KINDS = {"wrong_address", "qty_diff", "foreign", "tercatat_keluar"}
ROLL_FIELDS = {"_id": 0, "id": 1, "roll_no": 1, "rfid_epc": 1, "product_id": 1, "owner_entity_id": 1, "warehouse_id": 1,
               "bin_id": 1, "bin_code": 1, "length_remaining": 1, "unit": 1, "status": 1, "unit_cost": 1,
               "base_unit_cost": 1, "lot": 1, "lot_id": 1, "repair_open": 1}


def scope_bins(wh: Dict[str, Any], node_id: str) -> List[Dict[str, Any]]:
    bins = flatten_bins(wh)
    if not node_id:
        return bins
    hit = [b for b in bins if node_id in (b["bin_id"], b["zone_id"], b["rack_id"], b["level_id"])]
    if not hit:
        raise HTTPException(status_code=400, detail=f"Node lokasi '{node_id}' tidak ada di gudang {wh.get('name', '')}.")
    return hit


def _node_label(b: Dict[str, Any], node_id: str) -> str:
    parts = [(b["zone_id"], b["zone"]), (b["rack_id"], b["rack"]), (b["level_id"], b["level"]), (b["bin_id"], b["code"])]
    names = []
    for nid, name in parts:
        if name:
            names.append(name)
        if nid == node_id:
            break
    return " › ".join(names)


async def _relocation_block(roll: Dict[str, Any], bin_id: str) -> Optional[str]:
    """Koreksi alamat tetap lewat aturan penempatan yang sama dengan putaway (jalur tunggal)."""
    from services import placement_rules as pr
    if (roll.get("active_movement") or {}).get("id"):
        return "Roll sedang dalam perpindahan berjalan — selesaikan perpindahan dulu."
    if float(roll.get("length_reserved") or 0) > EPS:
        return "Roll punya reservasi potong — konfirmasi potong dulu."
    wh = await db.warehouses.find_one({"id": roll["warehouse_id"]}, {"_id": 0}) or {}
    node = pr.resolve_bin(wh, bin_id)
    if not node:
        return "Bin tujuan tidak ada di master gudang."
    prod = await db.products.find_one({"id": roll["product_id"]}, {"_id": 0}) or {}
    res = await pr.evaluate(wh, node, roll, prod)
    if res["function"] == "qc" and not pr.is_held(roll):
        return "Roll tersedia ditemukan di area QC/karantina — tindak lanjuti lewat QC/putaway, bukan koreksi opname."
    if res["blocks"]:
        return "Aturan bin menolak: " + "; ".join(res["blocks"][:3])
    return None


async def make_snapshot(session: Dict[str, Any], node_id: str, owners: Optional[List[str]]) -> Dict[str, Any]:
    wh = await db.warehouses.find_one({"id": session["warehouse_id"]}, {"_id": 0}) or {}
    bins = scope_bins(wh, node_id)
    bin_ids = [b["bin_id"] for b in bins]
    q: Dict[str, Any] = {"warehouse_id": session["warehouse_id"], "status": {"$in": PHYSICAL_ROLL_STATUSES},
                         "length_remaining": {"$gt": 0}, **aturan.TIDAK_DI_BENGKEL}
    if node_id:
        q["bin_id"] = {"$in": bin_ids}
    else:
        # FIX-3a (B2a OPN-02, keputusan koordinator D8) — cakupan SELURUH GEDUNG = semua roll fisik gedung itu:
        # roll TANPA bin (hasil tiba PA/transfer/retur yang belum ditempatkan) dan roll beralamat yatim (bin tidak ada
        # di struktur) ikut potret sebagai "harus ditemukan". Dulu tak pernah diharapkan → tak terdeteksi hilang.
        pass
    if owners is not None:
        q["owner_entity_id"] = {"$in": owners}
    rolls = await db.inventory_rolls.find(q, ROLL_FIELDS).to_list(None)   # PP-05 — semua roll fisik; dulu berhenti di 20.000
    dikenal = set(bin_ids)
    unbinned = sum(1 for r in rolls if r.get("bin_id") not in dikenal)
    outside = 0
    if node_id:   # cakupan zona/rak: roll tanpa bin tidak bisa dipastikan zonanya — dilaporkan, tidak diharapkan
        outside = await db.inventory_rolls.count_documents({**{k: v for k, v in q.items() if k != "bin_id"},
                                                            "bin_id": {"$in": [None, ""]}})
    return {
        "node_id": node_id, "node_label": _node_label(bins[0], node_id) if node_id else "Seluruh gudang",
        "bin_ids": bin_ids, "snapshot_at": now_iso(), "owners": owners,
        "unbinned_expected": unbinned, "unbinned_outside_scope": outside,
        "di_bengkel": await db.inventory_rolls.count_documents({**q, "repair_open": {"$nin": [None, ""]}}),      # PP-18 (PG-313) — tidak dihitung, disebut di layar
        "expected": [{"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "product_id": r.get("product_id"),
                      "owner_entity_id": r.get("owner_entity_id", ""), "bin_id": r.get("bin_id"),
                      "qty": float(r.get("length_remaining") or 0), "unit": r.get("unit", ""), "status": r.get("status")}
                     for r in rolls],
        "scans": [], "duplicates": 0,
    }


async def find_roll(code: str) -> Optional[Dict[str, Any]]:
    c = (code or "").strip()
    if not c:
        return None
    return await db.inventory_rolls.find_one({"$or": [{"id": c}, {"roll_no": c}, {"rfid_epc": c}]}, ROLL_FIELDS)


def classify_scan(rc: Dict[str, Any], scan: Dict[str, Any], warehouse_id: str, diharapkan: Optional[Set[str]] = None) -> List[str]:
    """`diharapkan` = id roll yang diharapkan, disusun sekali oleh pemanggil yang menilai banyak pindaian."""
    kinds: List[str] = []
    if scan.get("tag") == "damaged":
        kinds.append("tag_damaged")
    if scan.get("tag") == "unreadable":
        kinds.append("unreadable")
    if not scan.get("roll_id"):
        return kinds + ["unknown"]
    if scan.get("live_status") and (scan.get("live_repair") or scan["live_status"] not in PHYSICAL_ROLL_STATUSES):
        return kinds + ["tercatat_keluar"]      # PP-18 (PG-932) — ketemu di rak, catatannya bilang sudah pergi: dulu tampil seperti roll biasa
    if scan["roll_id"] not in ({e["roll_id"] for e in rc["expected"]} if diharapkan is None else diharapkan):
        same_place = scan.get("live_warehouse_id") == warehouse_id and (
            not scan.get("bin_id") or (scan.get("live_bin_id") == scan["bin_id"] and scan["live_bin_id"] in rc["bin_ids"]))
        kinds.append("delta_in" if same_place else "foreign")      # PP-18 (PG-932) — ukuran roll yang baru masuk ikut dibandingkan
    elif scan.get("bin_id") and scan["bin_id"] != scan.get("live_bin_id"):      # ketemu di luar rak: alamatnya tidak diubah, tidak ada rak tujuannya
        kinds.append("wrong_address")
    if scan.get("measured_qty") is not None and abs(float(scan["measured_qty"]) - float(scan.get("live_qty") or 0)) > EPS:
        kinds.append("qty_diff")
    return kinds or ["matched"]


async def reconcile(session: Dict[str, Any]) -> Dict[str, Any]:
    session = await isi_op.muat(session)
    rc = session.get("roll_count") or {}
    if not rc:
        return {"enabled": False}
    scanned = {s["roll_id"] for s in rc["scans"] if s.get("roll_id")}
    left = [e for e in rc["expected"] if e["roll_id"] not in scanned]
    live = await peta_dokumen("inventory_rolls", [e["roll_id"] for e in left], [k for k in ROLL_FIELDS if k != "_id"])
    # PP-05 (PG-913) — hitungan puluhan ribu roll di utas lain: orang lain di aplikasi tidak ikut menunggu.
    besar = len(rc["expected"]) + len(rc["scans"]) > isi_op.BATAS_SATU_DOKUMEN
    out = await asyncio.to_thread(_susun, session, rc, scanned, left, live) if besar else _susun(session, rc, scanned, left, live)
    await _lengkapi_temuan_lama(out["lines"])
    return out


def _susun(session: Dict[str, Any], rc: Dict[str, Any], scanned: Set[str], left: List[Dict[str, Any]], live: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Hitungan `reconcile` tanpa database: tiap roll dibandingkan sekali dengan yang diharapkan."""
    diharapkan = {e["roll_id"] for e in rc["expected"]}
    lines = [{**s, "kinds": classify_scan(rc, s, session["warehouse_id"], diharapkan), "hitung_lagi": bool(diminta_ulang(session, s))} for s in rc["scans"]]
    missing, moved = [], []
    recounts, madj = rc.get("missing_recounts") or {}, rc.get("missing_adjustments") or {}
    berjalan = {k[len("missing_"):] for k in rc.get("ops") or {} if k.startswith("missing_")}
    for e in left:
        r = live.get(e["roll_id"]) or {}
        if e["roll_id"] in madj:   # sudah dihapus lewat OPS-01 — tetap tampil sebagai hilang
            missing.append({**e, "recount": recounts.get(e["roll_id"]), "adjustment": madj[e["roll_id"]]})
            continue
        gone = (r.get("warehouse_id") != session["warehouse_id"] or r.get("bin_id") != e["bin_id"]
                or r.get("status") not in PHYSICAL_ROLL_STATUSES or float(r.get("length_remaining") or 0) <= EPS
                or abs(float(r.get("length_remaining") or 0) - float(e["qty"])) > EPS)
        row = {**e, "live_bin_id": r.get("bin_id"), "live_status": r.get("status"), "live_qty": float(r.get("length_remaining") or 0),
               "recount": recounts.get(e["roll_id"])}
        # G3-A — penghapusannya sudah dimulai sesi ini tetapi belum tuntas: tetap "hilang" supaya dilanjutkan, walau
        # rollnya sudah keluar stok.
        (moved if gone and e["roll_id"] not in berjalan else missing).append(row)
    counts: Dict[str, int] = {k: 0 for k in KIND_LABEL}
    for ln in lines:
        for k in ln["kinds"]:
            counts[k] += 1
    counts["missing"], counts["moved_after_cutoff"] = len(missing), len(moved)
    return {"enabled": True, "node_id": rc["node_id"], "node_label": rc.get("node_label"), "snapshot_at": rc["snapshot_at"], "di_bengkel": rc.get("di_bengkel") or 0,
            "expected_rolls": len(rc["expected"]), "scanned_rolls": len(scanned), "duplicates": rc.get("duplicates", 0),
            "lines": lines, "missing": missing, "moved_after_cutoff": moved, "counts": counts, "labels": KIND_LABEL,
            "policy": ("SOP opname (OPS-01): roll hilang wajib dihitung ulang dulu, baru dihapus dari stok saat disetujui; "
                       "roll asing dari gudang yang sama dipindah ke alamat tempat ditemukan; kode tak dikenal dibuat roll baru "
                       "sesudah produk dan PT pemiliknya diisi, dan yang belum diisi dilanjutkan di opname hitung ulang.")}


async def _lengkapi_temuan_lama(lines: List[Dict[str, Any]]) -> None:
    """Roll temuan yang dicatat sebelum G3-A putaran 4 tidak menyebut PT dan barangnya di sesinya: dibaca dari rollnya."""
    lama = [ln for ln in lines if (ln.get("adjustment") or {}).get("new_roll_id") and not ln["adjustment"].get("owner_entity_id")]
    if not lama:
        return
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [ln["adjustment"]["new_roll_id"] for ln in lama]}}, {"_id": 0, "id": 1, "owner_entity_id": 1, "product_id": 1})}
    for ln in lama:
        r = rolls.get(ln["adjustment"]["new_roll_id"]) or {}
        ln["adjustment"] = {**ln["adjustment"], "owner_entity_id": r.get("owner_entity_id", ""), "product_id": r.get("product_id")}


async def _tanggal(baris: Dict[str, Any], entity_id: str) -> Dict[str, str]:
    """C17 — `book_date` mutasi dan jurnal selisih satu baris: hari barangnya dihitung."""
    return {"book_date": await aturan.tanggal_hitung(baris.get("dibuat_at") or baris.get("at"), entity_id)}


async def _movement(roll: Dict[str, Any], qty: float, mtype: str, ref: str, extra: Dict[str, Any]) -> None:
    await db.inventory_movements.insert_one({
        "id": new_id("mov"), "product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"],
        "owner_entity_id": roll.get("owner_entity_id", ""), "movement_type": mtype, "quantity": qty,
        "unit": roll.get("unit", ""), "roll_id": roll["id"], "qty_rolls": 0, "source_document": ref,
        "lot": roll.get("lot") or "", "lot_id": roll.get("lot_id") or "",
        "unit_cost": float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0), "timestamp": now_iso(), **extra})


# ─── AUD-WMS-01 — catatan operasi bertahap per baris (tahan restart, idempoten) ──────────────────────────────
# Urutan: (1) catatan operasi `roll_count.ops.<kunci>` ditulis di sesi (token, lease, snapshot roll, syarat CAS,
# perubahan, rencana pergerakan & jurnal) → (2) roll diubah lewat CAS SEKALIGUS diberi penanda `count_op` = token →
# (3) pergerakan, jurnal, saldo agregat → (4) operasi ditandai selesai & penanda dicabut. Retry sesudah gangguan di
# batas mana pun membaca catatan itu: roll yang membawa token SENDIRI = perubahan milik sendiri → lanjutkan (3)–(4);
# roll tanpa token → CAS dicoba dengan syarat yang sama (gagal = roll diubah transaksi lain → recount). Lease
# memastikan hanya satu pemroses yang melanjutkan; lease dilepas saat error dan kedaluwarsa bila proses mati.
# PP-05 — tempatnya `isi_opname.tempat_operasi`: di dokumen sesi, atau satu dokumen per roll pada opname besar.
OPS = isi_op.OPS
LEASE_TTL = 120   # detik
BUSY = "Baris ini sedang diproses pemroses lain (atau proses sebelumnya terhenti < 2 menit lalu) — finalisasi lagi sebentar lagi."


def _cutoff(seconds: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(seconds=seconds)).isoformat()


async def _movement_once(roll: Dict[str, Any], qty: float, mtype: str, ref: str, extra: Dict[str, Any]) -> None:
    """Pergerakan sekali per (ref, jenis, roll) — aman diulang saat melanjutkan operasi yang terputus."""
    if not await db.inventory_movements.find_one({"source_document": ref, "movement_type": mtype, "roll_id": roll["id"]},
                                                 {"_id": 1}):
        await _movement(roll, qty, mtype, ref, extra)


async def _cas_op(op: Dict[str, Any]) -> bool:
    upd = dict(op["upd"])
    to = upd.pop("status", None)
    if to:
        # FIX-10 (SSOT-1) — roll keluar stok lewat opname (`consumed`): roll_state (daftar-izin, CAS status fisik
        # seperti sebelumnya, jejak status roll). Saldo dibangun ulang di `_finish_op` (op["rebuild"]).
        from services import roll_state as _rs
        upd.pop("updated_at", None)
        n = await _rs.transition(op["roll"]["id"], to, from_=[op["status_roll"]] if op.get("status_roll") else PHYSICAL_ROLL_STATUSES,
                                 reason=f"opname — {op.get('ref') or ''}".strip(" —"), action="cycle_count",
                                 ref={"type": "cycle_count", "id": str(op.get("ref") or "").split(":")[0]},
                                 extra_filter={**op["cas"], **(_rs.TANPA_PEMEGANG if op.get("status_roll") else {})},   # PP-06 — keburu dipesan: dihitung ulang
                                 extra_set={**upd, "count_op": op["token"]},
                                 rebuild=False)
        return n == 1
    cas = {"id": op["roll"]["id"], **op["cas"], "status": {"$in": PHYSICAL_ROLL_STATUSES}}
    res = await db.inventory_rolls.update_one(cas, {"$set": {**upd, "count_op": op["token"]}})
    return res.modified_count == 1


async def _owned(op: Dict[str, Any]) -> bool:
    return bool(await db.inventory_rolls.find_one({"id": op["roll"]["id"], "count_op": op["token"]}, {"_id": 1}))


async def _take_lease(session: Dict[str, Any], key: str, op: Dict[str, Any]) -> Optional[str]:
    lid = new_id("lse")
    kol, saring, path = isi_op.tempat_operasi(session, key)
    res = await kol.update_one(
        {**saring, f"{path}.token": op["token"], f"{path}.status": "pending",
         "$or": [{f"{path}.lease": None}, {f"{path}.lease.at": {"$lt": _cutoff(LEASE_TTL)}}]},
        {"$set": {f"{path}.lease": {"id": lid, "at": now_iso()}}})
    return lid if res.modified_count == 1 else None


async def _drop_lease(session: Dict[str, Any], key: str, lid: str) -> None:
    kol, saring, path = isi_op.tempat_operasi(session, key)
    await kol.update_one({**saring, f"{path}.lease.id": lid}, {"$set": {f"{path}.lease": None}})


async def _adaptasi(roll: Dict[str, Any]) -> Dict[str, Any]:
    """G1-I (X1-17) — PT pemilik roll bermode adaptasi → `{"adaptasi": True}` (tanda mutasi; operasinya tanpa jurnal,
    A-1), selain itu `{}`. Diputuskan saat operasi direncanakan, jadi lanjutan operasi memakai putusan yang sama."""
    tanpa = await adaptasi_service.penyesuaian_tanpa_jurnal(roll.get("owner_entity_id") or "")
    return {"adaptasi": True} if tanpa else {}


async def tanggal_jurnal(mutasi: Dict[str, Any], tanggal: Any, entity_id: str) -> str:
    """Tanggal jurnal selisih yang mutasinya `mutasi` (saringannya). Bulannya keburu ditutup di antara rencana dan jurnalnya → hari ini, dan mutasinya ikut supaya keduanya sama."""
    kini = await aturan.tanggal_hitung(tanggal, entity_id)
    if tanggal and kini != tanggal:
        await db.inventory_movements.update_many({**mutasi, "book_date": tanggal}, {"$set": {"book_date": kini}})
    return kini


async def _journal_op(op: Dict[str, Any]) -> Optional[str]:
    """Jurnal selisih operasi (idempoten per source_id = ref) → id jurnal (yang baru atau yang sudah ada)."""
    from services import gl_service as gl
    ref, roll, jr = op["ref"], op["roll"], op["journal"]
    je = await gl.post_cycle_count_variance(source_id=ref, entity_id=roll.get("owner_entity_id", ""), amount_signed=float(jr["amount_signed"]),
                                            label=jr.get("label") or ref, tanggal=await tanggal_jurnal({"source_document": ref}, jr.get("tanggal"), roll.get("owner_entity_id", "")))
    if not je:   # sudah diposting pada percobaan sebelumnya (atau nilainya nol)
        je = await db.journal_entries.find_one({"source_type": "cycle_count_variance", "source_id": ref,
                                                "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    return (je or {}).get("id")


async def _done_op(session: Dict[str, Any], key: str, op: Dict[str, Any], out: Dict[str, Any]) -> Dict[str, Any]:
    kol, saring, path = isi_op.tempat_operasi(session, key)
    await kol.update_one({**saring, f"{path}.token": op["token"]},
                         {"$set": {f"{path}.status": "done", f"{path}.result": out, f"{path}.lease": None, f"{path}.done_at": now_iso()}})
    await db.inventory_rolls.update_one({"id": op["roll"]["id"], "count_op": op["token"]}, {"$unset": {"count_op": ""}})
    return out


async def _finish_op(session: Dict[str, Any], key: str, op: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah SESUDAH roll berubah (operasi tanpa ubah qty: pindah alamat, pakai ulang roll pendaftaran, catatan
    operasi lama). Tiap langkah idempoten: pergerakan dicek per ref, jurnal idempoten per source_id, rebuild saldo
    selalu aman — jadi dapat diulang sampai tuntas."""
    ref, roll, out = op["ref"], op["roll"], dict(op["result"])
    for m in op.get("movements") or []:
        await _movement_once(roll, float(m["qty"]), m["type"], ref, m.get("extra") or {})
    if op.get("journal"):
        out["journal_id"] = await _journal_op(op)
    if op.get("rebuild"):
        await rebuild_balance(roll["product_id"], roll["warehouse_id"], roll.get("owner_entity_id", ""))
    if (op.get("upd") or {}).get("status") == "consumed":
        # FIX-3a (B2a OPN-04) — roll yang dihapus/habis lewat opname: tag RFID-nya dicabut (setara pendaftaran awal);
        # dulu tag tetap `active` menunjuk roll mati → gate/handheld masih mengenalinya. Idempoten.
        await retire_tags_of_roll(roll["id"], f"opname {session.get('name') or session['id']}")
    return await _done_op(session, key, op, out)


class _LangkahOpname(_adj.Langkah):
    """ADAPTASI P4 — langkah tulis fungsi inti `roll_adjust_service.adjust_roll_qty` untuk opname per roll: catatan
    operasi bertahap AUD-WMS-01. CAS = penanda token (perubahan milik sendiri → dilanjutkan, bukan recount); mutasi =
    SEMUA mutasi rencana operasi (pindah alamat lalu selisih), sekali per ref; jurnal idempoten per source_id; pensiun
    tag & rebuild seperti sebelumnya. Nama modul (`_cas_op`, `_movement`, `rebuild_balance`) dibaca saat dipanggil."""

    def __init__(self, session: Dict[str, Any], op: Dict[str, Any]):   # noqa: D107 — tidak memakai isian bawaan
        self.session, self.op = session, op

    async def cas(self, roll: Dict[str, Any], plan: Dict[str, Any]) -> bool:
        return await _owned(self.op) or await _cas_op(self.op)

    async def mutasi(self, roll: Dict[str, Any], plan: Dict[str, Any], movement_type: str) -> Optional[Dict[str, Any]]:
        for m in self.op.get("movements") or []:
            await _movement_once(roll, float(m["qty"]), m["type"], self.op["ref"], m.get("extra") or {})
        return None

    async def jurnal(self, roll: Dict[str, Any], plan: Dict[str, Any]) -> Optional[str]:
        return await _journal_op(self.op)

    async def bangun_ulang(self, roll: Dict[str, Any]) -> None:
        await rebuild_balance(roll["product_id"], roll["warehouse_id"], roll.get("owner_entity_id", ""))

    async def pensiun_tag(self, roll: Dict[str, Any]) -> None:
        # FIX-3a (B2a OPN-04) — roll yang dihapus/habis lewat opname: tag RFID-nya dicabut. Idempoten.
        await retire_tags_of_roll(roll["id"], f"opname {self.session.get('name') or self.session['id']}")


async def _drive_qty(session: Dict[str, Any], key: str, op: Dict[str, Any], conflict: str) -> Dict[str, Any]:
    """Operasi yang MENGUBAH qty roll (selisih opname, roll hilang): lewat fungsi inti penyesuaian qty."""
    q = op["qty"]
    try:
        hasil = await _adj.adjust_roll_qty(
            op["roll"], q["new"], reason=f"opname — {op.get('ref') or ''}".strip(" —"),
            actor={"name": (op.get("result") or {}).get("by") or ""}, movement_type=q["type"],
            source={"type": "cycle_count", "id": str(op.get("ref") or "").split(":")[0], "ref": op["ref"]},
            post_gl=bool(op.get("journal")), expected_length=q["expected"], langkah=_LangkahOpname(session, op))
    except _adj.RollChanged:
        await isi_op.lupakan_operasi(session, key, op["token"])
        return {"status": "recount", "message": conflict, "at": now_iso()}
    out = dict(op["result"])
    if op.get("journal"):
        out["journal_id"] = hasil["journal_id"]
    return await _done_op(session, key, op, out)


async def _drive(session: Dict[str, Any], key: str, op: Dict[str, Any], lid: str, conflict: str) -> Dict[str, Any]:
    """Pemegang lease: pastikan roll berubah TEPAT sekali, lalu tuntaskan sisa langkah."""
    try:
        if op.get("qty"):
            return await _drive_qty(session, key, op, conflict)
        if not await _owned(op) and not await _cas_op(op):
            await isi_op.lupakan_operasi(session, key, op["token"])
            return {"status": "recount", "message": conflict, "at": now_iso()}
        return await _finish_op(session, key, op)
    except Exception:
        await _drop_lease(session, key, lid)
        raise


async def _resume_op(session: Dict[str, Any], key: str, conflict: str) -> Optional[Dict[str, Any]]:
    """Hasil operasi milik sendiri (selesai/dilanjutkan) — None bila tidak ada catatan untuk baris ini."""
    op = await isi_op.baca_operasi(session, key)
    if not op:
        return None
    if op.get("status") == "done":
        await db.inventory_rolls.update_one({"id": op["roll"]["id"], "count_op": op["token"]}, {"$unset": {"count_op": ""}})
        return op["result"]
    lid = await _take_lease(session, key, op)
    if not lid:
        return {"status": "recount", "message": BUSY, "at": now_iso()}
    return await _drive(session, key, op, lid, conflict)


async def _apply_op(session: Dict[str, Any], key: str, cas_fields: Dict[str, Any], upd: Dict[str, Any],
                    op: Dict[str, Any], conflict: str) -> Dict[str, Any]:
    lid = new_id("lse")
    cas_fields = {**cas_fields, **harga_roll.syarat(op["roll"])}   # GUDANG-1 — nilai jurnalnya dihitung dari harga ini
    op = {**op, "cas": cas_fields, "upd": upd, "token": new_id("cop"), "status": "pending", "at": now_iso(),
          "lease": {"id": lid, "at": now_iso()}}
    if not await isi_op.mulai_operasi(session, key, op):
        return {"status": "recount", "message": BUSY, "at": now_iso()}
    return await _drive(session, key, op, lid, conflict)


async def apply_scan(session: Dict[str, Any], scan: Dict[str, Any], kinds: List[str], actor: str) -> Dict[str, Any]:
    """Satu baris scan → koreksi alamat dan/atau qty (CAS terhadap saldo live saat scan). Idempoten per baris;
    AUD-WMS-01: gangguan sesudah roll berubah dilanjutkan oleh retry (lihat catatan operasi di atas)."""
    ref = f"{session['id']}:roll:{scan['roll_id']}"
    key = f"scan_{scan['roll_id']}"
    resumed = await _resume_op(session, key, "Roll berubah sesudah discan — hitung ulang roll ini.")
    if resumed is not None:
        return resumed
    if "foreign" in kinds and not scan.get("live_warehouse_id"):
        return {"status": "exception", "message": "Roll milik badan usaha di luar akses Anda — serahkan ke penyetuju yang berwenang.", "at": now_iso()}
    utuh = await db.inventory_rolls.find_one({"id": scan["roll_id"]}, {"_id": 0}) or {}
    if "tercatat_keluar" in kinds and not aturan.di_sini(utuh, session["warehouse_id"]):
        return {"status": "exception", "message": await aturan.sebab_tercatat_keluar(utuh), "at": now_iso()}
    if sebab := await aturan.keluar_sesudah_dihitung(utuh, session["warehouse_id"]) if scan.get("live_warehouse_id") == session["warehouse_id"] else "":
        return {"status": "dilewati", "message": sebab, "at": now_iso(), "by": actor}      # PP-18 (PG-916) — dulu minta dihitung lagi, tanpa akhir
    cas = {"id": scan["roll_id"], "length_remaining": scan["live_qty"], "bin_id": scan["live_bin_id"],
           "status": {"$in": PHYSICAL_ROLL_STATUSES}}
    roll = await db.inventory_rolls.find_one(cas, {**ROLL_FIELDS, "active_movement": 1, "length_reserved": 1,
                                                   "inspection": 1, "grade": 1, "lot": 1})
    if not roll:
        return {"status": "recount", "message": "Roll berubah sesudah discan — hitung ulang roll ini.", "at": now_iso()}
    if "foreign" in kinds and roll.get("warehouse_id") != session["warehouse_id"]:
        return {"status": "exception", "message": "Roll tercatat di gudang lain — pindahkan lewat transfer, bukan koreksi opname.", "at": now_iso()}
    if "wrong_address" in kinds or "foreign" in kinds:
        kinds = list(kinds) + ["wrong_address"]
        block = await _relocation_block(roll, scan["bin_id"])
        if block:
            return {"status": "exception", "message": block, "at": now_iso()}
    if "qty_diff" in kinds:
        habis = bool(_adj.rencana(roll, scan["measured_qty"], scan["live_qty"])["upd"].get("status"))   # PP-06 — terhitung habis
        if sebab := (await _dipegang(utuh) if habis else "") or await aturan.sebab_ukuran_tertahan(utuh, float(scan["measured_qty"])):
            await aturan.kabari_sales(utuh, float(scan["measured_qty"]), session)      # PP-18 (PG-312, 915)
            return {"status": "exception", "message": sebab, "at": now_iso()}
    roll = {k: v for k, v in roll.items() if k in ROLL_FIELDS}
    upd: Dict[str, Any] = {"updated_at": now_iso()}
    tgl = await _tanggal(scan, roll.get("owner_entity_id") or "")
    out: Dict[str, Any] = {"status": "applied", "at": now_iso(), "by": actor}
    movements: List[Dict[str, Any]] = []
    if "wrong_address" in kinds:
        b = next((x for x in flatten_bins(await db.warehouses.find_one({"id": roll["warehouse_id"]}, {"_id": 0}) or {})
                  if x["bin_id"] == scan["bin_id"]), None)
        upd.update({"bin_id": scan["bin_id"], "bin_code": (b or {}).get("code", "")})
        out["relocated"] = {"from": roll.get("bin_id"), "to": scan["bin_id"]}
        movements.append({"qty": 0.0, "type": "cycle_count_relocation",
                          "extra": {"from_bin_id": roll.get("bin_id"), "to_bin_id": scan["bin_id"], **tgl}})
    diff, qty = 0.0, None
    if "qty_diff" in kinds:
        # ADAPTASI P4 — rumus satu sumber (`roll_adjust_service.rencana`): selisih bertanda, qty baru, habis → consumed
        plan = _adj.rencana(roll, scan["measured_qty"], scan["live_qty"])
        diff = plan["diff"]
        upd.update(plan["upd"])
        if plan["changed"]:
            qty = {"new": plan["new"], "expected": float(scan["live_qty"]), "type": "cycle_count_adjustment"}
    journal = None
    if abs(diff) > EPS:
        cost = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
        out.update({"qty_diff": diff, "value": round(diff * cost, 2), "journal_id": None, "tanggal": tgl["book_date"]})
        tanpa = await _adaptasi(roll)
        movements.append({"qty": diff, "type": "cycle_count_adjustment", "extra": {**tanpa, **tgl}})
        journal = None if tanpa else {"amount_signed": round(diff * cost, 2), "tanggal": tgl["book_date"],
                                      "label": f"Opname {session.get('name', session['id'])} · {roll.get('roll_no')}"}
        out.update({"tanpa_jurnal": True} if tanpa else {})
    hasil = await _apply_op(session, key, {"length_remaining": scan["live_qty"], "bin_id": scan["live_bin_id"]}, upd,
                            {"ref": ref, "roll": roll, "movements": movements, "journal": journal,
                             "rebuild": abs(diff) > EPS, "result": out, "qty": qty},
                            "Roll berubah bersamaan — hitung ulang roll ini.")
    if hasil["status"] == "recount" and await harga_roll.terbaru(roll):   # hanya harganya yang baru diisi: hitungannya tetap berlaku
        return await apply_scan(session, scan, kinds, actor)
    return hasil


async def resume_roll_op(session: Dict[str, Any], key: str, conflict: str) -> Optional[Dict[str, Any]]:
    """PREP-B — pintu publik catatan operasi bertahap (dipakai pendaftaran awal: roll lama dipakai ulang)."""
    return await _resume_op(session, key, conflict)


async def start_roll_op(session: Dict[str, Any], key: str, cas_fields: Dict[str, Any], upd: Dict[str, Any],
                        op: Dict[str, Any], conflict: str) -> Dict[str, Any]:
    return await _apply_op(session, key, cas_fields, upd, op, conflict)


async def _dipegang(roll: Dict[str, Any]) -> str:
    """PP-06 — sebab roll ini tidak boleh hilang dari stok lewat opname: masih dipesan, di bengkel, dipindah, diretur, diajukan hapus, atau disisihkan."""
    from services import pemegang_roll
    if sebab := await pemegang_roll.alasan([roll], abaikan=("tahanan", "qc_datang")):
        return sebab
    return "Roll hilang masih dipesan. Lepas dari pesanannya dulu, baru dihapus." if roll.get("status") in ("reserved", "committed", "picked", "packed") \
        or float(roll.get("length_reserved") or 0) > EPS else ""


async def write_off_missing(session: Dict[str, Any], e: Dict[str, Any], actor: str, *,
                            post_journal: bool = True, label: str = "hilang",
                            tanpa_jurnal: Optional[bool] = None) -> Dict[str, Any]:
    """OPS-01 — roll hilang yang SUDAH dihitung ulang → keluar stok + jurnal kerugian (sekali per roll).
    AUD-WMS-01: memakai catatan operasi bertahap yang sama dengan `apply_scan`.
    PREP-B: `post_journal=False` → nilai dikembalikan tetapi jurnal diposting pemanggil (per produk, pendaftaran awal);
    `tanpa_jurnal` = keputusan mode adaptasi yang sudah diambil pemanggil itu (G1-I)."""
    ref = f"{session['id']}:missing:{e['roll_id']}"
    key = f"missing_{e['roll_id']}"
    resumed = await _resume_op(session, key, "Roll berubah sejak snapshot — tidak dihapus, hitung ulang.")
    if resumed is not None:
        return resumed
    cas = {"id": e["roll_id"], "warehouse_id": session["warehouse_id"], "bin_id": e["bin_id"],
           "length_remaining": e["qty"], "status": {"$in": PHYSICAL_ROLL_STATUSES}}
    roll = await db.inventory_rolls.find_one(cas, {"_id": 0})
    if not roll:
        kini = await db.inventory_rolls.find_one({"id": e["roll_id"]}, {"_id": 0}) or {}
        if sebab := await aturan.keluar_sesudah_dihitung(kini, session["warehouse_id"]):      # PP-18 — sudah dikirim, atau dihapus opname lain: tidak ada yang perlu dicari
            return {"status": "dilewati", "message": sebab, "at": now_iso()}
        return {"status": "recount", "message": "Roll berubah sejak snapshot — tidak dihapus, hitung ulang.", "at": now_iso()}
    if sebab := await _dipegang(roll):
        await aturan.kabari_sales(roll, None, session)      # PP-18 — salesnya tahu rollnya tidak ketemu
        return {"status": "exception", "message": sebab, "at": now_iso()}
    tgl = await _tanggal(e.get("recount") or {}, roll.get("owner_entity_id") or "")
    status_roll = roll["status"]
    roll = {k: v for k, v in roll.items() if k in ROLL_FIELDS}
    plan = _adj.rencana(roll, 0.0, e["qty"])   # ADAPTASI P4 — rumus satu sumber: qty → 0 = consumed, nilai × HPP
    value = plan["value"]
    upd = {**plan["upd"], "updated_at": now_iso(),
           "lost_in_count": {"session_id": session["id"], "qty": e["qty"], "by": actor, "at": now_iso()}}
    tanpa = await _adaptasi(roll) if tanpa_jurnal is None else ({"adaptasi": True} if tanpa_jurnal else {})
    op = {"ref": ref, "roll": roll, "rebuild": True, "status_roll": status_roll,
          "qty": {"new": 0.0, "expected": float(e["qty"]), "type": "cycle_count_write_off"} if plan["changed"] else None,
          "movements": [{"qty": -float(e["qty"]), "type": "cycle_count_write_off",
                         "extra": {"qty_rolls": -1, **tanpa, **tgl}}],
          "journal": {"amount_signed": value, "tanggal": tgl["book_date"],
                      "label": f"Opname {session.get('name', session['id'])} · {label} {roll.get('roll_no')}"}
          if post_journal and not tanpa else None,
          "result": {"status": "applied", "written_off": e["qty"], "value": value, "journal_id": None, "tanggal": tgl["book_date"],
                     **({"tanpa_jurnal": True} if tanpa else {}), "at": now_iso(), "by": actor}}
    hasil = await _apply_op(session, key, {"warehouse_id": session["warehouse_id"], "bin_id": e["bin_id"],
                                           "length_remaining": e["qty"]}, upd, op, "Roll berubah bersamaan — tidak dihapus.")
    if hasil["status"] == "recount" and await harga_roll.terbaru(roll):
        return await write_off_missing(session, e, actor, post_journal=post_journal, label=label, tanpa_jurnal=tanpa_jurnal)
    return hasil


def id_roll_temuan(session: Dict[str, Any], scan: Dict[str, Any]) -> str:
    """AUD-WMS-01 — identitas roll temuan tetap per (sesi, baris pindai)."""
    return "roll_" + hashlib.sha1(f"{session['id']}:found:{scan['id']}".encode()).hexdigest()[:12]


async def create_found_roll(session: Dict[str, Any], scan: Dict[str, Any], spec: Dict[str, Any], actor: str,
                            zero_cost_reason: str) -> Dict[str, Any]:
    """OPS-01 — kode tak dikenal → roll baru (produk & pemilik dari isian petugas atau penyetuju) + jurnal surplus."""
    from services import stock_count_service as scs
    from services.roll_service import create_inbound_roll
    # AUD-WMS-01 — identitas roll deterministik per (sesi, baris scan): retry sesudah gangguan (mis. jurnal gagal)
    # mengembalikan roll yang SAMA, bukan membuat roll kedua; jurnal idempoten per source_id.
    rid = id_roll_temuan(session, scan)
    lama = scan.get("adjustment") or {}   # G3-A — percobaan sebelumnya terhenti: pakai rencana yang sama
    mutasi = await db.inventory_movements.find_one({"roll_id": rid}, {"_id": 0, "adaptasi": 1, "book_date": 1})
    if lama.get("status") == PROSES and await db.inventory_rolls.find_one({"id": rid}, {"_id": 1}):
        spec, cost, basis, tanpa = lama["spec"], float(lama["unit_cost"]), lama["cost_basis"], bool(lama["tanpa_jurnal"])
    else:
        cost, basis = await scs.surplus_unit_cost(spec["product_id"], session["warehouse_id"], spec["owner_entity_id"])
        # G1-I — mutasi roll itu sudah ada (percobaan sebelumnya) → keputusan berjurnalnya dibaca dari tandanya
        tanpa = bool(mutasi.get("adaptasi")) if mutasi is not None else \
            await adaptasi_service.penyesuaian_tanpa_jurnal(spec["owner_entity_id"])
    qty = float(spec.get("qty") or scan.get("measured_qty") or 0)
    if cost <= 0 and not zero_cost_reason:
        return {"status": "exception", "message": "Tidak ada biaya acuan — isi alasan biaya nol.", "at": now_iso()}
    from services.book_date import tanggal_buku
    # Percobaan yang terhenti meninggalkan mutasinya: tanggalnya dipakai lagi, jadi mutasi dan jurnalnya pindah bersama bila bulannya keburu ditutup
    tgl = (mutasi or {}).get("book_date") or (await _tanggal(scan, spec["owner_entity_id"]))["book_date"]
    await isi_op.sesuaikan_pindai(session, scan, {"status": PROSES, "spec": spec, "unit_cost": cost, "cost_basis": basis,
                                                  "tanpa_jurnal": tanpa, "at": now_iso(), "by": actor})
    roll = await create_inbound_roll(spec["product_id"], session["warehouse_id"], spec["owner_entity_id"], round(qty, 2),
                                     roll_id=rid, bin_id=scan["bin_id"] or None, acquired_via="cycle_count_found", ref_id=session["id"],
                                     created_by=actor, unit_cost=cost, lot=f"OPN-{session['id'][-8:].upper()}",
                                     movement_meta={**({"adaptasi": True} if tanpa else {}), **({"tanggal": tgl} if tgl != tanggal_buku() else {})} or None,
                                     lot_source="adjustment", lot_source_ref={"type": "cycle_count_found", "session_id": session["id"], "code": scan["code"]})
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"opname_found_code": scan["code"]}})
    src = f"{session['id']}:found:{scan['id']}"
    jurnal = await scs.jurnal_selisih(src, spec["owner_entity_id"], round(qty * cost, 2),
                                      f"Opname {session.get('name', session['id'])} · ditemukan {scan['code']}",
                                      tanpa=tanpa, tanggal=await tanggal_jurnal({"roll_id": roll["id"]}, tgl, spec["owner_entity_id"]))
    return {"status": "applied", "new_roll_id": roll["id"], "new_roll_no": roll.get("roll_no"), "qty": qty, "unit_cost": cost,
            "product_id": spec["product_id"], "owner_entity_id": spec["owner_entity_id"],
            "cost_basis": basis, "value": round(qty * cost, 2), **jurnal, "at": now_iso(), "by": actor}


async def create_followup_session(session: Dict[str, Any], rec: Dict[str, Any], actor: str,
                                  kode: Sequence[Dict[str, Any]] = ()) -> Optional[Dict[str, Any]]:
    """FIX-3a (B2a OPN-06) — roll yang tidak ditemukan & BELUM dihitung ulang saat ACC tidak lagi dibiarkan tanpa
    tindak lanjut: sistem membuat SESI TURUNAN "hitung ulang" (opname per roll, cakupan & bin sama, daftar harus-
    ditemukan = roll-roll itu saja). Roll tetap di stok sampai sesi turunan diputuskan (ditemukan → cocok/pindah alamat;
    tetap tidak ada → dihitung ulang lalu dihapus saat ACC). Idempoten per sesi induk.
    G3-A — `kode` = baris pindai yang kodenya tidak dikenal dan belum diisi: ikut pindah ke sesi turunan, jadi roll temuan
    tetap menjadi pekerjaan terbuka sampai diisi atau ditutup sebagai salah pindai."""
    pending = [m for m in rec.get("missing") or [] if not m.get("recount") and not m.get("adjustment")]
    if not pending and not kode:
        return None
    sid = "cc_" + hashlib.sha1(f"{session['id']}:followup".encode()).hexdigest()[:12]
    if await db.cycle_count_sessions.find_one({"id": sid}, {"_id": 1}):
        return {"id": sid, "name": f"Hitung ulang — {session.get('name') or session['id']}", "existing": True}
    rc0 = session.get("roll_count") or {}
    # PP-05 — ribuan roll yang belum ketemu tersimpan dulu, baru sesinya menunjuk ke situ (tanda potretnya tetap: aman diulang)
    isi_turunan = await isi_op.siapkan(sid, {
        "node_id": rc0.get("node_id", ""), "node_label": rc0.get("node_label", ""), "bin_ids": rc0.get("bin_ids") or [], "snapshot_at": now_iso(),
        "owners": rc0.get("owners"),
        "expected": [{k: m.get(k) for k in ("roll_id", "roll_no", "product_id", "owner_entity_id", "bin_id", "qty", "unit", "status")} for m in pending],
        "scans": [{k: v for k, v in ln.items() if k not in ("kinds", "adjustment")} for ln in kode], "duplicates": 0,
        "followup_of": session["id"], **({"terpakai": True} if kode else {})}, f"ptr_{sid}")
    doc = {
        "id": sid, "entity_id": session.get("entity_id"), "warehouse_id": session["warehouse_id"],
        "warehouse_name": session.get("warehouse_name", ""), "warehouse_city": session.get("warehouse_city", ""),
        "name": f"Hitung ulang — {session.get('name') or session['id']}", "notes": (
            f"Lanjutan {session.get('name') or session['id']}: " + " dan ".join(
                [f"{len(pending)} roll belum ketemu"] * bool(pending) + [f"{len(kode)} kode belum diisi"] * bool(kode)) + "."),
        "status": "open", "mode": "roll", "items": [], "parent_session_id": session["id"],
        "status_history": _ccs.initial_history("open", actor, "create_followup",
                                               f"tindak lanjut {session.get('name') or session['id']}"),   # FIX-10
        "roll_count": isi_turunan,
        "created_by": actor, "created_at": now_iso(), "updated_at": now_iso(),
    }
    await db.cycle_count_sessions.insert_one(dict(doc))
    return {"id": sid, "name": doc["name"], "rolls": len(pending), "kode": len(kode)}
