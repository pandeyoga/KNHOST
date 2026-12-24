"""Sales Force service (KN_17 §6) — KPI per salesperson + komisi (pencairan + tiered).

Semua KPI DERIVED dari sales_orders/payments/customers. Komisi default basis PENCAIRAN
(tertagih) + TIERED capaian target (S36).
"""
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from db import db
from core_utils import safe_doc
from services.customer_service import (
    compute_customer_credit, _order_grand_total, _order_paid, DEAD_STATUSES,
)
from services import costing_service
from services.commission_rules import (ALASAN_LABEL, KOREKSI_BATAL, KOREKSI_RETUR, KOREKSI_TUTUP_SISA, LABEL_DIBAWA,
                                      LABEL_TERBAWA,
                                      POTONGAN_DIBAWA, POTONGAN_TERBAWA, aturan_baris, bulan_awal_periode,
                                      bulan_periode, capaian_aktif, faktor_diskon, hitung_baris, hitung_koreksi,
                                      label_alasan, label_koreksi, pengali_capaian, penilai_final,
                                      saldo_potongan_awal)
from services.config_service import get_effective_settings
from services import komisi_kb0 as kb0
from services.return_state import nota_tukar
from services.komisi_kb0 import PembacaBayar
from services.muat_data import per_kelompok

CATATAN_SIMULASI = ("Kedua kolom menghitung semua pesanan bulan ini dengan aturan hari ini (kiri) dan dengan perubahan "
                    "(kanan), jadi selisihnya murni akibat perubahan. Perubahan tarif berlaku untuk pesanan yang dibuat "
                    "sesudah disimpan; pesanan lama tetap memakai aturan saat pesanan dibuat.")

DEFAULT_TIERS = [
    {"min_achievement": 0, "rate": 1.0},
    {"min_achievement": 80, "rate": 1.5},
    {"min_achievement": 100, "rate": 2.5},
    {"min_achievement": 120, "rate": 3.5},
]


def _in_period(value: Any, period: Optional[str]) -> bool:
    """Cocokkan tanggal dengan periode: YYYY-MM (bulan), YYYY-Qn (kuartal), YYYY (tahun).
    G3 D4-DATE-01 — timestamp (Z/+00/+07/naif=UTC) dikonversi ke tanggal WIB dulu; date-only apa adanya."""
    if not period:
        return True
    from services.analytics_time import to_wib_date
    v = to_wib_date(value) or ""
    if len(v) < 7:
        return False
    ym, yr = v[:7], v[:4]
    p = str(period).upper()
    if "-Q" in p:
        try:
            py, q = p.split("-Q")
            q = int(q)
            months = [f"{py}-{m:02d}" for m in range((q - 1) * 3 + 1, (q - 1) * 3 + 4)]
            return ym in months
        except Exception:
            return False
    if len(p) == 4:
        return yr == p
    return ym == p[:7]


def _period_contains(requested: str, month_period: str) -> bool:
    """Apakah target bulanan (YYYY-MM) termasuk dalam periode yang diminta."""
    if not month_period:
        return False
    return _in_period(f"{month_period}-01", requested)


def _expand_periods(period_type: str, anchor: str, count: int) -> List[str]:
    """Daftar `count` periode terakhir (termasuk anchor) untuk tren komisi."""
    out: List[str] = []
    if period_type == "year":
        y = int(anchor[:4])
        out = [str(y - i) for i in range(count)]
    elif period_type == "quarter":
        py, q = anchor.upper().split("-Q")
        y, q = int(py), int(q)
        for _ in range(count):
            out.append(f"{y}-Q{q}")
            q -= 1
            if q < 1:
                q = 4
                y -= 1
    else:  # month
        y, m = int(anchor[:4]), int(anchor[5:7])
        for _ in range(count):
            out.append(f"{y}-{m:02d}")
            m -= 1
            if m < 1:
                m = 12
                y -= 1
    return out


def pick_tier_rate(tiers: List[Dict[str, Any]], achievement: float) -> float:
    rate = 0.0
    best = -1.0
    for t in (tiers or DEFAULT_TIERS):
        mn = float(t.get("min_achievement", 0) or 0)
        if achievement + 1e-9 >= mn and mn >= best:
            best = mn
            rate = float(t.get("rate", 0) or 0)
    return rate


async def sales_kpi(sales_id: str, period: Optional[str] = None, entity_id: Optional[str] = None, *,
                    piutang: Optional[List[Dict[str, Any]]] = None,
                    posisi: Optional[Dict[str, Any]] = None, pembaca: Optional[PembacaBayar] = None) -> Dict[str, Any]:
    """KPI salesperson untuk periode (YYYY-MM) atau seluruh waktu bila period kosong. `piutang` = baris
    `ar_aging_service.piutang_per_pesanan(entity_id)` yang sudah dihitung pemanggil (papan peringkat: sekali per PT).
    `posisi` = KPI sales & PT yang sama untuk periode lain: piutang dan status kredit adalah posisi HARI INI, jadi
    disalin, tidak dihitung ulang per bulan (grafik 6 bulan). `pembaca` = pembaca baris bayar sales & PT yang sama."""
    cust_filter: Dict[str, Any] = {"assigned_sales_id": sales_id}
    if entity_id and entity_id != "all":
        cust_filter["entity_id"] = entity_id
    # 08-DP-C5 (G2-B T1, `02_STANDAR.md` §5 D4) — kursor tanpa batas (dulu 2.000 pelanggan / 8.000 pesanan, sisanya hilang).
    customers = [c async for c in db.customers.find(cust_filter, {"_id": 0})]
    cust_ids = [c["id"] for c in customers]

    # G2-B (KB-0, 11-D-05) — SATU pemilik angka dengan mesin komisi dan Capaian: pesanan & uang masuk dibagi menurut
    # porsi potret atribusi (`komisi_kb0.Atribusi`). Bulan beraturan lama (final sebelum paket KB-0): seperti dulu —
    # semua pesanan pelanggan milik sales ini, penuh, tanpa co-sales. Pelanggan & status kredit tetap per pelanggan yang
    # dipegang sales ini; piutang per pesanan (PLG-T9, di bawah).
    oq: Dict[str, Any] = await kb0.kueri_pesanan_sales(sales_id, cust_ids)   # PLG-T8 — + toko yang pernah dipegang
    if entity_id and entity_id != "all":
        oq["entity_id"] = entity_id   # SO entitas lain dari pelanggan yang sama tidak ikut dihitung
    oq = {"$and": [oq, kb0.saring_periode(period)]}   # G5-D — hanya pesanan yang bisa menyumbang angka periode ini
    total_sales = 0.0
    total_collected = 0.0
    orders_count = 0
    pembaca = pembaca or PembacaBayar(sales_id, entity_id)   # G2-B (KB-0, 11-D-26/D-27) — satu daftar jenis uang & satu pembaca bulan
    atribusi = kb0.Atribusi(sales_id, cust_ids)
    # G5-D — dibaca per kelompok: satu sales bisa memegang puluhan ribu pesanan (dulu semuanya di memori sekaligus, 1,5 GB).
    async for kelompok in per_kelompok(db.sales_orders.find(oq, {"_id": 0})):
        live_orders = [o for o in kelompok if o.get("status") not in DEAD_STATUSES]
        await atribusi.muat(live_orders)   # PLG-T8 (KP-2) — pemilik toko pada tanggal pesanan
        for o in live_orders:
            ent_o = o.get("entity_id") or ""
            # versi lama KPI: semua pesanan toko yang dipegang sales ini PADA TANGGAL pesanan, penuh (tanpa tim/porsi)
            bobot = {kb0.VERSI_LAMA: 1.0 if atribusi.milik_saat_pesanan(o) else 0.0, kb0.VERSI_KB0: await atribusi.kb0(o)}
            if max(bobot.values()) <= 0:
                continue
            if _in_period(o.get("created_at"), period):
                w = bobot[await pembaca.versi_of(ent_o, kb0.bulan_lama({"created_at": o.get("created_at")}))]
                if w > 0:
                    total_sales += _order_grand_total(o) * w
                    orders_count += 1
            for v, jumlah in (await kb0.bayar_per_versi(pembaca, o.get("payments") or [], ent_o, period)).items():
                total_collected += jumlah * bobot[v]

    # PLG-T9 (KP-6) — piutang, tercatat, & lewat tempo (≥ 1 hari, definisi layar Piutang) = bagian sales ini atas
    # piutang PER PESANAN (`piutang_per_pesanan`: rumus `aging_report`, porsi potret / rantai bertanggal) posisi hari
    # ini: toko yang sudah pindah tetap menyumbang piutang pesanan lamanya ke sales pembuatnya. Status kredit
    # (diblokir/peringatan) tetap posisi hari ini atas toko yang KINI dipegang.
    from core_utils import from_cents
    from services import atribusi_sales as _atr
    if posisi:
        ar, ledger, overdue = posisi["ar_outstanding"], posisi["ar_ledger"], posisi["overdue_amount"]
        blocked, warning = posisi["blocked_customers"], posisi["warning_customers"]
    else:
        if piutang is None:
            from services.ar_aging_service import piutang_per_pesanan
            piutang = await piutang_per_pesanan(entity_id, sales_id=sales_id)   # hanya pesanan yang mungkin miliknya
        bagian = _atr.per_sales(_atr.porsi_piutang(piutang)).get(sales_id) or dict.fromkeys(_atr.KUNCI_PIUTANG, 0)
        ar, overdue, ledger = (from_cents(bagian[k]) for k in ("outstanding", "overdue", "ar_ledger"))
        blocked = warning = 0
        from services.customer_service import siapkan_kredit
        kc = await siapkan_kredit(customers, entity_id, periksa=False)   # KF-T7/CR-T1, G5-D — profil & saldo tersimpan massal
    for c in ([] if posisi else customers):
        cc = await compute_customer_credit(c, entity_id, cache=kc)
        if cc["status"] == "blocked":
            blocked += 1
        elif cc["status"] == "warning":
            warning += 1

    from services.customer_activity import pelanggan_baru, rentang_periode
    # PLG-T9 (KP-3) — pelanggan baru = toko yang BELANJA PERTAMA-nya dalam periode, untuk sales pesanan pertama itu
    new_customers = (await pelanggan_baru(entity_id, *rentang_periode(period))).get(sales_id, 0)
    aov = total_sales / orders_count if orders_count else 0
    collection_rate = (total_collected / total_sales) if total_sales else 0
    return {
        "sales_id": sales_id,
        "period": period or "all",
        "total_sales": round(total_sales, 2),
        "total_collected": round(total_collected, 2),
        "collection_rate": round(collection_rate, 4),
        "ar_outstanding": round(ar, 2),
        "ar_ledger": round(ledger, 2),
        "exposure": round(ar - ledger, 2),
        "overdue_amount": round(overdue, 2),
        "customers_count": len(customers),
        "new_customers": new_customers,
        "blocked_customers": blocked,
        "warning_customers": warning,
        "orders_count": orders_count,
        "avg_order_value": round(aov, 2),
    }


async def _targets_in_scope(sales_id: str, entity_id: Optional[str]) -> List[Dict[str, Any]]:
    """G3 D4-SALES-01 — target milik entitas yang diminta; target lama tanpa entity_id hanya
    berlaku untuk entitas induk sales tersebut (tidak dipinjam entitas lain)."""
    targets = await db.sales_targets.find({"sales_id": sales_id}, {"_id": 0}).to_list(400)
    if not entity_id or entity_id == "all":
        return targets
    home = (await db.users.find_one({"id": sales_id}, {"_id": 0, "entity_id": 1}) or {}).get("entity_id")
    return [t for t in targets if t.get("entity_id") == entity_id
            or (not t.get("entity_id") and home == entity_id)]


async def _target_collection_for(sales_id: str, period: str, entity_id: Optional[str] = None) -> float:
    """Agregasi target_collection bulanan yang termasuk dalam periode (bulan/kuartal/tahun)."""
    targets = await _targets_in_scope(sales_id, entity_id)
    total = 0.0
    for t in targets:
        if _period_contains(period, t.get("period", "")):
            total += float(t.get("target_collection_amount") or t.get("target_sales_amount") or 0)
    return total


async def _target_sales_for(sales_id: str, period: str, entity_id: Optional[str] = None) -> float:
    """Target PENJUALAN (omzet) dalam periode — terpisah dari target penagihan."""
    targets = await _targets_in_scope(sales_id, entity_id)
    return sum(float(t.get("target_sales_amount") or 0) for t in targets if _period_contains(period, t.get("period", "")))


async def _scheme_for(sales_id: str, period: str) -> Dict[str, Any]:
    """Skema insentif: exact period -> skema terbaru sales -> default tiers."""
    scheme = safe_doc(await db.sales_incentives.find_one({"sales_id": sales_id, "period": period}, {"_id": 0}))
    if not scheme:
        scheme = safe_doc(await db.sales_incentives.find_one(
            {"sales_id": sales_id}, {"_id": 0}, sort=[("period", -1)])) or {}
    return scheme


async def compute_commission(sales_id: str, period: str, entity_id: Optional[str] = None, *,
                             sumber_aturan: Optional[Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]] = None,
                             kpi: Optional[Dict[str, Any]] = None,
                             pembaca: Optional[PembacaBayar] = None) -> Dict[str, Any]:
    """Dispatcher strategi komisi (EPIC4). `pembaca` = lihat `sales_kpi`. `kpi` = hasil `sales_kpi` periode & PT yang sama bila pemanggil sudah
    menghitungnya (papan beranda). Mode dari settings.commission.strategy:
      - per_sku (default v2): per-SKU, 3 faktor, margin-aware, on-collection.
      - achievement_tiered (arsip): basis pencairan × tier capaian target (lama).
    KA-8 — `sumber_aturan` (simulasi) menggantikan potret baris pada strategi per_sku; strategi arsip mengabaikannya.
    """
    settings = await get_effective_settings(entity_id if entity_id and entity_id != "all" else None)
    strategy = (settings.get("commission") or {}).get("strategy", "per_sku")
    if strategy == "achievement_tiered":
        return await _compute_commission_tiered(sales_id, period, entity_id, kpi=kpi)
    bulan = bulan_periode(period)
    # KA-6 — triwulan/tahun yang salah satu bulannya berpengali capaian menyala (aturan bulan itu) = Σ per bulan
    if bulan and await capaian_aktif(entity_id, bulan):
        return await _jumlah_bulanan(sales_id, period, entity_id, settings, bulan, sumber_aturan=sumber_aturan)
    return await _compute_commission_per_sku(sales_id, period, entity_id, settings, sumber_aturan=sumber_aturan, kpi=kpi,
                                             pembaca=pembaca)


async def boleh_lihat_komisi_sales(actor: Dict[str, Any], sales_id: str) -> bool:
    """Aturan satu pintu: komisi sales `sales_id` boleh dilihat `actor` bila itu dirinya, atau (cakupan data terbatas) anggota
    timnya, atau (cakupan penuh) ia memegang izin `order.view_sales_kpi` (PR-T4 / KN-E38)."""
    from dependencies import has_permission
    from services.data_scope import own_scoped, owner_ids
    if sales_id and sales_id == actor.get("id"):
        return True
    if own_scoped(actor):
        return sales_id in (await owner_ids(actor) or [])
    return bool(sales_id) and await has_permission(actor, "order", "view_sales_kpi")


TANDA_SIMULASI = {
    "strategi_berjenjang": "Draf tidak berpengaruh: PT ini memakai cara hitung berjenjang.",
    "tanpa_komisi_otomatis": "Komisi otomatis tidak dibayar di PT ini.",
}


async def simulate_commission(sales_id: str, period: str, entity_id: str, draft_rates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """KA-8 — simulasi "coba dulu" (keputusan R18, tinjauan akhir I3). Dua kolom pembanding SAMA-SAMA mengabaikan potret
    pesanan, jadi selisihnya murni efek draf:
      * `sekarang` ("Aturan sekarang") — tiap baris dihitung dari aturan SEKARANG (`aturan_dari_sekarang` atas indeks
        tarif tersimpan + aturan PT saat ini);
      * `dengan_perubahan` — sama, atas indeks tarif + draf (`indeks_dengan_draf`) dengan aturan PT yang sama.
    `komisi_menurut_potret` = hasil mesin biasa (aturan saat pesanan dibuat) — angka yang akan dibayar, untuk baris info.
    `tanda` = `[{kode, pesan}]`: strategi arsip berjenjang (draf tidak berpengaruh) dan mode gaji `sheet`/`off` (komisi
    otomatis tidak dibayar). Tidak menulis apa pun. `draft_rates` = `[{template_id|product_id|category, per_unit_amount,
    margin_cap_pct?}]`; draf tidak sah → `HTTPException` 400."""
    from services.commission_rate_service import indeks_dengan_draf
    from services.commission_rules import aturan_dari_sekarang, aturan_pt, muat_indeks_tarif
    from services.incentive_payroll import TANPA_MESIN, mode_pt
    ent = entity_id or ""
    pt = await aturan_pt(entity_id)

    def _sumber(indeks: Dict[str, Any]):
        cache: Dict[Any, Any] = {("indeks", ent): indeks, ("pt", ent): pt}

        async def _aturan(line: Dict[str, Any]) -> Dict[str, Any]:
            return await aturan_dari_sekarang(line, entity_id, cache, sumber="simulasi")
        return _aturan

    menurut_potret = await compute_commission(sales_id, period, entity_id)
    sekarang = await compute_commission(sales_id, period, entity_id, sumber_aturan=_sumber(await muat_indeks_tarif(entity_id)))
    dengan = await compute_commission(sales_id, period, entity_id,
                                      sumber_aturan=_sumber(await indeks_dengan_draf(entity_id, draft_rates)))
    tanda = []
    if menurut_potret.get("strategy") == "achievement_tiered":
        tanda.append({"kode": "strategi_berjenjang", "pesan": TANDA_SIMULASI["strategi_berjenjang"]})
    if await mode_pt(entity_id) in TANPA_MESIN:
        tanda.append({"kode": "tanpa_komisi_otomatis", "pesan": TANDA_SIMULASI["tanpa_komisi_otomatis"]})
    return {"sekarang": sekarang, "dengan_perubahan": dengan,
            "komisi_menurut_potret": round(float(menurut_potret.get("total_incentive") or 0), 2),
            "tanda": tanda, "catatan": CATATAN_SIMULASI}


async def _jumlah_bulanan(sales_id: str, period: str, entity_id: Optional[str], settings: Dict[str, Any],
                          bulan: List[str], *, sumber_aturan: Optional[Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]] = None
                          ) -> Dict[str, Any]:
    """KA-6 (Review Focus 3) — triwulan/tahun berpengali capaian: komisi = Σ hasil `_compute_commission_per_sku` tiap
    bulan, masing-masing dengan pengali capaian bulannya; rincian digabung (baris dengan faktor sama dijumlah, pengali
    capaian berbeda = baris berbeda). `projection_full` = SATU lintasan mesin atas seluruh periode (tiap pesanan yang
    ikut dihitung sekali, seperti mesin lama) dengan pengali capaian bulan TERAKHIR periode itu; angka ringkasan
    (pencairan, target, KPI) dari lintasan yang sama."""
    hasil = [await _compute_commission_per_sku(sales_id, m, entity_id, settings, sumber_aturan=sumber_aturan)
             for m in bulan]
    akhir = hasil[-1]["achievement_multiplier"]
    utuh = await _compute_commission_per_sku(sales_id, period, entity_id, settings, sumber_aturan=sumber_aturan,
                                             capaian_tetap=(akhir["factor"], akhir["info"]))
    gabung: Dict[tuple, Dict[str, Any]] = {}
    for h in hasil:
        for r in h["breakdown"]:
            key = tuple((k, r[k]) for k in sorted(r) if k not in ("qty_base", "commission"))
            g = gabung.setdefault(key, {**r, "qty_base": 0.0, "commission": 0.0})
            g["qty_base"] += r["qty_base"]
            g["commission"] += r["commission"]
    rows = sorted(gabung.values(), key=lambda x: x["commission"], reverse=True)
    for r in rows:
        r["qty_base"], r["commission"] = round(r["qty_base"], 2), round(r["commission"], 2)
    total = round(sum(h["total_incentive"] for h in hasil), 2)
    per_bulan = [{"period": m, **h["achievement_multiplier"]} for m, h in zip(bulan, hasil)]
    return {
        **utuh,
        "commission": total,
        "total_incentive": total,
        # BTP-5 — Σ mentah per bulan; saldo masuk = saldo bulan pertama, saldo keluar = saldo bulan terakhir
        "commission_raw": round(sum(h["commission_raw"] for h in hasil), 2),
        "carry_in": hasil[0]["carry_in"],
        "carry_out": hasil[-1]["carry_out"],
        "breakdown": rows,
        "achievement_multiplier": {"factor": None, "info": {"aktif": True, "basis": None, "capaian_pct": None,
                                                            "sumber_jenjang": None, "alasan": "per_bulan"},
                                   "per_bulan": per_bulan},
    }


async def _compute_commission_tiered(sales_id: str, period: str, entity_id: Optional[str] = None, *,
                                     kpi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """ARSIP — Komisi = basis PENCAIRAN (tertagih) x rate tiered capaian target (S36) + bonus."""
    kpi = kpi or await sales_kpi(sales_id, period, entity_id)
    scheme = await _scheme_for(sales_id, period)
    basis = scheme.get("basis", "collection")
    base_amount = kpi["total_collected"] if basis != "sales" else kpi["total_sales"]
    target_collection = await _target_collection_for(sales_id, period, entity_id)
    achievement = (base_amount / target_collection * 100) if target_collection else 0
    tiers = scheme.get("tiers") or DEFAULT_TIERS
    rate = pick_tier_rate(tiers, achievement)
    commission = base_amount * rate / 100
    bonus_new = float(scheme.get("bonus_new_customer", 0) or 0) * kpi["new_customers"]
    total = commission + bonus_new
    return {
        "sales_id": sales_id,
        "period": period,
        "strategy": "achievement_tiered",
        "basis": basis,
        "base_amount": round(base_amount, 2),
        "target_amount": round(target_collection, 2),
        "achievement_pct": round(achievement, 2),
        "applied_rate": rate,
        "commission": round(commission, 2),
        "bonus_new_customer": round(bonus_new, 2),
        "total_incentive": round(total, 2),
        "breakdown": [],
        "projection_full": round(total, 2),
        "kpi": kpi,
        "versi_aturan": kb0.VERSI_KINI,
    }


async def _load_incentive_rates(entity_id: Optional[str]) -> Dict[str, Dict[str, Any]]:
    """Map category -> rate doc. Prioritas entity spesifik, fallback 'all'.

    KA-5 — mesin komisi tidak memakainya lagi (tarif lewat potret baris / `commission_rules.aturan_baris`); tetap untuk
    pemanggil lama dan uji KA-2."""
    rows = await db.incentive_rates.find({"status": "active"}, {"_id": 0}).to_list(1000)
    # KA-2 — baris artikel/varian memotret kategori katalog; jangan menimpa tarif kategori (mesin lama hanya per kategori).
    rows = [r for r in rows if not (r.get("template_id") or r.get("product_id"))]
    by_cat: Dict[str, Dict[str, Any]] = {}
    ent = entity_id if entity_id and entity_id != "all" else None
    for r in rows:
        if r.get("entity_id") == "all":
            by_cat.setdefault(r["category"], r)
    for r in rows:  # entity spesifik menimpa 'all'
        if ent and r.get("entity_id") == ent:
            by_cat[r["category"]] = r
    return by_cat


_discount_factor = faktor_diskon   # KA-3 — rumus pindah ke commission_rules; nama lama tetap untuk pemanggil lama

_TINGKAT_TARIF = {"artikel": "Tarif artikel", "varian": "Tarif varian", "kategori": "Tarif kategori"}
_LINGKUP_TARIF = {"pt": "PT ini", "semua_pt": "Semua PT"}


def _asal_tarif(tarif: Dict[str, Any]) -> str:
    """KA-5 — teks asal tarif di rincian: "Tarif artikel (PT ini)", "Tarif kategori (Semua PT)", dst."""
    dasar = _TINGKAT_TARIF.get(tarif.get("asal_tingkat") or "", "Tarif")
    lingkup = _LINGKUP_TARIF.get(tarif.get("asal_lingkup") or "")
    return f"{dasar} ({lingkup})" if lingkup else dasar


def _persen_teks(n: float) -> str:
    return f"{round(float(n), 2):.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _label_rincian(alasan: str, selisih: set) -> str:
    """KA-5 — label alasan harga satu baris rincian gabungan. Baris pita yang menggabung selisih berbeda (pita sama)
    menulis rentangnya, mis. "2–2,5% di bawah harga acuan"."""
    if alasan == "pita" and len(selisih) > 1:
        return ALASAN_LABEL["pita"].format(selisih=f"{_persen_teks(min(selisih))}–{_persen_teks(max(selisih))}")
    return label_alasan(alasan, next(iter(selisih), None))


# ── BTP-5 (A1-6) — komisi pesanan batal sesudah bayar / tutup sisa ──────────────────────────────────────────────────
def _bertitipan(o: Dict[str, Any]) -> bool:
    """Uang muka pesanan sudah dipindah ke titipan pelanggan (`ar_receipt_service.pindah_uang_muka_ke_titipan`)."""
    return bool((o.get("advance_to_deposit") or {}).get("deposit_done"))


def _ikut_komisi(o: Dict[str, Any]) -> bool:
    """Pesanan hidup, atau pesanan mati (batal/kedaluwarsa) yang uang mukanya sudah dipindah ke titipan: bulan bayar
    yang sudah final sebelum pembatalan tetap berkomisi dan bulan pembatalan berkoreksi negatif (R16,
    `_bagian_peristiwa`).
    Pesanan mati tanpa penanda itu (batal sebelum ada uang, atau batal lama sebelum S3) tetap dikecualikan seperti
    dulu."""
    return o.get("status") not in DEAD_STATUSES or _bertitipan(o)


def _qty_dasar(line: Dict[str, Any]) -> float:
    return float(line.get("base_quantity", line.get("quantity", 0)) or 0)


def _dasar_komisi(o: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], float, bool]:
    """`(baris, nilai tagihan, ditutup_sisa)` dasar komisi pesanan.

    Pesanan ber-`closed_short` (tutup sisa, BTP-4): dasar ASLI sebelum ditutup (`closed_short.commission_basis`) —
    dipakai untuk bayar bulan yang final sebelum tutup sisa dan sisi asli koreksinya (R16), supaya bulan itu dihitung
    ulang persis sama: `grand_total` asli, dan per baris
    (urutan baris asli) jumlah dasar, jumlah jual, harga, diskon, dan nilai baris asli — baris yang masih ada di `items`
    dipulihkan dari `commission_basis.items[]` (bentuk lama tanpa rincian baris: diskalakan dari baris sekarang menurut
    jumlah dasar), baris yang terkirim 0 diambil utuh dari `closed_lines[]`. Pesanan lain: `items` + nilai tagihan."""
    dasar = (o.get("closed_short") or {}).get("commission_basis") or {}
    if not dasar:
        return o.get("items") or [], _order_grand_total(o), False
    kini = {it.get("product_id"): it for it in o.get("items") or []}
    keluar = {it.get("product_id"): it for it in o.get("closed_lines") or []}
    baris: List[Dict[str, Any]] = []
    for d in dasar.get("items") or []:
        pid = d.get("product_id")
        if pid in kini:
            it = kini[pid]
            asli = float(d.get("base_quantity") or 0)
            skala = asli / _qty_dasar(it) if _qty_dasar(it) > 0 else 0.0
            n = {**it, "base_quantity": asli,
                 "quantity": d.get("quantity", it.get("quantity_ordered_original",
                                                     float(it.get("quantity") or 0) * skala)),
                 "line_total": d.get("line_total", float(it.get("line_total") or 0) * skala)}
            for k in ("price", "discount_percent"):
                if k in d:
                    n[k] = d[k]
            baris.append(n)
        elif pid in keluar:
            baris.append(keluar[pid])
    return baris, float(dasar.get("grand_total") or 0) or _order_grand_total(o), True


def _peristiwa(o: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """BTP-5 (R16) — `(kode koreksi, waktu peristiwa)` pesanan yang ditutup sisanya atau batal sesudah bayar; `None` =
    pesanan biasa. Waktu: tutup sisa = `closed_short.at`; batal = `cancelled_at` (dicap saat status berubah, inti
    pembatalan), cadangan `advance_to_deposit.at` (pesanan kedaluwarsa tidak punya cap waktu batal; penanda diklaim
    tepat sesudah status berubah) lalu `advance_to_deposit.done_at` (bisa jauh sesudahnya bila pemindahan titipan
    diulang). Baris bayar `moved_to_deposit` hanya penanda bahwa peristiwanya terjadi, nominalnya tidak dipakai."""
    cs = o.get("closed_short")
    if cs:
        return KOREKSI_TUTUP_SISA, str(cs.get("at") or "")
    if o.get("status") in DEAD_STATUSES and _bertitipan(o):
        atd = o.get("advance_to_deposit") or {}
        return KOREKSI_BATAL, str(o.get("cancelled_at") or atd.get("at") or atd.get("done_at") or "")
    return None


def _jepit(x: float, batas: float) -> float:
    return max(0.0, min(x, batas))


async def _bagian_peristiwa(o: Dict[str, Any], kode: str, waktu: str, period: str,
                            nilai_final: Callable[[str, str, str], Awaitable[bool]],
                            pembaca: Optional[PembacaBayar] = None, bobot: Optional[Dict[int, float]] = None
                            ) -> Tuple[List[Tuple[Optional[str], List[Dict[str, Any]], float, Optional[float]]], float]:
    """BTP-5 (keputusan pemilik A1-6, ruling R16) — bagian hitungan pesanan ber-peristiwa (batal sesudah bayar / tutup
    sisa) dalam `period`: `([(jenis, baris, fraksi)], Σ bayar dalam periode)`; jenis `None` = komisi biasa, `"asli"` /
    `"baru"` = dua sisi baris koreksi.

    Tiap baris bayar (selain penanda `moved_to_deposit`) dinilai menurut BULANNYA: final sebelum peristiwa
    (`commission_rules.penilai_final`) → dihitung dengan dasar ASLI (bulan itu tidak berubah); belum final → dengan
    dasar SESUDAH peristiwa (batal: tidak ada; tutup sisa: baris sekarang & nilai tagihan baru). Koreksi di periode yang
    memuat waktu peristiwa = −(komisi dasar asli − komisi dasar baru) atas bayar bulan-bulan yang final sebelum
    peristiwa. Nilai tagihan baru adalah satu kapasitas: dipakai lebih dulu oleh bayar bulan final, sisanya oleh bayar
    bulan belum final urut periode — total komisi pesanan = komisi barang terkirim yang terbayar, tanpa dobel.
    G2-B (KB-0) — bulan & ikut-tidaknya tiap baris bayar dari `pembaca` (`komisi_kb0.PembacaBayar`: jenis uang dibayar
    klien dan bulan bayar per versi aturan bulan itu). Perbaikan putaran 1 (b1-I1) — tiap bagian dibagi per VERSI aturan
    bulan bayarnya dan berbobot atribusi versi itu (`bobot`): koreksi menarik komisi dengan bobot yang dulu dipakai
    membayarnya. Elemen ke-4 = bobot (None bila `bobot` tidak diberikan)."""
    lines_asli, gt_asli, _ = _dasar_komisi(o)
    ditutup = kode == KOREKSI_TUTUP_SISA
    lines_baru = (o.get("items") or []) if ditutup else []
    gt_baru = _order_grand_total(o) if ditutup else 0.0
    ent = o.get("entity_id") or ""
    awal = bulan_awal_periode(period)
    f_semua: Dict[int, float] = {}
    f_periode: Dict[int, float] = {}
    n_periode: Dict[int, float] = {}
    n_sebelum = 0.0
    for p in o.get("payments") or []:
        if p.get("moved_to_deposit"):
            continue
        if pembaca is None:   # pemanggil lama: pembaca bulan bayar lama, semua baris
            bulan, dalam = kb0.bulan_lama(p), _in_period(p.get("created_at") or p.get("date"), period)
            versi = kb0.VERSI_LAMA
        else:
            bulan, versi, ikut = await pembaca.baca(p, ent)
            if not ikut:
                continue
            dalam = kb0.bulan_dalam(bulan, period)
        jumlah = float(p.get("amount", 0) or 0)
        if await nilai_final(ent, bulan, waktu):
            f_semua[versi] = f_semua.get(versi, 0.0) + jumlah
            if dalam:
                f_periode[versi] = f_periode.get(versi, 0.0) + jumlah
        elif dalam:
            n_periode[versi] = n_periode.get(versi, 0.0) + jumlah
        elif awal and bulan and bulan < awal:
            n_sebelum += jumlah
    bagian: List[Tuple[Optional[str], List[Dict[str, Any]], float, Optional[float]]] = []

    def _tambah(jenis: Optional[str], lines: List[Dict[str, Any]], fraksi: float, per_versi: Dict[int, float]):
        for v, x in _per_versi(fraksi, per_versi):
            bagian.append((jenis, lines, x, bobot[v] if bobot is not None else None))

    fp, fs, np_ = sum(f_periode.values()), sum(f_semua.values()), sum(n_periode.values())
    if fp and gt_asli > 0:
        _tambah(None, lines_asli, min(fp / gt_asli, 1.0), f_periode)
    if np_ and gt_baru > 0:
        dipakai = fs + n_sebelum
        efektif = _jepit(dipakai + np_, gt_baru) - _jepit(dipakai, gt_baru)
        if efektif:
            _tambah(None, lines_baru, efektif / gt_baru, n_periode)
    if fs and gt_asli > 0 and _in_period(waktu, period):
        _tambah("asli", lines_asli, min(fs / gt_asli, 1.0), f_semua)
        if gt_baru > 0:
            _tambah("baru", lines_baru, _jepit(fs, gt_baru) / gt_baru, f_semua)
    return bagian, fp + np_


def _per_versi(fraksi: float, per_versi: Dict[int, float]) -> List[Tuple[int, float]]:
    """Bagi `fraksi` (dari Σ semua versi) ke tiap versi aturan menurut porsi jumlahnya — `[(versi, fraksi versi)]`."""
    total = sum(per_versi.values())
    if not total:
        return []
    return [(v, fraksi * x / total) for v, x in sorted(per_versi.items()) if x]


# ── G2-B (KB-0, 11-D-15/D-16; keputusan pemilik M29 a) — retur jual: barang kembali dipotong di bulan retur ─────────
#: Perbaikan putaran 1 (b1-I2) — dinilai PER BARIS nota kredit: hanya baris yang barangnya KEMBALI ke stok perusahaan dan
#: tidak ditukar yang memotong qty komisi — penyelesaian utuh `refund` / `store_credit`, atau baris per roll berhasil
#: `refund` / `store_credit` (`return_roll_settlement_service.OUTCOMES`). Tidak memotong: nego / diskon / cutloss (barang
#: tetap di pelanggan — nota kreditnya cukup bukan uang dibayar), tukar barang (pesanan penggantinya tidak berkomisi —
#: komisi sekali), tolak.
_HASIL_BARANG_KEMBALI = ("refund", "store_credit")


async def _retur_pesanan(order_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """`{order_id: [peristiwa retur urut waktu]}` — tiap nota kredit retur hidup yang punya baris barang kembali:
    `{"t": waktu nota, "qty": {product_id: qty dasar}, "gross": bagian nilai nota untuk baris itu}`. Dua kueri per
    proses hitung."""
    if not order_ids:
        return {}
    notes = [cn async for cn in db.credit_notes.find(
        {"order_id": {"$in": list(order_ids)}, "return_id": {"$nin": [None, ""]},
         "status": {"$nin": ["void", "cancelled", "voided"]}},
        {"_id": 0, "order_id": 1, "return_id": 1, "lines": 1, "gross_amount": 1, "net_amount": 1, "created_at": 1,
         "outcome": 1, "settlement": 1})]
    if not notes:
        return {}
    rets = {r["id"]: r async for r in db.sales_returns.find(
        {"id": {"$in": list({cn["return_id"] for cn in notes})}}, {"_id": 0, "id": 1, "return_type": 1})}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for cn in notes:
        utuh = cn.get("outcome") if cn.get("outcome") != "per_roll" else ""
        # G6-C — "Ganti barang" adalah permintaan toko; yang menentukan hasil penyelesaiannya (per roll: per baris di bawah).
        if nota_tukar((rets.get(cn["return_id"]) or {}).get("return_type"), utuh):
            continue
        if utuh and (utuh not in _HASIL_BARANG_KEMBALI or cn.get("settlement") == "nego"):
            continue
        qty: Dict[str, float] = {}
        nilai_ikut = nilai_semua = 0.0
        for ln in cn.get("lines") or []:
            nilai = float(ln.get("line_total", 0) or 0)
            nilai_semua += nilai
            if (ln.get("outcome") or utuh) not in _HASIL_BARANG_KEMBALI or not ln.get("product_id"):
                continue
            q = float(ln.get("quantity", 0) or 0)
            if q <= 0:
                continue
            qty[ln["product_id"]] = qty.get(ln["product_id"], 0.0) + q
            nilai_ikut += nilai
        if not qty:
            continue
        gross = float(cn.get("gross_amount", 0) or 0)
        bagian = (nilai_ikut / nilai_semua) if nilai_semua > 0 else 1.0
        out.setdefault(cn["order_id"], []).append({"t": str(cn.get("created_at") or ""), "qty": qty,
                                                   "gross": round(gross * bagian, 2), "kode": KOREKSI_RETUR})
    for ev in out.values():
        ev.sort(key=lambda e: e["t"])
    return out


def _kurangi_retur(lines: List[Dict[str, Any]], qty: Dict[str, float]) -> List[Dict[str, Any]]:
    """Baris dasar komisi sesudah barang diretur: qty dasar tiap produk dikurangi (baris pertama dulu), jumlah jual &
    nilai baris diskalakan sama."""
    sisa = dict(qty)
    out: List[Dict[str, Any]] = []
    for ln in lines:
        pid, bq = ln.get("product_id"), _qty_dasar(ln)
        ambil = min(sisa.get(pid, 0.0), bq) if bq > 0 else 0.0
        if ambil <= 0:
            out.append(ln)
            continue
        sisa[pid] -= ambil
        skala = (bq - ambil) / bq
        out.append({**ln, "base_quantity": bq - ambil, "quantity": float(ln.get("quantity", bq) or 0) * skala,
                    "line_total": float(ln.get("line_total", 0) or 0) * skala})
    return out


async def _bagian_retur(o: Dict[str, Any], retur: List[Dict[str, Any]], period: str, pembaca: PembacaBayar,
                        bobot: Dict[int, float], *, tutup: Optional[str] = None
                        ) -> Tuple[List[Tuple[Optional[str], List[Dict[str, Any]], float, float, str]], float]:
    """G2-B (KB-0, M29 a) — bagian hitungan pesanan ber-retur (barang kembali) dalam `period`:
    `([(jenis, baris, fraksi, bobot, kode koreksi)], Σ bayar dihitung dalam periode)`.

    Dasar D0 = baris pesanan & nilai tagihan; Dj = sesudah peristiwa ke-j: retur (qty dikurangi, nilai tagihan − nilai
    nota baris barang kembali) atau — perbaikan putaran 1 (b1-I2) — tutup sisa (`tutup` = waktunya; D0 = dasar ASLI
    `_dasar_komisi`, sesudahnya baris & nilai tagihan sekarang dikurangi retur sebelumnya). Tiap baris bayar (urut waktu)
    dinilai menurut bulannya: versi aturan LAMA → dasar D0, fraksi seperti dulu (retur tidak dikenal). KB-0 → dasar Dk,
    k = jumlah peristiwa yang terjadi SEBELUM bulan bayar itu final (`PembacaBayar.final_sebelum`); nilai tagihan Dk satu
    kapasitas untuk Σ bayar sebelumnya (tanpa dobel). Koreksi di periode yang memuat peristiwa ke-j (bulan peristiwa
    beraturan KB-0) = −(komisi Dj−1 − komisi Dj) atas Σ bayar bulan-bulan yang final sebelum peristiwa itu, berkode
    `koreksi_retur` / `koreksi_tutup_sisa`; putaran 1 (b1-I1) — dibagi per versi bulan bayarnya dan berbobot atribusi
    versi itu (komisi ditarik dengan bobot yang dulu membayarnya)."""
    ent = o.get("entity_id") or ""
    peristiwa = list(retur)
    if tutup:
        l0, g0, _ = _dasar_komisi(o)
        peristiwa.append({"t": str(tutup), "tutup": True, "kode": KOREKSI_TUTUP_SISA})
        peristiwa.sort(key=lambda e: e["t"])
    else:
        l0, g0 = o.get("items") or [], _order_grand_total(o)
    dasar: List[Tuple[List[Dict[str, Any]], float]] = [(l0, g0)]
    for j, e in enumerate(peristiwa):
        lines, gt = dasar[-1]
        if e.get("tutup"):   # baris & nilai tagihan sesudah tutup sisa, dikurangi retur yang terjadi sebelumnya
            lines, gt = o.get("items") or [], _order_grand_total(o)
            for r in peristiwa[:j]:
                lines, gt = _kurangi_retur(lines, r["qty"]), gt - r["gross"]
            dasar.append((lines, max(gt, 0.0)))
        else:
            dasar.append((_kurangi_retur(lines, e["qty"]), max(gt - e["gross"], 0.0)))

    def _waktu(p: Dict[str, Any]) -> str:
        return str(p.get("recorded_at") or p.get("created_at") or p.get("date") or "")

    kumpul: Dict[Tuple[int, int], float] = {}
    sebelum_final: List[Dict[int, float]] = [{} for _ in range(len(peristiwa) + 1)]
    dipakai, dalam_periode = 0.0, 0.0
    for p in sorted(o.get("payments") or [], key=_waktu):
        if p.get("moved_to_deposit"):
            continue
        bln, v, ikut = await pembaca.baca(p, ent)
        if not ikut:
            continue
        jumlah = float(p.get("amount", 0) or 0)
        final_j = [await pembaca.final_sebelum(ent, bln, e["t"]) for e in peristiwa]
        if v == kb0.VERSI_LAMA and not tutup:
            k, efektif = 0, jumlah
        else:
            k = next((j for j, f in enumerate(final_j) if f), len(peristiwa))
            batas = dasar[k][1]
            efektif = _jepit(dipakai + jumlah, batas) - _jepit(dipakai, batas)
        for j, f in enumerate(final_j, 1):
            if f:
                sebelum_final[j][v] = sebelum_final[j].get(v, 0.0) + jumlah
        dipakai += jumlah
        if kb0.bulan_dalam(bln, period):
            dalam_periode += jumlah
            kumpul[(k, v)] = kumpul.get((k, v), 0.0) + efektif
    bagian: List[Tuple[Optional[str], List[Dict[str, Any]], float, float, str]] = []
    lama = sum(x for (_k, v), x in kumpul.items() if v == kb0.VERSI_LAMA)
    for (k, v), efektif in sorted(kumpul.items()):
        lines, gt = dasar[k]
        if gt <= 0 or not efektif or bobot[v] <= 0:
            continue
        fraksi = (min(lama / gt, 1.0) * efektif / lama) if (v == kb0.VERSI_LAMA and not tutup) else efektif / gt
        bagian.append((None, lines, fraksi, bobot[v], ""))
    for j, e in enumerate(peristiwa, 1):
        bln = kb0._bulan(e["t"])
        jumlah_final = sum(sebelum_final[j].values())
        if not kb0.bulan_dalam(bln, period) or jumlah_final <= 0:
            continue
        if await pembaca.versi_of(ent, bln) == kb0.VERSI_LAMA:
            continue   # bulan peristiwa sudah final beraturan lama: tidak dibuka lagi
        (l_asli, g_asli), (l_baru, g_baru) = dasar[j - 1], dasar[j]
        for v, porsi in _per_versi(1.0, sebelum_final[j]):
            if bobot[v] <= 0:
                continue
            if g_asli > 0:
                bagian.append(("asli", l_asli, _jepit(jumlah_final, g_asli) / g_asli * porsi, bobot[v], e["kode"]))
            if g_baru > 0:
                bagian.append(("baru", l_baru, _jepit(jumlah_final, g_baru) / g_baru * porsi, bobot[v], e["kode"]))
    return bagian, dalam_periode


def _baris_saldo(kode: str, label: str, komisi: float) -> Dict[str, Any]:
    """Baris rincian saldo potongan (bukan artikel): kuncinya sama dengan baris artikel supaya layar & gabungan tetap
    jalan; Σ `commission` rincian = `total_incentive`."""
    return {"category": "", "sku": "", "name": label, "template_id": "", "qty_base": 0.0, "unit": "",
            "commission": round(komisi, 2), "rate": 0.0, "rate_origin": "", "price_factor": None,
            "price_reason": kode, "price_reason_label": label, "achievement_factor": None, "capped": False}


async def _compute_commission_per_sku(
    sales_id: str, period: str, entity_id: Optional[str], settings: Dict[str, Any], *,
    sumber_aturan: Optional[Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]] = None,
    capaian_tetap: Optional[Tuple[float, Dict[str, Any]]] = None, kpi: Optional[Dict[str, Any]] = None,
    pembaca: Optional[PembacaBayar] = None,
) -> Dict[str, Any]:
    """Engine per-SKU, margin-aware, on-collection (EPIC4) — aturan tiap baris dari potret pesanan (KA-5).

    Untuk tiap order, fraksi terbayar = Σpembayaran-dalam-periode / grand_total (≤1). Aturan baris = potret
    `items[].commission_rule` (aturan saat pesanan dibuat); baris tanpa potret memakai aturan PT saat ini lewat
    `commission_rules.aturan_baris` (hanya dibaca, tidak ditulis). `sumber_aturan` (simulasi) menggantikan keduanya.
    Komisi baris = `commission_rules.hitung_baris`: qty dasar terbayar × tarif × pengali harga × pengali capaian × bobot
    tim, dibatasi batas margin (margin_cap_pct% × margin baris terbayar) hanya bila HPP diketahui. Baris tanpa tarif
    (dipotret kosong atau ≤ 0) tidak berkomisi. `settings` tidak dibaca lagi (nilai PT ada di potret).
    KA-6 — pengali capaian = `commission_rules.pengali_capaian` (sekali per proses hitung, sama untuk semua baris),
    atau `capaian_tetap` `(faktor, info)` dari pemanggil (proyeksi triwulan/tahun, `_jumlah_bulanan`); hasil +
    `achievement_multiplier` `{factor, info}`.

    BTP-5 (keputusan pemilik A1-6, rancangan batal & tutup sisa §5.9, ruling R16) — komisi barang yang tidak jadi
    dikirim dipotong di BULAN PERISTIWA (batal / tutup sisa); bulan yang sudah FINAL sebelum peristiwa tidak berubah:
      * pesanan mati ikut dihitung hanya bila uang mukanya sudah dipindah ke titipan (`_ikut_komisi`); peristiwa &
        waktunya: `_peristiwa`;
      * tiap baris bayar dinilai menurut bulannya (`_bagian_peristiwa`): bulan final sebelum peristiwa
        (`commission_rules.penilai_final`) → dasar ASLI (`_dasar_komisi`); belum final → dasar sesudah peristiwa
        (batal: tidak berkomisi; tutup sisa: baris & nilai sekarang). Baris `moved_to_deposit` hanya penanda;
      * koreksi di periode yang memuat waktu peristiwa = −(komisi dasar asli − komisi dasar baru) atas bayar bulan-bulan
        final, per artikel per pesanan (`commission_rules.hitung_koreksi` untuk sisi asli: potret aturan yang sama,
        tidak dipotong nol), berkode `koreksi_batal` / `koreksi_tutup_sisa` (+ `order_id`, `order_number`, label);
      * per sales per PT: `total_incentive = max(0, commission_raw + carry_in)`, `carry_out = min(0, …)`; `carry_in` =
        `carry_out` bulan sebelumnya di `commission_carry_balances` (`commission_rules.saldo_potongan_awal`; ditulis
        saat bulan itu difinalkan — akrual/gaji, `catat_saldo_potongan`); "Semua PT" = jumlah per PT.
        Saldo tampil sebagai baris rincian `potongan_terbawa` / `potongan_dibawa` (Σ rincian = `total_incentive`).
    Pesanan tanpa `closed_short` dan tanpa `advance_to_deposit` dihitung persis seperti dulu.
    """
    kpi = kpi or await sales_kpi(sales_id, period, entity_id)
    cache: Dict[Any, Any] = {}   # indeks tarif, aturan PT, produk, artikel — sekali per proses hitung

    async def _aturan_sekarang(line: Dict[str, Any]) -> Dict[str, Any]:
        return await aturan_baris(line, entity_id, cache)

    ambil_aturan = sumber_aturan or _aturan_sekarang
    # KA-6 — pengali capaian target sales periode ini: dihitung SEKALI, dipakai semua baris.
    faktor_capaian, info_capaian = capaian_tetap or await pengali_capaian(entity_id, sales_id, period)
    wac_cache: Dict[str, float] = {}
    prod_cache: Dict[str, Dict[str, Any]] = {}
    ent_for_wac = entity_id if entity_id and entity_id != "all" else None

    async def _live_wac(pid: str) -> float:
        if pid not in wac_cache:
            w = await costing_service.wac_for_product(pid, entity_id=ent_for_wac)
            wac_cache[pid] = float(w.get("wac", 0) or 0)
        return wac_cache[pid]

    async def _hpp(pid: str) -> float:
        if pid not in prod_cache:
            prod_cache[pid] = await db.products.find_one({"id": pid}, {"_id": 0, "harga_pokok": 1}) or {}
        return float(prod_cache[pid].get("harga_pokok", 0) or 0)

    async def cost_for_line(line: Dict[str, Any], pid: str) -> tuple:
        """Cost-at-sale (P2-3). Prioritas: snapshot SO line -> live WAC -> harga_pokok -> unknown.

        Mengembalikan (cost_per_base_unit, cost_known). Bila tak diketahui, margin
        cap TIDAK diterapkan (hindari cap 'raksasa' diam-diam saat WAC=0/stok habis).
        """
        snap = float(line.get("unit_cost", 0) or 0)
        if snap > 0:
            return snap, True
        live = await _live_wac(pid)
        if live > 0:
            return live, True
        hpp = await _hpp(pid)
        if hpp > 0:
            return hpp, True
        return 0.0, False

    cust_filter: Dict[str, Any] = {"assigned_sales_id": sales_id}
    if entity_id and entity_id != "all":
        cust_filter["entity_id"] = entity_id
    # 08-DP-C5 (G2-B T1) — kursor tanpa batas (dulu 2.000 pelanggan / 8.000 pesanan per sales, sisanya hilang diam-diam).
    customers = [c async for c in db.customers.find(cust_filter, {"_id": 0, "id": 1})]
    cust_id_set = {c["id"] for c in customers}
    # F-4c — sertakan order ber-`sales_team` (join/group sales) walau customer-nya tak di-assign ke sales ini. G2-B (KB-0,
    # D-05/D-09) — + pesanan yang potret atribusinya / sales pesanannya sales ini (walk-in, pelanggan sudah pindah).
    order_filter: Dict[str, Any] = await kb0.kueri_pesanan_sales(sales_id, cust_id_set)   # PLG-T8 — + riwayat pemilik
    if entity_id and entity_id != "all":  # G3 D4-SALES-03 — basis komisi hanya SO entitas yang diminta
        order_filter["entity_id"] = entity_id
    # G5-D — pesanan periode ini + yang ditutup sisanya, bertitipan, atau pernah diretur (koreksinya bisa jatuh di sini)
    beretur = [i for i in await db.credit_notes.distinct("order_id", {"return_id": {"$nin": [None, ""]}}) if i]
    order_filter = {"$and": [order_filter, kb0.saring_periode(
        period, {"closed_short": {"$nin": [None, False, {}]}}, {"advance_to_deposit": {"$nin": [None, False, {}]}},
        {"id": {"$in": beretur}})]}
    orders = [o async for o in db.sales_orders.find(order_filter, {"_id": 0})]
    live = [o for o in orders if _ikut_komisi(o)]   # BTP-5 — + pesanan mati yang uang mukanya sudah jadi titipan
    from services import bs_penjualan as _bs   # BSK-T8 — Pesanan BS tidak berkomisi bila pengaturan PT-nya mati
    live = await _bs.buang_pesanan_bs(live)
    retur_map = await _retur_pesanan([o["id"] for o in live if o.get("id")])   # G2-B (KB-0, D-15) — retur jual

    breakdown: Dict[tuple, Dict[str, Any]] = {}
    total = 0.0
    projection_full = 0.0
    mentah_pt: Dict[str, float] = {}   # BTP-5 — komisi mentah per PT pesanan (saldo potongan per sales per PT)
    nilai_final = penilai_final(sales_id, entity_id)   # BTP-5 (R16) — bulan bayar sudah final sebelum peristiwa?
    pembaca = pembaca or PembacaBayar(sales_id, entity_id)   # G2-B (KB-0) — jenis uang & bulan bayar per versi aturan bulan
    atribusi = kb0.Atribusi(sales_id, cust_id_set)      # G2-B (KB-0, D-05/D-09) — porsi per versi aturan
    await atribusi.muat(live)                            # PLG-T8 (KP-2) — pemilik toko pada tanggal pesanan
    bulan_awal = bulan_awal_periode(period)

    for o in live:
        # F-4c — bobot atribusi insentif untuk sales_id pada order ini. G2-B (KB-0) — per VERSI aturan bulan bayar:
        #   lama → order ber-sales_team → split_pct anggota; selain itu → 1.0 bila toko milik sales ini saat pesanan;
        #   KB-0 → SATU pemilik angka (`komisi_kb0.Atribusi.kb0`: potret `sales_attribution`, sama dengan Capaian).
        ent_o = o.get("entity_id") or ""
        bobot = await atribusi.bobot(o)
        if max(bobot.values()) <= 0:
            continue
        # bobot baris tanpa uang / pesanan ber-peristiwa = versi bulan pertama periode itu
        weight = bobot[await pembaca.versi_of(ent_o, bulan_awal) if bulan_awal else kb0.VERSI_KINI]
        order_in_period = _in_period(o.get("created_at"), period)
        peristiwa = _peristiwa(o)
        mati = o.get("status") in DEAD_STATUSES
        retur = retur_map.get(o.get("id") or "") or []
        tutup = ""
        if peristiwa and retur:
            # G2-B putaran 1 (b1-I2) — retur pada pesanan tutup sisa ikut rantai peristiwa (bulan periode beraturan
            # KB-0); pesanan batal sesudah bayar & bulan beraturan lama tetap jalur BTP-5 (retur tidak dikenal, seperti
            # dulu)
            v_per = await pembaca.versi_of(ent_o, bulan_awal) if bulan_awal else kb0.VERSI_KINI
            if peristiwa[0] == KOREKSI_TUTUP_SISA and v_per != kb0.VERSI_LAMA:
                tutup = peristiwa[1]
            else:
                retur = []
        if retur:   # G2-B (KB-0, D-15) — pesanan ber-retur jual (barang kembali)
            bagian5, paid_in_period = await _bagian_retur(o, retur, period, pembaca, bobot, tutup=tutup or None)
            bagian = [(j, ls, fr, w) for j, ls, fr, w, _k in bagian5]
            kode_bagian = [k for *_x, k in bagian5]
            if not bagian:
                if weight <= 0 or (mati and tutup):
                    continue
                bagian = [(None, o.get("items") or [], 0.0, weight)]
                kode_bagian = [""]
            contributes = order_in_period or paid_in_period > 0
        elif not peristiwa:   # pesanan biasa — persis seperti dulu
            kode_bagian = []
            gt = _order_grand_total(o)
            if gt <= 0:
                continue
            # G2-B (KB-0, 11-D-26/D-27) — hanya uang dibayar klien (pengaturan), bulan dari satu pembaca bulan bayar;
            # bulan beraturan lama: semua baris, pembaca lama (persis dulu). Fraksi dibagi per versi bulan bayar.
            per_versi = await kb0.bayar_per_versi(pembaca, o.get("payments") or [], ent_o, period)
            paid_in_period = sum(per_versi.values())
            fraksi_total = min(paid_in_period / gt, 1.0) if paid_in_period else 0.0
            bagian: List[Tuple[Optional[str], List[Dict[str, Any]], float, float]] = [
                (None, o.get("items") or [], fraksi_total * jumlah / paid_in_period, bobot[v])
                for v, jumlah in sorted(per_versi.items()) if jumlah and bobot[v] > 0]
            if not bagian:
                if weight <= 0:
                    continue
                bagian = [(None, o.get("items") or [], 0.0, weight)]
            contributes = order_in_period or paid_in_period > 0
        else:   # BTP-5 (A1-6, R16) — pesanan batal sesudah bayar / tutup sisa
            kode_bagian = []
            kode_koreksi, waktu = peristiwa
            # G2-B putaran 1 (b1-I1) — tiap bagian berbobot atribusi VERSI bulan bayarnya (koreksi menarik komisi dengan
            # bobot yang dulu membayarnya)
            bagian4, paid_in_period = await _bagian_peristiwa(o, kode_koreksi, waktu, period, nilai_final, pembaca,
                                                              bobot)
            bagian = [(j, ls, fr, w) for j, ls, fr, w in bagian4 if w and w > 0]
            if not bagian:
                if mati or weight <= 0:
                    continue   # pesanan batal hanya muncul di periode yang ada komisinya
                bagian = [(None, _dasar_komisi(o)[0], 0.0, weight)]   # pesanan hidup tanpa uang di periode ini: baris 0
            contributes = not mati and (order_in_period or paid_in_period > 0)
        for ke, (jenis, lines, fraksi, w_bagian) in enumerate(bagian):
            for line in lines:
                base_qty = _qty_dasar(line)
                if base_qty <= 0:
                    continue
                aturan = await ambil_aturan(line)
                tarif = (aturan or {}).get("tarif")
                if not tarif or float(tarif.get("per_unit_amount", 0) or 0) <= 0:
                    continue   # tanpa tarif (dipotret kosong / ≤ 0) = tanpa komisi, seperti dulu
                cost, cost_known = await cost_for_line(line, line.get("product_id"))
                hitung = hitung_koreksi if jenis == "asli" else hitung_baris
                h = hitung(aturan, line, fraksi=fraksi, bobot=w_bagian, biaya=cost, biaya_diketahui=cost_known,
                           pengali_capaian=faktor_capaian)
                total += h["komisi"]
                mentah_pt[ent_o] = mentah_pt.get(ent_o, 0.0) + h["komisi"]
                if contributes and not peristiwa and not retur and ke == 0:   # proyeksi sekali per pesanan
                    projection_full += h["komisi_penuh"]

                # Rincian per artikel (tanpa angka margin/HPP): gabung per artikel (atau SKU bila tanpa artikel) × tarif
                # × pengali harga & alasannya × dibatasi × asal tarif. BTP-5 — baris koreksi terpisah per pesanan
                # (bagian dasar asli − dan dasar baru + digabung per artikel).
                artikel = aturan.get("artikel") or {}
                tpl = artikel.get("id") or ""
                asal = _asal_tarif(tarif)
                barang = ("artikel", tpl) if tpl else ("sku", line.get("sku", ""))
                kode_kor = (kode_bagian[ke] if ke < len(kode_bagian) and kode_bagian[ke] else
                            peristiwa[0] if peristiwa else KOREKSI_RETUR)
                if jenis:
                    key = ("koreksi", kode_kor, o.get("id"), barang, h["tarif"], h["pengali_harga"], asal)
                else:
                    key = (barang, h["tarif"], h["pengali_harga"], h["alasan_harga"], h["dibatasi"], asal)
                b = breakdown.setdefault(key, {
                    "category": line.get("category", ""), "sku": artikel.get("kode") or line.get("sku", ""),
                    "name": artikel.get("nama") or line.get("product_name", ""), "template_id": tpl,
                    "qty_base": 0.0, "unit": line.get("base_unit") or "", "commission": 0.0, "rate": h["tarif"],
                    "rate_origin": asal,
                    "price_factor": h["pengali_harga"], "price_reason": h["alasan_harga"], "price_reason_label": "",
                    "achievement_factor": h["pengali_capaian"], "capped": h["dibatasi"], "_selisih": set(),
                })
                if jenis and "_label" not in b:
                    kata = "kedaluwarsa" if o.get("status") == "expired" else "dibatalkan"
                    nomor = o.get("number") or o.get("id") or ""
                    b.update({"price_reason": kode_kor, "order_id": o.get("id") or "", "order_number": nomor,
                              "_label": label_koreksi(kode_kor, nomor, kata)})
                if jenis:
                    b["capped"] = bool(b["capped"] or h["dibatasi"])
                b["qty_base"] += h["qty_dasar_terbayar"] * w_bagian
                b["commission"] += h["komisi"]
                if h["selisih_pct"] is not None:
                    b["_selisih"].add(h["selisih_pct"])
        if contributes and ((peristiwa and peristiwa[0] == KOREKSI_TUTUP_SISA) or retur) and not (mati and not tutup):
            # proyeksi pesanan tutup sisa = barang yang terkirim (baris sekarang); ber-retur = barang yang tidak diretur
            proyeksi = o.get("items") or []
            for e in retur:
                proyeksi = _kurangi_retur(proyeksi, e["qty"])
            for line in proyeksi:
                if _qty_dasar(line) <= 0:
                    continue
                aturan = await ambil_aturan(line)
                tarif = (aturan or {}).get("tarif")
                if not tarif or float(tarif.get("per_unit_amount", 0) or 0) <= 0:
                    continue
                cost, cost_known = await cost_for_line(line, line.get("product_id"))
                penuh = hitung_baris(aturan, line, fraksi=1.0, bobot=weight, biaya=cost, biaya_diketahui=cost_known,
                                     pengali_capaian=faktor_capaian)
                projection_full += penuh["komisi_penuh"]

    # BTP-5 — baris koreksi yang bersih 0 (dasar asli = dasar baru) tidak ditampilkan
    for k in [k for k, r in breakdown.items()
              if "_label" in r and abs(r["commission"]) < 0.005 and abs(r["qty_base"]) < 0.005]:
        del breakdown[k]

    target_collection = await _target_collection_for(sales_id, period, entity_id)
    achievement = (kpi["total_collected"] / target_collection * 100) if target_collection else 0
    rows = sorted(breakdown.values(), key=lambda x: x["commission"], reverse=True)
    for r in rows:
        selisih = r.pop("_selisih")
        r["price_reason_label"] = r.pop("_label") if "_label" in r else _label_rincian(r["price_reason"], selisih)
        r["qty_base"] = round(r["qty_base"], 2)
        r["commission"] = round(r["commission"], 2)
        r["rate"] = round(r["rate"], 2)

    # BTP-5 (A1-6) — saldo potongan per sales per PT: total bulan = max(0, mentah + saldo masuk); sisa negatif dibawa ke
    # bulan berikutnya (`carry_out`, dicatat saat bulan ini difinalkan), tidak pernah menjadi komisi/gaji negatif.
    saldo_awal = await saldo_potongan_awal(sales_id, period, entity_id)
    bersih_pt = {pt: mentah_pt.get(pt, 0.0) + saldo_awal.get(pt, 0.0) for pt in set(mentah_pt) | set(saldo_awal)}
    if saldo_awal or any(v < 0 for v in bersih_pt.values()):
        dibayar = sum(max(v, 0.0) for v in bersih_pt.values())
        carry_out = round(sum(min(v, 0.0) for v in bersih_pt.values()), 2) or 0.0
    else:   # tanpa koreksi & saldo: angka persis seperti dulu
        dibayar, carry_out = total, 0.0
    carry_in = round(sum(saldo_awal.values()), 2) or 0.0
    if carry_in < 0:
        from services import incentive_periods as ip
        lalu = ip.previous_period("month", bulan_awal_periode(period))
        rows.append(_baris_saldo(POTONGAN_TERBAWA, LABEL_TERBAWA.format(bulan=ip.period_label("month", lalu)),
                                 carry_in))
    if carry_out < 0:
        rows.append(_baris_saldo(POTONGAN_DIBAWA, LABEL_DIBAWA, -carry_out))

    return {
        "sales_id": sales_id,
        "period": period,
        "strategy": "per_sku",
        "basis": "per_sku_collection",
        "base_amount": round(kpi["total_collected"], 2),
        "target_amount": round(target_collection, 2),
        "achievement_pct": round(achievement, 2),
        "applied_rate": None,
        "commission": round(dibayar, 2),
        "bonus_new_customer": 0.0,
        "total_incentive": round(dibayar, 2),
        "commission_raw": round(total, 2) or 0.0,
        "carry_in": carry_in,
        "carry_out": carry_out,
        "projection_full": round(projection_full, 2),
        "breakdown": rows,
        "achievement_multiplier": {"factor": faktor_capaian, "info": info_capaian},
        "kpi": kpi,
        "versi_aturan": kb0.VERSI_KINI,   # G2-B — versi aturan bulan terbuka kode ini (catatan finalisasi menyimpannya)
        # G2-B putaran 1 (b1-I3) — daftar jenis uang yang dipakai bulan ini; dipotret catatan finalisasi
        "jenis_uang_dibayar": (sorted(await pembaca.jenis(entity_id, bulan_awal))
                               if entity_id and entity_id != "all" and bulan_awal else None),
    }


async def commission_history(
    sales_id: str, period_type: str = "month", anchor: str = None, count: int = 6, entity_id: Optional[str] = None, *,
    kini: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """Tren komisi `count` periode terakhir (untuk grafik multi-periode, S+5a). `kini` = hasil `compute_commission`
    periode `anchor` yang sudah dihitung pemanggil (Beranda Sales)."""
    from services.analytics_time import now_wib
    now = now_wib()
    if not anchor:
        if period_type == "year":
            anchor = now.strftime("%Y")
        elif period_type == "quarter":
            anchor = f"{now.year}-Q{(now.month - 1) // 3 + 1}"
        else:
            anchor = now.strftime("%Y-%m")
    periods = _expand_periods(period_type, anchor, count)
    rows = []
    posisi, pembaca = (kini or {}).get("kpi"), PembacaBayar(sales_id, entity_id)
    for p in reversed(periods):  # urut kronologis
        if kini and kini.get("period") == p:
            c = kini
        else:   # G5-D — bulanan: posisi piutang/kredit (sama untuk semua bulan) dihitung sekali
            kpi = await sales_kpi(sales_id, p, entity_id, posisi=posisi, pembaca=pembaca) if period_type == "month" else None
            c = await compute_commission(sales_id, p, entity_id, kpi=kpi, pembaca=pembaca)
        posisi = posisi or c["kpi"]
        rows.append({
            "period": p,
            "total_sales": c["kpi"]["total_sales"],
            "total_collected": c["kpi"]["total_collected"],
            "achievement_pct": c["achievement_pct"],
            "total_incentive": c["total_incentive"],
        })
    return rows


async def leaderboard(period: Optional[str] = None, entity_id: Optional[str] = None, *,
                      piutang: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """KPI semua salesperson, urut total_sales desc (Manager view).

    KM-T5 — daftar sales = `incentive_targets.sales_roster` PT itu (akun aktif berperan acuan / berkategori sales yang
    ditugaskan di PT — sama dengan Meja Insentif); "Semua PT" = gabungan daftar tiap PT. Dulu: semua akun berkategori sales
    seluruh grup (PR-T4), termasuk sales PT lain berangka 0."""
    from services.incentive_targets import sales_roster
    if entity_id and entity_id != "all":
        ents = [entity_id]
    else:
        ents = [e["id"] async for e in db.business_entities.find({}, {"_id": 0, "id": 1}) if e.get("id")]
    sales_users: Dict[str, str] = {}
    for e in ents:
        for u in await sales_roster(e):
            if u.get("active"):
                sales_users.setdefault(u["id"], u.get("name") or "")
    rows = []
    from services.ar_aging_service import piutang_per_pesanan
    if piutang is None:   # G5-D — beranda sudah menghitungnya untuk kartu piutang
        piutang = await piutang_per_pesanan(entity_id) if sales_users else []   # PLG-T9 — sekali untuk semua sales
    for uid, name in sales_users.items():
        kpi = await sales_kpi(uid, period, entity_id, piutang=piutang)
        kpi["sales_name"] = name
        rows.append(kpi)
    rows.sort(key=lambda r: r["total_sales"], reverse=True)
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows
