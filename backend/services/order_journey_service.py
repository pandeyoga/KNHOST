"""FASE E-8 (E8.14 · US12) — **PERJALANAN PESANAN** (read-only, untuk sales lapangan).

KENAPA BERKAS INI ADA (temuan A2 `ANALISIS_DOMAIN_SALES.md`)
===========================================================
Pertanyaan yang paling sering diterima sales dari pelanggan hanya satu: *"pesanan
saya sekarang di mana?"* Untuk menjawabnya, sales harus membuka **lima layar milik
domain lain** — Operasi Gudang (403 untuk sales), Pengiriman, Faktur, Kwitansi, dan
Pembelian — atau menelepon orang gudang. Akibatnya menu "Operasi WMS" dipasang untuk
sales "biar bisa lihat", padahal `/api/wms/tasks` menolaknya dengan 403: menu mati
yang mengajari pengguna bahwa error itu normal.

Modul ini menjawab pertanyaan itu dengan **satu endpoint read-only** yang menyusun
tahapan dari dokumen yang sudah ada. Tidak ada koleksi baru, tidak ada status baru,
dan **tidak ada akses ke layar gudang** — sales membaca hasilnya, bukan mesinnya.

TAHAPAN (bahasa pelanggan, bukan nama kolom)
--------------------------------------------
``dipesan → diverifikasi → disetujui → dikonfirmasi → disiapkan → dikirim →
  diterima → ditagih → dibayar``

Tiap tahap membawa: sudah/belum, waktu, oleh siapa, dan satu kalimat penjelas.
Tahap yang belum tercapai TIDAK disembunyikan — justru itu yang ingin dilihat sales
("berhenti di mana?").

SUMBER PEMENUHAN IKUT DITAMPILKAN (US12)
----------------------------------------
Bila kekurangan barang dipenuhi lewat jalan lain, jawabannya harus terbaca di sini:
*"kekurangan 200 yard dipenuhi lewat `PO-00012`"* atau *"diambil dari PT Kain Suka
Cita lewat `KANDA/IC-00005`"*. Datanya dari `sales_orders.fulfillment_decision`
(ditulis Admin Sales di Meja Admin Sales) — jadi keputusan orang lain terlihat oleh
sales tanpa perlu izin tambahan.
"""
from typing import Any, Dict, List, Optional

from db import db
from core_utils import rupiah, safe_doc, total_dokumen
from services import posisi_kirim
from services.book_date import tanggal_buku

STATUS_BATAL = ("cancelled", "expired")


def _step(key: str, label: str, done: bool, at: str = "", by: str = "",
          detail: str = "", state: str = "") -> Dict[str, Any]:
    return {"key": key, "label": label, "done": bool(done), "at": at or "",
            "by": by or "", "detail": detail or "",
            "state": state or ("done" if done else "pending")}


def _fmt_qty(v: Any) -> str:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    return f"{f:g}"


async def _outbound_tasks(order_id: str) -> List[Dict[str, Any]]:
    rows = await db.wms_tasks.find(
        {"order_id": order_id},
        {"_id": 0, "id": 1, "status": 1, "product_name": 1, "quantity": 1, "picked_qty": 1,
         "unit": 1, "warehouse_name": 1, "completed_at": 1, "created_at": 1, "updated_at": 1,
         "flow_type": 1, "task_subtype": 1}
    ).sort("created_at", 1).to_list(None)
    return [safe_doc(r) for r in rows if (r.get("flow_type") or "") != "inbound"]


async def _shipments(order_id: str) -> List[Dict[str, Any]]:
    """G1-E (SJ-2) — satu baris per NOMOR Surat Jalan (muatan, "Pengiriman ke-n"), bukan per baris barang."""
    from services import shipment_load_service as sls
    keys = ("id", "shipment_no", "status", "qty", "unit", "qty_text", "qty_rolls", "product_name", "created_at",
            "warehouse_name", "is_partial", "seq", "stage", "stage_label", "lines")
    return [safe_doc({k: ld.get(k) for k in keys}) for ld in await sls.loads_for_order(order_id)]


async def _logistics(order_id: str) -> List[Dict[str, Any]]:
    from services import logistics_service as lg
    return await lg.for_order(order_id)


async def _tax_invoices(order_id: str) -> List[Dict[str, Any]]:
    rows = await db.tax_invoices.find(
        {"order_id": order_id},
        {"_id": 0, "id": 1, "number": 1, "status": 1, "faktur_date": 1,
         "ppn_amount": 1, "grand_total": 1}
    ).sort("faktur_date", 1).to_list(50)
    return [safe_doc(r) for r in rows]


async def _receipts(order_id: str) -> List[Dict[str, Any]]:
    """Kwitansi AR yang mengalokasikan uang ke pesanan ini."""
    rows = await db.ar_receipts.find(
        {"allocations.order_id": order_id},
        {"_id": 0, "id": 1, "number": 1, "receipt_date": 1, "method": 1,
         "allocations": 1, "status": 1}
    ).sort("receipt_date", 1).to_list(None)
    out = []
    for r in rows:
        applied = sum(float(a.get("applied") or 0)
                      for a in (r.get("allocations") or [])
                      if a.get("order_id") == order_id)
        d = safe_doc(r)
        d.pop("allocations", None)
        d["applied"] = round(applied, 2)
        out.append(d)
    return out


async def _fulfillment_block(order: Dict[str, Any]) -> Dict[str, Any]:
    """Sumber pemenuhan kekurangan — kalimat yang bisa dibacakan ke pelanggan."""
    dec = order.get("fulfillment_decision") or {}
    label_mode = {"interco": "Diambil dari badan usaha grup lain",
                  "reorder": "Dipesan ulang ke supplier",
                  "wait": "Ditahan menunggu barang masuk"}
    kurang: List[Dict[str, Any]] = []
    try:
        from services import stock_bucket_service as sbs
        board = await sbs.pending_so_board({"entity_id": order.get("entity_id")})
        kurang = [b for b in board if b.get("order_id") == order.get("id")]
    except Exception:  # noqa: BLE001 — perjalanan pesanan tak boleh gagal karena papan stok
        kurang = []

    kalimat = ""
    if dec:
        kalimat = dec.get("summary") or label_mode.get(dec.get("mode", ""), "")
    elif kurang:
        total = sum(float(b.get("backorder_qty") or 0) for b in kurang)
        unit = (kurang[0].get("unit") or "").strip()
        kalimat = (f"Kekurangan {_fmt_qty(total)} {unit} belum diputuskan "
                   "— menunggu keputusan Admin Sales.").replace("  ", " ")
    return {
        "decision": dec or None,
        "mode_label": label_mode.get(dec.get("mode", ""), "") if dec else "",
        "ref_number": dec.get("ref_number", "") if dec else "",
        "ref_type": dec.get("ref_type", "") if dec else "",
        "sentence": kalimat,
        "shortages": [{"product_name": b.get("product_name", ""),
                       "backorder_qty": float(b.get("backorder_qty") or 0),
                       "unit": b.get("unit", ""),
                       "promise_date": b.get("promise_date", "") or "",
                       "coverage": b.get("coverage", "")} for b in kurang],
    }


async def _ledger_split(order: Dict[str, Any], sisa: float) -> Dict[str, float]:
    """L02 LN-023-T01 — sisa tagihan = piutang ledger (sudah diakui) + eksposur (belum dikirim)."""
    from services.ar_aging_service import recognized_by_order, split_outstanding
    rec = await recognized_by_order([order["id"]])
    return split_outstanding(order, max(sisa, 0.0), rec.get(order["id"], 0.0))


# F-07 — tugas outbound yang barangnya SUDAH disiapkan (ter-pick) — termasuk yang sudah dikirim. Dulu hanya
# completed/done/picked dihitung, sehingga SO yang sudah dikirim tampil "Disiapkan gudang 0/1".
TASK_PREPARED = ("picked", "packing", "staging", "dispatched", "partially_shipped", "completed", "done")
TASK_IGNORED = ("cancelled",)


# Langkah TAGIHAN berjalan sejajar dengan langkah proses (bisa lunas sebelum dikirim) → tidak dipakai menilai "dilewati".
MONEY_STEPS = ("ditagih", "dibayar")
SKIPPED_DETAIL = "Dilewati — tidak dilakukan sebelum langkah berikutnya selesai"


def _mark_skipped(steps: List[Dict[str, Any]], tasks: List[Dict[str, Any]],
                  prepared: List[Dict[str, Any]]) -> None:
    """Fase 4 · R6 (sisa audit UI tahap 2, G2-20) — langkah proses yang belum selesai padahal langkah SESUDAHNYA
    sudah selesai ditandai `state="skipped"` DI SERVER (mis. verifikasi Admin Sales saat SO sudah disetujui/dikirim).

    Dulu hanya layar HP (`MobileOrderJourney`) yang menilai "dilewati" sendiri, sementara panel desktop & `current_step`
    tetap menyebut langkah itu sebagai tahap sekarang. Aturannya sama dengan layar HP, satu pengecualian: "Disiapkan
    gudang" yang SEBAGIAN tugasnya sudah siap (kirim bertahap) bukan dilewati melainkan `partial` (masih berjalan).
    """
    proc = [s for s in steps if s["key"] not in MONEY_STEPS]
    last_done = max((i for i, s in enumerate(proc) if s["done"]), default=-1)
    for i, s in enumerate(proc):
        if i >= last_done or s["done"] or s["state"] == "skipped":
            continue
        if s["key"] == "disiapkan" and tasks and prepared:
            s["state"] = "partial"
            continue
        s["state"] = "skipped"
        s["detail"] = SKIPPED_DETAIL


async def _audit_stamp(order_id: str, actions: tuple) -> tuple:
    """Pesanan lama tanpa `approved_at`/`confirmed_at`: waktu & pelaku diambil dari jejak audit transisinya."""
    row = await db.audit_logs.find_one({"entity_id": order_id, "action": {"$in": list(actions)}},
                                       {"_id": 0, "timestamp": 1, "actor": 1}, sort=[("timestamp", 1)])
    return ((row or {}).get("timestamp", ""), (row or {}).get("actor", ""))


_STATUS_PRA_SETUJU = ("draft", "pending", "reserved", "waiting_approval", "waiting_stock", "")


async def _bayar_dicek(order: Dict[str, Any], status: str) -> Dict[str, Any]:
    """LB-T6 — keadaan tahap "Bayar dicek Finance". "Wajib bayar dulu" HANYA dari `dispatch_payment_gate.evaluate` lewat
    `pay_hold_service` (satu hitungan); "tahan dimulai" = penanda `pay_hold` (sama dengan pelacak SO).

    * `skipped`/`na` — pesanan tidak wajib bayar dulu, atau pesanan lama yang sudah lewat gudang tanpa pernah punya
      penanda tahan dan syaratnya belum terpenuhi (tidak pernah "dicek"); `na` = tidak ikut hitungan kemajuan.
    * tertahan — penanda ada (status `approved`): belum selesai, faktur komersial tersedia sejak tahan dimulai (B1).
    * `done` — syarat terpenuhi atau ada pengecualian berizin sesudah disetujui (tahan dibuka / lolos gudang)."""
    from services import pay_hold_service as phs
    st = await phs.status_wajib_bayar(order)
    marker = bool(order.get("pay_hold"))
    if status in STATUS_BATAL:
        return {"skipped": not (st and st["applies"]) and not marker, "na": False, "done": False,
                "wajib": False, "at": "", "detail": ""}
    if not marker and not (st and st["applies"]):
        return {"skipped": True, "na": True, "done": False, "wajib": False, "at": "",
                "detail": "Dilewati — pesanan tidak wajib bayar dulu"}
    if marker and status == "approved":
        h = order.get("pay_hold") or {}
        return {"skipped": False, "na": False, "done": False, "wajib": True, "at": "",
                "detail": "Menunggu pembayaran dicek Finance" + (f" · batas {str(h['due_at'])[:10]}" if h.get("due_at") else "")}
    disetujui = bool(status) and status not in _STATUS_PRA_SETUJU
    if not disetujui:
        return {"skipped": False, "na": False, "done": False, "wajib": False, "at": "", "detail": ""}
    izin = bool(order.get("dispatch_payment_release")) and not (st or {}).get("release_exceeded")
    if izin or not (st and st["blocked"]):
        return {"skipped": False, "na": False, "done": True, "wajib": True, "at": "",
                "detail": "Pengecualian berizin — kirim tanpa lunas" if izin else "Pembayaran dicek Finance"}
    if status == "approved":   # disetujui, belum ada penanda & belum cukup bayar: tahap belum dijalani
        return {"skipped": False, "na": False, "done": False, "wajib": False, "at": "", "detail": ""}
    # pesanan lama: sudah lewat gudang tanpa penanda dan belum memenuhi syarat → tahap ini tidak pernah terjadi
    return {"skipped": True, "na": False, "done": False, "wajib": False, "at": "",
            "detail": "Dilewati — pesanan dilepas sebelum tahap ini ada"}


async def journey(order: Dict[str, Any]) -> Dict[str, Any]:
    """Susun perjalanan satu pesanan. Read-only — tidak menyentuh dokumen apa pun."""
    oid = order.get("id", "")
    status = str(order.get("status") or "")
    dibatalkan = status in STATUS_BATAL

    tasks = await _outbound_tasks(oid)
    kirim = await _shipments(oid)
    posisi = await posisi_kirim.rinci(order)      # C6 — satu perhitungan dipesan, terkirim, sisa
    faktur = await _tax_invoices(oid)
    kwitansi = await _receipts(oid)
    pemenuhan = await _fulfillment_block(order)

    ver = order.get("verification") or {}
    grand = total_dokumen(order)
    dibayar = float(order.get("paid_total") or 0)
    sisa = 0.0 if dibatalkan else round(max(0.0, grand - dibayar), 2)
    # KEB-PDPT — kebijakan pendapatan: uang muka yang masih kewajiban vs sudah diakui.
    from services import gl_service as _gl
    pendapatan_diakui = await _gl.order_revenue_posted(oid)
    uang_muka_tertahan = await _gl.order_advance_unrecognized(order)
    diakui_rp = (await _gl.order_revenue_recognized(oid))["ar"] if pendapatan_diakui else 0.0

    tasks = [t for t in tasks if t.get("status") not in TASK_IGNORED]
    selesai_task = [t for t in tasks if t.get("status") in TASK_PREPARED]
    appr_at, appr_by = order.get("approved_at", ""), order.get("approved_by", "")
    if not appr_at and status not in ("draft", "pending", "reserved", "waiting_approval", "waiting_stock", ""):
        _at, _by = await _audit_stamp(oid, ("order_approved", "order_auto_approved", "so_approved",
                                             "sample_payment_approved"))
        appr_at, appr_by = _at, appr_by or _by
    conf_at, conf_by = order.get("confirmed_at", ""), order.get("confirmed_by", "")
    if not conf_at and tasks:
        _at, _by = await _audit_stamp(oid, ("order_confirmed", "sample_forwarded_to_warehouse"))
        conf_at, conf_by = _at, conf_by or _by
    terkirim = [s for s in kirim if s.get("status") in ("dispatched", "delivered", "shipped")]
    masih = ", ".join(f"{posisi_kirim.sebut(b)} {kata}" for kunci, kata in (("gudang", "masih disiapkan"), ("belum", "belum dilepas ke gudang"), ("stok", "menunggu stok"))
                      for b in (posisi or {}).get("bagian") or [] if b["kunci"] == kunci)
    bayar = await _bayar_dicek(order, status)
    faktur_aktif = [f for f in faktur if f.get("status") != "batal"]

    steps: List[Dict[str, Any]] = [
        _step("dipesan", "Dipesan", True, order.get("created_at", ""),
              order.get("sales_name") or "",
              f"{len(order.get('items') or [])} baris pesanan"),
        _step("diverifikasi", "Diverifikasi Admin Sales",
              ver.get("status") == "verified", ver.get("at", ""), ver.get("by", ""),
              ("Kelengkapan administratif diperiksa"
               if ver.get("status") == "verified"
               else "Belum diperiksa Admin Sales")),
        _step("disetujui", "Disetujui",
              bool(order.get("approved_at")) or status in (
                  "approved", "confirmed", "partially_picked", "picked",
                  "partially_shipped", "shipped", "done"),
              appr_at, appr_by,
              ("Menunggu keputusan " + str(order.get("required_approval_role") or "manajer")
               if status == "waiting_approval" else "")),
        # LB-T6 — tahap "Bayar dicek Finance": pesanan CBD/DP berhenti di sini sampai tahan bayar dibuka (kwitansi dari
        # Lapor Bayar diterima / pengecualian berizin). Pesanan yang tidak wajib bayar dulu melewatinya.
        _step("bayar_dicek", "Bayar dicek Finance", bayar["done"], bayar["at"], "", bayar["detail"],
              state="skipped" if bayar["skipped"] else ""),
        _step("dikonfirmasi", "Dikonfirmasi (tugas gudang lahir)",
              bool(order.get("confirmed_at")) or status in (
                  "confirmed", "partially_picked", "picked",
                  "partially_shipped", "shipped", "done"),
              conf_at, conf_by,
              f"{len(tasks)} tugas gudang" if tasks else ""),
        _step("disiapkan", "Disiapkan gudang",
              bool(tasks) and len(selesai_task) == len(tasks),
              (max((t.get("completed_at") or t.get("updated_at") or "") for t in selesai_task) if selesai_task else ""), "",
              # C6 — jumlah barangnya, bukan jumlah tugas gudangnya: satu barang bisa punya beberapa tugas, juga di Transit
              ((masih or "Semua barangnya sudah disiapkan") if tasks else "Belum ada tugas gudang")),
        _step("dikirim", "Dikirim",
              bool(terkirim), (terkirim[-1].get("created_at", "") if terkirim else ""), "",
              (". ".join(x for x in (" · ".join(s.get("shipment_no", "") for s in terkirim[:3]), posisi_kirim.kalimat(posisi)) if x)
               if terkirim else "Belum ada surat jalan")),
        _step("diterima", "Diterima pelanggan", status == "done",
              order.get("delivered_at") or order.get("dispatched_at", ""), order.get("delivered_by", ""),
              "Pesanan selesai" if status == "done" else ""),
        # F-08 (uji pra-UAT 2026-10-21) — dokumen tagihan resmi = FAKTUR KOMERSIAL (PDF dari SO, tersedia sejak barang
        # dikirim — pendapatan & piutang diakui per Surat Jalan). Faktur Pajak hanya pelengkap PKP (wewenang Finance),
        # bukan syarat "ditagih". Dulu langkah ini = ada Faktur Pajak, sehingga pesanan lunas pun tampil "belum ditagih".
        _step("ditagih", "Ditagih (Faktur Komersial)", bool(terkirim) and not dibatalkan,
              (min(s.get("created_at", "") for s in terkirim) if terkirim else ""), "",
              ((f"Faktur Komersial {order.get('number') or order.get('order_number') or ''} — PDF di detail pesanan"
                if terkirim else
                # R21 — pesanan bayar sebelum gudang: Faktur Komersial (berinstruksi bayar) sudah bisa dicetak sejak
                # disetujui (`commercial_invoice.available`), jadi teks "terbit saat dikirim" menyesatkan.
                (f"Faktur Komersial {order.get('number') or order.get('order_number') or ''} sudah bisa dicetak "
                 "(bayar sebelum gudang) — PDF di detail pesanan" if bayar["wajib"] and not dibatalkan
                 else "Faktur Komersial terbit saat barang dikirim (Surat Jalan pertama)"))
               + (" · Faktur Pajak " + " · ".join(f.get("number", "") for f in faktur_aktif[:3]) if faktur_aktif
                  else (" · Faktur Pajak: belum (wewenang Finance)" if order.get("tax_mode") == "ppn" else "")))),
        _step("dibayar", "Dibayar", not dibatalkan and sisa <= 0.009 and grand > 0,
              # tanggal bayar = tanggal bisnis kwitansi (tanpa jam — dulu tampil "00:00")
              (tanggal_buku(kwitansi[-1]["receipt_date"]) if kwitansi and kwitansi[-1].get("receipt_date") else ""), "",
              ("Pesanan dibatalkan — tidak ada tagihan" if dibatalkan
               else "Lunas" if (sisa <= 0.009 and grand > 0)
               # putaran susulan tinjauan G3 — "Rp" ditulis supaya redaktor teks menyamarkannya (M36 d); dulu angka tanpa
               # "Rp" lolos untuk peran yang harga jualnya tersamar
               else f"Sisa tagihan {rupiah(sisa)}")),
    ]

    _mark_skipped(steps, tasks, selesai_task)
    if dibatalkan:
        for s in steps:
            if not s["done"] and s["state"] != "skipped":
                s["state"] = "cancelled"

    # LB-T6 — langkah "tidak berlaku" (mis. bayar dicek pada NET30) tidak ikut menggembungkan kemajuan.
    if bayar["na"]:
        steps_hitung = [s for s in steps if s["key"] != "bayar_dicek"]
    else:
        steps_hitung = steps
    tercapai = [s for s in steps_hitung if s["done"]]
    dilewati = [s for s in steps_hitung if s["state"] == "skipped"]
    # Tahap sekarang = langkah pertama yang belum selesai DAN tidak dilewati (dulu: verifikasi yang dilewati tetap
    # disebut "tahap sekarang" walau pesanan sudah dikirim).
    kini = next((s for s in steps if not s["done"] and s["state"] != "skipped"), None)

    return {
        "order_id": oid,
        "order_number": order.get("number", ""),
        "customer_name": order.get("customer_name", ""),
        "sales_name": order.get("sales_name", ""),
        "entity_id": order.get("entity_id", ""),
        "status": status,
        "stage": order.get("stage", ""),
        "sub_status": order.get("sub_status") or [],
        "cancelled": dibatalkan,
        "grand_total": grand,
        "paid_total": dibayar,
        "outstanding": sisa,
        **(await _ledger_split(order, sisa)),
        "revenue_recognized": pendapatan_diakui,
        "revenue_recognized_total": round(diakui_rp, 2),
        "revenue_recognized_pct": round(100.0 * diakui_rp / grand, 1) if grand > 0 else 0.0,
        "advance_unrecognized": uang_muka_tertahan,
        # `done` = langkah yang benar-benar terjadi; `skipped` = dilewati (sudah di belakang pesanan). Persen = posisi
        # pesanan di jalurnya, jadi langkah yang dilewati ikut terhitung "terlewati" (pesanan lunas tanpa verifikasi
        # Admin Sales = 100%, bukan 89%).
        "progress": {"done": len(tercapai), "skipped": len(dilewati), "total": len(steps_hitung),
                     "percent": round(100.0 * (len(tercapai) + len(dilewati)) / len(steps_hitung), 1)},
        "current_step": (kini or {}).get("key", "") if not dibatalkan else "dibatalkan",
        "current_label": ((kini or {}).get("label", "Selesai") if not dibatalkan
                          else "Dibatalkan"),
        "steps": steps,
        "fulfillment": pemenuhan,
        "warehouse_tasks": tasks,
        "posisi": posisi,
        "shipments": kirim,
        "logistics": await _logistics(oid),   # FB-02 — pelacakan pengiriman
        "tax_invoices": faktur,
        # F-08 — Faktur Komersial (dokumen tagihan resmi, PDF jenis `invoice` dari SO ini)
        "commercial_invoice": {"doc_type": "invoice", "available": (bool(terkirim) or bayar["wajib"]) and not dibatalkan,
                               "number": order.get("number") or order.get("order_number") or ""},
        "receipts": kwitansi,
    }


async def journey_by_id(order_id: str) -> Optional[Dict[str, Any]]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        return None
    return await journey(order)
