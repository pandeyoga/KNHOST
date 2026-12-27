"""JEJAK BARANG / INFO ROLL — SATU fungsi riwayat roll untuk ERP dan C5 (ADAPTASI P3,
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.4, bentuk §7).

`roll_info(roll_id, entity_ids=…, warehouse_ids=…)` → `{roll, documents, events}`:

* `roll` — kartu data roll (kontrak §7) + beberapa tambahan layar ERP (tahan, journey, pindai terakhir).
* `documents` — dokumen terkait TANPA duplikat per `(type, id)`: PO/GRN, BMM, pendaftaran/opname, SEMUA SO yang pernah
  memakai roll (jejak status + mutasi, termasuk mutasi reservasi lama yang menunjuk banyak roll), surat jalan, BKM,
  TRF/PA, antar-PT, retur, makloon, koreksi roll, job cetak label, induk/anak potong.
* `events` — berurut waktu, bentuk baku `{at, kind, title, doc_number, qty_delta, from, to, actor, note}`: mutasi (label
  katalog `movement_catalog` + nomor dokumen), `status_history`, grade/QC/tahan, tag & cetak, PA, gate & pindai (tetap
  dibatasi 15 terakhir), cek muat, koreksi.

Read-only, tidak menambah sumber data (anti duplikasi SSOT) dan TIDAK mencatat pindai: `roll_scans`/`rfid_reads` hanya
dibaca. Rujukan dokumen dikumpulkan dari jejak yang sudah ada — `status_history[].ref_*`, `reserved_ref`, field baku
mutasi (`source_doc_type`/`source_doc_id`/`source_document`; id teknis & nomor lama lewat
`movement_label_service.doc_ref_of`), field asal roll — lalu nomornya diambil BERKELOMPOK (satu kueri per koleksi, tanpa
N+1) dengan `doc_refs_service.number_of`/`link_of` untuk jenis yang terdaftar di peta dokumen. Jenis dokumen baru (BMM,
BKM, koreksi) dikenali generik dari field baku mutasi/rujukan, sehingga muncul begitu penulisnya ada.

Cakupan: roll di luar PT `entity_ids` atau gudang `warehouse_ids` (None = tanpa batas lokasi) → `None` (pemanggil: 404).
Dokumen milik PT lain (mis. SO PT penjual pada roll pindahan antar-PT) tidak ditampilkan dan nomornya tidak disebut.
"""
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core_utils import safe_doc
from db import db
from services import doc_refs_service as refs
from services import movement_catalog
from services import movement_label_service as mlabel
from services import roll_state

STAGE_LABEL = {
    "received_transit": "Diterima di Transit", "tag_printed": "Tag RFID Dicetak",
    "tag_verified": "Tag Terverifikasi", "label_verified": "Label QR Terverifikasi",
    "cross_dock_ready": "Cross-Dock — Langsung Kirim",
    "putaway_assigned": "Masuk Putaway Order", "putaway_in_transit": "Menuju Gudang Simpan",
    "stored": "Tersimpan di Gudang", "gate_exception": "Exception di Gate",
}
# ADAPTASI P0 — label jenis mutasi dari katalog tunggal `services/movement_catalog.py` (dulu peta `MOV_LABEL` di sini).
HOLD_LABEL = {"hold": "Ditahan", "release": "Tahanan dilepas", "release_inspection_hold": "Tahanan inspeksi dilepas",
              "hold_inspection": "Ditahan MD Quality", "reject_inspection": "Ditolak MD Quality",
              "release_rejected_by_qc": "Ditolak lewat keputusan QC"}
#: Asal roll (`acquired.via`) yang bukan jenis mutasi katalog.
ACQ_LABEL = {"inbound": "Diterima dari pembelian", "return": "Masuk kembali dari retur penjualan",
             "transfer": "Pindah kepemilikan dari PT lain"}
PINDAI_MAKS = 15   # gate & pindai HP: tetap dibatasi seperti sebelumnya
MUTASI_MAKS = 2000   # mutasi per roll: yang TERBARU

# ── Dokumen terkait ─────────────────────────────────────────────────────────────────────────────────────────────────
#: kunci rujukan (jenis yang DITULIS kode di `ref_type` / `source_doc_type` / `reserved_ref.type`) →
#: (jenis dokumen kontrak §7, koleksi, jenis peta dokumen `doc_refs_service` | "", label cadangan, field nomor cadangan).
#: Jenis yang terdaftar di `doc_refs_service.DOC_TYPES` memakai nomor, label, dan tautannya dari sana.
_SUMBER: Dict[str, Tuple[str, str, str, str, Tuple[str, ...]]] = {
    "purchase_order": ("po", "purchase_orders", "purchase_order", "", ()),
    "goods_receipt": ("grn", "goods_receipts", "goods_receipt", "", ()),
    "manual_receipt": ("manual_receipt", "manual_receipts", "manual_receipt", "", ()),
    "initial_registration": ("registration", "cycle_count_sessions", "cycle_count", "Pendaftaran Awal", ()),
    "cycle_count": ("cycle_count", "cycle_count_sessions", "cycle_count", "", ()),
    "sales_order": ("so", "sales_orders", "sales_order", "", ()),
    "shipment": ("delivery_note", "shipments", "shipment", "", ()),
    "manual_issue": ("manual_issue", "manual_issues", "manual_issue", "", ()),
    "wh_transfer": ("transfer", "warehouse_transfers", "warehouse_transfer", "", ()),
    "putaway_order": ("putaway_order", "putaway_orders", "", "Perintah Simpan", ("pa_number",)),
    "interco_transaction": ("interco", "interco_transactions", "interco_transaction", "", ()),
    "sales_return": ("return", "sales_returns", "sales_return", "", ()),
    "purchase_return": ("return", "purchase_returns", "purchase_return", "", ()),
    "interco_return": ("return", "interco_returns", "interco_return", "", ()),
    "makloon_order": ("subcon", "makloon_orders", "makloon_order", "", ()),
    "roll_correction": ("roll_correction", "roll_corrections", "roll_correction", "", ()),
    "print_job": ("print_job", "rfid_print_jobs", "", "Job Cetak Label", ("job_number",)),
    "parent_roll": ("parent_roll", "inventory_rolls", "", "Roll Induk", ("roll_no",)),
    "child_roll": ("child_roll", "inventory_rolls", "", "Potongan Roll", ("roll_no",)),
}
#: nama lain jenis rujukan yang ditulis kode (ref transfer antar-PT `transfer`, transfer gudang `wh_transfer`, …).
_ALIAS = {"transfer": "wh_transfer", "warehouse_transfer": "wh_transfer", "makloon": "makloon_order",
          "cycle_count_found": "cycle_count", "interco": "interco_transaction", "delivery_note": "shipment",
          "rfid_print_job": "print_job", "registration": "initial_registration"}
#: koleksi id teknis (`movement_label_service.doc_ref_of`) → kunci rujukan
_KOLEKSI = {v[1]: k for k, v in _SUMBER.items()
            if v[1] and k not in ("initial_registration", "parent_roll", "child_roll")}
#: urutan tampil = urutan alur (kontrak §7)
URUTAN_JENIS = ("po", "grn", "manual_receipt", "registration", "cycle_count", "so", "delivery_note", "manual_issue",
                "transfer", "putaway_order", "interco", "return", "subcon", "roll_correction", "print_job",
                "parent_roll", "child_roll")
_PT_FIELDS = ("entity_id", "owner_entity_id", "seller_entity_id", "buyer_entity_id", "source_entity_id",
              "dest_entity_id")
_EXTRA_PROJ = {"cycle_count_sessions": ("mode",), "warehouse_transfers": ("transfer_kind", "interco_pair_id"),
               "sales_orders": ("loading_check", "loading_checks_kiriman", "loading_checks_truk"), "inventory_rolls": ("length_remaining", "unit"),
               "goods_receipts": ("created_at",)}
PT_LAIN = "dokumen PT lain"
#: rujukan yang tidak bisa dibaca (id teknis tanpa awalan terdaftar, kode status, jenis rujukan tak dikenal): label
#: netral — tidak pernah id teknis, dan tidak menyebut nomor yang mungkin milik riwayat PT lain.
LAIN = "dokumen lain"
_ID_TEKNIS = re.compile(r"^[a-z][a-z0-9]*_[0-9a-f]{6,}$")


def _tampak_nomor(teks: str) -> bool:
    """Nomor manusia ("PO-00001", "KSC/SMP-00001"), bukan id teknis (`ro_ab12…`) atau kode (`initial_stock`)."""
    t = (teks or "").strip()
    if not t or _ID_TEKNIS.match(t):
        return False
    return any(c.isupper() for c in t) or (any(c.isdigit() for c in t) and any(c in "-/" for c in t))


def _kunci(jenis: Any, doc_id: Any) -> str:
    """Kunci rujukan untuk (jenis tertulis, id). Jenis tak dikenal → coba awalan id teknis; gagal → ""."""
    if not doc_id or not isinstance(doc_id, str):
        return ""
    t = _ALIAS.get(str(jenis or ""), str(jenis or ""))
    if t in _SUMBER:
        return t
    return _KOLEKSI.get(mlabel.doc_ref_of(doc_id).get("collection", ""), "")


class _Rujukan:
    """Kumpulan rujukan dokumen satu roll → dokumen ter-resolusi (berkelompok per koleksi)."""

    def __init__(self, entity_ids: Iterable[str]):
        self.pt = set(entity_ids or [])
        self.calon: Dict[Tuple[str, str], str] = {}                    # (kunci, id) → nomor petunjuk
        self.per_nomor: Dict[Tuple[str, str], Set[str]] = {}            # (koleksi, field) → nomor (data lama)
        self.doc: Dict[Tuple[str, str], Dict[str, Any]] = {}            # (kunci, id) → dokumen tersimpan
        self.nomor_ke: Dict[Tuple[str, str], Tuple[str, str]] = {}      # (koleksi, nomor) → (kunci, id)
        self.per_id: Dict[str, Tuple[str, str]] = {}                    # id dokumen → kunci pertama
        #: PT pemilik jejak asal petunjuk nomor (None = tidak diketahui). Petunjuk hanya tampil bila dokumennya tidak
        #: ditemukan DAN jejaknya milik PT penonton — nomor riwayat PT lain tidak pernah bocor.
        self.asal: Dict[Tuple[str, str], Optional[str]] = {}

    def tambah(self, jenis: Any, doc_id: Any, nomor: Any = "", pemilik: Optional[str] = None) -> Optional[Tuple[str, str]]:
        k = _kunci(jenis, doc_id)
        if not k:
            return None
        key = (k, str(doc_id))
        self.per_id.setdefault(key[1], key)
        if nomor and (not self.calon.get(key) or (self.asal.get(key) is None and pemilik)):
            self.calon[key], self.asal[key] = str(nomor), pemilik or None   # petunjuk berasal-jelas didahulukan
        else:
            self.calon.setdefault(key, "")
        return key

    def tambah_dok(self, kunci: str, doc: Dict[str, Any]) -> Tuple[str, str]:
        key = (kunci, str(doc.get("id")))
        self.per_id.setdefault(key[1], key)
        self.calon.setdefault(key, "")
        self.doc[key] = doc
        return key

    def dari_mutasi(self, m: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        """Rujukan dokumen satu mutasi: field baku (penulis baru) → id teknis → nomor lama berawalan."""
        pemilik = m.get("owner_entity_id") or None
        if m.get("source_doc_type") and m.get("source_doc_id"):
            key = self.tambah(m["source_doc_type"], m["source_doc_id"], m.get("source_document") or "", pemilik)
            if key:
                return key
        if m.get("ref_type") and m.get("ref_id"):   # penulis retur: `ref_type`/`ref_id` + nomor di `source_document`
            src = str(m.get("source_document") or "")
            key = self.tambah(m["ref_type"], m["ref_id"], src if _tampak_nomor(src) else "", pemilik)
            if key:
                return key
        ref = mlabel.doc_ref_of(m.get("source_document"))
        if ref.get("id"):
            return self.tambah(_KOLEKSI.get(ref["collection"], ""), ref["id"])
        if ref.get("number"):
            self.per_nomor.setdefault((ref["collection"], ref["field"]), set()).add(ref["number"])
        return None

    async def resolusi(self) -> None:
        """Ambil dokumen yang belum dimuat: satu kueri per koleksi (id), plus satu per field nomor lama."""
        per_koleksi: Dict[str, Set[str]] = {}
        for (k, i) in self.calon:
            coll = _SUMBER[k][1]
            if coll and (k, i) not in self.doc:
                per_koleksi.setdefault(coll, set()).add(i)
        for coll, ids in per_koleksi.items():
            async for d in db[coll].find({"id": {"$in": sorted(ids)}}, _proyeksi(coll)):
                for k in [k for (k, i) in self.calon if i == d["id"] and _SUMBER[k][1] == coll]:
                    self.doc[(k, d["id"])] = d
        for (coll, field), nomor in self.per_nomor.items():
            k = _KOLEKSI.get(coll, "")
            if not k:
                continue
            async for d in db[coll].find({field: {"$in": sorted(nomor)}}, _proyeksi(coll, field)):
                key = self.tambah_dok(k, d)
                self.nomor_ke[(coll, str(d.get(field) or ""))] = key
        self.per_nomor = {}

    def dalam_pt(self, key: Tuple[str, str]) -> bool:
        d = self.doc.get(key)
        if not d:   # hanya petunjuk: tampil bila tanpa petunjuk (dokumen dihapus) atau petunjuknya dari jejak PT penonton
            return not self.calon.get(key) or self.asal.get(key) in self.pt
        pts = {d.get(f) for f in _PT_FIELDS if d.get(f)}
        return not pts or bool(pts & self.pt)

    def jenis(self, key: Tuple[str, str]) -> str:
        t = _SUMBER[key[0]][0]
        if t == "cycle_count" and (self.doc.get(key) or {}).get("mode") == "registration":
            return "registration"
        return t

    def nomor(self, key: Optional[Tuple[str, str]]) -> str:
        """Nomor tampil satu rujukan: dokumen tersimpan → petunjuk jejak PT penonton → "<jenis> (dokumen sudah
        dihapus)". Dokumen PT lain → "dokumen PT lain"; petunjuk berasal PT lain / tak diketahui → "dokumen lain"."""
        if not key:
            return ""
        if not self.dalam_pt(key):
            return PT_LAIN if self.doc.get(key) else LAIN
        d = self.doc.get(key)
        k = key[0]
        _t, _c, dt, label, fields = _SUMBER[k]
        if d:
            num = refs.number_of(dt, d) if dt else next((str(d[f]) for f in fields if d.get(f)), "")
            if num and num != d.get("id"):
                return num
        if self.calon.get(key):
            return self.calon[key]
        return f"{self.label(key)} {mlabel.DELETED_LABEL}"

    def nomor_lain(self, raw: Any, pemilik: Optional[str] = None) -> str:
        """Nomor tampil untuk rujukan yang TIDAK dikenali jenisnya: id yang sudah teresolusi di rujukan lain roll ini
        → nomornya; nomor manusia milik PT penonton → apa adanya; selain itu label netral (tidak pernah id teknis)."""
        teks = str(raw or "").strip()
        if not teks:
            return ""
        key = self.per_id.get(teks.split(":", 1)[0])
        if key:
            return self.nomor(key)
        if pemilik not in self.pt:   # nomor manusia hanya dari jejak PT penonton
            return PT_LAIN if pemilik else LAIN
        return teks if _tampak_nomor(teks) else LAIN

    def label(self, key: Tuple[str, str]) -> str:
        if self.jenis(key) == "registration":
            return _SUMBER["initial_registration"][3]
        _t, _c, dt, label, _f = _SUMBER[key[0]]
        return (refs.DOC_TYPES.get(dt) or {}).get("label") or label

    def dokumen(self) -> List[Dict[str, Any]]:
        out: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for key in self.calon:
            if not self.dalam_pt(key):
                continue
            t, d = self.jenis(key), self.doc.get(key) or {}
            dt = _SUMBER[key[0]][2]
            status = str(d.get("status") or "")
            row = {"type": t, "id": key[1], "number": self.nomor(key), "label": self.label(key),
                   "status": status, "status_label": _status_label(t, _SUMBER[key[0]][1], status),
                   "link": refs.link_of(dt, d) if (dt and d) else None}
            out.setdefault((t, key[1]), row)     # unik per (type, id): kunci rujukan berbeda bisa ke dokumen sama
        urut = {t: i for i, t in enumerate(URUTAN_JENIS)}
        return sorted(out.values(), key=lambda r: (urut.get(r["type"], 99), r["number"]))


def _status_label(jenis: str, koleksi: str, status: str) -> str:
    """Label Indonesia status dokumen (ERP & C5 memakai teks yang sama): peta status modul pemiliknya bila ada, selain
    itu kosakata status dokumen umum `pdf_engine.status_label` (sejalan `frontend/src/utils/docStatus.js`)."""
    if not status:
        return ""
    if jenis in ("parent_roll", "child_roll"):
        return roll_state.label(status)
    peta: Dict[str, str] = {}
    if jenis == "print_job":
        from services.rfid_print_service import JOB_STATUS_LABEL as peta
    elif jenis == "registration":
        from services.initial_registration_service import STATUS_LABEL as peta
    elif jenis == "so":
        from services.so_tracker_service import STATUS_LABEL as peta
    elif jenis in ("transfer", "putaway_order"):   # kosakata tugas C5 (transfer & Perintah Simpan)
        from services.handheld_tasks import STATUS_LABEL as peta
    elif jenis == "interco":
        from services.interco_service import STATUS_LABEL as peta
    elif koleksi == "interco_returns":
        from services.interco_return_service import STATUS_LABEL as peta
    elif jenis == "roll_correction":
        from services.roll_correction_service import STATUS_LABEL as peta
    from services.pdf_engine import status_label
    return peta.get(status) or status_label(status)


def _proyeksi(coll: str, *more: str) -> Dict[str, int]:
    proj = {"_id": 0, "id": 1, "status": 1, "number": 1, **{f: 1 for f in _PT_FIELDS}}
    for v in _SUMBER.values():
        if v[1] == coll:
            meta = refs.DOC_TYPES.get(v[2]) or {}
            if meta.get("number"):
                proj[meta["number"]] = 1
            for f in (*v[4], meta.get("focus_from") or ""):
                if f:
                    proj[f] = 1
    for f in (*_EXTRA_PROJ.get(coll, ()), *more):
        proj[f] = 1
    return proj


# ── Event ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _ev(at: Any, kind: str, title: str, *, doc_number: str = "", qty_delta: Optional[float] = None, frm: str = "",
        to: str = "", actor: str = "", note: str = "") -> Dict[str, Any]:
    return {"at": at, "kind": kind, "title": title, "doc_number": doc_number or "", "qty_delta": qty_delta,
            "from": frm or "", "to": to or "", "actor": actor or "", "note": note or ""}


def _waktu(at: Any) -> datetime:
    """Kunci urut waktu: stempel ISO beragam zona (+00:00 / +07:00) dibandingkan sebagai waktu, bukan teks."""
    if isinstance(at, datetime):
        dt = at
    else:
        try:
            dt = datetime.fromisoformat(str(at or "").replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _qty_delta(m: Dict[str, Any]) -> Optional[float]:
    """Efek fisik mutasi menurut katalog (B-6): masuk +|q|, keluar −|q|; pindah, reservasi & status → None."""
    arah = movement_catalog.arah_dari(m)
    try:
        q = abs(float(m.get("quantity") or 0))
    except (TypeError, ValueError):
        return None
    if arah == "masuk":
        return round(q, 4)
    if arah == "keluar":
        return round(-q, 4)
    return None


def _milik_roll(m: Dict[str, Any], roll_id: str) -> bool:
    rid = str(m.get("roll_id") or "")
    return rid == roll_id or roll_id in rid.split(",")


def _qc_events(roll: Dict[str, Any], grn: Optional[Dict[str, Any]], grn_no: str) -> List[Dict[str, Any]]:
    """QC-06 — genealogi mutu: asal GRN, inspeksi, grade, sampling, keputusan QC, tahan/lepas."""
    ev: List[Dict[str, Any]] = []
    if grn:
        ev.append(_ev(roll.get("received_date") or grn.get("created_at"), "acquired", f"Asal penerimaan GRN {grn_no}",
                      doc_number=grn_no))
    insp = roll.get("inspection") or {}
    if insp.get("inspected_at"):
        ev.append(_ev(insp["inspected_at"], "qc", f"Inspeksi 4-point: {insp.get('points', 0)} poin → grade "
                                                  f"{insp.get('grade', '')}",
                      doc_number=insp.get("inspection_doc_number", ""), actor=insp.get("inspected_by", "")))
    for g in roll.get("grade_history") or []:
        ev.append(_ev(g.get("changed_at"), "qc", f"Grade {g.get('grade_before') or '—'} → {g.get('grade_after', '')}",
                      frm=g.get("grade_before") or "", to=g.get("grade_after") or "",
                      actor=g.get("changed_by") or g.get("by") or "",
                      note=" · ".join(x for x in (g.get("source_label"), g.get("reason")) if x)))
    samp = roll.get("qc_via_sampling") or {}
    if samp:
        ev.append(_ev(samp.get("at"), "qc", "Diputuskan lewat sampling — roll ini tidak diinspeksi langsung",
                      note=f"{samp.get('inspected_rolls')}/{samp.get('total_rolls')} roll diinspeksi"))
    if roll.get("qc_passed_at"):
        ev.append(_ev(roll["qc_passed_at"], "qc",
                      f"Keputusan QC: diterima (grade {roll.get('qc_grade') or roll.get('grade', '')})"))
    if roll.get("qc_rejected_at"):
        ev.append(_ev(roll["qc_rejected_at"], "qc", "Keputusan QC: ditolak", note=roll.get("reject_reason", "")))
    for h in roll.get("hold_history") or []:
        ev.append(_ev(h.get("at"), "hold", HOLD_LABEL.get(h.get("action") or "", "Tahan / lepas stok"),
                      frm=roll_state.label(h.get("status_from") or "") if h.get("status_from") else "",
                      to=roll_state.label(h.get("status_to") or "") if h.get("status_to") else "",
                      actor=h.get("by", ""), note=h.get("reason", "")))
    return ev


def _rujukan_roll(rj: _Rujukan, roll: Dict[str, Any]) -> Dict[str, Any]:
    """Rujukan dari dokumen roll sendiri: asal (PO/BMM/retur/…), GRN, pendaftaran, pencadang (SO/TRF/BKM/…), transfer
    terakhir, induk potong, dan `status_history[].ref_*`."""
    acq = roll.get("acquired") or {}
    # penerimaan PO: `po_id` roll; `acquired.ref_id` = id PO, atau id tugas terima bila tanpa PO (bukan dokumen PO)
    po_id = roll.get("po_id") or (acq.get("ref_id") if mlabel.doc_ref_of(acq.get("ref_id")).get("collection")
                                  == "purchase_orders" else "")
    owner = roll.get("owner_entity_id") or None
    # riwayat status milik PT roll sekarang bila roll tidak pernah pindah kepemilikan (antar-PT)
    pemilik_riwayat = owner if not (roll.get("acquired_history") or acq.get("via") == "transfer") else None
    acq_key = rj.tambah("purchase_order", po_id, roll.get("po_number") or "", pemilik_riwayat)
    if acq.get("via") and acq.get("via") != "inbound":
        acq_key = rj.tambah(acq["via"], acq.get("ref_id")) or acq_key
    for h in roll.get("acquired_history") or []:
        rj.tambah(h.get("via"), h.get("ref_id"))
    grn_key = rj.tambah("goods_receipt", roll.get("grn_id"))
    rj.tambah("initial_registration", (roll.get("registration") or {}).get("session_id"))
    for ref in [roll.get("reserved_ref"), roll.get("transfer_ref")] + [
            x.get("ref") for x in roll.get("length_reservations") or [] if isinstance(x, dict)]:
        if isinstance(ref, dict):
            rj.tambah(ref.get("type"), ref.get("id"), ref.get("number") or ref.get("no") or "", owner)
    rj.tambah("wh_transfer", (roll.get("last_transfer") or {}).get("ref_id"))
    riwayat = [h for h in roll.get("status_history") or [] if isinstance(h, dict)]
    return {"acq": acq_key, "grn": grn_key, "parent": rj.tambah("parent_roll", roll.get("parent_roll_id")),
            "riwayat": riwayat,
            "hist_keys": [rj.tambah(h.get("ref_type"), h.get("ref_id"), h.get("ref_no") or "", pemilik_riwayat)
                          for h in riwayat]}


async def _muat_penunjuk(rj: _Rujukan, roll: Dict[str, Any]) -> Dict[str, Any]:
    """Baris yang MENUNJUK roll (kueri berindeks / sama dengan jejak sebelumnya) + resolusi nomor berkelompok +
    turunan (surat jalan SO yang memuat roll ini, transaksi antar-PT di balik TRF antar-PT)."""
    roll_id = roll["id"]
    movs = await db.inventory_movements.find(
        {"$or": [{"roll_id": roll_id},
                 # mutasi reservasi lama (`record_reservation_movements`): satu baris → "r1,r2,…"
                 {"product_id": roll.get("product_id"), "movement_type": "reservation",
                  "roll_id": {"$regex": f"(^|,){re.escape(roll_id)}(,|$)"}}]},
        {"_id": 0}).sort("timestamp", -1).limit(MUTASI_MAKS).to_list(MUTASI_MAKS)
    movs = [m for m in reversed(movs) if _milik_roll(m, roll_id)]   # 2000 TERBARU, ditampilkan urut naik
    mov_keys = [rj.dari_mutasi(m) for m in movs]
    jobs = await db.rfid_print_jobs.find({"items.roll_id": roll_id}, {
        "_id": 0, "id": 1, "job_number": 1, "status": 1, "owner_entity_id": 1, "created_at": 1, "created_by": 1,
        "printed_at": 1, "printed_by": 1, "verified_at": 1}).to_list(200)
    for j in jobs:
        rj.tambah_dok("print_job", j)
    # PREP-C — draf PA (belum diterbitkan / dibatalkan) bukan kejadian fisik roll
    pas = await db.putaway_orders.find({"items.roll_id": roll_id, "status": {"$nin": ["draft", "cancelled"]}}, {
        "_id": 0, "id": 1, "pa_number": 1, "btg_number": 1, "status": 1, "entity_id": 1, "to_warehouse_name": 1,
        "created_at": 1, "dispatched_at": 1, "confirmed_at": 1, "items": 1}).to_list(100)
    for pa in pas:
        rj.tambah_dok("putaway_order", {k: v for k, v in pa.items() if k != "items"})
    anak = await db.inventory_rolls.find({"parent_roll_id": roll_id}, {
        "_id": 0, "id": 1, "roll_no": 1, "status": 1, "owner_entity_id": 1, "length_remaining": 1, "length_initial": 1,
        "unit": 1, "created_at": 1, "reserved_ref": 1}).to_list(500)
    for a in anak:
        rj.tambah_dok("child_roll", a)
        # uji pakai T2 — dokumen yang MENGAMBIL potongan (BKL, SO, transfer …: `reserved_ref` anak, yang tetap tersimpan
        # sesudah keluar) ikut daftar dokumen induk dan kejadian "Dipotong → …"; resolusi berkelompok di bawah.
        ref = a.pop("reserved_ref", None)
        if isinstance(ref, dict):
            a["_ref_key"] = rj.tambah(ref.get("type"), ref.get("id"), ref.get("number") or ref.get("no") or "",
                                      a.get("owner_entity_id") or None)
    # qty saat dipotong = length_initial anak + Σ length_initial cucunya (pola potong: length_initial roll yang dipotong
    # ikut berkurang — roll_service.reserve_specific_rolls & kawan-kawan)
    cucu: Dict[str, float] = {}
    if anak:
        async for c in db.inventory_rolls.find({"parent_roll_id": {"$in": [a["id"] for a in anak]}},
                                               {"_id": 0, "parent_roll_id": 1, "length_initial": 1}):
            cucu[c["parent_roll_id"]] = cucu.get(c["parent_roll_id"], 0.0) + float(c.get("length_initial") or 0)
    await rj.resolusi()
    so_ids = sorted(i for (k, i) in rj.calon if k == "sales_order")
    if so_ids:
        async for s in db.shipments.find({"order_id": {"$in": so_ids}, "rolls.roll_id": roll_id},
                                         _proyeksi("shipments", "order_id")):
            rj.tambah_dok("shipment", s)
    pairs = sorted({d.get("interco_pair_id") for (k, _i), d in rj.doc.items()
                    if k == "wh_transfer" and d.get("transfer_kind") == "inter_entity" and d.get("interco_pair_id")})
    if pairs:
        async for t in db.interco_transactions.find({"pair_id": {"$in": pairs}},
                                                    _proyeksi("interco_transactions", "pair_id")):
            if t.get("entity_id") in rj.pt:     # kembaran milik PT penonton (penjual / pembeli)
                rj.tambah_dok("interco_transaction", t)
    for a in anak:
        a["_qty_potong"] = round(float(a.get("length_initial") or 0) + cucu.get(a["id"], 0.0), 4)
    return {"movs": movs, "mov_keys": mov_keys, "jobs": jobs, "pas": pas, "anak": anak}


def _angka(q: Any) -> str:
    try:
        return f"{float(q):g}".replace(".", ",")
    except (TypeError, ValueError):
        return "0"


def _ev_potong(roll: Dict[str, Any], anak: List[Dict[str, Any]], rj: _Rujukan, parent_key: Optional[Tuple[str, str]]):
    """Potong roll (keluar/pesan sebagian, transfer sebagian, retur sebagian …) tidak selalu menulis mutasi di induk:
    induk mendapat "Dipotong → <anak> (<qty> <unit>)" (qty berkurang), anak "Asal: dipotong dari <induk>"."""
    ev = []
    for a in anak:
        if not rj.dalam_pt(("child_roll", a["id"])):
            continue
        q, no = a.get("_qty_potong") or 0, a.get("roll_no") or "roll anak"
        dok = rj.nomor(a["_ref_key"]) if a.get("_ref_key") else ""   # uji pakai T2 — dokumen pengambil potongan
        judul = f"Dipotong → {no} ({_angka(q)} {a.get('unit') or roll.get('unit') or ''})".replace(" )", ")")
        ev.append(_ev(a.get("created_at"), "cut", f"{judul} · {dok}" if dok else judul, doc_number=dok,
                      qty_delta=round(-q, 4) if q else None, to=no))
    if parent_key:
        induk = rj.nomor(parent_key)
        q = round(float(roll.get("length_initial") or 0) + sum(a.get("_qty_potong") or 0 for a in anak), 4)
        ev.append(_ev(roll.get("created_at"), "cut", f"Asal: dipotong dari {induk}", qty_delta=q or None, frm=induk))
    return ev


def _ev_asal(roll: Dict[str, Any], movs: List[Dict[str, Any]], rj: _Rujukan, key: Optional[Tuple[str, str]]):
    acq = roll.get("acquired") or {}
    via = acq.get("via", "")
    # roll yang lahir lewat `create_inbound_roll` punya mutasi berjenis = asalnya: cukup satu baris (mutasi bernomor);
    # potongan mewarisi `acquired` induknya — asalnya = event potong (`_ev_potong`)
    if not acq or roll.get("parent_roll_id") or any(
            (m.get("movement_type") or "") == via and m.get("roll_id") == roll["id"] for m in movs):
        return []
    judul = ACQ_LABEL.get(via) or (movement_catalog.info(via)["label"] if via in movement_catalog.MOVEMENT_TYPES
                                   else "Asal roll lain")
    return [_ev(acq.get("date"), "acquired", f"Asal roll: {judul}", doc_number=rj.nomor(key))]


def _nomor_rujukan_lain(h: Dict[str, Any], rj: _Rujukan) -> str:
    """Entri status berujukan jenis tak dikenal (`lot`, `qc_inspection`, `manual`, teks `ref` …): id yang sudah teresolusi
    → nomornya; selain itu label netral — `ref_no` tidak ditampilkan (bisa riwayat PT lain)."""
    rid = h.get("ref_id") or h.get("ref") or ""
    key = rj.per_id.get(str(rid).split(":", 1)[0]) if rid else None
    if key:
        return rj.nomor(key)
    return LAIN if (rid or h.get("ref_no")) else ""


def _ev_status(riwayat: List[Dict[str, Any]], keys: List[Optional[Tuple[str, str]]], rj: _Rujukan):
    ev = []
    for h, key in zip(riwayat, keys):
        frm, to = h.get("from") or "", h.get("status") or ""
        ev.append(_ev(h.get("timestamp"), "status",
                      f"Status {roll_state.label(frm)} → {roll_state.label(to)}" if frm
                      else f"Status awal {roll_state.label(to)}",
                      doc_number=rj.nomor(key) if key else _nomor_rujukan_lain(h, rj),
                      frm=roll_state.label(frm) if frm else "", to=roll_state.label(to),
                      actor=h.get("user") or "", note=h.get("note") or ""))
    return ev


def _ev_cetak(tag: Optional[Dict[str, Any]], jobs: List[Dict[str, Any]], cetak: Dict[str, Any]):
    ev = []
    if tag:
        ev.append(_ev(tag.get("encoded_at"), "tag", "Tag RFID dipasang", actor=tag.get("encoded_by") or ""))
    for j in jobs:
        no = j.get("job_number") or ""
        ev.append(_ev(j.get("created_at"), "print", "Masuk antrean cetak label", doc_number=no,
                      actor=j.get("created_by") or ""))
        if j.get("printed_at"):
            ev.append(_ev(j["printed_at"], "print", "Label dicetak", doc_number=no, actor=j.get("printed_by") or ""))
        if j.get("verified_at"):
            ev.append(_ev(j["verified_at"], "verify", "Verifikasi tag selesai", doc_number=no))
    for p in cetak.get("prints") or []:
        if not p.get("job_id"):    # cetak langsung (peramban) tanpa job — yang lewat job sudah di atas
            ev.append(_ev(p.get("at"), "print", "Label dicetak ulang" if p.get("reprint") else "Label dicetak",
                          actor=p.get("by") or ""))
    return ev


def _ev_pa(pas: List[Dict[str, Any]], roll_id: str):
    ev = []
    for pa in pas:
        no, tujuan = pa.get("pa_number") or "", pa.get("to_warehouse_name") or ""
        ev.append(_ev(pa.get("created_at"), "putaway", f"Masuk Perintah Simpan ke {tujuan}", doc_number=no, to=tujuan))
        if pa.get("dispatched_at"):
            ev.append(_ev(pa["dispatched_at"], "putaway", f"Berangkat menuju {tujuan}", doc_number=no, to=tujuan))
        if pa.get("confirmed_at"):
            item = next((i for i in pa.get("items", []) if i.get("roll_id") == roll_id), {})
            tiba = item.get("status") == "arrived"
            ev.append(_ev(pa["confirmed_at"], "putaway", f"Tiba & tervalidasi di {tujuan}" if tiba
                          else "Masalah saat tiba (Perintah Simpan)", doc_number=pa.get("btg_number") or no, to=tujuan,
                          note="" if tiba else f"status item: {item.get('status', '')}"))
    return ev


def _ev_mutasi(movs: List[Dict[str, Any]], keys: List[Optional[Tuple[str, str]]], rj: _Rujukan,
               whs: Dict[str, str]):
    ev = []
    for m, key in zip(movs, keys):
        mt = m.get("movement_type") or m.get("type") or ""
        if mt == "putaway_transfer_out":   # pasangannya (in) sudah cukup mewakili
            continue
        ref = mlabel.doc_ref_of(m.get("source_document"))
        if key:
            no = rj.nomor(key)
        elif ref.get("number"):
            hit = rj.nomor_ke.get((ref["collection"], ref["number"]))
            no = rj.nomor(hit) if hit else rj.nomor_lain(ref["number"], m.get("owner_entity_id") or None)
        else:
            raw = str(m.get("source_document") or "")
            # place_roll lama: asal → tujuan ada di field rak; selain itu nomor manusia / teresolusi / label netral
            no = "" if raw.startswith("putaway:") else rj.nomor_lain(raw, m.get("owner_entity_id") or None)
        if no and ref.get("step"):   # `mko_…:2` → "MKO-00001 · langkah 2" (pola movement_label_service)
            no = f"{no} · langkah {ref['step']}" if ref.get("id") else f"{no} · {ref['step']}"
        frm = m.get("from_bin_code") or whs.get(m.get("from_warehouse_id") or "", "") or m.get("from_lot") or ""
        to = m.get("to_bin_code") or whs.get(m.get("to_warehouse_id") or "", "") or m.get("to_lot") or ""
        ev.append(_ev(m.get("timestamp"), "correction" if mt == "roll_correction" else "movement",
                      movement_catalog.info(mt)["label"], doc_number=no, qty_delta=_qty_delta(m), frm=frm, to=to,
                      actor=m.get("actor_name") or m.get("by") or m.get("created_by") or "",
                      note=m.get("reason") or m.get("note") or ""))
    return ev


def _ev_pindai(reads: List[Dict[str, Any]], scans: List[Dict[str, Any]], whs: Dict[str, str]):
    ev = []
    for r in reads:
        hasil = {"green": "lolos", "red": "ditahan"}.get(r.get("result") or "", "")
        ev.append(_ev(r.get("timestamp"), "gate", f"Gate {r.get('device_name') or 'reader'}"
                      + (f": {hasil}" if hasil else ""), note=r.get("reason") or ""))
    for s in scans:   # Sesi 13 — jejak pindai HP gudang (QR label / EPC via /rfid/lookup)
        tempat = whs.get(s.get("warehouse_id") or "", "")
        ev.append(_ev(s.get("at"), "scan", f"Dipindai {'QR label' if s.get('via') == 'label' else 'tag RFID'}",
                      actor=s.get("by") or "HP gudang",
                      to=" · ".join(x for x in (tempat, f"rak {s['bin_id']}" if s.get("bin_id") else "") if x)))
    return ev


def _ev_muat(roll: Dict[str, Any], rj: _Rujukan):
    """Final Loading Check SO pemesan roll saat ini (tetap seperti sebelumnya)."""
    ref = roll.get("reserved_ref") or {}
    if not (isinstance(ref, dict) and ref.get("type") == "sales_order" and ref.get("id")):
        return []
    key = ("sales_order", ref["id"])
    so = rj.doc.get(key) or {}
    # P1-B — hasil yang memuat roll ini, bukan hasil kiriman lain pesanan yang sama
    semua = [x for w in (so.get("loading_checks_truk") or {}).values() for t in w.values() for x in t.values()]      # PP-03 — per truk
    semua += [x for w in (so.get("loading_checks_kiriman") or {}).values() for x in w.values()] + [so.get("loading_check") or {}]
    semua = [x for x in semua if x and (x.get("manifest") is None or roll.get("id") in {m.get("roll_id") for m in x["manifest"]})]
    lc = max(semua, key=lambda x: str(x.get("checked_at") or ""), default=None)
    if not lc or not rj.dalam_pt(key):
        return []
    # DS-FR3 (ulasan akhir I2) — bersih karena operator C5 mengeluarkan bacaan merah ikut disebut.
    ex = f" · {lc['excluded_count']} dikeluarkan operator" if lc.get("excluded_count") else ""
    # DS-FR4 (K-RFID-12) — pengecualian yang ditolak ERP dihitung roll asing (hasil tidak bersih).
    ex += f" · {lc['rejected_exclusion_count']} pengecualian ditolak ERP" if lc.get("rejected_exclusion_count") else ""
    return [_ev(lc.get("checked_at"), "loading",
                f"Final Loading Check: {'BERSIH' if lc.get('result') == 'clean' else 'ADA SELISIH'}{ex} "
                f"({lc.get('matched')}/{lc.get('expected')})", doc_number=rj.nomor(key))]


async def roll_info(roll_id: str, *, entity_ids: List[str],
                    warehouse_ids: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """Info satu roll (ERP + C5). `None` bila roll tidak ada atau di luar PT/gudang (pemanggil menjawab 404)."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll or roll.get("owner_entity_id") not in set(entity_ids or []):
        return None
    if warehouse_ids is not None and roll.get("warehouse_id") not in set(warehouse_ids):
        return None
    rj = _Rujukan(entity_ids)
    sendiri = _rujukan_roll(rj, roll)
    tunjuk = await _muat_penunjuk(rj, roll)
    movs = tunjuk["movs"]

    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0, "name": 1, "sku": 1}) or {}
    tag = await db.rfid_tags.find_one({"id": roll["rfid_tag_id"]}, {"_id": 0}) if roll.get("rfid_tag_id") else None
    scans = await db.roll_scans.find({"roll_id": roll_id}, {"_id": 0}).sort("at", -1).limit(PINDAI_MAKS) \
        .to_list(PINDAI_MAKS)
    reads = await db.rfid_reads.find({"tag_id": tag["id"]}, {"_id": 0}).sort("timestamp", -1).limit(PINDAI_MAKS) \
        .to_list(PINDAI_MAKS) if tag else []
    ls = roll.get("last_scan") if isinstance(roll.get("last_scan"), dict) else None
    wh_ids = {roll.get("warehouse_id"), (ls or {}).get("warehouse_id")} | {s.get("warehouse_id") for s in scans} \
        | {m.get(f) for m in movs for f in ("from_warehouse_id", "to_warehouse_id")}
    whs = {w["id"]: w.get("name") or w.get("code") or "Gudang tanpa nama" async for w in db.warehouses.find(
        {"id": {"$in": sorted(w for w in wh_ids if w)}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}
    from services import rfid_print_service as rps
    cetak = await rps.roll_print_history(roll)   # SATU sumber `label_outdated` (sama dengan /rfid/lookup)

    grn = rj.doc.get(sendiri["grn"]) if sendiri["grn"] else None
    ev = (_ev_asal(roll, movs, rj, sendiri["acq"]) + _ev_potong(roll, tunjuk["anak"], rj, sendiri["parent"])
          + _ev_status(sendiri["riwayat"], sendiri["hist_keys"], rj)
          + _ev_cetak(tag, tunjuk["jobs"], cetak) + _ev_pa(tunjuk["pas"], roll_id)
          + _ev_mutasi(movs, tunjuk["mov_keys"], rj, whs) + _ev_pindai(reads, scans, whs) + _ev_muat(roll, rj)
          + _qc_events(roll, grn, rj.nomor(sendiri["grn"]) if grn else ""))
    ev = sorted((e for e in ev if e.get("at")), key=lambda e: _waktu(e["at"]))

    epc = (tag or {}).get("epc") or ""
    journey = roll.get("journey") or {}
    kartu = {
        "id": roll["id"], "roll_no": roll.get("roll_no") or "", "product_name": prod.get("name") or "",
        "sku": prod.get("sku") or "", "lot": roll.get("lot") or "", "dye_lot": roll.get("dye_lot") or "",
        "grade": roll.get("grade") or "", "length_remaining": roll.get("length_remaining"),
        "unit": roll.get("unit") or "", "status": roll.get("status") or "",
        "status_label": roll_state.label(roll.get("status") or ""),
        "warehouse_name": whs.get(roll.get("warehouse_id") or "", ""), "bin_code": roll.get("bin_code") or "",
        "owner_name": await mlabel.short_name_of(roll.get("owner_entity_id") or ""),
        "epc_tail": epc[-8:], "label_outdated": bool(cetak.get("label_outdated")),
        # untuk Ubah data (ERP & C5): isi `expected` + pilihan rak gudang roll
        "warehouse_id": roll.get("warehouse_id") or "", "bin_id": roll.get("bin_id") or None,
        "note": roll.get("note") or "",
        # tambahan layar ERP (bukan kontrak C5)
        "length_initial": roll.get("length_initial"),
        "parent_roll_no": rj.nomor(sendiri["parent"]) if sendiri["parent"] else "",
        "hold": roll.get("hold") or {}, "po_number": roll.get("po_number") or "",
        "journey_stage": journey.get("stage"),
        "journey_stage_label": STAGE_LABEL.get(journey.get("stage"), journey.get("stage") or "—"),
        "routing": journey.get("routing"),
        "last_scan": ({"at": ls.get("at"), "by": ls.get("by") or "", "via": ls.get("via") or "",
                       "warehouse_name": whs.get(ls.get("warehouse_id") or "", ""), "bin_id": ls.get("bin_id") or ""}
                      if ls else None),
    }
    from services import roll_correction_service as rcor   # isi `expected` & aturan layar Ubah data (satu sumber)
    return {"roll": safe_doc(kartu), "documents": [safe_doc(d) for d in rj.dokumen()],
            "events": [safe_doc(e) for e in ev], "expected": safe_doc(rcor.harapan(roll)),
            "aturan_koreksi": dict(rcor.ATURAN)}


async def nomor_dokumen(refs: Iterable[Any], entity_ids: List[str], pemilik: Optional[str] = None) -> List[str]:
    """Nomor tampil untuk rujukan `{type, id, number|no}` (mis. pencadang roll: SO, TRF, BKM) — sumber nomor yang sama
    dengan info roll (berkelompok, PT lain → "dokumen PT lain", tak dikenal → "dokumen lain")."""
    refs = [r for r in refs if isinstance(r, dict)]
    rj = _Rujukan(entity_ids)
    keys = [rj.tambah(r.get("type"), r.get("id"), r.get("number") or r.get("no") or "", pemilik) for r in refs]
    await rj.resolusi()
    return list(dict.fromkeys(rj.nomor(k) if k else LAIN for k in keys))


async def izin_aksi(user: Dict[str, Any]) -> Dict[str, bool]:
    """Tombol aksi info roll (ERP & C5): Ubah data (`inventory.correct_roll`), Cetak ulang label (`wms.print`)."""
    from dependencies import has_permission
    return {"can_correct": await has_permission(user, "inventory", "correct_roll"),
            "can_reprint": await has_permission(user, "wms", "print")}
