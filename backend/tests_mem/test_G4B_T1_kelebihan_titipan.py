"""G4-B T1 (keputusan pemilik D2, 29 Nov: "Tombol 'Terima + kelebihan jadi titipan' di Lapor Bayar? Ya") — laporan bayar
yang melebihi sisa tagihan pesanan bisa DIBUAT (pelapor mengonfirmasi kelebihannya) dan DITERIMA Finance dengan
kelebihan menjadi titipan pelanggan, memakai mekanisme titipan yang sudah ada: kwitansi AR bernominal penuh laporan,
dialokasikan sebesar sisa tagihan pesanan; sisa tak teralokasi masuk titipan (`customers.deposit_balance`) dan keputusan
selisih `deposit` (dokumen SLB-, alasan "Pelanggan transfer berlebih") menjadi jejaknya. Terima biasa tetap menolak
laporan di atas sisa (409 pemandu).

Persiapan (pola `test_LB4_putus.py`): PT `ent_ksc`, rekening penerimaan transfer A, pelanggan, produk Rp 10.000/m, roll
100 m per pesanan; pesanan lewat API (tanpa PPN) lalu "Periksa & lepas" → `approved` + `pay_hold`. Laporan dibuat Admin
Sales (pelapor ≠ penerima) + satu PDF; Terima oleh Finance.

Hitung tangan (pesanan 100 m × Rp 10.000 = Rp 1.000.000, tanpa PPN, belum dikirim):
  U3 CBD — laporan 1.200.000 → kwitansi kas 1.200.000 ke A; alokasi = sisa 1.000.000 → pesanan lunas → lepas;
     tak teralokasi 1.200.000 − 1.000.000 = 200.000 → titipan pelanggan +200.000; jurnal kas kwitansi
     Dr 1-1100 1.200.000 / Cr 2-1400 Uang Muka Pelanggan 1.000.000 (bagian pesanan — belum dikirim, uang muka pesanan)
     + Cr 2-1400 200.000 (titipan); dua baris kredit akun yang sama, jumlah 1.200.000 = debit.
  U4 dua laporan (CBD): A 600.000 diterima biasa → sisa 400.000; B 700.000 (≤ sisa 1.000.000 saat dibuat, di atas sisa
     400.000 sesudah A) → alokasi 400.000, titipan 700.000 − 400.000 = 300.000.
  U5 DP50 (wajib 500.000) — laporan 1.200.000 → alokasi 1.000.000 (lunas penuh), titipan 200.000.

    python -m pytest backend/tests_mem/test_G4B_T1_kelebihan_titipan.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _unggahan_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("unggahan_g4b_t1"))
    yield
    mp.undo()


KSC = "ent_ksc"
TGL = "2026-11-24"
PDF = b"%PDF-1.4\n" + b"0" * 2048
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G4-B T1 tanpa PPN"}
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g4b1_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, **isi) -> str:
    body = {"account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
            "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"],
            "holder_name": "PT Kain Suka Cita", "entity_id": KSC, **isi}
    r = await klien.post("/api/bank-accounts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    A = await _rekening(klien, kepala_admin, name="BCA Penerimaan G4B1", account_number="414-555-6661",
                        show_on_documents=True)
    cus, adr, prd = _id("cus"), _id("adr"), _id("prd")
    await db.customers.insert_one({"id": cus, "name": "Toko G4B-1", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 41", "recipient_name": "Bu Uji",
                                                  "phone": "081200000041"}]})
    await db.products.insert_one({"id": prd, "sku": "G4B1-KAIN", "name": "Kain G4B-1", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_g4b1", "name": "Gudang G4B-1", "entity_id": KSC, "city": "Bandung"})
    sales = await akun("sales")
    sa = await akun("sales_admin")
    fin = await akun("finance")
    return {"h": kepala_admin, "A": A, "cus": cus, "adr": adr, "prd": prd, "sales": sales,
            "h_sa": await sesi(sa), "h_fin": await sesi(fin), "fin": fin}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _pesan(klien, db, siap, term: str = "CBD") -> dict:
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G4B1-{next(_n)}", "product_id": siap["prd"], "owner_entity_id": KSC,
        "warehouse_id": "wh_g4b1", "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G4B1", "created_at": now_iso()})
    body = {"customer_id": siap["cus"], "shipping_address_id": siap["adr"], "entity_id": KSC,
            "payment_term_code": term, "payment_method_code": "transfer", "receiving_account_id": siap["A"],
            "items": [{"product_id": siap["prd"], "quantity": 100, "unit": "meter"}], **TANPA_PPN}
    r = await klien.post("/api/sales-orders", headers=siap["h"], json=body)
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["grand_total"] == 1_000_000, so["grand_total"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": siap["sales"]["id"]}})   # FIXTURE
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur.get("status")
    return cur


def _isi(siap, amount: float, **lain) -> dict:
    return {"amount": amount, "transfer_date": TGL, "account_id": siap["A"], "method": "transfer",
            "reference_no": f"TRF-G4B1-{next(_n)}", "note": "uji G4-B T1", **lain}


async def _lapor_mentah(klien, siap, oid: str, amount: float, h=None, **lain):
    return await klien.post(f"/api/sales-orders/{oid}/payment-reports", headers=h or siap["h_sa"],
                            json=_isi(siap, amount, **lain))


async def _lapor(klien, siap, oid: str, amount: float, *, konfirmasi: bool = False, h=None) -> dict:
    lain = {"lebih_sisa_dikonfirmasi": True} if konfirmasi else {}
    r = await _lapor_mentah(klien, siap, oid, amount, h=h, **lain)
    assert r.status_code == 200, r.text
    rep = r.json()
    r = await klien.post(f"/api/payment-reports/{rep['id']}/attachments", headers=h or siap["h_sa"],
                         files={"file": ("bukti.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    return rep


async def _terima(klien, siap, lid: str, *, titipan: bool = False, h=None, key: str = ""):
    hdr = {**(h or siap["h_fin"]), **({"Idempotency-Key": key} if key else {})}
    body = {"kelebihan_titipan": True} if titipan else None
    return await klien.post(f"/api/payment-reports/{lid}/terima", headers=hdr, json=body)


async def _kwitansi(db, lid: str) -> list:
    return await db.ar_receipts.find({"payment_report_id": lid}, {"_id": 0}).to_list(10)


async def _laporan(db, lid: str) -> dict:
    return await db.payment_reports.find_one({"id": lid}, {"_id": 0})


async def _titipan(db, cus: str) -> float:
    c = await db.customers.find_one({"id": cus}, {"_id": 0, "deposit_balance": 1}) or {}
    return round(float(c.get("deposit_balance") or 0), 2)


async def _jurnal_kas(db, receipt_id: str) -> list:
    kas = await db.cash_transactions.find({"ref_type": "ar_receipt", "ref_id": receipt_id,
                                           "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(kas) == 1, kas
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas[0]["id"],
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert je, "jurnal kas kwitansi tidak ada"
    return sorted((b["account_code"], round(b.get("debit", 0), 2), round(b.get("credit", 0), 2)) for b in je["lines"])


# ── U1 — buat laporan di atas sisa: 409 berkode tanpa konfirmasi; dengan konfirmasi laporan terbentuk ────────────────
async def test_G4B_T1_U1_lapor_di_atas_sisa_butuh_konfirmasi(klien, db, siap):
    so = await _pesan(klien, db, siap)
    n = await db.payment_reports.count_documents({"order_id": so["id"]})
    r = await _lapor_mentah(klien, siap, so["id"], 1_200_000)
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "lebih_sisa", d
    assert d["message"] == ("Nominal Rp 1.200.000 melebihi sisa tagihan pesanan (Rp 1.000.000). Bila pelanggan memang "
                            "mentransfer lebih, kirim lagi dengan konfirmasi: kelebihan Rp 200.000 menjadi titipan "
                            "pelanggan saat Finance menerima laporan ini."), d
    assert await db.payment_reports.count_documents({"order_id": so["id"]}) == n      # tanpa tulisan
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    lap = await _laporan(db, rep["id"])
    assert (lap["status"], lap["amount"], lap["lebih_sisa_dikonfirmasi"]) == ("menunggu", 1_200_000, True), lap
    assert "melebihi sisa tagihan" in lap["status_history"][0]["note"], lap["status_history"]
    # Laporan tepat sisa tetap tanpa konfirmasi (perilaku lama).
    so2 = await _pesan(klien, db, siap)
    r = await _lapor_mentah(klien, siap, so2["id"], 1_000_000)
    assert r.status_code == 200, r.text
    assert "lebih_sisa_dikonfirmasi" not in await _laporan(db, r.json()["id"])


# ── U2 — Terima biasa di atas sisa → 409 pemandu, tanpa klaim & tanpa kwitansi ──────────────────────────────────────
async def test_G4B_T1_U2_terima_biasa_di_atas_sisa_409_pemandu(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    r = await _terima(klien, siap, rep["id"])
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == ("Nominal laporan melebihi sisa tagihan pesanan (Rp 1.000.000). Pakai “Terima + "
                                  "kelebihan jadi titipan”, atau tolak bila nominalnya salah."), r.text
    lap = await _laporan(db, rep["id"])
    assert lap["status"] == "menunggu" and "claim" not in lap and len(lap["status_history"]) == 1
    assert await _kwitansi(db, rep["id"]) == []


# ── U3 — Terima + kelebihan jadi titipan: kwitansi penuh, alokasi sisa, titipan, keputusan berjejak, jurnal ─────────
async def test_G4B_T1_U3_terima_kelebihan_jadi_titipan(klien, db, siap):
    so = await _pesan(klien, db, siap)
    titipan_awal = await _titipan(db, siap["cus"])
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    r = await _terima(klien, siap, rep["id"], titipan=True)
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["released"], j["waiting_bank"], j["lebih_bayar_titipan"]) == (True, False, 200_000), j
    assert j["report"]["status"] == "diterima" and j["report"]["lebih_bayar_titipan"] == 200_000, j["report"]
    [kw] = await _kwitansi(db, rep["id"])
    assert (kw["amount"], kw["entity_id"], kw["account_id"]) == (1_200_000, KSC, siap["A"]), kw
    assert [(a["order_id"], a["applied"]) for a in kw["allocations"]] == [(so["id"], 1_000_000)], kw["allocations"]
    assert (kw["applied_total"], kw["unapplied_amount"]) == (1_000_000, 200_000), kw
    assert await _titipan(db, siap["cus"]) == round(titipan_awal + 200_000, 2)
    # Jejak: keputusan selisih "simpan sebagai deposit pelanggan" untuk kwitansi ini, PT pesanan, alasan berlabel.
    v = kw["variance"]
    assert (v["direction"], v["delta"], v["decision_kind"], v["decision_status"], v["resolved"]) == (
        "over", 200_000, "deposit", "done", True), v
    d = await db.payment_variance_decisions.find_one({"id": v["decision_id"]}, {"_id": 0})
    assert (d["kind"], d["amount"], d["entity_id"], d["reason_code"], d["status"]) == (
        "deposit", 200_000, KSC, "customer_overtransfer", "done"), d
    assert rep["number"] in d["note"], d["note"]
    assert await _jurnal_kas(db, kw["id"]) == [("1-1100", 1_200_000, 0), ("2-1400", 0, 200_000),
                                               ("2-1400", 0, 1_000_000)]
    cur = await _so(db, so["id"])
    assert cur["status"] == "confirmed" and "pay_hold" not in cur and cur["paid_total"] == 1_000_000, cur.get("status")
    lap = await _laporan(db, rep["id"])
    assert "kelebihan Rp 200.000 jadi titipan pelanggan" in lap["status_history"][-1]["note"], lap["status_history"]
    notif = await db.notifications.find({"type": "lapor_bayar_diterima", "ref": {"$regex": f"^{rep['id']}"}},
                                        {"_id": 0}).to_list(10)
    assert notif and all("titipan pelanggan" in x["body"] for x in notif), notif
    audit = await db.audit_logs.find_one({"action": "payment_report_accepted", "entity_id": rep["id"]}, {"_id": 0})
    assert audit and (audit.get("after") or {}).get("lebih_bayar_titipan") == 200_000, audit


# ── U4 — multi-laporan: A diterima biasa, B melebihi sisa sesudahnya → titipan selisihnya ───────────────────────────
async def test_G4B_T1_U4_dua_laporan_kedua_jadi_titipan(klien, db, siap):
    so = await _pesan(klien, db, siap)
    a = await _lapor(klien, siap, so["id"], 600_000)
    b = await _lapor(klien, siap, so["id"], 700_000, konfirmasi=False)   # 700.000 ≤ sisa 1.000.000 saat dibuat
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin"])
    assert r.status_code == 200, r.text
    baris = {x["id"]: x for x in r.json()["items"]}
    assert (baris[b["id"]]["sisa_tagihan"], baris[b["id"]]["lebih_bayar"], baris[b["id"]]["ada_kelebihan"]) == (
        1_000_000, 0, False), baris[b["id"]]
    r = await _terima(klien, siap, a["id"])
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=siap["h_fin"])
    baris = {x["id"]: x for x in r.json()["items"]}
    assert (baris[b["id"]]["sisa_tagihan"], baris[b["id"]]["lebih_bayar"], baris[b["id"]]["ada_kelebihan"]) == (
        400_000, 300_000, True), baris[b["id"]]
    assert baris[b["id"]]["pt_nama"]              # konfirmasi uang menyebut PT (N5)
    assert "sisa_tagihan" not in baris[a["id"]]   # laporan yang sudah diputus tidak membawa angka sisa
    r = await _terima(klien, siap, b["id"])
    assert r.status_code == 409 and "(Rp 400.000)" in r.json()["detail"], r.text
    r = await _terima(klien, siap, b["id"], titipan=True)
    assert r.status_code == 200, r.text
    assert r.json()["lebih_bayar_titipan"] == 300_000
    [kw] = await _kwitansi(db, b["id"])
    assert [(x["order_id"], x["applied"]) for x in kw["allocations"]] == [(so["id"], 400_000)]
    assert (await _so(db, so["id"]))["paid_total"] == 1_000_000


# ── U5 — DP50: kelebihan di atas seluruh sisa pesanan (bukan di atas DP) ────────────────────────────────────────────
async def test_G4B_T1_U5_dp50_lunas_penuh_ditambah_titipan(klien, db, siap):
    so = await _pesan(klien, db, siap, term="DP50")
    assert so["pay_hold"]["required"] == 500_000
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    r = await _terima(klien, siap, rep["id"], titipan=True)
    assert r.status_code == 200, r.text
    assert (r.json()["released"], r.json()["lebih_bayar_titipan"]) == (True, 200_000), r.json()
    [kw] = await _kwitansi(db, rep["id"])
    assert (kw["applied_total"], kw["unapplied_amount"]) == (1_000_000, 200_000)
    # Laporan DP 700.000 (di atas wajib 500.000 tetapi di bawah sisa 1.000.000): Terima biasa, tanpa titipan.
    so2 = await _pesan(klien, db, siap, term="DP50")
    rep2 = await _lapor(klien, siap, so2["id"], 700_000)
    r = await _terima(klien, siap, rep2["id"])
    assert r.status_code == 200 and r.json()["lebih_bayar_titipan"] == 0, r.text


# ── U6 — Tolak laporan di atas sisa tetap bisa (tanpa uang) ─────────────────────────────────────────────────────────
async def test_G4B_T1_U6_tolak_laporan_di_atas_sisa(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    r = await klien.post(f"/api/payment-reports/{rep['id']}/tolak", headers=siap["h_fin"],
                         json={"reason": "Nominal salah ketik"})
    assert r.status_code == 200 and r.json()["status"] == "ditolak", r.text
    assert await _kwitansi(db, rep["id"]) == []


# ── U7 — pesanan sudah lunas: titipan penuh tidak lewat Lapor Bayar (409, tanpa alokasi FIFO ke pesanan lain) ─────────
async def test_G4B_T1_U7_pesanan_lunas_409_tanpa_kwitansi(klien, db, siap):
    so = await _pesan(klien, db, siap)
    lain = await _pesan(klien, db, siap)                     # pesanan terbuka lain milik pelanggan yang sama
    a = await _lapor(klien, siap, so["id"], 1_000_000)
    b = await _lapor(klien, siap, so["id"], 500_000)
    assert (await _terima(klien, siap, a["id"])).status_code == 200
    n_kw = await db.ar_receipts.count_documents({"customer_id": siap["cus"]})
    r = await _terima(klien, siap, b["id"], titipan=True)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == ("Tagihan pesanan ini sudah lunas — tidak ada bagian laporan yang bisa dialokasikan. "
                                  "Tolak laporan ini, lalu catat uangnya sebagai titipan lewat kwitansi Finance."), r.text
    assert await db.ar_receipts.count_documents({"customer_id": siap["cus"]}) == n_kw
    assert (await _so(db, lain["id"])).get("paid_total", 0) == 0
    assert (await _laporan(db, b["id"]))["status"] == "menunggu"


# ── U8 — kirim ulang kunci sama = satu kwitansi; bendera titipan pada laporan tanpa kelebihan = Terima biasa ─────────
async def test_G4B_T1_U8_kirim_ulang_satu_kwitansi_dan_bendera_tanpa_kelebihan(klien, db, siap):
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    key = _id("idem")
    a = await _terima(klien, siap, rep["id"], titipan=True, key=key)
    b = await _terima(klien, siap, rep["id"], titipan=True, key=key)
    assert a.status_code == 200 and b.status_code == 200 and b.headers.get("X-Idempotent-Replay") == "true", b.text
    assert len(await _kwitansi(db, rep["id"])) == 1
    so2 = await _pesan(klien, db, siap)
    rep2 = await _lapor(klien, siap, so2["id"], 1_000_000)
    r = await _terima(klien, siap, rep2["id"], titipan=True)
    assert r.status_code == 200 and r.json()["lebih_bayar_titipan"] == 0, r.text
    [kw] = await _kwitansi(db, rep2["id"])
    assert kw["unapplied_amount"] == 0 and (kw.get("variance") or {}).get("direction") == "none", kw


# ── U9 — angka sisa & kelebihan di daftar ikut disamarkan tanpa izin lihat harga jual (redaktor nominal G3-C) ─────────
async def test_G4B_T1_U9_sisa_dan_kelebihan_disamarkan_tanpa_izin_nominal(klien, db, siap, akun, sesi,
                                                                          peran_tanpa_acuan):
    import nominal_registry as nr
    so = await _pesan(klien, db, siap)
    rep = await _lapor(klien, siap, so["id"], 1_200_000, konfirmasi=True)
    rid = await peran_tanpa_acuan({"order": ["view"], "payment_report": ["decide"]}, label="Finance Tersamar G4B")
    h = await sesi(await akun(rid))
    r = await klien.get(f"/api/sales-orders/{so['id']}/payment-reports", headers=h)
    assert r.status_code == 200, r.text
    baris = next(x for x in r.json()["items"] if x["id"] == rep["id"])
    assert (baris["sisa_tagihan"], baris["lebih_bayar"], baris["amount"]) == (nr.MASK, nr.MASK, nr.MASK), baris
    assert baris["ada_kelebihan"] is True   # penanda (bukan angka) tetap terbaca: tombolnya tetap ada
