"""G6-B putaran 5 — PPN di faktur = PPN di buku sesudah harga dikoreksi.

Dulu faktur memotret `sales_orders` apa adanya sedangkan kenaikan harga berdiri sebagai nota debit di luar pesanannya: kirim, naik
10%, terbitkan faktur → PPN di faktur 220.000, di buku 242.000. Ganti Faktur dan bangun ulang draf memberi angka lama yang sama.

Kini yang belum terbit dibangun dari nilai sesudah koreksi. Yang sudah terbit ditandai "Perlu diganti" beserta selisih PPN-nya, dan
Ganti Faktur menghilangkannya. Pemeriksanya `sama`: PPN faktur − dokumen retur + selisih yang ditandai = PPN di buku besar."""
from __future__ import annotations

import importlib

import pytest

from services.book_date import tanggal_buku

_rk = importlib.import_module("tests_mem.test_GB_G6-B_retur_koreksi")
_da = importlib.import_module("tests_mem.test_GB_G6-B_dua_arah")
dunia, _larik, KSC = _rk.dunia, _rk._larik, _rk.KSC
pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
async def _pajak(db, dunia):
    yield
    await _pemicu("pesanan")


async def _pemicu(nilai: str) -> None:
    from tests_mem.pembantu_kirim import atur
    await atur("tax.pemicu_faktur", nilai)


async def buka(klien, db, dunia, *, roll=4, barang=1, kirim=None):
    t = await _rk.Toko(klien, db, dunia, KSC).buka(roll, barang)
    await db.customers.update_one({"id": t.cus}, {"$set": {"npwp": "0012345678901000", "tax_profile": {"tax_address": "Jl. Kain 1, Bandung"}}})
    if kirim != 0:
        await t.kirim(kirim)
    return t


async def terbit(t, status=200) -> dict:
    r = await t.klien.post(f"/api/sales-orders/{t.oid}/tax-invoice", headers={**t.d["adm"], "X-Entity-Id": KSC}, json={})
    assert r.status_code == status, r.text
    return r.json()


async def ganti(t, f, status=200) -> dict:
    r = await t.klien.post(f"/api/tax-invoices/{f['id']}/replace", headers={**t.d["adm"], "X-Entity-Id": KSC}, json={"reason": "harga dikoreksi"})
    assert r.status_code == status, r.text
    return r.json()


async def faktur(t, **q) -> list:
    return await t.db.tax_invoices.find({"order_id": t.oid, "replaced_by_id": None, "status": {"$in": ["draf", "normal", "pengganti"]}, **q},
                                        {"_id": 0}).sort("created_at", 1).to_list(50)


async def ppn_buku(t) -> float:
    out = 0.0
    ids = [n["id"] async for n in t.db.credit_notes.find({"order_id": t.oid})]
    jid = [n.get("journal_entry_id") async for n in t.db.credit_notes.find({"order_id": t.oid}) if n.get("journal_entry_id")]
    async for j in t.db.journal_entries.find({"status": {"$ne": "void"}, "$or": [
            {"ref.order_id": t.oid}, {"source_id": {"$in": [t.oid, *ids]}}, {"id": {"$in": jid}}]}):
        out += sum(float(b.get("credit") or 0) - float(b.get("debit") or 0) for b in j["lines"] if b["account_code"] == "2-1200")
    return round(out, 2)


async def sama(t, *, tanda=0.0, buku=None) -> None:
    """Faktur − dokumen retur + selisih bertanda = buku besar; baris fakturnya menjumlah ke totalnya; pencocokan masa ini jelas."""
    from services import faktur_koreksi as fk, tax_invoice_service as tis
    dok = await faktur(t)
    pajak = sum(f["ppn_amount"] * (-1 if f.get("doc_kind") == "retur" else 1) for f in dok)
    selisih = sum((f.get("perlu_diganti") or {}).get("selisih_ppn", 0.0) for f in dok)
    rinci = {"dokumen": [(f["number"], f.get("doc_kind"), f["status"], f["ppn_amount"], f.get("perlu_diganti")) for f in dok], "log": t.log}
    assert selisih == pytest.approx(tanda, abs=0.05), rinci
    assert pajak + selisih == pytest.approx(await ppn_buku(t) if buku is None else buku, abs=0.05), {**rinci, "buku": await ppn_buku(t)}
    for f in dok:
        assert f["ppn_amount"] == pytest.approx(f["dpp"] * 0.12, abs=0.05), (f["dpp"], f["ppn_amount"])
        assert f["grand_total"] == pytest.approx(f["net_subtotal"] + f["ppn_amount"], abs=0.02)
        if f.get("doc_kind") != "retur":
            assert sum(x["line_total"] for x in f["items"]) == pytest.approx(f["net_subtotal"], abs=0.05), f["items"]
    rec = await tis.output_reconciliation(KSC, tanggal_buku()[:7])
    assert abs(rec["unexplained"]) < 0.01
    salah = [x for x in (await fk.periksa())["salah"] if (await t.so())["number"] in x]
    assert not salah, salah


async def _baris_cocok(t) -> dict:
    """Baris pencocokan milik pesanan ini: harus kosong bila semua dokumennya sudah terbit dan benar."""
    from services import tax_invoice_service as tis
    rec = await tis.output_reconciliation(KSC, tanggal_buku()[:7])
    return {k: [(r["effect"], r["jenis"]) for r in v if r.get("order_id") == t.oid] for k, v in rec["causes"].items()}


# ── Belum terbit ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktor,ppn", [(1.1, 242_000.0), (0.9, 198_000.0)])
async def test_P1_faktur_sesudah_koreksi(klien, db, dunia, faktor, ppn):
    t = await buka(klien, db, dunia)
    await t.koreksi(faktor)
    f = await terbit(t)
    assert f["ppn_amount"] == ppn and f["items"][0]["price"] == pytest.approx(_rk.HARGA * faktor)
    assert len(f["nota_koreksi_ids"]) == 1
    await sama(t)
    assert not any((await _baris_cocok(t)).values())
    from services import tax_invoice_service as tis
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])      # nota kredit yang dimuat faktur tidak mendapat dokumen retur lagi
    assert len(await faktur(t)) == 1
    await sama(t)


async def test_P2_retur_dulu_lalu_naik_lalu_faktur(klien, db, dunia):
    """Roll yang sudah diretur tetap pada harga lamanya: 3 roll × 10% yang naik. Dokumen returnya dibuat sesudah faktur terbit."""
    from services import tax_invoice_service as tis
    t = await buka(klien, db, dunia)
    await t.retur(["refund"])
    await t.koreksi(1.1)
    f = await terbit(t)
    assert f["ppn_amount"] == 236_500.0
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    assert [x["ppn_amount"] for x in await faktur(t, doc_kind="retur")] == [55_000.0]
    await sama(t, buku=181_500.0)


async def test_P3_naik_dan_turun_sekaligus(klien, db, dunia):
    t = await buka(klien, db, dunia, barang=2)
    await _da.ubah_harga(t, {0: 1.2, 1: 0.7})
    f = await terbit(t)
    assert [round(x["price"]) for x in f["items"]] == [round(_rk.HARGA * 1.2), round(_rk.HARGA * 0.7)]
    await sama(t)


async def test_P4_pratinjau_sama_dengan_yang_terbit(klien, db, dunia):
    t = await buka(klien, db, dunia)
    await t.koreksi(1.1)
    r = await klien.get(f"/api/sales-orders/{t.oid}/tax-invoice", headers={**dunia["adm"], "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    p, f = r.json(), await terbit(t)
    assert (p["dpp"], p["ppn_amount"], p["grand_total"]) == (f["dpp"], f["ppn_amount"], f["grand_total"])
    assert len(p["nota_koreksi"]) == 1


# ── Sudah terbit ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_P5_terbit_lalu_naik_ditandai_lalu_diganti(klien, db, dunia):
    t = await buka(klien, db, dunia)
    f = await terbit(t)
    await sama(t)
    await t.koreksi(1.1)
    lama, = await faktur(t)
    nota = await db.credit_notes.find_one({"order_id": t.oid, "source": "amendment"})
    assert lama["perlu_diganti"]["selisih_ppn"] == 22_000.0 and lama["perlu_diganti"]["ppn_seharusnya"] == 242_000.0
    assert lama["perlu_diganti"]["nota"] == [nota["number"]]
    await sama(t, tanda=22_000.0)
    assert await db.notifications.count_documents({"type": "faktur_perlu_diganti", "ref": {"$regex": f["id"]}}) >= 1
    kepala = {**dunia["adm"], "X-Entity-Id": KSC}
    r = (await klien.get("/api/tax-invoices", headers=kepala, params={"status": "perlu_diganti", "page": 1, "page_size": 50})).json()
    assert lama["id"] in [x["id"] for x in r["items"]] and all(x.get("perlu_diganti") for x in r["items"])
    assert r["counts"]["perlu_diganti"] == r["total"] and r["counts"]["normal"] >= r["total"]
    baru = await ganti(t, f)
    assert baru["ppn_amount"] == 242_000.0 and not baru.get("perlu_diganti")
    asli = await db.tax_invoices.find_one({"id": f["id"]})
    assert asli["status"] == "diganti" and not asli.get("perlu_diganti") and asli["ppn_amount"] == 220_000.0
    await sama(t)
    assert not any((await _baris_cocok(t)).values())
    # penggantinya dibatalkan → faktur asli berlaku lagi, dan tandanya kembali
    r = await klien.post(f"/api/tax-invoices/{baru['id']}/cancel", headers=kepala, json={"reason": "salah ganti faktur"})
    assert r.status_code == 200, r.text
    await sama(t, tanda=22_000.0)


async def test_P6_terbit_lalu_turun_memakai_dokumen_retur(klien, db, dunia):
    """Cara lama tetap: potongan atas barang yang sudah dikirim didokumenkan nota kreditnya. Drafnya dibuang → fakturnya yang ditandai."""
    t = await buka(klien, db, dunia)
    f = await terbit(t)
    await t.koreksi(0.9)
    r, = await faktur(t, doc_kind="retur")
    assert r["ppn_amount"] == 22_000.0
    await sama(t)
    assert await db.notifications.count_documents({"type": "faktur_perlu_diganti", "ref": {"$regex": f["id"]}}) == 0
    x = await klien.post(f"/api/tax-invoices/{r['id']}/discard", headers={**dunia["adm"], "X-Entity-Id": KSC}, json={"reason": "ikut faktur pengganti"})
    assert x.status_code == 200, x.text
    await sama(t, tanda=-22_000.0)
    baru = await ganti(t, f)
    assert baru["ppn_amount"] == 198_000.0
    await sama(t)


@pytest.mark.parametrize("faktor", [1.1, 0.9])
async def test_P7_terkirim_sebagian(klien, db, dunia, faktor):
    """2 dari 4 roll terkirim: buku baru mengakui separuhnya, faktur per pesanan memuat seluruhnya."""
    t = await buka(klien, db, dunia, kirim=2)
    f = await terbit(t)
    await t.koreksi(faktor)
    penuh = 220_000.0 * faktor
    await sama(t, tanda=22_000.0 if faktor > 1 else -11_000.0, buku=penuh)     # turun: bagian terkirim lewat dokumen retur
    baru = await ganti(t, f)
    assert baru["ppn_amount"] == pytest.approx(242_000.0 if faktor > 1 else 209_000.0)
    await sama(t, buku=penuh)
    await t.kirim()
    await sama(t)


async def test_P8_dua_kali_koreksi_dan_ganti(klien, db, dunia):
    t = await buka(klien, db, dunia, barang=2)
    f = await terbit(t)
    await t.koreksi(1.1)
    f = await ganti(t, f)
    await t.koreksi(1.2, pid=t.pids[1])
    await sama(t, tanda=44_000.0)
    f = await ganti(t, f)
    await t.koreksi(0.5)                                   # turun sesudah diganti: dokumen retur
    await sama(t)
    await _rk._nyalakan_diskon(True)
    try:
        await t.koreksi(1.0, diskon=10.0)
    finally:
        await _rk._nyalakan_diskon(False)
    await sama(t)
    await ganti(t, f)
    await sama(t)


@pytest.mark.parametrize("faktor", [1.1, 0.8])
async def test_P9_tutup_sisa_sesudah_koreksi_lalu_faktur(klien, db, dunia, faktor):
    """2 dari 4 roll terkirim, harganya dikoreksi, sisanya ditutup: fakturnya 2 roll × harga berlaku."""
    t = await buka(klien, db, dunia, kirim=2)
    await t.koreksi(faktor)
    await _da.tutup_sisa(t)
    f = await terbit(t)
    assert f["ppn_amount"] == pytest.approx(110_000.0 * faktor)
    await sama(t)


# ── Per surat jalan ─────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktor", [1.1, 0.9])
async def test_S1_draf_per_surat_jalan_ikut_koreksi(klien, db, dunia, faktor):
    from services import tax_invoice_service as tis
    await _pemicu("surat_jalan")
    t = await buka(klien, db, dunia, kirim=2)
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    d, = await faktur(t)
    assert d["status"] == "draf" and d["ppn_amount"] == 110_000.0
    await t.koreksi(faktor)
    d, = await faktur(t)
    assert d["ppn_amount"] == pytest.approx(110_000.0 * faktor) and len(d["nota_koreksi_ids"]) == 1
    await t.kirim()
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    assert [x["ppn_amount"] for x in await faktur(t)] == pytest.approx([110_000.0 * faktor] * 2)
    await sama(t)


async def test_S2_faktur_surat_jalan_terbit_lalu_naik(klien, db, dunia):
    from services import tax_invoice_service as tis
    await _pemicu("surat_jalan")
    t = await buka(klien, db, dunia, kirim=2)
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    d, = await faktur(t)
    f = await tis.issue_draft(d["id"], {"name": "Finance"})
    await t.kirim()
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    await t.koreksi(1.1)                                   # satu nota untuk dua surat jalan: satu terbit, satu masih draf
    a, b = await faktur(t)
    assert a["perlu_diganti"]["selisih_ppn"] == 11_000.0 and b["status"] == "draf" and b["ppn_amount"] == 121_000.0
    await sama(t, tanda=11_000.0)
    assert (await ganti(t, f))["ppn_amount"] == 121_000.0
    await sama(t)


async def test_S3_terbit_lalu_turun(klien, db, dunia):
    from services import tax_invoice_service as tis
    await _pemicu("surat_jalan")
    t = await buka(klien, db, dunia)
    await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    d, = await faktur(t)
    await tis.issue_draft(d["id"], {"name": "Finance"})
    await t.koreksi(0.9)
    assert [x["ppn_amount"] for x in await faktur(t, doc_kind="retur")] == [22_000.0]
    await sama(t)


@pytest.mark.parametrize("pemicu", ["pesanan", "surat_jalan"])
async def test_S4_diretur_sebelum_fakturnya_terbit(klien, db, dunia, pemicu):
    """Uang returnya sudah diproses selagi fakturnya belum terbit: dokumen returnya lahir bersama fakturnya, tidak menunggu job harian."""
    from services import tax_invoice_service as tis
    await _pemicu(pemicu)
    t = await buka(klien, db, dunia)
    await t.retur(["refund"])
    await t.koreksi(1.2)
    if pemicu == "pesanan":
        await terbit(t)
    else:
        await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
        for f in await faktur(t, status="draf", doc_kind="faktur"):
            await tis.issue_draft(f["id"], {"name": "Finance"})
    assert len(await faktur(t, doc_kind="retur")) == 1
    await sama(t)


# ── Pemulihan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_J1_job_harian_menyusulkan_tanda_yang_gagal(klien, db, dunia, monkeypatch):
    from services import faktur_koreksi as fk, tax_invoice_service as tis
    t = await buka(klien, db, dunia)
    await terbit(t)

    async def rusak(_oid):
        raise RuntimeError("sambungan putus")
    with monkeypatch.context() as m:
        m.setattr(fk, "segarkan", rusak)
        a = await t.koreksi(1.1)
    assert a["status"] in ("applied", "auto_applied")      # tanda yang gagal tidak menggagalkan koreksinya
    nomor = (await t.so())["number"]
    assert any(nomor in x for x in (await fk.periksa())["salah"])
    await tis.job_tax_draft_backfill()
    await sama(t, tanda=22_000.0)


# ── Pengaturan pajak PT dan nyala ulang server ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("asal", ["pemicu", "tarif_lama", "tarif_pusat_pengaturan"])
async def test_K1_nyala_ulang_tidak_mengubah_tarif_pt(db, asal):
    """Dulu: PT mengatur satu setelan pajak apa pun (mis. kapan faktur dibuat), servernya dinyalakan ulang, lalu PPN PT itu berubah dari
    11% menjadi 12% penuh tanpa ada yang mengubahnya. Yang dituju perpindahan tarif hanya PT yang menyimpan tarif sendiri dengan cara lama."""
    from core_utils import now_iso
    from services.config_service import compute_tax, migrate_tax_regime
    pt = f"ent_uji_{asal}"
    pajak = {"pemicu": {"pemicu_faktur": "surat_jalan"}}.get(asal, {"ppn_rate": 12.0})
    await db.system_settings.insert_one({"id": f"set_{asal}", "scope": pt, "tax": pajak, "created_at": now_iso()})
    if asal == "tarif_pusat_pengaturan":
        await db.config_values.insert_one({"id": f"cfgv_{asal}", "key": "tax.ppn_rate", "scope_type": "entity", "scope_id": pt, "value": 12.0,
                                           "effective_from": now_iso(), "applied_at": now_iso(), "created_at": now_iso()})
    try:
        await migrate_tax_regime()
        kini = (await db.system_settings.find_one({"scope": pt}))["tax"]
        assert kini == ({**pajak, "dpp_nilai_lain": False} if asal == "tarif_lama" else pajak)
        if asal == "pemicu":
            pajak_pt = await compute_tax(1_000_000, pt)
            assert (pajak_pt["dpp_nilai_lain"], pajak_pt["effective_rate"]) == (True, 11.0), pajak_pt
    finally:
        await db.system_settings.delete_many({"scope": pt})
        await db.config_values.delete_many({"scope_id": pt})
