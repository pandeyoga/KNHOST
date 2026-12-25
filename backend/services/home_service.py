"""EPIC 1 — Agregasi Home/landing per role (Control Tower / Performa Saya).

Reuse service existing (sales_force, customer credit, reorder, approvals).
Payload SALES sengaja TANPA biaya/HPP (role tightening EPIC 1).
"""
from calendar import monthrange
import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from db import db
from services.analytics_time import now_wib, wib_midnight_utc
from services import sales_force_service as sf
from services.customer_service import (
    compute_customer_credit,
    _order_grand_total,
    DEAD_STATUSES,
)
from services.purchase_requisition_service import reorder_suggestions


def _current_month() -> str:
    return now_wib().strftime("%Y-%m")  # G3 D4-DATE-01 — periode bisnis WIB


def _today_prefix() -> str:
    return now_wib().strftime("%Y-%m-%d")


def _today_range() -> Dict[str, str]:
    d = now_wib().date()
    return {"$gte": wib_midnight_utc(d), "$lt": wib_midnight_utc(d + timedelta(days=1))}


def _month_range() -> Dict[str, str]:
    d = now_wib().date().replace(day=1)
    nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {"$gte": wib_midnight_utc(d), "$lt": wib_midnight_utc(nxt)}


def _month_progress() -> tuple:
    now = now_wib()
    return now.day, monthrange(now.year, now.month)[1]


async def _sales_target(sales_id: str, period: str, total_sales: float, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Target PENJUALAN (omzet) + capaian; `amount` di atas = target PENAGIHAN (basis komisi)."""
    amt = await sf._target_sales_for(sales_id, period, entity_id)
    return {"sales_amount": round(amt, 2), "sales_pct": round(total_sales / amt * 100, 1) if amt else 0}


def _scope_pt(entity_id: Optional[str]) -> Optional[str]:
    return entity_id if entity_id and entity_id != "all" else None


async def _tagih_sales(sales_id: str, entity_id: Optional[str], cust_rows: List[Dict[str, Any]],
                       baris: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """Papan "Penagihan Saya (Lewat Tempo)" = aturan tagih O1-6, SAMA dengan daftar tagih `collection_worklist`:
    pesanan yang PENANGGUNG JAWAB TAGIH-nya sales ini (`penanggung_tagih.Penilai.penanggung_jawab`: PIC tim pesanan →
    sales pesanan → pemilik toko sekarang; pemilik pesanan nonaktif → pemilik toko sekarang). Toko yang sudah pindah
    tetap ditagih sales pesanannya selama ia aktif. Nilai = sisa & lewat tempo PENUH pesanan itu (rumus `aging_report`
    lewat `piutang_per_pesanan`, bukan porsi atribusi — penagih menagih seluruh tagihan; porsi hanya untuk angka
    KPI/Capaian), dijumlah per toko; hanya toko yang masih lewat tempo. Plafon & status kredit hanya untuk toko yang kini
    dipegang (`cust_rows`). 8 tunggakan terbesar. Co-sales tidak ditampilkan (papan tanpa kolom peran)."""
    from core_utils import from_cents
    from services import penanggung_tagih as ptg
    from services.ar_aging_service import piutang_per_pesanan
    # penyempit `sales_id` memuat pesanan toko yang kini dipegang + pesanan ber-tim/ber-sales ini — cakupan O1-6
    if baris is None:
        baris = await piutang_per_pesanan(_scope_pt(entity_id), sales_id=sales_id)
    penilai = ptg.Penilai()
    await penilai.muat(baris)
    per_toko: Dict[str, List[int]] = {}
    for r in baris:
        if penilai.penanggung_jawab(r) == sales_id:
            v = per_toko.setdefault(r["customer_id"], [0, 0])
            v[0] += r["outstanding"]
            v[1] += r["overdue"]
    milik = {cid: v for cid, v in per_toko.items() if v[1] > 0}
    kini = {r["id"]: r for r in cust_rows}
    nama = {cid: kini[cid]["name"] for cid in milik if cid in kini}
    lain = sorted(set(milik) - set(nama))
    if lain:
        async for c in db.customers.find({"id": {"$in": lain}}, {"_id": 0, "id": 1, "name": 1}):
            nama[c["id"]] = c.get("name") or ""
    out = [{"id": cid, "name": nama.get(cid, ""), "ar_outstanding": from_cents(v[0]),
            "overdue_amount": from_cents(v[1]), "credit_limit": (kini.get(cid) or {}).get("credit_limit"),
            "status": (kini.get(cid) or {}).get("status")} for cid, v in milik.items()]
    out.sort(key=lambda r: r["overdue_amount"], reverse=True)
    return out[:8]


async def sales_home(sales_id: str, entity_id: Optional[str] = None,
                     allowed: Optional[Dict[str, Any]] = None,
                     actor: Optional[Dict[str, Any]] = None, bagian: str = "") -> Dict[str, Any]:
    """Performa Saya — komisi MTD (akrual+proyeksi), target & capaian, customer+kredit,
    penagihan, order terbaru. TANPA biaya/HPP. `bagian` (G5-D): "utama" = tanpa isi `history`, "riwayat" = `history` saja
    (grafik 6 bulan, hitungan terpanjang di layar ini), kosong = semuanya (bentuk lama).

    KM-T5 — `incentive_mode` = sakelar insentif PT (`hr.payroll_commission_mode`). PT bermode `sheet` / `off`: mesin
    komisi TIDAK dipanggil (`commission` = None, `history` = []); layar menampilkan kartu "Capaian & Insentif Saya"
    (`GET /api/incentive/me`). PT bermode komisi otomatis: seperti dulu."""
    from services import incentive_payroll as ipay
    period = _current_month()
    mode = await ipay.mode_pt(entity_id or "")
    tanpa_mesin = mode in ipay.TANPA_MESIN
    if bagian == "riwayat":
        return {"history": [] if tanpa_mesin else await sf.commission_history(sales_id, "month", period, 6, entity_id)}
    comm: Optional[Dict[str, Any]] = None
    from services.ar_aging_service import piutang_per_pesanan
    piutang = await piutang_per_pesanan(_scope_pt(entity_id), sales_id=sales_id)   # G5-D — sekali untuk KPI dan papan tagih
    kpi = await sf.sales_kpi(sales_id, period, entity_id, piutang=piutang)
    if tanpa_mesin:
        history: List[Dict[str, Any]] = []
    else:
        comm = await sf.compute_commission(sales_id, period, entity_id, kpi=kpi)
        kpi = comm["kpi"]
        history = [] if bagian == "utama" else await sf.commission_history(sales_id, "month", period, 6, entity_id, kini=comm)
        day, dim = _month_progress()
        projection = round(comm["total_incentive"] / day * dim, 2) if day else comm["total_incentive"]

    # Customer saya + kredit
    cust_filter: Dict[str, Any] = {"assigned_sales_id": sales_id}
    if entity_id and entity_id != "all":
        cust_filter["entity_id"] = entity_id
    customers = [c async for c in db.customers.find(cust_filter, {"_id": 0})]   # 08-DP-C5 (G2-B T1) — tanpa potong
    cust_rows: List[Dict[str, Any]] = []
    ent_scope = entity_id if entity_id and entity_id != "all" else None
    from services.customer_service import siapkan_kredit
    kc = await siapkan_kredit(customers, ent_scope, periksa=False)   # KF-T7/CR-T1, G5-D — profil & saldo tersimpan diambil massal
    for c in customers:
        cc = await compute_customer_credit(c, ent_scope, cache=kc)  # G3 D4-SALES-02 — AR hanya entitas aktif
        cust_rows.append({
            "id": c["id"], "name": c.get("name", ""),
            "credit_limit": cc["credit_limit"], "ar_outstanding": cc["ar_outstanding"],
            "overdue_amount": cc["overdue_amount"], "status": cc["status"],
        })
    cust_rows.sort(key=lambda r: r["overdue_amount"], reverse=True)
    collections = await _tagih_sales(sales_id, entity_id, cust_rows, piutang)   # PLG-T9 — per pesanan, aturan tagih O1-6

    # Order terbaru (tanpa biaya)
    recent_orders: List[Dict[str, Any]] = []
    cust_ids = [c["id"] for c in customers]
    if cust_ids:
        cmap = {c["id"]: c.get("name", "") for c in customers}
        so_q: Dict[str, Any] = {"customer_id": {"$in": cust_ids}}
        if ent_scope:
            so_q["entity_id"] = ent_scope
        from services.sales_ownership import apply_scope
        so_q = apply_scope(so_q, actor)   # G1-E (E8.10) — tokonya sendiri pun bisa punya pesanan sales lain
        raw = await db.sales_orders.find(so_q, {"_id": 0}).sort("created_at", -1).to_list(8)
        for o in raw:
            recent_orders.append({
                "id": o.get("id"), "number": o.get("number"),
                "customer_name": cmap.get(o.get("customer_id"), ""),
                "grand_total": _order_grand_total(o),
                "status": o.get("status"), "payment_status": o.get("payment_status"),
                "created_at": o.get("created_at"),
            })

    target = await _sales_target(sales_id, period, kpi["total_sales"], entity_id)
    if comm is not None:   # target PENAGIHAN & capaiannya = basis komisi mesin (hanya PT bermode komisi otomatis)
        target = {"amount": comm["target_amount"], "achievement_pct": comm["achievement_pct"], **target}
    if entity_id and entity_id != "all":
        # G2-B (N1-a, D-05) — SATU angka capaian penagihan = Capaian KM-T2 (uang masuk ÷ target pencairan), sama dengan
        # kartu "Capaian & Insentif Saya" dan HP; dulu dari KPI mesin (`achievement_pct`, definisi lain).
        from services.incentive_me import capaian_saya
        cap = await capaian_saya(entity_id, sales_id, period)
        target = {**target, "amount": cap.get("target_collection") or 0,
                  "achievement_pct": round(float(cap.get("pct_pencairan") or 0), 1), "achievement_source": "capaian"}
    return {
        "period": period,
        "incentive_mode": mode,
        "commission": None if comm is None else {
            "mtd_accrual": comm["total_incentive"],
            "projection_month_end": projection,
            "projection_full": comm.get("projection_full", comm["total_incentive"]),
            "strategy": comm.get("strategy", "per_sku"),
            "breakdown": comm.get("breakdown", []),
            "base_amount": comm["base_amount"],
            "applied_rate": comm["applied_rate"],
            "bonus_new_customer": comm["bonus_new_customer"],
        },
        "target": target,
        "kpi": {
            "total_sales": kpi["total_sales"],
            "total_collected": kpi["total_collected"],
            "collection_rate": kpi["collection_rate"],
            "ar_outstanding": kpi["ar_outstanding"],
            "ar_ledger": kpi["ar_ledger"],
            "exposure": kpi["exposure"],
            "overdue_amount": kpi["overdue_amount"],
            "orders_count": kpi["orders_count"],
            "customers_count": kpi["customers_count"],
            "new_customers": kpi["new_customers"],
            "avg_order_value": kpi["avg_order_value"],
        },
        "history": history,
        "customers": cust_rows[:10],
        "collections": collections,
        "recent_orders": recent_orders,
        # Papan antrean mahal versi SALES (2026-06) — sumber & umur tunggunya sama
        # dengan papan pemilik/manajer (`approval_backlog_service`), jadi angka yang
        # dilihat sales untuk dokumen yang sama tidak mungkin berbeda.
        "waiting_boards": await _waiting_boards(entity_id, SALES_BOARD_KEYS, allowed,
                                                actor),
    }


async def manager_home(period: Optional[str] = None, entity_id: Optional[str] = None,
                       allowed: Optional[Dict[str, Any]] = None,
                       actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Manager Home (Dasbor Manajer) — tiga pertanyaan manajer setiap pagi:

    1. **Apa yang menunggu tanda tangan saya?** → antrean persetujuan, dirinci per jenis.
    2. **Tim saya di mana posisinya?** → target vs capaian + papan peringkat.
    3. **Apa yang sudah TERLAMBAT hari ini?** → piutang lewat tempo, round R&D lewat
       tenggat, tugas gudang tertunda, work order mandek.

    Semua angka dihitung dari data nyata; tidak ada satu pun yang diketik manual.
    """
    period = period or _current_month()
    from services.ar_aging_service import piutang_per_pesanan
    piutang = await piutang_per_pesanan(_scope_pt(entity_id))   # G5-D — sekali untuk papan sales dan kartu piutang
    board = await sf.leaderboard(period, entity_id, piutang=piutang)
    totals = {
        "total_sales": round(sum(r["total_sales"] for r in board), 2),
        "total_collected": round(sum(r["total_collected"] for r in board), 2),
        "ar_outstanding": round(sum(r["ar_outstanding"] for r in board), 2),
        "ar_ledger": round(sum(r["ar_ledger"] for r in board), 2),
        "exposure": round(sum(r["exposure"] for r in board), 2),
        "overdue_amount": round(sum(r["overdue_amount"] for r in board), 2),
    }
    target_total = 0.0
    team: List[Dict[str, Any]] = []
    for r in board:
        tgt = await sf._target_collection_for(r["sales_id"], period, entity_id)  # noqa: SLF001
        target_total += tgt
        team.append({
            **r,
            "target_collection": round(tgt, 2),
            "achievement_pct": (round(r["total_collected"] / tgt * 100, 1) if tgt else None),
        })
    achievement = round(totals["total_collected"] / target_total * 100, 2) if target_total else 0
    # SATU sumber angka: KPI & daftar rincian dihitung sekali (dulu dua sumber → 0 vs 6).
    approvals = await approval_backlog(entity_id)
    # K-01 (26 Okt) — KPI piutang Beranda manajer & baris "Piutang lewat jatuh tempo" = SEMUA pelanggan, sumber
    # layar Piutang (sub-buku). `totals` (papan tim per sales aktif) tetap ada sebagai rincian kinerja tim.
    ar_all = await ar_all_customers(entity_id, piutang)
    # 2026-06 — papan antrean mahal kini ADA JUGA di Dasbor Manajer. Sebelum ini hanya
    # beranda pemilik memilikinya, padahal yang menandatangani PO custom & sengketa
    # kontrabon justru manajer: pemilik melihat pekerjaannya, orangnya tidak.
    waiting_boards = await _waiting_boards(entity_id, MANAGER_BOARD_KEYS, allowed, actor)
    day, days_in_month = _month_progress()
    return {
        "period": period,
        "special_orders_waiting": waiting_boards[0],
        "waiting_boards": waiting_boards,
        "leaderboard": board,
        "team": team,
        "totals": totals,
        "target": {"amount": round(target_total, 2), "achievement_pct": achievement,
                   "month_progress_pct": round(day / days_in_month * 100, 1),
                   "day": day, "days_in_month": days_in_month},
        "approvals_pending": approvals["total"],
        "approvals": approvals,
        "ar_all": {k: ar_all[k] for k in ("outstanding", "overdue", "ar_ledger", "exposure", "customers",
                                          "overdue_customers", "scope", "source", "source_label")},
        "late_today": await _late_today(entity_id, ar_all["overdue"]),
        "designers": await _designer_snapshot(entity_id),
    }


# ─── Dasbor Manajer: potongan-potongan yang bisa ditindak ────────────────────
def _scope(entity_id: Optional[str]) -> Dict[str, Any]:
    return {"entity_id": entity_id} if entity_id and entity_id != "all" else {}


async def approval_backlog(entity_id: Optional[str]) -> Dict[str, Any]:
    """Antrean persetujuan NYATA — definisinya tinggal di SATU tempat.

    CACAT YANG DITUTUP (terukur 2026-08-15, ditemukan lewat audit peran): KPI beranda
    "Persetujuan Menunggu" memakai `approval_service.get_pending_approvals_count()`
    yang menghitung koleksi `approval_requests` — koleksi yang TIDAK PERNAH diisi
    siapa pun (`create_approval_request()` nol pemanggil). Angkanya SELALU 0 sementara
    daftar rincian di layar yang sama berbunyi 6 dan kenyataan di basis data 16.
    Orang yang pekerjaannya menyetujui membaca "0" lalu pulang.

    Definisinya sekarang di `services/approval_backlog_service.py` supaya KPI beranda,
    rincian beranda, DAN ringkasan Pusat Persetujuan membaca sumber yang sama
    (dijaga INV-HOME-01).
    """
    from services import approval_backlog_service as abl
    # `with_oldest` — beranda tidak hanya butuh ANGKA: yang membuat orang bertindak
    # adalah "PO-00010 · menunggu 12 hari" (kartu "Paling Lama Menunggu").
    return await abl.backlog(entity_id, with_oldest=True, oldest_limit=5)


#: Antrean yang mendapat PAPAN sendiri di beranda (lengkap dengan umur tunggu).
#: Kriterianya bukan "penting" melainkan MAHAL BILA MENUNGGU: kain custom tak bisa
#: dialihkan ke pelanggan lain, kontrabon bersengketa menahan uang pemasok, dan retur
#: antar-PT menahan jurnal di DUA buku. Antrean lain cukup diwakili kartu "Paling Lama
#: Menunggu" — papan untuk semuanya sama saja dengan tidak punya papan.
HOME_BOARD_KEYS = ("special_order", "contra_bon_dispute", "interco_return")

#: MANAJER (2026-06) — beranda manajer juga memuat papan tahanan QC: pelepasan tahanan
#: warna/handfeel adalah keputusan yang HANYA manajer boleh ambil (keputusan pemilik #5),
#: jadi antreannya harus terlihat di meja orang yang memegang kuncinya — bukan hanya di
#: layar Operasi gudang.
MANAGER_BOARD_KEYS = HOME_BOARD_KEYS + ("inspection_hold",)

#: SALES (2026-06) — yang MAHAL BILA MENUNGGU di meja penjualan: PO custom (kain sudah
#: dipesan khusus), SO yang tertahan di ACC (pelanggan sudah dijanjikan tanggal), dan
#: permintaan harga khusus (penawaran menggantung). Sebelum ini orang sales harus
#: menebak apakah dokumennya sudah jalan atau masih menunggu tanda tangan orang lain.
SALES_BOARD_KEYS = ("special_order", "sales_order", "price")

#: GUDANG (2026-06) — keputusan yang menahan BARANG bergerak: tugas transfer menunggu
#: ACC, stock opname menunggu ACC, dan barang yang ditahan QC (warna/handfeel) yang
#: hanya manajer boleh lepas. Ketiganya sebelumnya hanya terlihat kalau petugas membuka
#: tab yang tepat pada layar Operasi — barang bisa berhenti berhari-hari tanpa satu
#: layar pun menyebutnya.
#: P1-E (G-9) — + barang yang datang/diambil tidak sesuai dan menunggu keputusan (`wms.approve`).
WAREHOUSE_BOARD_KEYS = ("wms_escalation", "transfer", "cycle_count", "inspection_hold")

#: FINANCE (2026-06) — keputusan yang MENAHAN UANG di Meja Finance: kontrabon yang
#: menunggu verifikasi/persetujuan/keputusan sengketa (pemasok tidak dibayar sampai
#: ada tanda tangan) dan tagihan supplier yang menunggu ACC. Sebelum ini papan
#: "menunggu keputusan" hanya ada di meja sales & gudang, padahal yang paling mahal
#: bila menggantung justru dokumen yang menahan pembayaran.
FINANCE_BOARD_KEYS = ("contra_bon_approve", "contra_bon_verify", "contra_bon_dispute",
                      "vendor_bill")

#: PK-17 (IA-03) — izin LIHAT modul sumber tiap papan keuangan. Papan hanya dikirim bila izinnya dipegang
#: peran pemanggil (nominal & nama pemasok ikut di baris papan).
FINANCE_BOARD_PERMISSION: Dict[str, Tuple[str, str]] = {
    "contra_bon_approve": ("contra_bon", "view"), "contra_bon_verify": ("contra_bon", "view"),
    "contra_bon_dispute": ("contra_bon", "view"), "vendor_bill": ("vendor_bill", "view"),
}


async def _waiting_boards(entity_id: Optional[str],
                          keys: tuple = HOME_BOARD_KEYS,
                          allowed: Optional[Dict[str, Any]] = None,
                          actor: Optional[Dict[str, Any]] = None,
                          location_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Papan antrean mahal untuk beranda (urutan tetap).

    Definisi "menunggu" + umur tunggunya tetap milik `approval_backlog_service`
    (INV-HOME-01): beranda hanya MEMILIH antrean mana yang diberi papan. Karena itu
    papan sales & gudang TIDAK membawa query sendiri — kalau membawa, angka di papan
    bisa berselisih dari angka di Pusat Persetujuan untuk dokumen yang sama.

    `allowed` = matriks izin peran PEMANGGIL. Dipakai memutuskan baris mana yang boleh
    dapat tombol "Setujui" langsung di papan (2026-06). Wewenang diputuskan SERVER;
    layar tidak pernah menebaknya (dan endpoint tujuannya tetap memeriksa sendiri).
    """
    from services import approval_backlog_service as abl

    return await abl.boards(list(keys), entity_id, limit=10, allowed=allowed,
                            actor=actor, location_ids=location_ids)


async def warehouse_home(entity_id: Optional[Any] = None,
                         allowed: Optional[Dict[str, Any]] = None,
                         actor: Optional[Dict[str, Any]] = None,
                         location_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Papan antrean gudang — dipakai layar Operasi (WMS) di atas tab-tabnya.
    FIX-1 (UI-04) — `location_ids` = cakupan lokasi kerja aktif (None = semua lokasi)."""
    boards = await _waiting_boards(entity_id, WAREHOUSE_BOARD_KEYS, allowed, actor, location_ids)
    from services.hp_gudang import lengkapi_papan_transfer
    await lengkapi_papan_transfer(boards)
    return {"waiting_boards": boards,
            "total_waiting": sum(int(b.get("count") or 0) for b in boards)}


async def finance_home(entity_id: Optional[Any] = None,
                       allowed: Optional[Dict[str, Any]] = None,
                       actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Papan antrean keuangan — dipakai Meja Finance di atas antrean pekerjaannya.

    PK-17 — `allowed` = izin peran pemanggil; papan yang izin lihat modul sumbernya tidak dipegang tidak dikirim
    (`None` = pemanggil sistem, semua papan)."""
    keys = FINANCE_BOARD_KEYS if allowed is None else tuple(
        k for k in FINANCE_BOARD_KEYS
        if any(a in (allowed.get(FINANCE_BOARD_PERMISSION[k][0]) or []) for a in (FINANCE_BOARD_PERMISSION[k][1], "*")))
    boards = await _waiting_boards(entity_id, keys, allowed, actor) if keys else []
    return {"waiting_boards": boards,
            "total_waiting": sum(int(b.get("count") or 0) for b in boards)}


async def _late_today(entity_id: Optional[str], ar_overdue: float = 0.0) -> Dict[str, Any]:
    """Keterlambatan yang BERJALAN hari ini — dari empat sumber yang paling sering macet."""
    from datetime import timedelta

    from services import rnd_sla_service as rnd_sla

    scope = _scope(entity_id)
    now = datetime.now(timezone.utc)
    d2 = (now - timedelta(days=2)).isoformat()
    d3 = (now - timedelta(days=3)).isoformat()

    rnd_board = await rnd_sla.board(dict(scope), entity_id=entity_id or "")
    stalled_q = {**scope, "status": {"$nin": ["completed", "cancelled", "dispatched"]}, "created_at": {"$lt": d2}}
    wms_stalled = await db.wms_tasks.count_documents(stalled_q)
    # UAT 24 Okt (audit UI tahap 2) — G1-44: dulu satu baris menuju "operations" (tab Stok), bukan daftar tugasnya.
    # Dipecah per arah: tugas barang masuk → Barang Masuk, barang keluar → Barang Keluar, sisanya → Operasi Gudang.
    wms_in = await db.wms_tasks.count_documents({**stalled_q, "flow_type": "inbound"})
    wms_out = await db.wms_tasks.count_documents({**stalled_q, "flow_type": "outbound"})
    wms_other = max(0, int(wms_stalled) - int(wms_in) - int(wms_out))
    wo_stalled = await db.mfg_work_orders.count_documents({
        **scope, "status": "released", "released_at": {"$lt": d3}})

    rows = [
        {"key": "ar", "label": "Piutang lewat jatuh tempo", "view": "ar-aging",
         "count": None, "amount": round(float(ar_overdue or 0), 2),
         "hint": "Semua pelanggan · sama dengan layar Piutang — tagih atau ajukan rencana bayar"},
        {"key": "rnd", "label": "Round sample R&D lewat tenggat", "view": "designer-kpi",
         "count": int(rnd_board.get("count") or 0), "amount": None,
         "hint": (f"{rnd_board.get('admin_count') or 0} sudah dinaikkan ke admin · "
                  f"terlama {rnd_board.get('worst_days_late') or 0} hari")},
        {"key": "wms_in", "label": "Tugas barang masuk terbuka > 2 hari", "view": "goods-receipts",
         "count": int(wms_in), "amount": None,
         "hint": "Penerimaan barang belum diselesaikan petugas"},
        {"key": "wms_out", "label": "Tugas barang keluar terbuka > 2 hari", "view": "wms-outbound",
         "count": int(wms_out), "amount": None,
         "hint": "Pengambilan/pengiriman belum diselesaikan petugas"},
        {"key": "wms", "label": "Tugas gudang lain terbuka > 2 hari", "view": "operations",
         "count": int(wms_other), "amount": None,
         "hint": "Transfer/opname/penyimpanan belum diselesaikan petugas"},
        {"key": "production", "label": "Perintah Kerja dirilis > 3 hari", "view": "production",
         "count": int(wo_stalled), "amount": None,
         "hint": "Produksi berjalan lebih lama dari rencana"},
    ]
    total = sum(int(r["count"] or 0) for r in rows)
    return {"total_items": total,
            "ar_overdue_amount": round(float(ar_overdue or 0), 2),
            "rnd_overdue": int(rnd_board.get("count") or 0),
            "rnd_escalated_admin": int(rnd_board.get("admin_count") or 0),
            "wms_stalled": int(wms_stalled), "wo_stalled": int(wo_stalled),
            "rows": [r for r in rows if (r["count"] or 0) > 0 or (r["amount"] or 0) > 0],
            "all_rows": rows}


async def _designer_snapshot(entity_id: Optional[str]) -> Dict[str, Any]:
    """Cuplikan kinerja desainer 30 hari (PS-18) — manajer MD memimpin divisi ini."""
    from services import rnd_kpi_service as rnd_kpi

    rep = await rnd_kpi.designer_kpi(_scope(entity_id), period="30d",
                                     entity_id=entity_id or "")
    return {
        "period_label": rep["period_label"],
        "count": rep["count"],
        "summary": rep["summary"],
        "top": [{"designer": r["designer"], "rank": r["rank"],
                 "grade_letter": r["grade_letter"], "grade_score": r["grade_score"],
                 "on_time_pct": r["on_time_pct"], "rework_pct": r["rework_pct"],
                 "late_total": r["late_total"], "overdue_now": r["overdue_now"]}
                for r in rep["items"][:5]],
    }


# Keputusan pemilik K-01 (26 Okt) — layar operasional (Piutang, Dasbor Keuangan, Control Tower, Beranda) memakai
# SUB-BUKU piutang (dokumen penjualan belum lunas) sebagai angka utama, untuk SEMUA pelanggan; Neraca memakai GL.
AR_SOURCE_LABEL = "Sub-buku piutang (dokumen belum lunas) · semua pelanggan — sama dengan layar Piutang"


async def ar_all_customers(entity_id: Optional[str], baris: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """K-01 — piutang SEMUA pelanggan dari sumber yang sama dengan layar Piutang (`ar_aging_service.aging_report`).

    Dulu (G1-13) KPI Control Tower = Σ papan sales (hanya pelanggan milik sales AKTIF) dengan jatuh tempo
    `compute_customer_credit` (telat sejak detik pertama) → "Lewat tempo Rp 0" walau layar Piutang menunjukkan
    tunggakan pelanggan tanpa sales. Kini total, lewat tempo (≥ 1 hari, definisi layar Piutang) dan rincian per
    sales (termasuk baris "Tanpa sales") diambil dari laporan aging yang SAMA.

    PLG-T9 (KP-6) — dari baris PER PESANAN (`piutang_per_pesanan`: pemuat & rumus per pesanan `aging_report`, jadi
    total = total laporan Piutang persis, sen bulat). Rincian per sales lewat atribusi PESANAN (potret, porsi tim, atau
    rantai bertanggal), bukan pemegang toko sekarang: piutang pesanan lama toko yang sudah pindah tetap di sales
    pembuatnya. Satu toko bisa muncul di dua sales (pesanan tim / pesanan sebelum & sesudah pindah); `overdue_customers`
    total = toko berbeda."""
    from core_utils import from_cents
    from services.ar_aging_service import piutang_per_pesanan
    from services.atribusi_sales import porsi_piutang

    if baris is None:
        baris = await piutang_per_pesanan(_scope_pt(entity_id))
    tot = {k: sum(r[k] for r in baris) for k in ("outstanding", "overdue", "ar_ledger")}
    lewat_toko: Dict[str, int] = {}
    for r in baris:
        lewat_toko[r["customer_id"]] = lewat_toko.get(r["customer_id"], 0) + r["overdue"]
    porsi = {k: v for k, v in porsi_piutang(baris).items() if v["outstanding"] > 0 or v["overdue"] > 0}
    nama: Dict[str, str] = {}
    sids = sorted({sid for sid, _ in porsi} - {""})
    if sids:
        async for u in db.users.find({"id": {"$in": sids}}, {"_id": 0, "id": 1, "name": 1}):
            nama[u["id"]] = u.get("name") or ""
    by_sales: Dict[str, Dict[str, Any]] = {}
    for (sid, _cid), v in sorted(porsi.items()):
        g = by_sales.setdefault(sid, {
            "sales_id": sid, "has_sales": bool(sid),
            "sales_name": (nama.get(sid) or "Sales tidak dikenal") if sid else "Tanpa sales",
            "_out": 0, "_lewat": 0, "customers": 0, "overdue_customers": 0})
        g["_out"] += v["outstanding"]
        g["customers"] += 1
        if v["overdue"] > 1:   # > Rp 0,01 (sama dengan dulu)
            g["_lewat"] += v["overdue"]
            g["overdue_customers"] += 1
    for g in by_sales.values():
        g["ar_outstanding"], g["overdue_amount"] = from_cents(g.pop("_out")), from_cents(g.pop("_lewat"))
    rows = sorted(by_sales.values(), key=lambda r: (r["overdue_amount"], r["ar_outstanding"]), reverse=True)
    return {
        "outstanding": from_cents(tot["outstanding"]),
        "overdue": from_cents(tot["overdue"]),
        "ar_ledger": from_cents(tot["ar_ledger"]),
        "exposure": from_cents(tot["outstanding"] - tot["ar_ledger"]),
        "customers": len({r["customer_id"] for r in baris}),
        "overdue_customers": sum(1 for s in lewat_toko.values() if s > 1),
        "by_sales": rows,
        "scope": "semua pelanggan",
        "source": "sub_ledger",
        "source_label": AR_SOURCE_LABEL,
    }


LABEL_BELUM_DIBAYAR = "Belum dibayar"
LABEL_ESTIMASI = "Estimasi bulan ini"
LABEL_CAMPURAN = "Belum dibayar + estimasi bulan ini"


async def _incentive_payout(board: List[Dict[str, Any]], period: str, entity_id: Optional[str]) -> Tuple[float, str]:
    """KM-T5 — kartu "Insentif Sales" beranda admin, per PT menurut sakelar `hr.payroll_commission_mode`:
    PT bermode `sheet` → Σ nominal baris lembar disahkan yang belum dibayar ("Belum dibayar"); PT `auto_and_sheet`
    (KA-7) → belum dibayar lembar + estimasi mesin bulan berjalan ("Belum dibayar + estimasi bulan ini"); PT lain →
    estimasi mesin komisi bulan berjalan seperti dulu ("Estimasi bulan ini"). "Semua PT" tanpa satu pun PT yang
    memuat lembar = perilaku lama persis (mesin dengan cakupan semua PT); bila ada, dijumlah per PT (sales =
    `sales_roster` PT itu)."""
    from services import incentive_payroll as ipay
    from services.incentive_targets import sales_roster
    if entity_id and entity_id != "all":
        ids: List[str] = [entity_id]
    else:
        ids = [e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1}) if e.get("id")]
    modes = {e: await ipay.mode_pt(e) for e in ids}
    lembar = [e for e in ids if ipay.lembar_ke_gaji(modes[e])]
    if not lembar:
        payout = 0.0
        for r in board:
            c = await sf.compute_commission(r["sales_id"], period, entity_id, kpi=r)
            payout += c["total_incentive"]
        return payout, LABEL_ESTIMASI
    payout = 0.0
    for e in ids:
        if e in lembar:
            payout += await ipay.belum_dibayar(e)
        if e in lembar and modes[e] != ipay.MODE_BOTH:
            continue
        for s in await sales_roster(e):
            if s.get("active"):
                payout += (await sf.compute_commission(s["id"], period, e))["total_incentive"]
    murni = len(lembar) == len(ids) and all(modes[e] == ipay.MODE_SHEET for e in lembar)
    return payout, LABEL_BELUM_DIBAYAR if murni else LABEL_CAMPURAN


async def _stok_beranda(entity_id: Optional[str]) -> Dict[str, Any]:
    """`low_stock` + `reorder` beranda admin.

    K-04 (keputusan pemilik 26 Okt, permintaan D2) — KPI "Stok Rendah" = definisi TUNGGAL `low_stock_summary` (per produk × badan
    usaha, 0 < Tersedia < 100) = Dasbor Manajer & Operasi Gudang. Dulu = jumlah saran reorder (di bawah ROP) — konsep lain; daftar
    saran reorder tetap dikirim sebagai `reorder` (papan "Stok Perlu Reorder")."""
    from services.stock_availability import available_index, low_stock_summary
    pt = [entity_id] if entity_id and entity_id != "all" else None
    idx = await available_index(None, pt)   # G5-D — stok tersedia dibaca sekali untuk saran pesan ulang dan stok rendah
    low = await low_stock_summary(pt, limit=8, idx=idx)
    items = (await reorder_suggestions(entity_id, idx=idx)).get("items", [])
    return {"low_stock": {"count": low["count"], "items": low["items"], "label": low["label"], "threshold": low["threshold"]},
            "reorder": {"count": len(items), "items": items[:8]}}


async def admin_home(entity_id: Optional[str] = None,
                     allowed: Optional[Dict[str, Any]] = None,
                     actor: Optional[Dict[str, Any]] = None, bagian: str = "") -> Dict[str, Any]:
    """Admin Control Tower — penjualan hari/MTD, AR aging ringkas, approval pending,
    low-stock/reorder, ringkasan payout insentif. `bagian` (G5-D): "utama" = tanpa stok, "stok" = `low_stock` + `reorder` saja,
    kosong = semuanya (bentuk lama)."""
    period = _current_month()
    if bagian == "stok":
        return await _stok_beranda(entity_id)
    from services.ar_aging_service import piutang_per_pesanan
    piutang = await piutang_per_pesanan(_scope_pt(entity_id))   # G5-D — sekali untuk papan sales dan kartu piutang
    board = await sf.leaderboard(period, entity_id, piutang=piutang)

    # Keputusan pemilik K-01 (26 Okt) — KPI piutang & papan "Lewat Tempo per Sales" menghitung SEMUA pelanggan
    # (termasuk tanpa sales / sales nonaktif) dari sumber layar Piutang. Dulu (G1-13) = Σ papan sales aktif saja.
    ar_all = await ar_all_customers(entity_id, piutang)

    # Penjualan hari ini & bulan ini — UAT 24 Okt (audit UI Beranda): keduanya dari populasi SO yang SAMA (semua SO
    # hidup di entitas). Dulu "Bulan Ini" = jumlah leaderboard (hanya pelanggan yang ber-sales aktif), sehingga SO POS /
    # pelanggan tanpa sales masuk "Hari Ini" tetapi tidak ke "Bulan Ini" → Bulan Ini bisa lebih kecil dari Hari Ini.
    scope: Dict[str, Any] = {}
    if entity_id and entity_id != "all":
        scope["entity_id"] = entity_id
    live = {"status": {"$nin": list(DEAD_STATUSES)}}
    # G5-A (keputusan pemilik #2) — angka Pesanan: tanpa PPN, tanpa batal/draf/sample; sama dengan Dasbor Penjualan.
    from services.definisi_penjualan import total_pesanan
    # G5-D — bagian-bagian beranda tidak saling bergantung: diminta bersamaan, bukan berurutan.
    jual_hari, jual_bulan, approvals, waiting_boards, stok = await asyncio.gather(
        total_pesanan({**scope, "created_at": _today_range()}), total_pesanan({**scope, "created_at": _month_range()}),
        approval_backlog(entity_id), _waiting_boards(entity_id, HOME_BOARD_KEYS, allowed, actor),
        asyncio.sleep(0, {}) if bagian == "utama" else _stok_beranda(entity_id))
    # G5-D (SKL-04) — hanya pesanan yang punya pembayaran sejak awal bulan (dulu 20.000 pesanan TERTUA: hasilnya selalu 0
    # di data besar). Batasnya dilonggarkan dua hari untuk beda zona waktu; bulannya tetap diputuskan `_in_period`.
    sejak = (datetime.fromisoformat(f"{period}-01") - timedelta(days=2)).strftime("%Y-%m-%d")
    collected_mtd = round(sum([
        float(p.get("amount") or 0)
        async for o in db.sales_orders.find({**scope, **live, "$or": [
            {"payments.created_at": {"$gte": sejak}}, {"payments.date": {"$gte": sejak}}]}, {"_id": 0, "payments": 1})
        for p in (o.get("payments") or []) if sf._in_period(p.get("created_at") or p.get("date"), period)]), 2)

    # `approvals` — KPI "Persetujuan Menunggu" di Control Tower memakai antrean NYATA yang sama
    # dengan Beranda Manajer, plus rinciannya supaya bisa diklik ke tempat kerjanya
    # (dulu: satu angka dari koleksi generik yang tak pernah terisi → selalu 0).

    # PAPAN PO CUSTOM — kain yang dipesan khusus tidak bisa dijual ke pelanggan lain,
    # jadi terlambat memutuskannya paling mahal. Di kartu "Paling Lama Menunggu"
    # dokumen ini bisa TIDAK PERNAH muncul (5 baris, dicampur 33 antrean), karena itu
    # ia punya papannya sendiri — lengkap dengan UMUR TUNGGU tiap dokumen.
    special_orders_waiting = waiting_boards[0]

    payout, payout_label = await _incentive_payout(board, period, entity_id)

    top_overdue = ar_all["by_sales"][:5]

    return {
        "period": period,
        "sales": {
            "today": jual_hari["nilai"], "today_orders": jual_hari["jumlah"],
            "mtd": jual_bulan["nilai"], "mtd_orders": jual_bulan["jumlah"], "collected_mtd": collected_mtd,
        },
        "ar": {"outstanding": ar_all["outstanding"], "overdue": ar_all["overdue"],
               "ar_ledger": ar_all["ar_ledger"], "exposure": ar_all["exposure"],
               "customers": ar_all["customers"], "overdue_customers": ar_all["overdue_customers"],
               "scope": ar_all["scope"], "source": ar_all["source"], "source_label": ar_all["source_label"]},
        "approvals_pending": approvals["total"],
        "approvals": approvals,
        "special_orders_waiting": special_orders_waiting,
        "waiting_boards": waiting_boards,
        **stok,
        "incentive_payout": round(payout, 2),
        "incentive_payout_label": payout_label,   # KM-T5 — "Belum dibayar" (Lembar Insentif) / "Estimasi bulan ini"
        "leaderboard_top": board[:5],
        # K-01 — per sales dari laporan aging yang sama (baris "Tanpa sales" ikut), bukan papan sales aktif.
        "top_overdue": [
            {"sales_name": r["sales_name"], "sales_id": r["sales_id"], "has_sales": r["has_sales"],
             "overdue_amount": r["overdue_amount"], "ar_outstanding": r["ar_outstanding"],
             "customers": r["customers"], "overdue_customers": r["overdue_customers"]}
            for r in top_overdue
        ],
    }
