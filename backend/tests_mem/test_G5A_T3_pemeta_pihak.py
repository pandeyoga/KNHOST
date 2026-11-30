"""G5-A T3 (rancangan kartu pihak §6 E5, pendekatan B) — SATU pemeta jurnal → pihak (`services/party_resolver.py`).

Pemeta pelanggan (`_sumber`/`customer_of_journal`) pindah dari `customer_statement_service` (pembungkus lama tetap);
pemeta pemasok baru dipakai rekening koran pemasok (T5) dan kelak pengisi ID pihak & cek harian (Bagian 4). Aturan: tidak
pernah menebak — jurnal tanpa dokumen sumber (manual, impor) atau milik banyak pihak (reklas pindah saldo uang muka
pemasok per PT) = ""; jurnal pembalik mengikuti jurnal asalnya.

Persiapan = FIXTURE langsung (dokumen sumber minimal + jurnal dalam memori; pemeta hanya membaca dokumen sumber).

    python -m pytest backend/tests_mem/test_G5A_T3_pemeta_pihak.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

SUP, SUP2, CUS = "sup_g5a3_a", "sup_g5a3_b", "cus_g5a3"


def _id(awal: str) -> str:
    return f"{awal}_g5a3_{uuid.uuid4().hex[:8]}"


def _je(st: str, sid: str, **lain) -> dict:
    return {"id": _id("je"), "number": _id("JE-UJI"), "source_type": st, "source_id": sid, "entity_id": "ent_ksc",
            "lines": [], "ref": lain.pop("ref", {}), **lain}


@pytest.fixture(scope="module")
async def dok(db, aplikasi):
    d = {"bill": _id("vb"), "cb": _id("cb"), "pr": _id("pret"), "fc": _id("fc"), "pv": _id("pv"), "lcv": _id("lcv"),
         "kas_bill": _id("cash"), "kas_adv": _id("cash"), "kas_cb": _id("cash"), "kas_fc": _id("cash"),
         "so": _id("so"), "rc": _id("arc"), "kas_rc": _id("cash")}
    await db.vendor_bills.insert_one({"id": d["bill"], "bill_number": "VB-G5A3-1", "supplier_id": SUP,
                                      "entity_id": "ent_ksc"})
    await db.contra_bons.insert_one({"id": d["cb"], "number": "CB-G5A3-1", "supplier_id": SUP2, "entity_id": "ent_ksc",
                                     "deductions": [{"id": "ded1", "kind": "supplier_advance"}]})
    await db.purchase_returns.insert_one({"id": d["pr"], "return_number": "PRET-G5A3-1", "supplier_id": SUP,
                                          "entity_id": "ent_ksc"})
    await db.finance_cases.insert_one({"id": d["fc"], "number": "KAS-G5A3-1", "supplier_id": SUP2,
                                       "entity_id": "ent_ksc"})
    await db.payment_variance_decisions.insert_one({"id": d["pv"], "number": "SLB-G5A3-1", "bill_id": d["bill"],
                                                    "entity_id": "ent_ksc"})
    await db.landed_cost_vouchers.insert_one({"id": d["lcv"], "voucher_number": "LCV-G5A3-1",
                                              "provider_name": "Forwarder", "entity_id": "ent_ksc"})
    for kas, rt, rid in ((d["kas_bill"], "vendor_bill", d["bill"]), (d["kas_adv"], "ap_advance", d["bill"]),
                         (d["kas_cb"], "contra_bon", d["cb"]), (d["kas_fc"], "finance_case", d["fc"]),
                         (d["kas_rc"], "ar_receipt", d["rc"])):
        await db.cash_transactions.insert_one({"id": kas, "number": f"KAS-{kas[-4:]}", "ref_type": rt, "ref_id": rid,
                                               "entity_id": "ent_ksc"})
    await db.sales_orders.insert_one({"id": d["so"], "number": "SO-G5A3-1", "customer_id": CUS, "entity_id": "ent_ksc"})
    await db.ar_receipts.insert_one({"id": d["rc"], "number": "AR-G5A3-1", "customer_id": CUS, "entity_id": "ent_ksc"})
    return d


async def test_G5A_T3_U1_pemetaan_pemasok_per_jenis_jurnal(dok):
    from services import party_resolver as pr
    kasus = [
        (_je("vendor_bill", dok["bill"]), SUP, "tagihan"),
        (_je("cash_transaction", dok["kas_bill"]), SUP, "pembayaran"),
        (_je("cash_transaction", dok["kas_adv"]), SUP, "uang_muka"),
        (_je("cash_transaction", dok["kas_cb"]), SUP2, "kontrabon"),
        (_je("cash_transaction", dok["kas_fc"]), SUP2, "kasus"),
        (_je("contra_bon_deduction", f"{dok['cb']}:ded1"), SUP2, "kontrabon"),
        (_je("purchase_return", dok["pr"]), SUP, "retur_beli"),
        (_je("finance_case", f"{dok['fc']}:ap_adv:0"), SUP2, "kasus"),
        (_je("ap_variance_writeoff", dok["pv"]), SUP, "penyesuaian"),
    ]
    for je, harap, jenis in kasus:
        src = await pr.sumber_pemasok(je, {})
        assert (src["supplier_id"], src["doc_type"]) == (harap, jenis), (je["source_type"], src)
        assert await pr.supplier_of_journal(je) == harap


async def test_G5A_T3_U2_tidak_menebak(dok):
    from services import party_resolver as pr
    for je in (_je("manual", "jm1"), _je("pindah_uang_muka_pemasok", "usl1"),
               _je("landed_cost", dok["lcv"]),                       # penyedia jasa tanpa id pemasok terdaftar
               _je("cash_transaction", dok["kas_rc"])):              # kas kwitansi pelanggan
        assert await pr.supplier_of_journal(je) == "", je["source_type"]


async def test_G5A_T3_U3_pembalik_mengikuti_jurnal_asal(db, dok):
    from services import party_resolver as pr
    asal = _je("vendor_bill", dok["bill"])
    await db.journal_entries.insert_one(dict(asal))
    balik = _je("vendor_bill_reversal", dok["bill"], ref={"reverses_entry_id": asal["id"]})
    src = await pr.sumber_pemasok(balik, {})
    assert src["supplier_id"] == SUP and src["reversal"] is True
    rk = _je("cash_transaction", dok["kas_rc"])
    await db.journal_entries.insert_one(dict(rk))
    balik_rk = _je("cash_transaction_void", dok["kas_rc"], ref={"reverses_entry_id": rk["id"]})
    assert await pr.customer_of_journal(balik_rk) == CUS


async def test_G5A_T3_U4_pemeta_pelanggan_satu_sumber(dok):
    """Pembungkus lama tetap memanggil pemeta yang sama (rekening koran pelanggan tidak berubah)."""
    from services import customer_statement_service as css
    from services import party_resolver as pr
    assert css.customer_of_journal is pr.customer_of_journal
    assert css._sumber is pr.sumber_pelanggan                         # noqa: SLF001
    for je in (_je("sales_order", dok["so"]), _je("cash_transaction", dok["kas_rc"]),
               _je("ar_receipt_deposit", dok["rc"])):
        assert await pr.customer_of_journal(je) == CUS, je["source_type"]
    assert await pr.customer_of_journal(_je("vendor_bill", dok["bill"])) == ""
