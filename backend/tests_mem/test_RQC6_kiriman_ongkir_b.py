"""RQC-T6 (lanjutan) — ongkir pelanggan sesudah uang diproses, ubah biaya, ongkir melebihi pengembalian, pembalikan,
migrasi alasan `salah_pesan`, kontrak posting (02 §1) dan izin kiriman.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(3)–(4), §6.1, §6.3, §7, §11 M4(b), §12,
§14 P9–P11. Tiap uji memakai dunia segar `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar nyala; SO lunas PPN 11 %, harga
neto 50.000/yd, HPP 30.000/yd); roll masih di pelanggan → kiriman dari toko (pindah pemegang ke ekspedisi/armada).

Hitung tangan:
  U6  retur B (B1 + B2) Store Credit dulu: 20 × 50.000 × 1,11 = 1.110.000 → saldo +1.110.000. Biaya 200.000 sesudahnya →
      seluruhnya retur B (satu-satunya retur di kiriman) → `perlu_ditagih` 200.000, saldo tetap +1.110.000 (P9).
  U7  R1 (A, KN) + B1 + B2 (B, pelanggan): 300.000 → A 100.000, B 200.000; diubah 360.000 → A 120.000, B 240.000; jurnal
      rev 1 dibalik (Dr kas kecil 300.000 / Cr 6-4500 300.000), satu jurnal aktif rev 2 360.000.
  U8  retur C: B1 dipotong pelanggan, perkiraan 2 yd → DPP 2 × 50.000 = 100.000, PPN 11.000, nota 111.000 (Pengembalian
      Dana). Ongkir 200.000 (satu roll di kiriman) → dipotong 111.000 dari refund (tunai 0), sisa 200.000 − 111.000 =
      89.000 `perlu_ditagih`. Jurnal: Dr 4-1000 100.000 + Dr 2-1200 11.000 / Cr 4-9000 111.000; HPP 2 × 30.000 = 60.000
      Dr 1-1320 (roll dibawa ekspedisi) / Cr 5-1000.
  U11 pembalikan penyelesaian U8 → potongan 111.000 kembali `terbuka` digabung bagian 89.000 → satu entri 200.000
      `terbuka`; diproses ulang Store Credit → dipotong 111.000 lagi (sekali, dari saldo 111.000 → saldo 0).
  U13 biaya 420.000 dipaksa gagal dijurnal → rev 3, B 2/3 × 420.000 = 280.000 `terbuka`; ulang panel → satu jurnal rev 3.
"""
from typing import Any, Dict

import pytest

from pembantu import buka_periode, jurnal_dari, tutup_periode
from pembantu_rqc import (KIRIMAN, KSC, akun_jurnal, baris_panel, balik, buat_kiriman, buat_qc2, dunia_rqc,
                          larik_bertapis, nyalakan_qc2, proses_uang, setujui)

BAG: Dict[str, Any] = {}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # tulisan akhir `_apply` memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module", autouse=True)
async def _sakelar(aplikasi):
    await nyalakan_qc2(KSC)


async def retur(db, rid: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": rid}, {"_id": 0})


async def disetujui(klien, sesi, h, dunia, rolls, alasan: str) -> str:
    [ret] = await buat_qc2(klien, await sesi(dunia["sales"]), dunia, rolls, complaint_code=alasan)
    await setujui(klien, h, ret["id"])
    return ret["id"]


async def berangkat(klien, h, dunia, kode, **kw) -> Dict[str, Any]:
    """Kiriman dari Toko Sari (roll masih di pelanggan) → RCM, diisi `kode`, lalu berangkat."""
    m = await buat_kiriman(klien, h, dunia, kode, asal="toko", **kw)
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=h, json={})
    assert r.status_code == 200 and r.json()["status"] == "dispatched", r.text
    return r.json()


async def biaya(klien, h, mid: str, amount: float, pay: str = ""):
    return await klien.put(f"{KIRIMAN}/{mid}/cost", headers=h,
                           json={"amount": amount, "vat_amount": 0, "pay_account_code": pay})


def jurnal_aktif(jes):
    return [j for j in jes if not j.get("reversed_by_entry_id")]


# ═══ U6 — biaya datang sesudah uang diproses → antre "perlu ditagih" (tidak memotong apa pun) ══════════════════════
async def test_RQC6_U6_ongkir_sesudah_uang_diproses(klien, sesi, kepala_admin, db):
    from services import store_credit_service as sc
    d = await dunia_rqc(db)
    b1, b2 = d["rolls"]["B1"], d["rolls"]["B2"]
    rid = await disetujui(klien, sesi, kepala_admin, d, [{"kode": "B1"}, {"kode": "B2"}], "salah_pesan")
    saldo0 = await sc.balance(d["sari"]["id"], KSC)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit", b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    assert round(await sc.balance(d["sari"]["id"], KSC) - saldo0, 2) == 1_110_000
    m = await berangkat(klien, kepala_admin, d, ["B1", "B2"], mode="own_fleet", carrier="", driver="Pak Udin",
                        vehicle="B 1234 RQC")
    loc = (await retur(db, rid))["roll_locations"][b1["id"]]
    assert (loc["stage"], loc["holder"], loc["doc_ref"]) == ("with_holder", {
        "type": "armada", "name": "Pak Udin", "user_id": "", "manifest_id": m["id"]}, m["number"]), loc
    r = await biaya(klien, kepala_admin, m["id"], 200_000)   # akun bayar bawaan (`retur.ongkir_pembayaran`)
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    [e] = (await retur(db, rid))["ongkir_pelanggan"]
    assert (e["id"], e["amount"], e["status"]) == (f"{m['id']}:{rid}", 200_000, "perlu_ditagih"), e
    assert round(await sc.balance(d["sari"]["id"], KSC) - saldo0, 2) == 1_110_000   # tidak dipotong
    url = f"/api/sales-returns/{rid}/qc2/ongkir/{e['id']}/billed"
    r = await klien.post(url, headers=kepala_admin, json={"reference": "  "})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "ALASAN_WAJIB", r.text
    r = await klien.post(url, headers=kepala_admin, json={"reference": "ND-00012"})
    assert r.status_code == 200, r.text
    [e] = (await retur(db, rid))["ongkir_pelanggan"]
    assert (e["status"], e["billed_ref"], e["amount"]) == ("ditagih", "ND-00012", 200_000), e
    r = await klien.post(url, headers=kepala_admin, json={"reference": "ND-00013"})
    assert r.status_code == 409, r.text   # sudah ditagih: tidak ditandai dua kali
    # tiba di Rancamalang: roll di pemegang armada → diterima (nilai dalam perjalanan mendarat, Task 5)
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin,
                         json={"codes": [b1["roll_no"], b2["roll_no"]], "warehouse_id": d["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "arrived", r.text
    doc = await retur(db, rid)
    assert {doc["roll_locations"][x["id"]]["stage"] for x in (b1, b2)} == {"received"} and not doc.get("manifest_rolls")
    assert {t["status"] async for t in db.return_transit_values.find({"return_id": rid})} == {"landed"}


# ═══ U7 — biaya diubah: jurnal lama dibalik, satu jurnal aktif, satu entri ongkir (bukan dua) ══════════════════════
async def test_RQC6_U7_ubah_biaya_tidak_dobel(klien, sesi, kepala_admin, db):
    from services import return_logistics_service as rl
    d = await dunia_rqc(db)
    ra = await disetujui(klien, sesi, kepala_admin, d, [{"kode": "R1"}], "warna_beda")
    rb = await disetujui(klien, sesi, kepala_admin, d, [{"kode": "B1"}, {"kode": "B2"}], "salah_pesan")
    m = await berangkat(klien, kepala_admin, d, ["R1", "B1", "B2"])
    loc = (await retur(db, rb))["roll_locations"][d["rolls"]["B1"]["id"]]
    assert (loc["stage"], loc["holder"]["type"], loc["holder"]["name"]) == ("with_holder", "ekspedisi", "JNE"), loc
    kk = next(a["code"] for a in await rl.pay_accounts(KSC) if "kecil" in a["name"].lower())
    for _ in range(2):   # biaya sama dikirim ulang → tetap rev 1, satu jurnal
        r = await biaya(klien, kepala_admin, m["id"], 300_000, kk)
        assert r.status_code == 200 and r.json()["cost"]["rev"] == 1, r.text
    assert len(await jurnal_dari("return_manifest", m["id"])) == 1
    [e] = (await retur(db, rb))["ongkir_pelanggan"]
    assert (e["amount"], e["status"]) == (200_000, "terbuka"), e
    r = await biaya(klien, kepala_admin, m["id"], 360_000, kk)
    assert r.status_code == 200, r.text
    doc = r.json()
    assert (doc["cost"]["rev"], doc["cost"]["amount"], doc["gl_status"]) == (2, 360_000, "posted"), doc
    assert sorted((x["return_id"], x["amount"]) for x in doc["allocations"]) == sorted([(ra, 120_000), (rb, 240_000)])
    [je1] = await jurnal_dari("return_manifest", f"{m['id']}:1")
    [rev1] = await jurnal_dari("return_manifest_reversal", f"{m['id']}:1")
    assert je1.get("reversed_by_entry_id") == rev1["id"], je1
    assert akun_jurnal(rev1) == {"6-4500": (0, 300_000), kk: (300_000, 0)}, rev1
    [aktif] = jurnal_aktif(await jurnal_dari("return_manifest", m["id"]))
    assert aktif["source_id"] == f"{m['id']}:2" and akun_jurnal(aktif) == {"6-4500": (360_000, 0), kk: (0, 360_000)}
    [e] = (await retur(db, rb))["ongkir_pelanggan"]
    assert (e["id"], e["amount"], e["status"]) == (f"{m['id']}:{rb}", 240_000, "terbuka"), e
    assert not (await retur(db, ra)).get("ongkir_pelanggan")
    BAG["u7"] = {"m": m["id"], "rb": rb, "kk": kk, "sales": d["sales"], "sari": d["sari"]["id"],
                 "b": (d["rolls"]["B1"]["id"], d["rolls"]["B2"]["id"])}


# ═══ U8 — ongkir melebihi pengembalian: dipotong sampai habis, sisa antre ditagih ═══════════════════════════════════
async def test_RQC6_U8_ongkir_melebihi_pengembalian(klien, sesi, kepala_admin, db):
    from services.return_qc2_ongkir import deduct
    assert deduct(110_000, 0, 0, 200_000) == {"cash": 0, "saldo": 0, "bill": 0, "potong": 110_000, "sisa": 90_000}
    assert deduct(50_000, 30_000, 100_000, 120_000) == {   # urutan: tunai → saldo → potong piutang
        "cash": 0, "saldo": 0, "bill": 60_000, "potong": 120_000, "sisa": 0}
    assert deduct(500_000, 10, 0, 0) == {"cash": 500_000, "saldo": 10, "bill": 0, "potong": 0, "sisa": 0}
    d = await dunia_rqc(db)
    b1 = d["rolls"]["B1"]
    rid = await disetujui(klien, sesi, kepala_admin, d, [{"kode": "B1", "cut": True, "est": 2}], "salah_pesan")
    m = await berangkat(klien, kepala_admin, d, ["B1"])
    r = await biaya(klien, kepala_admin, m["id"], 200_000)
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "refund"})
    assert r.status_code == 200, r.text
    doc = await retur(db, rid)
    sid = doc["settlements"][0]["id"]
    plan = doc["settlements"][0]["plan"]
    assert (plan["gross_amount"], plan["cash_total"], plan["ongkir_potong"], plan["ongkir_sisa"]) == (
        111_000, 0, 111_000, 89_000), plan
    [je] = await jurnal_dari("sales_return", f"{rid}:{sid}")
    assert akun_jurnal(je) == {"4-1000": (100_000, 0), "2-1200": (11_000, 0), "4-9000": (0, 111_000),
                               "1-1320": (60_000, 0), "5-1000": (0, 60_000)}, je
    assert je["total_debit"] == je["total_credit"] == 171_000, je
    assert await db.cash_transactions.count_documents({"ref_type": "sales_return", "ref_id": f"{rid}:{sid}"}) == 0
    base = f"{m['id']}:{rid}"
    assert [(e["id"], e["amount"], e["status"], e["settlement_id"], e.get("split_from", ""))
            for e in doc["ongkir_pelanggan"]] == [(base, 111_000, "dipotong", sid, ""),
                                                  (f"{base}:{sid}", 89_000, "perlu_ditagih", sid, base)], doc
    BAG["u8"] = {"rid": rid, "base": base, "b1": b1["id"]}


# ═══ U11 — pembalikan penyelesaian mengembalikan potongan ongkir ke `terbuka` (sekali) ══════════════════════════════
async def test_RQC6_U11_pembalikan_mengembalikan_ongkir(klien, kepala_admin, db):
    from services import return_qc2_ongkir as ong
    u = BAG["u8"]
    r = await balik(klien, kepala_admin, u["rid"])
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    doc = await retur(db, u["rid"])
    assert [(e["id"], e["amount"], e["status"], e["settlement_id"]) for e in doc["ongkir_pelanggan"]] == [
        (u["base"], 200_000, "terbuka", "")], doc["ongkir_pelanggan"]
    assert ong.open_amount(doc) == 200_000
    r = await proses_uang(klien, kepala_admin, u["rid"], {u["b1"]: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, u["rid"])
    sid = doc["settlements"][0]["id"]
    assert [(e["amount"], e["status"], e["settlement_id"]) for e in doc["ongkir_pelanggan"]] == [
        (111_000, "dipotong", sid), (89_000, "perlu_ditagih", sid)], doc["ongkir_pelanggan"]
    aktif = jurnal_aktif(await jurnal_dari("sales_return", u["rid"]))
    assert [akun_jurnal(j).get("4-9000") for j in aktif] == [(0, 111_000)], aktif   # dipotong sekali (aktif)


# ═══ U12 — migrasi alasan `salah_pesan` sekali jalan di lapisan global (M4 b) ═════════════════════════════════════
async def test_RQC6_U12_migrasi_salah_pesan(db):
    from services import master_registry as mr
    from services import return_qc2_ongkir as ong
    from services.return_qc2_migrasi import MIGRATION_ALASAN, migrate_rqc_salah_pesan
    assert await db.complaint_reasons.count_documents({}) == 0   # master masih benih (benih memuat salah_pesan)
    assert await migrate_rqc_salah_pesan() == {"disisip": False}
    assert await db.complaint_reasons.count_documents({}) == 0 and not await db.migrations.find_one({"id": MIGRATION_ALASAN})
    lama = {"id": "creas_warna_beda", "code": "warna_beda", "name": "Warna tidak sesuai", "entity_id": "all", "seq": 10,
            "active": True, "needs_inspection": True, "claimable": True}
    await db.complaint_reasons.insert_one(dict(lama))
    try:
        assert await migrate_rqc_salah_pesan() == {"disisip": True}
        row = await db.complaint_reasons.find_one({"code": "salah_pesan"}, {"_id": 0})
        assert (row["entity_id"], row["name"], row["ongkir_ditanggung"], row["claimable"], row["needs_inspection"],
                row["active"]) == ("all", "Salah pesan (alasan pelanggan)", "pelanggan", False, False, True), row
        assert await db.complaint_reasons.find_one({"id": "creas_warna_beda"}, {"_id": 0}) == lama   # tidak diubah
        mr.invalidate("complaint-reasons")
        assert await ong.bearer_for("salah_pesan", KSC) == "pelanggan" and await ong.bearer_for("warna_beda", KSC) == "kn"
        assert await migrate_rqc_salah_pesan() == {"disisip": False}   # idempoten
        await db.complaint_reasons.delete_one({"code": "salah_pesan"})   # Admin menghapusnya → tidak disisip lagi
        assert await migrate_rqc_salah_pesan() == {"disisip": False}
        assert await db.complaint_reasons.count_documents({"code": "salah_pesan"}) == 0
    finally:
        await db.complaint_reasons.delete_many({})
        await db.migrations.delete_one({"id": MIGRATION_ALASAN})
        mr.invalidate("complaint-reasons")


# ═══ U13 — kontrak posting (02 §1) biaya kiriman + izin endpoint kiriman ════════════════════════════════════════════
async def test_RQC6_U13_kontrak_posting_dan_izin(klien, akun, sesi, kepala_admin, peran_tanpa_acuan, db,
                                                 paksa_jurnal_gagal):
    from dependencies import DENIED_HEADER
    from services.book_date import tanggal_buku
    u = BAG["u7"]
    mid = u["m"]
    h_isi = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "update"]}, label="RQC6 isi")))
    h_scan = await sesi(await akun(await peran_tanpa_acuan({"wms": ["view", "scan"]}, label="RQC6 gudang")))
    h_lihat = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view"]}, label="RQC6 lihat")))
    r = await biaya(klien, h_isi, mid, 400_000, u["kk"])
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.post_logistics", r.text
    r = await klien.get(KIRIMAN, headers=h_isi, params={"page": 1, "page_size": 5})
    assert r.status_code == 200 and {"items", "total", "page", "page_size", "has_more"} <= set(r.json()), r.text
    r = await klien.get(f"{KIRIMAN}/{mid}", headers=h_scan)
    assert r.status_code == 200 and r.json()["id"] == mid, r.text
    r = await klien.get(KIRIMAN, headers=h_lihat)
    assert r.status_code == 403, r.text
    r = await klien.post(f"/api/sales-returns/{u['rb']}/qc2/ongkir/x/billed", headers=h_isi, json={"reference": "ND-1"})
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.post", r.text
    # peran sales (cakupan pemilik): hanya kiriman buatannya — kiriman Admin tidak terlihat
    h_sales = await sesi(u["sales"])
    r = await klien.get(KIRIMAN, headers=h_sales)
    assert r.status_code == 200 and mid not in {x["id"] for x in r.json()["items"]}, r.text
    r = await klien.get(f"{KIRIMAN}/{mid}", headers=h_sales)
    assert r.status_code == 403, r.text
    # periode tertutup → 409 tanpa tulisan
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        r = await biaya(klien, kepala_admin, mid, 400_000, u["kk"])
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    doc = await db.return_manifests.find_one({"id": mid}, {"_id": 0})
    assert (doc["cost"]["rev"], doc["cost"]["amount"], "saga_lock" in doc) == (2, 360_000, False), doc
    assert len(jurnal_aktif(await jurnal_dari("return_manifest", mid))) == 1
    # jurnal dipaksa gagal → `failed` + baris panel → ulang → satu jurnal
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_manifest") as gagal:
        r = await biaya(klien, kepala_admin, mid, 420_000, u["kk"])
        assert r.status_code == 200, r.text
    assert len(gagal) == 1 and (r.json()["cost"]["rev"], r.json()["gl_status"]) == (3, "failed"), r.json()
    assert jurnal_aktif(await jurnal_dari("return_manifest", mid)) == []   # rev 2 dibalik, rev 3 belum terbit
    [e] = (await retur(db, u["rb"]))["ongkir_pelanggan"]
    assert (e["amount"], e["status"]) == (280_000, "terbuka"), e
    baris = await baris_panel(klien, kepala_admin, "return_manifest", mid)
    assert baris and (baris["amount"], baris["link"]["focus_id"]) == (420_000, mid), baris
    r = await klien.post(f"/api/finance/posting-failures/return_manifest/{mid}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    [je] = jurnal_aktif(await jurnal_dari("return_manifest", mid))
    assert je["source_id"] == f"{mid}:3" and akun_jurnal(je) == {"6-4500": (420_000, 0), u["kk"]: (0, 420_000)}, je
    assert await baris_panel(klien, kepala_admin, "return_manifest", mid) is None


# ═══ U14 — penyelesaian bertahap: sisa ongkir tetap terbuka sampai penyelesaian terakhir; pembalikan menggabungkan ══
async def test_RQC6_U14_potong_bertahap_dan_pembalikan(klien, kepala_admin, db):
    """Biaya 900.000 → B 2/3 = 600.000 `terbuka`. Finance B1 saja (Store Credit 10 × 50.000 × 1,11 = 555.000): dipotong
    555.000 (saldo 0); sisa 45.000 TETAP `terbuka` (B2 belum diputus). Finance B2 (555.000): dipotong 45.000 → saldo
    510.000; Σ dipotong = 600.000 = bagian B. Pembalikan (dua penyelesaian) → satu entri 600.000 `terbuka`."""
    from services import return_qc2_ongkir as ong
    from services import store_credit_service as sc
    u = BAG["u7"]
    b1, b2 = u["b"]
    r = await biaya(klien, kepala_admin, u["m"], 900_000, u["kk"])
    assert r.status_code == 200 and r.json()["cost"]["rev"] == 4, r.text
    base = f"{u['m']}:{u['rb']}"
    [e] = (await retur(db, u["rb"]))["ongkir_pelanggan"]
    assert (e["id"], e["amount"], e["status"]) == (base, 600_000, "terbuka"), e
    saldo0 = await sc.balance(u["sari"], KSC)
    r = await proses_uang(klien, kepala_admin, u["rb"], {b1: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, u["rb"])
    s1 = doc["settlements"][0]["id"]
    [je] = await jurnal_dari("sales_return", f"{u['rb']}:{s1}")
    assert akun_jurnal(je) == {"4-1000": (500_000, 0), "2-1200": (55_000, 0), "4-9000": (0, 555_000),
                               "1-1320": (300_000, 0), "5-1000": (0, 300_000)}, je
    assert [(e["id"], e["amount"], e["status"]) for e in doc["ongkir_pelanggan"]] == [
        (base, 555_000, "dipotong"), (f"{base}:{s1}", 45_000, "terbuka")], doc["ongkir_pelanggan"]
    assert ong.open_amount(doc) == 45_000 and doc["status"] == "approved"
    r = await proses_uang(klien, kepala_admin, u["rb"], {b2: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await retur(db, u["rb"])
    s2 = doc["settlements"][1]["id"]
    [je] = await jurnal_dari("sales_return", f"{u['rb']}:{s2}")
    assert akun_jurnal(je)["2-1450"] == (0, 510_000) and akun_jurnal(je)["4-9000"] == (0, 45_000), je
    assert [(e["amount"], e["status"], e["settlement_id"]) for e in doc["ongkir_pelanggan"]] == [
        (555_000, "dipotong", s1), (45_000, "dipotong", s2)], doc["ongkir_pelanggan"]
    assert round(await sc.balance(u["sari"], KSC) - saldo0, 2) == 510_000 and ong.open_amount(doc) == 0
    r = await balik(klien, kepala_admin, u["rb"])
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    doc = await retur(db, u["rb"])
    assert [(e["id"], e["amount"], e["status"]) for e in doc["ongkir_pelanggan"]] == [(base, 600_000, "terbuka")]
