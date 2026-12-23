"""PLG-T8 — atribusi sales BERTANGGAL: porsi per sales dan pemilik toko pada tanggal pesanan.

Keputusan pemilik KP-2 (spec `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §2, §6.6): sesudah toko pindah
sales, angka lama (Capaian, KPI, komisi) tetap milik sales PADA WAKTU ITU. Pemilik angka pesanan = potret
`sales_attribution` (K-21, dicatat saat pesanan dibuat). Pesanan lama TANPA potret memakai aturan berantai
`analytics_facts.attribute_sales` (tim → sales pesanan → pembuat berkategori sales → pemilik toko); langkah terakhir —
dan mode `customer_owner` fakta Tanya KN — memakai pemilik toko pada `tanggal_buku(created_at)` pesanan (`owner_at`,
riwayat `customer_owner_history` lewat `customer_ownership.pemilik_pada_banyak`), bukan pemilik sekarang. Toko tanpa
baris riwayat (data lama sebelum skrip isi-awal) → pemilik sekarang, sama dengan perilaku sebelum modul ini.

Pemakai: `analytics_facts._write` (fakta Tanya KN), `incentive_facts._context` (fakta insentif), `komisi_kb0.Atribusi`
(komisi & KPI), `incentive_achievement._kumpulkan` (Capaian mode `pemilik_pelanggan`), `profitability_service._Ctx`
(profitabilitas per sales).

PLG-T9 (KP-6, KP-3) — `atribusi_pesanan` (pemilik angka banyak pesanan sekaligus; dipakai
`ar_aging_service.piutang_per_pesanan` dan `customer_activity.pelanggan_baru`), `porsi_piutang` / `per_sales` (piutang per
pesanan dibagi porsi sales: Capaian, KPI, beranda), `atribusi_pemilik_toko` (Capaian `pemilik_pelanggan`: piutang milik
pemilik toko pada tanggal pesanan), `pemilik_baris_fakta` (ruling: baris fakta ber-pesanan memakai pemilik toko pada
TANGGAL PESANAN, bukan tanggal kirim/bayar — penagihan pesanan lama milik sales masa pesanan itu).

PLG-AKHIR (R-T14d, KP-6) — `bagian_sen` / `bagian_rupiah` / `bagian_pesanan`: angka satu pesanan → bagian satu sales
(umur piutang per sales `ar_aging_service.aging_report(sales_id=)`), jalur `bagi_porsi` yang sama dengan `porsi_piutang`
(KPI).

PLG-T12 (ruling R-T12a, KP-2) — dokumen yang pindah karena GABUNG pelanggan membawa `merged_from_customer_id` = toko
tempat dokumen itu DIBUAT (diisi sekali pada gabung pertama, tidak ditimpa gabung berantai A→B→C: dokumen A tetap A,
dokumen B tetap B). Pemilik pada tanggal dokumen dibaca dari riwayat toko ASAL itu (`pelanggan_asal`), bukan riwayat
toko tujuan gabung — angka lama tidak pindah ke pemegang toko tujuan.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from db import db
from services.book_date import tanggal_buku

Atr = List[Tuple[str, float]]


def sales_utama(atr: Atr) -> str:
    """Sales dengan porsi terbesar; seri → yang pertama. Kosong → "" (Tanpa sales)."""
    utama, terbesar = "", None
    for sid, porsi in atr or []:
        if terbesar is None or porsi > terbesar:
            utama, terbesar = sid, porsi
    return utama


def bagi_porsi(jumlah: int, atr: Atr) -> Dict[str, int]:
    """Bagi `jumlah` (bilangan bulat, mis. rupiah) menurut porsi: `round` per anggota, selisih pembulatan ditaruh di
    anggota TERAKHIR sehingga Σ = `jumlah`. Sales yang muncul dua kali dijumlahkan. Tanpa anggota → {}."""
    out: Dict[str, int] = {}
    if not atr:
        return out
    sisa = int(jumlah)
    for sid, porsi in atr[:-1]:
        bagian = round(jumlah * porsi)
        out[sid] = out.get(sid, 0) + bagian
        sisa -= bagian
    akhir = atr[-1][0]
    out[akhir] = out.get(akhir, 0) + sisa
    return out


def pelanggan_asal(doc: Dict[str, Any]) -> str:
    """Toko yang riwayat pemiliknya berlaku untuk dokumen ini: toko asal sebelum gabung (`merged_from_customer_id`),
    selain itu `customer_id`."""
    return doc.get("merged_from_customer_id") or doc.get("customer_id") or ""


def tanggal_pesanan(order: Dict[str, Any]) -> str:
    """Tanggal buku WIB pesanan (`created_at`); kosong / tidak dikenali → ""."""
    nilai = order.get("created_at")
    if not nilai:
        return ""
    try:
        return tanggal_buku(nilai)
    except ValueError:
        return ""


async def pemilik_tanggal_pesanan(orders: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """`order_id` → sales pemilik toko pada tanggal pesanan ("" = toko lepas saat itu). Pesanan tanpa id, pelanggan,
    atau tanggal, dan pelanggan yang tidak ada, tidak dimuat — pemanggil memakai pemilik sekarang (langkah terakhir
    rantai lama). Satu kueri riwayat per 1.000 pelanggan. Pesanan hasil gabung → riwayat toko asal (`pelanggan_asal`)."""
    from services.customer_ownership import pemilik_pada_banyak
    pasangan: Dict[str, Tuple[str, str]] = {}
    for o in orders:
        oid, cid, tgl = o.get("id") or "", pelanggan_asal(o), tanggal_pesanan(o)
        if oid and cid and tgl:
            pasangan[oid] = (cid, tgl)
    if not pasangan:
        return {}
    peta = await pemilik_pada_banyak(pasangan.values())
    return {oid: peta[p] for oid, p in pasangan.items() if p in peta}


async def pemilik_pada_baris(rows: Iterable[Dict[str, Any]]) -> Dict[Tuple[str, str], str]:
    """(`pelanggan_asal`, `date_wib`) baris fakta → pemilik toko pada tanggal baris itu (Capaian `pemilik_pelanggan`)."""
    from services.customer_ownership import pemilik_pada_banyak
    pasangan = {(pelanggan_asal(r), r.get("date_wib") or "") for r in rows}
    return await pemilik_pada_banyak(p for p in pasangan if p[0] and p[1])


async def pelanggan_pernah_dipegang(sales_id: str) -> Set[str]:
    """Toko yang PERNAH dipegang `sales_id` menurut riwayat pemilik (semua masa, termasuk yang sudah pindah) — supaya
    pesanan lama tanpa potret pada toko yang sudah pindah tetap terbaca untuk sales lamanya."""
    from services.customer_ownership import COLL
    if not sales_id:
        return set()
    return {c for c in await db[COLL].distinct("customer_id", {"sales_id": sales_id}) if c}


_KELOMPOK = 1000


async def atribusi_pesanan(orders: Iterable[Dict[str, Any]],
                           customers: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Atr]:
    """`order_id` → pemilik angka `[(sales_id, porsi)]` (Σ porsi = 1): potret `sales_attribution` (K-21), atau — pesanan
    lama tanpa potret — rantai `incentive_facts.attribution` (tim → sales pesanan → pembuat berkategori sales → pemilik
    toko PADA TANGGAL pesanan). Sama dengan Capaian & komisi. `customers` (opsional) = peta pelanggan ber-
    `assigned_sales_id` yang sudah dimuat pemanggil (dipakai hanya bila pemilik pada tanggal tidak termuat: pesanan
    tanpa tanggal). Satu kueri riwayat + paling banyak satu kueri pelanggan & satu kueri akun per 1.000."""
    from services.analytics_facts import snapshot_attribution
    from services.incentive_facts import attribution
    orders = [o for o in orders if o.get("id")]
    tanpa = [o for o in orders if not snapshot_attribution(o)]
    pemilik = await pemilik_tanggal_pesanan(tanpa)
    cust: Dict[str, Dict[str, Any]] = dict(customers or {})
    kurang = sorted({pelanggan_asal(o) for o in tanpa if o["id"] not in pemilik} - set(cust) - {""})
    for i in range(0, len(kurang), _KELOMPOK):
        async for c in db.customers.find({"id": {"$in": kurang[i:i + _KELOMPOK]}},
                                         {"_id": 0, "id": 1, "assigned_sales_id": 1}):
            cust[c["id"]] = c
    uids = sorted({o.get("created_by") or "" for o in tanpa} - {""})
    users: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(uids), _KELOMPOK):
        async for u in db.users.find({"id": {"$in": uids[i:i + _KELOMPOK]}}, {"_id": 0, "id": 1, "role": 1}):
            users[u["id"]] = u
    return {o["id"]: attribution(o, cust.get(pelanggan_asal(o)) or {}, users, pemilik.get(o["id"]))
            for o in orders}


#: Kolom uang baris `ar_aging_service.piutang_per_pesanan` (sen bulat) yang dibagi ke sales.
KUNCI_PIUTANG = ("outstanding", "overdue", "ar_ledger")


def porsi_piutang(rows: Iterable[Dict[str, Any]],
                  ganti: Optional[Dict[str, Atr]] = None) -> Dict[Tuple[str, str], Dict[str, int]]:
    """Baris `piutang_per_pesanan` dibagi ke sales menurut porsi pemilik angka pesanannya (`bagi_porsi`: sen bulat, Σ
    bagian = nilai pesanan) → `(sales_id, customer_id)` → `{outstanding, overdue, ar_ledger}` (sen). `ganti` = atribusi
    pengganti per `order_id` (Capaian `pemilik_pelanggan`). Atribusi kosong → "" (Tanpa sales), tidak ada yang hilang."""
    out: Dict[Tuple[str, str], Dict[str, int]] = {}
    for r in rows:
        atr = (ganti or {}).get(r["order_id"]) or r.get("atribusi") or [("", 1.0)]
        for k in KUNCI_PIUTANG:
            for sid, sen in bagi_porsi(int(r.get(k) or 0), atr).items():
                slot = out.setdefault((sid, r.get("customer_id") or ""), dict.fromkeys(KUNCI_PIUTANG, 0))
                slot[k] += sen
    return out


def bagian_sen(sen: Dict[str, int], atr: Atr, sales_id: str) -> Dict[str, int]:
    """PLG-AKHIR (R-T14d) — tiap kunci `sen` (sen bulat satu pesanan, mis. `_sen` `ar_aging_service._hitung_pesanan`)
    dibagi `bagi_porsi` → bagian `sales_id` (jalur yang sama dengan `porsi_piutang`; bukan anggota → 0). Kunci dibagi
    sendiri-sendiri: pada porsi tim Σ kolom umur bagian sales bisa berselisih ≤ 1 sen per kolom dari bagian total."""
    return {k: bagi_porsi(int(v or 0), atr).get(sales_id, 0) for k, v in sen.items()}


def bagian_rupiah(nilai: Dict[str, Any], kunci: Iterable[str], atr: Atr, sales_id: str) -> Dict[str, Any]:
    """`bagian_sen` untuk angka rupiah (2 desimal): `kunci` di `nilai` dibagi lewat sen bulat; kunci lain tetap."""
    from core_utils import from_cents, to_cents
    out = dict(nilai)
    for k, sen in bagian_sen({k: to_cents(nilai.get(k) or 0) for k in kunci}, atr, sales_id).items():
        out[k] = from_cents(sen)
    return out


#: Nominal ringkasan nota denda (`penalty_service.summarize`) yang dibagi ke sales; `actual_amount` = draf + terbit.
UANG_NOTA_DENDA = ("draft_amount", "issued_outstanding", "waived_amount", "paid_amount")


def bagian_pesanan(hasil: Dict[str, Any], nota: Dict[str, Any], atr: Atr,
                   sales_id: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """PLG-AKHIR (R-T14d) — (hasil `ar_aging_service._hitung_pesanan`, ringkasan nota denda) satu pesanan → bagian
    `sales_id` menurut porsi atribusi pesanan (`_sen` semua kolom, estimasi denda, nominal nota); None bila porsinya 0
    dan ia tidak mendapat bagian (pesanan tidak masuk umur piutang sales itu). Hari telat & banyak nota tetap."""
    sen = bagian_sen(hasil["_sen"], atr, sales_id)
    denda = bagian_rupiah({"d": hasil["denda"]}, ("d",), atr, sales_id)["d"]
    if not any(sen.values()) and not denda and sum(p for s, p in atr or [] if s == sales_id) <= 0:
        return None
    bag = bagian_rupiah(nota, UANG_NOTA_DENDA, atr, sales_id)
    bag["actual_amount"] = round(bag["draft_amount"] + bag["issued_outstanding"], 2)
    return {**hasil, "_sen": sen, "denda": denda}, bag


def per_sales(porsi: Dict[Tuple[str, str], Dict[str, int]]) -> Dict[str, Dict[str, int]]:
    """Hasil `porsi_piutang` dijumlah per sales → `sales_id` → `{outstanding, overdue, ar_ledger}` (sen)."""
    out: Dict[str, Dict[str, int]] = {}
    for (sid, _cid), v in porsi.items():
        slot = out.setdefault(sid, dict.fromkeys(KUNCI_PIUTANG, 0))
        for k in KUNCI_PIUTANG:
            slot[k] += v[k]
    return out


async def atribusi_pemilik_toko(rows: Iterable[Dict[str, Any]]) -> Dict[str, Atr]:
    """Capaian mode `pemilik_pelanggan` — `order_id` → `[(pemilik toko pada tanggal pesanan, 1.0)]` untuk baris
    `piutang_per_pesanan`. Pesanan yang pemiliknya tidak termuat tidak dimuat (pemanggil memakai atribusi pesanan)."""
    pemilik = await pemilik_tanggal_pesanan(
        {"id": r["order_id"], "customer_id": r.get("customer_id"), "created_at": r.get("created_at"),
         "merged_from_customer_id": r.get("merged_from_customer_id")} for r in rows)
    return {oid: [(sid, 1.0)] for oid, sid in pemilik.items()}


async def pemilik_baris_fakta(rows: Iterable[Dict[str, Any]]) -> Callable[[Dict[str, Any]], str]:
    """Ruling PLG-T8 M4 (dikerjakan PLG-T9): pemilik angka Capaian mode `pemilik_pelanggan` untuk baris fakta
    (`fact_shipment_sales`, `fact_collections`, `fact_sales_lines`). Baris yang punya pesanan (`so_id`) → pemilik toko
    pada TANGGAL PESANAN (KP-6: penagihan & pengiriman pesanan lama milik sales masa pesanan itu); baris tanpa pesanan,
    atau pesanan yang tidak ditemukan → pemilik toko pada tanggal baris (`date_wib`). Tidak terjawab → "" (Tanpa
    sales). Mengembalikan fungsi `baris → sales_id`."""
    rows = list(rows)
    so_ids = sorted({r.get("so_id") or "" for r in rows} - {""})
    orders: List[Dict[str, Any]] = []
    for i in range(0, len(so_ids), _KELOMPOK):
        orders += [o async for o in db.sales_orders.find({"id": {"$in": so_ids[i:i + _KELOMPOK]}},
                                                         {"_id": 0, "id": 1, "customer_id": 1, "created_at": 1,
                                                          "merged_from_customer_id": 1})]
    per_pesanan = await pemilik_tanggal_pesanan(orders)
    per_tanggal = await pemilik_pada_baris(r for r in rows if (r.get("so_id") or "") not in per_pesanan)

    def pemilik(r: Dict[str, Any]) -> str:
        so = r.get("so_id") or ""
        if so in per_pesanan:
            return per_pesanan[so]
        return per_tanggal.get((pelanggan_asal(r), r.get("date_wib") or "")) or ""
    return pemilik
