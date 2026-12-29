"""G1-E — satu pintu cakupan pemilik (`entity_scope.OWNER_SCOPE` + `services/owner_scope.py`; keputusan E8.10).

Matriks peran × pintu: sales pemilik (Ayu) · sales lain (Bima) · manajer · Admin Sales · sales badan usaha lain (Citra).
Aturannya: peran bercakupan "milik sendiri" hanya membuka dan menindak dokumen toko/pesanannya sendiri; peran bercakupan
"semua" tidak berubah; badan usaha lain tetap 404/403. Dokumen disisip langsung (FIXTURE, bukan alur).
"""
from __future__ import annotations

import uuid
from typing import Any, Dict

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
JT = 1_000_000


def _id(awal: str) -> str:
    return f"{awal}_g1e_{uuid.uuid4().hex[:8]}"


async def _berkas(db, nama: str, sales: Dict[str, Any], ent: str = KSC) -> Dict[str, Any]:
    """Satu toko + satu pesanan + dokumen turunannya, semua milik `sales`."""
    toko = await pelanggan(db, nama=f"Toko {nama}", ent=ent, sales_id=sales["id"])
    so = await pesanan(db, toko, status="reserved", ent=ent, total=5 * JT, created_by=sales["id"],
                       items=[{"id": _id("ln"), "product_id": "p_g1e", "product_name": "Kain", "quantity": 10, "unit": "meter",
                               "price": 500_000, "line_total": 5 * JT}])
    dasar = {"entity_id": ent, "customer_id": toko["id"], "customer_name": toko["name"], "created_at": now_iso(),
             "updated_at": now_iso()}
    d = {"toko": toko["id"], "so": so["id"], "nomor_so": so["number"], "nama_toko": toko["name"]}

    async def sisip(koleksi: str, kunci: str, **kw) -> None:
        doc = {"id": _id(kunci), **dasar, **kw}
        await db[koleksi].insert_one(dict(doc))
        d[kunci] = doc["id"]

    await sisip("ar_receipts", "kwitansi", number=f"AR-{nama}", amount=JT, status="posted", method="transfer",
                allocations=[{"order_id": so["id"], "order_number": so["number"], "amount": JT}], unallocated=0.0,
                receipt_date="2026-12-20")
    await sisip("credit_notes", "nota", number=f"CN-{nama}", order_id=so["id"], total_amount=JT, grand_total=JT,
                status="issued")
    await sisip("sales_returns", "retur", number=f"RTR-{nama}", order_id=so["id"], order_number=so["number"],
                status="draft", items=[], created_by=sales["name"], created_by_id=sales["id"])
    await sisip("inspections", "periksa", number=f"INS-{nama}", kind="return_customer", ref_doc_type="sales_return",
                ref_doc_id=d["retur"], ref_doc_number=f"RTR-{nama}", status="assigned")
    await sisip("tax_invoices", "faktur", number=f"FP-{nama}", order_id=so["id"], order_number=so["number"],
                status="issued", dpp=5 * JT, ppn_amount=550_000, grand_total=5_550_000, items=[],
                issue_date="2026-12-20")
    await sisip("payment_plans", "rencana", doc_type="sales_order", doc_id=so["id"], doc_number=so["number"],
                status="active", direction="ar", lines=[], total=5 * JT)
    await sisip("penalties", "denda", number=f"DND-{nama}", doc_type="sales_order", doc_id=so["id"], status="draft",
                amount=50_000, penalty_amount=50_000)
    await sisip("doc_amendments", "koreksi", number=f"KOR-{nama}", doc_type="sales_order", doc_id=so["id"],
                doc_number=so["number"], status="pending_approval", changes=[], proposed_by_id=sales["id"], method="in_place")
    await sisip("finance_cases", "kasus", number=f"KS-{nama}", status="open", kind="overpayment", amount=JT,
                order_ids=[so["id"]], created_by=sales["name"], created_by_id=sales["id"], notes=[], timeline=[])
    await sisip("customer_feedbacks", "umpan", number=f"UB-{nama}", order_id=so["id"], status="open", kind="keluhan",
                text="uji", created_by_id=sales["id"])
    await sisip("payment_variance_decisions", "selisih", receipt_id=d["kwitansi"], status="pending",
                target_order_ids=[so["id"]], delta=1000.0)
    await sisip("store_credit_ledger", "saldo", kind="credit", amount=JT, balance_after=JT, ref_type="sales_return",
                ref_id=d["retur"])
    await sisip("customer_prices", "harga", product_id="p_g1e", sku="G1E", sell_price=450_000, status="active",
                valid_from="2026-01-01", valid_until="")
    return d


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    await db.products.insert_one({"id": "p_g1e", "sku": "G1E", "name": "Kain G1E", "price": 500_000, "base_unit": "meter",
                                  "status": "active", "created_at": now_iso()})
    ayu, bima = await akun("sales"), await akun("sales")
    citra = await akun("sales", entitas=(KANDA,))
    mgr, adm = await akun("manager"), await akun("sales_admin")
    return {"ayu": await sesi(ayu), "bima": await sesi(bima), "citra": await sesi(citra, entitas=KANDA),
            "manajer": await sesi(mgr), "admin_sales": await sesi(adm),
            "d_ayu": await _berkas(db, "Ayu", ayu), "d_bima": await _berkas(db, "Bima", bima),
            "d_citra": await _berkas(db, "Citra", citra, KANDA), "akun": {"ayu": ayu, "bima": bima, "citra": citra}}


#: Pintu satu dokumen (baca) yang aturannya "milik sendiri".
RINCIAN = [
    "/api/ar-receipts/{kwitansi}", "/api/credit-notes/{nota}", "/api/amendments/{koreksi}",
    "/api/finance-cases/{kasus}", "/api/penalties/{denda}", "/api/tax-invoices/{faktur}",
    "/api/tax-invoices/{faktur}/document", "/api/payment-variances/receipt/{kwitansi}",
    "/api/customers/{toko}/balance", "/api/customers/{toko}/credit-profile", "/api/customers/{toko}/credit-status",
    "/api/customers/{toko}/exposure", "/api/customers/{toko}/penalty-policy",
    "/api/deliveries/sales_order/{so}", "/api/deliveries/whatsapp/recipient/sales_order/{so}",
    "/api/documents/trace/sales_order/{so}", "/api/documents/trace/ar_receipt/{kwitansi}",
    "/api/documents/trace/inspection/{periksa}", "/api/documents/refs/inspection/{periksa}",
    "/api/deliveries/whatsapp/recipient/inspection_spk/{periksa}",
    "/api/documents/refs/sales_order/{so}", "/api/documents/relations/sales_order/{so}",
    "/api/fulfillment/wizard/{so}", "/api/returns/chain/{retur}", "/api/pdf/render/ar_receipt/{kwitansi}",
    "/api/sales-orders/{so}/dispatch-payment-gate", "/api/sales-orders/{so}/invoices",
    "/api/sales-orders/{so}/rencana-kirim", "/api/sales-orders/{so}/restock-state", "/api/sales-orders/{so}/verification",
    "/api/sales-returns/{retur}/compensation", "/api/sales-returns/{retur}/disposition",
    "/api/sales-returns/{retur}/grade-impairments", "/api/sales-returns/{retur}/logistics",
    "/api/sales-returns/{retur}/quarantine", "/api/sales-returns/{retur}/replacement",
    "/api/sales-returns/{retur}/roll-settlement", "/api/sales-returns/{retur}/timeline",
]


@pytest.mark.parametrize("pola", RINCIAN)
async def test_rincian_ikut_pemilik(klien, uji, pola):
    milik, rekan, pt_lain = (pola.format(**uji[k]) for k in ("d_ayu", "d_bima", "d_citra"))
    r = await klien.get(milik, headers=uji["ayu"])
    assert r.status_code not in (401, 403, 500), f"pemilik ditolak di dokumennya sendiri: {r.status_code} {r.text[:300]}"
    if r.status_code == 404:   # dokumen ada, isinya belum (mis. belum ada disposisi) — bukan pagar badan usaha
        assert "entitas" not in r.text, r.text
    r = await klien.get(rekan, headers=uji["ayu"])
    assert r.status_code in (403, 404), f"dokumen sales lain terbuka: {r.status_code} {r.text[:300]}"
    r = await klien.get(pt_lain, headers=uji["ayu"])
    assert r.status_code in (403, 404), f"dokumen badan usaha lain terbuka: {r.status_code} {r.text[:300]}"
    r = await klien.get(rekan, headers=uji["manajer"])
    assert r.status_code not in (401, 403, 500), f"manajer kehilangan akses: {r.status_code} {r.text[:300]}"


#: Pintu daftar → (jalur, params). `{x}` diisi dari dokumen PEMILIK yang dimintai.
DAFTAR = [
    "/api/ar-receipts", "/api/credit-notes", "/api/amendments", "/api/finance-cases", "/api/payment-plans",
    "/api/penalties", "/api/tax-invoices", "/api/customer-feedback", "/api/customer-prices/records",
    "/api/payment-variances", "/api/desks/so-tracker",
]


def _memuat(teks: str, d: Dict[str, Any]) -> bool:
    return any(str(d[k]) in teks for k in ("toko", "so", "nomor_so", "nama_toko", "kwitansi", "retur"))


@pytest.mark.parametrize("jalur", DAFTAR)
async def test_daftar_ikut_pemilik(klien, uji, jalur):
    r = await klien.get(jalur, headers=uji["ayu"])
    if r.status_code == 403:
        pytest.skip("peran sales tidak memegang izin pintu ini")
    assert r.status_code == 200, r.text[:300]
    assert _memuat(r.text, uji["d_ayu"]), "dokumen sendiri hilang dari daftar"
    assert not _memuat(r.text, uji["d_bima"]), "dokumen sales lain masih di daftar"
    assert not _memuat(r.text, uji["d_citra"]), "dokumen badan usaha lain masih di daftar"
    r = await klien.get(jalur, headers=uji["manajer"])
    assert r.status_code == 200 and _memuat(r.text, uji["d_ayu"]) and _memuat(r.text, uji["d_bima"]), \
        "cakupan manajer berubah"


@pytest.mark.parametrize("jalur", [
    "/api/ar-receipts/open-orders?customer_id={toko}", "/api/ar-receipts/deposit?customer_id={toko}",
    "/api/customer-prices?customer_id={toko}", "/api/customer-prices/purchase-history?customer_id={toko}&product_id=p_g1e",
    "/api/customer-prices/records?customer_id={toko}", "/api/store-credit?customer_id={toko}",
    "/api/store-credit/balance?customer_id={toko}", "/api/store-credit/ledger?customer_id={toko}",
    "/api/sales-returns/returnable?order_id={so}",
])
async def test_pintu_ber_id_toko(klien, uji, jalur):
    """Pintu yang hanya menerima id toko/pesanan: milik sendiri terbuka, milik sales lain tertutup atau kosong."""
    r = await klien.get(jalur.format(**uji["d_ayu"]), headers=uji["ayu"])
    assert r.status_code in (200, 400), r.text[:300]
    r = await klien.get(jalur.format(**uji["d_bima"]), headers=uji["ayu"])
    assert r.status_code in (403, 404) or not _memuat(r.text, uji["d_bima"]), r.text[:300]
    r = await klien.get(jalur.format(**uji["d_bima"]), headers=uji["manajer"])
    assert r.status_code in (200, 400), f"manajer kehilangan akses: {r.text[:300]}"


#: Aksi yang mengubah dokumen: sales lain ditolak SEBELUM aturan bisnis, dan dokumennya tidak berubah.
AKSI = [
    ("POST", "/api/sales-orders/{so}/items/semua/release-rolls", {"roll_ids": [], "reason": "uji pagar"}, "sales_orders", "so"),   # PP-28 (A15)
    ("POST", "/api/sales-orders/{so}/extend-reservation", {"pesan_ulang": True}, "sales_orders", "so"),
    ("POST", "/api/sales-orders/{so}/submit-for-approval", {}, "sales_orders", "so"),
    ("POST", "/api/sales-orders/{so}/repeat-restock", {"items": [{"product_id": "p_g1e", "quantity": 1}]}, "sales_orders", "so"),
    ("PATCH", "/api/customer-feedback/{umpan}", {"status": "closed", "data": {"status": "closed"}}, "customer_feedbacks", "umpan"),
    ("POST", "/api/finance-cases/{kasus}/note", {"note": "uji"}, "finance_cases", "kasus"),
    ("POST", "/api/sales-returns/{retur}/submit", {}, "sales_returns", "retur"),
    ("POST", "/api/sales-returns/{retur}/cancel-draft", {"reason": "uji pagar"}, "sales_returns", "retur"),
    ("PUT", "/api/sales-returns/{retur}/logistics", {"costs": []}, "sales_returns", "retur"),
]


@pytest.mark.parametrize("metode,pola,badan,koleksi,kunci", AKSI)
async def test_aksi_hanya_pemilik(klien, uji, db, metode, pola, badan, koleksi, kunci):
    for d in (uji["d_bima"], uji["d_citra"]):
        sebelum = await db[koleksi].find_one({"id": d[kunci]}, {"_id": 0})
        r = await klien.request(metode, pola.format(**d), json=badan, headers=uji["ayu"])
        assert r.status_code in (403, 404), f"{r.status_code} {r.text[:300]}"
        assert await db[koleksi].find_one({"id": d[kunci]}, {"_id": 0}) == sebelum, "dokumen sales lain berubah"


async def test_penagih_pesanan_tetap_bisa_membaca(klien, uji, db, akun):
    """Pemilik pesanan sudah nonaktif: sales pemegang toko sekarang (penagihnya) tetap membuka, sales lain tidak."""
    eks, bima = await akun("sales"), uji["akun"]["bima"]
    toko = await pelanggan(db, nama="Toko Pindah", sales_id=bima["id"])
    lama = await pesanan(db, toko, status="confirmed", total=JT, sales_id=eks["id"], created_by=eks["id"],
                         sales_team=[{"sales_id": eks["id"], "role": "pic", "split_pct": 100.0}])
    await db.users.update_one({"id": eks["id"]}, {"$set": {"status": "inactive"}})
    for siapa, kode in (("bima", 200), ("ayu", 403)):
        r = await klien.get(f"/api/sales-orders/{lama['id']}/invoices", headers=uji[siapa])
        assert r.status_code == kode, (siapa, r.text[:300])


async def test_angka_satu_badan_usaha_bukan_untuk_cakupan_sendiri(klien, uji):
    r = await klien.get("/api/tax/output-reconciliation?period=2026-12", headers=uji["ayu"])
    assert r.status_code == 403, r.text[:200]


async def test_admin_sales_tidak_berubah(klien, uji):
    for pola in ("/api/ar-receipts/{kwitansi}", "/api/customers/{toko}/credit-status", "/api/sales-returns/{retur}/timeline",
                 "/api/documents/trace/sales_order/{so}"):
        for d in (uji["d_ayu"], uji["d_bima"]):
            r = await klien.get(pola.format(**d), headers=uji["admin_sales"])
            assert r.status_code == 200, (pola, r.status_code, r.text[:200])


async def test_jejak_dokumen_mengunci_simpul_sales_lain(klien, uji, db):
    """Dokumen sales lain yang bertaut ke dokumen sendiri tampil terkunci: tanpa nama, nilai, atau tautan."""
    from services import doc_refs_service as refs
    d, e = uji["d_ayu"], uji["d_bima"]
    await refs.link(("ar_receipt", e["kwitansi"]), ("sales_order", d["so"]), "parent", force=True)
    r = await klien.get(f"/api/documents/trace/sales_order/{d['so']}", headers=uji["ayu"])
    assert r.status_code == 200, r.text[:300]
    simpul = [n for n in r.json()["nodes"] if n.get("doc_id") == e["kwitansi"]]
    assert simpul and simpul[0].get("terkunci") is True and simpul[0].get("can_open") is False, simpul
    assert simpul[0].get("amount") is None and e["nama_toko"] not in r.text, r.text[:500]
