"""Kolom uang di Pusat Export mengikuti izin yang sama dengan layarnya: Kontrabon per jenis hutangnya (`contra_bon_service.boleh_nominal`), angka
piutang di Analitik Penjualan dan Rapor Sales menurut izin layar piutang dan kwitansi. Berkasnya (`$out`, tidak dikenal database tiruan) diuji di
`tests/test_okt1_ekspor_uang_mongo.py`."""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
KOLOM = ["number", "total_amount", "deductions_total", "net_payable", "paid_total"]


@pytest.fixture(scope="module")
async def kontrabon(db):
    t = {"bills_total": 45965100.0, "deductions_total": 1000.0, "net_payable": 45964100.0, "paid_total": 500.0, "outstanding": 45963600.0}
    for k, jenis in (("CB-USAHA", "usaha"), ("CB-BIAYA", "biaya")):
        await db.contra_bons.insert_one({"id": f"okt_{k}", "number": k, "entity_id": KSC, "ap_ledger": jenis, "supplier_id": "s", "supplier_name": "Pemasok", "status": "scheduled_payment",
                                         "totals": dict(t), "bills": [], "deductions": [], "payments": [], "decisions": [], "timeline": [], "created_at": now_iso()})


async def unduh(klien, h, dataset, kolom=None, **isi):
    return await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "limit": 200, **({"columns": kolom} if kolom else {}), **isi})


async def isi(klien, h):
    r = await unduh(klien, h, "contra_bons", KOLOM)
    assert r.status_code == 200, r.text
    return {x["number"]: [x[k] for k in KOLOM[1:]] for x in r.json()["rows"] if x["number"].startswith("CB-")}


async def test_kontrabon_sama_dengan_layarnya(klien, db, akun, sesi, kepala_admin, peran_tanpa_acuan, kontrabon):
    angka, tutup = [45965100.0, 1000.0, 45964100.0, 500.0], ["••••"] * 4
    dua = {"data_export": ["view", "export"]}
    kepala = {
        "gudang": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
        "tanpa": await sesi(await akun(await peran_tanpa_acuan({"contra_bon": ["view"], **dua}, label="Lihat CB saja"), entitas=(KSC,))),
        "usaha": await sesi(await akun(await peran_tanpa_acuan({"contra_bon": ["view"], "vendor_bill": ["view"], **dua}, label="CB usaha"), entitas=(KSC,))),
        "biaya": await sesi(await akun(await peran_tanpa_acuan({"contra_bon": ["view"], "expense_bill": ["view"], **dua}, label="CB biaya"), entitas=(KSC,)))}
    harap = {"gudang": (tutup, tutup), "tanpa": (tutup, tutup), "usaha": (angka, tutup), "biaya": (tutup, angka)}
    for k, h in kepala.items():
        h = {**h, "X-Entity-Id": KSC}
        assert await isi(klien, h) == dict(zip(("CB-USAHA", "CB-BIAYA"), harap[k])), k
        layar = {x["number"]: x["totals"]["net_payable"] is not None for x in (await klien.get("/api/contra-bons", headers=h)).json() if x["number"].startswith("CB-")}
        assert layar == {n: v[2] != "••••" for n, v in zip(("CB-USAHA", "CB-BIAYA"), harap[k])}, k
        # yang sebagian tertutup juga tidak boleh menyaring, mengurutkan, atau menjumlah menurut nilainya
        for lebih in ({"sort": [{"key": "net_payable", "dir": "desc"}]}, {"filter": {"field": "net_payable", "cmp": "gt", "value": 1}}):
            assert (await unduh(klien, h, "contra_bons", KOLOM, **lebih)).status_code == 403, (k, lebih)
        r = await unduh(klien, h, "contra_bons", ["status", "net_payable"], group_by=["status"])
        assert r.status_code == 200 and all(x["net_payable"] in ("••••", None) for x in r.json()["rows"]), (k, r.text)
    semua = await isi(klien, {**kepala_admin, "X-Entity-Id": KSC})
    assert semua == {"CB-USAHA": angka, "CB-BIAYA": angka}


PIUTANG = {"sales_finance": ("invoiced_value", "cash_received", "open_amount"), "sales_report": ("attributed_cash",)}


@pytest.mark.parametrize("dataset", sorted(PIUTANG))
async def test_angka_piutang_menurut_izin_layar_piutang(akun, dataset):
    from services import export_engine as ee
    from services.export_registry import DATASET_BY_ID
    ds = DATASET_BY_ID[dataset]
    for peran, boleh in (("md", False), ("sales", True), ("finance", True), ("manager", True)):
        ada = {c["key"] for c in (await ee.resolve_columns(await akun(peran, entitas=(KSC,)), ds))[0]}
        assert "number" in ada and [k in ada for k in PIUTANG[dataset]] == [boleh] * len(PIUTANG[dataset]), (peran, ada & set(PIUTANG[dataset]))
