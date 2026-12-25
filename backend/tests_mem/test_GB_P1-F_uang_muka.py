"""P1-F — uang yang ditempelkan ke pesanan yang barangnya belum keluar selalu uang muka (2-1400) dan bertanda, lewat pintu mana
pun; pindah antar pesanan membawa tandanya; pesanan batal dan nilai pesanan yang turun memindahkannya ke titipan pelanggan."""
from __future__ import annotations

import pytest

from pembantu_g7t3 import dunia_uang, jalan, ku, serempak  # noqa: F401
from test_GB_G7T_titik_mati import mesin  # noqa: F401

pytestmark = pytest.mark.anyio
KSC = ku.KSC
MANAJER = {"id": "u", "name": "Manajer"}


async def _kirim(klien, h, jalur, isi):
    r = await klien.post("/api" + jalur, headers={**h, "X-Entity-Id": KSC}, json=isi)
    assert r.status_code == 200, r.text
    return r.json()


async def _pesanan(db, cus, total=600_000, terkirim=0, bayar=(), ent=KSC):
    """`terkirim` = nilai barang yang sudah keluar (piutang yang sudah lahir)."""
    from services import gl_service as gl
    i = ku.uid("so")
    await db.sales_orders.insert_one({
        "id": i, "number": i.upper(), "entity_id": ent, "customer_id": cus, "customer_name": "Toko", "grand_total": total, "status": "confirmed",
        "payments": [dict(b) for b in bayar], "paid_total": sum(b["amount"] for b in bayar), "created_at": ku.kini()})
    if terkirim:
        await gl.post_paired_entry(source_type="sales_order", source_id=i, entity_id=ent, label=i, lines=[
            {"account_code": gl.ACC_PIUTANG, "debit": terkirim, "credit": 0}, {"account_code": gl.ACC_PENDAPATAN, "debit": 0, "credit": terkirim}])
    return i


async def _buku(db):
    out = {}
    async for j in db.journal_entries.find({"status": {"$ne": "void"}}):
        for x in j["lines"]:
            out[x["account_code"]] = round(out.get(x["account_code"], 0) + (x.get("debit") or 0) - (x.get("credit") or 0), 2)
    return out


async def _beda(db, awal):
    kini = await _buku(db)
    return {a: v for a in sorted({*awal, *kini}) if (v := round(kini.get(a, 0) - awal.get(a, 0), 2))}


async def _tanda(db, so):
    o = await db.sales_orders.find_one({"id": so})
    return [(p["amount"], p.get("gl_bucket") or "") for p in o["payments"]]


async def _batalkan(db, so):
    from services import ar_receipt_service as ars
    await db.sales_orders.update_one({"id": so}, {"$set": {"status": "cancelled"}})
    return await ars.uang_muka_pesanan_batal_ke_titipan(so, MANAJER, "uji")


async def _titipan_bank(klien, h, db, w, nominal=1_000_000):
    c = await jalan(klien, h, ku.siap_titip_batal(serempak(db), w))
    return c["id"]


async def _tempel(pintu, klien, h, db, w, so, cus, nominal):
    if pintu == "titipan_bank":
        ln = await _titipan_bank(klien, h, db, w)
        awal = await _buku(db)
        await _kirim(klien, h, f"/bank-reconciliation/lines/{ln}/holding/allocate", {
            "customer_id": cus, "allocations": [{"order_id": so, "amount": nominal}], "reason_code": "case_identified_owner", "note": "uji"})
        return awal
    awal = await _buku(db)
    k = await jalan(klien, h, ku._kasus("bayar_dobel", nominal, customer_id=cus))
    await _kirim(klien, h, f"/finance-cases/{k}/resolve", {"action": "alokasi_uang_muka", "customer_id": cus, "amount": nominal,
                                                          "allocations": [{"order_id": so, "amount": nominal}], "reason_code": "case_duplicate_payment"})
    return awal


LAWAN = {"titipan_bank": "2-1950", "kasus": "2-1400"}


def _toko(db):
    return ku._toko(serempak(db), deposit_balance=500_000.0, titipan_per_pt={KSC: 500_000.0}, titipan_rev=1)


@pytest.mark.parametrize("pintu", ["titipan_bank", "kasus"])
async def test_belum_dikirim_jadi_uang_muka_lalu_batal_jadi_titipan(pintu, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    cus = _toko(db)
    so = await _pesanan(db, cus)
    awal = await _tempel(pintu, klien, kepala_admin, db, dunia_uang, so, cus, 100_000)
    assert await _tanda(db, so) == [(100_000, "advance")]
    beda = await _beda(db, awal)
    assert "1-1200" not in beda and beda == ({"2-1950": 100_000, "2-1400": -100_000} if pintu == "titipan_bank" else {})
    titip = (await db.customers.find_one({"id": cus}))["deposit_balance"]
    assert await _batalkan(db, so) == 100_000
    assert (await db.customers.find_one({"id": cus}))["deposit_balance"] == titip + 100_000
    assert (await db.sales_orders.find_one({"id": so}))["paid_total"] == 0
    assert await _batalkan(db, so) == 0   # sekali saja


@pytest.mark.parametrize("pintu", ["titipan_bank", "kasus"])
async def test_sudah_dikirim_tetap_melunasi_piutang(pintu, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    cus = _toko(db)
    so = await _pesanan(db, cus, terkirim=600_000)
    awal = await _tempel(pintu, klien, kepala_admin, db, dunia_uang, so, cus, 100_000)
    assert await _tanda(db, so) == [(100_000, "")]
    assert await _beda(db, awal) == {LAWAN[pintu]: 100_000, "1-1200": -100_000}


@pytest.mark.parametrize("pintu", ["titipan_bank", "kasus"])
async def test_sebagian_dikirim_hanya_melunasi_yang_sudah_keluar(pintu, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    cus = _toko(db)
    so = await _pesanan(db, cus, terkirim=40_000)
    awal = await _tempel(pintu, klien, kepala_admin, db, dunia_uang, so, cus, 100_000)
    beda = await _beda(db, awal)
    assert beda["1-1200"] == -40_000 and beda.get("2-1400", 0) == (-60_000 if pintu == "titipan_bank" else 40_000)


@pytest.mark.parametrize("asal,tujuan,beda", [
    (0, 0, {}), (600_000, 600_000, {}), (0, 600_000, {"2-1400": 100_000, "1-1200": -100_000}), (600_000, 0, {"1-1200": 100_000, "2-1400": -100_000})])
async def test_pindah_pesanan_membawa_tandanya(asal, tujuan, beda, klien, kepala_admin, db, dunia_uang):  # noqa: F811
    cus = _toko(db)
    baris = {"id": ku.uid("pay"), "kind": "kas", "amount": 300_000, "receipt_id": ku.uid("arc"), "method": "transfer", "date": ku.kini(),
             **({} if asal else {"gl_bucket": "advance"})}
    a, b = await _pesanan(db, cus, terkirim=asal, bayar=[baris]), await _pesanan(db, cus, terkirim=tujuan)
    awal = await _buku(db)
    k = await jalan(klien, kepala_admin, ku._kasus("salah_invoice", 100_000, customer_id=cus))
    await _kirim(klien, kepala_admin, f"/finance-cases/{k}/resolve", {"action": "realokasi_pesanan", "customer_id": cus, "from_order_id": a, "to_order_id": b,
                                                                      "amount": 100_000, "reason_code": "case_wrong_invoice"})
    assert await _beda(db, awal) == beda
    assert (await _tanda(db, a))[1:] == [(-100_000, "" if asal else "advance")] and await _tanda(db, b) == [(100_000, "" if tujuan else "advance")]


async def test_uang_lama_tanpa_tanda_ikut_pindah(klien, kepala_admin, db, dunia_uang):  # noqa: F811
    """Titipan bank yang ditempelkan sebelum ada tandanya (Cr 1-1200) dan pindahan lama yang tidak dijurnal."""
    from services import gl_service as gl
    cus = _toko(db)
    ln, al = ku.uid("bsl"), ku.uid("al")
    so = await _pesanan(db, cus, bayar=[{"id": ku.uid("pay"), "kind": "titipan_bank", "amount": 100_000, "receipt_id": ln, "alloc_id": al, "method": "bank_holding"},
                                        {"id": ku.uid("pay"), "kind": "kasus", "amount": 50_000, "receipt_id": ku.uid("fc"), "method": "realokasi"}])
    awal = await _buku(db)
    await gl.post_bank_holding_allocation(source_id=f"{ln}:{al}", entity_id=KSC, amount=100_000, label="lama")
    assert await _batalkan(db, so) == 150_000
    # 50.000 pindahan lama: pengurang di pesanan asalnya belum bertanda, jadi 1-1200 lebih sebesar itu sampai pesanan asalnya diurus
    assert await _beda(db, awal) == {"2-1950": 100_000, "2-1400": -150_000, "1-1200": 50_000}
    asal = await _pesanan(db, cus, bayar=[{"id": ku.uid("pay"), "kind": "kas", "amount": 200_000, "receipt_id": ku.uid("arc"), "gl_bucket": "advance"},
                                          {"id": ku.uid("pay"), "kind": "kasus", "amount": -50_000, "receipt_id": ku.uid("fc"), "method": "realokasi", "withdrawal": True}])
    assert await _batalkan(db, asal) == 150_000
    assert await _beda(db, awal) == {"2-1950": 100_000, "2-1400": -100_000}


async def test_nilai_pesanan_turun_kelebihannya_jadi_titipan(db, dunia_uang):  # noqa: F811
    from services import ar_receipt_service as ars
    cus = _toko(db)
    lunas = {"id": ku.uid("pay"), "kind": "kas", "amount": 600_000, "receipt_id": ku.uid("arc"), "gl_bucket": "advance"}
    so = await _pesanan(db, cus, total=600_000, bayar=[lunas])
    for ke, nilai, pindah in (("amd1", 450_000, 150_000), ("amd1", 450_000, 0), ("amd2", 400_000, 50_000), ("amd3", 500_000, 0)):
        await db.sales_orders.update_one({"id": so}, {"$set": {"grand_total": nilai}})
        assert await ars.kelebihan_harga_turun_ke_titipan(so, MANAJER, {"id": ke, "reason_label": "harga dikoreksi"}) == pindah
    assert (await db.customers.find_one({"id": cus}))["deposit_balance"] == 700_000
    o = await db.sales_orders.find_one({"id": so})
    assert o["paid_total"] == 400_000 and "advance_to_deposit" not in o
    # sudah dikirim semua: kelebihannya bukan uang muka, tidak dipindah
    lama = await _pesanan(db, cus, total=600_000, terkirim=600_000, bayar=[{**lunas, "gl_bucket": ""}])
    await db.sales_orders.update_one({"id": lama}, {"$set": {"grand_total": 500_000}})
    assert await ars.kelebihan_harga_turun_ke_titipan(lama, MANAJER, {"id": "amd9"}) == 0
