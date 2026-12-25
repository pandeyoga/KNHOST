"""G6-B T5 (MK-2; laporan 15 N9-06, usulan §2.5-6; keputusan O9-4 "kiriman sebagian langsung jadi stok yang bisa dijual
dan ditagih per kiriman") — pengaturan PT `makloon.posting_kiriman_sebagian = per_kiriman`.

Kerangka SPK dari MK-0 (`rantai`): satu langkah tenun, benang 1.000 kg @ Rp 40.000 = Rp 40.000.000 di mitra, kontrak tenun
Rp 1.000/yd dari hasil; perkiraan hasil langkah difixture 5.000 yd. Kiriman lewat pintu GRN (`_post_mko`, GRN sebagian).

Hitungan tangan:
  Kiriman 1 = 2.000 yd → bagian bahan f = 2.000 ÷ (5.000 − 0) = 0,4 → 400 kg benang = Rp 16.000.000 (sisa di mitra 600 kg
    = Rp 24.000.000); jasa 2.000 × 1.000 = Rp 2.000.000 (tagihan menunggu faktur) → nilai kain Rp 18.000.000 = 9.000/yd.
    Jurnal: Dr 1-1350 / Cr 2-1150 2.000.000; Dr 1-1300 / Cr 1-1350 18.000.000.
  Akhir = 2.900 yd → bahan sisa Rp 24.000.000; jasa = tarif(4.900 yd) 4.900.000 − 2.000.000 = Rp 2.900.000 → nilai
    Rp 26.900.000. Langkah: hasil 4.900 yd, nilai 44.900.000, jasa 4.900.000. WIP SPK = 40 + 2 + 2,9 − 18 − 26,9 = 0.
"""
from __future__ import annotations

import re
import uuid
from contextlib import asynccontextmanager, contextmanager

import pytest

from test_MK0_makloon_cepat import KSC, _filter_larik, buat_spk, kirim, rantai  # noqa: F401

pytestmark = pytest.mark.anyio
AKTOR = {"name": "Uji G6-B T5", "id": "u_g6b_t5"}


@contextmanager
def _filter_larik_indeks():
    """Penyesuai database tiruan (R2 d): mongomock tidak mendukung `array_filters`. Setiap penanda `$[x]` dengan saringan
    kesetaraan satu medan (`{"x.seq": n}`) diterjemahkan menjadi INDEKS unsur yang cocok pada dokumen yang disaring —
    mendukung lebih dari satu penanda (tulisan `forwarded_to`/`forwarded_from` di `forward_step`). Unsur cocok ≠ 1 atau
    dokumen tidak ada → `NotImplementedError` (bukan tebakan)."""
    import mongomock.collection as mc
    asli = mc.Collection.update_one

    def _larik(doc, jalur):
        cur = doc
        for bag in jalur.split("."):
            cur = cur[int(bag)] if isinstance(cur, list) else (cur or {}).get(bag)
        return cur or []

    def update_one(self, filter, update, upsert=False, bypass_document_validation=False, collation=None,
                   array_filters=None, hint=None, session=None, let=None):
        if array_filters:
            doc = self.find_one(filter)
            if doc is None:
                raise NotImplementedError(f"penyesuai uji: dokumen tidak ditemukan untuk {filter}")
            syarat = {}
            for af in array_filters:
                if len(af) != 1:
                    raise NotImplementedError(f"penyesuai uji hanya saringan satu medan: {af}")
                (kunci, nilai), = af.items()
                penanda, medan = kunci.split(".", 1)
                syarat[penanda] = (medan, nilai)

            def ganti(jalur):
                while (m := re.search(r"\.\$\[(\w+)\]", jalur)):
                    medan, nilai = syarat[m.group(1)]
                    cocok = [i for i, e in enumerate(_larik(doc, jalur[:m.start()])) if e.get(medan) == nilai]
                    if len(cocok) != 1:
                        raise NotImplementedError(f"penyesuai uji: {len(cocok)} unsur cocok untuk {jalur}")
                    jalur = f"{jalur[:m.start()]}.{cocok[0]}{jalur[m.end():]}"
                return jalur
            update = {op: {ganti(j): v for j, v in isi.items()} for op, isi in update.items()}
        return asli(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation,
                    collation=collation, hint=hint, session=session, let=let)

    mc.Collection.update_one = update_one
    try:
        yield
    finally:
        mc.Collection.update_one = asli


def satu_langkah(d, kontrak=None):
    return [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "contract_id": kontrak or d["kA"],
             "output_product_id": d["g"]}]


@asynccontextmanager
async def mode(nilai):
    from services import config_resolver as resolver
    await resolver.set_value("makloon.posting_kiriman_sebagian", nilai, scope_type="entity", scope_id=KSC,
                             reason="uji G6-B T5 kiriman", actor="uji")
    try:
        yield
    finally:
        await resolver.clear_layer("makloon.posting_kiriman_sebagian", scope_type="entity", scope_id=KSC, actor="uji",
                                   reason="pulihkan uji G6-B T5")


async def spk(klien, h, db, d, *, perkiraan=5_000.0, kontrak=None):
    o = await buat_spk(klien, h, d, material=d["y"], qty=1000, steps=satu_langkah(d, kontrak))
    await kirim(klien, h, d, o["id"], 1)
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 1},
                                       {"$set": {"steps.$.expected_output_qty": perkiraan}})
    return o["id"]


async def kiriman(db, d, mko, qty, *, grn_id=""):
    """Kiriman sebagian lewat pintu GRN (`goods_receipt_close_service._post_mko`), satu roll ber-LOT."""
    from services.goods_receipt_close_service import _post_mko
    gid = grn_id or f"grn_g6bt5_{uuid.uuid4().hex[:8]}"
    grn = {"id": gid, "number": f"GRN-{gid[-6:]}", "mko_partial": True, "warehouse_id": d["wh"],
           "dn": {"number": f"SJ-{gid[-4:]}"}}
    lines = [{"role": "output", "counted": {"qty": qty, "makloon_rolls": [
        {"lot": f"LOT-{gid[-6:]}", "length": qty, "grade": "A"}]}}]
    with _filter_larik():
        await _post_mko(grn, mko, 1, lines, AKTOR)
    return gid


async def akhir(db, mko, qty):
    from services.makloon_order_service import receive_step
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    with _filter_larik():
        await receive_step(mko, 1, {"actual_output_qty": qty, "output_warehouse_id": order["target_warehouse_id"],
                                    "rolls": [{"lot": f"LOT-AKHIR-{mko[-6:]}", "length": qty, "grade": "A"}]},
                           actor_name="Uji G6-B T5")
    return await db.makloon_orders.find_one({"id": mko}, {"_id": 0})


async def langkah(db, mko):
    return (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]


async def jurnal(db, st, sid):
    return await db.journal_entries.find_one({"source_type": st, "source_id": sid, "status": {"$ne": "void"}},
                                             {"_id": 0})


def jumlah(je, akun):
    return round(sum(float(ln.get("debit") or 0) - float(ln.get("credit") or 0) for ln in je["lines"]
                     if ln["account_code"] == akun), 2)


async def sisa_mitra(db, mko):
    rolls = await db.inventory_rolls.find({"bucket_ref.id": f"{mko}:1", "status": "subcon"}, {"_id": 0}).to_list(50)
    return (round(sum(float(r["length_remaining"]) for r in rolls), 2),
            round(sum(float(r["length_remaining"]) * float(r["unit_cost"]) for r in rolls), 2))


async def wip_spk(db, mko):
    from services.gl_service import ACC_WIP_SUBCON
    tot = 0.0
    async for je in db.journal_entries.find({"source_id": {"$regex": f"^{mko}"}, "status": {"$ne": "void"}}, {"_id": 0}):
        tot += jumlah(je, ACC_WIP_SUBCON)
    async for b in db.vendor_bills.find({"makloon_order_id": mko}, {"_id": 0, "id": 1}):
        async for je in db.journal_entries.find({"source_id": b["id"], "status": {"$ne": "void"}}, {"_id": 0}):
            tot += jumlah(je, ACC_WIP_SUBCON)
    return round(tot, 2)


async def test_G6B_T5_U1_bawaan_ditahan(klien, kepala_admin, db, rantai):
    d = rantai
    mko = await spk(klien, kepala_admin, db, d)
    await kiriman(db, d, mko, 2_000)
    s = await langkah(db, mko)
    k = s["partial_receipts"][0]
    assert k["posted"] is False and k.get("mode", "ditahan") != "per_kiriman"
    assert await db.vendor_bills.count_documents({"makloon_order_id": mko}) == 0
    assert await sisa_mitra(db, mko) == (1_000.0, 40_000_000.0)


async def test_G6B_T5_U2_U3_kiriman_lalu_akhir(klien, kepala_admin, db, rantai):
    from services import makloon_rekon_service as rekon
    d = rantai
    awal = await rekon.rekonsiliasi(KSC)
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
    s = await langkah(db, mko)
    k = s["partial_receipts"][0]
    assert (k["mode"], k["posted"], k["fraction"], k["material_value"], k["service_value"], k["value"]) == \
        ("per_kiriman", True, 0.4, 16_000_000.0, 2_000_000.0, 18_000_000.0)
    assert (s["kiriman_qty"], s["kiriman_value"], s["status"]) == (2_000.0, 18_000_000.0, "issued")
    assert await sisa_mitra(db, mko) == (600.0, 24_000_000.0)
    roll = await db.inventory_rolls.find_one({"id": k["lots"][0]["roll_id"]}, {"_id": 0})
    assert (roll["length_remaining"], round(roll["unit_cost"], 2), roll["product_id"]) == (2_000.0, 9_000.0, d["g"])
    assert roll["status"] in ("available", "quarantine")
    vb = await db.vendor_bills.find_one({"id": k["bill_id"]}, {"_id": 0})
    assert (vb["status"], vb["net_amount"], vb["makloon_order_id"]) == ("awaiting_invoice", 2_000_000.0, mko)
    jr = await jurnal(db, "subcon_receipt", f"{mko}:1:k1")
    assert jumlah(jr, "1-1300") == 18_000_000.0 and jumlah(jr, "1-1350") == -18_000_000.0
    assert jumlah(await jurnal(db, "subcon_service", k["bill_id"]), "2-1150") == -2_000_000.0
    assert s["gl_status"] == "posted"
    # ── akhir 2.900 yd ──
    s = (await akhir(db, mko, 2_900))["steps"][0]
    assert (s["status"], s["actual_output_qty"], s["output_value"], s["service_value"]) == \
        ("received", 4_900.0, 44_900_000.0, 4_900_000.0)
    final_bill = await db.vendor_bills.find_one({"id": s["service_bill_id"]}, {"_id": 0})
    assert final_bill["net_amount"] == 2_900_000.0
    jr = await jurnal(db, "subcon_receipt", f"{mko}:1")
    assert jumlah(jr, "1-1300") == 26_900_000.0
    assert await sisa_mitra(db, mko) == (0.0, 0.0) and await wip_spk(db, mko) == 0.0
    assert len(s["lots"]) == 2
    akhir_rk = await rekon.rekonsiliasi(KSC)
    assert akhir_rk["wip"]["selisih"] == awal["wip"]["selisih"]
    assert akhir_rk["gr_ir"]["selisih_makloon"] == awal["gr_ir"]["selisih_makloon"]


async def test_G6B_T5_U4_U5_akan_datang_dan_stok_di_mitra(klien, kepala_admin, db, rantai):
    from services import makloon_wip_service as wip
    from services.stock_figures import incoming_rows
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
    rows = [r for r in await incoming_rows([d["g"]], sources=("makloon",)) if r["doc_id"] == mko]
    assert len(rows) == 1 and round(rows[0]["qty"], 2) == 3_000.0
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    b = next(x for x in await wip.langkah_di_mitra([o]) if x["mko_id"] == mko)
    assert (round(b["sisa_qty"], 2), round(b["kembali_qty"], 2)) == (600.0, 2_000.0)


async def test_G6B_T5_U6_batal_kiriman_per_kiriman_ditolak(klien, kepala_admin, db, rantai):
    from fastapi import HTTPException

    from services.makloon_order_service import cancel_partial_receipt
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        gid = await kiriman(db, d, mko, 2_000)
    with pytest.raises(HTTPException) as e:
        await cancel_partial_receipt(mko, 1, gid, "salah input kiriman", AKTOR)
    assert e.value.status_code == 409 and "sudah menjadi stok" in e.value.detail


async def test_G6B_T5_U7_jurnal_gagal_lalu_ulang_dan_grn_diulang(klien, kepala_admin, db, rantai, paksa_jurnal_gagal):
    from services import posting_registry as preg
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        async with paksa_jurnal_gagal("sisip", source_type="subcon_receipt"):
            gid = await kiriman(db, d, mko, 2_000)
        assert (await langkah(db, mko))["gl_status"] == "failed"
        await kiriman(db, d, mko, 2_000, grn_id=gid)   # GRN ditutup ulang → tidak ada roll/tagihan kembar
    s = await langkah(db, mko)
    assert len(s["partial_receipts"]) == 1 and s["kiriman_qty"] == 2_000.0
    assert await db.vendor_bills.count_documents({"makloon_order_id": mko}) == 1
    await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    n = await db.journal_entries.count_documents({"source_type": "subcon_receipt", "source_id": f"{mko}:1:k1",
                                                  "status": {"$ne": "void"}})
    assert n == 1 and (await langkah(db, mko))["gl_status"] == "posted"
    assert await sisa_mitra(db, mko) == (600.0, 24_000_000.0)


async def test_G6B_T5_U8_kiriman_melebihi_perkiraan(klien, kepala_admin, db, rantai):
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 6_000)
    k = (await langkah(db, mko))["partial_receipts"][0]
    assert (k["fraction"], k["material_value"], k["value"]) == (1.0, 40_000_000.0, 46_000_000.0)
    assert await sisa_mitra(db, mko) == (0.0, 0.0)
    s = (await akhir(db, mko, 100))["steps"][0]
    final_bill = await db.vendor_bills.find_one({"id": s["service_bill_id"]}, {"_id": 0})
    assert final_bill["net_amount"] == 100_000.0 and s["output_value"] == 46_100_000.0
    assert await wip_spk(db, mko) == 0.0


async def test_G6B_T5_U9_kontrak_borongan_ditagih_di_akhir(klien, kepala_admin, db, rantai):
    d = rantai
    k_lot = f"klot_g6bt5_{uuid.uuid4().hex[:6]}"
    await db.supplier_contracts.insert_one({
        "id": k_lot, "contract_number": f"KSC/SCT-LOT-{k_lot[-4:]}", "contract_type": "makloon",
        "partner_kind": "makloon", "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "lot",
        "tariff_rate": 3_000_000, "shrinkage_pct": 3, "status": "active", "entity_id": KSC,
        "tariff_qty_source": "output"})
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k_lot)
        await kiriman(db, d, mko, 2_000)
    k = (await langkah(db, mko))["partial_receipts"][0]
    assert (k["service_value"], k.get("bill_id") or "") == (0.0, "")
    s = (await akhir(db, mko, 2_900))["steps"][0]
    assert (await db.vendor_bills.find_one({"id": s["service_bill_id"]}, {"_id": 0}))["net_amount"] == 3_000_000.0
    assert await wip_spk(db, mko) == 0.0


async def test_G6B_T5_U10_tanpa_perkiraan_tetap_ditahan(klien, kepala_admin, db, rantai):
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, perkiraan=0.0)
        await kiriman(db, d, mko, 2_000)
    s = await langkah(db, mko)
    assert s["partial_receipts"][0]["posted"] is False and s["partial_receipts"][0].get("mode") != "per_kiriman"
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert "perkiraan hasil" in o["timeline"][-1]["note"]


async def test_G6B_T5_U11_campuran_ditahan_lalu_per_kiriman(klien, kepala_admin, db, rantai):
    d = rantai
    mko = await spk(klien, kepala_admin, db, d)
    await kiriman(db, d, mko, 1_000)                       # ditahan (bawaan)
    async with mode("per_kiriman"):
        await kiriman(db, d, mko, 2_000)                   # f = 2.000 ÷ 5.000 = 0,4 → 16.000.000
    s = await langkah(db, mko)
    assert [x.get("mode", "ditahan") for x in s["partial_receipts"]] == ["ditahan", "per_kiriman"]
    assert s["partial_receipts"][1]["material_value"] == 16_000_000.0
    s = (await akhir(db, mko, 1_900))["steps"][0]          # + 1.000 ditahan = 2.900 di penerimaan akhir
    assert (s["actual_output_qty"], s["output_value"], s["service_value"]) == (4_900.0, 44_900_000.0, 4_900_000.0)
    assert await wip_spk(db, mko) == 0.0


async def test_G6B_T5_U12_cocokkan_faktur_tagihan_kiriman(klien, kepala_admin, db, rantai):
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
    k = (await langkah(db, mko))["partial_receipts"][0]
    r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                         json={"supplier_invoice_no": "INV-K1", "net_amount": 2_000_000, "bill_id": k["bill_id"]})
    assert r.status_code == 200, r.text
    assert (await db.vendor_bills.find_one({"id": k["bill_id"]}, {"_id": 0}))["status"] == "posted"
    assert jumlah(await jurnal(db, "subcon_service_invoice", k["bill_id"]), "2-1150") == 2_000_000.0


async def kiriman_roll(db, d, mko, panjang, *, seq=1, grn_id=""):
    """Kiriman sebagian lewat pintu GRN dengan beberapa roll (`panjang` = panjang tiap roll)."""
    from services.goods_receipt_close_service import _post_mko
    gid = grn_id or f"grn_g6bt5r_{uuid.uuid4().hex[:8]}"
    grn = {"id": gid, "number": f"GRN-{gid[-6:]}", "mko_partial": True, "warehouse_id": d["wh"],
           "dn": {"number": f"SJ-{gid[-4:]}"}}
    lines = [{"role": "output", "counted": {"qty": sum(panjang), "makloon_rolls": [
        {"lot": f"LOT-{gid[-6:]}-{i}", "length": p, "grade": "A"} for i, p in enumerate(panjang)]}}]
    with _filter_larik():
        await _post_mko(grn, mko, seq, lines, AKTOR)
    return gid


async def test_G6B_T5_U14_tarif_per_roll_kumulatif(klien, kepala_admin, db, rantai):
    """Tinjauan G6-B T5 (probe P1): kontrak Rp 50.000/roll. Kiriman 4 roll → jasa 4 × 50.000 = 200.000; kiriman 2 roll →
    tarif kumulatif 6 roll 300.000 − 200.000 = 100.000; akhir 2 roll → 8 roll 400.000 − 300.000 = 100.000. Total
    Rp 400.000 (dulu 200.000: jumlah roll tidak kumulatif)."""
    from services.makloon_order_service import receive_step
    d = rantai
    k = f"kroll_g6bt5_{uuid.uuid4().hex[:6]}"
    await db.supplier_contracts.insert_one({
        "id": k, "contract_number": f"KSC/SCT-ROLL-{k[-4:]}", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "roll", "tariff_rate": 50_000,
        "shrinkage_pct": 3, "status": "active", "entity_id": KSC, "tariff_qty_source": "output"})
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k)
        await kiriman_roll(db, d, mko, [500, 500, 500, 500])
        await kiriman_roll(db, d, mko, [500, 500])
    s = await langkah(db, mko)
    assert [x["service_value"] for x in s["partial_receipts"]] == [200_000.0, 100_000.0]
    order = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "target_warehouse_id": 1})
    with _filter_larik():
        await receive_step(mko, 1, {"actual_output_qty": 1000, "output_warehouse_id": order["target_warehouse_id"],
                                    "rolls": [{"lot": "LA1", "length": 500, "grade": "A"},
                                              {"lot": "LA2", "length": 500, "grade": "A"}]}, actor_name="uji")
    s = await langkah(db, mko)
    assert (s["tariff"], s["service_value"]) == (100_000.0, 400_000.0)
    assert await wip_spk(db, mko) == 0.0


async def rekon_wip():
    from services import makloon_rekon_service as rekon
    r = await rekon.rekonsiliasi(KSC)
    return r["wip"]["selisih"], r["gr_ir"]["selisih_makloon"]


def sela_klaim(monkeypatch, aksi, aksi_sela):
    """Jalankan `aksi_sela()` SEKALI tepat sebelum klaim saga `aksi` (balapan baca-sebelum-klaim)."""
    from services import atomic_claim
    asli = atomic_claim.claim
    sudah = {"x": False}

    async def klaim(coll, doc_id, action, **kw):
        if action == aksi and not sudah["x"]:
            sudah["x"] = True
            await aksi_sela()
        return await asli(coll, doc_id, action, **kw)

    monkeypatch.setattr(atomic_claim, "claim", klaim)


async def test_G6B_T5_U15_terima_akhir_saat_kiriman_lain_lolos_409_lalu_ulang(klien, kepala_admin, db, rantai,
                                                                               monkeypatch):
    """Tinjauan G6-B T5 (probe P3): penerimaan akhir membaca kiriman per kiriman SEBELUM klaim; kiriman lain selesai di
    sela itu → klaim berversi (`kiriman_n`) menolak 409 tanpa tulisan & tanpa kunci tertinggal; ulang → total benar
    (2.000 + 1.000 + 2.000 = 5.000 yd, tiga roll), WIP SPK 0, rekon MK-1 tidak bergeser."""
    from fastapi import HTTPException
    d = rantai
    awal = await rekon_wip()
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 2_000)
        sela_klaim(monkeypatch, "makloon_receive_step", lambda: kiriman(db, d, mko, 1_000))
        with pytest.raises(HTTPException) as e:
            await akhir(db, mko, 2_000)
        assert e.value.status_code == 409
        o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
        assert "saga_lock" not in o and o["steps"][0]["status"] == "issued" and o["steps"][0]["kiriman_qty"] == 3_000.0
        s = (await akhir(db, mko, 2_000))["steps"][0]
    assert (s["actual_output_qty"], len(s["lots"])) == (5_000.0, 3)
    assert await wip_spk(db, mko) == 0.0 and await rekon_wip() == awal


async def test_G6B_T5_U16_dua_kiriman_bersamaan_dihitung_ulang_di_bawah_klaim(klien, kepala_admin, db, rantai,
                                                                             monkeypatch):
    """Tinjauan G6-B T5 (probe P4b): kiriman B 5.000 yd dibaca saat belum ada kiriman; kiriman A 2.000 yd selesai di sela
    baca dan klaim B. B dihitung ulang dari langkah yang DIKUNCI: ke-2, f = min(5.000 ÷ (5.000 − 2.000), 1) = 1 → sisa
    bahan Rp 24.000.000; jasa kumulatif 7.000 × 1.000 − 2.000.000 = Rp 5.000.000; id roll & jurnal `k2` sendiri."""
    d = rantai
    awal = await rekon_wip()
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        sela_klaim(monkeypatch, "makloon_kiriman", lambda: kiriman(db, d, mko, 2_000))
        await kiriman(db, d, mko, 5_000)
    s = await langkah(db, mko)
    a, b = s["partial_receipts"]
    assert (a["n"], a["out_qty"], b["n"], b["out_qty"], b["fraction"]) == (1, 2_000.0, 2, 5_000.0, 1.0)
    assert (b["material_value"], b["service_value"], b["gl_part"]) == (24_000_000.0, 5_000_000.0, "k2")
    assert {x["roll_id"] for x in a["lots"]}.isdisjoint({x["roll_id"] for x in b["lots"]})
    assert await jurnal(db, "subcon_receipt", f"{mko}:1:k2") is not None
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert "saga_lock" not in o and await sisa_mitra(db, mko) == (0.0, 0.0)
    assert await rekon_wip() == awal


async def test_G6B_T5_U17_dua_kiriman_bersamaan_f_kurang_dari_satu(klien, kepala_admin, db, rantai, monkeypatch):
    """Probe P4: B 3.000 yd dibaca dengan f basi 3.000 ÷ 5.000 = 0,6; A 2.000 lolos di sela → B dihitung ulang
    f = 3.000 ÷ 3.000 = 1 (tanpa 409 CAS, tanpa kunci tertinggal)."""
    d = rantai
    awal = await rekon_wip()
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        sela_klaim(monkeypatch, "makloon_kiriman", lambda: kiriman(db, d, mko, 2_000))
        await kiriman(db, d, mko, 3_000)
    s = await langkah(db, mko)
    assert [(x["n"], x["fraction"]) for x in s["partial_receipts"]] == [(1, 0.4), (2, 1.0)]
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert "saga_lock" not in o and await rekon_wip() == awal


async def test_G6B_T5_U18_teruskan_tidak_membawa_roll_kiriman_di_gudang(klien, kepala_admin, db, rantai):
    """Tinjauan G6-B T5 (probe P5): SPK tiga langkah; kiriman per kiriman 2.000 yd langkah 1 sudah di gudang, lalu
    2.900 yd diteruskan mitra → mitra langkah 2. Hanya roll yang lahir di penerimaan terusan (2.900 yd) dikirim ke mitra
    langkah 2; roll kiriman tetap di gudang (bukan `subcon`). Selisih faktur tagihan akhir juga hanya menilai roll akhir.
    R2 (d): tulisan penanda `forwarded_*` (dua `array_filters`) dijalankan lewat penyesuai indeks, jadi terusan selesai
    utuh dan penandanya diperiksa."""
    from services import makloon_ap_service as ap
    from services.makloon_order_service import forward_step
    from test_MK0_makloon_cepat import tiga_langkah
    d = rantai
    async with mode("per_kiriman"):
        o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=tiga_langkah(d))
        mko = o["id"]
        await kirim(klien, kepala_admin, d, mko, 1)
        await db.makloon_orders.update_one({"id": mko, "steps.seq": 1},
                                           {"$set": {"steps.$.expected_output_qty": 5_000.0}})
        await kiriman(db, d, mko, 2_000)
        kroll = (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]
        with _filter_larik_indeks():
            await forward_step(mko, 1, {"actual_output_qty": 2_900, "rolls": [{"lot": "TRS", "length": 2_900}]},
                               actor_name="uji", can_set_service_value=True)
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    s1, s2 = o["steps"][0], o["steps"][1]
    assert (s1["forwarded_to"]["seq"], s1["forwarded_to"]["qty"], s2["forwarded_from"]["seq"]) == (2, 2_900.0, 1)
    assert kroll not in s1["forwarded_to"]["roll_ids"]
    assert (await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0}))["status"] != "subcon"
    assert s2["status"] == "issued" and round(float(s2["input_qty"]), 2) == 2_900.0
    akhir_ids = {x["roll_id"] for x in s1["lots"] if not x.get("kiriman_ke")}
    bill = await db.vendor_bills.find_one({"id": s1["service_bill_id"]}, {"_id": 0})
    assert {x["roll_id"] for x in ap._lots_tagihan(s1, bill)} == akhir_ids and kroll not in akhir_ids


async def tutup(db, mko):
    """Tutup langkah (aksi tersendiri, bukan penerimaan barang): semua hasil sudah datang per kiriman."""
    from services.makloon_order_service import tutup_langkah_kiriman
    with _filter_larik():
        await tutup_langkah_kiriman(mko, 1, actor_name="Uji G6-B T5")
    return (await db.makloon_orders.find_one({"id": mko}, {"_id": 0}))["steps"][0]


async def kontrak_lot(db, d, tarif=3_000_000):
    k = f"klot_g6bt5_{uuid.uuid4().hex[:6]}"
    await db.supplier_contracts.insert_one({
        "id": k, "contract_number": f"KSC/SCT-LOTX-{k[-4:]}", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "lot", "tariff_rate": tarif,
        "shrinkage_pct": 3, "status": "active", "entity_id": KSC, "tariff_qty_source": "output"})
    return k


async def test_G6B_T5_U23_tutup_langkah_di_pt_mode_grn(klien, kepala_admin, db, rantai):
    """Tinjauan ulang G6-B (temuan 7 / I-2, probe RR3): PT bermode penerimaan "Per kedatangan (surat jalan)". Kiriman per
    kiriman lewat GRN 4.500 yd (kontrak lot Rp 3.000.000; f = 0,9 → bahan 36.000.000, sisa 4.000.000 di mitra), lalu
    pintu "Tutup langkah" (`POST …/steps/1/tutup-kiriman`, aksi tersendiri — tidak terkena penjaga mode penerimaan) →
    langkah selesai; selisih hasil dinilai (4.500 vs perkiraan 5.000 = −10 % → klaim terbuka); jasa lot ditagih;
    nilai penutup = 4.000.000 + 3.000.000 = Rp 7.000.000."""
    from services import config_resolver as resolver
    d = rantai
    k = await kontrak_lot(db, d)
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k)
        await kiriman(db, d, mko, 4_500)
        await resolver.set_value("receiving.mode", "grn", scope_type="entity", scope_id=KSC, reason="uji G6-B mode grn",
                                 actor="uji")
        try:
            r = await klien.post(f"/api/makloon-orders/{mko}/receive", headers=kepala_admin,
                                 json={"step_seq": 1, "actual_output_qty": 0, "rolls": []})
            assert r.status_code == 409, r.text   # penerimaan barang tetap dijaga mode GRN
            with _filter_larik():
                r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/tutup-kiriman", headers=kepala_admin, json={})
        finally:
            await resolver.clear_layer("receiving.mode", scope_type="entity", scope_id=KSC, actor="uji",
                                       reason="pulihkan uji G6-B mode grn")
    assert r.status_code == 200, r.text
    s = await langkah(db, mko)
    assert (s["status"], s["actual_output_qty"], s["claim"]["status"]) == ("received", 4_500.0, "open")
    assert s["tutup_kiriman"]["nilai"] == 7_000_000.0
    assert (await db.vendor_bills.find_one({"id": s["service_bill_id"]}, {"_id": 0}))["net_amount"] == 3_000_000.0
    assert await wip_spk(db, mko) == 0.0


async def test_G6B_T5_U25_faktur_akhir_berselisih_sesudah_tutup_menaikkan_roll_kiriman(klien, kepala_admin, db,
                                                                                       rantai):
    """Tinjauan ulang G6-B I-1 (probe RR1): langkah ditutup → nilai tagihan akhir (jasa lot) ditanggung roll kiriman.
    Faktur tagihan akhir 3.100.000 (+100.000, toleransi 5 %) → bagian roll yang masih ada menaikkan nilai kain
    (O9-2 b): Dr 1-1300 100.000 / Cr 2-1100; biaya roll kiriman 10.750 → 10.775 (100.000 ÷ 4.000); tanpa akun selisih
    (tidak ada yang terjual); rekon MK-1 tidak bergeser."""
    from test_G6B_T2_selisih_otomatis import toleransi
    d = rantai
    awal = await rekon_wip()
    k = await kontrak_lot(db, d)
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k)
        await kiriman(db, d, mko, 4_000)
        kroll = (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]
        s = await tutup(db, mko)
    assert round((await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0}))["unit_cost"], 2) == 10_750.0
    async with toleransi(5.0):
        r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=kepala_admin,
                             json={"supplier_invoice_no": "INV-U25", "net_amount": 3_100_000, "ppn_amount": 0})
    assert r.status_code == 200, r.text
    je = await jurnal(db, "subcon_invoice_variance", s["service_bill_id"])
    assert jumlah(je, "1-1300") == 100_000.0 and jumlah(je, "2-1100") == -100_000.0 and len(je["lines"]) == 2
    assert round((await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0}))["unit_cost"], 2) == 10_775.0
    assert await rekon_wip() == awal


async def test_G6B_T5_U24_tutup_langkah_mode_legacy_lewat_pintu_sendiri(klien, kepala_admin, db, rantai,
                                                                       peran_tanpa_acuan, akun, sesi):
    """Mode penerimaan bawaan (layar lama): pintu yang sama menutup langkah; izin = `makloon_order.receive` (bukan nama
    peran) — tanpa izin 403; penerimaan biasa qty 0 tanpa roll TIDAK menutup langkah (400, perilaku lama)."""
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 5_000)
    with _filter_larik():
        r = await klien.post(f"/api/makloon-orders/{mko}/receive", headers=kepala_admin,
                             json={"step_seq": 1, "actual_output_qty": 0, "rolls": []})
    assert r.status_code == 400, r.text
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Lihat MKO G6B")))
    r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/tutup-kiriman", headers=tanpa, json={})
    assert r.status_code == 403, r.text
    boleh = await sesi(await akun(await peran_tanpa_acuan({"makloon_order": ["view", "receive"]},
                                                          label="Terima MKO G6B")))
    with _filter_larik():
        r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/tutup-kiriman", headers=boleh, json={})
    assert r.status_code == 200, r.text
    assert (await langkah(db, mko))["status"] == "received" and await wip_spk(db, mko) == 0.0
    r = await klien.post(f"/api/makloon-orders/{mko}/steps/1/tutup-kiriman", headers=boleh, json={})
    assert r.status_code == 409, r.text   # sudah ditutup


async def test_G6B_T5_U19_semua_datang_per_kiriman_langkah_bisa_ditutup(klien, kepala_admin, db, rantai):
    """Tinjauan G6-B T5 (probe P6): kiriman 5.000 yd (f = 1, bahan habis) lalu tutup langkah (hasil tambahan 0) → langkah
    diterima, total 5.000 yd, selisih hasil dinilai (sesuai perkiraan → tanpa klaim), tanpa jurnal penutup (nilai 0),
    WIP SPK 0, rekon MK-1 tidak bergeser."""
    d = rantai
    awal = await rekon_wip()
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 5_000)
        s = await tutup(db, mko)
    assert (s["status"], s["actual_output_qty"], s["output_value"]) == ("received", 5_000.0, 45_000_000.0)
    assert (s.get("claim") or {}).get("status") in (None, "none")
    assert not (s.get("tutup_kiriman") or {}).get("nilai")
    assert await wip_spk(db, mko) == 0.0 and await rekon_wip() == awal


async def test_G6B_T5_U20_tutup_menagih_borongan_dan_sisa_bahan_ke_roll_kiriman(klien, kepala_admin, db, rantai):
    """Kontrak per lot Rp 3.000.000; kiriman 4.000 yd (f = 0,8 → bahan 32.000.000, jasa 0, roll 8.000/yd). Tutup langkah:
    sisa bahan 200 kg = 8.000.000 + jasa lot 3.000.000 = Rp 11.000.000 → menaikkan biaya roll kiriman (masih di gudang)
    11.000.000 ÷ 4.000 = 2.750/yd → 10.750; jurnal penutup Dr 1-1300 / Cr 1-1350 11.000.000; tagihan jasa 3.000.000."""
    d = rantai
    awal = await rekon_wip()
    k_lot = f"klot2_g6bt5_{uuid.uuid4().hex[:6]}"
    await db.supplier_contracts.insert_one({
        "id": k_lot, "contract_number": f"KSC/SCT-LOT2-{k_lot[-4:]}", "contract_type": "makloon",
        "partner_kind": "makloon", "partner_id": d["mA"], "process_type": "tenun", "tariff_basis": "lot",
        "tariff_rate": 3_000_000, "shrinkage_pct": 3, "status": "active", "entity_id": KSC,
        "tariff_qty_source": "output"})
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d, kontrak=k_lot)
        await kiriman(db, d, mko, 4_000)
        kroll = (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]
        s = await tutup(db, mko)
    assert s["status"] == "received" and s["tutup_kiriman"]["nilai"] == 11_000_000.0
    assert (await db.vendor_bills.find_one({"id": s["service_bill_id"]}, {"_id": 0}))["net_amount"] == 3_000_000.0
    je = await jurnal(db, "subcon_tutup_kiriman", f"{mko}:1")
    assert jumlah(je, "1-1300") == 11_000_000.0 and jumlah(je, "1-1350") == -11_000_000.0
    r = await db.inventory_rolls.find_one({"id": kroll}, {"_id": 0})
    assert round(r["unit_cost"], 2) == 10_750.0
    assert s["output_value"] == 43_000_000.0 and await wip_spk(db, mko) == 0.0 and await rekon_wip() == awal


async def test_G6B_T5_U21_tutup_dengan_roll_kiriman_terjual_ke_hpp(klien, kepala_admin, db, rantai):
    """Putusan lead R2 (a)(ii): roll kiriman sudah terkirim ke pelanggan saat langkah ditutup dengan nilai penutup > 0 →
    bagiannya ke HPP lewat pemetaan HPP yang ada (`persediaan.hpp`, sama dengan pengiriman), BUKAN akun
    `makloon.selisih_harga_jasa` — jadi tutup langkah tidak butuh pemetaan selisih (tidak ada 409 H4) dan pemetaan HPP PT
    dihormati."""
    from services import gl_mapping_service as glm
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        await kiriman(db, d, mko, 4_000)                     # f = 0,8 → sisa bahan 8.000.000 di mitra
        kroll = (await langkah(db, mko))["partial_receipts"][0]["lots"][0]["roll_id"]
        await db.inventory_rolls.update_one({"id": kroll}, {"$set": {"status": "delivered", "length_remaining": 0.0}})
        s = await tutup(db, mko)                             # tanpa pemetaan selisih jasa → tetap jalan
    assert s["status"] == "received" and s["tutup_kiriman"]["out_amount"] == 8_000_000.0
    je = await jurnal(db, "subcon_tutup_kiriman", f"{mko}:1")
    assert jumlah(je, "5-1000") == 8_000_000.0 and jumlah(je, "1-1350") == -8_000_000.0
    assert {ln.get("mapping_key") for ln in je["lines"] if ln["account_code"] == "5-1000"} == {"persediaan.hpp"}
    assert await wip_spk(db, mko) == 0.0
    # pemetaan HPP per PT ikut: langkah kedua dengan HPP dipetakan ke akun lain
    await glm.set_mapping("persediaan.hpp", KSC, "5-1100", "uji G6-B T5 U21", AKTOR)
    try:
        async with mode("per_kiriman"):
            mko2 = await spk(klien, kepala_admin, db, d)
            await kiriman(db, d, mko2, 4_000)
            kroll2 = (await langkah(db, mko2))["partial_receipts"][0]["lots"][0]["roll_id"]
            await db.inventory_rolls.update_one({"id": kroll2},
                                                {"$set": {"status": "delivered", "length_remaining": 0.0}})
            await tutup(db, mko2)
    finally:
        await glm.reset_mapping("persediaan.hpp", KSC, "pulihkan uji G6-B T5 U21", AKTOR)
    je2 = await jurnal(db, "subcon_tutup_kiriman", f"{mko2}:1")
    assert jumlah(je2, "5-1100") == 8_000_000.0 and jumlah(je2, "5-1000") == 0.0


async def test_G6B_T5_U22_kiriman_qc_mendapat_spk_inspeksi(klien, kepala_admin, db, rantai):
    """Tinjauan G6-B T5 (probe P8; INV-QC-02): kiriman per kiriman pada langkah kain terakhir ber-QC membuka tugas QC
    sendiri DAN SPK inspeksinya (jalur `makloon_receipt_qc.after_receipt` yang sama dengan penerimaan biasa); tag RFID
    otomatis ikut pengaturan penerimaan yang ada."""
    from services import inbound_qc_common as iqc
    from services import inspection_service as ins
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        assert await iqc.qc_on_receipt_enabled(KSC), "prasyarat fixture: QC penerimaan aktif"
        await kiriman(db, d, mko, 2_000)
    k = (await langkah(db, mko))["partial_receipts"][0]
    rq = k.get("receipt_qc") or {}
    assert rq.get("required") and rq.get("task_ids")
    assert rq.get("inspections") and all(x.get("task_id") in rq["task_ids"] for x in rq["inspections"])
    for t in rq["task_ids"]:
        assert await db[ins.COLL].find_one({"task_id": t}, {"_id": 0, "id": 1}) is not None, t


def test_G6B_T5_U13_cetak_spk_menyebut_kiriman_jadi_stok():
    """Cetakan SPK (riwayat kiriman bertahap): kiriman per kiriman bukan "Digabung ke penerimaan akhir"."""
    from services.pdf_resolvers import _mko_partial_tables
    t = _mko_partial_tables([{"seq": 1, "output_unit": "yard", "partial_receipts": [
        {"grn_number": "GRN-1", "out_qty": 2000, "rolls": [{}], "posted": True, "mode": "per_kiriman", "n": 1},
        {"grn_number": "GRN-2", "out_qty": 500, "rolls": [{}], "posted": False}]}])
    assert [x["status"] for x in t[0]["items"]] == ["Sudah jadi stok (kiriman ke-1)", "Ditahan"]


async def test_G6B_T5_U26_tutup_tanpa_roll_tambahan_tidak_membuka_qc_kosong(klien, kepala_admin, db, rantai):
    """Tinjauan ulang G6-B R2 (M3): tutup langkah kain terakhir ber-QC tanpa roll tambahan → `steps[].receipt_qc` TIDAK
    diisi keadaan QC kosong (wajib QC tanpa tugas); QC kiriman tetap di entri kirimannya, tidak ada tugas QC baru."""
    from services import inbound_qc_common as iqc
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        assert await iqc.qc_on_receipt_enabled(KSC), "prasyarat fixture: QC penerimaan aktif"
        await kiriman(db, d, mko, 5_000)
        tugas = await db.wms_tasks.count_documents({"mko_id": mko})
        s = await tutup(db, mko)
    assert s["status"] == "received" and not s.get("receipt_qc")
    assert (s["partial_receipts"][0].get("receipt_qc") or {}).get("task_ids")
    assert await db.wms_tasks.count_documents({"mko_id": mko}) == tugas


async def test_G6B_T5_U27_f1_lanjut_sesudah_gagal_tidak_kehilangan_bahan(klien, kepala_admin, db, rantai, monkeypatch):
    """Tinjauan ulang G6-B R2 (M4): kiriman f = 1 gagal SESUDAH bahan di mitra habis dikonsumsi tetapi sebelum kemajuan
    saga tersimpan; admin melepas kunci lalu GRN yang sama ditutup ulang → bahan TIDAK terbaca 0 (nilai kiriman tetap
    bahan 40.000.000 + jasa 5.000.000), mutasi pemakaian tidak kembar, WIP SPK 0, rekon MK-1 tidak bergeser."""
    from fastapi import HTTPException

    from services import atomic_claim as saga
    from services import makloon_kiriman_service as mks
    d = rantai
    awal = await rekon_wip()
    asli = mks._konsumsi

    async def mati_sesudah_konsumsi(*a, **k):
        await asli(*a, **k)
        raise HTTPException(status_code=500, detail="proses mati sesudah bahan dikonsumsi (uji)")

    gid = f"grn_g6bt5m4_{uuid.uuid4().hex[:8]}"
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        monkeypatch.setattr(mks, "_konsumsi", mati_sesudah_konsumsi)
        with pytest.raises(HTTPException):
            await kiriman(db, d, mko, 5_000, grn_id=gid)
        monkeypatch.setattr(mks, "_konsumsi", asli)
        assert await sisa_mitra(db, mko) == (0.0, 0.0)          # bahan sudah habis sebelum gagal
        await saga.release("makloon_orders", mko, (await db.makloon_orders.find_one({"id": mko}))["saga_lock"]["token"])               # admin melepas kunci (Pengaturan › Kunci Saga)
        await kiriman(db, d, mko, 5_000, grn_id=gid)
    s = await langkah(db, mko)
    k = s["partial_receipts"][0]
    assert (k["fraction"], k["consumed_qty"], k["material_value"], k["value"]) == \
        (1.0, 1_000.0, 40_000_000.0, 45_000_000.0)
    pakai = await db.inventory_movements.find({"source_document": s["issue_ref"], "movement_type": "subcon_consume"},
                                              {"_id": 0, "roll_id": 1}).to_list(50)
    assert pakai and len(pakai) == len({m["roll_id"] for m in pakai})
    assert await wip_spk(db, mko) == 0.0 and await rekon_wip() == awal


async def ekor_float(db, mko):
    """Bahan di mitra dengan panjang berekor float (penulis `$inc` tanpa pembulatan, mis. potong −0,1 lalu −0,2 →
    `999.6999999999999`). → (panjang total, nilai total) sebelum kiriman."""
    rolls = await db.inventory_rolls.find({"bucket_ref.id": f"{mko}:1", "status": "subcon"}, {"_id": 0}).to_list(50)
    for r in rolls:
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$inc": {"length_remaining": -0.1}})
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$inc": {"length_remaining": -0.2}})
    rolls = await db.inventory_rolls.find({"bucket_ref.id": f"{mko}:1", "status": "subcon"}, {"_id": 0}).to_list(50)
    assert rolls and any(round(r["length_remaining"], 4) != r["length_remaining"] for r in rolls), "prasyarat: ekor float"
    return await sisa_mitra(db, mko)


@pytest.mark.parametrize("qty", [2_000, 5_000])
async def test_G6B_T5_U28_bahan_berekor_float_kiriman_lulus(klien, kepala_admin, db, rantai, qty):
    """Tinjauan ulang G6-B R3 (B-1, probe RR4): panjang bahan di mitra berekor float tidak lagi membuat CAS konsumsi
    kalah permanen (409 + kunci saga tertinggal) — f < 1 (2.000 yd) dan f = 1 (5.000 yd). Nilai bahan kiriman + sisa di
    mitra = nilai bahan sebelum kiriman; f = 1 menghabiskan bahan."""
    d = rantai
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        _, nilai_awal = await ekor_float(db, mko)
        await kiriman(db, d, mko, qty)
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0})
    assert "saga_lock" not in o
    k = o["steps"][0]["partial_receipts"]
    assert len(k) == 1 and k[0]["mode"] == "per_kiriman" and k[0]["posted"]
    sisa_q, sisa_n = await sisa_mitra(db, mko)
    assert abs(k[0]["material_value"] + sisa_n - nilai_awal) <= 0.01
    if qty == 5_000:
        assert (sisa_q, sisa_n) == (0.0, 0.0) and k[0]["fraction"] == 1.0


@pytest.mark.parametrize("qty", [2_000, 5_000])
async def test_G6B_T5_U29_bahan_berekor_float_lanjut_sesudah_gagal_idempoten(klien, kepala_admin, db, rantai, qty,
                                                                            monkeypatch):
    """B-1 × M4: bahan berekor float, proses mati SESUDAH konsumsi sebelum kemajuan tersimpan; admin melepas kunci lalu
    GRN yang sama ditutup ulang → kiriman tercatat sekali, bahan tidak dipotong dua kali dan tidak terbaca 0, mutasi
    pemakaian tidak kembar, tanpa kunci tertinggal; rekon MK-1 tidak bergeser oleh kiriman (dibaca sesudah ekor float
    dipasang — pemasangannya sendiri menulis roll tanpa jurnal)."""
    from fastapi import HTTPException

    from services import atomic_claim as saga
    from services import makloon_kiriman_service as mks
    d = rantai
    asli = mks._konsumsi

    async def mati_sesudah_konsumsi(*a, **k):
        await asli(*a, **k)
        raise HTTPException(status_code=500, detail="proses mati sesudah bahan dikonsumsi (uji)")

    gid = f"grn_g6bt5b1_{uuid.uuid4().hex[:8]}"
    async with mode("per_kiriman"):
        mko = await spk(klien, kepala_admin, db, d)
        _, nilai_awal = await ekor_float(db, mko)
        awal = await rekon_wip()
        monkeypatch.setattr(mks, "_konsumsi", mati_sesudah_konsumsi)
        with pytest.raises(HTTPException) as e:
            await kiriman(db, d, mko, qty, grn_id=gid)
        assert e.value.status_code == 500, e.value.detail          # bukan 409 CAS
        monkeypatch.setattr(mks, "_konsumsi", asli)
        sesudah_mati = await sisa_mitra(db, mko)
        await saga.release("makloon_orders", mko, (await db.makloon_orders.find_one({"id": mko}))["saga_lock"]["token"])
        await kiriman(db, d, mko, qty, grn_id=gid)
    s = await langkah(db, mko)
    o = await db.makloon_orders.find_one({"id": mko}, {"_id": 0, "saga_lock": 1})
    assert "saga_lock" not in o and len(s["partial_receipts"]) == 1
    k = s["partial_receipts"][0]
    assert await sisa_mitra(db, mko) == sesudah_mati                 # tidak dipotong dua kali
    assert k["material_value"] > 0 and abs(k["material_value"] + sesudah_mati[1] - nilai_awal) <= 0.01
    pakai = await db.inventory_movements.find({"source_document": s["issue_ref"], "movement_type": "subcon_consume"},
                                              {"_id": 0, "roll_id": 1}).to_list(50)
    assert pakai and len(pakai) == len({m["roll_id"] for m in pakai})
    assert await rekon_wip() == awal
