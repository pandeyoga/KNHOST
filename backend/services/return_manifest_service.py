"""RQC-T6 — kiriman retur ke Rancamalang (manifes, nomor `KRT-`): satu dokumen memuat banyak retur & roll (RQ-3f).

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(4), §6.1 `manifest_rolls`, §6.2
`return_manifests`, §12, §14 P11. Status:

    draft ─isi/hapus roll─▶ draft ─berangkat─▶ dispatched ─tiba sebagian─▶ partially_arrived ─semua tiba─▶ arrived
    draft ─batal (alasan)─▶ cancelled

* `create` — asal `toko` (roll masih di pelanggan / dibawa pemegang; `customer_id` opsional = satu toko) atau `gudang`;
  tujuan wajib gudang area QC (`QC_AREA_ROLES`, selain itu 400 `TUJUAN_BUKAN_AREA_QC`); cara `own_fleet` / `third_party`.
* `add_rolls` — roll retur qc2 PT yang sama, barangnya masih berjalan & ditunggu kembali (bukan Diskon / tertolak), di
  asal kiriman (409 `BARANG_TIDAK_DI_TEMPAT`). Satu roll satu kiriman terbuka: CAS `sales_returns.manifest_rolls.<roll>`
  tidak ada → `{manifest_id, number}` (kalah 409 `ROLL_SUDAH_DI_KIRIMAN`), semua-atau-tidak per retur; gagal di retur
  berikutnya → kunci yang sudah diambil dilepas. Hanya `draft` (409 `KIRIMAN_TIDAK_BISA_DIUBAH`).
* `remove_roll`, `cancel` (alasan ≥ 5 huruf) — hanya `draft` dan belum ada roll yang berangkat; kunci roll dilepas.
* `dispatch` / `receive` — berangkat (pindai `dispatched` dari gudang / `handover` ke ekspedisi-armada) dan tiba
  (`arrived` / `received` di gudang tujuan; roll yang tidak akan tiba ditutup tanpa pindai; kunci roll dilepas per
  baris selesai) di `return_manifest_trip` (berkas terpisah supaya ≤ 400 baris). Lokasi hanya lewat
  `return_journey_service.scan`; roll yang terkunci kiriman lain ditolak di sana (`tolak_roll_dikunci`).
* Biaya (`set_cost`) di `return_manifest_cost` (urusan uang, izin `post_logistics`); tandai ongkir pelanggan ditagih
  (`mark_billed`) di `return_qc2_ongkir`. Keempatnya diteruskan dari sini sebagai antarmuka kiriman.

Tulisan multi-koleksi (kiriman + retur): klaim `atomic_claim` pada dokumen kiriman SESUDAH semua pemeriksaan; tulisan
akhir `finish_set` (lepas kunci); galat di tengah → kompensasi + `release` lalu dilempar ulang.
"""
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import from_cents, new_id, next_doc_number, now_iso, to_cents
from db import db
from services import atomic_claim
from services import return_custody_service as custody
from services import return_qc2_flow as qflow
from services import return_state as st
from services import status_history as sh
from services.return_qc2_flow import galat

COLL = "return_manifests"
DRAFT, DISPATCHED, PARTIAL, ARRIVED, CANCELLED = "draft", "dispatched", "partially_arrived", "arrived", "cancelled"
OPEN = (DRAFT, DISPATCHED, PARTIAL)
STATUS_LABEL = {DRAFT: "draf", DISPATCHED: "berangkat", PARTIAL: "tiba sebagian", ARRIVED: "tiba",
                CANCELLED: "dibatalkan"}
MODES = {"own_fleet": "Armada KN", "third_party": "Ekspedisi pihak ketiga"}
ORIGINS = ("toko", "gudang")
ISIAN = {"carrier": 120, "tracking_no": 80, "driver": 120, "vehicle": 40, "note": 500}
PESAN_TUJUAN = "Gudang tujuan harus area QC retur (Gedung Retur Rancamalang)."
PESAN_SUDAH_DI_KIRIMAN = "Roll {roll} sudah masuk kiriman {nomor}."
PESAN_TIDAK_BISA_DIUBAH = "Kiriman {nomor} sudah {status} — roll tidak bisa ditambah/dihapus."
PESAN_ALASAN_BATAL = "Tulis alasan kiriman dibatalkan (minimal 5 huruf)."
Pemilik = Optional[Callable[[Dict[str, Any]], Awaitable[bool]]]


def split_by_rolls(total: float, rolls_per_return: Dict[str, int]) -> Dict[str, float]:
    """Bagian per retur = total × n/N dibulatkan 2 desimal (setengah ke atas); selisih sen (±) ke retur dengan roll
    terbanyak, seri → id terkecil (P11). Σ bagian = total persis."""
    n = {k: int(v) for k, v in (rolls_per_return or {}).items() if int(v or 0) > 0}
    if not n:
        return {}
    sen, semua = to_cents(total), sum(n.values())
    bagi = {k: (2 * sen * v + semua) // (2 * semua) for k, v in n.items()}
    bagi[min(n, key=lambda k: (-n[k], k))] += sen - sum(bagi.values())
    return {k: from_cents(bagi[k]) for k in sorted(n)}


# ─── Baca & pembantu lokasi ─────────────────────────────────────────────────────────────────────────────────────────
async def get(manifest_id: str) -> Dict[str, Any]:
    m = await db[COLL].find_one({"id": manifest_id}, {"_id": 0})
    if not m:
        raise HTTPException(status_code=404, detail="Kiriman tidak ditemukan")
    return m


def _label(m: Dict[str, Any]) -> str:
    return STATUS_LABEL.get(m.get("status"), m.get("status") or "")


def _who(actor: Dict[str, Any]) -> str:
    return actor.get("name") or actor.get("email") or ""


def _isian(src: Dict[str, Any]) -> Dict[str, str]:
    return {k: str(src.get(k) or "").strip()[:n] for k, n in ISIAN.items()}


def _lokasi(ret: Dict[str, Any], rid: str) -> Dict[str, Any]:
    return (ret.get("roll_locations") or {}).get(rid) or {}


def _tempat(m: Dict[str, Any]) -> str:
    o = m["origin"]
    if o["kind"] == "gudang":
        return o.get("warehouse_name") or "gudang asal kiriman"
    return f"{o['customer_name']} atau pemegang barang" if o.get("customer_name") else "toko pelanggan atau pemegang barang"


def _di_asal(m: Dict[str, Any], ret: Dict[str, Any], rid: str) -> bool:
    loc, o = _lokasi(ret, rid), m["origin"]
    if o["kind"] == "gudang":
        return loc.get("stage") in ("received", "arrived") and loc.get("warehouse_id") == o.get("warehouse_id")
    if o.get("customer_id") and ret.get("customer_id") != o["customer_id"]:
        return False
    return loc.get("stage") in (None, "with_holder")


def _berangkat(m: Dict[str, Any], ret: Dict[str, Any], rid: str) -> bool:
    """Roll sudah berangkat dengan kiriman ini (dalam perjalanan / dipegang ekspedisi-armada kiriman ini)."""
    loc = _lokasi(ret, rid)
    return loc.get("doc_ref") == m["number"] and loc.get("stage") in ("in_transit", "with_holder")


def _tiba(m: Dict[str, Any], ret: Dict[str, Any], rid: str) -> bool:
    loc = _lokasi(ret, rid)
    return loc.get("stage") in ("received", "arrived") and loc.get("warehouse_id") == m["destination_warehouse_id"]


def tolak_roll_dikunci(ret: Dict[str, Any], rids: List[str], nos: Dict[str, str], doc_ref: str) -> None:
    """Pindai berangkat (`dispatched` / `handover`) atas roll yang terkunci kiriman terbuka lain → 409
    `ROLL_SUDAH_DI_KIRIMAN` (dipanggil `return_journey_service.scan`, retur qc2)."""
    for rid in rids:
        kunci = (ret.get("manifest_rolls") or {}).get(rid) or {}
        if kunci and kunci.get("number") != doc_ref:
            raise galat(409, "ROLL_SUDAH_DI_KIRIMAN",
                        PESAN_SUDAH_DI_KIRIMAN.format(roll=nos.get(rid, rid), nomor=kunci.get("number", "")))


def _kelompok(rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["return_id"], []).append(r)
    return out


async def _retur(return_id: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {"id": return_id}


def _wajib_draf(m: Dict[str, Any]) -> None:
    if m.get("status") != DRAFT:
        raise galat(409, "KIRIMAN_TIDAK_BISA_DIUBAH", PESAN_TIDAK_BISA_DIUBAH.format(nomor=m["number"], status=_label(m)))


async def _belum_berangkat(m: Dict[str, Any], rows: List[Dict[str, Any]]) -> None:
    for ret_id, rr in _kelompok(rows).items():
        ret = await _retur(ret_id)
        moved = next((r for r in rr if _berangkat(m, ret, r["roll_id"])), None)
        if moved:
            raise HTTPException(status_code=409, detail=(
                f"Roll {moved['roll_no']} sudah berangkat dengan kiriman {m['number']} — lanjutkan keberangkatan dulu."))


# ─── Buat ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def create(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *,
                 sekarang: Optional[str] = None, lintas_gudang: bool = False) -> Dict[str, Any]:
    """`lintas_gudang` (G3-A) — pembuatnya orang gudang: gudang khusus PT lain tetap boleh menjadi ASAL kiriman. Tujuannya
    harus gudang yang melayani PT kiriman."""
    from services import warehouse_scope_service as whscope
    from services.warehouse_profile_service import QC_AREA_ROLES
    eid = entity_id if entity_id and entity_id != "all" else ""
    if not eid:
        raise HTTPException(status_code=400, detail="Pilih PT kiriman dulu (bukan mode semua PT).")
    o = dict(payload.get("origin") or {})
    if o.get("kind") not in ORIGINS:
        raise HTTPException(status_code=400, detail="Asal kiriman harus toko atau gudang.")
    tujuan = await whscope.assert_melayani(payload.get("destination_warehouse_id") or "", [eid],
                                           action="menerima kiriman retur", field_label="Gudang tujuan")
    if not QC_AREA_ROLES & set(tujuan.get("roles") or []):
        raise galat(400, "TUJUAN_BUKAN_AREA_QC", PESAN_TUJUAN)
    origin = {"kind": o["kind"], "warehouse_id": "", "warehouse_name": "", "customer_id": "", "customer_name": ""}
    if o["kind"] == "gudang":
        wh = await whscope.assert_usable(o.get("warehouse_id") or "", "all" if lintas_gudang else eid,
                                         action="mengirim barang retur dari sini",
                                         field_label="Gudang asal")
        if wh["id"] == tujuan["id"]:
            raise HTTPException(status_code=400, detail="Gudang asal sama dengan gudang tujuan.")
        origin.update(warehouse_id=wh["id"], warehouse_name=wh.get("name", ""))
    elif o.get("customer_id"):
        toko = await db.customers.find_one({"id": o["customer_id"]}, {"_id": 0, "id": 1, "name": 1})
        if not toko:
            raise HTTPException(status_code=404, detail="Toko tidak ditemukan.")
        origin.update(customer_id=toko["id"], customer_name=toko.get("name", ""))
    mode = payload.get("mode")
    if mode not in MODES:
        raise HTTPException(status_code=400, detail="Cara kirim harus Armada KN atau Ekspedisi pihak ketiga.")
    at, who = sekarang or now_iso(), _who(actor)
    doc = {"id": new_id("krt"), "number": await next_doc_number(COLL, "number", "KRT-", entity_id=eid, kind="krt"),
           "entity_id": eid, "status": DRAFT, "origin": origin, "destination_warehouse_id": tujuan["id"],
           "destination_warehouse_name": tujuan.get("name", ""), "mode": mode, "mode_label": MODES[mode],
           **_isian(payload), "rolls": [], "cost": {}, "allocations": [], "gl_status": "", "gl_error": "",
           "journal_entry_id": "", "created_by": who, "created_by_id": actor.get("id", ""), "created_at": at,
           "updated_at": at, "status_history": [sh.entry(DRAFT, user=who, at=at)]}
    await db[COLL].insert_one(dict(doc))
    return doc


# ─── Isi / hapus roll ───────────────────────────────────────────────────────────────────────────────────────────────
async def _cari(codes: List[str]) -> List[Tuple[str, str]]:
    from services.return_qc2_precheck import _roll_dikenal   # QR / ketik "Roll <nomor>" / id / tag RFID (404 bila asing)
    out: Dict[str, str] = {}
    for c in codes or []:
        _kode, rolls = await _roll_dikenal(c)
        out.setdefault(rolls[0]["id"], rolls[0].get("roll_no") or rolls[0]["id"])
    return list(out.items())


async def _retur_roll(m: Dict[str, Any], rid: str, no: str) -> Dict[str, Any]:
    """Retur qc2 yang sedang menunggu roll ini (terbaru); retur lama → 409 `BUKAN_ALUR_QC2`."""
    rets = await db.sales_returns.find({"items.roll_ids": rid}, {"_id": 0}).sort("created_at", -1).to_list(20)
    jalan = [r for r in rets if qflow.is_qc2(r) and r.get("status") not in qflow.END_STATUSES + (st.DRAFT,)]
    if jalan:
        return jalan[0]
    lama = next((r for r in rets if not qflow.is_qc2(r)), None)
    if lama:
        qflow.wajib_qc2(lama)
    if rets:
        raise HTTPException(status_code=409, detail=(
            f"Retur {rets[0].get('number', '')} atas roll {no} berstatus {rets[0].get('status')} — barangnya tidak "
            "dikirim ke Rancamalang."))
    raise HTTPException(status_code=404, detail=f"Roll {no} tidak termasuk retur yang sedang berjalan.")


def _periksa_roll(m: Dict[str, Any], ret: Dict[str, Any], rid: str, no: str) -> None:
    if ret.get("entity_id") != m["entity_id"]:
        raise HTTPException(status_code=409, detail=(
            f"Roll {no} milik retur PT lain — satu kiriman hanya memuat retur PT kiriman ini."))
    if not qflow.goods_open(ret) or rid not in qflow.expected_rolls(ret):
        qflow.tolak_roll_diskon(ret, [rid], {rid: no})
        raise HTTPException(status_code=409, detail=f"Roll {no} tidak lagi ditunggu kembali di retur {ret.get('number')}.")
    kunci = (ret.get("manifest_rolls") or {}).get(rid) or {}
    if kunci and kunci.get("manifest_id") != m["id"]:
        raise galat(409, "ROLL_SUDAH_DI_KIRIMAN", PESAN_SUDAH_DI_KIRIMAN.format(roll=no, nomor=kunci.get("number", "")))
    if not _di_asal(m, ret, rid):
        raise galat(409, "BARANG_TIDAK_DI_TEMPAT", custody.PESAN_TIDAK_DI_TEMPAT.format(roll=no, tempat=_tempat(m)))


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — kiriman retur yang servernya mati di tengah: pintu aslinya dijalankan lagi dengan isian yang tersimpan (tiap retur yang
    sudah selesai dilewati)."""
    from services import niat as _niat
    aksi = doc[atomic_claim.LOCK]["action"]
    pintu = {"return_manifest_rolls": add_rolls, "return_manifest_roll_remove": remove_roll, "return_manifest_cancel": cancel,
             "return_manifest_dispatch": dispatch, "return_manifest_receive": receive, "return_manifest_cost": set_cost}[aksi]
    return await _niat.teruskan(COLL, doc, aksi, lambda d, n: pintu(d["id"], **n["isian"]))


def niat_isian(actor: Dict[str, Any], **isian: Any) -> Dict[str, Any]:
    return {"isian": {**isian, "actor": {k: actor.get(k) for k in ("id", "name", "email", "role") if actor.get(k)}}}


async def _kunci_roll(return_id: str, rids: List[str], m: Dict[str, Any]) -> bool:
    """CAS: semua roll retur ini belum terkunci kiriman lain → dikunci ke kiriman `m` (semua-atau-tidak)."""
    kunci = {"manifest_id": m["id"], "number": m["number"]}
    res = await db.sales_returns.update_one(
        {"id": return_id, "$and": [{"$or": [{f"manifest_rolls.{r}": {"$exists": False}}, {f"manifest_rolls.{r}.manifest_id": m["id"]}]}
                                   for r in rids]},
        {"$set": {f"manifest_rolls.{r}": kunci for r in rids}})
    return bool(res.matched_count)


async def _lepas_roll(return_id: str, rids: List[str], manifest_id: str) -> None:
    for r in rids:   # hanya kunci milik kiriman ini
        await db.sales_returns.update_one({"id": return_id, f"manifest_rolls.{r}.manifest_id": manifest_id},
                                          {"$unset": {f"manifest_rolls.{r}": ""}})


async def _galat_terkunci(return_id: str, rolls: List[Tuple[str, str]], m: Dict[str, Any]) -> HTTPException:
    ret = await _retur(return_id)
    for rid, no in rolls:
        kunci = (ret.get("manifest_rolls") or {}).get(rid) or {}
        if kunci and kunci.get("manifest_id") != m["id"]:
            return galat(409, "ROLL_SUDAH_DI_KIRIMAN", PESAN_SUDAH_DI_KIRIMAN.format(roll=no, nomor=kunci.get("number", "")))
    return HTTPException(status_code=409, detail="Roll retur ini baru saja berubah — muat ulang lalu ulangi.")


async def add_rolls(manifest_id: str, codes: List[str], actor: Dict[str, Any], *, pemilik: Pemilik = None,
                    sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Isi roll ke kiriman draf (lihat docstring modul). `pemilik` = pagar retur milik pelaku (peran sales)."""
    m = await get(manifest_id)
    _wajib_draf(m)
    if not codes:
        raise HTTPException(status_code=400, detail="Pindai minimal satu roll.")
    dalam = {x["roll_id"] for x in m.get("rolls") or []}
    baru: Dict[str, Tuple[Dict[str, Any], List[Tuple[str, str]]]] = {}
    for rid, no in await _cari(codes):
        if rid in dalam:
            continue   # sudah di kiriman ini (pindai ulang)
        ret = await _retur_roll(m, rid, no)
        if pemilik and not await pemilik(ret):
            raise HTTPException(status_code=403, detail=f"Roll {no} bukan atas pesanan Anda.")
        _periksa_roll(m, ret, rid, no)
        baru.setdefault(ret["id"], (ret, []))[1].append((rid, no))
    if not baru:
        return m
    kini = await atomic_claim.claim(COLL, m["id"], "return_manifest_rolls", precondition={"status": DRAFT},
                                    actor=_who(actor), niat=niat_isian(actor, codes=codes))
    # G7-T2 — dibaca lagi di bawah kunci: orang lain bisa baru saja mengisi roll yang sama (dulu ditolak 409 "terkunci kiriman ini")
    dalam = {x["roll_id"] for x in kini.get("rolls") or []}
    baru = {k: (ret, sisa) for k, (ret, rolls) in baru.items() if (sisa := [x for x in rolls if x[0] not in dalam])}
    if not baru:
        await atomic_claim.release(COLL, m["id"])
        return await get(m["id"])
    diambil: List[Tuple[str, List[str]]] = []
    try:
        for ret_id, (ret, rolls) in baru.items():
            rids = [r for r, _ in rolls]
            if not await _kunci_roll(ret_id, rids, m):
                raise await _galat_terkunci(ret_id, rolls, m)
            diambil.append((ret_id, rids))
        at = sekarang or now_iso()
        tambah = [{"roll_id": rid, "roll_no": no, "return_id": ret["id"], "return_number": ret.get("number", ""),
                   "customer_id": ret.get("customer_id", ""), "customer_name": ret.get("customer_name", ""),
                   "added_at": at, "arrived_at": ""} for ret, rolls in baru.values() for rid, no in rolls]
        return await db[COLL].find_one_and_update(
            {"id": m["id"], "status": DRAFT},
            {**atomic_claim.finish_set({"updated_at": at}), "$push": {"rolls": {"$each": tambah}}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except Exception:
        for ret_id, rids in diambil:
            await _lepas_roll(ret_id, rids, m["id"])
        await atomic_claim.release(COLL, m["id"])
        raise


async def remove_roll(manifest_id: str, roll_id: str, actor: Dict[str, Any], *,
                      sekarang: Optional[str] = None) -> Dict[str, Any]:
    m = await get(manifest_id)
    _wajib_draf(m)
    row = next((x for x in m.get("rolls") or [] if roll_id in (x["roll_id"], x.get("roll_no"))), None)
    if not row:
        raise HTTPException(status_code=404, detail="Roll tidak termasuk kiriman ini.")
    await _belum_berangkat(m, [row])
    await atomic_claim.claim(COLL, m["id"], "return_manifest_roll_remove", precondition={"status": DRAFT},
                             actor=_who(actor), niat=niat_isian(actor, roll_id=roll_id))
    try:
        await _lepas_roll(row["return_id"], [row["roll_id"]], m["id"])
        return await db[COLL].find_one_and_update(
            {"id": m["id"]}, {**atomic_claim.finish_set({"updated_at": sekarang or now_iso()}),
                              "$pull": {"rolls": {"roll_id": row["roll_id"]}}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except Exception:
        await atomic_claim.release(COLL, m["id"])
        raise


async def cancel(manifest_id: str, reason: str, actor: Dict[str, Any], *,
                 sekarang: Optional[str] = None) -> Dict[str, Any]:
    m = await get(manifest_id)
    if m.get("status") != DRAFT:
        raise HTTPException(status_code=409, detail=f"Kiriman {m['number']} sudah {_label(m)} — tidak bisa dibatalkan.")
    alasan = str(reason or "").strip()
    if len(alasan) < 5:
        raise galat(400, "ALASAN_WAJIB", PESAN_ALASAN_BATAL)
    await _belum_berangkat(m, m.get("rolls") or [])
    at, who = sekarang or now_iso(), _who(actor)
    await atomic_claim.claim(COLL, m["id"], "return_manifest_cancel", precondition={"status": DRAFT}, actor=who,
                             niat=niat_isian(actor, reason=alasan))
    try:
        for ret_id, rr in _kelompok(m.get("rolls") or []).items():
            await _lepas_roll(ret_id, [r["roll_id"] for r in rr], m["id"])
        return await db[COLL].find_one_and_update(
            {"id": m["id"]},
            {**atomic_claim.finish_set({"status": CANCELLED, "cancel_reason": alasan[:500], "cancelled_by": who,
                                        "cancelled_at": at, "updated_at": at}),
             "$push": {"status_history": sh.entry(CANCELLED, user=who, at=at, note=alasan)}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    except Exception:
        await atomic_claim.release(COLL, m["id"])
        raise


# ─── Berangkat & tiba (`return_manifest_trip`) · uang (`return_manifest_cost`, `return_qc2_ongkir`) ───────────────
async def dispatch(manifest_id: str, actor: Dict[str, Any], *, isian: Optional[Dict[str, Any]] = None,
                   sekarang: Optional[str] = None) -> Dict[str, Any]:
    from services import return_manifest_trip as trip
    return await trip.dispatch(manifest_id, actor, isian=isian, sekarang=sekarang)


async def receive(manifest_id: str, codes: List[str], warehouse_id: str, actor: Dict[str, Any], *,
                  sekarang: Optional[str] = None) -> Dict[str, Any]:
    from services import return_manifest_trip as trip
    return await trip.receive(manifest_id, codes, warehouse_id, actor, sekarang=sekarang)


async def set_cost(manifest_id: str, amount: float, vat_amount: float, pay_account_code: str, actor: Dict[str, Any],
                   *, pay_account_id: str = "", sekarang: Optional[str] = None) -> Dict[str, Any]:
    from services import return_manifest_cost as rmc
    return await rmc.set_cost(manifest_id, amount, vat_amount, pay_account_code, actor, pay_account_id=pay_account_id, sekarang=sekarang)


async def mark_billed(return_id: str, entry_id: str, reference: str, actor: Dict[str, Any], *,
                      sekarang: Optional[str] = None) -> Dict[str, Any]:
    from services import return_qc2_ongkir as ong
    return await ong.mark_billed(return_id, entry_id, reference, actor, sekarang=sekarang)
