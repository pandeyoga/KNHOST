"""L08 LN-081 — perjalanan fisik barang retur per roll (terima → kirim/dalam perjalanan → tiba),
terpisah dari izin, QC, disposisi stok dan penyelesaian uang. Lokasi berubah hanya lewat scan
berdokumen; tidak ada tombol "ubah gudang" instan.

RQC-T3 — retur pemeriksaan dua tahap (`flow="qc2"`, spec §5.3) menambah tahap pemegang barang (`picked_up` AMB,
`handover` SRH → lokasi `with_holder`) dan pengembalian ke pelanggan (`returned` KMB → `returned_to_customer`); tahap
barang dokumen (`goods_stage`) ditulis bersama pindainya lalu dihitung ulang `return_qc2_flow.refresh_goods_stage`. Retur lama
tidak tersentuh (tahap baru ditolak, gerbang & aturan lama apa adanya).

RQC-T5 (spec §5.5(5)) — retur qc2: pindai `received` → nilai dalam perjalanan roll itu mendarat
(`return_qc2_transit.land_after_receive`); `arrived` memindah roll karantina retur yang SUDAH bernilai juga
(`move(include_valued=True)`); tahap `lost` (HLG → `lost`) hanya lewat "Tandai hilang" (`return_qc2_transit.mark_lost`,
`internal=True`)."""
from typing import Any, Dict, List, Optional

from core_utils import new_id, now_iso
from db import db
from services import return_qc2_flow as qflow
from services.warehouse_profile_service import QC_AREA_ROLES

STAGE_LABEL = {"received": "Diterima di gudang", "dispatched": "Dikirim · dalam perjalanan",
               "arrived": "Tiba di gudang tujuan",
               # RQC-T3 — tahap khusus retur qc2 (spec §5.3): pemegang barang & pengembalian ke pelanggan
               "picked_up": "Diambil dari pelanggan", "handover": "Pindah pemegang",
               "returned": "Dikembalikan ke pelanggan",
               "lost": "Hilang di perjalanan",   # RQC-T5
               "found": "Ketemu lagi"}   # P2-C
DOC_PREFIX = {"received": "TRM", "dispatched": "SJ", "arrived": "TBA", "picked_up": "AMB", "handover": "SRH",
              "returned": "KMB", "lost": "HLG", "found": "KTM"}
OPEN_STATES = {"pending_approval", "approved", "inspecting", "inspected"}
# PREP-C (K-GDG-04) — area QC barang retur = gedung ber-peran `inspection` (tempat inspeksi; kini Gedung Retur RCM)
# atau `return` lama. Dulu {"return", "qc"}: "qc" bukan peran gedung yang sah sehingga tidak pernah cocok.
QC_ROLES = QC_AREA_ROLES
# RQC-T3 — tahap pindai yang hanya sah untuk retur qc2; dua yang pertama wajib menyebut pemegang.
QC2_STAGES = ("picked_up", "handover", "returned", "lost", "found")
HOLDER_STAGES = ("picked_up", "handover")
#: RQC-T5 — tahap yang hanya ditulis langkah lain (bukan pindai bebas): `lost` lewat "Tandai hilang" (jurnal penghapusan
#: nilai dalam perjalanan, izin `sales_return.post`) dan `found` lewat "Batalkan hilang" (P2-C, jurnalnya dibalik).
INTERNAL_STAGES = ("lost", "found")
#: tahap yang masih sah untuk barang yang harus dikembalikan (retur qc2 ditolak/dibatalkan, roll tertolak): roll dalam
#: kiriman dicatat tiba dulu, lalu dikembalikan ke pelanggan (`returned` hanya dari pemegang / gudang).
RETURN_PATH_STAGES = ("arrived", "returned")
LOC_LABEL = {"with_holder": "dibawa pemegang", "returned_to_customer": "dikembalikan ke pelanggan",
             "lost": "hilang di perjalanan"}


class JourneyConflict(Exception):
    pass


class BarangTidakDiTempat(ValueError):
    """RQC-T3 — roll tidak berada di lokasi asal pindai (dipetakan ke 409 `BARANG_TIDAK_DI_TEMPAT`, spec §12)."""

    def __init__(self, roll: str, tempat: str):
        self.roll, self.tempat = roll, tempat
        super().__init__(f"Roll {roll} tidak berada di {tempat} — pindai di lokasi asal.")


def _claimed_rolls(ret: Dict[str, Any]) -> List[str]:
    return [r for it in ret.get("items", []) for r in (it.get("roll_ids") or [])]


async def _resolve_codes(ret: Dict[str, Any], codes: List[str], extra: Optional[List[str]] = None) -> List[str]:
    """Kode hasil scan → roll_id milik retur ini (id, nomor roll, atau tag RFID/EPC). `extra` = roll lain milik retur
    yang juga dikenali (RQC-T3: roll tertolak saat dikembalikan ke pelanggan)."""
    claimed = _claimed_rolls(ret) + list(extra or [])
    rolls = await db.inventory_rolls.find({"id": {"$in": claimed}},
                                          {"_id": 0, "id": 1, "roll_no": 1, "rfid_tag_id": 1}).to_list(500)
    index: Dict[str, str] = {}
    for r in rolls:
        for k in (r["id"], r.get("roll_no"), r.get("rfid_tag_id")):
            if k:
                index[str(k).strip().upper()] = r["id"]
    tags = await db.rfid_tags.find({"roll_id": {"$in": claimed}}, {"_id": 0, "roll_id": 1, "epc": 1, "id": 1}).to_list(500)
    for t in tags:
        for k in (t.get("epc"), t.get("id")):
            if k:
                index[str(k).strip().upper()] = t["roll_id"]
    out, unknown = [], []
    for c in codes:
        rid = index.get(str(c or "").strip().upper())
        (out if rid else unknown).append(rid or c)
    if unknown:
        raise ValueError(f"Kode tidak termasuk roll retur ini: {', '.join(map(str, unknown))}.")
    return list(dict.fromkeys(out))


async def _wh(wid: str) -> Dict[str, Any]:
    w = await db.warehouses.find_one({"id": wid}, {"_id": 0, "id": 1, "name": 1, "roles": 1})
    if not w:
        raise ValueError("Gudang tidak ditemukan.")
    return w


def _transition_qc2(stage: str, where: Optional[str], no: str, toko: str, may_return: bool) -> None:
    """RQC-T3 — aturan tahap qc2 (spec §5.3): ambil dari lokasi kosong; pindah pemegang dari pelanggan/pemegang;
    kembalikan dari pemegang/gudang hanya bila retur ditolak/dibatalkan atau roll tertolak."""
    if stage == "picked_up" and where is not None:
        raise BarangTidakDiTempat(no, toko or "pelanggan")
    if stage == "handover" and where not in (None, "with_holder"):
        raise BarangTidakDiTempat(no, f"{toko or 'pelanggan'} atau pemegang barang")
    if stage == "returned":
        if not may_return:
            raise ValueError(f"Roll {no} tidak bisa dikembalikan ke pelanggan: hanya untuk retur yang ditolak/"
                             "dibatalkan atau roll yang ditolak.")
        if where not in ("with_holder", "received", "arrived"):
            raise BarangTidakDiTempat(no, "pemegang barang atau gudang KN")
    if stage == "lost" and where not in (None, "with_holder"):   # RQC-T5 — hilang sebelum tiba di gudang KN
        raise BarangTidakDiTempat(no, f"{toko or 'pelanggan'} atau pemegang barang")
    if stage == "found" and where != "lost":
        raise ValueError(f"Roll {no} tidak tercatat hilang.")


def _sebelum_hilang(ret: Dict[str, Any], rid: str, doc_no: str, now: str) -> Optional[Dict[str, Any]]:
    """P2-C — lokasi roll sebelum ditandai hilang: pemegang terakhirnya, atau None (masih di pelanggan)."""
    for e in reversed(ret.get("journey_events") or []):
        if rid in (e.get("roll_ids") or []) and e.get("stage") not in ("lost", "found"):
            return {"stage": "with_holder", "holder": e["holder"], "doc_no": doc_no, "at": now,
                    **({"doc_ref": e["doc_ref"]} if e.get("doc_ref") else {})} if e.get("holder") else None
    return None


def _transition(stage: str, cur: Optional[Dict[str, Any]], wid: str, to_wid: str, no: str,
                qc2: bool = False) -> None:
    where = (cur or {}).get("stage")
    if stage == "received" and where is not None and not (qc2 and where == "with_holder"):
        raise ValueError(f"Roll {no} sudah diterima ({STAGE_LABEL.get(where) or LOC_LABEL.get(where, where)}). "
                         "Pindah gudang dilakukan lewat scan kirim → tiba.")
    if stage == "dispatched":
        if where not in ("received", "arrived"):
            raise ValueError(f"Roll {no} belum berada di gudang (scan terima dulu).")
        if to_wid == cur.get("warehouse_id"):
            raise ValueError(f"Gudang tujuan roll {no} sama dengan lokasinya sekarang.")
    if stage == "arrived":
        if where != "in_transit":
            raise ValueError(f"Roll {no} tidak sedang dalam perjalanan.")
        if wid != cur.get("to_warehouse_id"):
            raise ValueError(f"Roll {no} dikirim ke {cur.get('to_warehouse_name')}, bukan ke gudang ini.")


def _holder(holder: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    h = holder or {}
    if not h.get("type") or not str(h.get("name") or "").strip():
        raise ValueError("Sebutkan pemegang barang (jenis dan nama).")
    return {"type": h["type"], "name": str(h["name"]).strip(), "user_id": h.get("user_id") or "",
            "manifest_id": h.get("manifest_id") or ""}


async def scan(return_id: str, stage: str, codes: List[str], warehouse_id: str, actor: str,
               to_warehouse_id: str = "", carrier: str = "", note: str = "", *,
               holder: Optional[Dict[str, Any]] = None, doc_ref: str = "",
               sekarang: Optional[str] = None, internal: bool = False) -> Dict[str, Any]:
    """Satu pindai berdokumen. RQC-T3 (retur qc2 saja): tahap `picked_up` (AMB) / `handover` (SRH) → lokasi
    `with_holder` + `holder = {type, name, user_id, manifest_id}` tanpa gudang; `received` juga dari `with_holder`;
    `returned` (KMB) → `returned_to_customer`, hanya untuk retur ditolak/dibatalkan atau roll tertolak (kodenya ikut
    dikenali). Gerbang: status terbuka ATAU barang qc2 masih berjalan (`goods_open`); retur yang ditolak/dibatalkan
    hanya menerima `arrived` (roll dalam kiriman mendarat), `returned`, dan `received` dari pemegangnya (G4-B: ditaruh dulu di
    gudang, tanpa masuk stok); kode roll tertolak dikenali untuk tahap itu. Alur lama yang ditolak di truk (`pulang_lama`) sama.
    `doc_ref` = dokumen pemicu (mis. nomor kiriman). Sesudah tulisan → `refresh_goods_stage`."""
    if stage not in STAGE_LABEL:
        raise ValueError(f"Tahap scan tidak dikenal: {stage}.")
    if stage in INTERNAL_STAGES and not internal:   # RQC-T5 — `lost` hanya lewat "Tandai hilang" (jurnal + izin)
        raise ValueError("Roll hilang dicatat lewat tombol Tandai hilang di detail retur, bukan pindai.")
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise LookupError("Retur tidak ditemukan")
    qc2 = qflow.is_qc2(ret)
    from services.posisi_retur import pulang_lama
    lama = pulang_lama(ret)   # G4-B — alur lama yang ditolak selagi barangnya di truk
    if stage in QC2_STAGES and not qc2 and not (lama and stage == "returned"):
        raise ValueError(f"Tahap '{STAGE_LABEL[stage]}' hanya untuk retur pemeriksaan dua tahap.")
    if not (ret.get("status") in OPEN_STATES or lama or (qc2 and (stage == "found" or qflow.goods_open(ret)))):
        raise ValueError("Scan perjalanan hanya untuk retur yang sudah diajukan dan belum diselesaikan. "
                         "Sesudah penyelesaian, pindahkan roll lewat Transfer Gudang.")
    ended = lama or (qc2 and ret.get("status") in qflow.END_STATUSES)
    if ended and stage not in (*RETURN_PATH_STAGES, "received"):
        raise ValueError(f"Retur {ret.get('number', '')} sudah ditolak/dibatalkan — barangnya hanya bisa diterima dulu di gudang "
                         "lalu dikembalikan ke pelanggan.")
    if not codes:
        raise ValueError("Scan minimal satu roll.")
    if stage == "returned" and len((note or "").strip()) < 5:
        raise ValueError("Tulis catatan pengembalian ke pelanggan (minimal 5 huruf).")
    who = _holder(holder) if stage in HOLDER_STAGES else None
    rejected = qflow.rejected_roll_ids(ret) if qc2 else []
    rids = await _resolve_codes(ret, codes, extra=rejected if ended or stage in RETURN_PATH_STAGES else None)
    wh = await _wh(warehouse_id) if warehouse_id or stage not in QC2_STAGES else {}
    to = await _wh(to_warehouse_id) if stage == "dispatched" else None
    locs = dict(ret.get("roll_locations") or {})
    rolls = await db.inventory_rolls.find({"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "grade": 1, "warehouse_id": 1}).to_list(None)
    nos = {r["id"]: r.get("roll_no") or r["id"] for r in rolls}
    if qc2 and stage in qflow.STAGES_DISKON_DITOLAK:   # RQC-T4 — roll Diskon: barang tetap di pelanggan (409)
        qflow.tolak_roll_diskon(ret, rids, nos)
    if qc2 and stage in ("dispatched", "handover"):   # RQC-T6 — roll di kiriman terbuka hanya berangkat lewat kirimannya
        from services.return_manifest_service import tolak_roll_dikunci
        tolak_roll_dikunci(ret, rids, nos, doc_ref)
    diskon = qflow.diskon_roll_ids(ret) if qc2 else []   # RQC-T4 — roll Diskon yang dipegang KN boleh dikembalikan
    ulang: List[str] = []   # RQC-FIX T4 — terima ulang: lokasi sudah "diterima" tetapi stok karantina retur gagal
    for rid in rids:
        di = (locs.get(rid) or {}).get("stage") or ("with_holder" if lama else None)
        if stage in QC2_STAGES:
            _transition_qc2(stage, di, nos.get(rid, rid), ret.get("customer_name", ""), ended or rid in rejected or rid in diskon)
        elif ended and stage == "received":   # G4-B — hanya yang memang kita bawa; barang pelanggan, tidak masuk stok
            if di != "with_holder":
                raise BarangTidakDiTempat(nos.get(rid, rid), "pemegang barang")
        elif qc2 and stage == "received" and await _perlu_terima_ulang(ret, locs.get(rid), warehouse_id, rid):
            ulang.append(rid)
        else:
            _transition(stage, locs.get(rid), warehouse_id, to_warehouse_id, nos.get(rid, rid), qc2)
    if ulang:
        rids = [r for r in rids if r not in ulang]
        if not rids:   # hanya perbaikan: lokasi & jejak pindai tetap, penerimaan stok diulang
            out = await _terima_ulang(ret, ulang, locs, warehouse_id, actor, nos, sekarang)
            out["goods_stage"] = await qflow.refresh_goods_stage(return_id)
            return out
    if stage in ("received", "dispatched") and not ended:
        # ATURAN-GUDANG — barangnya baru datang atau baru mau dikirim ke gudang itu. Yang sudah di jalan tetap bisa mendarat, dan yang pulang ke gudang
        # asalnya tidak ditahan. Gradenya baru dinilai QC retur.
        from services import placement_rules as pr
        await pr.tolak_bila_melanggar(to_warehouse_id if stage == "dispatched" else warehouse_id, [
            {"product_id": r.get("product_id"), "owner_entity_id": ret.get("entity_id"), "gudang_asal": r.get("warehouse_id")} for r in rolls if r["id"] in rids],
            singgah=pr.RETUR, mutu=False, saran="Terima di gudang lain.")
    rev = int(ret.get("journey_rev") or 0)
    n = sum(1 for e in (ret.get("journey_events") or []) if e.get("stage") == stage) + 1
    now = sekarang or now_iso()
    doc_no = f"{ret.get('number', return_id)}/{DOC_PREFIX[stage]}-{n}"
    event = {"id": new_id("rjev"), "stage": stage, "label": STAGE_LABEL[stage], "doc_no": doc_no,
             "roll_ids": rids, "roll_nos": [nos.get(r, r) for r in rids],
             "warehouse_id": warehouse_id if wh else "", "warehouse_name": wh.get("name", ""),
             "to_warehouse_id": to_warehouse_id if to else "", "to_warehouse_name": (to or {}).get("name", ""),
             "carrier": (carrier or "").strip(), "note": (note or "").strip(), "by": actor, "at": now}
    if who:
        event["holder"] = who
    if doc_ref:
        event["doc_ref"] = doc_ref
    for rid in rids:
        if stage == "dispatched":
            locs[rid] = {"stage": "in_transit", "from_warehouse_id": warehouse_id,
                         "from_warehouse_name": wh.get("name", ""), "to_warehouse_id": to_warehouse_id,
                         "to_warehouse_name": to.get("name", ""), "doc_no": doc_no, "at": now}
        elif who:   # RQC-T3 — dipegang orang (sales / armada / ekspedisi), tanpa gudang
            locs[rid] = {"stage": "with_holder", "holder": who, "doc_no": doc_no, "at": now}
        elif stage == "found":
            locs[rid] = _sebelum_hilang(ret, rid, doc_no, now)
        elif stage in ("returned", "lost"):   # RQC-T5 — `lost`: hilang di perjalanan (sesudah nota kredit)
            locs[rid] = {"stage": "returned_to_customer" if stage == "returned" else "lost",
                         "from_stage": (locs.get(rid) or {}).get("stage"), "doc_no": doc_no, "at": now}
        else:
            locs[rid] = {"stage": stage, "warehouse_id": warehouse_id, "warehouse_name": wh.get("name", ""),
                         "is_qc_area": bool(QC_ROLES & set(wh.get("roles") or [])), "doc_no": doc_no, "at": now}
        if doc_ref:
            locs[rid]["doc_ref"] = doc_ref
    locs = {k: v for k, v in locs.items() if v}
    upd: Dict[str, Any] = {"roll_locations": locs, "updated_at": now if sekarang is None else now_iso()}
    if stage in ("received", "arrived") and not ret.get("goods_arrived_at") and not lama:
        upd["goods_arrived_at"] = now
    if lama and stage == "returned" and all((locs.get(r) or {}).get("stage") == "returned_to_customer" for r in _claimed_rolls(ret)):
        upd["jemput.dikembalikan_pada"] = now
    naik = {}
    if qc2:   # G6-C — tahap barang ikut tulisan lokasinya, jadi tetap benar walau server mati sesudah pindai ini
        upd.update(await qflow.nilai_tahap({**ret, **upd}, db))
        naik = {"$inc": {"goods_rev": 1}}   # penyegar yang membaca sebelum pindai ini kalah lalu membaca ulang
    # G6-C — ditandai SEBELUM pindainya tercatat: di titik mana pun servernya mati, penerimaannya tampil di Posting Gagal.
    from services import return_qc2_transit as _rq2t
    tanpa_stok = ended and stage == "received"   # G4-B — barang pelanggan yang dititip di gudang, bukan stok kita
    mulai = await _rq2t.tandai_terima(return_id, rids) if qc2 and stage == "received" and not ended else ""
    niat = None
    if stage in ("received", "arrived", "returned"):   # stok dan kabarnya menyusul sesudah pindai tercatat
        from services import niat as _niat
        niat = await _niat.mulai("pindai_retur", return_id, entity_id=ret.get("entity_id", ""), actor={"name": actor},
                                 number=doc_no, isi={"event_id": event["id"], "stage": stage, "roll_ids": rids, "tanpa_stok": tanpa_stok,
                                                     "warehouse_id": warehouse_id, "doc_no": doc_no, "by": actor})
    res = await db.sales_returns.find_one_and_update(
        {"id": return_id, "status": ret["status"],
         "journey_rev": ret.get("journey_rev") if "journey_rev" in ret else {"$exists": False}},
        {"$set": {**upd, "journey_rev": rev + 1}, "$push": {"journey_events": event}, **naik},
        projection={"_id": 0}, return_document=True)
    if not res:
        await _rq2t.batal_tandai(return_id, rids, mulai)
        if niat:
            await _niat.tutup(niat, batal=True)
        raise JourneyConflict("Retur ini baru saja discan oleh pengguna lain. Muat ulang lalu ulangi scan.")
    out = {"event": event, "roll_locations": res.get("roll_locations", {})}
    # FIX-6 (keputusan pemilik 10 Nov, D5) — barang retur MASUK STOK saat dipindai diterima: karantina retur di gudang
    # pindai (tidak tersedia dijual; nilai & jurnal tetap saat settle). Tiba di gudang lain → ikut pindah gudang.
    # Sesudah CAS dokumen (pindai ganda sudah ditolak di atas); kegagalan TERLIHAT di hasil, tidak membatalkan pindai —
    # penyelesaian tetap aman (roll yang belum masuk karantina diproses jalur lama saat settle, tanpa jurnal ganda).
    # `returned` (RQC-T3): karantina retur roll ini (bila masih ada) dibalik — barang milik pelanggan lagi.
    # G6-C — server mati atau galat di sini tercatat di niatnya: diteruskan penyapu / tombol di Posting Gagal.
    if stage in ("received", "arrived", "returned") and not tanpa_stok:
        try:
            out["stock_intake"] = await _stok_pindai(res, stage, rids, warehouse_id, actor, doc_no)
        except Exception as exc:  # noqa: BLE001 — dicatat & dikembalikan
            import logging
            logging.getLogger(__name__).error("[return-intake] %s %s gagal: %s", ret.get("number"), stage, exc)
            out["stock_intake_error"] = str(exc)[:300]
            await _niat.gagal(niat, exc)
        if qc2 and stage == "received":   # RQC-T5 — nilai dalam perjalanan roll yang baru masuk karantina mendarat
            out["transit_landed"] = await _rq2t.land_after_receive(
                res, (out.get("stock_intake") or {}).get("received") or [], actor, sekarang=sekarang)
    if ulang:   # RQC-FIX T4 — roll lain di pindai yang sama yang penerimaan stoknya dulu gagal
        perbaikan = await _terima_ulang(res, ulang, locs, warehouse_id, actor, nos, sekarang)
        out["intake_repaired"] = perbaikan["intake_repaired"]
        out["transit_landed"] = list(out.get("transit_landed") or []) + perbaikan["transit_landed"]
        if perbaikan.get("stock_intake_error"):
            out["stock_intake_error"] = perbaikan["stock_intake_error"]
    if qc2:   # RQC-T3 — dihitung ulang sesudah semuanya (nasib/QC yang berubah di sela pindai ini ikut terbaca)
        out["goods_stage"] = await qflow.refresh_goods_stage(return_id)
    from services import kabar_retur   # G4-B — yang menunggu dan yang harus menerima
    await kabar_retur.pindai({**res, **({"goods_stage": out["goods_stage"]} if qc2 else {})}, event)
    if niat and (tanpa_stok or "stock_intake" in out):   # terakhir: server yang mati sebelum ini tetap meneruskan stok dan kabarnya
        await _niat.tutup(niat)
    return out


async def _stok_pindai(ret: Dict[str, Any], stage: str, rids: List[str], wid: str, actor: str, doc_no: str) -> Dict[str, Any]:
    """Roll karantina retur mengikuti pindainya. Aman diulang."""
    from services import return_intake_service as _intake
    if stage == "received":
        return await _intake.receive(ret, rids, wid, actor, doc_no)
    if stage == "returned":
        return await _intake.reverse(ret, rids, actor, f"dikembalikan ke pelanggan ({doc_no})")
    return await _intake.move(ret, rids, wid, actor, doc_no, include_valued=qflow.is_qc2(ret))   # RQC-T5 — qc2: roll bernilai ikut


async def lanjutkan_pindai(n: Dict[str, Any], _aktor: Dict[str, Any]) -> None:
    """Pelanjut `niat.PELANJUT_NIAT` — pindai yang stoknya belum sempat (atau gagal) ikut. Pindainya tidak pernah tercatat →
    tidak ada yang terjadi. Roll yang sesudah itu sudah dipindai lagi mengikuti pindai terakhirnya; kabarnya terkirim satu kali."""
    from services import kabar_retur
    from services import niat as _niat
    from services import return_intake_service as _intake
    from services import return_qc2_transit as _rq2t
    isi = n["isi"]
    ret = await db.sales_returns.find_one({"id": n["doc_id"]}, {"_id": 0}) or {}
    event = next((e for e in ret.get("journey_events") or [] if e.get("id") == isi["event_id"]), None)
    if not event:
        await _niat.tutup(n, batal=True)
        return
    lokasi = ret.get("roll_locations") or {}
    rids = [r for r in isi["roll_ids"] if (lokasi.get(r) or {}).get("doc_no") == isi["doc_no"]]
    titipan = isi["stage"] == "received" and (isi.get("tanpa_stok") or ret.get("status") in qflow.END_STATUSES)
    if titipan:   # returnya sudah ditolak atau dibatalkan: barangnya milik pelanggan, tidak masuk stok
        pass
    elif isi["stage"] == "received" and qflow.is_qc2(ret):   # pintu yang sama dengan pindai terima ulang, berikut nilainya
        for rid in rids:
            await _rq2t.tuntaskan_terima(ret, {"status": "open", "roll_id": rid}, isi["by"])
    elif rids:
        await _stok_pindai(ret, isi["stage"], rids, isi["warehouse_id"], isi["by"], isi["doc_no"])
    await _intake.saldo_ulang(ret["id"])
    if qflow.is_qc2(ret):
        ret["goods_stage"] = await qflow.refresh_goods_stage(ret["id"])
    if rids:
        await kabar_retur.pindai(ret, event)
    await _niat.tutup(n)


#: RQC-FIX T4 — teks perbaikan penerimaan stok yang gagal (layar pindai, panel Nasib barang, langkah nasib)
PESAN_STOK_GAGAL = ("Roll {roll} tercatat diterima di {gudang} tetapi belum masuk stok karantina retur. Pindai terima "
                    "ulang roll ini di gudang itu untuk memperbaikinya.")
PESAN_TERIMA_ULANG_GAGAL = "Penerimaan stok roll {roll} masih gagal: {galat}"


async def _perlu_terima_ulang(ret: Dict[str, Any], cur: Optional[Dict[str, Any]], wid: str, rid: str) -> bool:
    """RQC-FIX T4 — retur qc2: pindai DITERIMA ulang atas roll yang lokasinya sudah diterima/tiba DI GUDANG INI tetapi
    tidak punya roll karantina retur (`stock_intake_error` / CAS `_intake.receive` terlewat) = perbaikan, bukan galat
    "sudah diterima". Tanpa itu nilai dalam perjalanan tidak bisa mendarat/dihapus dan nasib tertahan selamanya."""
    from services import return_intake_service as _intake
    cur = cur or {}
    if cur.get("stage") not in ("received", "arrived") or not wid or cur.get("warehouse_id") != wid:
        return False
    return not await _intake.has_intake(ret["id"], rid)


async def _terima_ulang(ret: Dict[str, Any], rids: List[str], locs: Dict[str, Any], wid: str, actor: str,
                        nos: Dict[str, str], sekarang: Optional[str]) -> Dict[str, Any]:
    """RQC-FIX T4 — ulang penerimaan stok (karantina retur, nomor dokumen = pindai asal lokasi itu) lalu pendaratan nilai
    dalam perjalanan. Lokasi roll dan jejak pindai tidak berubah. Roll yang tetap tanpa karantina → `stock_intake_error`
    (status roll tidak lagi `delivered`, dsb. — tampil di layar pindai)."""
    import logging
    from services import atomic_claim as saga
    from services import return_intake_service as _intake
    from services import return_qc2_transit as _rq2t
    diterima: List[Dict[str, Any]] = []
    galat: List[str] = []
    # Tanpa CAS dokumen (lokasi tidak berubah): dua pindai ulang bersamaan diserialkan kunci saga — yang kalah 409, bukan
    # dua roll anak karantina untuk roll klaim yang sama. Kunci dilepas sesudah penerimaan (berhasil atau gagal).
    lama = (await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0, saga.LOCK: 1}) or {}).get(saga.LOCK) or {}
    if lama.get("action") == "sales_return_intake_repair" and saga.terhenti(lama):   # perbaikan sebelumnya mati di tengah
        await saga.release("sales_returns", ret["id"], lama["token"])
    kunci = (await saga.claim("sales_returns", ret["id"], "sales_return_intake_repair", actor=actor))[saga.LOCK]["token"]
    try:
        for rid in rids:
            doc_no = (locs.get(rid) or {}).get("doc_no") or ""
            try:
                diterima += (await _intake.receive(ret, [rid], wid, actor, doc_no)).get("received") or []
            except Exception as exc:  # noqa: BLE001 — dicatat & dikembalikan, sama dengan pindai pertama
                logging.getLogger(__name__).error("[return-intake] %s terima ulang %s gagal: %s", ret.get("number"),
                                                  rid, exc)
                galat.append(PESAN_TERIMA_ULANG_GAGAL.format(roll=nos.get(rid, rid), galat=str(exc)[:200]))
                continue
            if not await _intake.has_intake(ret["id"], rid):
                roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0, "status": 1}) or {}
                galat.append(PESAN_TERIMA_ULANG_GAGAL.format(
                    roll=nos.get(rid, rid), galat=f"status roll '{roll.get('status') or '-'}' (bukan 'delivered')"))
    finally:
        await saga.release("sales_returns", ret["id"], kunci)
    landed = await _rq2t.land_after_receive(ret, diterima, actor, sekarang=sekarang)
    loc0 = locs.get(rids[0]) or {}
    out: Dict[str, Any] = {
        "event": {"stage": "received", "label": "Terima ulang (perbaikan stok karantina)", "doc_no": loc0.get("doc_no", ""),
                  "roll_ids": rids, "roll_nos": [nos.get(r, r) for r in rids], "warehouse_id": wid,
                  "warehouse_name": loc0.get("warehouse_name", ""), "repair": True},
        "roll_locations": locs, "stock_intake": {"received": diterima}, "intake_repaired": diterima,
        "transit_landed": landed}
    if galat:
        out["stock_intake_error"] = " · ".join(galat)[:300]
    return out


def assert_ready_for_qc(ret: Dict[str, Any]) -> None:
    """QC tidak boleh mendahului barang: setiap roll klaim wajib sudah discan terima/tiba di gudang.

    F-12 (uji pra-UAT 2026-10-21) — retur tanpa scan apa pun dulu lolos ("belum discan = tidak
    diperiksa"). Keputusan pemilik: tidak adanya scan bukan alasan melewati penerimaan, jadi
    roll tanpa lokasi = belum diterima. Baris tanpa roll (qty saja / data lama) tidak bisa discan;
    penerimaannya dibuktikan tonggak "Barang sampai" (`goods_arrived_at`, juga terisi oleh scan).
    Diskon dari foto/video (KLR-06) tidak lewat QC fisik, jadi tidak melewati gerbang ini."""
    locs = ret.get("roll_locations") or {}
    claimed = list(dict.fromkeys(_claimed_rolls(ret)))
    unreceived = [rid for rid in claimed if (locs.get(rid) or {}).get("stage") is None]
    in_transit = [rid for rid in claimed if (locs.get(rid) or {}).get("stage") == "in_transit"]
    if unreceived:
        raise ValueError(f"Scan terima barang retur dulu — {len(unreceived)} dari {len(claimed)} roll belum "
                         "diterima di gudang. QC baru bisa dimulai/diselesaikan sesudah barangnya ada.")
    if in_transit:
        raise ValueError(f"{len(in_transit)} roll masih dalam perjalanan ke gudang lain. "
                         "Scan tiba di gudang tujuan dulu sebelum QC.")
    rollless = any(not (it.get("roll_ids") or []) for it in ret.get("items") or [])
    if rollless and not ret.get("goods_arrived_at"):
        raise ValueError("Scan terima barang retur dulu — baris retur tanpa roll belum tercatat sampai di gudang. "
                         "Catat barang dikirim/dijemput (panel Pengembalian barang) lalu Barang sampai sebelum QC.")


def roll_not_ready_for_qc(ret: Dict[str, Any], rid: str) -> str:
    """23 Okt — gerbang F-12 PER ROLL untuk SPK QC retur: roll boleh diperiksa begitu ROLL ITU sudah diterima/tiba
    di gudang (tidak menunggu roll lain). Kosong = siap; selain itu kalimat penolakan."""
    stage = ((ret.get("roll_locations") or {}).get(rid) or {}).get("stage")
    if stage is None:
        return "Scan terima roll ini dulu — QC retur baru bisa diisi sesudah barangnya diterima di gudang."
    if stage == "in_transit":
        return "Roll ini masih dalam perjalanan ke gudang lain — scan tiba di gudang tujuan dulu sebelum QC."
    return ""


def receipt_progress(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Keputusan owner 2026-10-21 (antrean meja Gudang) — ringkasan penerimaan fisik satu retur, tanpa uang:
    berapa roll klaim sudah di gudang / masih dalam perjalanan, dan apakah QC sudah boleh dimulai
    (gerbang yang SAMA dengan `assert_ready_for_qc`)."""
    locs = ret.get("roll_locations") or {}
    claimed = list(dict.fromkeys(_claimed_rolls(ret)))
    try:
        assert_ready_for_qc(ret)
        ready = True
    except ValueError:
        ready = False
    return {"rolls": len(claimed),
            "at_warehouse": sum(1 for r in claimed if (locs.get(r) or {}).get("stage") in ("received", "arrived")),
            "in_transit": sum(1 for r in claimed if (locs.get(r) or {}).get("stage") == "in_transit"),
            "rollless": any(not (it.get("roll_ids") or []) for it in ret.get("items") or []),
            "goods_arrived": bool(ret.get("goods_arrived_at")), "ready_for_qc": ready}


def physical_warehouse(ret: Dict[str, Any], roll_id: str) -> str:
    loc = (ret.get("roll_locations") or {}).get(roll_id) or {}
    return loc.get("warehouse_id", "") if loc.get("stage") in ("received", "arrived") else ""


def assert_settle_location(ret: Dict[str, Any], requested_wh: str) -> None:
    """Penyelesaian memasukkan stok di lokasi FISIK hasil scan, bukan gudang pilihan bebas."""
    locs = ret.get("roll_locations") or {}
    if not locs:
        return
    assert_ready_for_qc(ret)
    whs = {physical_warehouse(ret, r) for r in _claimed_rolls(ret)}
    if requested_wh and whs != {requested_wh}:
        raise ValueError("Gudang penerimaan mengikuti lokasi fisik hasil scan. Untuk memindah barang, "
                         "scan kirim → tiba di gudang tujuan (tidak bisa lewat pilihan gudang).")
