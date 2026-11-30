"""G5-A T1 (keputusan pemilik M1, 29 Nov: "Titipan dibatasi ke PT yang menerimanya") — BUKU TITIPAN PELANGGAN PER PT.

Dulu titipan pelanggan satu angka (`customers.deposit_balance`) dan bisa dipakai di kwitansi PT mana pun: titipan Rp 5 jt
diterima PT A lalu dipakai membayar pesanan PT B → buku PT B minus, buku PT A lebih (10-DP-01). Sekarang titipan per
(pelanggan, PT) di `customers.titipan_per_pt`; `deposit_balance` tetap jumlah semua PT; titipan lama (tanpa buku PT)
dibaca sebagai milik PT pemilik data pelanggan.

Persiapan (ALUR lewat API kecuali FIXTURE): PT A = `ent_ksc` (PT pemilik data pelanggan), PT B = `ent_kanda`; rekening
transfer di kedua PT; pelanggan C (pemilik A, tanpa pesanan) dan L (pemilik A, titipan lama Rp 300.000 = FIXTURE langsung
di `deposit_balance`); pesanan terkirim Rp 100.000 di A untuk C dan L = FIXTURE (`gl_service.post_sales_order`).

Hitung tangan:
  U1  kwitansi transfer Rp 500.000 untuk C di B, tanpa pesanan terbuka → titipan B 500.000, A 0; jumlah 500.000.
  U2  kwitansi di A memakai titipan 100.000 untuk pesanan A → 400 "Titipan pelanggan di PT ini tidak cukup (tersedia
      Rp 0)" (dulu lolos: titipan B dipakai di A); tidak ada kwitansi, titipan B tetap 500.000.
  U3  L: titipan lama 300.000 → A 300.000, B 0. Pakai 100.000 di B → 400. Pakai 100.000 di A untuk pesanan A →
      A 200.000, jumlah 200.000; buku PT A tidak bertambah baris (yang berkurang titipan lama).
  U4  batal kwitansi U1 → titipan B 0, jumlah 0.
  U5  C: kwitansi A Rp 50.000 tanpa pesanan terbuka di A? (pesanan A ada) → dipakai pesanan dulu. Maka: kwitansi A
      Rp 150.000 → 100.000 melunasi pesanan A, 50.000 titipan A; kwitansi kedua di A memakai titipan 50.000 untuk pesanan
      A baru lalu dibatalkan → titipan A kembali 50.000.
  U8  pesanan CBD Rp 200.000 di B dibayar penuh lalu dibatalkan → uang muka pindah ke titipan B (+200.000), bukan A.
  U10 kasus "kembalikan dana pelanggan" di A senilai 100.000 sedangkan titipan A 50.000 (B 200.000) → ditolak.
  U11 `/customers/{id}/balance?entity_id=B` → `deposit_balance` 200.000 (dulu 0: hanya PT pemilik data).
  U12 Laporan Uang Muka Pelanggan PT B memuat C dengan titipan 200.000 (dulu tersaring: pelanggan milik PT A).
  U13 `/ar-receipts/deposit?entity_id=` per PT; Semua PT → baris per PT, tanpa angka gabungan.

    python -m pytest backend/tests_mem/test_G5A_T1_titipan_per_pt.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import ast
import itertools
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

A, B = "ent_ksc", "ent_kanda"
REPO = Path(__file__).resolve().parents[2]
_n = itertools.count(1)
SIMPAN: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g5a1_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, eid: str, nama: str, nomor: str) -> str:
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": nama,
        "account_number": nomor, "holder_name": "PT Uji", "entity_id": eid})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.fixture(scope="module")
async def siap(klien, db, sesi):
    hA = await sesi("admin@kainnusantara.id", entitas=A)
    hB = await sesi("admin@kainnusantara.id", entitas=B)
    await _rekening(klien, hA, A, "BCA G5A1 A", "551-000-0001")
    await _rekening(klien, hB, B, "BCA G5A1 B", "551-000-0002")
    C, L = _id("cus"), _id("cus")
    await db.customers.insert_one({"id": C, "name": "Toko G5A1 C", "entity_id": A, "status": "active"})   # FIXTURE
    await db.customers.insert_one({"id": L, "name": "Toko G5A1 L", "entity_id": A, "status": "active",
                                   "deposit_balance": 300_000.0})                                     # FIXTURE lama
    return {"hA": hA, "hB": hB, "C": C, "L": L}


async def _pesanan_terkirim(db, cid: str, eid: str, total: float = 100_000) -> dict:
    """FIXTURE: pesanan terkirim bersisa `total` + jurnal pendapatannya (Dr Piutang / Cr Pendapatan)."""
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G5A1-{next(_n)}", "entity_id": eid, "customer_id": cid,
          "customer_name": "Toko", "status": "shipped", "grand_total": float(total), "ppn_amount": 0.0,
          "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "NET30", "items": [],
          "created_at": now_iso(), "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))
    assert await gl.post_sales_order(so)
    return so


async def _kwitansi(klien, h, cid: str, eid: str, amount: float, **isi):
    body = {"customer_id": cid, "amount": amount, "method": "transfer", "entity_id": eid,
            "reference_no": f"TRF-G5A1-{next(_n)}", "notes": "uji G5-A T1", **isi}
    return await klien.post("/api/ar-receipts", headers=h, json=body)


async def _titipan(db, cid: str, eid: str) -> float:
    from services import customer_deposit_service as cds
    c = await db.customers.find_one({"id": cid}, {"_id": 0})
    return cds.saldo_dari(c, eid)


async def _jumlah(db, cid: str) -> float:
    c = await db.customers.find_one({"id": cid}, {"_id": 0, "deposit_balance": 1})
    return round(float(c.get("deposit_balance") or 0), 2)


async def test_G5A_T1_U1_kelebihan_kwitansi_jadi_titipan_PT_kwitansi(klien, db, siap):
    r = await _kwitansi(klien, siap["hB"], siap["C"], B, 500_000)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["entity_id"] == B and j["unapplied_amount"] == 500_000
    assert await _titipan(db, siap["C"], B) == 500_000
    assert await _titipan(db, siap["C"], A) == 0
    assert await _jumlah(db, siap["C"]) == 500_000
    SIMPAN["u1"] = j


async def test_G5A_T1_U2_titipan_PT_lain_tidak_bisa_dipakai(klien, db, siap):
    so = await _pesanan_terkirim(db, siap["C"], A)
    n0 = await db.ar_receipts.count_documents({"customer_id": siap["C"]})
    r = await _kwitansi(klien, siap["hA"], siap["C"], A, 0, use_deposit_amount=100_000,
                        allocations=[{"order_id": so["id"], "amount": 100_000}])
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "Titipan pelanggan di PT ini tidak cukup (tersedia Rp 0)."
    assert await db.ar_receipts.count_documents({"customer_id": siap["C"]}) == n0
    assert await _titipan(db, siap["C"], B) == 500_000
    SIMPAN["so_c_a"] = so


async def test_G5A_T1_U3_titipan_lama_milik_PT_pemilik_data(klien, db, siap):
    L = siap["L"]
    assert await _titipan(db, L, A) == 300_000
    assert await _titipan(db, L, B) == 0
    so_b = await _pesanan_terkirim(db, L, B)
    r = await _kwitansi(klien, siap["hB"], L, B, 0, use_deposit_amount=100_000,
                        allocations=[{"order_id": so_b["id"], "amount": 100_000}])
    assert r.status_code == 400, r.text
    so_a = await _pesanan_terkirim(db, L, A)
    r = await _kwitansi(klien, siap["hA"], L, A, 0, use_deposit_amount=100_000,
                        allocations=[{"order_id": so_a["id"], "amount": 100_000}])
    assert r.status_code == 200, r.text
    assert await _titipan(db, L, A) == 200_000
    assert await _jumlah(db, L) == 200_000
    c = await db.customers.find_one({"id": L}, {"_id": 0})
    assert not (c.get("titipan_per_pt") or {}).get(A), c.get("titipan_per_pt")   # yang berkurang titipan lama


async def test_G5A_T1_U4_batal_kwitansi_menarik_titipan_PT_kwitansi(klien, db, siap):
    rid = SIMPAN["u1"]["id"]
    r = await klien.post(f"/api/ar-receipts/{rid}/void", headers=siap["hB"], params={"reason": "uji G5-A T1"})
    assert r.status_code == 200, r.text
    assert await _titipan(db, siap["C"], B) == 0
    assert await _jumlah(db, siap["C"]) == 0


async def test_G5A_T1_U5_batal_kwitansi_mengembalikan_titipan_yang_dipakai_ke_PT_nya(klien, db, siap):
    C = siap["C"]
    r = await _kwitansi(klien, siap["hA"], C, A, 150_000)          # pesanan A 100.000 lunas, 50.000 titipan A
    assert r.status_code == 200, r.text
    assert await _titipan(db, C, A) == 50_000
    so2 = await _pesanan_terkirim(db, C, A, 80_000)
    r = await _kwitansi(klien, siap["hA"], C, A, 0, use_deposit_amount=50_000,
                        allocations=[{"order_id": so2["id"], "amount": 50_000}])
    assert r.status_code == 200, r.text
    assert await _titipan(db, C, A) == 0
    r = await klien.post(f"/api/ar-receipts/{r.json()['id']}/void", headers=siap["hA"], params={"reason": "uji"})
    assert r.status_code == 200, r.text
    assert await _titipan(db, C, A) == 50_000
    assert await _titipan(db, C, B) == 0


async def test_G5A_T1_U8_pesanan_batal_uang_muka_ke_titipan_PT_pesanan(klien, db, siap):
    C = siap["C"]
    so = {"id": _id("so"), "number": f"SO-G5A1-B-{next(_n)}", "entity_id": B, "customer_id": C,
          "customer_name": "Toko G5A1 C", "status": "confirmed", "grand_total": 200_000.0, "ppn_amount": 0.0,
          "payments": [], "paid_total": 0, "payment_status": "unpaid", "payment_term_code": "CBD", "items": [],
          "created_at": now_iso()}                                                                      # FIXTURE
    await db.sales_orders.insert_one(dict(so))
    r = await _kwitansi(klien, siap["hB"], C, B, 200_000, allocations=[{"order_id": so["id"], "amount": 200_000}])
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=siap["hB"],
                         json={"reason": "Pelanggan membatalkan pesanan uji G5-A"})
    assert r.status_code == 200, r.text
    assert round(float(r.json()["advance_to_deposit"]), 2) == 200_000
    assert await _titipan(db, C, B) == 200_000
    assert await _titipan(db, C, A) == 50_000


async def test_G5A_T1_U10_kasus_kembalikan_dana_dibatasi_titipan_PT_kasus(db, siap):
    from services import finance_case_actions as fca
    case = {"id": "fc_uji", "number": "KAS-UJI", "entity_id": A, "customer_id": siap["C"]}
    with pytest.raises(fca.CaseActionError) as e:
        await fca._cek_refund_pelanggan(case, {"amount": 100_000, "customer_id": siap["C"]})   # noqa: SLF001
    assert "50.000" in str(e.value)


async def test_G5A_T1_U11_saldo_tersimpan_titipan_per_PT(klien, siap):
    r = await klien.get(f"/api/customers/{siap['C']}/balance", headers=siap["hB"], params={"entity_id": B})
    assert r.status_code == 200, r.text
    assert r.json()["deposit_balance"] == 200_000
    r = await klien.get(f"/api/customers/{siap['C']}/balance", headers=siap["hA"], params={"entity_id": A})
    assert r.json()["deposit_balance"] == 50_000


async def test_G5A_T1_U12_laporan_uang_muka_PT_titipan(klien, siap):
    r = await klien.get("/api/ar/advance-report", headers=siap["hB"], params={"entity_id": B})
    assert r.status_code == 200, r.text
    row = next((x for x in r.json()["rows"] if x["customer_id"] == siap["C"]), None)
    assert row and row["deposit_balance"] == 200_000, r.json()["rows"]
    r = await klien.get("/api/ar/advance-report", headers=siap["hA"], params={"entity_id": A})
    row = next((x for x in r.json()["rows"] if x["customer_id"] == siap["C"]), None)
    assert row and row["deposit_balance"] == 50_000


async def test_G5A_T1_U13_form_kwitansi_hanya_titipan_PT_itu(klien, sesi, siap):
    r = await klien.get("/api/ar-receipts/deposit", headers=siap["hB"], params={"customer_id": siap["C"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["entity_id"], j["deposit_balance"]) == (B, 200_000)
    r = await klien.get("/api/ar-receipts/deposit", headers=siap["hA"],
                        params={"customer_id": siap["C"], "entity_id": A})
    assert r.json()["deposit_balance"] == 50_000
    semua = await sesi("admin@kainnusantara.id", entitas="all")
    r = await klien.get("/api/ar-receipts/deposit", headers=semua, params={"customer_id": siap["C"]})
    j = r.json()
    assert j["entity_id"] == "all" and j["deposit_balance"] is None
    per = {x["entity_id"]: x["deposit_balance"] for x in j["by_entity"]}
    assert (per[A], per[B]) == (50_000, 200_000)
    assert all(v == 0 for e, v in per.items() if e not in (A, B)), per          # PT lain tanpa titipan


def test_G5A_T1_U14_semua_penulis_titipan_menyebut_PT():
    """Penjaga statik: setiap panggilan `_adjust_deposit`/`adjust_deposit` di backend menyebut PT (argumen ketiga atau
    `entity_id=`) — penulis titipan baru tidak bisa lupa PT."""
    salah = []
    for f in (REPO / "backend").rglob("*.py"):
        if "tests" in f.parts or "tests_mem" in f.parts:
            continue
        try:
            pohon = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for n in ast.walk(pohon):
            if isinstance(n, ast.Call):
                nama = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                if nama in ("_adjust_deposit", "adjust_deposit"):
                    if len(n.args) < 3 and not any(k.arg == "entity_id" for k in n.keywords):
                        salah.append(f"{f.relative_to(REPO)}:{n.lineno}")
    assert not salah, salah


async def _sidik(db) -> list:
    return [c async for c in db.customers.find({}, {"_id": 0}).sort("id", 1)]


async def test_G5A_T1_U15_skrip_mode_lapor_tidak_menulis_lalu_apply_tanpa_ubah_saldo(db, siap):
    sys.path.insert(0, str(REPO / "backend" / "scripts"))
    import titipan_per_pt as skrip
    sebelum = await _sidik(db)
    lap = await skrip.lapor()
    assert await _sidik(db) == sebelum                                   # mode lapor: tidak menulis apa pun
    baris = next(x for x in lap["pelanggan"] if x["customer_id"] == siap["L"])
    assert (baris["titipan_lama"], baris["pt_pemilik"]) == (200_000, A)
    saldo0 = {e: await _titipan(db, siap["L"], e) for e in (A, B)}
    hasil = await skrip.terapkan(lap["sidik"], oleh="uji")
    assert hasil["diubah"] >= 1
    c = await db.customers.find_one({"id": siap["L"]}, {"_id": 0})
    assert c["titipan_per_pt"][A] == 200_000 and c["deposit_balance"] == 200_000
    assert {e: await _titipan(db, siap["L"], e) for e in (A, B)} == saldo0   # saldo per PT tidak berubah
    lagi = await skrip.terapkan((await skrip.lapor())["sidik"], oleh="uji")
    assert lagi["diubah"] == 0                                           # ulang = tanpa perubahan
    with pytest.raises(ValueError):
        await skrip.terapkan("sidik-salah", oleh="uji")


def test_G5A_T1_U16_skrip_bawaan_mode_lapor():
    out = subprocess.run([sys.executable, str(REPO / "backend" / "scripts" / "titipan_per_pt.py"), "--help"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert "--apply" in out.stdout and "--cek" in out.stdout
