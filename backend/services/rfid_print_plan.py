"""Paket RFID A–B (20 Des 2026, `docs/superpowers/specs/2026-12-20-paket-rfid-abcd-design.md`) — RENCANA cetak label RFID
SEBELUM job dibuat, dan konteks job untuk panel progres.

  · `classify`        keputusan per roll dalam URUTAN permintaan: cetak dengan EPC baru / tulis EPC yang sudah ada /
                      dilewati + alasan (bukan stok fisik, masih di antrean, chip sudah terbukti, EPC dari chip lain…).
  · `document_rolls`  roll satu dokumen (PO, penerimaan, lot, sesi pendaftaran awal, roll potong, Barang Masuk Manual)
                      dalam urutan dokumen.
  · `source_label`    asal dokumen yang terbaca manusia ("PO-2026-0456", "Penerimaan PO-… · produk", "Opname REG-…",
                      "BMM-…"; nomor kosong → "PO tanpa nomor");
                      `source_labels` versi massal, `roll_source_key`/`attach_sources` dokumen asal per roll kandidat.
  · `printer_readiness` / `queue_ahead` / `job_context`  printer gudang (tidak ada / connector mati / jeda / siap),
                      posisi antrean, progres verifikasi C5.
  · `preview`         simulasi TANPA efek (dialog konfirmasi): ringkasan, roll dilewati, printer, antrean, pratinjau
                      label pertama dengan profil printer yang paling mungkin mengambil.

PENGAMAN EPC (risiko R1 audit UX cetak, fakta pemilik): chip kedua ber-EPC sama TIDAK PERNAH dibuat. Roll dilewati bila
chip-nya sudah terbukti — item cetak RFID pernah terkonfirmasi, tag pernah diaktifkan oleh bukti (`activated_at`),
ditulis handheld, terbaca perangkat (`last_seen_at`, `rfid_reads` non-simulasi, bukti sesi verifikasi), atau roll sudah
terverifikasi tag ini — dan bila EPC-nya berasal dari chip lain (EPC diketik/dipindai `epc_source=manual`, EPC lama hasil
opname). Tag aktif lama tanpa catatan asal: EPC sistem HANYA bila tag lahir di jalur yang selalu membuat EPC sistem
(tanpa audit `rfid_tag_encoded`; endpoint yang bisa menerima EPC ketikan selalu mengaudit) — selain itu dilewati
("Ganti tag" = EPC baru). Tag otomatis saat penerimaan TIDAK diubah (keputusan pemilik terpisah).
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from services.doc_refs_service import DOC_TYPES as _DOC_TYPES

OPEN_ITEM = ("pending", "started", "unknown")
MAX_DOC_ROLLS = 500                     # sama dengan batas `/rfid/labels` (cetak massal per dokumen)
DOC_SCAN_CAP = 20000                    # I-2 — batas atas pindai roll satu dokumen (proyeksi ringan id + tag)
ONLINE_S, HEALTH_FRESH_S = 300, 120     # sama dengan `/rfid/printer-status`: heartbeat ≤ 5 mnt, kesehatan ≤ 2 mnt
SKIP_LABEL = {
    "bukan_stok": "Bukan stok fisik", "di_antrean": "Masih di antrean / tinjauan cetak",
    "chip_terbukti": "Chip sudah terbukti", "epc_luar": "EPC dari chip lain",
    "asal_tidak_jelas": "Asal EPC tidak tercatat", "epc_tidak_sah": "EPC tag tidak sah",
    "epc_simulasi": "Tag simulasi",
    # KODE Task 8 — ganti tag (EPC baru) untuk roll yang kode produknya diganti = izin persetujuan wms.approve
    "butuh_izin_ganti_tag": "Butuh izin ganti tag",
    # KODE Task 8 — penolakan ganti tag massal (`rfid_print_service.retag_checks`)
    "bergerak": "Sedang dalam perpindahan", "di_luar_cakupan": "Di luar PT / lokasi tugas",
    "tidak_ditemukan": "Roll tidak ditemukan", "tag_berubah": "Tag baru saja berubah",
}
ACTION_LABEL = {"new_epc": "EPC baru dibuat sistem", "write_epc": "EPC yang sudah ada ditulis ke chip",
                # KODE Task 8 (R-T8a) — label RFID tertempel mencetak kode produk lama: GANTI TAG (bukan label teks —
                # teks saja di stok berchip = chip tak tertulis → bacaan nyasar)
                "retag": "Kode produk diganti — ganti tag: EPC baru ditulis ke chip, label lama dicabut sesudah label "
                         "baru keluar"}
# G1-B — tag lama tetap berlaku sampai label barunya terkonfirmasi tercetak (dulu dipensiunkan saat job dibuat).
RETAG_NOTE = ("EPC baru ditulis ke chip, label lama dicabut sesudah label baru keluar: tag lama tetap berlaku sampai "
              "label barunya terkonfirmasi tercetak, jadi roll tidak pernah kehilangan identitas walau printer mati atau "
              "label dibatalkan. Tempel label baru sesuai urutan, lalu cek di C5 › Cek label cetak.")
RETAG_HINT = "Label rusak/hilang → Ganti tag (EPC baru)."
PRINTER_STATE_LABEL = {
    "ready": "Siap", "printing": "Mencetak", "paused": "Jeda", "paper_out": "Kertas habis", "ribbon_out": "Ribbon habis",
    "head_open": "Kepala printer terbuka", "rfid_error": "Galat RFID", "error": "Galat printer",
    "offline": "Printer tidak terjangkau", "unknown": "Status tidak diketahui",
}
# Asal dokumen `source` → awalan label. Kode khusus tanpa dokumen. ADAPTASI P1a — `manual_receipt:<id>` (Barang Masuk
# Manual): label = nomor dokumen saja (`BMM-…` sudah menyebut jenisnya), roll dalam urutan `roll_ids` dokumen.
# ADAPTASI P5 — awalan tidak digandakan bila nomornya sudah memuatnya ("PO-2026-0456", bukan "PO PO-2026-0456";
# "KSC/LOT-2607-0001", bukan "Lot KSC/LOT-…"); nomor kosong / dokumen tak ditemukan → "<jenis> tanpa nomor".
SOURCE_PREFIX = {"po": "PO", "lot": "Lot", "grn": "Penerimaan", "inbound_scan": "Penerimaan", "inbound": "Penerimaan",
                 "reg": "Opname", "cut": "Potong", "manual_receipt": ""}
SOURCE_NOUN = {"po": "PO", "lot": "Lot", "grn": "Penerimaan", "inbound_scan": "Penerimaan", "inbound": "Penerimaan",
               "reg": "Opname", "cut": "Potong roll"}
#: Sumber cetak yang dokumennya terdaftar di peta dokumen (`doc_refs_service.DOC_TYPES`): label jenis, koleksi, dan
#: field nomor dari sana (satu sumber — tinjauan akhir I2).
_SOURCE_REG = ("manual_receipt",)
SOURCE_NOUN.update({k: _DOC_TYPES[k]["label"] for k in _SOURCE_REG})
SOURCE_FIXED = {"retag": "Ganti tag", "reprint": "Cetak ulang", "text_reprint": "Cetak ulang teks", "stok_bs": "Stok BS",
                "rfid_screen": "Tag RFID › Cetak & Verifikasi"}


#: nama bulan pendek = `utils/formatters.formatDateTime` layar (id-ID)
_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


def waktu_wib(iso: Any) -> str:
    """Uji pakai T4 — stempel ISO (UTC tersimpan) → kalimat staf berzona WIB, format sama dengan `formatDateTime` layar:
    '2026-12-20T12:06:00+00:00' → '20 Des 2026, 19.06 WIB'. Tanpa zona dibaca UTC; tak terbaca → ''."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return ""
    w = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone(timedelta(hours=7)))
    return f"{w:%d} {_BULAN[w.month - 1]} {w.year}, {w:%H.%M} WIB"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def split_source(source: str) -> Tuple[str, str]:
    s = (source or "").strip()[:160]
    kind, _, ref = s.partition(":")
    return kind.strip(), ref.strip()


# ─── Asal dokumen ────────────────────────────────────────────────────────────
# Jenis dokumen → (koleksi, field nomor). Penerimaan (`grn`/`inbound*`) dirangkai dari tugas WMS (`_GRN_KINDS`).
_SOURCE_DOC = {"po": ("purchase_orders", "po_number"), "lot": ("inventory_lots", "lot_number"),
               "reg": ("cycle_count_sessions", "number"), "cut": ("inventory_rolls", "roll_no"),
               **{k: (_DOC_TYPES[k]["collection"], _DOC_TYPES[k]["number"]) for k in _SOURCE_REG}}
_GRN_KINDS = ("grn", "inbound_scan", "inbound")


def _with_prefix(head: str, name: str) -> str:
    """`head name`, kecuali nomor sudah memuat awalan itu sebagai kata ("PO-2026-0456", "KSC/PO-…", "LOT-2607-0001")."""
    if not head or re.search(rf"(?:^|[/\s]){re.escape(head)}(?![A-Za-z])", name, re.IGNORECASE):
        return name
    return f"{head} {name}"


async def source_labels(sources: List[str]) -> Dict[str, str]:
    """SATU resolver label asal yang terbaca manusia (disimpan di job; tampil di Antrean Printer, rincian job, C5, dan
    — ADAPTASI P5 — kelompok daftar Cetak & Verifikasi). Banyak `source` sekaligus: satu kueri per jenis dokumen.
    → {source: label}; jenis tak dikenal / kosong = ""."""
    parsed = {s: split_source(s) for s in dict.fromkeys(x or "" for x in (sources or []))}
    want: Dict[str, set] = {}
    for kind, ref in parsed.values():
        if ref and (kind in _SOURCE_DOC or kind in _GRN_KINDS):
            want.setdefault(kind, set()).add(ref)
    names: Dict[Tuple[str, str], str] = {}
    for kind, refs in want.items():
        ids = sorted(refs)
        if kind in _GRN_KINDS:
            async for t in db.wms_tasks.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "po_number": 1, "product_name": 1}):
                names[(kind, t["id"])] = " · ".join(
                    x for x in (t.get("po_number") and _with_prefix("PO", t["po_number"]), t.get("product_name")) if x)
        else:
            coll, field = _SOURCE_DOC[kind]
            async for d in db[coll].find({"id": {"$in": ids}}, {"_id": 0, "id": 1, field: 1}):
                names[(kind, d["id"])] = d.get(field) or ""
    out: Dict[str, str] = {}
    for s, (kind, ref) in parsed.items():
        if not kind:
            out[s] = ""
        elif kind in SOURCE_FIXED and not ref:
            out[s] = SOURCE_FIXED[kind]
        elif SOURCE_PREFIX.get(kind) is None:
            out[s] = ""
        else:
            name = (names.get((kind, ref)) or "").strip()
            out[s] = _with_prefix(SOURCE_PREFIX[kind], name) if name else f"{SOURCE_NOUN[kind]} tanpa nomor"
    return out


async def source_label(source: str) -> str:
    """Label asal satu job (pratinjau, job cetak) — resolver yang sama dengan `source_labels`."""
    return (await source_labels([source or ""]))[source or ""]


def roll_source_key(r: Dict[str, Any]) -> str:
    """ADAPTASI P5 — dokumen asal SATU roll dalam bentuk `source` yang dimengerti `_doc_query` (pratinjau/job cetak):
    roll itu termasuk `document_rolls(kunci)`. Urutan: potongan (`cut:<induk>` — anak menyalin field induk, termasuk
    po_id) → Barang Masuk Manual → sesi pendaftaran awal → PO → penerimaan tanpa PO → "" (tanpa dokumen). Lot sengaja
    tidak dipakai: semua roll punya lot (saringan sendiri di layar)."""
    acq = r.get("acquired") or {}
    reg = (r.get("registration") or {}).get("session_id")
    if r.get("parent_roll_id"):
        return f"cut:{r['parent_roll_id']}"
    if acq.get("via") == "manual_receipt" and acq.get("ref_id"):
        return f"manual_receipt:{acq['ref_id']}"
    if reg:
        return f"reg:{reg}"
    if r.get("po_id"):
        return f"po:{r['po_id']}"
    if r.get("grn_task_id"):
        return f"grn:{r['grn_task_id']}"
    return ""


async def roll_dokumen(teks: str) -> List[Dict[str, Any]]:
    """Cabang `$or` roll yang dokumen asalnya bernomor seperti `teks` (kebalikan `source_labels`): PO, kedatangan, penerimaan manual, atau sesi daftar awal."""
    from pagination import search_pattern
    rx = {"$regex": search_pattern(teks), "$options": "i"}
    ids = {kind: await db[coll].distinct("id", {field: rx}) for kind, (coll, field) in _SOURCE_DOC.items()}
    tugas = await db.wms_tasks.distinct("id", {"flow_type": "inbound", "po_number": rx})
    out = [{"po_id": {"$in": ids.get("po") or []}}, {"grn_task_id": {"$in": tugas}}, {"acquired.ref_id": {"$in": [*tugas, *(ids.get("manual_receipt") or [])]}},
           {"registration.session_id": {"$in": ids.get("reg") or []}}]
    return [x for x in out if next(iter(x.values()))["$in"]]


async def attach_sources(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """ADAPTASI P5 — `source_key` + `source_label` per baris kandidat cetak (di tempat). Field asal dibaca ulang dalam
    satu kueri per id, jadi proyeksi daftar pemanggil (urutan kueri lama `untagged_rolls`) tidak berubah."""
    ids = [r["id"] for r in rows if r.get("id")]
    if not ids:
        return rows
    proj = {"_id": 0, "id": 1, "parent_roll_id": 1, "acquired.via": 1, "acquired.ref_id": 1,
            "registration.session_id": 1, "po_id": 1, "grn_task_id": 1}
    keys = {d["id"]: roll_source_key(d) async for d in db.inventory_rolls.find({"id": {"$in": ids}}, proj)}
    labels = await source_labels([k for k in keys.values() if k])
    for r in rows:
        k = keys.get(r.get("id"), "")
        r["source_key"], r["source_label"] = k, labels.get(k, "") if k else ""
    return rows


def _doc_query(source: str, scope_ids: List[str]) -> Tuple[str, str, Dict[str, Any], List[Tuple[str, int]]]:
    kind, ref = split_source(source)
    if not ref or kind not in SOURCE_PREFIX:
        raise HTTPException(status_code=400, detail="Sebutkan dokumen: po:<id>, lot:<id>, grn:<tugas>, reg:<sesi>, cut:<roll>, "
                                                    "manual_receipt:<id>")
    q: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids}} if scope_ids else {}
    sort: List[Tuple[str, int]] = [("roll_no", 1)]
    if kind == "po":
        q["po_id"] = ref
    elif kind == "lot":
        q["lot_id"] = ref
    elif kind in ("grn", "inbound_scan", "inbound"):
        q["$or"] = [{"grn_task_id": ref}, {"acquired.ref_id": ref}, {"inbound_task_id": ref}, {"qc_task_id": ref}]
        sort = [("created_at", 1), ("roll_no", 1)]
    elif kind == "reg":
        q["registration.session_id"] = ref
    elif kind == "cut":
        q["parent_roll_id"] = ref           # M-10 — roll ANAK hasil potong roll induk `ref` (induk tidak ikut)
        sort = [("created_at", 1), ("roll_no", 1)]
    elif kind == "manual_receipt":          # ADAPTASI P1a — roll yang lahir dari posting BMM `ref` (indeks `acquired.ref_id`)
        q["acquired.ref_id"] = ref
        q["acquired.via"] = "manual_receipt"
    return kind, ref, q, sort


async def _bmm_order(receipt_id: str) -> Dict[str, int]:
    """ADAPTASI P1a — urutan roll Barang Masuk Manual = `roll_ids` dokumen (urutan baris & panjang saat posting)."""
    d = await db.manual_receipts.find_one({"id": receipt_id}, {"_id": 0, "roll_ids": 1}) or {}
    return {rid: i for i, rid in enumerate(d.get("roll_ids") or [])}


async def _reg_line_order(session_id: str, pending_only: bool = False) -> Dict[str, int]:
    """Urutan baris sesi pendaftaran (berkas opname): line_id → nomor urut. `pending_only` = hanya baris yang tagnya
    belum ditulis (`tag_state=pending_write`) — kandidat cetak sesi itu (I-2)."""
    q: Dict[str, Any] = {"session_id": session_id}
    if pending_only:
        q["tag_state"] = "pending_write"
    rows = await db.initial_registration_lines.find(q, {"_id": 0, "id": 1}).sort(
        [("created_at", 1), ("id", 1)]).to_list(None)
    return {ln["id"]: i for i, ln in enumerate(rows)}


async def document_rolls(source: str, scope_ids: List[str], limit: int = MAX_DOC_ROLLS) -> List[Dict[str, Any]]:
    """Roll satu dokumen dalam URUTAN dokumen: penerimaan = urutan pindai, PO/lot = nomor roll, sesi pendaftaran awal =
    urutan baris sesi, potong (`cut:<induk>`) = roll anak roll induk itu (urut waktu lahir; induk tidak ikut), Barang Masuk
    Manual (`manual_receipt:<id>`) = urutan `roll_ids` dokumen."""
    kind, ref, q, sort = _doc_query(source, scope_ids)
    if kind == "manual_receipt":
        order = await _bmm_order(ref)
        rolls = await db.inventory_rolls.find(q, {"_id": 0}).to_list(DOC_SCAN_CAP)
        rolls.sort(key=lambda r: (order.get(r["id"], 10 ** 9), r.get("roll_no") or ""))
        return rolls[:limit]
    if kind == "reg":
        order = await _reg_line_order(ref)
        rolls = await db.inventory_rolls.find(q, {"_id": 0}).to_list(DOC_SCAN_CAP)
        rolls.sort(key=lambda r: (order.get((r.get("registration") or {}).get("line_id"), 10 ** 9), r.get("roll_no") or ""))
        return rolls[:limit]
    return await db.inventory_rolls.find(q, {"_id": 0}).sort(sort).to_list(limit)


def _tag_unproven(t: Dict[str, Any]) -> bool:
    """Tag hidup yang label RFID-nya MUNGKIN masih perlu dicetak (penyaring kueri, I-2): tanpa penanda bukti chip,
    bukan EPC ketikan/simulasi. Pesanan job (`print_job_id`) dinilai terpisah (`held_tags`, review N-2). Keputusan akhir
    tetap `classify`."""
    return not (t.get("activated_at") or t.get("activated_by_job") or t.get("written_via") or t.get("written_by_device_id")
                or t.get("last_seen_at") or t.get("label_printed_at") or t.get("simulated")
                or t.get("epc_source") == "manual")


async def held_tags(tags: Dict[str, Dict[str, Any]]) -> set:
    """Review N-2 — tag yang pesanannya (`print_job_id`) MASIH dipegang: job pemegang ada dan punya item terbuka untuk
    tag itu, atau job pemegang belum tersisip tetapi pesanannya < `RESERVATION_ORPHAN_S` (sedang dibuat). Pesanan
    yatim/basi = tidak dipegang (roll tetap tampil dan bisa dicetak; sapuan `release_stale_reservations` melepasnya)."""
    from services.rfid_print_service import RESERVATION_ORPHAN_S
    want = {tid: t["print_job_id"] for tid, t in tags.items() if t.get("print_job_id")}
    if not want:
        return set()
    jobs = {j["id"]: j async for j in db.rfid_print_jobs.find(
        {"id": {"$in": sorted(set(want.values()))}},
        {"_id": 0, "id": 1, "status": 1, "items.tag_id": 1, "items.status": 1, "items.resolution": 1,
         "items.conflict": 1})}
    cutoff = (_now() - timedelta(seconds=RESERVATION_ORPHAN_S)).isoformat()
    held = set()
    for tid, jid in want.items():
        j = jobs.get(jid)
        if j is None:
            if (tags[tid].get("print_reserved_at") or "") >= cutoff:
                held.add(tid)
        elif any(i.get("tag_id") == tid and open_item(i, j.get("status")) for i in j.get("items") or []):
            held.add(tid)
    return held


async def queued_tags(tag_ids: List[str]) -> Dict[str, str]:
    """Review N2-1 — tag yang label RFID-nya SEDANG di antrean cetak: pesanan `print_job_id` masih dipegang
    (`held_tags`) atau ada di item terbuka job tulis-chip (job lama tanpa pesanan). → {tag_id: nomor job}."""
    from services.rfid_print_service import RFID_WRITE_KINDS
    ids = [t for t in dict.fromkeys(tag_ids or []) if t]
    if not ids:
        return {}
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "print_job_id": 1, "print_reserved_at": 1})}
    held = await held_tags(tags)
    out: Dict[str, str] = {}
    if held:
        nums = {j["id"]: j.get("job_number") or j["id"] async for j in db.rfid_print_jobs.find(
            {"id": {"$in": sorted({tags[t]["print_job_id"] for t in held})}}, {"_id": 0, "id": 1, "job_number": 1})}
        for t in held:
            out[t] = nums.get(tags[t]["print_job_id"], "yang sedang dibuat")
    rest = [t for t in ids if t not in out]
    if rest:
        async for j in db.rfid_print_jobs.find(
                {"kind": {"$in": list(RFID_WRITE_KINDS)},
                 "items": {"$elemMatch": {"tag_id": {"$in": rest}, "status": {"$in": [*OPEN_ITEM, "failed", None]}}}},
                {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.tag_id": 1, "items.status": 1,
                 "items.resolution": 1, "items.conflict": 1}):
            for it in j.get("items") or []:
                if it.get("tag_id") in rest and open_item(it, j.get("status")):
                    out.setdefault(it["tag_id"], j.get("job_number") or j["id"])
    return out


async def document_candidates(source: str, scope_ids: List[str]) -> Dict[str, Any]:
    """I-2 — roll dokumen yang MASIH perlu label RFID, disaring SEBELUM batas `MAX_DOC_ROLLS`: stok fisik dan (tanpa tag,
    tautan tag basi, atau tag hidup tanpa bukti chip). Sesi pendaftaran: baris `pending_write` dalam urutan baris + roll
    sesi tanpa tag. → {rolls (≤ batas, urutan dokumen), total kandidat, truncated, doc_rolls (roll fisik dokumen)}."""
    from services import rfid_service
    kind, ref, q, sort = _doc_query(source, scope_ids)
    phys = {"status": {"$in": rfid_service.PHYSICAL_STATUSES}, "length_remaining": {"$gt": 0}}
    proj = {"_id": 0, "id": 1, "rfid_tag_id": 1, "roll_no": 1, "created_at": 1, "registration.line_id": 1}
    lines_capped = False
    if kind == "reg":
        order = await _reg_line_order(ref, pending_only=True)
        lines_capped = len(order) >= DOC_SCAN_CAP
        light = await db.inventory_rolls.find({**q, **phys}, proj).to_list(None)
        doc_n = len(light)
        light = [r for r in light if not r.get("rfid_tag_id") or (r.get("registration") or {}).get("line_id") in order]
        light.sort(key=lambda r: (0 if (r.get("registration") or {}).get("line_id") in order else 1,
                                  order.get((r.get("registration") or {}).get("line_id"), 10 ** 9), r.get("roll_no") or ""))
    else:
        light = await db.inventory_rolls.find({**q, **phys}, proj).sort(sort).to_list(None)
        doc_n = len(light)
        if kind == "manual_receipt":
            order = await _bmm_order(ref)
            light.sort(key=lambda r: (order.get(r["id"], 10 ** 9), r.get("roll_no") or ""))
    tag_ids = [r["rfid_tag_id"] for r in light if r.get("rfid_tag_id")]
    tags = {t["id"]: t async for t in db.rfid_tags.find({"id": {"$in": tag_ids}}, {
        "_id": 0, "id": 1, "status": 1, "activated_at": 1, "activated_by_job": 1, "written_via": 1,
        "written_by_device_id": 1, "last_seen_at": 1, "label_printed_at": 1, "print_job_id": 1, "print_reserved_at": 1,
        "simulated": 1, "epc_source": 1})} if tag_ids else {}
    live = set(rfid_service.LIVE_TAG_STATUSES)
    held = await held_tags({k: v for k, v in tags.items() if v.get("status") in live})

    def _cand(r: Dict[str, Any]) -> bool:
        t = tags.get(r.get("rfid_tag_id") or "")
        return (not r.get("rfid_tag_id") or not t or t.get("status") not in live
                or (_tag_unproven(t) and t["id"] not in held))
    cand = [r["id"] for r in light if _cand(r)]
    in_queue = sum(1 for r in light if (r.get("rfid_tag_id") or "") in held)
    pick = cand[:MAX_DOC_ROLLS]
    full = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": pick}}, {"_id": 0})}
    return {"rolls": [full[i] for i in pick if i in full], "total": len(cand), "truncated": len(cand) > len(pick),
            "doc_rolls": doc_n, "in_queue": in_queue, "labelled": max(0, doc_n - len(cand) - in_queue),
            "scan_capped": doc_n >= DOC_SCAN_CAP or lines_capped, "scan_cap": DOC_SCAN_CAP}


async def rolls_in_order(roll_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Roll menurut URUTAN permintaan (duplikat dibuang). → (roll ditemukan, id yang tidak ditemukan)."""
    order = [x for x in dict.fromkeys(roll_ids or []) if x]
    found = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": order}}, {"_id": 0})}
    return [found[i] for i in order if i in found], [i for i in order if i not in found]


# ─── Keputusan per roll (pengaman EPC) ───────────────────────────────────────
def open_item(it: Dict[str, Any], job_status: Optional[str] = None) -> bool:
    """Item cetak yang masih "memegang" roll/tag-nya: belum dimulai, sedang dicetak, tidak pasti, gagal belum diputus,
    bertentangan. M-1 — item job lama tanpa `status`: terbuka selama jobnya masih antre/dicetak."""
    s = it.get("status")
    if s is None and job_status is not None:
        return job_status in ("queued", "printing")
    return s in OPEN_ITEM or (s == "failed" and not it.get("resolution")) or bool(it.get("conflict"))


_open_item = open_item


async def _busy_rolls(roll_ids: List[str]) -> Dict[str, str]:
    from services.rfid_print_service import RFID_WRITE_KINDS
    out: Dict[str, str] = {}
    want = set(roll_ids)
    async for j in db.rfid_print_jobs.find(
            {"kind": {"$in": list(RFID_WRITE_KINDS)},
             "items": {"$elemMatch": {"roll_id": {"$in": roll_ids}, "status": {"$in": [*OPEN_ITEM, "failed", None]}}}},
            {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.roll_id": 1, "items.status": 1,
             "items.resolution": 1, "items.conflict": 1}):
        for it in j.get("items") or []:
            if it.get("roll_id") in want and open_item(it, j.get("status")):
                out.setdefault(it["roll_id"], j.get("job_number") or j["id"])
    return out


async def open_text_reprints(roll_ids: List[str]) -> Dict[str, str]:
    """roll_id → nomor job cetak ulang TEKS (`text_reprint`, job lama sebelum KODE Task 8) yang masih terbuka untuk roll itu:
    label teks itu belum selesai — ganti tag / label kode baru menunggu job itu selesai/dibatalkan."""
    out: Dict[str, str] = {}
    if not roll_ids:
        return out
    want = set(roll_ids)
    async for j in db.rfid_print_jobs.find(
            {"kind": "text_reprint", "items": {"$elemMatch": {"roll_id": {"$in": list(want)},
                                                              "status": {"$in": [*OPEN_ITEM, "failed", None]}}}},
            {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.roll_id": 1, "items.status": 1,
             "items.resolution": 1, "items.conflict": 1}):
        for it in j.get("items") or []:
            if it.get("roll_id") in want and open_item(it, j.get("status")):
                out.setdefault(it["roll_id"], j.get("job_number") or j["id"])
    return out


async def _device_read_epcs(epcs: List[str]) -> Dict[str, str]:
    """I-3 — EPC yang pernah terbaca PERANGKAT (bukan simulasi) tanpa membaca semua bacaan: `distinct` EPC lewat indeks
    `epc`, lalu satu `find_one` ber-indeks per EPC yang punya bacaan (simulasi disaring)."""
    if not epcs:
        return {}
    out: Dict[str, str] = {}
    for e in await db.rfid_reads.distinct("epc", {"epc": {"$in": epcs}}):
        r = await db.rfid_reads.find_one({"epc": e, "source": {"$ne": "simulated"}, "simulated": {"$ne": True}},
                                         {"_id": 0, "device_name": 1})
        if r is not None:
            out[e] = r.get("device_name") or "perangkat"
    return out


async def _chip_proofs(tags: Dict[str, Dict[str, Any]]) -> Tuple[Dict[str, str], set, set]:
    """→ ({tag_id: bukti chip}, {tag_id EPC dari chip lain (opname)}, {tag_id lama yang lahir lewat endpoint ber-EPC
    ketikan (asal tidak tercatat)})."""
    from services.rfid_print_service import RFID_WRITE_KINDS
    proven: Dict[str, str] = {}
    ids = list(tags)
    if not ids:
        return proven, set(), set()
    for t in tags.values():
        if t.get("activated_at") or t.get("activated_by_job"):
            proven[t["id"]] = "tag pernah diaktifkan oleh bukti cetak/chip"
        elif t.get("written_via") or t.get("written_by_device_id"):
            proven[t["id"]] = "chip ditulis handheld"
        elif t.get("last_seen_at"):
            proven[t["id"]] = f"EPC terbaca {t.get('last_seen_device_name') or 'perangkat'}"
        elif t.get("label_printed_at"):
            proven[t["id"]] = f"label RFID pernah terkonfirmasi tercetak ({t.get('label_printed_job_number') or 'job'})"
    # M-1 — item job lama tanpa `item_id`/`status` di job yang sudah tercetak = bukti (dimigrasi baru saat dibuka).
    printed = ["printed", "partial", "verified", "verified_with_issues", "needs_review"]
    async for j in db.rfid_print_jobs.find(
            {"kind": {"$in": list(RFID_WRITE_KINDS)},
             "$or": [{"items": {"$elemMatch": {"tag_id": {"$in": ids}, "status": "confirmed"}}},
                     {"status": {"$in": printed}, "items": {"$elemMatch": {"tag_id": {"$in": ids},
                                                                           "status": {"$exists": False}}}}]},
            {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.tag_id": 1, "items.status": 1}):
        for it in j.get("items") or []:
            if it.get("tag_id") in tags and (it.get("status") == "confirmed"
                                             or (it.get("status") is None and j.get("status") in printed)):
                proven.setdefault(it["tag_id"], f"label RFID pernah terkonfirmasi tercetak ({j.get('job_number') or j['id']})")
    by_epc = {t["epc"]: t["id"] for t in tags.values() if t.get("epc") and t["id"] not in proven}
    if by_epc:
        for e, dev in (await _device_read_epcs(list(by_epc))).items():
            proven.setdefault(by_epc[e], f"EPC terbaca {dev}")
        rest = [e for e in by_epc if by_epc[e] not in proven]
        if rest:
            async for s in db.rfid_verify_sessions.find({"proof_epcs": {"$in": rest}}, {"_id": 0, "proof_epcs": 1}):
                for e in set(s.get("proof_epcs") or []) & set(rest):
                    proven.setdefault(by_epc[e], "EPC terbaca C5/reader di sesi verifikasi")
    reg_read = {(ln.get("result") or {}).get("tag_id") async for ln in db.initial_registration_lines.find(
        {"result.tag_id": {"$in": ids, "$type": "string"}, "tag_state": {"$ne": "pending_write"}},   # `$type` = indeks parsial
        {"_id": 0, "result.tag_id": 1})}
    legacy = [t["id"] for t in tags.values() if t.get("status") == "active" and not t.get("epc_source")]
    audited = {a["entity_id"] async for a in db.audit_logs.find(
        {"action": "rfid_tag_encoded", "entity_id": {"$in": legacy}}, {"_id": 0, "entity_id": 1})} if legacy else set()
    return proven, reg_read, audited


async def classify(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keputusan cetak label RFID per roll, URUTAN masukan dipertahankan. `action`: new_epc | write_epc | skip.
    Tanpa efek samping (dipakai pratinjau): tautan tag basi hanya DITANDAI (`tautan_basi`), dilepas saat job dibuat."""
    from services import rfid_service
    from services.epc import canonical_epc
    ids = [r["id"] for r in rolls]
    busy = await _busy_rolls(ids) if ids else {}
    tag_ids = [r["rfid_tag_id"] for r in rolls if r.get("rfid_tag_id")]
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}}, {"_id": 0})} if tag_ids else {}
    proven, reg_read, audited = await _chip_proofs(tags)
    out: List[Dict[str, Any]] = []
    for r in rolls:
        row = {"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "tag_id": None, "epc": None}
        tag = tags.get(r.get("rfid_tag_id") or "")

        def skip(code: str, reason: str) -> None:
            row.update(action="skip", code=code, reason=reason)
        if r.get("status") not in rfid_service.PHYSICAL_STATUSES or (r.get("length_remaining") or 0) <= 0:
            skip("bukan_stok", f"Roll tidak lagi stok fisik (status {r.get('status') or '-'}) — tidak dicetak.")
        elif r["id"] in busy:
            skip("di_antrean", f"Masih di antrean / tinjauan cetak {busy[r['id']]} — selesaikan job itu dulu.")
            row["job_number"] = busy[r["id"]]   # uji pakai T3 — layar rincian dokumen menyebut job antreannya
        elif not r.get("rfid_tag_id"):
            row.update(action="new_epc", code="tanpa_tag", reason=ACTION_LABEL["new_epc"])
        elif not tag:
            # M-4 — roll menunjuk tag yang tidak hidup (pensiun/hilang): tautan basi dilepas saat job dibuat, EPC baru.
            row.update(action="new_epc", code="tautan_basi",
                       reason="Tautan tag lama tidak hidup — dilepas, EPC baru dibuat sistem")
        else:
            row.update(tag_id=tag["id"], epc=tag.get("epc"))
            try:
                canonical_epc(tag.get("epc") or "")
                valid = True
            except ValueError:
                valid = False
            if not valid:
                skip("epc_tidak_sah", "EPC tag tidak sah — pakai Ganti tag (EPC baru).")
            elif tag.get("simulated"):
                skip("epc_simulasi", "Tag ini lahir dari mode simulasi — EPC simulasi tidak boleh ditulis ke chip nyata. "
                                     f"{RETAG_HINT}")
            elif tag["id"] in proven:
                skip("chip_terbukti", f"Chip sudah terbukti: {proven[tag['id']]} — chip kedua ber-EPC sama tidak "
                                      f"boleh dibuat. {RETAG_HINT}")
            elif tag.get("epc_source") == "manual" or tag["id"] in reg_read:
                skip("epc_luar", "EPC tag ini berasal dari chip lain (dipindai/diketik atau EPC lama hasil opname) — "
                                 f"chip kedua ber-EPC sama tidak boleh dibuat. {RETAG_HINT}")
            elif tag["id"] in audited:
                skip("asal_tidak_jelas", "Tag lama dibuat lewat jalur yang bisa memakai EPC ketikan; asal EPC tidak "
                                         f"tercatat — bisa EPC chip pabrik. {RETAG_HINT}")
            else:
                row.update(action="write_epc", code="tag_belum_chip", reason=ACTION_LABEL["write_epc"])
        out.append(row)
    return out


#: KODE (alat ganti kode produk, Task 4) — sebab "dilewati" yang TETAP boleh dicetak ulang bila label roll mencetak kode
#: produk lama: chip sudah ada & tidak boleh dibuat kembarannya → KODE Task 8 (R-T8a): GANTI TAG (EPC baru).
KODE_ULANG_DARI = ("chip_terbukti", "epc_luar", "asal_tidak_jelas")


def perlu_cetak_ulang_kode(roll: Dict[str, Any]) -> bool:
    """Roll yang labelnya mencetak kode produk LAMA (`inventory_rolls.label_cetak_ulang`, dipasang alat ganti kode)?"""
    return bool((roll.get("label_cetak_ulang") or {}).get("kode_baru"))


async def cetak_ulang_kode(rolls: List[Dict[str, Any]], decisions: List[Dict[str, Any]],
                           boleh_ganti_tag: Optional[bool] = True) -> set:
    """Id roll yang labelnya mencetak kode lama DAN tag HIDUP-nya tidak boleh ditulis ulang (`KODE_ULANG_DARI`) → GANTI
    TAG (KODE Task 8, R-T8a: label RFID 70 × 22 = satu stiker berchip; mencetak teks saja di stok berchip menghasilkan chip
    tak tertulis — EPC pabrik = bacaan nyasar — dan stiker lama berchip dicabut → roll kehilangan RFID). Roll yang tagnya
    belum pernah dicetak tetap lewat jalur tag biasa (label baru mencetak kode baru); roll di antrean/bukan stok/sedang
    dalam perpindahan tidak ikut. Hanya membaca.

    `boleh_ganti_tag` = pelaku memegang izin ganti tag (`wms.approve`, sama dengan "Ganti tag"): False → baris itu dilewati
    `butuh_izin_ganti_tag` (keputusan diubah di tempat); None = pemanggil internal (retag/cetak ulang job) — tidak
    dialihkan, keputusan lama tetap."""
    if boleh_ganti_tag is None:
        return set()
    plan_of = {d["roll_id"]: d for d in decisions}
    calon = [r for r in rolls if perlu_cetak_ulang_kode(r) and (plan_of.get(r["id"]) or {}).get("action") == "skip"
             and plan_of[r["id"]].get("code") in KODE_ULANG_DARI and plan_of[r["id"]].get("tag_id")]
    if not calon:
        return set()
    # Label teks kode baru yang masih di antrean (job cetak ulang teks Task 4 yang terbuka) tidak ditimpa ganti tag:
    # keputusannya "di_antrean" sampai job itu selesai/dibatalkan.
    antre = await open_text_reprints([r["id"] for r in calon])
    ids = set()
    for r in calon:
        mv = r.get("active_movement") or {}
        if r["id"] in antre:
            plan_of[r["id"]].update(code="di_antrean", job_number=antre[r["id"]],
                                    reason=f"Label kode baru masih di antrean cetak ulang {antre[r['id']]} — selesaikan "
                                           "job itu dulu.")
        elif mv.get("id"):   # sama dengan `rfid_print_service.retag_checks` — ganti tag tidak mem-bypass perpindahan
            plan_of[r["id"]].update(code="bergerak", reason=(
                f"Roll sedang dalam perpindahan {mv.get('number') or mv['id']} — selesaikan/batalkan dulu sebelum "
                "mengganti tag (label masih mencetak kode produk lama)."))
        else:
            ids.add(r["id"])
    if boleh_ganti_tag is False:
        for rid in ids:
            plan_of[rid].update(code="butuh_izin_ganti_tag", reason=(
                "Label roll ini masih mencetak kode produk lama — label RFID-nya harus diganti tag (EPC baru), dan ganti "
                "tag butuh izin persetujuan gudang (wms.approve). Minta pengelola akses menambahkan izin itu."))
        return set()
    return ids


def skip_groups(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        if r.get("action") != "skip":
            continue
        g = groups.setdefault(r["code"], {"code": r["code"], "label": SKIP_LABEL.get(r["code"], r["code"]), "count": 0,
                                          "roll_nos": [], "reason": r["reason"]})
        g["count"] += 1
        if len(g["roll_nos"]) < 12:
            g["roll_nos"].append(r["roll_no"])
    return list(groups.values())


def nothing_to_print(rows: List[Dict[str, Any]]) -> str:
    sk = [r for r in rows if r.get("action") == "skip"]
    head = "; ".join(f"{r['roll_no']}: {r['reason']}" for r in sk[:3])
    more = f" (+{len(sk) - 3} roll lain)" if len(sk) > 3 else ""
    return f"Tidak ada label RFID yang bisa dicetak — {head}{more}"


# ─── Printer & antrean ───────────────────────────────────────────────────────
def printer_row(d: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Satu printer untuk layar (sama dengan `/rfid/printer-status`): connector online = heartbeat ≤ 5 mnt; printer siap
    = laporan kesehatan ≤ 2 mnt berstatus siap/mencetak."""
    from services.rfid_printer_protocol import _caps
    now = now or _now()
    hb = d.get("last_heartbeat") or ""
    ph = d.get("printer_health") or {}
    fresh = bool(ph.get("at")) and ph["at"] >= (now - timedelta(seconds=HEALTH_FRESH_S)).isoformat()
    return {"id": d["id"], "code": d.get("code"), "name": d.get("name"), "last_heartbeat": hb or None,
            "online": bool(hb) and hb >= (now - timedelta(seconds=ONLINE_S)).isoformat(),
            "connector": {k: (d.get("connector_health") or {}).get(k) for k in
                          ("at", "version", "host", "instance_id", "last_error", "ledger")},
            "printer_state": ph.get("state") if fresh else ("unknown" if ph else None),
            "printer_checked_at": ph.get("checked_at"), "printer_detail": ph.get("detail"),
            "printer_ready": fresh and ph.get("state") in ("ready", "printing"),
            "last_confirmed_output_at": ph.get("last_confirmed_output_at"),
            "connector_conflict": d.get("connector_conflict"), "capabilities": _caps(d),
            "enabled": d.get("enabled") is not False}


def sebut_printer(nama: str) -> str:
    """Sebutan printer di dalam kalimat; nama yang sudah diawali kata "Printer" tidak diulang."""
    return nama if (nama or "").strip().lower().startswith("printer") else f"printer {nama}"


def _kapital(teks: str) -> str:
    return teks[:1].upper() + teks[1:]


async def printer_readiness(warehouse_id: Optional[str], kind: str = "rfid_tag",
                            device_id: Optional[str] = None) -> Dict[str, Any]:
    """Printer untuk jenis label ini → `state`: no_printer | offline | not_ready | ready, + `warning` (kalimat). G1-B —
    `device_id` = printer TUJUAN yang dipilih (gudang mana pun); tanpa itu = printer mana pun di gudang roll."""
    if device_id:
        return await _kesiapan_tujuan(device_id, kind)
    from services.rfid_printer_protocol import KIND_CAPABILITY
    from services.rfid_service import DEVICE_SECRET_PROJECTION
    cap = KIND_CAPABILITY.get(kind, "rfid")
    what = "Label QR 58 × 40" if cap == "qr" else "RFID 70 × 22"
    now = _now()
    rows = [printer_row(d, now) async for d in db.rfid_devices.find(
        {"type": "printer", "warehouse_id": warehouse_id}, DEVICE_SECRET_PROJECTION)] if warehouse_id else []
    capable = [p for p in rows if p["enabled"] and cap in p["capabilities"]]
    online = [p for p in capable if p["online"]]
    ready = [p for p in online if p["printer_ready"]]
    if not capable:
        state = "no_printer"
        warning = (f"Belum ada printer {what} aktif di gudang ini — pilih printer lain, atau label menunggu "
                   "sampai printer gudang ini didaftarkan dan menyala." if cap == "rfid" else
                   "Belum ada printer di gudang ini yang dinyalakan untuk Label QR 58 × 40 — pilih printer lain, atau label menunggu sampai "
                   "admin mencentang 'Label QR 58 × 40' di Profil printer (media 58 × 40 tanpa inlay), atau cetak lewat "
                   "browser.")
    elif not online:
        last = max((p["last_heartbeat"] or "" for p in capable), default="")
        state = "offline"
        warning = ("Connector printer tidak aktif" + (f" (terakhir terlihat {waktu_wib(last) or 'tidak terbaca'})" if last
                                                      else " (belum pernah terlihat)")
                   + " — label menunggu sampai connector di PC gudang menyala.")
    elif not ready:
        p = online[0]
        st = PRINTER_STATE_LABEL.get(p.get("printer_state") or "unknown", p.get("printer_state") or "")
        state = "not_ready"
        warning = f"Printer {p.get('name') or p.get('code')}: {st} — label berikut menunggu sampai printer siap."
    else:
        state, warning = "ready", ""
    best = (ready or online or capable or [None])[0]
    return {"kind": kind, "capability": cap, "state": state, "warning": warning, "printers": capable,
            "online": len(online), "ready": len(ready), "best_printer_id": (best or {}).get("id")}


async def _kesiapan_tujuan(device_id: str, kind: str) -> Dict[str, Any]:
    """G1-B — kesiapan SATU printer tujuan. Printer mati/belum siap bukan penolakan: label menunggu di antreannya."""
    from services.rfid_printer_protocol import KIND_CAPABILITY
    from services.rfid_printer_tujuan import JENIS_LABEL, keadaan
    from services.rfid_service import DEVICE_SECRET_PROJECTION
    cap = KIND_CAPABILITY.get(kind, "rfid")
    d = await db.rfid_devices.find_one({"id": device_id, "type": "printer"}, DEVICE_SECRET_PROJECTION)
    p = printer_row(d) if d else None
    nama = (p or {}).get("name") or (p or {}).get("code") or "tujuan"
    pindah = "Label bisa dipindah ke printer lain atau dibatalkan."
    if not p or not p["enabled"]:
        state, warning = "no_printer", f"{_kapital(sebut_printer(nama))} sudah dinonaktifkan — pindahkan label ini ke printer lain."
    elif cap not in p["capabilities"]:
        state = "no_printer"
        warning = (f"{_kapital(sebut_printer(nama))} tidak lagi mencetak {JENIS_LABEL.get(kind, 'label ini')} — pindahkan label ini ke "
                   "printer lain.")
    elif not p["online"]:
        sejak = waktu_wib(p["last_heartbeat"])
        state = "offline"
        warning = (f"Menunggu {sebut_printer(nama)} menyala" + (f" (terakhir hidup {sejak})" if sejak else "")
                   + f". Label keluar sendiri begitu printer hidup. {pindah}")
    elif not p["printer_ready"]:
        st = keadaan(p)["status_label"]   # kata yang sama dengan pemilih printer
        state, warning = "not_ready", f"Menunggu {sebut_printer(nama)} siap ({st[:1].lower() + st[1:]}). {pindah}"
    else:
        state, warning = "ready", ""
    return {"kind": kind, "capability": cap, "state": state, "warning": warning,
            "printers": [p] if p and p["enabled"] else [], "online": int(state in ("not_ready", "ready")),
            "ready": int(state == "ready"), "best_printer_id": device_id, "target": True}


async def kesiapan_job(job: Dict[str, Any]) -> Dict[str, Any]:
    """G1-B — kesiapan printer yang akan mencetak job ini (printer tujuan, atau printer gudang roll)."""
    return await printer_readiness(job.get("warehouse_id"), job.get("kind") or "rfid_tag", job.get("target_device_id"))


async def queue_ahead(warehouse_id: Optional[str], kind: str = "rfid_tag",
                      before: Optional[str] = None, exclude_id: Optional[str] = None,
                      device_id: Optional[str] = None) -> Dict[str, int]:
    """Job yang akan diambil printer LEBIH DULU (klaim FIFO `created_at`, jenis label berkemampuan sama). G1-B —
    `device_id` = antrean printer tujuan itu."""
    from services.rfid_printer_protocol import KIND_CAPABILITY
    from services.rfid_printer_tujuan import antrean_q
    cap = KIND_CAPABILITY.get(kind, "rfid")
    kinds = [k for k, c in KIND_CAPABILITY.items() if c == cap]
    dev = await db.rfid_devices.find_one({"id": device_id}, {"_id": 0, "warehouse_id": 1}) if device_id else None
    q: Dict[str, Any] = {**antrean_q(warehouse_id, device_id, (dev or {}).get("warehouse_id")),
                         "status": {"$in": ["queued", "printing"]}, "kind": {"$in": kinds}}
    if before:
        q["created_at"] = {"$lt": before}
    if exclude_id:
        q["id"] = {"$ne": exclude_id}
    jobs = labels = 0
    async for j in db.rfid_print_jobs.find(q, {"_id": 0, "counts": 1, "item_count": 1}):
        c = j.get("counts") or {}
        jobs += 1
        labels += int(c.get("pending", j.get("item_count") or 0) or 0) + int(c.get("started") or 0)
    return {"ahead_jobs": jobs, "ahead_labels": labels}


async def manual_mark(job: Dict[str, Any], pr: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """"Tandai Tercetak" (pemilik 20 Des): job tag RFID hanya bila TIDAK ada printer RFID ber-connector aktif di gudang
    (printer yang aktif harus mencetak & membaca balik chip); izin persetujuan. Job QR/teks: izin pindai (tetap).
    `pr` = hasil `printer_readiness` yang sudah dihitung pemanggil (M-12: tidak dihitung dua kali)."""
    from services.rfid_print_service import RFID_WRITE_KINDS
    rfid = job.get("kind") in RFID_WRITE_KINDS
    if job.get("status") != "queued":
        return {"allowed": False, "permission": "approve" if rfid else "scan", "reason": "Hanya job yang masih antre."}
    if not rfid:
        return {"allowed": True, "permission": "scan", "reason": ""}
    pr = pr or await kesiapan_job(job)
    if pr["online"]:
        return {"allowed": False, "permission": "approve", "reason": (
            ("Printer tujuan label ini aktif" if job.get("target_device_id") else "Printer RFID gudang ini aktif") + " — biarkan printer mencetak (chip ditulis & dibaca balik). Untuk menghentikan "
            "label, pakai 'Batalkan label menunggu'.")}
    return {"allowed": True, "permission": "approve", "reason": ""}


async def job_context(job: Dict[str, Any]) -> Dict[str, Any]:
    """Tambahan rincian job untuk panel progres: printer gudang + peringatan, posisi antrean, izin Tandai Tercetak,
    progres pindai C5 (sesi verifikasi terbuka), label sedang dicetak."""
    kind = job.get("kind") or "rfid_tag"
    out: Dict[str, Any] = {}
    open_phase = job.get("status") in ("queued", "printing")
    pr = await kesiapan_job(job)
    out["printer"] = {k: pr[k] for k in ("state", "warning", "online", "ready", "capability")}
    out["printer"]["printers"] = [{k: p.get(k) for k in ("id", "name", "code", "online", "printer_state", "printer_ready",
                                                         "last_heartbeat", "printer_detail")} for p in pr["printers"]]
    if open_phase and pr["warning"]:
        out["printer_warning"] = pr["warning"]
    if job.get("status") == "queued" and not job.get("lease_live"):
        out.update(await queue_ahead(job.get("warehouse_id"), kind, job.get("created_at"), job.get("id"),
                                     job.get("target_device_id")))
    # G1-B — label menunggu boleh dipindah ke printer lain selama belum ada yang sedang dicetak
    items = job.get("items") or []
    out["bisa_pindah"] = (open_phase and any(i.get("status") == "pending" for i in items)
                          and not any(i.get("status") == "started" for i in items))
    out["manual_mark"] = await manual_mark(job, pr)
    sess = await db.rfid_verify_sessions.find_one({"print_job_id": job.get("id"), "status": "open"},
                                                  {"_id": 0, "id": 1, "expected": 1, "proof_epcs": 1})
    if sess:
        main = {e["epc"] for e in sess.get("expected") or [] if not e.get("check")}
        out["verify_open"] = {"session_id": sess["id"], "expected": len(main),
                              "read": len(main & set(sess.get("proof_epcs") or []))}
    now_item = next((i for i in job.get("items") or [] if i.get("status") == "started"), None)
    if now_item:
        out["now_printing"] = {k: now_item.get(k) for k in ("item_id", "seq", "roll_no")}
    return out


# ─── Simulasi tanpa efek (dialog konfirmasi) ─────────────────────────────────
def _blocked_only(out: Dict[str, Any], reason: str) -> Dict[str, Any]:
    """M-2 — diblokir karena CAKUPAN (roll tak ditemukan / di luar PT / di luar lokasi tugas): jawaban tanpa isi roll
    (nomor, produk, EPC), printer, atau pratinjau label."""
    return {**{k: out[k] for k in ("kind", "source", "source_label", "requested")}, "blocked": reason,
            "can_create": False, "rows": [], "print_roll_ids": [], "print_count": 0, "new_epc": 0, "write_epc": 0,
            "skipped": [], "skip_groups": [], "total": out.get("total", 0), "truncated": False}


async def preview(roll_ids: List[str], source: str, scope_ids: List[str],
                  allowed_warehouses: Optional[List[str]] = None, boleh_ganti_tag: Optional[bool] = None,
                  printer_id: Optional[str] = None) -> Dict[str, Any]:
    """`allowed_warehouses` = gudang lokasi tugas pengguna (None = tanpa pagar lokasi). Dokumen (`source` tanpa
    `roll_ids`): kandidat disaring di kueri sebelum batas (`document_candidates`) → `total`/`truncated`/`doc_rolls`.
    `boleh_ganti_tag` = pelaku berizin ganti tag (`wms.approve`) untuk roll yang kode produknya diganti (KODE Task 8)."""
    from services import rfid_print_service as rps
    doc: Dict[str, Any] = {}
    if roll_ids:
        rolls, missing = await rolls_in_order(roll_ids)
    else:
        doc = await document_candidates(source, scope_ids)
        rolls, missing = doc["rolls"], []
    out: Dict[str, Any] = {"kind": "rfid_tag", "source": (source or "")[:160], "source_label": await source_label(source),
                           "requested": len(rolls) + len(missing), "missing": missing, "blocked": None,
                           "total": doc.get("total", len(rolls) + len(missing)), "truncated": bool(doc.get("truncated")),
                           "doc_rolls": doc.get("doc_rolls"), "in_queue": doc.get("in_queue", 0),
                           "labelled": doc.get("labelled", 0), "scan_capped": bool(doc.get("scan_capped")),
                           "scan_cap": doc.get("scan_cap")}
    outside = [r for r in rolls if r.get("owner_entity_id") not in scope_ids]
    if missing:
        return _blocked_only(out, f"{len(missing)} roll tidak ditemukan — muat ulang dokumen.")
    if outside:
        return _blocked_only(out, "Sebagian roll di luar entitas Anda — tidak bisa dicetak dari sini.")
    if allowed_warehouses is not None and any(r.get("warehouse_id") not in allowed_warehouses for r in rolls):
        return _blocked_only(out, "Gudang roll ini di luar lokasi tugas Anda.")
    if len({r.get("owner_entity_id") for r in rolls}) > 1:
        out["blocked"] = "Roll milik lebih dari satu badan usaha — satu job = satu badan usaha. Pilih per PT."
    elif len({r.get("warehouse_id") for r in rolls}) > 1:
        out["blocked"] = "Roll berada di lebih dari satu gudang — satu job = satu gudang. Pilih per gudang."
    elif not rolls:
        out["blocked"] = ("Dokumen ini belum punya roll." if not doc.get("doc_rolls") else
                          f"Tidak ada label RFID yang perlu dicetak — {doc.get('labelled', 0)} roll sudah berlabel RFID / "
                          f"chip terbukti, {doc.get('in_queue', 0)} roll masih di antrean cetak.")
    rows = await classify(rolls) if rolls else []
    # KODE Task 8 (R-T8a) — label berkode lama di tag hidup: GANTI TAG saat job dibuat (`create_print_job` →
    # `replace_tags`, satu job "Ganti tag"), bukan dilewati dan bukan label teks.
    kode_ids = await cetak_ulang_kode(rolls, rows, boleh_ganti_tag) if rows else set()
    for row in rows:
        if row["roll_id"] in kode_ids:
            row.update(action="retag", code="kode_berubah", reason=ACTION_LABEL["retag"])
    meta = {r["id"]: r for r in rolls}
    prods, _pts = await rps.label_context(rolls) if rolls else ({}, {})
    for row in rows:
        r = meta[row["roll_id"]]
        p = prods.get(r.get("product_id")) or {}
        row.update(product_name=p.get("name", ""), sku=r.get("sku") or p.get("sku", ""),
                   qty=float(r.get("length_remaining") or 0), unit=r.get("unit", ""), lot=rps.roll_lot_text(r),
                   epc_tail=(row.get("epc") or "")[-8:])
    printable = [r for r in rows if r["action"] != "skip"]
    wh_id = rolls[0].get("warehouse_id") if rolls else None
    wh = await db.warehouses.find_one({"id": wh_id}, {"_id": 0, "id": 1, "name": 1, "code": 1}) if wh_id else None
    pr = await printer_readiness(wh_id, "rfid_tag", printer_id)
    out.update(rows=rows, print_roll_ids=[r["roll_id"] for r in printable], print_count=len(printable),
               new_epc=sum(1 for r in printable if r["action"] == "new_epc"),
               write_epc=sum(1 for r in printable if r["action"] == "write_epc"),
               retag=sum(1 for r in printable if r["action"] == "retag"),
               skipped=[{k: r[k] for k in ("roll_id", "roll_no", "code", "reason")} for r in rows if r["action"] == "skip"],
               skip_groups=skip_groups(rows), warehouse=wh, printer=pr,
               queue=await queue_ahead(wh_id, "rfid_tag", device_id=printer_id),
               note=("EPC baru dibuat sistem saat job dibuat lalu DITULIS ke chip oleh printer; chip dibaca balik (^HV). "
                     "Label yang hasilnya tidak pasti masuk 'Perlu tindak lanjut' — tidak ada cetak ulang otomatis."
                     + (" Roll yang kode produknya diganti mendapat GANTI TAG dalam satu job \"Ganti tag\" terpisah: EPC "
                        "baru ditulis ke chip; tag lama tetap berlaku sampai label barunya terkonfirmasi tercetak."
                        if kode_ids else "")))
    if not out["blocked"] and not printable and rows:
        out["blocked"] = nothing_to_print(rows) + (f" · {doc['in_queue']} roll lain dokumen ini masih di antrean cetak."
                                                   if doc.get("in_queue") else "")
    out["can_create"] = not out["blocked"] and bool(printable)
    if printable:
        # label #1 ganti tag = EPC BARU (dibuat saat job dibuat), bukan EPC tag lama
        epc = "" if printable[0]["action"] == "retag" else printable[0].get("epc") or ""
        out["label_preview"] = await _label_preview(meta[printable[0]["roll_id"]], epc, pr, prods, _pts)
    return out


async def _label_preview(first: Dict[str, Any], epc: str, pr: Dict[str, Any], prods: Dict[str, Dict[str, Any]],
                         pts: Dict[str, str]) -> Dict[str, Any]:
    """Pratinjau label #1 (tag RFID 70 × 22) dengan profil printer yang paling mungkin mengambil job."""
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    from services import rfid_printer_protocol as prn
    dev = await db.rfid_devices.find_one({"id": pr.get("best_printer_id")}, {"_id": 0, "api_key": 0, "api_key_hash": 0}) \
        if pr.get("best_printer_id") else None
    profile = prn.device_profile(dev) if dev else tpl.normalize_profile(None)
    p = prods.get(first.get("product_id"))
    snap = rps._snapshot(first, (p or {}).get("name", ""), first.get("sku") or (p or {}).get("sku", ""),
                         epc, p, pts.get(first.get("owner_entity_id"), ""))
    return {"roll_no": first.get("roll_no"), "layout": tpl.layout(snap, profile, rfid=True),
            "profile_key": tpl.profile_key(profile), "dpi": profile["dpi"],
            "printer_name": (dev or {}).get("name") or (dev or {}).get("code"), "epc_pending": not epc}


async def preview_retag(roll_ids: List[str], scope_ids: List[str],
                        allowed_warehouses: Optional[List[str]] = None,
                        printer_id: Optional[str] = None) -> Dict[str, Any]:
    """KODE Task 8 — simulasi TANPA efek dialog konfirmasi "Ganti tag (EPC baru)" (gaya Paket A): pemeriksaan per roll
    SAMA dengan aksinya (`rfid_print_service.retag_checks`), jumlah label, gudang & printer tujuan + statusnya, antrean
    di depan, pratinjau label pertama (EPC baru), catatan "EPC baru ditulis ke chip, label lama dicabut". Bentuk jawaban =
    `preview` (+ `mode: "retag"`, `retag` = roll bertag hidup yang tag-nya akan diganti). G1-B — printer mati tidak lagi
    memblokir: tag lama tetap berlaku sampai label barunya terkonfirmasi tercetak."""
    from services import rfid_print_service as rps
    from services import rfid_service
    order = [x for x in dict.fromkeys(roll_ids or []) if x]
    out: Dict[str, Any] = {"kind": "rfid_tag", "mode": "retag", "source": "retag", "source_label": SOURCE_FIXED["retag"],
                           "requested": len(order), "missing": [], "blocked": None, "total": len(order),
                           "truncated": False}
    if len(order) > rps.RETAG_MAX_ROLLS:
        return _blocked_only(out, f"Maksimal {rps.RETAG_MAX_ROLLS} roll per ganti tag massal — bagi menjadi beberapa "
                                  "permintaan.")
    rolls, missing = await rolls_in_order(order)
    out["missing"] = missing
    if missing:
        return _blocked_only(out, f"{len(missing)} roll tidak ditemukan — muat ulang daftar.")
    if any(r.get("owner_entity_id") not in scope_ids for r in rolls):
        return _blocked_only(out, "Sebagian roll di luar entitas Anda — tidak bisa diganti tagnya dari sini.")
    if allowed_warehouses is not None and any(r.get("warehouse_id") not in allowed_warehouses for r in rolls):
        return _blocked_only(out, "Gudang roll ini di luar lokasi tugas Anda.")
    if len({r.get("owner_entity_id") for r in rolls}) > 1:
        out["blocked"] = "Roll milik lebih dari satu badan usaha — satu job = satu badan usaha. Pilih per PT."
    elif len({r.get("warehouse_id") for r in rolls}) > 1:
        out["blocked"] = "Roll berada di lebih dari satu gudang — satu job = satu gudang. Pilih per gudang."
    ok, rejected = await rps.retag_checks(rolls, scope_ids, allowed_warehouses)
    tolak = {d["roll_id"]: d for d in rejected}
    tag_ids = [r["rfid_tag_id"] for r in ok if r.get("rfid_tag_id")]
    tags = {t["id"]: t async for t in db.rfid_tags.find(
        {"id": {"$in": tag_ids}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}},
        {"_id": 0, "id": 1, "epc": 1})} if tag_ids else {}
    prods, pts = await rps.label_context(rolls) if rolls else ({}, {})
    rows = []
    for r in rolls:
        p = prods.get(r.get("product_id")) or {}
        row = {"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "product_name": p.get("name", ""),
               "sku": r.get("sku") or p.get("sku", ""), "qty": float(r.get("length_remaining") or 0),
               "unit": r.get("unit", ""), "lot": rps.roll_lot_text(r)}
        tag = tags.get(r.get("rfid_tag_id") or "")
        if r["id"] in tolak:
            row.update(action="skip", code=tolak[r["id"]]["code"], reason=tolak[r["id"]]["reason"], epc_tail="")
        elif tag:
            row.update(action="retag", code="ganti_tag", epc_tail=(tag.get("epc") or "")[-8:],
                       reason="EPC baru ditulis ke chip — tag lama berlaku sampai label barunya tercetak")
        else:
            row.update(action="new_epc", code="tanpa_tag", epc_tail="", reason=ACTION_LABEL["new_epc"])
        rows.append(row)
    printable = [r for r in rows if r["action"] != "skip"]
    wh_id = rolls[0].get("warehouse_id") if rolls else None
    wh = await db.warehouses.find_one({"id": wh_id}, {"_id": 0, "id": 1, "name": 1, "code": 1}) if wh_id else None
    pr = await printer_readiness(wh_id, "rfid_tag", printer_id)
    out.update(rows=rows, print_roll_ids=[r["roll_id"] for r in printable], print_count=len(printable),
               retag=sum(1 for r in printable if r["action"] == "retag"),
               new_epc=sum(1 for r in printable if r["action"] == "new_epc"), write_epc=0,
               skipped=[{k: r[k] for k in ("roll_id", "roll_no", "code", "reason")} for r in rows if r["action"] == "skip"],
               skip_groups=skip_groups(rows), warehouse=wh, printer=pr,
               queue=await queue_ahead(wh_id, "rfid_tag", device_id=printer_id), note=RETAG_NOTE)
    if not out["blocked"] and not printable and rows:
        out["blocked"] = "Tidak ada roll yang bisa diganti tagnya — " + "; ".join(
            f"{r['roll_no'] or 'roll'}: {r['reason']}" for r in rows[:3]) + (
            f" (+{len(rows) - 3} roll lain)" if len(rows) > 3 else "")
    out["can_create"] = not out["blocked"] and bool(printable)
    if printable:
        out["label_preview"] = await _label_preview(next(r for r in rolls if r["id"] == printable[0]["roll_id"]), "",
                                                    pr, prods, pts)
    return out


#: batas teknis pindai roll untuk daftar ganti tag (tautan basi disaring sesudah kueri) — bukan aturan bisnis
RETAG_SCAN_MAX = 5000


async def retag_candidates(scope_ids: List[str], warehouse_filter: Any = None, q: str = "",
                           limit: int = 500) -> Dict[str, Any]:
    """KODE Task 8 (pengendali 22 Des) — daftar "Ganti tag (EPC baru)": roll stok fisik yang PUNYA tag RFID hidup (active /
    pending_print) di cakupan PT (`scope_ids`) & gudang (`warehouse_filter` = `location_scope.warehouse_filter`, lokasi tugas
    petugas berpagar). `q` = cari nomor roll / lot / produk (nama, SKU, nama induk/artikel, kode lama). Urut nomor roll,
    batas `limit` (≤ `RETAG_MAX_ROLLS`) → `truncated`. Roll yang tidak bisa diganti sekarang (antrean/tinjauan cetak,
    perpindahan) tetap tampil dengan `blocked` (alasan) — `replace_tags` tetap pemeriksa akhir. Hanya membaca."""
    from services import rfid_print_service as rps
    from services import rfid_service
    lim = max(1, min(int(limit or rps.RETAG_MAX_ROLLS), rps.RETAG_MAX_ROLLS))
    query: Dict[str, Any] = {"owner_entity_id": {"$in": scope_ids}, "rfid_tag_id": {"$nin": [None, ""]},
                             "status": {"$in": list(rfid_service.PHYSICAL_STATUSES)}, "length_remaining": {"$gt": 0}}
    if warehouse_filter:
        query["warehouse_id"] = warehouse_filter
    term = (q or "").strip()[:80]
    if term:
        rx = {"$regex": re.escape(term), "$options": "i"}
        from services.cari_dokumen import id_barang
        from services.field_visibility import pelaku_boleh_lihat
        lama = [{"kode_lama": rx}] if await pelaku_boleh_lihat("grade") and await pelaku_boleh_lihat("origin") else []   # sepotong kode lama
        pids = {*await id_barang(term), *await db.products.distinct("id", {"$or": [{"template_name": rx}, *lama]})}
        lot = [{f: rx} for f in ("lot", "dye_lot", "supplier_lot")] if await pelaku_boleh_lihat("lot") else []
        query["$or"] = [{"product_id": {"$in": sorted(pids)}}, {"roll_no": rx}, *lot]
    # Tinjauan Task 8 — tautan basi (tag tidak hidup) bukan "punya tag": disaring per halaman SEBELUM batas, jadi
    # `truncated` berarti memang ada roll bertag hidup lain di luar daftar (pindai dibatasi `RETAG_SCAN_MAX`).
    rolls: List[Dict[str, Any]] = []
    tags: Dict[str, Dict[str, Any]] = {}
    skip, scan_more = 0, False
    while len(rolls) <= lim:
        page = await db.inventory_rolls.find(query, {"_id": 0}).sort([("roll_no", 1), ("id", 1)]) \
            .skip(skip).limit(lim + 1).to_list(lim + 1)
        skip += len(page)
        if page:
            live = {t["id"]: t async for t in db.rfid_tags.find(
                {"id": {"$in": [r["rfid_tag_id"] for r in page]}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)}},
                {"_id": 0, "id": 1, "epc": 1, "status": 1})}
            tags.update(live)
            rolls += [r for r in page if r.get("rfid_tag_id") in live]
        if len(page) < lim + 1:
            break
        if skip >= RETAG_SCAN_MAX:
            scan_more = True
            break
    truncated = len(rolls) > lim or scan_more
    rolls = rolls[:lim]
    busy = await _busy_rolls([r["id"] for r in rolls]) if rolls else {}
    teks = await open_text_reprints([r["id"] for r in rolls]) if rolls else {}
    prods, _pts = await rps.label_context(rolls) if rolls else ({}, {})
    whs = {w["id"]: w async for w in db.warehouses.find(
        {"id": {"$in": sorted({r.get("warehouse_id") for r in rolls if r.get("warehouse_id")})}},
        {"_id": 0, "id": 1, "name": 1, "code": 1})} if rolls else {}
    out = []
    for r in rolls:
        p, t, mv = prods.get(r.get("product_id")) or {}, tags[r["rfid_tag_id"]], r.get("active_movement") or {}
        blocked = None
        if r["id"] in busy:
            blocked = {"code": "di_antrean", "reason": f"Masih di antrean / tinjauan cetak {busy[r['id']]}"}
        elif r["id"] in teks:
            blocked = {"code": "di_antrean", "reason": f"Label teks masih di antrean cetak ulang {teks[r['id']]}"}
        elif mv.get("id"):
            blocked = {"code": "bergerak", "reason": f"Sedang dalam perpindahan {mv.get('number') or mv['id']}"}
        wh = whs.get(r.get("warehouse_id")) or {}
        out.append({"id": r["id"], "roll_no": r.get("roll_no", ""), "product_id": r.get("product_id"),
                    "product_name": p.get("name", ""), "sku": p.get("sku", ""),
                    "template_id": p.get("template_id"),
                    "template_name": (p.get("_template") or {}).get("name") or p.get("template_name") or "",
                    "lot": rps.roll_lot_text(r), "length_remaining": r.get("length_remaining"), "unit": r.get("unit", ""),
                    "status": r.get("status"), "warehouse_id": r.get("warehouse_id"), "warehouse_name": wh.get("name", ""),
                    "epc_tail": (t.get("epc") or "")[-8:], "tag_status": t.get("status"),
                    "kode_berubah": perlu_cetak_ulang_kode(r), "blocked": blocked})
    return {"count": len(out), "rolls": out, "truncated": truncated, "limit": lim}


LABEL_PENDING_MIGRATION = "rfid_ab_label_pending_2026_12_20"


async def migrate_label_pending() -> Dict[str, Any]:
    """Review I-3 — sekali jalan (ditandai `migrations`): tag lama tanpa field `label_pending` diberi penanda yang sama
    dengan `encode_tag` sekarang — True untuk tag hidup tanpa bukti chip/label, bukan EPC ketikan/simulasi; selain itu
    False. Hanya MENAMBAH field (indeks parsial daftar "tag belum dicetak"); `classify` tetap pemutus akhir."""
    from services import rfid_service
    from services.rfid_print_service import RFID_WRITE_KINDS
    if await db.migrations.find_one({"id": LABEL_PENDING_MIGRATION}, {"_id": 1}):
        return {"skipped": True}
    cand = await db.rfid_tags.find(
        {"label_pending": {"$exists": False}, "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)},
         "activated_at": {"$in": [None, ""]}, "activated_by_job": {"$exists": False},
         "written_via": {"$exists": False}, "written_by_device_id": {"$exists": False},
         "last_seen_at": {"$in": [None, ""]}, "label_printed_at": {"$exists": False}, "simulated": {"$ne": True},
         "epc_source": {"$ne": "manual"}}, {"_id": 0, "id": 1, "status": 1, "epc_source": 1}).to_list(None)
    # Review N2-4 — tag yang PASTI ditolak `classify` tidak diberi True (jendela daftar tidak penuh permanen oleh tag
    # tercetak sebelum penanda `label_printed_at` ada): item `confirmed` / job lama tercetak, baris pendaftaran bukan
    # `pending_write` (EPC dari chip berkas), tag lama ber-audit `rfid_tag_encoded` (asal tidak jelas). Hanya-baca.
    printed = ["printed", "partial", "verified", "verified_with_issues", "needs_review"]
    on_n = 0
    for k in range(0, len(cand), 1000):
        chunk = cand[k:k + 1000]
        ids = [t["id"] for t in chunk]
        bad = set()
        async for j in db.rfid_print_jobs.find(
                {"kind": {"$in": list(RFID_WRITE_KINDS)},
                 "$or": [{"items": {"$elemMatch": {"tag_id": {"$in": ids}, "status": "confirmed"}}},
                         {"status": {"$in": printed}, "items": {"$elemMatch": {"tag_id": {"$in": ids},
                                                                               "status": {"$exists": False}}}}]},
                {"_id": 0, "status": 1, "items.tag_id": 1, "items.status": 1}):
            bad |= {it.get("tag_id") for it in j.get("items") or []
                    if it.get("status") == "confirmed" or (it.get("status") is None and j.get("status") in printed)}
        bad |= {(ln.get("result") or {}).get("tag_id") async for ln in db.initial_registration_lines.find(
            {"result.tag_id": {"$in": ids, "$type": "string"}, "tag_state": {"$ne": "pending_write"}},
            {"_id": 0, "result.tag_id": 1})}
        legacy = [t["id"] for t in chunk if t.get("status") == "active" and not t.get("epc_source")]
        if legacy:
            bad |= {a["entity_id"] async for a in db.audit_logs.find(
                {"action": "rfid_tag_encoded", "entity_id": {"$in": legacy}}, {"_id": 0, "entity_id": 1})}
        good = [i for i in ids if i not in bad]
        if good:
            on_n += (await db.rfid_tags.update_many({"id": {"$in": good}, "label_pending": {"$exists": False}},
                                                    {"$set": {"label_pending": True}})).modified_count
    off = await db.rfid_tags.update_many({"label_pending": {"$exists": False}}, {"$set": {"label_pending": False}})
    from core_utils import now_iso
    await db.migrations.insert_one({"id": LABEL_PENDING_MIGRATION, "applied_at": now_iso(),
                                    "on": on_n, "off": off.modified_count})
    return {"on": on_n, "off": off.modified_count}


async def tagged_candidates(scope_ids: List[str], warehouse_id: Optional[str], limit: int = 500, *, cari: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Tag RFID › Cetak & Verifikasi — roll ber-tag yang LABEL RFID-nya belum pernah dicetak (tag `pending_print`, atau
    tag aktif ber-EPC sistem tanpa bukti chip). Daftar `untagged-rolls` (roll tanpa tag) tidak berubah. KODE (Task 4) —
    ditambah roll ber-tag aktif yang labelnya masih mencetak kode produk lama (`print_state: "kode_berubah"`).
    Review I-3 — kueri BERINDEKS: penanda positif `label_pending: true` (dipasang `encode_tag`, dipadamkan saat label
    terkonfirmasi / chip terbukti) + indeks parsial `ix_rfidab_label_pending`; penanda bukti lain tetap disaring di kueri
    yang sama (sisa kecil). Pindai dibatasi `scan × 2` → `truncated`. Pesanan yatim/basi tidak menyembunyikan roll (N-2).
    Review N2-2 — kueri utama HANYA tag tanpa pesanan (`print_job_id` kosong): tag yang dipegang job hidup tidak memakan
    jendela pindai. Pesanan yatim/basi lewat kueri kedua kecil (`ix_rfidab_print_job`, tertua dulu), disaring
    `held_tags`; sisanya dilepas sapuan `release_stale_reservations`. `cari` = isi kotak cari (nomor roll, lot, atau barang), disaring sebelum batas."""
    from services import rfid_service
    q: Dict[str, Any] = {"label_pending": True, "owner_entity_id": {"$in": scope_ids},
                         "status": {"$in": list(rfid_service.LIVE_TAG_STATUSES)},
                         "activated_at": {"$in": [None, ""]}, "activated_by_job": {"$exists": False},
                         "written_via": {"$exists": False}, "written_by_device_id": {"$exists": False},
                         "last_seen_at": {"$in": [None, ""]}, "label_printed_at": {"$exists": False},
                         "simulated": {"$ne": True}, "epc_source": {"$ne": "manual"}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    if cari:
        q["$and"] = [cari]      # nomor roll, lot, dan barang ikut tersimpan di tagnya
    scan = max(1, min(int(limit or 500), 1000))
    proj = {"_id": 0, "id": 1, "roll_id": 1, "print_job_id": 1, "print_reserved_at": 1}
    tags = await db.rfid_tags.find({**q, "print_job_id": {"$in": [None, ""]}}, proj) \
        .sort("encoded_at", 1).to_list(scan * 2)
    stale = await db.rfid_tags.find({**q, "print_job_id": {"$type": "string", "$gt": ""}}, proj) \
        .sort("print_reserved_at", 1).to_list(min(scan, 200))
    held = await held_tags({t["id"]: t for t in stale})
    tags_all = tags + [t for t in stale if t["id"] not in held]
    by_roll = {t["roll_id"]: t["id"] for t in tags_all if t.get("roll_id")}
    rq: Dict[str, Any] = {"id": {"$in": list(by_roll)}, "status": {"$in": rfid_service.PHYSICAL_STATUSES},
                          "length_remaining": {"$gt": 0}}
    if warehouse_id:
        rq["warehouse_id"] = warehouse_id
    rolls = [r async for r in db.inventory_rolls.find(rq, {"_id": 0}) if by_roll.get(r["id"]) == r.get("rfid_tag_id")]
    rolls.sort(key=lambda r: r.get("roll_no") or "")
    rows = await classify(rolls) if rolls else []
    keep = {r["roll_id"]: r for r in rows if r["action"] == "write_epc"}
    pm = await rfid_service._product_map([r.get("product_id") for r in rolls if r["id"] in keep])
    out = []
    for r in rolls:
        if r["id"] not in keep or len(out) >= scan:
            continue
        p = pm.get(r.get("product_id"), {})
        out.append({"id": r["id"], "roll_no": r.get("roll_no"), "product_id": r.get("product_id"),
                    "warehouse_id": r.get("warehouse_id"), "lot": r.get("lot"), "length_remaining": r.get("length_remaining"),
                    "unit": r.get("unit"), "status": r.get("status"), "sku": p.get("sku", ""),
                    "product_name": p.get("name", ""), "print_state": "tag_belum_chip", "epc": keep[r["id"]].get("epc")})
    more = len(tags) >= scan * 2 or len(keep) > len(out)
    # KODE (Task 4) — + roll yang labelnya masih mencetak kode produk lama (KODE Task 8: ganti tag, EPC baru).
    kode, kode_more = await _kandidat_kode_berubah(scope_ids, warehouse_id, scan, {x["id"] for x in out}, cari=cari)
    ruang = max(0, scan - len(out))
    more = more or kode_more or len(kode) > ruang
    out += kode[:ruang]
    return {"count": len(out), "rolls": out, "truncated": bool(more), "limit": scan}


#: batas teknis pindai roll bertanda "kode berubah" per daftar (penyaringan sesudah kueri) — bukan aturan bisnis
KODE_SCAN_MAX = 5000


async def open_qr_jobs(roll_ids: List[str]) -> Dict[str, str]:
    """roll_id → nomor job label QR (`qr_label`) yang masih terbuka untuk roll itu (label QR kode baru sudah antre)."""
    out: Dict[str, str] = {}
    if not roll_ids:
        return out
    want = set(roll_ids)
    async for j in db.rfid_print_jobs.find(
            {"kind": "qr_label", "items": {"$elemMatch": {"roll_id": {"$in": list(want)},
                                                          "status": {"$in": [*OPEN_ITEM, "failed", None]}}}},
            {"_id": 0, "id": 1, "job_number": 1, "status": 1, "items.roll_id": 1, "items.status": 1,
             "items.resolution": 1, "items.conflict": 1}):
        for it in j.get("items") or []:
            if it.get("roll_id") in want and open_item(it, j.get("status")):
                out.setdefault(it["roll_id"], j.get("job_number") or j["id"])
    return out


async def _kode_berubah_layak(rolls: List[Dict[str, Any]]) -> Tuple[set, Dict[str, Optional[str]]]:
    """Roll bertanda kode berubah yang bisa dicetak ulang SEKARANG → (id layak, {roll_id: EPC tag}). Ber-tag RFID hidup:
    ganti tag (`cetak_ulang_kode`). Tanpa tag RFID (label QR saja — persiapan `--terapkan` i): label QR kode baru, kecuali
    label QR-nya sudah antre."""
    bertag = [r for r in rolls if r.get("rfid_tag_id")]
    qr = [r for r in rolls if not r.get("rfid_tag_id")]
    ids: set = set()
    epc: Dict[str, Optional[str]] = {}
    if bertag:
        decisions = await classify(bertag)
        ids |= await cetak_ulang_kode(bertag, decisions)
        epc.update({d["roll_id"]: d.get("epc") for d in decisions})
    if qr:
        antre = await open_qr_jobs([r["id"] for r in qr])
        ids |= {r["id"] for r in qr if r["id"] not in antre}
    return ids, epc


async def _kandidat_kode_berubah(scope_ids: List[str], warehouse_id: Optional[str], scan: int,
                                 sudah: set, *, cari: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], bool]:
    """KODE (Task 4) — roll yang labelnya masih mencetak kode produk LAMA (produk diganti kodenya di tempat / pindah varian
    grade, `inventory_rolls.label_cetak_ulang`) → baris "Cetak & Verifikasi" `print_state: "kode_berubah"`. KODE Task 8
    (R-T8a): roll ber-tag HIDUP dicetak ulang dengan GANTI TAG (`label_jenis: "rfid"`). KODE perbaikan (persiapan
    `--terapkan` i) — roll berlabel QR saja (tanpa tag RFID; tanda hanya dipasang untuk roll yang labelnya pernah dicetak)
    ikut tampil `label_jenis: "qr"` → label QR kode baru (`kind qr_label`, tanpa chip). (ii) disaring SEBELUM batas: kueri
    berhalaman (urut nomor roll) sampai `scan` roll layak terkumpul atau pindai mencapai `KODE_SCAN_MAX` → `more`."""
    from services import rfid_service
    q: Dict[str, Any] = {"label_cetak_ulang.kode_baru": {"$type": "string"}, "owner_entity_id": {"$in": scope_ids},
                         "status": {"$in": rfid_service.PHYSICAL_STATUSES}, "length_remaining": {"$gt": 0}}
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    if sudah:
        q["id"] = {"$nin": sorted(sudah)}
    if cari:
        q["$and"] = [cari]
    rolls: List[Dict[str, Any]] = []
    epc: Dict[str, Optional[str]] = {}
    skip, more = 0, False
    while len(rolls) <= scan:
        page = await db.inventory_rolls.find(q, {"_id": 0}).sort([("roll_no", 1), ("id", 1)]) \
            .skip(skip).limit(scan + 1).to_list(scan + 1)
        skip += len(page)
        if page:
            ids, e = await _kode_berubah_layak(page)
            epc.update(e)
            rolls += [r for r in page if r["id"] in ids]
        if len(page) < scan + 1:
            break
        if skip >= KODE_SCAN_MAX:
            more = True
            break
    more = more or len(rolls) > scan
    rolls = rolls[:scan]
    if not rolls:
        return [], more
    pm = await rfid_service._product_map([r.get("product_id") for r in rolls])
    out = []
    for r in rolls:
        p, flag = pm.get(r.get("product_id"), {}), r.get("label_cetak_ulang") or {}
        out.append({"id": r["id"], "roll_no": r.get("roll_no"), "product_id": r.get("product_id"),
                    "warehouse_id": r.get("warehouse_id"), "lot": r.get("lot"), "length_remaining": r.get("length_remaining"),
                    "unit": r.get("unit"), "status": r.get("status"), "sku": p.get("sku", ""),
                    "product_name": p.get("name", ""), "print_state": "kode_berubah",
                    "label_jenis": "rfid" if r.get("rfid_tag_id") else "qr",
                    "kode_lama": flag.get("kode_lama", ""), "epc": epc.get(r["id"])})
    return out, more
