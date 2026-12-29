"""P03 (IMP-26/27) + sisa P02 — transfer terkait SO, penerimaan AKTUAL per roll, exception, cek ulang aturan tujuan.

- Roll berkomitmen SO dipindah tanpa reservasi kedua (`transfer_ref`), komitmen tetap selama perjalanan.
- Penerimaan per roll (CAS, idempoten): hanya roll yang benar-benar diterima menjadi stok fisik tujuan.
- Aturan gudang tujuan dievaluasi ULANG saat terima; pelanggaran = exception terkontrol (supervisor + alasan → hold).
- Exception (hilang, roll salah, rusak, aturan) ber-PIC/alasan; "Selesai" hanya bila tidak ada roll di perjalanan.
- PREP-D2 — gate IN V2 gedung bermode gate memanggil `receive` per lintasan (aktor = gate, CAS per roll idempoten);
  transfer selesai menutup sesi dokumen gate (`gate_txn_service.safe_close`).
- P2-B — satu penerimaan = satu niat (`terima_pindah`) di bawah kunci semua pesanan yang rollnya ikut: roll, tag, mutasi, saldo,
  alokasi pesanan, dan tugas ambilnya tuntas bersama walau servernya mati di tengah. Roll yang sudah mendarat dilengkapi, bukan
  dilewati, jadi menekan Terima lagi juga membereskan penerimaan lama yang terputus.
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso
from services import bawa_transit
from services import placement_rules as pr
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
from services.roll_service import (held_cas, owned_by_transfer, rebuild_balance, so_still_open,
                                   transfer_held_rolls)

DONE = {"completed", "rejected", "cancelled"}
JENIS_TERIMA = "terima_pindah"
AKSI_KEMBALI = "transfer_return"   # kuncinya (`niat.PELANJUT_KUNCI`)
EXC_KINDS = {"missing", "wrong_roll", "damaged", "rule_violation", "other"}


def _roll_ids(transfer: Dict[str, Any]) -> List[str]:
    return [x["roll_id"] for it in transfer.get("items") or [] for x in it.get("rolls") or [] if x.get("roll_id")]


SO_HELD = ("reserved", "committed")   # roll berkomitmen ke SO (sebelum / sesudah dikonfirmasi)
# Hanya SO yang tugas gudangnya BELUM mulai diambil: alokasi & tugas "created" ikut pindah ke gudang tujuan.
SO_TRANSFERABLE = {"reserved", "waiting_approval", "approved", "confirmed", "waiting_stock"}

def _reason(text: str, label: str = "Alasan") -> str:
    t = (text or "").strip()
    if len(t) < 5:
        raise HTTPException(status_code=400, detail=f"{label} wajib diisi (minimal 5 karakter).")
    return t


# ─── Transfer terkait SO (IMP-26) ──────────────────────────────────────────────
async def so_options(source_warehouse_id: str, allowed: List[str]) -> List[Dict[str, Any]]:
    """SO yang punya roll berkomitmen (reserved) di gudang asal."""
    # Cek UI UAT v3 (S10) — roll SO terkonfirmasi berstatus "committed"; dulu hanya "reserved" → transfer pemenuhan SO tak pernah bisa dipakai.
    q: Dict[str, Any] = {"warehouse_id": source_warehouse_id, "status": {"$in": list(SO_HELD)},
                         "reserved_ref.type": "sales_order"}
    if allowed:
        q["owner_entity_id"] = {"$in": allowed}
    rows = await db.inventory_rolls.aggregate([
        {"$match": q}, {"$group": {"_id": "$reserved_ref.id", "rolls": {"$sum": 1}}}]).to_list(None)
    out = []
    for r in rows:
        so = await db.sales_orders.find_one({"id": r["_id"]}, {"_id": 0, "id": 1, "number": 1, "customer_name": 1,
                                                               "status": 1, "entity_id": 1})
        if so and so.get("status") in SO_TRANSFERABLE:
            out.append({**so, "rolls_here": r["rolls"]})
    return sorted(out, key=lambda s: s.get("number") or "")


async def so_rolls(so_id: str, source_warehouse_id: str) -> List[Dict[str, Any]]:
    rows = await db.inventory_rolls.find(
        {"reserved_ref.id": so_id, "warehouse_id": source_warehouse_id, "status": {"$in": list(SO_HELD)}},
        {"_id": 0}).to_list(2000)
    prods = {p["id"]: p for p in await db.products.find({"id": {"$in": list({r["product_id"] for r in rows})}},
                                                        {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1}).to_list(500)}
    out = []
    for r in rows:
        busy = await _active_transfer_of(r)
        p = prods.get(r["product_id"], {})
        out.append({"roll_id": r["id"], "roll_no": r.get("roll_no"), "lot": r.get("lot"), "product_id": r["product_id"],
                    "sku": p.get("sku", ""), "product_name": p.get("name", ""), "unit": r.get("unit") or p.get("base_unit"),
                    "length": float(r.get("length_remaining") or 0), "grade": r.get("grade", "A"),
                    "in_transfer": busy.get("code") if busy else ""})
    return out


async def _active_transfer_of(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    tid = (roll.get("transfer_ref") or {}).get("id")
    if not tid or not owned_by_transfer(roll, tid):   # PINDAH-1 — penanda pesanan lama yang sudah melepas rollnya
        return None
    return await db.warehouse_transfers.find_one({"id": tid, "status": {"$nin": list(DONE)}}, {"_id": 0, "id": 1, "code": 1})


async def validate_so_link(so_id: str, owner: str) -> Dict[str, Any]:
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "id": 1, "number": 1, "status": 1, "entity_id": 1,
                                                        "customer_name": 1})
    if not so:
        raise HTTPException(status_code=404, detail="SO yang ditautkan tidak ditemukan.")
    if not await so_still_open(so_id):
        raise HTTPException(status_code=400, detail=f"SO {so.get('number')} sudah {so.get('status')} — tidak bisa dipenuhi lewat transfer.")
    if owner and so.get("entity_id") and so["entity_id"] != owner:
        raise HTTPException(status_code=400, detail=(
            f"Roll milik badan usaha lain dari SO {so.get('number')}. Pindah fisik tidak menggantikan jual-beli "
            "internal — buat transaksi antar-PT dulu."))
    return so


async def attach_committed_rolls(transfer_id: str, so_id: str, roll_ids: List[str], source_wh: str,
                                 product_id: str) -> List[Dict[str, Any]]:
    """Roll reserved untuk SO → ditandai milik transfer TANPA melepas/mengulang reservasi (CAS)."""
    out: List[Dict[str, Any]] = []
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "number": 1, "status": 1}) or {}
    if so.get("status") not in SO_TRANSFERABLE:
        raise HTTPException(status_code=409, detail=(
            f"SO {so.get('number', '')} sudah mulai diambil gudang — kirim dari gudang asal atau batalkan pengambilan dulu."))
    rows = await db.inventory_rolls.find({"id": {"$in": roll_ids}}, {"_id": 0}).to_list(len(roll_ids))
    by_id = {r["id"]: r for r in rows}
    try:
        for rid in roll_ids:
            r = by_id.get(rid)
            if not r or r.get("product_id") != product_id:
                raise HTTPException(status_code=409, detail="Sebagian roll tidak ditemukan untuk produk ini — muat ulang.")
            if r.get("status") not in SO_HELD or (r.get("reserved_ref") or {}).get("id") != so_id:
                raise HTTPException(status_code=409, detail=f"Roll {r.get('roll_no')} tidak (lagi) berkomitmen ke SO ini.")
            if r.get("warehouse_id") != source_wh:
                raise HTTPException(status_code=400, detail=f"Roll {r.get('roll_no')} tidak berada di gudang asal.")
            busy = await _active_transfer_of(r)
            if busy:
                raise HTTPException(status_code=409, detail=f"Roll {r.get('roll_no')} sudah ada di transfer {busy.get('code')}.")
            res = await db.inventory_rolls.update_one(
                {**held_cas(r), "transfer_ref": r.get("transfer_ref"), "active_movement": None},
                {"$set": {"transfer_ref": {"type": "wh_transfer", "id": transfer_id, "so_id": so_id}, "updated_at": now_iso()}})
            if not res.matched_count:
                raise HTTPException(status_code=409, detail=f"Roll {r.get('roll_no')} baru saja berubah — muat ulang.")
            out.append(r)
    except HTTPException:
        await db.inventory_rolls.update_many({"transfer_ref.id": transfer_id, "id": {"$in": [x["id"] for x in out]}},
                                             {"$set": {"transfer_ref": None}})
        raise
    return out


async def _rehome_allocation(so_id: str, rolls: List[Dict[str, Any]], dest: Dict[str, Any], transfer: Dict[str, Any],
                             actor: Dict[str, Any]) -> None:
    """Komitmen SO ikut pindah alamat: baris alokasi pindah ke gudang tujuan (satu tulisan), lalu tugas ambilnya disamakan dengan
    alokasi. Aman diulang: yang sudah pindah tidak dipindah lagi, tugasnya tetap disamakan. Pemanggil memegang kunci pesanannya."""
    if bawa_transit.bawaan(transfer):   # ALUR-KIRIM — rollnya sudah diambil: tugasnya ikut pindah beserta pindaiannya
        return await bawa_transit.pindah_alamat(so_id, rolls, dest, transfer, actor)
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "allocations": 1, "status": 1})
    allocs, pindah = list((so or {}).get("allocations") or []), False
    for roll in rolls:
        src = next((a for a in allocs if any(x.get("roll_id") == roll["id"] for x in a.get("rolls") or [])), None)
        if not src or src.get("warehouse_id") == dest["id"]:
            continue
        entry = next(x for x in src["rolls"] if x.get("roll_id") == roll["id"])
        src["rolls"] = [x for x in src["rolls"] if x.get("roll_id") != roll["id"]]
        ln = float(entry.get("length") or roll.get("length_remaining") or 0)
        src["quantity"] = round(max(float(src.get("quantity") or 0) - ln, 0.0), 2)
        sama = ("product_id", "owner_entity_id", "line_id", "rencana_id")   # baris pesanan dan kirimannya tidak tercampur
        dst = next((a for a in allocs if a.get("warehouse_id") == dest["id"] and a.get("via_transfer_id") == transfer["id"]
                    and all(a.get(k) == src.get(k) for k in sama)), None)
        if not dst:
            dst = {**{k: v for k, v in src.items() if k not in ("id", "rolls", "quantity")}, "id": new_id("alloc"),
                   "warehouse_id": dest["id"], "warehouse_name": dest.get("name", ""), "warehouse_city": dest.get("city", ""),
                   "rolls": [], "quantity": 0.0, "via_transfer_id": transfer["id"],
                   "allocation_explanation": f"Dipindah dari {src.get('warehouse_name', '')} lewat transfer {transfer.get('code')}."}
            allocs.append(dst)
        dst["rolls"].append(entry)
        dst["quantity"] = round(float(dst["quantity"]) + ln, 2)
        pindah = True
    if pindah:
        await db.sales_orders.update_one({"id": so_id}, {"$set": {"allocations": [a for a in allocs if a.get("rolls")], "updated_at": now_iso()},
                                                         "$addToSet": {"linked_transfer_ids": transfer["id"]}})
    from services import fulfillment_status as _fs, so_override_service as _sov
    if not so or so.get("status") in _fs.PRE_FULFILL | _fs.TERMINAL_SO:
        return
    await _sov._regen_tasks(so_id, actor.get("name", ""), sebab=f"Roll dipindah ke {dest.get('name')} ({transfer.get('code')})")
    await _fs.ikuti_alokasi_berjalan(so_id)
    await _fs.recompute_so_status(so_id)


# ─── Penerimaan aktual per roll (IMP-27) ───────────────────────────────────────
async def _exception(transfer_id: str, kind: str, actor: Dict[str, Any], sekali: Optional[Dict[str, Any]] = None, **kw) -> Dict[str, Any]:
    """`sekali` = ciri pengecualian yang tidak boleh tercatat dua kali (penerimaan yang diulang, dua petugas bersamaan)."""
    exc = {"id": new_id("tex"), "kind": kind, "status": kw.pop("status", "open"), "roll_id": kw.pop("roll_id", ""),
           "roll_no": kw.pop("roll_no", ""), "code": kw.pop("code", ""), "reason": kw.pop("reason", ""),
           "evidence": kw.pop("evidence", ""), "by": actor.get("name", ""), "by_id": actor.get("id", ""),
           "at": now_iso(), **kw}
    await db.warehouse_transfers.update_one(
        {"id": transfer_id, **({"exceptions": {"$not": {"$elemMatch": {"kind": kind, **sekali}}}} if sekali else {})},
        {"$push": {"exceptions": exc}, "$set": {"updated_at": now_iso()}})
    return exc


def _open_exc(transfer: Dict[str, Any], kind: str, roll_id: str) -> Optional[Dict[str, Any]]:
    return next((e for e in transfer.get("exceptions") or [] if e.get("status") == "open" and e.get("kind") == kind
                 and e.get("roll_id") == roll_id), None)


async def _find_roll(transfer: Dict[str, Any], ref: str) -> Optional[Dict[str, Any]]:
    ids = _roll_ids(transfer)
    key = (ref or "").strip()
    if not key:
        return None
    r = await db.inventory_rolls.find_one({"id": {"$in": ids}, "$or": [{"id": key}, {"roll_no": key}]}, {"_id": 0})
    if r:
        return r
    tag = await db.rfid_tags.find_one({"$or": [{"epc": key}, {"code": key}, {"tag_code": key}], "roll_id": {"$in": ids},
                                       "status": {"$in": ["active", "pending_print"]}},   # FIX-3b (RFID-2)
                                      {"_id": 0, "roll_id": 1})
    return await db.inventory_rolls.find_one({"id": tag["roll_id"]}, {"_id": 0}) if tag else None


# ─── FIX-5 (PREP-H §9) — memo SATU panggilan terima (dulu ±18 kueri per roll) ─────────────────────────────────
#: Saldo segmen (produk × gudang × PT) dibangun ulang tiap N roll mendarat + di akhir panggilan (dulu 2× PER ROLL,
#: masing-masing membaca SEMUA roll segmen + menghitung ulang semua lot segmen). Batas N menjaga saldo basi bila
#: proses mati di tengah tetap kecil (roll sudah pindah, saldo menyusul pada rebuild segmen berikutnya).
REBUILD_EVERY = 100
TAG_LIVE = ["active", "pending_print"]   # FIX-3b (RFID-2) — sama dengan `_find_roll`


class _ReceiptMemo:
    """Roll transfer, produk, pelanggaran aturan gudang tujuan, status SO, tahap journey tujuan — dibaca SEKALI per
    panggilan `receive`; segmen saldo yang tersentuh dikumpulkan lalu dibangun ulang per `REBUILD_EVERY` roll.
    Tidak ada cache lintas permintaan (SSOT tetap dokumen roll): CAS per roll tetap memutuskan."""

    def __init__(self, transfer: Dict[str, Any], dest: Dict[str, Any]):
        self.transfer, self.dest = transfer, dest
        self.ids = _roll_ids(transfer)
        self.idset = set(self.ids)
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.by_ref: Dict[str, str] = {}          # ref (roll_no / EPC / kode tag) → roll_id
        self.products: Dict[str, Dict[str, Any]] = {}
        self.viol: Dict[Any, List[str]] = {}
        self.so_open: Dict[str, bool] = {}
        self.stage: Optional[str] = None
        self.segments: set = set()
        self.landed_since_flush = 0
        self.pesanan: Dict[str, List[Dict[str, Any]]] = {}   # pesanan → rollnya yang mendarat di panggilan ini

    async def prefetch(self, refs: List[str]) -> None:
        keys = [k for k in dict.fromkeys((r or "").strip() for r in refs) if k]
        direct = [k for k in keys if k in self.idset]
        if direct:
            async for r in db.inventory_rolls.find({"id": {"$in": direct}}, {"_id": 0}):
                self.by_id[r["id"]] = r
        rest = [k for k in keys if k not in self.by_id]
        if rest and self.ids:
            async for r in db.inventory_rolls.find({"roll_no": {"$in": rest}, "id": {"$in": self.ids}}, {"_id": 0}):
                self.by_id.setdefault(r["id"], r)
                self.by_ref.setdefault(r.get("roll_no"), r["id"])
        rest = [k for k in rest if k not in self.by_ref]
        if rest and self.ids:
            tag_rolls: List[str] = []
            async for t in db.rfid_tags.find({"$or": [{"epc": {"$in": rest}}, {"code": {"$in": rest}},
                                                      {"tag_code": {"$in": rest}}],
                                              "roll_id": {"$in": self.ids}, "status": {"$in": TAG_LIVE}},
                                             {"_id": 0, "roll_id": 1, "epc": 1, "code": 1, "tag_code": 1}):
                for k in (t.get("epc"), t.get("code"), t.get("tag_code")):
                    if k in rest:
                        self.by_ref.setdefault(k, t["roll_id"])
                tag_rolls.append(t["roll_id"])
            need = [r for r in dict.fromkeys(tag_rolls) if r not in self.by_id]
            if need:
                async for r in db.inventory_rolls.find({"id": {"$in": need}}, {"_id": 0}):
                    self.by_id[r["id"]] = r
        pids = list({r.get("product_id") for r in self.by_id.values() if r.get("product_id")})
        if pids:
            async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0}):
                self.products[p["id"]] = p

    def find_roll(self, ref: str) -> Optional[Dict[str, Any]]:
        key = (ref or "").strip()
        if not key:
            return None
        rid = key if key in self.by_id else self.by_ref.get(key)
        return self.by_id.get(rid) if rid else None

    def remember(self, roll: Dict[str, Any]) -> None:
        """Keadaan roll sesudah ditulis panggilan ini (baris ganda di permintaan yang sama → "sudah")."""
        self.by_id[roll["id"]] = roll

    def kunci(self) -> List[str]:
        """Pesanan yang rollnya disebut di panggilan ini: alokasi dan tugasnya hanya diubah satu orang pada satu waktu."""
        return sorted({x for r in self.by_id.values() for x in ((r.get("transfer_ref") or {}).get("so_id"), _pesanannya(r)) if x})

    async def product(self, pid: str) -> Dict[str, Any]:
        if pid not in self.products:
            self.products[pid] = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
        return self.products[pid]

    async def violations(self, roll: Dict[str, Any], prod: Dict[str, Any]) -> List[str]:
        # `warehouse_violations` hanya bergantung pada gudang tujuan, pemilik, produk & grade roll.
        key = (roll.get("owner_entity_id"), roll.get("product_id"), roll.get("grade", "A"))
        if key not in self.viol:
            self.viol[key] = await pr.warehouse_violations(self.dest, roll, prod)
        return list(self.viol[key])

    async def so_still_open(self, so_id: str) -> bool:
        if so_id not in self.so_open:
            self.so_open[so_id] = await so_still_open(so_id)
        return self.so_open[so_id]

    async def journey_stage(self) -> str:
        if self.stage is None:
            from services import inbound_qc_common as _iqc
            self.stage = await _iqc.initial_journey_stage(self.dest["id"])
        return self.stage

    async def touched(self, product_id: str, warehouses: set, owner: str) -> None:
        for w in warehouses:
            self.segments.add((product_id, w, owner))
        self.landed_since_flush += 1
        if self.landed_since_flush >= REBUILD_EVERY:
            await self.flush()

    async def flush(self) -> None:
        segs, self.segments, self.landed_since_flush = self.segments, set(), 0
        for pid, wid, own in sorted(segs, key=lambda s: tuple(str(x) for x in s)):
            await rebuild_balance(pid, wid, own)


def _pesanannya(roll: Dict[str, Any]) -> str:
    ref = roll.get("reserved_ref") or {}
    return str(ref.get("id") or "") if roll.get("status") in SO_HELD and ref.get("type") == "sales_order" else ""


async def _land(roll: Dict[str, Any], transfer: Dict[str, Any], dest: Dict[str, Any], status_kind: str,
                actor: Dict[str, Any], memo: _ReceiptMemo, penerimaan: str) -> Optional[Dict[str, Any]]:
    """in_transit_transfer → fisik di tujuan (CAS), lalu `_lengkapi`. None bila sudah diproses (retry).
    FIX-5 — status SO & tahap journey dibaca sekali per panggilan; saldo dibangun ulang per kelompok roll
    (`_ReceiptMemo.flush`), bukan dua kali per roll. `penerimaan` = niat yang mendaratkannya."""
    so_id = (roll.get("transfer_ref") or {}).get("so_id")
    keep = bool(so_id) and await memo.so_still_open(so_id)
    # komitmen SO kembali ke status asalnya (reserved / committed) saat tiba
    # FIX-3a (B2a STM-IN-04) — "diterima ditahan" (pelanggaran aturan + pengecualian supervisor) memakai SATU
    # representasi tahan: status `blocked` + `hold{held, prev_status}` (dilepas lewat `roll_hold_service.release_roll`).
    # Dulu status `hold` tersendiri tanpa jalan keluar (dan `hold` di tempat lain berarti soft-hold pesanan).
    status = {"damaged": "damaged", "hold": "blocked"}.get(status_kind) or (
        (roll.get("transfer_prior_status") if roll.get("transfer_prior_status") in SO_HELD else "reserved") if keep else "available")
    src_wh = roll["warehouse_id"]
    _set: Dict[str, Any] = {
        "warehouse_id": dest["id"], "status": status, "reserved_ref": roll.get("reserved_ref") if keep else None,
        "transfer_ref": None, "transfer_prior_status": None, "bin_id": None, "bin_code": "",
        "last_transfer": {"ref_id": transfer["id"], "code": transfer.get("code"), "from_warehouse_id": src_wh,
                          "date": now_iso(), "received_by": actor.get("name"), "outcome": status_kind, "penerimaan": penerimaan},
        "updated_at": now_iso()}
    if status_kind == "hold":
        from services import roll_hold_service as _rh   # tahanan lain di roll ini tetap berlaku
        kolom, rev = _rh.kolom_tetap_ditahan(roll, actor=actor, tambah={_rh.TRANSFER: {
            "reason": f"Diterima dengan pengecualian aturan gudang (transfer {transfer.get('code')})",
            "by": actor.get("name", ""), "at": now_iso()}})
        _set.update(kolom)
    # FIX-3a (B2a FLW-IN-19) — tahap fisik dihitung ulang sesuai PERAN gudang tujuan (transit → menunggu putaway,
    # gudang simpan → tersimpan); dulu `journey` tidak disentuh (data lama: kosong).
    try:
        # ALUR-KIRIM — barang bawaan hanya singgah di Transit untuk dikirim: tahapnya tetap, tidak antre label atau rak
        stage = ((roll.get("journey") or {}).get("stage") or "stored") if bawa_transit.bawaan(transfer) else await memo.journey_stage()
        _set["journey"] = {**(roll.get("journey") or {}), "stage": stage,
                           "routing": (roll.get("journey") or {}).get("routing") or "store", "updated_at": now_iso(),
                           "via": "transfer_in"}
    except Exception:  # noqa: BLE001 — tahap fisik tidak boleh menggagalkan penerimaan
        pass
    cas = {**{k: v for k, v in held_cas(roll).items() if k not in ("id", "status")}, **(rev if status_kind == "hold" else {})}
    if not await _rs.transition(
            roll["id"], status, from_=roll["status"], reason=f"transfer {transfer.get('code') or ''} diterima ({status_kind})",
            actor=actor.get("name", ""), action="transfer_receive",
            ref={"type": "warehouse_transfer", "id": transfer["id"], "no": transfer.get("code", "")},
            extra_filter=cas, extra_set={k: v for k, v in _set.items() if k not in ("status", "updated_at")},
            rebuild=False):   # saldo: memo.flush (kedua gudang)
        return None
    jadi = {**roll, **_set}
    memo.remember(jadi)
    await _lengkapi(jadi, transfer, dest, actor, memo)
    return jadi


async def _mutasi(roll: Dict[str, Any], transfer: Dict[str, Any], jenis: str, akhiran: str, gudang: str, actor: Dict[str, Any],
                  **isi: Any) -> None:
    """Satu mutasi per roll per pindah gudang (id tetap, seperti `mov_…_kirim`). Mutasi lama yang ber-id acak dikenali."""
    dok = isi.pop("dok", f"transfer_{transfer.get('code')}")
    if await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": jenis, "source_document": dok}, {"_id": 1}):
        return
    panjang = next((x.get("length") for it in transfer.get("items") or [] for x in it.get("rolls") or [] if x.get("roll_id") == roll["id"]), None)
    mov = f"mov_{transfer['id']}_{roll['id']}_{akhiran}"
    await db.inventory_movements.update_one({"id": mov}, {"$setOnInsert": {
        "id": mov, "product_id": roll["product_id"], "warehouse_id": gudang, "owner_entity_id": roll["owner_entity_id"],
        "movement_type": jenis, "quantity": round(float(panjang or roll.get("length_remaining") or 0), 2),
        "unit": roll.get("unit", "meter"), "lot": roll.get("lot", ""), "batch": roll.get("batch", ""), "roll_id": roll["id"], "qty_rolls": 1,
        "by": actor.get("name"), "source_document": dok, "timestamp": now_iso(), **isi}}, upsert=True)


async def _lengkapi(roll: Dict[str, Any], transfer: Dict[str, Any], dest: Dict[str, Any], actor: Dict[str, Any], memo: _ReceiptMemo) -> None:
    """Yang mengikuti roll yang sudah mendarat: tag, mutasi, saldo kedua gudang, dan alokasi pesanannya (di akhir panggilan).
    Juga untuk roll yang mendarat di panggilan sebelumnya: server yang mati di antaranya dulu meninggalkan stok tujuan kosong."""
    lt = roll["last_transfer"]
    if roll["warehouse_id"] == dest["id"]:
        await db.rfid_tags.update_many({"roll_id": roll["id"], "status": "active", "warehouse_id": {"$ne": dest["id"]}},
                                       {"$set": {"warehouse_id": dest["id"], "updated_at": now_iso()}})
        if _pesanannya(roll):
            memo.pesanan.setdefault(_pesanannya(roll), []).append(roll)
    await _mutasi(roll, transfer, "transfer_in", "terima", dest["id"], actor, receipt_outcome=lt.get("outcome") or "received")
    await memo.touched(roll["product_id"], {lt.get("from_warehouse_id") or dest["id"], dest["id"]}, roll["owner_entity_id"])


async def _refresh_status(transfer_id: str, actor_name: str = "") -> Dict[str, Any]:
    t = await db.warehouse_transfers.find_one({"id": transfer_id}, {"_id": 0})
    in_transit = await transfer_held_rolls(transfer_id, ["in_transit_transfer"])
    received = await db.inventory_rolls.count_documents({"last_transfer.ref_id": transfer_id})
    if t["status"] == "returning":
        # FIX-3b (FLW-OUT-11) — semua roll sudah diterima kembali di asal → `cancelled` (basis returned_to_source);
        # penanda `transfer_prior_status` dibersihkan oleh `_land`.
        if not in_transit:
            from services import status_history as _sh
            t = await db.warehouse_transfers.find_one_and_update(
                {"id": transfer_id, "status": "returning"},
                {"$set": {"status": "cancelled", "cancelled_at": now_iso(),
                          "cancelled_by": (t.get("return_requested") or {}).get("by", actor_name),
                          "cancelled_reason": (t.get("return_requested") or {}).get("reason", ""),
                          "completion_basis": "returned_to_source", "updated_at": now_iso()},
                 "$push": {"status_history": _sh.entry("cancelled", user=actor_name, note="semua roll kembali ke asal")}},
                projection={"_id": 0}, return_document=True) or t
            if t.get("status") == "cancelled":
                from services import gate_txn_service as _gt
                await _gt.safe_close("wh_transfer", transfer_id, ("out", "in"), "transfer_cancelled")
        return t
    if t["status"] in ("dispatched", "partially_received"):
        new = "completed" if not in_transit else ("partially_received" if received else "dispatched")
        if new == "completed" and not received and await db.inventory_rolls.count_documents(
                {"returned_from_transfer.ref_id": transfer_id}):
            # FIX-3a (B2a FLW-IN-10, keputusan D10) — 0 roll diterima, semua kembali ke asal → `returned` (selaras PA),
            # bukan `completed` "actual_receipt" yang menyesatkan laporan transfer selesai.
            new = "returned"
        upd = {"status": new, "updated_at": now_iso()}
        if new == "completed":
            upd.update({"completed_at": now_iso(), "completion_basis": "actual_receipt"})
        elif new == "returned":
            upd.update({"returned_at": now_iso(), "completion_basis": "all_returned"})
        _ops: Dict[str, Any] = {"$set": upd}
        if new != t["status"]:   # FIX-3a (STM-IN-07) — jejak status seragam (bentuk SSOT)
            from services import status_history as _sh
            _ops["$push"] = {"status_history": _sh.entry(new, user=actor_name, note="penerimaan transfer")}
        t = await db.warehouse_transfers.find_one_and_update({"id": transfer_id, "status": t["status"]}, _ops,
                                                             projection={"_id": 0}, return_document=True) or t
        if new in ("completed", "returned") and t.get("status") == new:
            # PREP-D2 (K-RFID-10) — transfer selesai diterima → sesi gate OUT (asal) & IN (tujuan) dinilai; roll yang
            # tidak terbaca gate & tidak dilengkapi jalur lain → antrean periksa. Best-effort, tidak menggagalkan terima.
            from services import gate_txn_service as _gt
            await _gt.safe_close("wh_transfer", transfer_id, ("out", "in"), "transfer_completed")
    return t


async def receive(transfer: Dict[str, Any], body: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    if transfer.get("transfer_kind") == "inter_entity":
        raise HTTPException(status_code=400, detail="Transfer antar badan usaha tidak memindah fisik — tidak ada penerimaan.")
    if transfer["status"] not in ("dispatched", "partially_received", "returning"):
        raise HTTPException(status_code=400, detail="Penerimaan hanya untuk transfer yang sudah dikirim (dalam perjalanan).")
    if transfer["status"] == "returning":
        # FIX-3b (FLW-OUT-11, K-B2b-03) — transfer dibatalkan di jalan: roll DITERIMA KEMBALI di gudang ASAL.
        transfer = {**transfer, "dest_warehouse_id": transfer["source_warehouse_id"], "_returning": True}
    dest, node = await _tujuan(transfer["dest_warehouse_id"], body.bin_id)
    if body.bin_id and not node:
        raise HTTPException(status_code=400, detail="Bin/staging tujuan tidak ada di gudang tujuan.")
    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_transfer_movable(transfer, "in", to_bin_id=((node or {}).get("bin") or {}).get("id", ""))
    override = (body.rule_exception_reason or "").strip()
    if override:
        await pr.assert_supervisor(actor, "memberi pengecualian aturan gudang saat terima")
        _reason(override, "Alasan pengecualian aturan")
    # Validasi SEMUA baris dulu — tidak ada roll yang mendarat bila satu baris tidak sah.
    for ln in body.lines:
        if ln.outcome not in ("received", "damaged"):
            raise HTTPException(status_code=400, detail="Kondisi tiba hanya 'received' (baik) atau 'damaged' (rusak).")
        if ln.outcome == "damaged":
            _reason(ln.note, "Keterangan kerusakan")
    isi = {"tujuan": dest["id"], "rak": body.bin_id or "", "catatan": (body.note or "")[:300], "pengecualian": override, "baris": [
        {"ref": ln.roll_id or ln.code, "outcome": ln.outcome, "note": ln.note or "", "evidence": ln.evidence or ""} for ln in body.lines]}
    return await _jalankan_terima(transfer, isi, actor)


async def _tujuan(wid: str, rak: str) -> tuple:
    dest = await db.warehouses.find_one({"id": wid}, {"_id": 0})
    return dest, (pr.resolve_bin(dest, rak) if rak else None)


async def lanjutkan_terima(n: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `terima_pindah` (`niat.PELANJUT_NIAT`): penerimaan yang sama dari awal; roll yang sudah mendarat dilengkapi."""
    transfer = await db.warehouse_transfers.find_one({"id": n["doc_id"]}, {"_id": 0})
    if not transfer:
        raise HTTPException(status_code=404, detail="Pindah gudangnya tidak ditemukan.")
    return await _jalankan_terima(transfer, n["isi"], n.get("actor") or _aktor, n)


async def _jalankan_terima(transfer: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any], n: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from services import niat as _niat
    from services.kunci_pesanan import kunci_pesanan
    dest, node = await _tujuan(isi["tujuan"], isi["rak"])
    refs = [ln["ref"] for ln in isi["baris"]]
    # FIX-5 (PREP-H §9) — roll/produk/aturan dibaca sekali untuk semua baris; saldo dibangun ulang per kelompok
    # (`_ReceiptMemo.flush`, juga saat galat di tengah). Urutan, CAS per roll, dan hasil per baris tidak berubah.
    memo = _ReceiptMemo(transfer, dest)
    await memo.prefetch(refs)
    lanjut, dikunci = n is not None, memo.kunci()
    async with kunci_pesanan(dikunci, "terima pindah gudang"):
        if dikunci:   # petugas lain mungkin baru selesai dengan pesanan yang sama
            memo = _ReceiptMemo(transfer, dest)
            await memo.prefetch(refs)
        if not lanjut:
            n = await _niat.mulai(JENIS_TERIMA, transfer["id"], entity_id=transfer.get("owner_entity_id") or transfer.get("entity_id") or "",
                                  number=transfer.get("code") or "", isi=isi, actor=actor)
        try:
            out = await _kerjakan_terima(transfer, isi, actor, dest, node, memo, n, lanjut)
        except Exception as exc:
            if not lanjut:   # kelanjutannya ditandai `niat.lanjutkan`
                await _niat.belum_jadi(n, exc)
            raise
        await _niat.tutup(n)
    from services.alokasi_pesanan import pindahan_berubah
    await pindahan_berubah(transfer)   # G5-B — pesanan yang dijanjikan barang pindahan ini menerimanya sekarang
    return out


async def _kerjakan_terima(transfer: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any], dest: Dict[str, Any], node: Optional[Dict[str, Any]],
                           memo: _ReceiptMemo, n: Dict[str, Any], lanjut: bool) -> Dict[str, Any]:
    results: List[Dict[str, Any]] = []
    try:
        await _receive_lines(transfer, isi, actor, dest, node, memo, results, n, lanjut)
    finally:
        await memo.flush()
    for so_id, rolls in memo.pesanan.items():
        await _rehome_allocation(so_id, rolls, dest, transfer, actor)
    if any(r.get("result") != "already" for r in results):   # ditekan lagi sesudah semuanya masuk: bukan penerimaan kedua
        await db.warehouse_transfers.update_one({"id": transfer["id"], "receipt_events.id": {"$ne": n["id"]}}, {"$push": {"receipt_events": {
            "id": n["id"], "by": actor.get("name"), "at": now_iso(), "note": isi["catatan"],
            "bin_id": isi["rak"], "results": [{k: r.get(k) for k in ("ref", "roll_id", "result")} for r in results]}}})
    t = await _refresh_status(transfer["id"], actor.get("name", ""))
    # FIX-3a (B2a FLW-IN-19) — roll tersedia yang tiba di gedung TRANSIT → draf Putaway Order otomatis (K-GDG-10),
    # sama dengan barang lepas QC. Best-effort & idempoten per penerimaan.
    _avail = [r["roll_id"] for r in results if r.get("result") == "received" and r.get("status") == "available"]
    if _avail:
        try:
            from services import inbound_qc_common as _iqc
            pd = await _iqc.auto_draft_after_release(
                _avail, {"type": "transfer_in", "id": f"{transfer['id']}:{n['id']}",
                         "number": transfer.get("code", "")}, actor.get("name", ""))
            if pd:
                return {"results": results, "transfer_status": t["status"], "summary": await summary(t), "putaway_draft": pd}
        except Exception:  # noqa: BLE001
            pass
    return {"results": results, "transfer_status": t["status"], "summary": await summary(t)}


async def _cas_lost(roll_id: str, transfer_id: str) -> Dict[str, str]:
    """FIX-5 — CAS mendarat kalah (roll berubah sesudah dibaca di awal panggilan): klasifikasi dari keadaan SEGAR,
    sama dengan yang dihasilkan pembacaan per baris dulu."""
    r = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    if (r.get("last_transfer") or {}).get("ref_id") == transfer_id and r.get("status") != "in_transit_transfer":
        return {"result": "already", "message": "Sudah diproses petugas lain (tidak menambah stok)."}
    if r.get("status") != "in_transit_transfer" or not owned_by_transfer(r, transfer_id):
        return {"result": "not_in_transit", "message": f"Roll berstatus {r.get('status')} — bukan dalam perjalanan transfer ini."}
    return {"result": "already", "message": "Sudah diproses petugas lain (tidak menambah stok)."}


async def _receive_lines(transfer: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any], dest: Dict[str, Any],
                         node: Optional[Dict[str, Any]], memo: _ReceiptMemo, results: List[Dict[str, Any]],
                         n: Dict[str, Any], lanjut: bool) -> None:
    override, selesai = isi["pengecualian"], set()
    for ln in isi["baris"]:
        ref = ln["ref"]
        roll = memo.find_roll(ref)
        if not roll:
            exc = await _exception(transfer["id"], "wrong_roll", actor, code=ref, reason=ln["note"] or "Roll tidak ada di transfer ini",
                                   status="open", penerimaan=n["id"], sekali={"penerimaan": n["id"], "code": ref})
            results.append({"ref": ref, "result": "wrong_roll", "exception_id": exc["id"],
                            "message": "Roll ini bukan bagian transfer — tidak dimasukkan ke stok."})
            continue
        base = {"ref": ref, "roll_id": roll["id"], "roll_no": roll.get("roll_no")}
        lt = roll.get("last_transfer") or {}
        if lt.get("ref_id") == transfer["id"] and roll.get("status") != "in_transit_transfer":
            if roll["id"] not in selesai:
                selesai.add(roll["id"])
                await _lengkapi(roll, transfer, dest, actor, memo)
                await _catat_kondisi(transfer, roll, lt.get("outcome") or "", ln, "", override, actor)
                if lanjut and lt.get("penerimaan") == n["id"]:   # mendarat di penerimaan ini, sebelum servernya mati
                    results.append({**base, "result": lt["outcome"], "status": roll["status"], **await _taruh(roll, dest, node, actor)})
                    continue
            results.append({**base, "result": "already", "message": "Sudah diterima sebelumnya (tidak menambah stok)."})
            continue
        if roll.get("status") != "in_transit_transfer" or not owned_by_transfer(roll, transfer["id"]):
            results.append({**base, "result": "not_in_transit", "message": f"Roll berstatus {roll.get('status')} — bukan dalam perjalanan transfer ini."})
            continue
        prod = await memo.product(roll["product_id"])
        kind = "damaged" if ln["outcome"] == "damaged" else "received"
        viol = [] if bawa_transit.bawaan(transfer) else await memo.violations(roll, prod)   # aturan simpan tidak berlaku bagi barang yang singgah
        if viol and kind == "received":
            if not override:
                if not _open_exc(transfer, "rule_violation", roll["id"]):
                    await _exception(transfer["id"], "rule_violation", actor, roll_id=roll["id"], roll_no=roll.get("roll_no"),
                                     reason=" | ".join(viol[:3]), system=True, sekali={"roll_id": roll["id"], "status": "open"})
                results.append({**base, "result": "blocked_rules", "violations": viol,
                                "message": "Aturan gudang tujuan menolak roll ini — tetap dalam perjalanan sampai supervisor memutuskan."})
                continue
            kind = "hold"
        landed = await _land(roll, transfer, dest, kind, actor, memo, n["id"])
        if not landed:
            results.append({**base, **await _cas_lost(roll["id"], transfer["id"])})
            continue
        selesai.add(roll["id"])
        await _catat_kondisi(transfer, roll, kind, ln, " | ".join(viol[:3]), override, actor)
        results.append({**base, "result": kind, "status": landed["status"], **await _taruh(landed, dest, node, actor)})


async def _taruh(roll: Dict[str, Any], dest: Dict[str, Any], node: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> Dict[str, Any]:
    if not node or roll["status"] in ("damaged", "hold", "blocked") or roll.get("bin_id") or roll["warehouse_id"] != dest["id"]:
        return {}
    from services.location_service import place_roll
    try:
        return {"bin_code": (await place_roll(roll, dest, node, actor=actor, cas={"status": roll["status"]}))["bin_code"]}
    except HTTPException as exc:
        return {"placement_error": exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("message")}


async def _catat_kondisi(transfer: Dict[str, Any], roll: Dict[str, Any], kind: str, ln: Dict[str, Any], viol: str, override: str,
                         actor: Dict[str, Any]) -> None:
    """Roll yang tiba rusak atau dengan pengecualian aturan gudang tercatat satu kali per pindah gudang; laporan "tidak tiba" untuk roll itu ditutup
    (aman diulang)."""
    await _tutup_hilang(transfer["id"], roll["id"], actor)
    if kind == "damaged":
        await _exception(transfer["id"], "damaged", actor, roll_id=roll["id"], roll_no=roll.get("roll_no"), sekali={"roll_id": roll["id"]},
                         reason=ln["note"].strip() or "Rusak saat tiba", evidence=ln["evidence"],
                         committed_so=(roll.get("transfer_ref") or {}).get("so_id") or "")
    elif kind == "hold":
        for e in transfer.get("exceptions") or []:
            if e.get("status") == "open" and e.get("kind") == "rule_violation" and e.get("roll_id") == roll["id"]:
                await _resolve_exc(transfer["id"], e["id"], "received_hold", override, actor)
        await _exception(transfer["id"], "rule_violation", actor, roll_id=roll["id"], roll_no=roll.get("roll_no"),
                         sekali={"roll_id": roll["id"], "resolution": "received_hold"},
                         reason=viol or "Melanggar aturan gudang tujuan", status="resolved", resolution="received_hold",
                         resolution_reason=override, resolved_by=actor.get("name"), resolved_at=now_iso())


# ─── Exception & pemulihan ─────────────────────────────────────────────────────
async def _resolve_exc(transfer_id: str, exc_id: str, resolution: str, reason: str, actor: Dict[str, Any]) -> None:
    await db.warehouse_transfers.update_one(
        {"id": transfer_id, "exceptions.id": exc_id},
        {"$set": {"exceptions.$.status": "resolved", "exceptions.$.resolution": resolution,
                  "exceptions.$.resolution_reason": reason, "exceptions.$.resolved_by": actor.get("name"),
                  "exceptions.$.resolved_at": now_iso(), "updated_at": now_iso()}})


async def report(transfer: Dict[str, Any], body: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    if body.kind not in EXC_KINDS - {"rule_violation", "damaged"}:
        raise HTTPException(status_code=400, detail="Jenis exception: missing, wrong_roll, atau other.")
    if transfer["status"] not in ("dispatched", "partially_received"):
        raise HTTPException(status_code=400, detail="Exception penerimaan hanya untuk transfer dalam perjalanan.")
    reason = _reason(body.reason)
    roll = await _find_roll(transfer, body.roll_id) if body.roll_id else None
    if body.kind == "missing":
        if not roll or roll.get("status") != "in_transit_transfer":
            raise HTTPException(status_code=400, detail="Roll hilang harus roll transfer ini yang masih dalam perjalanan.")
        if _open_exc(transfer, "missing", roll["id"]):
            raise HTTPException(status_code=409, detail="Roll ini sudah dilaporkan hilang.")
    sekali = {"roll_id": roll["id"], "status": "open"} if body.kind == "missing" else None   # dua orang melaporkan roll yang sama
    exc = await _exception(transfer["id"], body.kind, actor, sekali=sekali, roll_id=(roll or {}).get("id", ""),
                           roll_no=(roll or {}).get("roll_no", ""), code=body.code or "", reason=reason,
                           evidence=body.evidence or "")
    return {"exception": exc, "summary": await summary(await db.warehouse_transfers.find_one({"id": transfer["id"]}, {"_id": 0}))}


async def resolve(transfer: Dict[str, Any], exc_id: str, body: Any, actor: Dict[str, Any]) -> Dict[str, Any]:
    await pr.assert_supervisor(actor, "menyelesaikan exception transfer")
    exc = next((e for e in transfer.get("exceptions") or [] if e["id"] == exc_id), None)
    if not exc or exc.get("status") != "open":
        raise HTTPException(status_code=404, detail="Exception terbuka tidak ditemukan.")
    reason = _reason(body.reason)
    if body.action not in ("return_to_source", "close_note"):
        raise HTTPException(status_code=400, detail="Tindakan: return_to_source atau close_note.")
    if body.action == "close_note" and exc["kind"] in ("missing", "rule_violation"):
        raise HTTPException(status_code=400, detail=(
            "Roll hilang/ditolak aturan tidak bisa ditutup dengan catatan saja — terima roll itu (dengan pengecualian) "
            "atau kembalikan ke gudang asal. Penghapusan stok hilang menunggu keputusan Finance (DEC-13)."))
    if body.action == "return_to_source":
        roll = await db.inventory_rolls.find_one({"id": exc.get("roll_id")}, {"_id": 0}) if exc.get("roll_id") else None
        # P2-B — sudah kembali tetapi servernya mati sebelum mutasi dan catatannya: dilengkapi, bukan ditolak
        if not roll or not _sudah_kembali(roll, transfer["id"]) and (roll.get("status") != "in_transit_transfer" or not owned_by_transfer(roll, transfer["id"])):
            await _tutup_hilang(transfer["id"], exc.get("roll_id") or "", actor)   # sudah diterima di tujuan: laporannya tidak menggantung
            raise HTTPException(status_code=400, detail="Roll exception ini tidak lagi dalam perjalanan.")
        from services import atomic_claim as _saga, niat as _niat
        from services.kunci_pesanan import kunci_pesanan
        so_id = (roll.get("transfer_ref") or {}).get("so_id")
        async with kunci_pesanan([so_id] if so_id else [], "mengembalikan roll ke gudang asal"):
            kunci = await _saga.claim("warehouse_transfers", transfer["id"], AKSI_KEMBALI, precondition={"status": transfer["status"]}, actor=actor.get("name", ""), niat={
                "exc_id": exc_id, "roll_id": roll["id"], "alasan": reason, "pelaku": _niat.pelaku(actor)})
            t = await _niat.jalankan("warehouse_transfers", kunci, _kembalikan)
        from services.alokasi_pesanan import pindahan_berubah
        await pindahan_berubah(t)   # G5-B — rollnya bebas lagi di gudang asal
        return {"transfer_status": t["status"], "summary": await summary(t)}
    await _resolve_exc(transfer["id"], exc_id, body.action, reason, actor)
    t = await _refresh_status(transfer["id"], actor.get("name", ""))
    return {"transfer_status": t["status"], "summary": await summary(t)}


def _sudah_kembali(roll: Dict[str, Any], transfer_id: str) -> bool:
    return (roll.get("returned_from_transfer") or {}).get("ref_id") == transfer_id


async def kembalikan_roll(roll: Dict[str, Any], transfer: Dict[str, Any], alasan: str, actor: Dict[str, Any], *, aksi: str = "transfer_return_to_source",
                          sebab: str = "exception transfer: kembali ke gudang asal") -> bool:
    """Satu roll yang tercatat di jalan kembali ke gudang asalnya: rollnya (atau komitmennya ke pesanan), mutasi baliknya, lalu saldonya. Aman
    diulang; → False bila rollnya tidak lagi milik perjalanan ini. Dipakai juga `pindah_gudang.lanjutkan_lepas`."""
    if not _sudah_kembali(roll, transfer["id"]):
        if roll.get("status") != "in_transit_transfer" or not owned_by_transfer(roll, transfer["id"]):
            return False
        so_id = (roll.get("transfer_ref") or {}).get("so_id")
        keep = bool(so_id) and await so_still_open(so_id)
        semula = roll.get("transfer_prior_status") if roll.get("transfer_prior_status") in SO_HELD else "reserved"   # pesanan yang sudah dilepas tetap `committed`
        if not await _rs.transition(
                roll["id"], semula if keep else "available", from_=roll["status"], reason=f"{sebab} — {alasan}", actor=actor.get("name", ""), action=aksi,
                ref={"type": "warehouse_transfer", "id": transfer["id"], "no": transfer.get("code", "")},
                extra_filter={k: v for k, v in held_cas(roll).items() if k not in ("id", "status")},
                extra_set={"reserved_ref": roll.get("reserved_ref") if keep else None, "transfer_ref": None, "transfer_prior_status": None,
                           "returned_from_transfer": {"ref_id": transfer["id"], "at": now_iso(), "reason": alasan}},
                rebuild=False):   # saldo dibangun di bawah
            return False
    asal = transfer.get("source_warehouse_id") or roll["warehouse_id"]
    await _mutasi(roll, transfer, "transfer_cancelled", "kembali", asal, actor, dok=f"transfer_{transfer.get('code')}:kembali")
    await rebuild_balance(roll["product_id"], asal, roll["owner_entity_id"])
    return True


async def _kembalikan(transfer: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Roll yang tidak tiba kembali ke gudang asal: rollnya, mutasinya, saldonya, catatannya, lalu status pindahannya. Aman diulang (PINDAH-1:
    di bawah kunci pindahannya, jadi diteruskan penyapu). Gudang tujuan keburu menerimanya → catatannya ditutup sebagai diterima."""
    from services import niat as _niat
    actor, reason = n["pelaku"], n["alasan"]
    roll = await db.inventory_rolls.find_one({"id": n["roll_id"]}, {"_id": 0})
    if not await kembalikan_roll(roll, transfer, reason, actor):
        await _tutup_hilang(transfer["id"], n["roll_id"], actor)
        raise _niat.belum_berubah(HTTPException(status_code=409, detail=f"Roll {roll.get('roll_no')} sudah diterima di gudang tujuan, jadi tidak dikembalikan."))
    await _resolve_exc(transfer["id"], n["exc_id"], "return_to_source", reason, actor)
    return await _refresh_status(transfer["id"], actor.get("name", ""))


async def _tutup_hilang(transfer_id: str, roll_id: str, actor: Dict[str, Any]) -> None:
    """Roll yang dilaporkan tidak tiba ternyata diterima: laporannya selesai sebagai diterima. Hanya bila memang sudah mendarat."""
    if not await db.inventory_rolls.find_one({"id": roll_id, "last_transfer.ref_id": transfer_id}, {"_id": 1}):
        return
    await db.warehouse_transfers.update_one({"id": transfer_id, "exceptions": {"$elemMatch": {"roll_id": roll_id, "kind": "missing", "status": "open"}}}, {"$set": {
        "exceptions.$.status": "resolved", "exceptions.$.resolution": "received", "exceptions.$.resolution_reason": "Rollnya ternyata tiba dan diterima",
        "exceptions.$.resolved_by": actor.get("name"), "exceptions.$.resolved_at": now_iso(), "updated_at": now_iso()}})


async def lanjutkan_kembali(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    from services.alokasi_pesanan import pindahan_berubah
    from services.kunci_pesanan import kunci_pesanan
    roll = await db.inventory_rolls.find_one({"id": doc["saga_lock"]["niat"]["roll_id"]}, {"_id": 0, "transfer_ref": 1, "reserved_ref": 1}) or {}
    so_id = (roll.get("transfer_ref") or {}).get("so_id")
    async with kunci_pesanan([so_id] if so_id else [], "mengembalikan roll ke gudang asal"):
        try:
            t = await _niat.teruskan("warehouse_transfers", doc, AKSI_KEMBALI, _kembalikan)
        except HTTPException as exc:
            if _aktor.get("id") != _niat.SISTEM["id"] or not getattr(exc, "belum_berubah", False):
                raise
            return doc                   # keburu diterima di tujuan: catatannya sudah ditutup, tidak ada sisa untuk penyapu
    await pindahan_berubah(t)
    return t


# ─── Ringkasan (sumber kebenaran = dokumen roll) ───────────────────────────────
async def summary(transfer: Dict[str, Any]) -> Dict[str, Any]:
    ids = _roll_ids(transfer)
    rolls = {r["id"]: r for r in await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)}
    refs = {x["roll_id"]: (it, x) for it in transfer.get("items") or [] for x in it.get("rolls") or []}
    rows, counts = [], {}
    for rid in ids:
        r = rolls.get(rid) or {}
        it, x = refs[rid]
        lt = r.get("last_transfer") or {}
        if r.get("status") == "in_transit_transfer" and owned_by_transfer(r, transfer["id"]):
            state = "in_transit"
        elif lt.get("ref_id") == transfer["id"]:
            state = {"damaged": "received_damaged", "hold": "received_hold"}.get(lt.get("outcome"), "received")
        elif (r.get("returned_from_transfer") or {}).get("ref_id") == transfer["id"]:
            state = "returned"
        elif owned_by_transfer(r, transfer["id"]) and r.get("status") == "reserved":
            state = "waiting_dispatch"
        else:
            state = "legacy_completed" if transfer["status"] == "completed" else "released"
        counts[state] = counts.get(state, 0) + 1
        rows.append({"roll_id": rid, "roll_no": x.get("roll_no"), "lot": x.get("lot"), "length": x.get("length"),
                     "unit": it.get("unit"), "sku": it.get("sku"), "product_name": it.get("product_name"), "state": state,
                     "status": r.get("status"), "warehouse_id": r.get("warehouse_id"), "bin_code": r.get("bin_code") or "",
                     "committed_so": (x.get("committed_so") or ""), "received_by": lt.get("received_by") if lt.get("ref_id") == transfer["id"] else ""})
    legacy = transfer["status"] == "completed" and not transfer.get("receipt_events") and transfer.get("transfer_kind") != "inter_entity"
    dest = await db.warehouses.find_one({"id": transfer.get("dest_warehouse_id")}, {"_id": 0}) or {}
    bins = [{"id": n["bin"]["id"], "code": n["bin"].get("code", ""), "path": n["path"],
             "function": pr.effective(dest, n)["function"]} for n in pr.flatten_nodes(dest)] if dest else []
    bins.sort(key=lambda b: (b["function"] != "staging", b["code"]))
    exc = transfer.get("exceptions") or []
    return {"rolls": rows, "counts": counts, "total": len(ids),
            "exceptions": exc, "open_exceptions": sum(1 for e in exc if e.get("status") == "open"),
            "legacy_note": ("Transfer lama: hanya status 'Selesai' yang tercatat, tanpa bukti penerimaan per roll."
                            if legacy else ""),
            "receipt_events": transfer.get("receipt_events") or [], "dest_bins": bins[:300],
            "sales_order_id": transfer.get("sales_order_id") or "", "sales_order_number": transfer.get("sales_order_number") or ""}


# ─── Sisa P02: transfer antar badan usaha memakai evaluator yang sama ──────────
async def interco_violations(transfer: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Ownership-in-place: barang tetap di gudangnya tetapi pemiliknya berganti → gudang itu wajib boleh
    dipakai badan usaha TUJUAN (shared/dedicated) dan lolos rules gudang."""
    out: List[Dict[str, Any]] = []
    whs: Dict[str, Any] = {}
    for it in transfer.get("items") or []:
        prod = await db.products.find_one({"id": it["product_id"]}, {"_id": 0}) or {}
        for x in it.get("rolls") or []:
            r = await db.inventory_rolls.find_one({"id": x["roll_id"]}, {"_id": 0})
            if not r:
                continue
            wid = r.get("warehouse_id")
            if wid not in whs:
                whs[wid] = await db.warehouses.find_one({"id": wid}, {"_id": 0}) or {}
            v = await pr.warehouse_violations(whs[wid], {**r, "owner_entity_id": transfer.get("dest_entity_id")}, prod)
            if v:
                out.append({"roll_id": r["id"], "roll_no": r.get("roll_no"), "warehouse": whs[wid].get("name", wid),
                            "violations": v})
    return out
