"""RQC-T10 — baris antrean meja untuk retur alur pemeriksaan dua tahap (`sales_returns.flow = "qc2"`).

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3 (tahap barang), §5.4 (izin per langkah),
§5.5(2)–(4), §9, §14 P7/P9. Modul ini HANYA membangun baris (bentuk `work_desk_service._row`); antreannya (`_queue`)
dipasang di pembangun meja, izinnya di `desk_queue_access` (blok `# RQC`), kelompok nominalnya di `nominal_registry`.

Meja Keuangan (`work_desk_service.finance_desk`):
* `retur_qc2_proses_uang` — `finance_rows`: retur qc2 `approved` (boleh retur, menunggu Finance memproses uang
  pelanggan). P7: QC Rancamalang boleh jalan dulu, tetapi roll tertahan karantina sampai Finance memproses — antrean ini
  membuat kelambatan itu terlihat. Hilang begitu semua roll diputus (status `*_settled` / `settled`). Nilai = perkiraan
  nilai klaim (`return_claim_values`, harga neto baris SO asal sebelum PPN), sama dengan antrean retur lain.
* `retur_ongkir_tagih` — `ongkir_rows`: entri `ongkir_pelanggan` berstatus `perlu_ditagih` (P9: Finance membuat nota
  debit lalu menandai ditagih, `POST /sales-returns/{id}/qc2/ongkir/{entri}/billed`). Satu baris per retur; nilai = Σ
  entri antre; rincian entri di `ongkir_entries`.
* `retur_klaim_periksa` — `claim_rows`: draf klaim pemasok/makloon (`return_supplier_claims` `draf`, `aktif`). Baris
  `ref_type = "return_supplier_claim"` (tab Klaim pemasok); retur asalnya di `return_id`.

Meja Admin Gudang (`work_desk_service.warehouse_admin_desk`) — antrean JUMLAH, tanpa nilai uang:
* `retur_qc2_menunggu_kiriman` — `shipment_wait_rows`: retur qc2 yang barangnya sudah dipegang KN tetapi belum naik
  kiriman ke Rancamalang. Keputusan pelaksana: dihitung PER ROLL — roll yang ditunggu (`expected_rolls`) bertahap
  `with_holder` (dipegang sales/armada/ekspedisi) atau `at_warehouse` (diterima di gudang bukan area QC) dan belum ada di
  kiriman terbuka (`manifest_rolls`). Jadi retur yang sebagian rollnya masih di pelanggan (`goods_stage = at_customer`)
  tetap muncul untuk roll yang sudah dipegang; retur yang semua roll tunggunya sudah di kiriman hilang. Retur
  ditolak/dibatalkan tidak di sini (barangnya dikembalikan, bukan dikirim).
* `retur_qc2_kembalikan` — `return_back_rows`: barang yang masih dipegang KN (`HELD_STAGES`) dan harus kembali ke
  pelanggan — retur ditolak/dibatalkan (semua roll yang pernah dipindai), atau roll yang ditolak per roll / diputus
  Finance "Diskon" (barang tetap milik pelanggan) = `return_qc2_flow.return_pending_rolls`. Disaring di DB lewat
  `goods_return_pending > 0` (jumlahnya, ditulis `refresh_goods_stage`); hilang sesudah pindai `returned`.

Meja Admin Sales dan Meja Saya sales pemilik pelanggan (G6-C) — antrean JUMLAH, tanpa nilai uang:
* `retur_belum_kembali` — `not_back_rows`: retur qc2 yang sudah disetujui dan masih punya roll yang belum tiba di gudang KN
  mana pun (`BELUM_TIBA`: masih di pelanggan, atau dibawa pemegang) dan belum naik kiriman. Di alur ini uang bisa keluar
  sebelum barang kembali, jadi baris tetap ada sesudah uangnya selesai dan hilang begitu semua roll diterima. Umur dan
  tanda terlambat dihitung dari tanggal rencana kembali, atau tanggal disetujui bila lebih akhir
  (`returns.barang_kembali_terlambat_hari` per PT). Saringannya diberikan pemanggil (PT, atau PT + pemilik pelanggan).

Ruang lingkup PT: `entity_ids` pembangun meja (`{"entity_id": {"$in": …}}`; daftar kosong = tidak ada baris).
"""
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List

from db import db
from services import return_qc2_flow as qflow
from services import return_state as st
from services.book_date import tanggal_buku

LIMIT = 500
#: proyeksi dokumen retur untuk baris meja: tanpa riwayat & lampiran (berat), sisanya dibutuhkan hitungan per roll
PROJ_RETUR = {"_id": 0, "journey_events": 0, "attachments": 0, "status_history": 0, "precheck": 0, "history": 0}
PERLU_TAGIH = "perlu_ditagih"   # = return_qc2_ongkir.PERLU (status entri `ongkir_pelanggan` yang antre ditagih)
KLAIM_DRAF = "draf"             # = return_supplier_claim_service.DRAF
STAGE_KIRIM = ("with_holder", "at_warehouse")
BELUM_TIBA = ("at_customer", "with_holder")   # = BELUM_TIBA di frontend `returns/qc2Labels.js`

HINT_UANG = ("Retur sudah diputus boleh. Proses uang pelanggan per roll (pengembalian dana, saldo pelanggan, tukar, "
             "diskon); barang boleh diperiksa QC Rancamalang lebih dulu, tetapi nasibnya menunggu uang diproses.")
HINT_ONGKIR = ("Ongkir kiriman retur yang ditanggung pelanggan tidak bisa dipotong dari pengembaliannya. Buat nota "
               "debit ke pelanggan, lalu tandai ditagih dengan nomor nota debitnya.")
HINT_KLAIM = ("Hasil QC menunjuk cacat dari pemasok/makloon. Periksa nilai klaim per roll dan ongkir, lalu teruskan "
              "(buat retur beli atau tandai diteruskan manual) atau batalkan.")
HINT_KIRIM = ("Barang retur sudah dipegang sales/armada/ekspedisi atau diterima di gudang terdekat, tetapi belum masuk "
              "kiriman ke Rancamalang. Buat kiriman di Retur › Kiriman ke Rancamalang.")
HINT_BELUM_KEMBALI = ("Retur sudah disetujui, barangnya belum sampai di gudang. Uang pelanggan bisa sudah keluar, jadi pastikan "
                      "barangnya benar-benar kembali.")
HINT_KEMBALI = ("Retur ditolak/dibatalkan (atau roll ditolak / diputus diskon) padahal barangnya dipegang KN. Antar "
                "kembali ke pelanggan lalu pindai Kembalikan ke pelanggan.")

#: label tahap barang (spec §5.3) untuk teks baris; `{pemegang}` / `{nama}` diisi dari lokasi roll
GOODS_LABEL = {"at_customer": "Masih di pelanggan", "with_holder": "Dibawa {pemegang}", "at_warehouse": "Di gudang {nama}",
               "in_transit": "Dalam kiriman ke Rancamalang", "at_qc": "Tiba di Rancamalang — menunggu QC",
               "qc_done": "Sudah QC — menunggu nasib barang", "done": "Tuntas",
               "returned_to_customer": "Dikembalikan ke pelanggan", "not_returning": "Barang tidak kembali (diskon)",
               "lost": "Hilang di perjalanan"}
PIHAK_KOSONG = {"pemasok": "Pemasok belum dipilih", "makloon": "Makloon belum dipilih"}
BADGE_PIHAK = {"pemasok": "pemasok", "makloon": "makloon"}


def _pt(entity_ids: Iterable[str]) -> Dict[str, Any]:
    return {"entity_id": {"$in": [e for e in (entity_ids or []) if e]}}


def _rolls(ret: Dict[str, Any]) -> List[str]:
    return list(dict.fromkeys(r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])))


def _loc(ret: Dict[str, Any], roll_id: str) -> Dict[str, Any]:
    return (ret.get("roll_locations") or {}).get(roll_id) or {}


def roll_label(ret: Dict[str, Any], roll_id: str, stage: str) -> str:
    """Label tahap satu roll (spec §5.3): pemegang / nama gudang dari lokasinya."""
    from services.return_custody_service import holder_label
    loc = _loc(ret, roll_id)
    teks = GOODS_LABEL.get(stage, stage)
    return teks.format(pemegang=holder_label(loc.get("holder")) or "pemegang", nama=loc.get("warehouse_name") or "")\
        .strip()


def goods_label(ret: Dict[str, Any]) -> str:
    """Label tahap barang dokumen (`goods_stage` tersimpan); pemegang/gudang diambil dari roll pertama di tahap itu."""
    stage = ret.get("goods_stage") or "at_customer"
    contoh = next((r for r in qflow.expected_rolls(ret) if qflow.roll_goods_stage(ret, r, {}) == stage), "")
    return roll_label(ret, contoh, stage) if contoh else GOODS_LABEL.get(stage, stage).split(" {")[0]


def _gabung(*bagian: Any) -> str:
    return " · ".join(str(x) for x in bagian if x)


def _ringkas_lokasi(ret: Dict[str, Any], rolls: List[str], stage_of) -> str:
    return ", ".join(dict.fromkeys(roll_label(ret, r, stage_of(r)) for r in rolls))


def _tertua(ret: Dict[str, Any], rolls: List[str], cadangan: str) -> str:
    waktu = [str(_loc(ret, r).get("at") or "") for r in rolls]
    return min([w for w in waktu if w], default=cadangan or "")


# ─── Meja Keuangan ──────────────────────────────────────────────────────────────────────────────────────────────────
async def finance_rows(entity_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Retur qc2 `approved` — menunggu Finance memproses uang pelanggan (terlama di atas)."""
    from services.work_desk_service import _age_days, _row, return_claim_values
    docs = await db.sales_returns.find({**_pt(entity_ids), "flow": qflow.QC2, "status": st.APPROVED}, PROJ_RETUR) \
        .sort("approved_at", 1).to_list(LIMIT)
    nilai = await return_claim_values(docs) if docs else {}
    out = []
    for r in docs:
        rolls = _rolls(r)
        diproses = len(set(r.get("roll_outcomes") or {}) & set(rolls))
        at = r.get("approved_at") or r.get("updated_at") or r.get("created_at")
        out.append(_row(
            ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r["id"], title=r.get("customer_name") or "—",
            subtitle=_gabung(r.get("order_number"), f"{len(rolls)} roll",
                             f"{diproses}/{len(rolls)} roll sudah diproses" if diproses else "", goods_label(r)),
            value=nilai.get(r["id"], 0.0), age_days=_age_days(at), at=at,
            badge="sebagian diproses" if diproses else "menunggu Finance", action="Proses uang", action_kind="open",
            entity_id=r.get("entity_id", "")))
    return out


async def ongkir_rows(entity_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Retur qc2 ber-entri `ongkir_pelanggan` `perlu_ditagih` — satu baris per retur, nilai = Σ entri antre (P9)."""
    from services.work_desk_service import _age_days, _row
    docs = await db.sales_returns.find({**_pt(entity_ids), "flow": qflow.QC2, "ongkir_pelanggan.status": PERLU_TAGIH},
                                       PROJ_RETUR).sort("updated_at", 1).to_list(LIMIT)
    out = []
    for r in docs:
        ent = [e for e in r.get("ongkir_pelanggan") or [] if e.get("status") == PERLU_TAGIH]
        if not ent:
            continue
        at = min([str(e.get("at") or "") for e in ent if e.get("at")], default="") or r.get("updated_at")
        kiriman = ", ".join(dict.fromkeys(e.get("manifest_number") for e in ent if e.get("manifest_number")))
        out.append(_row(
            ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r["id"], title=r.get("customer_name") or "—",
            subtitle=_gabung(r.get("order_number"), f"kiriman {kiriman}" if kiriman else "",
                             "ditanggung pelanggan — buat nota debit"),
            value=round(sum(float(e.get("amount") or 0) for e in ent), 2), age_days=_age_days(at), at=at,
            badge="perlu ditagih", action="Buka", action_kind="open", entity_id=r.get("entity_id", ""),
            extra={"customer_id": r.get("customer_id", ""),
                   "ongkir_entries": [{"id": e.get("id", ""), "manifest_number": e.get("manifest_number", ""),
                                       "amount": float(e.get("amount") or 0)} for e in ent]}))
    return out


async def claim_rows(entity_ids: Iterable[str]) -> List[Dict[str, Any]]:
    """Draf klaim pemasok/makloon (`draf`, `aktif`) menunggu diperiksa Finance (terlama di atas)."""
    from services.work_desk_service import _age_days, _row
    docs = await db.return_supplier_claims.find({**_pt(entity_ids), "status": KLAIM_DRAF, "aktif": True},
                                                {"_id": 0, "history": 0}).sort("created_at", 1).to_list(LIMIT)
    out = []
    for k in docs:
        jenis = k.get("party_type") or ""
        at = k.get("created_at")
        out.append(_row(
            ref_type="return_supplier_claim", ref_id=k["id"], number=k.get("number") or k["id"],
            title=k.get("party_name") or PIHAK_KOSONG.get(jenis, "Pihak belum diketahui"),
            subtitle=_gabung(f"retur {k.get('return_number') or '—'}", k.get("customer_name"),
                             f"{len(k.get('lines') or [])} roll", k.get("po_number")),
            value=float(k.get("total") or 0), age_days=_age_days(at), at=at,
            badge=BADGE_PIHAK.get(jenis, "pihak belum diketahui"), action="Periksa", action_kind="open",
            entity_id=k.get("entity_id", ""),
            extra={"return_id": k.get("return_id", ""), "return_number": k.get("return_number", ""),
                   "party_type": jenis}))
    return out


# ─── Meja Admin Gudang ──────────────────────────────────────────────────────────────────────────────────────────────
def rolls_waiting_shipment(ret: Dict[str, Any]) -> List[str]:
    """Roll yang ditunggu kembali, sudah dipegang KN di luar area QC (`with_holder` / `at_warehouse`), dan belum ada di
    kiriman terbuka (`manifest_rolls`). Retur ditolak/dibatalkan/draf → [] (barangnya dikembalikan, bukan dikirim)."""
    if not qflow.is_qc2(ret) or ret.get("status") in (st.DRAFT, *qflow.END_STATUSES):
        return []
    di_kiriman = set(ret.get("manifest_rolls") or {})
    return [r for r in qflow.expected_rolls(ret)
            if r not in di_kiriman and qflow.roll_goods_stage(ret, r, {}) in STAGE_KIRIM]


def rolls_to_return(ret: Dict[str, Any]) -> List[str]:
    """Roll yang dipegang KN dan harus kembali ke pelanggan — `return_qc2_flow.return_pending_rolls` (jumlahnya disimpan
    penulis tunggal tahap barang sebagai `goods_return_pending`)."""
    return qflow.return_pending_rolls(ret)


async def shipment_wait_rows(saring: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retur qc2 dengan roll yang menunggu dikirim ke Rancamalang (`rolls_waiting_shipment`); tanpa nilai uang. `saring` =
    saringan PT / gudang pemanggil."""
    from services.work_desk_service import _age_days, _row
    q = {**(saring or {}), "flow": qflow.QC2, "status": {"$nin": [st.DRAFT, *qflow.END_STATUSES]},
         "$or": [{"goods_stage": {"$in": list(STAGE_KIRIM)}}] + [{f"goods_counts.{s}": {"$gt": 0}} for s in STAGE_KIRIM]}
    out = []
    for r in await db.sales_returns.find(q, PROJ_RETUR).sort("updated_at", 1).to_list(LIMIT):
        tunggu = rolls_waiting_shipment(r)
        if not tunggu:
            continue
        at = _tertua(r, tunggu, r.get("updated_at") or r.get("created_at") or "")
        out.append(_row(
            ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r["id"], title=r.get("customer_name") or "—",
            subtitle=_gabung(r.get("order_number"), f"{len(tunggu)} roll menunggu kiriman",
                             _ringkas_lokasi(r, tunggu, lambda rid: qflow.roll_goods_stage(r, rid, {}))),
            value=0, age_days=_age_days(at), at=at, badge="menunggu kiriman", action="Buat kiriman",
            action_kind="open", entity_id=r.get("entity_id", "")))
    return out


#: Retur yang barangnya mungkin belum tiba; per rollnya diperiksa di `not_back_rows`.
SARING_BELUM_KEMBALI = {"flow": qflow.QC2, "status": {"$nin": [st.DRAFT, st.PENDING_APPROVAL, *qflow.END_STATUSES]},
                        "$or": [{f"goods_counts.{s}": {"$gt": 0}} for s in BELUM_TIBA]}


async def not_back_rows(saring: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retur qc2 disetujui yang barangnya belum tiba di gudang (`BELUM_TIBA`); `saring` = saringan PT / pemilik pemanggil."""
    from services.nilai_pengaturan import nilai
    from services.pdf_resolvers import fmt_date
    from services.work_desk_service import _age_days, _row
    q = {"$and": [dict(saring or {}), SARING_BELUM_KEMBALI]}
    batas: Dict[str, int] = {}
    out = []
    for r in await db.sales_returns.find(q, PROJ_RETUR).sort("approved_at", 1).to_list(LIMIT):
        di_kiriman = set(r.get("manifest_rolls") or {})
        tunggu = [x for x in qflow.expected_rolls(r)
                  if x not in di_kiriman and qflow.roll_goods_stage(r, x, {}) in BELUM_TIBA]
        if not tunggu:
            continue
        pt = r.get("entity_id") or ""
        if pt not in batas:
            batas[pt] = int(await nilai("returns.barang_kembali_terlambat_hari", pt))
        rencana = r.get("return_plan") or {}
        alamat = rencana.get("address") or {}
        setuju = r.get("approved_at") or r.get("created_at")
        tenggat = date.fromisoformat(max(tanggal_buku(setuju), str(rencana.get("date") or ""))) + timedelta(days=batas[pt])
        telat = (date.fromisoformat(tanggal_buku()) - tenggat).days
        out.append(_row(
            ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r["id"], title=r.get("customer_name") or "—",
            subtitle=_gabung(f"{len(tunggu)} roll", _ringkas_lokasi(r, tunggu, lambda rid: qflow.roll_goods_stage(r, rid, {})),
                             rencana.get("cara_label"), ", ".join(x for x in (alamat.get("address"), alamat.get("city")) if x),
                             f"rencana {fmt_date(rencana['date'])}" if rencana.get("date") else ""),
            value=0, badge="terlambat" if telat > 0 else "belum kembali", action="Buka", action_kind="open", entity_id=pt,
            extra={"plan_date": str(rencana.get("date") or ""), "value_text": ", ".join(x for x in (   # terbaca tanpa membuka baris
                rencana.get("cara_label"), rencana.get("date") and fmt_date(rencana["date"])) if x)},
            **({"age_days": telat, "at": tenggat, "age_kind": "overdue"} if telat > 0
               else {"age_days": _age_days(setuju), "at": setuju})))
    return out


async def return_back_rows(saring: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Retur qc2 dengan barang dipegang KN yang harus dikembalikan ke pelanggan (`rolls_to_return`); tanpa nilai uang.
    `saring` = saringan PT / gudang pemanggil."""
    from services.work_desk_service import _age_days, _row
    # disaring di DB lewat `goods_return_pending` (ditulis `refresh_goods_stage`): retur lama yang sudah tuntas tidak ikut
    # terbaca, jadi batas `LIMIT` hanya memotong pekerjaan yang benar-benar terbuka
    q = {**(saring or {}), "flow": qflow.QC2, "goods_return_pending": {"$gt": 0}}
    out = []
    for r in await db.sales_returns.find(q, PROJ_RETUR).sort("updated_at", 1).to_list(LIMIT):
        kembali = rolls_to_return(r)
        if not kembali:
            continue
        status = r.get("status")
        badge = {st.REJECTED: "ditolak", st.CANCELLED: "dibatalkan"}.get(status) or (
            "roll ditolak" if set(kembali) & set(qflow.rejected_roll_ids(r)) else "roll diskon")
        at = r.get("rejected_at") or r.get("updated_at") or r.get("created_at")
        out.append(_row(
            ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r["id"], title=r.get("customer_name") or "—",
            subtitle=_gabung(r.get("order_number"), f"{len(kembali)} roll dipegang KN",
                             _ringkas_lokasi(r, kembali, lambda rid: _stage_kembali(r, rid))),
            value=0, age_days=_age_days(at), at=at, badge=badge, action="Kembalikan", action_kind="open",
            entity_id=r.get("entity_id", "")))
    return out


def _stage_kembali(ret: Dict[str, Any], roll_id: str) -> str:
    """Lokasi roll yang harus dikembalikan, tanpa makna QC: pemegang, dalam kiriman, atau gudang mana pun (termasuk
    Rancamalang — barang retur ditolak tidak menunggu QC)."""
    stage = _loc(ret, roll_id).get("stage")
    return "at_warehouse" if stage in ("received", "arrived") else stage or "at_customer"
