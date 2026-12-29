"""notification_doc_ref — DOKUMEN yang dituju sebuah notifikasi (bukan hanya layarnya).

Fase 4 · R6 (sisa audit UI tahap 2, G5-09). Notifikasi nota kredit batal item OD (`od_cancel_credit_note`) dan
notifikasi desain (`design_lifecycle`, `design_claim_*`, `design_ai_comment`) hanya membawa `link` berupa LAYAR
("orders", "rnd-designs", bahkan "design-gallery" yang bukan id layar mana pun). Mengekliknya membuka daftar,
lalu orang harus mencari sendiri dokumennya.

Modul ini menurunkan `doc = {ref_type, ref_id, number, label}` dari isi notifikasi saat DIBACA, sehingga
notifikasi LAMA di DB ikut bertaut tanpa migrasi:
  * nota kredit batal item → **SO yang dikoreksi** (`ref_type="sales_order"`): nota ini ditinjau/diterbitkan di
    jejak amandemen detail SO itu (`OdCancelNoteActions`), sama dengan antrean Finance `nota_batal_item`;
  * desain → `ref_type="design"` + id desain galeri (layar Desain & Pattern membuka rinciannya lewat `openRnd`);
  * Kas & Bank 2 (Tugas 4) — kas keluar manual diajukan/diputus → **pengajuannya** (`ref_type="cash_out_request"`,
    `ref` = `<id>` / `<id>:<hasil>`): layar Transaksi Kas membuka pratinjau pengajuan itu;
  * Kas & Bank 3 (Tugas 4b) — selisih opname kas menunggu / diputus → **opnamenya** (`ref_type="cash_count"`, `ref` =
    `<id>` / `<id>:<hasil>`): layar Kas & Bank › Opname Kas membuka pratinjau opname itu.
  * Kas & Bank 4 (Tugas 2) — tenggat LPJ uang muka (H-1 / lewat) → **PD-nya** (`ref_type="cash_advance"`, `ref` =
    `<id>:<h-1|lewat>`).
Bentuk `doc` sama dengan hasil `/documents/resolve`, jadi layar memakai peta tujuan yang sudah ada
(`docLinkTarget` di `workDeskApi.js`). Lookup berkelompok (≤ 5 query per halaman: nota kredit, desain, pengajuan kas,
opname, PD). Tidak pernah melempar.

G2-B — RUJUKAN (`doc_type`, `doc_id`) pada SETIAP notifikasi: dokumen yang dibicarakan, disimpan saat notifikasi dibuat
(`rujukan`) dan diturunkan saat dibaca untuk notifikasi lama. Berbeda dari `doc` di atas, yang menunjuk layar tujuan klik:
notifikasi nota kredit berujuk ke nota kreditnya, sementara kliknya membuka pesanannya.
"""
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

import doc_status_registry as kamus
from db import db

log = logging.getLogger("notif_doc_ref")

#: `link` lama yang tidak menunjuk layar mana pun → layar yang benar.
LEGACY_LINK = {"design-gallery": "rnd-designs"}
DESIGN_TYPES = ("design_lifecycle", "design_claim_pending", "design_claim_decided", "design_ai_comment")
#: Kas & Bank 2 — `notification_service.KAS_KELUAR_DIAJUKAN_TYPE` / `KAS_KELUAR_DIPUTUS_TYPE`.
KAS_KELUAR_TYPES = ("kas_keluar_diajukan", "kas_keluar_diputus")
#: Kas & Bank 3 — `notification_service.OPNAME_MENUNGGU_TYPE` / `OPNAME_DIPUTUS_TYPE`.
OPNAME_TYPES = ("opname_kas_menunggu", "opname_kas_diputus")
#: Kas & Bank 4 — `notification_service.LPJ_TENGGAT_TYPE`.
PD_TYPES = ("lpj_uang_muka_tenggat",)


#: Awalan id dokumen (`new_id`) → jenisnya. Jenis yang ada di `doc_refs_service.DOC_TYPES` / `doc_status_registry` memakai
#: nama yang sama; sisanya nama koleksinya dalam bentuk tunggal. `wms` ditentukan arah tugasnya (`rujukan`).
AWALAN_ID: Dict[str, str] = {
    "so": "sales_order", "sord": "special_order", "dsr": "design_request", "smp": "md_sample", "spec": "md_spec",
    "pr": "purchase_requisition", "po": "purchase_order", "rfq": "rfq", "sct": "supplier_contract", "grn": "goods_receipt",
    "mko": "makloon_order", "shp": "shipment", "lgs": "logistics_delivery", "fkt": "tax_invoice", "fpm": "input_tax_invoice",
    "arc": "ar_receipt", "sret": "sales_return", "pret": "purchase_return", "amd": "doc_amendment", "cn": "credit_note",
    "cc": "cycle_count", "ins": "inspection", "visit": "visit", "vpl": "visit_plan", "lead": "lead", "trn": "warehouse_transfer",
    "vbill": "vendor_bill", "cbn": "contra_bon", "pyp": "payment_plan", "pnl": "penalty", "pvt": "payment_variance",
    "fcs": "finance_case", "cash": "cash_transaction", "pkk": "cash_out_request", "opk": "cash_count", "ca": "cash_advance",
    "pin": "internal_request", "ict": "interco_transaction", "ics": "interco_settlement", "icr": "interco_return",
    "icl": "interco_loan", "lcv": "landed_cost", "rpr": "repair_order", "bmm": "manual_receipt", "bkl": "manual_issue",
    "wms": "wms_task", "dsgn": "design", "cust": "customer", "prod": "product", "cro": "credit_override",
    "ccr": "customer_claim_request", "pra": "price_approval", "lb": "payment_report", "mkp": "mkt_post",
    "rinc": "rfid_incident", "scr": "so_cancel_request", "tdo": "todo_task", "rtpl": "recurring_template",
}
_POLA_ID = re.compile(r"([a-z]+)_[0-9A-Za-z_]+")
_EKOR_ID = re.compile(r"_[0-9a-f]{12}$")   # bentuk `core_utils.new_id`


def _id_di(teks: str) -> Tuple[str, str]:
    """Id dokumen pertama di dalam `a:b:c`. Potongan pertama sering nama kejadian yang mirip id (`po_arrival_wh:<id>`), jadi
    hanya dipakai bila berbentuk id sungguhan atau memang satu-satunya potongan."""
    potong = teks.split(":")
    calon = [(p, m.group(1)) for p in potong if (m := _POLA_ID.fullmatch(p)) and m.group(1) in AWALAN_ID]
    pasti = [c for c in calon if _EKOR_ID.search(c[0])]
    sisa = [c for c in calon if len(potong) == 1 or c[0] != potong[0]]
    did, awalan = (pasti or sisa or [("", "")])[0]
    return (AWALAN_ID[awalan], did) if did else ("", "")


def _rujukan(notif_type: Any, ref: Any, action_id: Any) -> Tuple[str, str]:
    """(jenis, id) dari `ref` lalu `action_id`; id pertama yang awalannya dikenal. ("", "") = bukan tentang satu dokumen."""
    for teks in (str(ref or "").split("#", 1)[0], str(action_id or "")):
        if str(notif_type or "") == "turn" or teks.startswith("turn:"):
            teks = teks.split(":", 1)[-1] if teks.startswith("turn:") else teks
            koleksi, _, sisa = teks.partition(":")
            jenis = kamus.KOLEKSI.get(koleksi)
            if jenis and sisa:
                return ("wms_task" if len(jenis) > 1 else jenis[0]), sisa.split(":", 1)[0]
        if (hasil := _id_di(teks))[1]:
            return hasil
    return "", ""


async def _jenis_tugas(ids: List[str]) -> Dict[str, str]:
    """Tugas gudang → jenisnya menurut arah barang (terima / ambil)."""
    return {t["id"]: kamus.jenis_dari("wms_tasks", t) or "wms_task" async for t in db.wms_tasks.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "flow_type": 1})} if ids else {}


async def rujukan(notif_type: str, ref: str, action_id: str = "") -> Tuple[str, str]:
    """Rujukan dokumen untuk notifikasi yang sedang dibuat. Tidak pernah melempar."""
    jenis, did = _rujukan(notif_type, ref, action_id)
    if jenis == "wms_task":
        try:
            jenis = (await _jenis_tugas([did])).get(did, jenis)
        except Exception as exc:  # noqa: BLE001 — rujukan pelengkap; notifikasinya tetap dibuat
            log.warning("[notif] arah tugas %s tidak terbaca: %s", did, exc)
    return jenis, did


#: Jenis di luar kamus dokumen → koleksinya.
_KOLEKSI_LAIN = {"wms_task": "wms_tasks", "rfid_incident": "rfid_incidents"}


def dokumen_kabar(n: Dict[str, Any]) -> Tuple[str, str]:
    """(koleksi, id) dokumen yang dibicarakan satu notifikasi, juga notifikasi lama yang belum menyimpan rujukannya. ("", "") =
    bukan tentang satu dokumen."""
    from services.turn_notification_service import urai_ref
    giliran = urai_ref(n.get("ref"))
    if giliran:
        return giliran[0], giliran[1]
    jenis, did = str(n.get("doc_type") or ""), str(n.get("doc_id") or "")
    if not (jenis and did):
        jenis, did = _rujukan(n.get("type"), n.get("ref"), n.get("action_id"))
    koleksi = _KOLEKSI_LAIN.get(jenis) or (kamus.JENIS.get(jenis) or {}).get("koleksi") or ""
    return (koleksi, did) if koleksi and did else ("", "")


async def _lengkapi_rujukan(rows: List[Dict[str, Any]]) -> None:
    """Notifikasi lama (sebelum G2-B) mendapat `doc_type`/`doc_id` saat dibaca; tidak ditulis ke basis data."""
    tugas = []
    for n in rows:
        if isinstance(n, dict) and not n.get("doc_type"):
            n["doc_type"], n["doc_id"] = _rujukan(n.get("type"), n.get("ref"), n.get("action_id"))
            if n["doc_type"] == "wms_task":
                tugas.append(n)
    if tugas:
        jenis = await _jenis_tugas([n["doc_id"] for n in tugas])
        for n in tugas:
            n["doc_type"] = jenis.get(n["doc_id"], "wms_task")


def _base_ref(n: Dict[str, Any]) -> str:
    """`ref` tanpa akhiran penerima `#<user_id>` (lihat `notification_service.create_addressed`)."""
    return str(n.get("ref") or "").split("#", 1)[0]


def _key_of(n: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """(jenis kunci, nilai) yang dicari untuk satu notifikasi, atau None bila tipenya tidak ditangani."""
    t, ref = str(n.get("type") or ""), _base_ref(n)
    if not ref:
        return None
    if t == "od_cancel_credit_note":
        return ("cn", ref)
    if t == "design_lifecycle":
        return ("design", ref.split(":", 1)[0])
    if t in ("design_claim_pending", "design_claim_decided"):
        return ("claim", ref.split(":", 1)[-1])
    if t == "design_ai_comment":
        return ("file", ref.split(":", 1)[0])
    if t in KAS_KELUAR_TYPES:
        return ("pkk", ref.split(":", 1)[0])
    if t in OPNAME_TYPES:
        return ("opk", ref.split(":", 1)[0])
    if t == "opname_gudang_hasil":   # PP-05 — kabarnya meminta opnamenya dibuka, jadi kliknya harus sampai ke opname itu
        return ("opg", ref.split(":", 1)[0])
    if t in PD_TYPES:
        return ("pd", ref.split(":", 1)[0])
    return None


async def attach_doc_refs(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tambahkan `doc` (dan perbaiki `link` lama) pada notifikasi yang ditangani. In-place, lalu balik list."""
    from services.turn_notification_service import LAYAR_GUDANG, urai_ref
    keys: Dict[str, set] = {"cn": set(), "design": set(), "claim": set(), "file": set(), "pkk": set(), "opk": set(),
                            "opg": set(), "pd": set()}
    for n in rows:
        if isinstance(n, dict):
            if n.get("link") in LEGACY_LINK:
                n["link"] = LEGACY_LINK[n["link"]]
            if n.get("link") == "operations" and (giliran := urai_ref(n.get("ref"))):   # giliran gudang yang tersimpan sebelum tautannya dibetulkan
                n["link"] = LAYAR_GUDANG.get(giliran[0], n["link"])
            k = _key_of(n)
            if k:
                keys[k[0]].add(k[1])
    try:
        await _lengkapi_rujukan(rows)
    except Exception as exc:  # noqa: BLE001 — sama: rujukan pelengkap, daftar notifikasi tetap tampil
        log.warning("[notif] rujukan dokumen tidak terbaca: %s", exc)
    if not any(keys.values()):
        return rows
    found: Dict[Tuple[str, str], Dict[str, Any]] = {}
    try:
        if keys["cn"]:
            async for c in db.credit_notes.find({"id": {"$in": list(keys["cn"])}},
                                                {"_id": 0, "id": 1, "number": 1, "order_id": 1, "order_number": 1}):
                if c.get("order_id"):
                    found[("cn", c["id"])] = {
                        "ref_type": "sales_order", "ref_id": c["order_id"], "number": c.get("order_number") or "",
                        "label": f"Nota kredit {c.get('number') or ''} di {c.get('order_number') or 'pesanan'}".strip()}
        proj = {"_id": 0, "id": 1, "code": 1, "title": 1, "claims.id": 1, "files.id": 1}
        or_q = []
        if keys["design"]:
            or_q.append({"id": {"$in": list(keys["design"])}})
        if keys["claim"]:
            or_q.append({"claims.id": {"$in": list(keys["claim"])}})
        if keys["file"]:
            or_q.append({"files.id": {"$in": list(keys["file"])}})
        if or_q:
            async for d in db.design_gallery.find({"$or": or_q}, proj):
                doc = {"ref_type": "design", "ref_id": d["id"], "number": d.get("code") or "",
                       "label": f"Desain {d.get('code') or d.get('title') or ''}".strip()}
                found[("design", d["id"])] = doc
                for c in d.get("claims") or []:
                    if c.get("id") in keys["claim"]:
                        found[("claim", c["id"])] = doc
                for f in d.get("files") or []:
                    if f.get("id") in keys["file"]:
                        found[("file", f["id"])] = doc
        if keys["pkk"]:
            async for c in db.cash_out_requests.find({"id": {"$in": list(keys["pkk"])}},
                                                     {"_id": 0, "id": 1, "number": 1}):
                found[("pkk", c["id"])] = {"ref_type": "cash_out_request", "ref_id": c["id"],
                                           "number": c.get("number") or "",
                                           "label": f"Pengajuan kas keluar {c.get('number') or ''}".strip()}
        if keys["opk"]:
            async for c in db.cash_counts.find({"id": {"$in": list(keys["opk"])}}, {"_id": 0, "id": 1, "number": 1}):
                found[("opk", c["id"])] = {"ref_type": "cash_count", "ref_id": c["id"], "number": c.get("number") or "",
                                           "label": f"Opname kas {c.get('number') or ''}".strip()}
        if keys["opg"]:
            async for c in db.cycle_count_sessions.find({"id": {"$in": list(keys["opg"])}}, {"_id": 0, "id": 1, "name": 1}):
                found[("opg", c["id"])] = {"ref_type": "cycle_count", "ref_id": c["id"], "number": c.get("name") or "",
                                           "label": f"Opname {c.get('name') or ''}".strip()}
        if keys["pd"]:
            async for c in db.cash_advances.find({"id": {"$in": list(keys["pd"])}}, {"_id": 0, "id": 1, "number": 1}):
                found[("pd", c["id"])] = {"ref_type": "cash_advance", "ref_id": c["id"], "number": c.get("number") or "",
                                          "label": f"Pengajuan dana {c.get('number') or ''}".strip()}
    except Exception:  # noqa: BLE001 — tautan dokumen pelengkap; gagal → notifikasi tetap tampil dengan link layar
        return rows
    for n in rows:
        if not isinstance(n, dict):
            continue
        k = _key_of(n)
        if k and k in found:
            n["doc"] = found[k]
    return rows
