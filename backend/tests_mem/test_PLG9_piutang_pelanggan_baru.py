"""PLG-T9 — piutang per sales PER PESANAN (KP-6) dan pelanggan baru = belanja pertama (KP-3). Lingkungan B.

Keputusan pemilik (spec `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` §2):
  KP-6 — sesudah toko pindah sales, piutang pesanan lama tetap di angka sales pembuat pesanan (potret
         `sales_attribution`, termasuk porsi tim; pesanan lama tanpa potret = rantai `attribute_sales` dengan pemilik
         toko PADA TANGGAL pesanan): Capaian, KPI, beranda, daftar tagih.
  KP-3 — "pelanggan baru" = toko yang BELANJA PERTAMA-nya jatuh dalam periode (bukan sekadar dibuat).
Ruling pengendali (dari Task 8, berkas sama): Capaian mode `insentif.pemilik_angka = pemilik_pelanggan` — baris fakta
yang punya pesanan memakai pemilik toko pada TANGGAL PESANAN, bukan tanggal baris (kirim/bayar).

"Hari ini" dibekukan 12 Des 2026 10.00 WIB (`book_date._sekarang`, `home_service.now_wib`). Pesanan, surat jalan, dan
jurnal pendapatannya (bentuk `post_shipment_revenue`, pola PK-41) DISISIP langsung; termin 30 hari. Pindah toko lewat
`customer_ownership.pindah_pengelola` dengan jam pintu dibekukan 1 Des 2026 10.00 WIB.

Hitung tangan (rupiah; per 12 Des 2026; jatuh tempo = tanggal surat jalan + 30 hari; bayar ke baris tertua):
  U1 rekonsiliasi (sales R, PT ent_ksc):
     C1/O1 total 1.000.000, SJ 600.000 1 Okt (JT 31 Okt), bayar 200.000 15 Okt → SJ sisa 400.000 lewat;
           belum dikirim 400.000                                    → sisa 800.000, lewat 400.000
     C1/O2 total 500.000, SJ 500.000 20 Nov (JT 20 Des, belum)      → sisa 500.000, lewat 0
     C2/O3 total 2.000.000, SJ 1.500.000 10 Sep (JT 10 Okt), bayar 1.000.000 20 Okt → SJ 500.000 lewat; belum 500.000
                                                                     → sisa 1.000.000, lewat 500.000
     C2/O4 total 750.000, SJ 250.000 25 Okt (JT 24 Nov, lewat); belum 500.000 → sisa 750.000, lewat 250.000
     C3/O5 total 300.000, SJ 100.000 1 Nov (JT 1 Des, lewat), bayar 50.000 5 Nov → SJ 50.000; belum 200.000
                                                                     → sisa 250.000, lewat 50.000
     Per pelanggan: C1 1.300.000 / 400.000 · C2 1.750.000 / 750.000 · C3 250.000 / 50.000 = Σ per pesanan (sen bulat).
  U2 porsi tim: O-T total 1.000.000, SJ penuh 1 Okt (JT 31 Okt, lewat), belum dibayar, potret [(A1, 0,7), (A2, 0,3)],
     tim pesanan A1 PIC 70 % + A2 co 30 % → `_piutang` Des: A1 = 0,7 × 1.000.000 = 700.000 (lewat 700.000), A2 =
     300.000 (lewat 300.000).
  U3 sales lama tetap: toko P milik B1 (dibuat 1 Sep); O-P 5 Okt 500.000 TANPA potret/tim/sales pesanan, SJ penuh 5 Okt
     (JT 4 Nov, lewat); P dipindah ke B2 1 Des → rantai berakhir di pemilik P pada 5 Okt = B1.
     Capaian Des: piutang B1 = 500.000 (lewat 500.000), B2 = 0 · KPI B2 piutang 0 · KPI B1 piutang 500.000, tercatat
     500.000 · ringkasan piutang beranda per sales: B1 500.000 (1 toko), B2 tidak ada.
     Papan tagih beranda = aturan tagih O1-6 (`penanggung_tagih`, sama dengan `collection_worklist`): O-P tanpa tim &
     tanpa sales pesanan → penagih = pemilik toko SEKARANG = B2 → papan B2 memuat P (500.000 / 500.000), papan B1 tidak;
     daftar tagih B2 memuat O-P sebagai penanggung jawab, daftar tagih B1 tidak.
  U8 penagih nonaktif (O1-6): toko G milik G1 (dibuat 1 Sep); O-G 5 Okt 300.000, sales pesanan & PIC tim G1, tanpa
     potret, SJ penuh 5 Okt (JT 4 Nov, lewat); G dipindah ke G2 1 Des. G1 aktif → papan G1 memuat G (300.000 / 300.000),
     papan G2 tidak (sales pesanan yang aktif tetap menagih). G1 dinonaktifkan → penagih = pemilik toko sekarang G2:
     papan G2 memuat G 300.000 PENUH, papan G1 tidak; daftar tagih: penagih G2 (G1, anggota tim, paling jauh melihat
     sebagai co-sales). KPI piutang tetap porsi atribusi: G1 300.000, G2 0.
  U9 pesanan tim (O-T, U2): papan PIC A1 memuat toko Tim dengan sisa PENUH 1.000.000 / 1.000.000; papan A2 (co-sales)
     tidak memuat; daftar tagih: A1 penanggung jawab, A2 co-sales. KPI tetap dibagi: A1 700.000, A2 300.000.
  U4 pelanggan baru (PT uji `ent_uji_plg9`, sales D1, D2; saldo tersimpan disegarkan sesudah fixture):
     T1 dibuat 10 Okt (D1), belanja pertama 3 Nov (tanpa potret → pemilik 3 Nov = D1)  → baru Nov untuk D1
     T2 dibuat 5 Nov (D1), tanpa belanja                                               → tidak dihitung
     T3 dibuat 2 Sep (D1), belanja 10 Sep dan 12 Nov                                   → baru Sep, bukan Nov
     T4 dibuat 1 Okt (D1), `merged`, belanja 15 Nov                                    → tidak dihitung
     T5 dibuat 1 Okt (D1), belanja 20 Okt di ent_ksc lalu 20 Nov di PT uji             → belanja pertama toko di ent_ksc
     Nov PT uji → {D1: 1}; Sep → {D1: 1}; Okt → {} · ent_ksc Okt: D1 = 1 (T5) · KPI D1 Nov new_customers = 1, D2 = 0.
  U5 T1 dipindah ke D2 1 Des → Nov tetap {D1: 1}; KPI D2 Nov 0.
  U6 ruling `pemilik_pelanggan`: toko Q milik B1 (dibuat 1 Sep), O-Q 10 Okt 400.000 tanpa potret, dibayar tunai 5 Des;
     Q dipindah ke B2 1 Des. Capaian Des mode pemilik pelanggan: uang masuk B1 = 400.000 (pemilik Q pada 10 Okt),
     B2 = 0; piutang B1 = 500.000 (O-P, pemilik P pada 5 Okt), B2 = 0.
  U7 penyempit per sales (`piutang_per_pesanan(sales_id=…)`, dipakai KPI & beranda) = hitungan seluruh PT untuk R, A1,
     A2, B1, B2, E. Toko E milik R; O-E 1 Okt 200.000 tanpa potret/tim/sales pesanan, DIBUAT sales E, SJ penuh 1 Okt
     (JT 31 Okt, lewat) → rantai berhenti di pembuat = E: piutang E 200.000, lewat 200.000 (hanya terjangkau lewat
     klausa `created_by`).
"""
from __future__ import annotations

import datetime
import uuid
from typing import Any, Dict, List

import pytest

from core_utils import to_cents
from pembantu import pt_uji
from pembantu_plg import pelanggan, pesanan

KSC = "ent_ksc"
UTC = datetime.timezone.utc
WIB = datetime.timezone(datetime.timedelta(hours=7))
JAM = datetime.datetime(2026, 12, 12, 3, 0, tzinfo=UTC)   # 12 Des 2026 10.00 WIB
PINDAH = "2026-12-01T03:00:00+00:00"                     # 1 Des 2026 10.00 WIB
AKTOR = {"id": "usr_uji_plg9", "name": "Uji PLG9"}
SEN = 100
TERMIN = {"payment_term_days": 30, "payment_term_code": "NET30"}
DEFN = {"dasar_omzet": "terkirim", "isi_pencairan": "uang_masuk", "pemilik_angka": "sales_pesanan",
        "harga_acuan": "daftar_pt"}


@pytest.fixture(scope="module", autouse=True)
def _jam():
    from services import book_date, home_service
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: JAM)
        mp.setattr(home_service, "now_wib", lambda: JAM.astimezone(WIB))
        yield


def _items(total: float) -> List[Dict[str, Any]]:
    return [{"product_id": "prd_plg9", "sku": "PLG9", "product_name": "Kain PLG9", "category": "PLG9",
             "line_code": "woven", "quantity": 10, "base_quantity": 10, "unit": "yard", "base_unit": "yard",
             "price": total / 10, "line_total": total, "unit_cost": 0}]


def _bayar(nilai: float, tanggal: str) -> Dict[str, Any]:
    waktu = f"{tanggal}T03:00:00+00:00"
    return {"id": f"pay_plg9_{uuid.uuid4().hex[:8]}", "kind": "kas", "method": "transfer", "amount": nilai,
            "date": waktu, "created_at": waktu}


async def _so(db, cus, total: float, dibuat: str, *, bayar=(), status: str = "partially_shipped", lama: bool = False,
              **kw) -> Dict[str, Any]:
    """Pesanan bertermin 30 hari. `lama` = pesanan lama tanpa potret, tanpa tim, tanpa sales pesanan (rantai → pemilik
    toko pada tanggal pesanan)."""
    bayar = [_bayar(n, t) for n, t in bayar]
    dibayar = sum(p["amount"] for p in bayar)
    if lama:
        kw.update(sales_id="", sales_name="", sales_team=[])
    return await pesanan(db, cus, status=status, total=total, created_at=dibuat, items=_items(total), payments=bayar,
                         paid_total=float(dibayar), payment_status=("paid" if dibayar >= total else
                                                                     "partial" if dibayar else "unpaid"),
                         **TERMIN, **kw)


async def _kirim(db, so: Dict[str, Any], nilai: float, tanggal: str) -> None:
    """Surat jalan + jurnal pendapatannya (Dr piutang / Cr pendapatan) bertanggal `tanggal` (pola PK-41)."""
    from services import gl_service as gl
    shid = f"sj_plg9_{uuid.uuid4().hex[:8]}"
    nomor = f"SJ-PLG9-{shid[-6:]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": nomor, "order_id": so["id"], "status": "dispatched",
                                   "entity_id": so["entity_id"], "created_at": f"{tanggal}T03:00:00+00:00"})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": nilai, "credit": 0},
                                  {"account_code": "4-1000", "debit": 0, "credit": nilai}],
                           description="fixture PLG9 shipment_revenue", date=tanggal, source_type="shipment_revenue",
                           source_id=shid, entity_id=so["entity_id"], created_by="uji", source_label=nomor,
                           ref={"order_id": so["id"], "order_number": so["number"]})


async def _pindah(cid: str, sales_id: str) -> None:
    from services import customer_ownership as co
    asli = co.now_iso
    co.now_iso = lambda: PINDAH
    try:
        await co.pindah_pengelola(cid, to_sales_id=sales_id, reason="wilayah sales berubah", kind="pindah_sales",
                                  actor=AKTOR)
    finally:
        co.now_iso = asli


async def _sales(db, akun, nama: str, ent: str = KSC) -> str:
    u = await akun("sales", entitas=(ent,))
    await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
    return u["id"]


@pytest.fixture(scope="module")
async def uji(db, akun):
    from services import customer_balance_service as cbs
    from services import incentive_facts
    s = {k: await _sales(db, akun, f"Sales {k.upper()} PLG9") for k in ("r", "a1", "a2", "b1", "b2", "e", "g1", "g2")}
    # U1 — tiga pelanggan, lima pesanan terkirim sebagian
    c1 = await pelanggan(db, nama="Toko C1 PLG9", sales_id=s["r"], created_at="2026-08-01")
    c2 = await pelanggan(db, nama="Toko C2 PLG9", sales_id=s["r"], created_at="2026-08-01")
    c3 = await pelanggan(db, nama="Toko C3 PLG9", sales_id=s["r"], created_at="2026-08-01")
    o1 = await _so(db, c1, 1_000_000, "2026-09-25", bayar=[(200_000, "2026-10-15")])
    await _kirim(db, o1, 600_000, "2026-10-01")
    o2 = await _so(db, c1, 500_000, "2026-11-15", status="shipped")
    await _kirim(db, o2, 500_000, "2026-11-20")
    o3 = await _so(db, c2, 2_000_000, "2026-09-01", bayar=[(1_000_000, "2026-10-20")])
    await _kirim(db, o3, 1_500_000, "2026-09-10")
    o4 = await _so(db, c2, 750_000, "2026-10-20")
    await _kirim(db, o4, 250_000, "2026-10-25")
    o5 = await _so(db, c3, 300_000, "2026-10-28", bayar=[(50_000, "2026-11-05")])
    await _kirim(db, o5, 100_000, "2026-11-01")
    # U2 — porsi tim 0,7 / 0,3
    t = await pelanggan(db, nama="Toko Tim PLG9", sales_id=s["a1"], created_at="2026-08-01")
    ot = await _so(db, t, 1_000_000, "2026-09-28", status="shipped", attribution=[(s["a1"], 0.7), (s["a2"], 0.3)],
                   sales_id=s["a1"], sales_team=[{"sales_id": s["a1"], "role": "pic", "split_pct": 70.0},
                                                 {"sales_id": s["a2"], "role": "co", "split_pct": 30.0}])
    await _kirim(db, ot, 1_000_000, "2026-10-01")
    # U3 / U6 — toko P (piutang lama) dan Q (bayar sesudah pindah) milik B1, dipindah ke B2 1 Des
    p = await pelanggan(db, nama="Toko P PLG9", sales_id=s["b1"], created_at="2026-09-01")
    op = await _so(db, p, 500_000, "2026-10-05", status="shipped", lama=True)
    await _kirim(db, op, 500_000, "2026-10-05")
    q = await pelanggan(db, nama="Toko Q PLG9", sales_id=s["b1"], created_at="2026-09-01")
    oq = await _so(db, q, 400_000, "2026-10-10", status="shipped", lama=True, bayar=[(400_000, "2026-12-05")])
    # U7 — toko E milik R, pesanan dibuat sales E (rantai: pembuat berkategori sales)
    e = await pelanggan(db, nama="Toko E PLG9", sales_id=s["r"], created_at="2026-08-01")
    oe = await _so(db, e, 200_000, "2026-10-01", status="shipped", lama=True, created_by=s["e"])
    await _kirim(db, oe, 200_000, "2026-10-01")
    # U8 — toko G milik G1, pesanan bersales & ber-PIC G1 (tanpa potret), dipindah ke G2 1 Des
    g = await pelanggan(db, nama="Toko G PLG9", sales_id=s["g1"], created_at="2026-09-01")
    og = await _so(db, g, 300_000, "2026-10-05", status="shipped")
    await _kirim(db, og, 300_000, "2026-10-05")
    await _pindah(p["id"], s["b2"])
    await _pindah(q["id"], s["b2"])
    await _pindah(g["id"], s["g2"])
    for cus in (c1, c2, c3, t, p, q, e, g):
        await cbs.refresh(cus["id"], KSC)
    await incentive_facts.rebuild()
    return {**s, "c": (c1, c2, c3), "o": (o1, o2, o3, o4, o5), "t": t, "ot": ot, "p": p, "op": op, "q": q, "oq": oq,
            "g": g, "og": og}


async def _per(ent: str, kunci: str):
    from services import incentive_achievement as ia
    return await ia.resolve_period(ent, "month", kunci)


async def _capaian(ent: str, kunci: str, defn: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    from services import incentive_achievement as ia
    res = await ia.achievement(ent, await _per(ent, kunci), defn, ia.saringan(), "sales")
    return {r["key"]: r for r in res["rows"]}


async def _papan(sales_id: str) -> Dict[str, tuple]:
    """Papan "Penagihan Saya (Lewat Tempo)" beranda sales: toko → (sisa, lewat tempo)."""
    from services import home_service
    beranda = await home_service.sales_home(sales_id, KSC)
    return {c["id"]: (c["ar_outstanding"], c["overdue_amount"]) for c in beranda["collections"]}


async def _daftar_tagih(db, sales_id: str) -> Dict[str, tuple]:
    """Daftar tagih (`collection_worklist`, aturan O1-6) sales itu: pesanan → (penanggung jawab, peran pelaku)."""
    from services.customer_service import collection_worklist
    u = await db.users.find_one({"id": sales_id}, {"_id": 0})
    return {r["order_id"]: (r["penanggung_jawab_id"], r["peran_tagih"])
            for r in await collection_worklist(u, entity_ids=[KSC])}


# ═══ U1 — Σ piutang per pesanan = piutang per pelanggan di `aging_report` (satu rumus) ═════════════════════════════
async def test_PLG9_U1_rekonsiliasi(db, uji):
    from services.ar_aging_service import aging_report, piutang_per_pesanan
    for as_of in (None, "2026-11-15"):   # posisi hari ini, dan posisi tanggal lampau (pesanan lunas ikut dibaca)
        rows = await piutang_per_pesanan(KSC, as_of)
        rep = await aging_report(KSC, None, as_of=as_of)
        per_cus = {c["customer_id"]: c for c in rep["customers"]}
        for cus in uji["c"]:
            mine = [r for r in rows if r["customer_id"] == cus["id"]]
            assert mine and all(isinstance(r["outstanding"], int) and isinstance(r["overdue"], int)
                                for r in mine), mine
            assert all(r["entity_id"] == KSC and r["atribusi"] == [(uji["r"], 1.0)] for r in mine), mine
            agg = per_cus[cus["id"]]
            assert sum(r["outstanding"] for r in mine) == to_cents(agg["outstanding"]), (as_of, cus["name"], mine, agg)
            assert sum(r["overdue"] for r in mine) == to_cents(agg["overdue"]), (as_of, cus["name"], mine, agg)
        if as_of is None:   # hitung tangan (lihat docstring)
            o1, o2, o3, o4, o5 = (o["id"] for o in uji["o"])
            per_so = {r["order_id"]: (r["outstanding"] // SEN, r["overdue"] // SEN) for r in rows}
            assert [per_so[i] for i in (o1, o2, o3, o4, o5)] == [
                (800_000, 400_000), (500_000, 0), (1_000_000, 500_000), (750_000, 250_000), (250_000, 50_000)], per_so
            c1, c2, c3 = uji["c"]
            assert [(per_cus[c["id"]]["outstanding"], per_cus[c["id"]]["overdue"]) for c in (c1, c2, c3)] == [
                (1_300_000, 400_000), (1_750_000, 750_000), (250_000, 50_000)]


# ═══ U2 — porsi tim: piutang dibagi menurut potret pesanan ══════════════════════════════════════════════════════════
async def test_PLG9_U2_porsi_tim(db, uji):
    from services import incentive_achievement as ia
    piutang = await ia._piutang(KSC, await _per(KSC, "2026-12"), ia.saringan())
    assert piutang[uji["a1"]] == (700_000 * SEN, 700_000 * SEN), piutang.get(uji["a1"])
    assert piutang[uji["a2"]] == (300_000 * SEN, 300_000 * SEN), piutang.get(uji["a2"])


# ═══ U3 — sales lama tetap memegang piutang pesanan lamanya; sales baru tidak mewarisi ═════════════════════════════
async def test_PLG9_U3_sales_lama_tetap(db, uji):
    from services import home_service
    from services.sales_force_service import sales_kpi
    b1, b2, p = uji["b1"], uji["b2"], uji["p"]
    assert (await db.customers.find_one({"id": p["id"]}, {"_id": 0}))["assigned_sales_id"] == b2
    rows = await _capaian(KSC, "2026-12", DEFN)
    assert (rows[b1]["sisa_piutang"], rows[b1]["lewat_tempo"]) == (500_000, 500_000), rows.get(b1)
    assert (rows.get(b2) or {}).get("sisa_piutang", 0) == 0 and (rows.get(b2) or {}).get("lewat_tempo", 0) == 0
    k2 = await sales_kpi(b2, "2026-12", KSC)
    assert (k2["ar_outstanding"], k2["overdue_amount"], k2["ar_ledger"]) == (0, 0, 0), k2
    k1 = await sales_kpi(b1, "2026-12", KSC)
    assert (k1["ar_outstanding"], k1["overdue_amount"], k1["ar_ledger"], k1["exposure"]) == (
        500_000, 500_000, 500_000, 0), k1
    beranda1 = await home_service.sales_home(b1, KSC)
    assert (beranda1["kpi"]["ar_outstanding"], beranda1["kpi"]["overdue_amount"]) == (500_000, 500_000)
    beranda2 = await home_service.sales_home(b2, KSC)
    assert beranda2["kpi"]["ar_outstanding"] == 0
    # papan tagih = O1-6: O-P tanpa tim & tanpa sales pesanan → penagih = pemilik toko sekarang (B2), sisa penuh
    papan1 = {c["id"]: c for c in beranda1["collections"]}
    papan2 = {c["id"]: c for c in beranda2["collections"]}
    assert p["id"] not in papan1, beranda1["collections"]
    assert (papan2[p["id"]]["ar_outstanding"], papan2[p["id"]]["overdue_amount"]) == (500_000, 500_000), papan2
    # papan dan daftar tagih sepakat soal penagih
    op = uji["op"]["id"]
    assert (await _daftar_tagih(db, b2)).get(op) == (b2, "penanggung_jawab")
    assert op not in await _daftar_tagih(db, b1)
    ringkas = {r["sales_id"]: r for r in (await home_service.ar_all_customers(KSC))["by_sales"]}
    assert (ringkas[b1]["ar_outstanding"], ringkas[b1]["overdue_amount"], ringkas[b1]["customers"]) == (
        500_000, 500_000, 1), ringkas[b1]
    assert b2 not in ringkas, ringkas.get(b2)


# ═══ U4 — pelanggan baru = belanja pertama di periode (tingkat toko) ═══════════════════════════════════════════════
@pytest.fixture(scope="module")
async def baru(db, akun):
    from services import customer_balance_service as cbs
    pt = await pt_uji("PLG9")
    d1 = await _sales(db, akun, "Sales D1 PLG9", pt)
    d2 = await _sales(db, akun, "Sales D2 PLG9", pt)
    t1 = await pelanggan(db, nama="Toko T1 PLG9", ent=pt, sales_id=d1, created_at="2026-10-10")
    t2 = await pelanggan(db, nama="Toko T2 PLG9", ent=pt, sales_id=d1, created_at="2026-11-05")
    t3 = await pelanggan(db, nama="Toko T3 PLG9", ent=pt, sales_id=d1, created_at="2026-09-02")
    t4 = await pelanggan(db, nama="Toko T4 PLG9", ent=pt, sales_id=d1, created_at="2026-10-01", status="merged")
    t5 = await pelanggan(db, nama="Toko T5 PLG9", ent=pt, sales_id=d1, created_at="2026-10-01")
    await _so(db, t1, 100_000, "2026-11-03", status="confirmed", lama=True)
    await _so(db, t3, 100_000, "2026-09-10", status="confirmed")
    await _so(db, t3, 100_000, "2026-11-12", status="confirmed")
    await _so(db, t4, 100_000, "2026-11-15", status="confirmed")
    await _so(db, t5, 100_000, "2026-10-20", status="confirmed", ent=KSC)
    await _so(db, t5, 100_000, "2026-11-20", status="confirmed")
    for cus in (t1, t2, t3, t4, t5):
        await cbs.refresh(cus["id"])
    return {"pt": pt, "d1": d1, "d2": d2, "t1": t1}


async def test_PLG9_U4_pelanggan_baru_belanja_pertama(db, baru):
    from services.customer_activity import pelanggan_baru
    from services.sales_force_service import sales_kpi
    pt, d1, d2 = baru["pt"], baru["d1"], baru["d2"]
    assert await pelanggan_baru(pt, "2026-11-01", "2026-11-30") == {d1: 1}
    assert await pelanggan_baru(pt, "2026-09-01", "2026-09-30") == {d1: 1}
    assert await pelanggan_baru(pt, "2026-10-01", "2026-10-31") == {}
    assert (await pelanggan_baru(KSC, "2026-10-01", "2026-10-31")).get(d1) == 1   # T5: belanja pertama di ent_ksc
    assert (await sales_kpi(d1, "2026-11", pt))["new_customers"] == 1
    assert (await sales_kpi(d2, "2026-11", pt))["new_customers"] == 0
    rows = await _capaian(pt, "2026-11", DEFN)
    assert rows[d1]["pelanggan_baru"] == 1 and (rows.get(d2) or {}).get("pelanggan_baru", 0) == 0, rows.get(d1)


async def test_PLG9_U5_pelanggan_baru_tidak_pindah(db, baru):
    from services.customer_activity import pelanggan_baru
    from services.sales_force_service import sales_kpi
    pt, d1, d2 = baru["pt"], baru["d1"], baru["d2"]
    await _pindah(baru["t1"]["id"], d2)
    assert (await db.customers.find_one({"id": baru["t1"]["id"]}, {"_id": 0}))["assigned_sales_id"] == d2
    assert await pelanggan_baru(pt, "2026-11-01", "2026-11-30") == {d1: 1}
    assert (await sales_kpi(d1, "2026-11", pt))["new_customers"] == 1
    assert (await sales_kpi(d2, "2026-11", pt))["new_customers"] == 0


# ═══ U6 — ruling: Capaian `pemilik_pelanggan` memakai pemilik toko pada TANGGAL PESANAN ════════════════════════════
async def test_PLG9_U6_pemilik_pelanggan_tanggal_pesanan(db, uji):
    b1, b2 = uji["b1"], uji["b2"]
    rows = await _capaian(KSC, "2026-12", {**DEFN, "pemilik_angka": "pemilik_pelanggan"})
    assert rows[b1]["uang_masuk"] == 400_000, rows.get(b1)
    assert (rows.get(b2) or {}).get("uang_masuk") in (0, None), rows.get(b2)
    assert (rows[b1]["sisa_piutang"], rows[b1]["lewat_tempo"]) == (500_000, 500_000), rows.get(b1)
    assert (rows.get(b2) or {}).get("sisa_piutang", 0) == 0


# ═══ U7 — penyempit per sales (KPI, beranda) = hitungan seluruh PT ═════════════════════════════════════════════════
async def test_PLG9_U7_penyempit_sales_sama(db, uji):
    from services.ar_aging_service import piutang_per_pesanan
    from services.atribusi_sales import per_sales, porsi_piutang
    semua = per_sales(porsi_piutang(await piutang_per_pesanan(KSC)))
    for k in ("r", "a1", "a2", "b1", "b2", "e"):
        sid = uji[k]
        sempit = per_sales(porsi_piutang(await piutang_per_pesanan(KSC, sales_id=sid)))
        assert sempit.get(sid) == semua.get(sid), (k, sempit.get(sid), semua.get(sid))
    assert (semua[uji["e"]]["outstanding"], semua[uji["e"]]["overdue"]) == (200_000 * SEN, 200_000 * SEN)


# ═══ U8 — papan tagih O1-6: penagih nonaktif → pemilik toko sekarang, sisa penuh ═══════════════════════════════════
async def test_PLG9_U8_papan_tagih_penagih_nonaktif(db, uji):
    from services.sales_force_service import sales_kpi
    g1, g2, g, og = uji["g1"], uji["g2"], uji["g"]["id"], uji["og"]["id"]
    # G1 aktif: sales pesanan tetap menagih pesanan lamanya walau toko sudah pindah ke G2
    assert (await _papan(g1)).get(g) == (300_000, 300_000)
    assert g not in await _papan(g2)
    assert (await _daftar_tagih(db, g1)).get(og) == (g1, "penanggung_jawab")
    await db.users.update_one({"id": g1}, {"$set": {"status": "inactive"}})
    try:
        assert (await _papan(g2)).get(g) == (300_000, 300_000)   # seluruh sisa, bukan porsi
        assert g not in await _papan(g1)
        assert (await _daftar_tagih(db, g2)).get(og) == (g2, "penanggung_jawab")
        # G1 (anggota tim) paling jauh tetap MELIHAT sebagai co-sales di daftar tagih; penagihnya G2
        pj, peran = (await _daftar_tagih(db, g1)).get(og, (g2, ""))
        assert pj == g2 and peran != "penanggung_jawab", (pj, peran)
        # angka piutang KPI tetap porsi atribusi (KP-6): milik G1, bukan G2
        assert (await sales_kpi(g1, "2026-12", KSC))["ar_outstanding"] == 300_000
        assert (await sales_kpi(g2, "2026-12", KSC))["ar_outstanding"] == 0
    finally:
        await db.users.update_one({"id": g1}, {"$set": {"status": "active"}})


# ═══ U9 — papan tagih pesanan tim: PIC menagih sisa penuh; KPI tetap dibagi ═══════════════════════════════════════
async def test_PLG9_U9_papan_tagih_tim_penuh(db, uji):
    from services.sales_force_service import sales_kpi
    a1, a2, t, ot = uji["a1"], uji["a2"], uji["t"]["id"], uji["ot"]["id"]
    assert (await _papan(a1)).get(t) == (1_000_000, 1_000_000)
    assert t not in await _papan(a2)   # co-sales: papan tanpa kolom peran → tidak ditampilkan
    assert (await _daftar_tagih(db, a1)).get(ot) == (a1, "penanggung_jawab")
    assert (await _daftar_tagih(db, a2)).get(ot) == (a1, "co_sales")
    assert (await sales_kpi(a1, "2026-12", KSC))["ar_outstanding"] == 700_000
    assert (await sales_kpi(a2, "2026-12", KSC))["ar_outstanding"] == 300_000
