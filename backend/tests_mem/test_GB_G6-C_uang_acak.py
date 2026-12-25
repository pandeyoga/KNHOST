"""G6-C putaran 4 — urutan acak di sekitar uang retur, dinilai dari ROLL, bukan dari buku.

Pemeriksa mandiri: **yang ditanggung pelanggan = Σ (roll yang dipegangnya × harga berlaku) + PPN**. Buku yang seimbang tidak
cukup: pesanan pengganti yang memakai harga sebelum koreksi lolos dari semua pemeriksa buku. Harga berlaku dihitung ulang
di sini dari dokumen perubahan nota, tidak memakai fungsi aplikasinya.

Koreksi harga diacak di mana saja: sebelum retur, di antara retur dan pesanan penggantinya, dan sesudahnya. Roll yang uang
returnya sudah dihitung tidak ikut dikoreksi (`koreksi_sesudah_retur.py`), roll yang returnya batal menyusul dikoreksi, dan
penggantinya memakai harga yang tidak pernah menimbulkan tagihan (`return_replacement_service.obligation`).
"""
import random
from typing import Any, Dict, List

import pytest

from pembantu_g6c import Alur, akun
from pembantu_rqc import HARGA, KSC, balik, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, uid

KEMBALI = ("refund", "store_credit", "exchange")
PANJANG, PPN = 40.0, 1.11


pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    asal = await db.inventory_rolls.find_one({"id": d["rolls"]["RX"]["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**asal, "id": uid("roll"), "roll_no": uid("STOK"), "status": "available", "length": PANJANG,
                                           "length_initial": PANJANG, "length_remaining": PANJANG, "warehouse_id": d["gdj"]}
                                          for _ in range(120)])
    from services.roll_service import rebuild_balance
    await rebuild_balance(d["produk"], d["gdj"], KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


class Toko(Alur):
    """Satu pesanan (4 roll dikirim, 2 roll belum) dengan langkah-langkah yang boleh diacak. Tiap langkah boleh ditolak server
    (400/409); yang tidak boleh: galat 500, dan pelanggan menanggung nilai yang bukan barangnya."""

    async def mulai(self, bayar: float, harga: float) -> "Toko":
        await self.buka(bayar, terkirim=4)
        self.retur_ids: List[str] = []
        self.ganti: List[str] = []
        if harga != HARGA:
            r = await self.koreksi(harga)
            assert r.status_code == 200, r.text
        return self

    async def koreksi(self, harga: float):
        r = await self.kirim(f"/api/sales-orders/{self.so['id']}/changes", {
            "lines": [{"product_id": self.dunia["produk"], "price": harga}], "note": "uji koreksi harga"})
        if r.json().get("status") == "pending_approval":
            r = await self.kirim(f"/api/amendments/{r.json()['id']}/decision", {"action": "approve", "note": "uji"})
        return r

    async def kirim(self, url: str, isi: Dict[str, Any]):
        r = await self.klien.post(url, headers=self.h, json=isi)
        assert r.status_code < 500, (url, r.text)
        return r

    async def harga_berlaku(self) -> float:
        h = float((await self.pesanan())["items"][0]["price"])
        async for a in self.db.doc_amendments.find({"doc_id": self.so["id"], "status": {"$in": ["applied", "auto_applied"]},
                                                    "method": {"$in": ["credit_note", "debit_note"]}}).sort("created_at", 1):
            for c in a["changes"]:
                h = float(c["to"]) if c.get("field") == "price" else h
        return h

    async def di_toko(self) -> List[str]:
        """Roll yang masih dipegang toko: yang dikirim, dikurangi yang nilainya sudah dikembalikan lewat retur."""
        kembali = set()
        async for r in self.db.sales_returns.find({"order_id": self.so["id"]}, {"_id": 0, "roll_outcomes": 1}):
            kembali |= {rid for rid, o in (r.get("roll_outcomes") or {}).items() if o["outcome"] in KEMBALI}
        kirim = [x["roll_id"] async for s in self.db.shipments.find({"order_id": self.so["id"]}) for x in s["rolls"]]
        return [r for r in kirim if r not in kembali]

    async def periksa(self) -> List[str]:
        b = {k: round(v - self.awal[k], 2) for k, v in (await akun(self.db)).items()}
        barang = round(len(await self.di_toko()) * PANJANG * await self.harga_berlaku() * PPN, 2)
        salah = [] if abs(sum(b.values()) - barang) < 1 else [f"ditanggung {sum(b.values()):,.0f} ≠ barang yang dipegang {barang:,.0f} {b}"]
        salah += [f"piutang buku minus {b['1-1200']}"] if b["1-1200"] < -1 else []
        ganti = await self.db.sales_orders.find({"id": {"$in": self.ganti}, "status": {"$ne": "cancelled"}}).to_list(20)
        menunggu = -b["2-1400"] - sum(p["amount"] for o in ganti for p in o.get("payments") or [])      # pengganti belum dikirim: uang mukanya sendiri
        salah += [f"piutang {b['1-1200']} padahal masih ada uang muka {menunggu}"] if b["1-1200"] > 1 and menunggu > 1 else []
        for oid in self.ganti:
            o = await self.db.sales_orders.find_one({"id": oid})
            r = await self.db.sales_returns.find_one({"id": o["replacement_for_return"]["return_id"]})
            nilai = sum(x["credit_amount"] for x in r["roll_outcomes"].values() if x["outcome"] == "exchange") * PPN
            if o["status"] != "cancelled" and o["grand_total"] > nilai + 1:
                salah.append(f"pengganti {o['number']} {o['grand_total']:,.0f} > yang dikreditkan {nilai:,.0f}")
        return salah

    # ── langkah ──
    async def b(self, g):
        so = await self.pesanan()
        sisa = so["grand_total"] - sum(p["amount"] for p in so["payments"])
        n = round(sisa * g.choice((0.3, 0.6, 1.0)))
        if n >= 1 and so["status"] != "closed":
            await self.bayar(n)

    async def r(self, g):
        nama = {x["id"]: k for k, x in self.so["rolls"].items()}
        diajukan = {i async for r in self.db.sales_returns.find({"order_id": self.so["id"]}) for it in r["items"] for i in it["roll_ids"]}
        sisa = [nama[i] for i in await self.di_toko() if i not in diajukan]
        if sisa:
            self.retur_ids.append(await self.retur(g.choice(KEMBALI), sisa[0]))

    async def k(self, g):
        await self.koreksi(g.choice((HARGA, 45_000, 41_250, 53_500, 60_000)))

    async def rb(self, g):
        if self.retur_ids:
            await balik(self.klien, self.h, g.choice(self.retur_ids))

    async def pg(self, _g):
        for rid in self.retur_ids:
            o = await self.klien.get(f"/api/sales-returns/{rid}/replacement", headers=self.h)
            if o.status_code == 200 and o.json()["obligation"]:
                r = await self.kirim(f"/api/sales-returns/{rid}/replacement-order", {"items": [
                    {"product_id": x["product_id"], "qty_yard": x["qty_yard"]} for x in o.json()["obligation"]]})
                if r.status_code == 200:
                    self.ganti.append(r.json()["order"]["id"])

    async def pb(self, g):
        if self.ganti:
            await self.kirim(f"/api/sales-orders/{g.choice(self.ganti)}/cancel", {"reason": "uji batal pengganti"})

    async def sc(self, _g):
        saldo = -round((await akun(self.db))["2-1450"] - self.awal["2-1450"], 2)
        so = await self.pesanan()
        n = round(min(saldo, so["grand_total"] - sum(p["amount"] for p in so["payments"])), 2)
        if n >= 1:
            await self.kirim("/api/store-credit/redeem", {"customer_id": self.dunia["sari"]["id"], "entity_id": KSC, "amount": n,
                                                          "allocations": [{"order_id": self.so["id"], "amount": n}]})

    async def sb(self, _g):
        d = await self.db.store_credit_redemptions.find({"allocations.order_id": self.so["id"], "status": "posted"}).to_list(20)
        if d:
            await self.kirim(f"/api/store-credit/entries/{d[-1]['ledger_entry_id']}/reverse", {"reason": "uji batal pakai"})

    async def bb(self, _g):
        k = await self.db.ar_receipts.find({"allocations.order_id": self.so["id"], "status": {"$nin": ["void", "voided"]}}).to_list(20)
        if k:
            await self.kirim(f"/api/ar-receipts/{k[-1]['id']}/void", {"reason": "uji batal uang masuk"})


@pytest.mark.parametrize("benih", range(24))
async def test_G6C4_urutan_acak_dinilai_dari_barang_yang_dipegang(klien, kepala_admin, h_sales, db, dunia, benih):
    g = random.Random(6400 + benih)
    t = await Toko(klien, kepala_admin, h_sales, db, dunia).mulai(g.choice((0.2, 0.45, 0.7, 0.95, 1.0)), g.choice((HARGA, HARGA, 45_000, 41_250)))
    assert not await t.periksa(), "sebelum langkah pertama"
    jejak: List[str] = []
    for langkah in ["r"] + [g.choice(("b", "r", "r", "rb", "pg", "pg", "pb", "sc", "sb", "bb", "k", "k")) for _ in range(8)]:
        await getattr(t, langkah)(g)
        jejak.append(langkah)
        salah = await t.periksa()
        assert not salah, f"benih {benih}, sesudah {' '.join(jejak)}: {salah}"
    r = await t.kirim(f"/api/sales-orders/{t.so['id']}/close-remaining", {"reason": "uji tutup sisa"})
    assert not await t.periksa(), f"benih {benih}, tutup sisa ({r.status_code}) sesudah {' '.join(jejak)}: {await t.periksa()}"


#: langkah sesudah pesanan lunas 4 roll terkirim: angka = koreksi ke harga itu, `r` = retur satu roll ditukar barang, `pg` = pesanan
#: penggantinya, `pb` = penggantinya dibatalkan, `rb` = returnya dibalik, `ru` = retur itu diproses lagi.
#: → (harga pengganti yang berlaku, roll yang dipegang toko)
URUTAN = [
    ("45000 r pg", 45_000, 3), ("60000 r pg", 60_000, 3),                       # koreksi lalu tukar: harga baru di keduanya
    ("r 45000 pg", 45_000, 3), ("r 60000 pg", HARGA, 3),                        # sebaliknya: turun ikut turun, naik tidak menagih
    ("r pg 45000", HARGA, 3), ("r pg 60000", HARGA, 3),                         # penggantinya sudah lahir: harganya tidak berubah
    ("r 45000 pg pb rb", None, 4), ("r 60000 pg pb rb", None, 4),               # retur batal: rollnya menyusul dikoreksi
    ("r 60000 pg pb rb ru pg", 60_000, 3), ("r 45000 pg pb 41250 pg", 41_250, 3)]


@pytest.mark.parametrize("langkah,harga_ganti,di_toko", URUTAN)
async def test_G6C4_koreksi_harga_dan_tukar_barang(klien, kepala_admin, h_sales, db, dunia, langkah, harga_ganti, di_toko):
    g = random.Random(1)
    t = await Toko(klien, kepala_admin, h_sales, db, dunia).mulai(1.0, HARGA)
    for x in langkah.split():
        if x.isdigit():
            r = await t.koreksi(float(x))
            assert r.status_code == 200, r.text
        elif x == "r":
            roll = (await t.di_toko())[0]
            t.retur_ids.append(await t.retur("exchange", {v["id"]: k for k, v in t.so["rolls"].items()}[roll]))
        elif x == "ru":
            r = await proses_uang(klien, kepala_admin, t.retur_ids[0], {roll: "exchange"})
            assert r.status_code == 200, r.text
        else:
            await getattr(t, x)(g)
        assert not await t.periksa(), f"sesudah {x}: {await t.periksa()}"
    assert len(await t.di_toko()) == di_toko
    hidup = await db.sales_orders.find({"id": {"$in": t.ganti}, "status": {"$ne": "cancelled"}}, {"_id": 0}).to_list(5)
    assert [o["items"][0]["price"] for o in hidup] == ([harga_ganti] if harga_ganti else []), hidup
    assert all(o["payment_status"] == "paid" for o in hidup)
    assert await db.credit_notes.count_documents({"order_id": t.so["id"], "koreksi_susulan": "pending", "status": "void"}) == 0
