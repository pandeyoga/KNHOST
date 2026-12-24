"""G5-D — Capaian Insentif: sisa piutang per sales dan pencocokan kas tidak lagi membaca seluruh pesanan lunas & kwitansi PT."""
import pytest

from tests_mem.g5d_catat import catat

PT = "ent_g5d_cap"
LUNAS = 60


def _bayar(jumlah, tgl, **k):
    return {"id": f"pay_{tgl}_{jumlah}", "kind": "kas", "amount": jumlah, "date": tgl, "created_at": f"{tgl}T02:00:00+00:00", **k}


def _pesanan(i, nilai, bayar, status="paid", **k):
    return {"id": f"so_g5dc_{i}", "number": f"SO-G5DC-{i}", "entity_id": PT, "customer_id": f"cust_g5dc_{i % 4}", "customer_name": "Toko", "status": "done",
            "payment_status": status, "grand_total": nilai, "payments": bayar, "sales_id": f"u_g5dc_{i % 3}", "payment_term_code": "NET30",
            "created_at": "2026-05-02T03:00:00+00:00", "sales_attribution": {"rows": [{"sales_id": f"u_g5dc_{i % 3}", "pct": 100}]}, **k}


def _jadwal(i, nilai, asal="term", **k):
    return {"id": f"pyp_g5dc_{i}{k.pop('ekor', '')}", "entity_id": PT, "doc_type": "sales_order", "doc_id": f"so_g5dc_{i}", "origin": asal, "status": k.pop("status", "active"),
            "created_at": "2026-05-03T03:00:00+00:00", "lines": [{"kind": "shipment", "label": f"SJ {i}-{n}", "amount": v, "seq": n, "line_id": f"l{i}_{n}", "source_type": "shipment",
                                                                  "source_id": f"SJ-{i}-{n}", "billed_at": "2026-05-05", "due_date": "2026-06-04"} for n, v in enumerate(nilai, 1)], **k}


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    await db.customers.insert_many([{"id": f"cust_g5dc_{n}", "name": f"Toko {n}", "entity_id": PT, "assigned_sales_id": f"u_g5dc_{n % 3}", "payment_profile": {}} for n in range(4)])
    so = [_pesanan(i, 1000 + i, [_bayar(1000 + i, "2026-05-20")]) for i in range(LUNAS)]
    pl = [_jadwal(i, [600, 400 + i]) for i in range(LUNAS)]
    khusus = [
        (_pesanan(100, 5000, [_bayar(5000, "2026-08-10")]), [_jadwal(100, [5000])]),                                   # lunas sesudah posisi
        (_pesanan(101, 5000, [_bayar(2000, "2026-05-20"), _bayar(3000, "2026-08-10")]), [_jadwal(101, [2500, 2500])]),  # sebagian sesudahnya
        (_pesanan(102, 5000, [_bayar(5000, "2026-05-20")]), []),                                                       # tanpa jadwal tersimpan
        (_pesanan(103, 5000, [_bayar(5000, "2026-05-20")]), [_jadwal(103, [5000, 700])]),                              # jadwal melebihi bayaran
        (_pesanan(104, 5000, [_bayar(5000, "2026-05-20"), _bayar(-1500, "2026-06-10")]), [_jadwal(104, [5000])]),       # pembayaran dibalik
        (_pesanan(105, 5000, [_bayar(3000, "2026-05-20")], status="partial"), [_jadwal(105, [5000])]),                 # belum lunas
        (_pesanan(106, 5000, [_bayar(5000, "2026-05-20")], extra_billing_lines=[{"gross": 250}]), [_jadwal(106, [5000])]),   # tagihan tambahan
        (_pesanan(107, 5000, [_bayar(5000, "2026-05-20")]), [_jadwal(107, [5000]), _jadwal(107, [6000], ekor="b", asal="manual")]),   # dua jadwal hidup
        (_pesanan(108, 5000, [_bayar(5000, "2026-05-20")]), [_jadwal(108, [5000]), _jadwal(108, [9000], ekor="b", status="void")]),   # jadwal batal
        (_pesanan(109, 5000, [_bayar(4000, "2026-05-20"), _bayar(1000, "2026-05-21", gl_bucket="nota_tangguh")]), [_jadwal(109, [5000])]),
    ]
    for o, p in khusus:
        so.append(o)
        pl += p
    await db.sales_orders.insert_many(so)
    await db.payment_plans.insert_many(pl)


def _ringkas(rows):
    return sorted((r["order_id"], r["outstanding"], r["overdue"], r["ar_ledger"], r["hari_lewat"], tuple(map(tuple, r["atribusi"]))) for r in rows)


async def test_piutang_per_tanggal_sama_tanpa_memuat_semua_pesanan_lunas(isi, db, monkeypatch):
    from services import ar_aging_service as ar
    asli = getattr(ar, "_lunas_perlu_dihitung", None)

    async def semua(entity_id, per, saring):   # cara lama: setiap pesanan lunas dihitung ulang
        return [o["id"] async for o in db.sales_orders.find({"entity_id": PT, "payment_status": "paid"}, {"_id": 0, "id": 1})]
    for per in ("2026-05-15", "2026-06-30", "2026-09-01", "2026-12-24"):
        monkeypatch.setattr(ar, "_lunas_perlu_dihitung", semua, raising=False)
        lama = _ringkas(await ar.piutang_per_pesanan(PT, per))
        lama_umur = await ar.aging_report(PT, as_of=per)
        if asli:
            monkeypatch.setattr(ar, "_lunas_perlu_dihitung", asli)
        with catat(monkeypatch, db) as c:
            assert _ringkas(await ar.piutang_per_pesanan(PT, per)) == lama, per
        assert lama, per
        baru = await ar.aging_report(PT, as_of=per)
        assert (baru["customers"], baru["totals"]) == (lama_umur["customers"], lama_umur["totals"]), per
        penuh = [b for b in c.baca("sales_orders") if b.cara == "find" and (b.kolom or {}).get("payments") == 1]
        if per > "2026-06":
            assert sum(b.dokumen for b in penuh) < 15, f"{per}: pesanan lunas dimuat lengkap"


async def test_pencocokan_pencairan_hanya_membaca_bulannya(isi, db, monkeypatch):
    from services import incentive_facts as f
    kw, kas = [], []
    for i in range(80):
        bln = f"2026-{1 + i % 8:02d}"
        kw.append({"id": f"ar_g5dc_{i}", "number": f"KW-{i}", "entity_id": PT, "amount": 100, "applied_total": 100, "receipt_date": f"{bln}-10", "status": "posted"})
        kas.append({"id": f"cash_g5dc_{i}", "entity_id": PT, "ref_type": "ar_receipt", "ref_id": f"ar_g5dc_{i}", "direction": "in", "amount": 100, "txn_date": f"{bln}-10", "status": "posted"})
    kw += [{"id": "ar_g5dc_batal", "number": "KW-BATAL", "entity_id": PT, "amount": 70, "applied_total": 0, "receipt_date": "2026-01-05", "status": "void", "voided_at": "2026-03-31T18:00:00+00:00"},
           {"id": "ar_g5dc_tepi", "number": "KW-TEPI", "entity_id": PT, "amount": 30, "applied_total": 0, "receipt_date": "2026-03-31T18:30:00+00:00", "status": "posted"},   # 1 April WIB
           {"id": "ar_g5dc_kosong", "number": "KW-KOSONG", "entity_id": PT, "amount": 40, "applied_total": 0, "receipt_date": "", "created_at": "2026-04-09T03:00:00+00:00", "status": "posted"},
           {"id": "ar_g5dc_lain", "number": "KW-LAIN", "entity_id": PT, "amount": 55, "applied_total": 0, "receipt_date": "2026-01-15", "status": "posted"}]
    kas += [{"id": "cash_g5dc_batal", "entity_id": PT, "ref_type": "ar_receipt", "ref_id": "ar_g5dc_batal", "direction": "in", "amount": 70, "txn_date": "2026-01-05", "status": "void",
             "updated_at": "2026-04-02T03:00:00+00:00"},
            {"id": "cash_g5dc_lain", "entity_id": PT, "ref_type": "ar_receipt", "ref_id": "ar_g5dc_lain", "direction": "in", "amount": 55, "txn_date": "2026-04-15", "status": "posted"}]
    await db.ar_receipts.insert_many(kw)
    await db.cash_transactions.insert_many(kas)
    with catat(monkeypatch, db) as c:
        r = await f.reconcile_collections(PT, "2026-04")
    # April WIB: 10 kwitansi biasa (1.000) + tepi 30 + tanpa tanggal 40 − batal 70 (1 April WIB); kas: 1.000 − 70 + kas bulan lain 55
    assert (r["kwitansi"], r["kas"]) == (1000, 985), r
    sebab = {x["receipt_id"]: x["receipt_number"] for x in r["penyebab"]}
    assert sebab["ar_g5dc_lain"] == "KW-LAIN", "nomor kwitansi bulan lain tetap disebut"
    assert sum(b.dokumen for b in c.baca("ar_receipts")) < 25 and sum(b.dokumen for b in c.baca("cash_transactions")) < 20


async def test_tabel_dulu_piutang_menyusul(isi, klien, kepala_admin):
    url, h = "/api/incentive/achievement", {**kepala_admin, "X-Entity-Id": "ent_ksc"}
    p = {"period_type": "month", "group_by": "sales"}
    dulu = (await klien.get(url, headers=h, params={**p, "ringan": True})).json()
    penuh = (await klien.get(url, headers=h, params=p)).json()
    assert dulu["piutang_menyusul"] is True and penuh["piutang_menyusul"] is False
    assert dulu["totals"]["sisa_piutang"] is None and all(r["sisa_piutang"] is None and r["lewat_tempo"] is None for r in dulu["rows"])
    buang = lambda r: {k: v for k, v in r.items() if k not in ("sisa_piutang", "lewat_tempo", "has_numbers")}   # noqa: E731
    isi_penuh = {r["key"]: buang(r) for r in penuh["rows"]}
    assert dulu["rows"] and all(buang(r) == isi_penuh[r["key"]] for r in dulu["rows"])
    per_pelanggan = (await klien.get(url, headers=h, params={**p, "group_by": "customer", "ringan": True})).json()
    assert per_pelanggan["piutang_menyusul"] is False
