"""PLG-T12 — GABUNG PELANGGAN MENYELURUH (`customer_merge_service` + peta `customer_merge_refs`).

Dulu gabung hanya memindah `customer_id` tingkat atas: titipan tertinggal di sumber `merged`, baris jurnal `party_id` dan
rujukan bersarang/bernama lain tertinggal, saldo & profil kredit bisa bentrok indeks unik, dan `merge_lock` tidak
dilepas saat gagal (audit `docs/audit/skema-pelanggan-2026-12-11/` A §2 baris "Gabung", B §1.1–1.2).

Lingkungan B (database tiruan: indeks unik parsial tidak ditegakkan — keunikan per (pelanggan, PT) diperiksa dengan
menghitung baris). Fixture utama: sumber S dan target T di `ent_ksc` (FIXTURE `pembantu_plg.pelanggan`), alur uang lewat
API (kwitansi) + `gl_service.post_order_revenue_and_cogs`, rujukan lain FIXTURE sisip langsung.

Hitung tangan S (PT KSC):
  pesanan 1.000.000 dikirim → Dr 1-1200 1.000.000 (pihak S)
  kwitansi 400.000 untuk pesanan → Cr 1-1200 400.000 (pihak S)                 piutang S = 600.000
  kwitansi 75.000 jadi titipan → Cr 2-1400 75.000 (pihak S); buku titipan KSC S = 75.000
Sesudah gabung: piutang T 600.000, titipan T 75.000; jurnal tetap berpihak S dan dibaca sebagai T (alias).

    python -m pytest backend/tests_mem/test_PLG12_gabung.py -n 0 -q
"""
from __future__ import annotations

import datetime as _dt
import itertools
import uuid

import pytest
from fastapi import HTTPException

from pembantu_plg import pelanggan, pesanan, riwayat

KSC, KANDA = "ent_ksc", "ent_kanda"
PESAN_TITIPAN = "Rapikan titipan sumber dulu (kwitansi menunggu / titipan lama)."
PESAN_BERHENTI = ("Gabung berhenti di tengah; sebagian data {sumber} sudah pindah ke {tujuan}. Ulangi gabung ke {tujuan} "
                  "untuk menuntaskannya.")
PESAN_TERTUNDA = "Gabung {sumber} ke {tujuan} belum tuntas. Ulangi gabung ke {tujuan} dulu."
SIMPAN: dict = {}
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_plg12_{uuid.uuid4().hex[:8]}"


def _hari(n: int) -> str:
    return (_dt.datetime.now(_dt.timezone(_dt.timedelta(hours=7))) + _dt.timedelta(days=n)).date().isoformat()


async def _pt(db, eid: str) -> str:
    e = await db.business_entities.find_one({"id": eid}, {"_id": 0}) or {}
    return e.get("short_name") or e.get("name") or e.get("legal_name") or eid


async def _kw(klien, h, cid, amount, **lain):
    body = {"customer_id": cid, "amount": amount, "method": "transfer", "entity_id": KSC,
            "reference_no": f"TRF-PLG12-{next(_n)}", "notes": "uji PLG-T12", **lain}
    r = await klien.post("/api/ar-receipts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _rujukan_lain(db, S: str, lain: str) -> dict:
    """FIXTURE satu dokumen per jalur `CUSTOMER_REFS` (selain pembayaran pesanan) yang menunjuk S."""
    ids = {k: _id(k) for k in ("p1", "p2", "p3", "warna", "desain", "galeri", "md1", "md2", "po", "mk", "mks",
                               "roll", "kirim", "mutasi", "ai", "cfg")}
    await db.products.insert_many([
        {"id": ids["p1"], "sku": "PLG12-EKS", "name": "Kain Eksklusif S", "exclusive_customer_id": S,
         "exclusive_customer_name": "Toko Sumber PLG12", "exclusive_source": "special_order"},
        {"id": ids["p2"], "sku": "PLG12-LAMA", "name": "Kain Pembeli Lama", "exclusive_customer_id": lain,
         "exclusive_allow_customer_ids": [S]},
        {"id": ids["p3"], "sku": "PLG12-DUA", "name": "Kain Dua Pembeli", "exclusive_customer_id": lain,
         "exclusive_allow_customer_ids": [S, SIMPAN.get("T", "")]}])
    await db.color_library.insert_one({"id": ids["warna"], "code": "PLG12", "name": "Biru S", "exclusive_customer_id": S,
                                       "use_requests": [{"id": "u1", "target_customer_id": S},
                                                        {"id": "u2", "target_customer_id": lain}]})
    await db.design_requests.insert_one({"id": ids["desain"], "exclusive_customer_id": S})
    await db.design_gallery.insert_one({"id": ids["galeri"], "owner_customer_id": S,
                                        "ownership_allow_customer_ids": [S],
                                        "ownership_history": [{"customer_id": S, "at": "2026-11-01"}]})
    await db.md_samples.insert_one({"id": ids["md1"], "exclusive_customer_id": S})
    await db.md_specs.insert_one({"id": ids["md2"], "exclusive_customer_id": S})
    await db.purchase_orders.insert_one({"id": ids["po"], "exclusive_customer_id": S, "entity_id": KSC})
    await db.makloon_orders.insert_one({"id": ids["mk"], "purpose": {"kind": "pelanggan", "customer_id": S}})
    await db.makloon_shipments.insert_one({"id": ids["mks"], "purpose": {"kind": "pelanggan", "customer_id": S}})
    await db.inventory_rolls.insert_one({"id": ids["roll"], "earmarked_for": {"type": "customer", "id": S},
                                         "returned_from_customer_ids": [S]})
    await db.logistics_deliveries.insert_one({"id": ids["kirim"], "orders": [{"order_id": "a", "customer_id": S},
                                                                             {"order_id": "b", "customer_id": S}]})
    await db.bank_statement_lines.insert_one({"id": ids["mutasi"], "holding_allocated": [{"customer_id": S}],
                                              "pay_code_hits": [{"customer_id": S}]})
    await db.ai_action_proposals.insert_one({"id": ids["ai"], "payload": {"reminders": [{"customer_id": S}]}})
    await db.config_values.insert_one({"id": ids["cfg"], "key": "sales.uji_plg12", "scope_type": "customer",
                                       "scope_id": S, "value": 3, "effective_from": "2026-11-01T00:00:00+00:00"})
    return ids


@pytest.fixture(scope="module")
async def siap(klien, db, sesi):
    from services import customer_balance_service as cbs
    from services import gl_service as gl
    from services.customer_ownership import buka_riwayat
    h = await sesi("admin@kainnusantara.id", entitas=KSC)
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"], "name": "BCA PLG12",
        "account_number": "554-120-0001", "holder_name": "PT Uji", "entity_id": KSC})
    assert r.status_code == 200, r.text
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    aktor = {"id": "usr_uji_plg12", "name": "Uji PLG12"}
    T = await pelanggan(db, nama="Toko Target PLG12", sales_id=sales["id"], created_at="2026-10-01",
                        contacts=[{"name": "Bu Rina", "phone": "6281200000000", "is_primary": True}])
    SIMPAN["T"] = T["id"]
    S = await pelanggan(db, nama="Toko Sumber PLG12", sales_id=sales["id"], created_at="2026-09-01",
                        addresses=[{"id": "addr_plg12_s1", "label": "Gudang", "recipient_name": "Pak Budi",
                                    "address": "Jl. Sumber No. 9", "city": "Bandung", "is_primary": True},
                                   {"id": "addr_plg12_s2", "label": "Toko", "recipient_name": "Bu Rina",
                                    "address": "  JL. UJI NO. 1 ", "city": "Bandung", "is_primary": False}],
                        contacts=[{"name": "Bu Rina", "phone": "0812-0000-0000", "is_primary": True},
                                  {"name": "Pak Budi", "phone": "081311112222", "is_primary": False}])
    for c in (S, T):
        await buka_riwayat(c, kind="buat", actor=aktor)
    so = await pesanan(db, S, total=1_000_000, payment_term_code="DP30", shipping_address_id="addr_plg12_s2")
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"status": "shipped"}})          # FIXTURE kirim
    await gl.post_order_revenue_and_cogs(so["id"])
    await _kw(klien, h, S["id"], 400_000, allocations=[{"order_id": so["id"], "amount": 400_000}])
    await _kw(klien, h, S["id"], 75_000, jadikan_titipan=True)
    o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0, "payments": 1})
    assert o["payments"], o
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"payments.0.customer_id": S["id"]}})   # data lama
    await db.customer_balances.insert_one({"id": _id("cbl"), "customer_id": S["id"], "entity_id": KANDA,
                                           "ar_delivered": 0.0, "deposit_balance": 0.0})              # FIXTURE
    await db.customer_credit_profiles.insert_one({"id": _id("ccp"), "customer_id": S["id"], "entity_id": KANDA,
                                                  "version": 1, "credit_status": "normal",
                                                  "credit_limit": 5_000_000.0})                       # FIXTURE
    await cbs.refresh(T["id"], KSC)
    jurnal = [je["id"] async for je in db.journal_entries.find(
        {"entity_id": KSC, "lines": {"$elemMatch": {"party_type": "pelanggan", "party_id": S["id"]}}},
        {"_id": 0, "id": 1})]
    assert len(jurnal) >= 3, jurnal   # pendapatan + kas kwitansi + titipan berpihak S
    ids = await _rujukan_lain(db, S["id"], "cus_plg12_lain")
    return {"h": h, "S": S["id"], "T": T["id"], "so": so["id"], "jurnal": jurnal, "ids": ids, "sales": sales,
            "addr_t": T["addresses"][0]["id"]}


async def _pratinjau(klien, h, tgt, src):
    return await klien.get(f"/api/customers/{tgt}/merge-preview", headers=h, params={"source_id": src})


async def _gabung(klien, h, tgt, src, reason="toko yang sama, didaftar dua kali"):
    return await klien.post(f"/api/customers/{tgt}/merge", headers=h,
                            json={"data": {"source_id": src, "reason": reason}})


# ═══ U1 — pratinjau lengkap ════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG12_U1_pratinjau_lengkap(klien, db, siap):
    from services import special_order_phase2 as p2
    from services.customer_merge_refs import CUSTOMER_REFS
    p1 = await db.products.find_one({"id": siap["ids"]["p1"]}, {"_id": 0})
    with pytest.raises(HTTPException):   # sebelum gabung: produk eksklusif S menolak T
        p2.assert_customer_allowed(p1, siap["T"])
    r = await _pratinjau(klien, siap["h"], siap["T"], siap["S"])
    assert r.status_code == 200, r.text
    j = r.json()
    ref = j["references"]
    # Hitungan tangan per jalur CUSTOMER_REFS (dokumen yang memuat S): satu dokumen per jalur, kecuali
    # products.exclusive_allow_customer_ids = 2 (p2, p3); logistics_deliveries = 1 dokumen (dua elemen).
    harap = {f"{c}.{p}": 1 for c, p, _ in CUSTOMER_REFS}
    harap["products.exclusive_allow_customer_ids"] = 2
    assert {k: ref.get(k) for k in harap} == harap, ref
    # Sapuan tingkat atas: 1 pesanan, 2 kwitansi, profil kredit Kanda (T tidak punya) dipindah.
    assert (ref.get("sales_orders"), ref.get("ar_receipts"), ref.get("customer_credit_profiles")) == (1, 2, 1), ref
    assert "customer_balances" not in ref and "customer_owner_history" not in ref, ref
    assert j["total"] == sum(ref.values())
    assert j["titipan"] == {KSC: 75_000}, j
    assert j["saldo_dihapus"] == 2, j   # baris saldo S: KSC (dari alur) + Kanda (FIXTURE)
    assert (j["bentrok"], j["hambatan"], j["price_conflicts"], j["can_merge"]) == ([], [], [], True), j
    assert "journal_entries.lines.party_id" in j["tidak_ditulis_ulang"]
    SIMPAN["pratinjau"] = j


# ═══ U2 — semua rujukan tuntas, alamat/kontak/riwayat/saldo rapi ══════════════════════════════════════════════════
async def test_PLG12_U2_rujukan_tuntas(klien, db, siap):
    from services.customer_merge_refs import CUSTOMER_REFS, SARINGAN, SKIP_SAPUAN
    from services.customer_ownership import pemilik_pada
    S, T = siap["S"], siap["T"]
    t0 = await db.customers.find_one({"id": T}, {"_id": 0})
    r = await _gabung(klien, siap["h"], T, S)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["moved"] == SIMPAN["pratinjau"]["references"], j          # angka pratinjau = yang dipindah
    assert j["total_moved"] == SIMPAN["pratinjau"]["total"]
    for c, p, _ in CUSTOMER_REFS:
        assert await db[c].count_documents({p: S, **SARINGAN.get((c, p), {})}) == 0, (c, p)
    for c in await db.list_collection_names():
        if c in SKIP_SAPUAN or c.startswith("system."):
            continue
        assert await db[c].count_documents({"customer_id": S}) == 0, c
    assert await db.customer_credit_profiles.count_documents({"customer_id": S}) == 0
    so = await db.sales_orders.find_one({"id": siap["so"]}, {"_id": 0})
    assert (so["customer_id"], so["merged_from_customer_id"], so["payments"][0]["customer_id"]) == (T, S, T)
    # alamat: s1 masuk bukan utama; s2 (teks sama dengan alamat T) tidak digandakan → rujukan pesanan pindah ke alamat T
    t = await db.customers.find_one({"id": T}, {"_id": 0})
    assert [(a["id"], a["is_primary"]) for a in t["addresses"]] == [(siap["addr_t"], True), ("addr_plg12_s1", False)]
    assert int(t.get("addresses_rev") or 0) == int(t0.get("addresses_rev") or 0) + 1
    assert so["shipping_address_id"] == siap["addr_t"]
    # kontak: Bu Rina (0812-0000-0000 = 6281200000000) tidak ganda; Pak Budi masuk bukan utama
    assert [(k["name"], bool(k.get("is_primary"))) for k in t["contacts"]] == [("Bu Rina", True), ("Pak Budi", False)]
    assert [m["id"] for m in t["merged_customers"]] == [S]
    # produk/warna/larik id: target tidak ganda
    p3 = await db.products.find_one({"id": siap["ids"]["p3"]}, {"_id": 0})
    assert p3["exclusive_allow_customer_ids"] == [T]
    kirim = await db.logistics_deliveries.find_one({"id": siap["ids"]["kirim"]}, {"_id": 0})
    assert [o["customer_id"] for o in kirim["orders"]] == [T, T]
    warna = await db.color_library.find_one({"id": siap["ids"]["warna"]}, {"_id": 0})
    assert [u["target_customer_id"] for u in warna["use_requests"]] == [T, "cus_plg12_lain"]
    galeri = await db.design_gallery.find_one({"id": siap["ids"]["galeri"]}, {"_id": 0})
    assert galeri["ownership_history"][0]["customer_id"] == S   # sejarah tidak ditulis ulang
    # saldo: baris S dihapus, T satu baris per PT (KSC + Kanda)
    assert await db.customer_balances.count_documents({"customer_id": S}) == 0
    rows = [b async for b in db.customer_balances.find({"customer_id": T}, {"_id": 0})]
    assert sorted(b["entity_id"] for b in rows) == [KANDA, KSC], rows
    ksc = next(b for b in rows if b["entity_id"] == KSC)
    assert (ksc["ar_delivered"], ksc["deposit_balance"]) == (600_000, 75_000), ksc
    # riwayat pemilik: baris S ditutup (tanpa baris baru), T tidak berubah
    rs = await riwayat(db, S)
    assert [(b["kind"], b["terbuka"], bool(b["valid_to"])) for b in rs] == [("buat", False, True)], rs
    assert (await pemilik_pada(S, "2026-11-15"))["sales_id"] == siap["sales"]["id"]
    assert [(b["kind"], b["terbuka"]) for b in await riwayat(db, T)] == [("buat", True)]
    s = await db.customers.find_one({"id": S}, {"_id": 0})
    assert (s["status"], s["merged_into"], "merge_lock" in s) == ("merged", T, False), s


# ═══ U3 — titipan pindah lewat buku titipan per PT ═════════════════════════════════════════════════════════════════
async def test_PLG12_U3_titipan_pindah(db, siap):
    from services import customer_deposit_service as cds
    # Hitungan tangan: T 0 + 75.000 = 75.000; S 75.000 − 75.000 = 0 (buku KSC dan jumlah `deposit_balance`).
    assert await cds.saldo(siap["T"], KSC) == 75_000
    assert await cds.saldo(siap["S"], KSC) == 0
    s = await cds.baca(siap["S"])
    assert (s["deposit_balance"], cds.buku_pt(s).get(KSC)) == (0, 0)
    t = await db.customers.find_one({"id": siap["T"]}, {"_id": 0})
    jejak = [x for x in t.get("titipan_pemetaan") or [] if x.get("sebab") == "gabung pelanggan"]
    assert [(x["dari"], x["pt"], x["amount"]) for x in jejak] == [(siap["S"], KSC, 75_000)], t


# ═══ U4 — produk eksklusif ikut target ═════════════════════════════════════════════════════════════════════════════
async def test_PLG12_U4_produk_eksklusif(db, siap):
    from services import special_order_phase2 as p2
    p1 = await db.products.find_one({"id": siap["ids"]["p1"]}, {"_id": 0})
    assert p2.assert_customer_allowed(p1, siap["T"], where="Pesanan Penjualan") == ""
    p2_doc = await db.products.find_one({"id": siap["ids"]["p2"]}, {"_id": 0})
    assert p2.assert_customer_allowed(p2_doc, siap["T"]) == "grandfathered"   # pembeli lama → T
    warna = await db.color_library.find_one({"id": siap["ids"]["warna"]}, {"_id": 0})
    assert warna["exclusive_customer_id"] == siap["T"]


# ═══ U5 — rekening koran & buku pembantu membaca jurnal lama S sebagai T ══════════════════════════════════════════
async def test_PLG12_U5_rekening_koran_dan_buku_pembantu(klien, db, siap):
    from services import customer_statement_service as css
    from services import party_statement_service as pss
    from services import subledger_check_service as slc
    S, T = siap["S"], siap["T"]
    st = await css.statement(T, KSC, _hari(-1), _hari(0))
    # rekening koran piutang: pendapatan 1.000.000 − kwitansi 400.000 (dua jurnal lama berpihak S)
    assert [(x["debit"], x["credit"]) for x in st["rows"]] == [(1_000_000, 0), (0, 400_000)], st["rows"]
    assert {x["je_id"] for x in st["rows"]} <= set(siap["jurnal"]) and st["closing_balance"] == 600_000
    gab = await pss.gabungan_pelanggan(T, KSC, _hari(-1), _hari(0))
    assert set(siap["jurnal"]) <= {x["je_id"] for x in gab["rows"]}, gab
    assert gab["closing"] == {"piutang": 600_000, "titipan": 75_000, "bersih": 525_000}, gab["closing"]
    assert (await css.statement(S, KSC, _hari(-1), _hari(0)))["rows"] == []
    hasil = await slc.periksa(KSC, simpan=False)
    for b in hasil["buku"]:
        assert not [x for x in b["per_pihak"] if x["party_id"] in (S, T)], (b["buku"], b["per_pihak"])
    piutang = next(b for b in hasil["buku"] if b["buku"] == "piutang")
    titipan = next(b for b in hasil["buku"] if b["buku"] == "titipan")
    assert (piutang["status"], titipan["status"]) == ("hijau", "hijau"), (piutang, titipan)
    # posisi bersih: id sumber dibaca sebagai target (alias)
    pos = await pss.posisi_pelanggan(S, [KSC], boleh_titipan=True)
    assert (pos["by_entity"][0]["piutang"], pos["by_entity"][0]["titipan"]) == (600_000, 75_000), pos
    r = await klien.get(f"/api/customers/{S}/net-position", headers=siap["h"], params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    assert r.json()["by_entity"][0]["bersih"] == 525_000


# ═══ U6 — gagal di tengah: kunci dilepas, ulangi sampai tuntas ═════════════════════════════════════════════════════
async def test_PLG12_U6_gagal_di_tengah(klien, db, siap, monkeypatch):
    from services import customer_deposit_service as cds
    from services import customer_merge_refs as cmr
    h = siap["h"]
    T2 = await pelanggan(db, nama="Toko Target Dua PLG12")
    S2 = await pelanggan(db, nama="Toko Sumber Dua PLG12")
    for _ in range(2):
        await pesanan(db, S2)
    await _kw(klien, h, S2["id"], 50_000, jadikan_titipan=True)
    await db.products.insert_one({"id": _id("p"), "sku": "PLG12-S2", "exclusive_customer_id": S2["id"]})
    urutan = await cmr._koleksi()
    gagal_pada = urutan.index("sales_orders") + 1   # sapuan pesanan sudah jalan, koleksi berikutnya gagal
    asli, panggil = cmr._sapu, {"n": 0}

    async def _sapu_gagal(coll, src, tgt, saring=None):
        panggil["n"] += 1
        if panggil["n"] == gagal_pada + 1:
            raise RuntimeError("uji: sapuan dipaksa gagal")
        return await asli(coll, src, tgt, saring)

    monkeypatch.setattr(cmr, "_sapu", _sapu_gagal)
    r = await _gabung(klien, h, T2["id"], S2["id"])
    nama_s2, nama_t2 = f"{S2['name']} ({S2['code']})", f"{T2['name']} ({T2['code']})"
    assert (r.status_code, r.json()["detail"]) == (500, PESAN_BERHENTI.format(sumber=nama_s2, tujuan=nama_t2)), r.text
    monkeypatch.setattr(cmr, "_sapu", asli)
    s2 = await db.customers.find_one({"id": S2["id"]}, {"_id": 0})
    assert ("merge_lock" in s2, s2["status"], s2.get("merged_into")) == (False, "active", None), s2
    assert s2["merge_target_tertunda"] == T2["id"]   # tujuan yang tertunda tercatat di sumber
    # R-T12 fix 1 (I3) — ulang ke tujuan LAIN ditolak (toko tidak terbelah dua), pratinjau menyebut hambatannya
    T3 = await pelanggan(db, nama="Toko Target Tiga Lain PLG12")
    pesan = PESAN_TERTUNDA.format(sumber=nama_s2, tujuan=nama_t2)
    r = await _gabung(klien, h, T3["id"], S2["id"])
    assert (r.status_code, r.json()["detail"]) == (409, pesan), r.text
    p3 = (await _pratinjau(klien, h, T3["id"], S2["id"])).json()
    assert (p3["can_merge"], p3["hambatan"]) == (False, [pesan]), p3
    assert await db.sales_orders.count_documents({"customer_id": T2["id"]}) == 2   # separuh sudah pindah
    assert await db.products.count_documents({"exclusive_customer_id": S2["id"]}) == 1   # sisanya belum
    p = await _pratinjau(klien, h, T2["id"], S2["id"])
    assert p.status_code == 200, p.text
    pj = p.json()
    assert pj["references"].get("products.exclusive_customer_id") == 1 and "sales_orders" not in pj["references"]
    r = await _gabung(klien, h, T2["id"], S2["id"])
    assert r.status_code == 200, r.text
    assert r.json()["moved"] == pj["references"] and r.json()["total_moved"] == pj["total"]
    assert await db.products.count_documents({"exclusive_customer_id": S2["id"]}) == 0
    assert (await cds.saldo(T2["id"], KSC), await cds.saldo(S2["id"], KSC)) == (50_000, 0)
    s2 = await db.customers.find_one({"id": S2["id"]}, {"_id": 0})
    assert (s2["status"], s2["merged_into"], "merge_lock" in s2) == ("merged", T2["id"], False)
    assert "merge_target_tertunda" not in s2


# ═══ U7 — pengajuan kredit terbuka di PT yang sama pada keduanya ═══════════════════════════════════════════════════
async def test_PLG12_U7_pengajuan_kredit_terbuka(klien, db, siap):
    h = siap["h"]
    T3 = await pelanggan(db, nama="Toko Target Tiga PLG12")
    S3 = await pelanggan(db, nama="Toko Sumber Tiga PLG12")
    for c in (S3, T3):
        await db.credit_profile_requests.insert_one({"id": _id("pkr"), "customer_id": c["id"], "entity_id": KSC,
                                                     "status": "diajukan"})                         # FIXTURE
    pesan = f"Selesaikan pengajuan kredit terbuka di {await _pt(db, KSC)} dulu."
    p = await _pratinjau(klien, h, T3["id"], S3["id"])
    assert p.status_code == 200, p.text
    assert (p.json()["can_merge"], p.json()["hambatan"]) == (False, [pesan]), p.json()
    r = await _gabung(klien, h, T3["id"], S3["id"])
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == pesan
    s3 = await db.customers.find_one({"id": S3["id"]}, {"_id": 0})
    assert (s3["status"], "merge_lock" in s3) == ("active", False)
    assert await db.credit_profile_requests.count_documents({"customer_id": S3["id"]}) == 1


# ═══ U8 — bentrok satu-per-pelanggan: milik target dipakai, milik sumber tetap di sumber ═══════════════════════════
async def test_PLG12_U8_bentrok_target_dipakai(klien, db, siap):
    h = siap["h"]
    T4 = await pelanggan(db, nama="Toko Target Empat PLG12")
    S4 = await pelanggan(db, nama="Toko Sumber Empat PLG12")
    for c, plafon in ((S4, 1_000_000.0), (T4, 2_000_000.0)):
        await db.customer_credit_profiles.insert_one({"id": _id("ccp"), "customer_id": c["id"], "entity_id": KSC,
                                                      "version": 1, "credit_limit": plafon})
        await db.customer_grade_rules.insert_one({"id": _id("cgr"), "customer_id": c["id"], "min_grade": "A"})
        await db.config_values.insert_one({"id": _id("cfg"), "key": "sales.uji_plg12_b", "scope_type": "customer",
                                           "scope_id": c["id"], "value": plafon})
    so4 = await pesanan(db, S4)
    p = (await _pratinjau(klien, h, T4["id"], S4["id"])).json()
    assert sorted(b["koleksi"] for b in p["bentrok"]) == ["config_values", "customer_credit_profiles",
                                                          "customer_grade_rules"], p
    assert {"customer_credit_profiles", "customer_grade_rules", "config_values.scope_id"} & set(p["references"]) == set()
    assert p["can_merge"] is True
    r = await _gabung(klien, h, T4["id"], S4["id"])
    assert r.status_code == 200, r.text
    # Hitungan tangan: T4 tetap 1 profil KSC (plafon 2.000.000), 1 aturan rank, 1 nilai aturan khusus; milik S4 tetap.
    prof = [x async for x in db.customer_credit_profiles.find({"customer_id": T4["id"]}, {"_id": 0})]
    assert [(x["entity_id"], x["credit_limit"]) for x in prof] == [(KSC, 2_000_000.0)]
    assert await db.customer_credit_profiles.count_documents({"customer_id": S4["id"]}) == 1
    assert await db.customer_grade_rules.count_documents({"customer_id": T4["id"]}) == 1
    cfg = [x["value"] async for x in db.config_values.find({"scope_type": "customer", "scope_id": T4["id"]})]
    assert cfg == [2_000_000.0]
    SIMPAN["S4"], SIMPAN["T4"], SIMPAN["so4"] = S4["id"], T4["id"], so4["id"]


# ═══ U9 — titipan lama / menunggu kepastian → tolak sebelum apa pun dipindah ═══════════════════════════════════════
async def test_PLG12_U9_titipan_belum_rapi_ditolak(klien, db, siap):
    h = siap["h"]
    T5 = await pelanggan(db, nama="Toko Target Lima PLG12")
    S5 = await pelanggan(db, nama="Toko Sumber Lima PLG12", deposit_balance=10_000.0)   # titipan lama (sisa_lama)
    await pesanan(db, S5)
    rc = _id("rcp")
    await db.ar_receipts.insert_one({"id": rc, "number": "KW-PLG12-G", "customer_id": "cus_plg12_lain",
                                     "entity_id": KSC, "status": "posted", "method": "giro", "amount": 5_000.0})
    S6 = await pelanggan(db, nama="Toko Sumber Enam PLG12", deposit_balance=5_000.0,
                         titipan_per_pt={KSC: 5_000.0}, titipan_rev=1,
                         titipan_menunggu={KSC: {rc: {"nominal": 5_000.0, "sebab": "giro belum cair",
                                                      "nomor": "KW-PLG12-G", "sumber": "kwitansi"}}})
    for S in (S5, S6):
        p = (await _pratinjau(klien, h, T5["id"], S["id"])).json()
        assert (p["can_merge"], p["hambatan"]) == (False, [PESAN_TITIPAN]), p
        r = await _gabung(klien, h, T5["id"], S["id"])
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == PESAN_TITIPAN
        s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
        assert (s["status"], "merge_lock" in s) == ("active", False)
    assert await db.sales_orders.count_documents({"customer_id": S5["id"]}) == 1   # tidak ada yang dipindah


# ═══ U10 — gabung berantai: alias mengikuti rantai, asal dokumen tidak ditimpa ═════════════════════════════════════
async def test_PLG12_U10_gabung_berantai(klien, db, siap):
    from services.customer_merge_refs import alias_pelanggan
    h = siap["h"]
    S4, T4 = SIMPAN["S4"], SIMPAN["T4"]
    so = await pesanan(db, await db.customers.find_one({"id": T4}, {"_id": 0}))
    X = await pelanggan(db, nama="Toko Akhir PLG12")
    lama = await pesanan(db, X)   # dokumen X tidak tersentuh
    r = await _gabung(klien, h, X["id"], T4)
    assert r.status_code == 200, r.text
    assert await alias_pelanggan([S4, T4, X["id"], "cus_tidak_ada"]) == {S4: X["id"], T4: X["id"]}
    d = await db.sales_orders.find_one({"id": SIMPAN["so4"]}, {"_id": 0})
    assert (d["customer_id"], d["merged_from_customer_id"]) == (X["id"], S4)   # asal A tidak ditimpa (A→B→C)
    d = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert (d["customer_id"], d["merged_from_customer_id"]) == (X["id"], T4)
    d = await db.sales_orders.find_one({"id": lama["id"]}, {"_id": 0})
    assert "merged_from_customer_id" not in d


# ═══ U11 — ruling R-T12a: pesanan hasil gabung memakai riwayat pemilik toko ASAL ═══════════════════════════════════
async def test_PLG12_U11_pesanan_gabung_pakai_riwayat_toko_asal(klien, db, siap, akun):
    """S dipegang S1, T dipegang T1 (KSC, riwayat `buat` sejak 2026-09-01). Pesanan S Oktober TANPA potret, dan pesanan S
    BERPOTRET (sales X). Sesudah gabung S→T (Desember), pemilik pada tanggal pesanan = S1 (riwayat S), bukan T1;
    pesanan berpotret tetap X. Berlaku untuk komisi/KPI (`komisi_kb0`), atribusi pesanan (piutang, pelanggan baru),
    Capaian mode pemilik toko (`atribusi_pemilik_toko`, `pemilik_baris_fakta`)."""
    from services import atribusi_sales as atr
    from services import komisi_kb0 as kb0
    from services.ar_aging_service import piutang_per_pesanan
    from services.customer_ownership import buka_riwayat
    s1 = await akun("sales", entitas=(KSC,))
    t1 = await akun("sales", entitas=(KSC,))
    x = await akun("sales", entitas=(KSC,))
    aktor = {"id": "usr_uji_plg12", "name": "Uji PLG12"}
    S = await pelanggan(db, nama="Toko Asal Sebelas PLG12", sales_id=s1["id"], created_at="2026-09-01")
    T = await pelanggan(db, nama="Toko Tujuan Sebelas PLG12", sales_id=t1["id"], created_at="2026-09-01")
    for c in (S, T):
        await buka_riwayat(c, kind="buat", actor=aktor)
    lama = await pesanan(db, S, created_at="2026-10-15", sales_id="", sales_name="", sales_team=[])   # tanpa potret
    potret = await pesanan(db, S, created_at="2026-10-20", sales_id="", sales_team=[], attribution=[(x["id"], 1.0)])
    r = await _gabung(klien, siap["h"], T["id"], S["id"])
    assert r.status_code == 200, r.text
    docs = [o async for o in db.sales_orders.find({"id": {"$in": [lama["id"], potret["id"]]}}, {"_id": 0})]
    assert {(o["customer_id"], o["merged_from_customer_id"]) for o in docs} == {(T["id"], S["id"])}
    # Hitungan tangan: 2026-10-15 ada di baris riwayat S [2026-09-01, gabung) → S1; riwayat T pada tanggal itu → T1 (salah).
    assert await atr.pemilik_tanggal_pesanan(docs) == {lama["id"]: s1["id"], potret["id"]: s1["id"]}
    peta = await atr.atribusi_pesanan(docs)
    assert (peta[lama["id"]], peta[potret["id"]]) == ([(s1["id"], 1.0)], [(x["id"], 1.0)])
    # fakta insentif & Tanya KN dibangun dengan pemilik pada tanggal pesanan yang sama (`_context` / `_write`)
    from services import incentive_facts
    from services.analytics_facts import attribute_sales
    ctx = await incentive_facts._context(docs)
    assert ctx["pemilik"][lama["id"]] == s1["id"]
    assert incentive_facts.attribution(lama_doc := next(o for o in docs if o["id"] == lama["id"]), {}, {},
                                       ctx["pemilik"][lama["id"]]) == [(s1["id"], 1.0)]
    assert attribute_sales(lama_doc, {}, {}, "customer_owner", ctx["pemilik"][lama["id"]]) == [(s1["id"], 1.0)]
    # komisi/KPI: pesanan lama terbaca untuk S1 (toko asal) dan berporsi penuh; T1 tidak mendapat porsi
    q = await kb0.kueri_pesanan_sales(s1["id"], [])
    assert lama["id"] in {o["id"] async for o in db.sales_orders.find(q, {"_id": 0, "id": 1})}
    a_s1, a_t1 = kb0.Atribusi(s1["id"], []), kb0.Atribusi(t1["id"], [T["id"]])
    for a in (a_s1, a_t1):
        await a.muat(docs)
    assert (await a_s1.kb0(lama_doc), await a_t1.kb0(lama_doc)) == (1.0, 0.0)
    assert (a_s1.milik_saat_pesanan(lama_doc), a_t1.milik_saat_pesanan(lama_doc)) == (True, False)
    # Capaian mode pemilik toko: baris piutang per pesanan & baris fakta ber-pesanan
    baris = [b for b in await piutang_per_pesanan(KSC) if b["order_id"] == lama["id"]]
    assert [b["merged_from_customer_id"] for b in baris] == [S["id"]], baris
    assert await atr.atribusi_pemilik_toko(baris) == {lama["id"]: [(s1["id"], 1.0)]}
    pemilik = await atr.pemilik_baris_fakta([{"so_id": lama["id"], "customer_id": T["id"], "date_wib": "2026-12-01"}])
    assert pemilik({"so_id": lama["id"], "customer_id": T["id"], "date_wib": "2026-12-01"}) == s1["id"]


# ═══ U12 — fix 1 (I1): pelanggan baru per toko ASAL; gabung tidak mengubah angka bulan lalu ═══════════════════════
async def _skenario_baru(db, akun, *, s_tgl, t_tgl):
    from services import customer_balance_service as cbs
    from services.customer_ownership import buka_riwayat
    s1, t1 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    S = await pelanggan(db, nama=f"Toko Asal Baru {uuid.uuid4().hex[:4]}", sales_id=s1["id"], created_at="2026-09-01")
    T = await pelanggan(db, nama=f"Toko Tujuan Baru {uuid.uuid4().hex[:4]}", sales_id=t1["id"], created_at="2026-09-01")
    for c in (S, T):
        await buka_riwayat(c, kind="buat", actor={"id": "usr_uji_plg12", "name": "Uji PLG12"})
    if s_tgl:
        await pesanan(db, S, created_at=s_tgl)
    if t_tgl:
        await pesanan(db, T, created_at=t_tgl)
    for c in (S, T):
        await cbs.refresh(c["id"], KSC)
    return S, T, s1["id"], t1["id"]


async def _baru(s1, t1, a, z):
    from services.customer_activity import pelanggan_baru
    return {k: v for k, v in (await pelanggan_baru(KSC, a, z)).items() if k in (s1, t1)}


async def test_PLG12_U12_pelanggan_baru_per_toko_asal(klien, db, siap, akun):
    """Hitungan tangan (probe peninjau): S (S1) belanja pertama 2026-10-15, T (T1) 2026-11-20 → Okt {S1: 1}, Nov {T1: 1}
    sebelum DAN sesudah gabung S→T (Desember); urutan terbalik → Okt {T1: 1}, Nov {S1: 1}. Pesanan baru di T sesudah gabung
    → Desember 0 (toko gabungan sudah pernah belanja). T tanpa belanja + S Oktober → Desember tetap 0, Oktober {S1: 1}."""
    from services import customer_balance_service as cbs
    bulan = _hari(0)[:7]
    des = (f"{bulan}-01", f"{bulan}-31")
    for s_tgl, t_tgl, okt, nov in (("2026-10-15", "2026-11-20", "s", "t"), ("2026-11-20", "2026-10-15", "t", "s"),
                                   ("2026-10-15", "", "s", None)):
        S, T, s1, t1 = await _skenario_baru(db, akun, s_tgl=s_tgl, t_tgl=t_tgl)
        harap_okt = {s1 if okt == "s" else t1: 1}
        harap_nov = {} if nov is None else {s1 if nov == "s" else t1: 1}
        assert await _baru(s1, t1, "2026-10-01", "2026-10-31") == harap_okt
        assert await _baru(s1, t1, "2026-11-01", "2026-11-30") == harap_nov
        r = await _gabung(klien, siap["h"], T["id"], S["id"])
        assert r.status_code == 200, r.text
        await pesanan(db, await db.customers.find_one({"id": T["id"]}, {"_id": 0}))   # pesanan Desember di T
        await cbs.refresh(T["id"], KSC)
        assert await _baru(s1, t1, "2026-10-01", "2026-10-31") == harap_okt, (s_tgl, t_tgl)
        assert await _baru(s1, t1, "2026-11-01", "2026-11-30") == harap_nov, (s_tgl, t_tgl)
        assert await _baru(s1, t1, *des) == {}, (s_tgl, t_tgl)
    assert (await cbs.verify_stored())["bad"] == []   # INV-BAL-01 tetap hijau


# ═══ U13 — fix 1 (I2): penanda titipan tertunda dipulihkan tanpa uang hilang/ganda ════════════════════════════════
async def test_PLG12_U13_titipan_tertunda_dipulihkan(klien, db, siap, monkeypatch):
    from services import customer_deposit_service as cds
    from services.customer_merge_refs import alias_pelanggan
    h = siap["h"]
    asli, n = cds._tutup_penanda, {"n": 0}

    async def _gagal_sekali(*a, **kw):
        n["n"] += 1
        if n["n"] == 1:
            raise RuntimeError("uji: gagal sesudah target ditambah, sebelum penanda dihapus")
        return await asli(*a, **kw)

    async def _titipan(nama):
        return await pelanggan(db, nama=nama, deposit_balance=50_000.0, titipan_per_pt={KSC: 50_000.0}, titipan_rev=1)

    # (a) kredit target sudah masuk, penanda belum dihapus → ulang: T bertambah SEKALI, S 0, penanda hilang
    T = await pelanggan(db, nama="Toko T Titipan Tertunda")
    S = await _titipan("Toko S Titipan Tertunda")
    monkeypatch.setattr(cds, "_tutup_penanda", _gagal_sekali)
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 500, r.text
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert (s["deposit_balance"], list((s.get(cds.FIELD_GABUNG) or {}))) == (0, [KSC]), s
    assert await cds.saldo(T["id"], KSC) == 50_000
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 200, r.text
    assert (await cds.saldo(T["id"], KSC), await cds.saldo(S["id"], KSC)) == (50_000, 0)
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert not s.get(cds.FIELD_GABUNG) and s["status"] == "merged"

    # (b) target tertunda keburu digabung ke U: ulang ke U → uang tetap sekali (ikut titipan T ke U), tidak ganda
    n["n"] = 0
    T = await pelanggan(db, nama="Toko T2 Titipan Tertunda")
    U = await pelanggan(db, nama="Toko U Titipan Tertunda")
    S = await _titipan("Toko S2 Titipan Tertunda")
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 500, r.text
    r = await _gabung(klien, h, U["id"], T["id"])
    assert r.status_code == 200, r.text
    assert await alias_pelanggan([T["id"]]) == {T["id"]: U["id"]}
    r = await _gabung(klien, h, U["id"], S["id"])   # tujuan tertunda T kini = U
    assert r.status_code == 200, r.text
    assert (await cds.saldo(U["id"], KSC), await cds.saldo(T["id"], KSC), await cds.saldo(S["id"], KSC)) == (50_000, 0, 0)

    # (c) kredit target tidak mendarat (target dikunci gabung lain TEPAT sebelum kredit — sesudah pemeriksaan gabung)
    #     → penanda TETAP, uang tidak hilang
    monkeypatch.setattr(cds, "_tutup_penanda", asli)
    T = await pelanggan(db, nama="Toko T3 Titipan Tertunda")
    S = await _titipan("Toko S3 Titipan Tertunda")
    kredit_asli = cds._kredit_target

    async def _dikunci_dulu(*a, **kw):
        await db.customers.update_one({"id": T["id"]}, {"$set": {"merge_lock": "uji-kunci-lain"}})
        return await kredit_asli(*a, **kw)

    monkeypatch.setattr(cds, "_kredit_target", _dikunci_dulu)
    r = await _gabung(klien, h, T["id"], S["id"])
    monkeypatch.setattr(cds, "_kredit_target", kredit_asli)
    assert (r.status_code, r.json()["detail"]) == (409, cds.PESAN_TITIPAN_TERTUNDA), r.text
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert (s["deposit_balance"], (s.get(cds.FIELD_GABUNG) or {}).get(KSC, {}).get("nominal")) == (0, 50_000), s
    assert s["merge_target_tertunda"] == T["id"]   # uang dalam perjalanan → tujuan tetap mengikat
    assert await cds.saldo(T["id"], KSC) == 0
    await db.customers.update_one({"id": T["id"]}, {"$unset": {"merge_lock": ""}})
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 200, r.text
    assert (await cds.saldo(T["id"], KSC), await cds.saldo(S["id"], KSC)) == (50_000, 0)


# ═══ U14 — fix 1 (I3): gagal SEBELUM apa pun pindah tidak mengikat tujuan ═════════════════════════════════════════
async def test_PLG12_U14_gagal_sebelum_pindah_tidak_mengikat(klien, db, siap, monkeypatch):
    from fastapi import HTTPException as _H
    from services import customer_deposit_service as cds
    h = siap["h"]
    T, T2 = await pelanggan(db, nama="Toko T Ikat PLG12"), await pelanggan(db, nama="Toko T2 Ikat PLG12")
    S = await pelanggan(db, nama="Toko S Ikat PLG12")
    await pesanan(db, S)

    async def _tolak(*a, **kw):
        raise _H(status_code=409, detail=cds.PESAN_GABUNG_RAPIKAN)

    monkeypatch.setattr(cds, "pindah_titipan_gabung", _tolak)
    r = await _gabung(klien, h, T["id"], S["id"])
    assert (r.status_code, r.json()["detail"]) == (409, PESAN_TITIPAN), r.text
    monkeypatch.undo()
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert ("merge_target_tertunda" in s, "merge_lock" in s, s["status"]) == (False, False, "active"), s
    r = await _gabung(klien, h, T2["id"], S["id"])
    assert r.status_code == 200, r.text


# ═══ U15 — perbaikan putaran 2: tujuan tertunda tidak bisa digabung balik ke sumber (siklus) ═══════════════════════
async def test_PLG12_U15_tolak_gabung_bertabrakan_dengan_tertunda(klien, db, siap, monkeypatch):
    """S→T gagal di tengah (sapuan, lalu varian: langkah titipan sebelum kredit) → T→S ditolak 409 "Selesaikan dulu gabung
    S ke T." (juga pratinjau), gabung lain KE S juga ditolak; S→T diulang → tuntas, titipan S mendarat di T SEKALI."""
    from services import customer_deposit_service as cds
    from services import customer_merge_refs as cmr
    h = siap["h"]

    async def _cek_siklus(S, T):
        nama_s, nama_t = f"{S['name']} ({S['code']})", f"{T['name']} ({T['code']})"
        pesan = f"Selesaikan dulu gabung {nama_s} ke {nama_t}."
        r = await _gabung(klien, h, S["id"], T["id"])   # T → S
        assert (r.status_code, r.json()["detail"]) == (409, pesan), r.text
        p = (await _pratinjau(klien, h, S["id"], T["id"])).json()
        assert (p["can_merge"], p["hambatan"]) == (False, [pesan]), p
        X = await pelanggan(db, nama=f"Toko X Siklus {uuid.uuid4().hex[:4]}")
        r = await _gabung(klien, h, S["id"], X["id"])   # X → S: S sedang digabung, tidak bisa menerima
        assert (r.status_code, r.json()["detail"]) == (409, pesan), r.text
        t = await db.customers.find_one({"id": T["id"]}, {"_id": 0})
        assert (t["status"], "merge_target_tertunda" in t, "merge_lock" in t) == ("active", False, False), t
        r = await _gabung(klien, h, T["id"], S["id"])   # S → T diulang
        assert r.status_code == 200, r.text
        s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
        assert (s["status"], s["merged_into"], "merge_target_tertunda" in s) == ("merged", T["id"], False), s

    # (i) gagal di sapuan rujukan
    T = await pelanggan(db, nama="Toko T Siklus PLG12")
    S = await pelanggan(db, nama="Toko S Siklus PLG12")
    for _ in range(2):
        await pesanan(db, S)
    await db.products.insert_one({"id": _id("p"), "sku": "PLG12-SIKLUS", "exclusive_customer_id": S["id"]})
    gagal_pada = (await cmr._koleksi()).index("sales_orders") + 1
    asli, n = cmr._sapu, {"n": 0}

    async def _sapu_gagal(coll, src, tgt, saring=None):
        n["n"] += 1
        if n["n"] == gagal_pada + 1:
            raise RuntimeError("uji: sapuan dipaksa gagal")
        return await asli(coll, src, tgt, saring)

    monkeypatch.setattr(cmr, "_sapu", _sapu_gagal)
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 500, r.text
    monkeypatch.setattr(cmr, "_sapu", asli)
    await _cek_siklus(S, T)
    assert await db.products.count_documents({"exclusive_customer_id": S["id"]}) == 0

    # (ii) gagal di langkah titipan SESUDAH sumber dikurangi, SEBELUM kredit tujuan (uang dalam perjalanan)
    T = await pelanggan(db, nama="Toko T Siklus Titipan PLG12")
    S = await pelanggan(db, nama="Toko S Siklus Titipan PLG12", deposit_balance=50_000.0,
                        titipan_per_pt={KSC: 50_000.0}, titipan_rev=1)
    kredit_asli, k = cds._kredit_target, {"n": 0}

    async def _kredit_gagal(*a, **kw):
        k["n"] += 1
        if k["n"] == 1:
            raise RuntimeError("uji: gagal sebelum kredit tujuan")
        return await kredit_asli(*a, **kw)

    monkeypatch.setattr(cds, "_kredit_target", _kredit_gagal)
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 500, r.text
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert (s["deposit_balance"], s[cds.FIELD_GABUNG][KSC]["nominal"], s["merge_target_tertunda"]) == (0, 50_000, T["id"])
    await _cek_siklus(S, T)
    # Hitungan tangan: S 50.000 − 50.000 = 0; T 0 + 50.000 (sekali, saat ulang) = 50.000; penanda hilang
    assert (await cds.saldo(T["id"], KSC), await cds.saldo(S["id"], KSC)) == (50_000, 0)
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert not s.get(cds.FIELD_GABUNG)
    t = await db.customers.find_one({"id": T["id"]}, {"_id": 0})
    assert [x["amount"] for x in t.get("titipan_pemetaan") or [] if x.get("sebab") == cds.SEBAB_GABUNG] == [50_000]

    # (iii) gabung berlawanan arah BERSAMAAN: pemeriksaan awal lolos, target terkunci saat sumber sudah dikunci → 409
    #       sesudah kunci, tidak ada yang pindah, sumber tidak terikat (tanpa tujuan tertunda)
    from services import customer_merge_service as cms
    T = await pelanggan(db, nama="Toko T Bersamaan PLG12")
    S = await pelanggan(db, nama="Toko S Bersamaan PLG12")
    so = await pesanan(db, S)
    await db.customers.update_one({"id": T["id"]}, {"$set": {"merge_lock": "uji-gabung-lain",
                                                              "merge_target_tertunda": S["id"]}})
    hambatan_asli = cms._hambatan

    async def _lolos(source, target):
        return [], []

    monkeypatch.setattr(cms, "_hambatan", _lolos)
    r = await _gabung(klien, h, T["id"], S["id"])
    monkeypatch.setattr(cms, "_hambatan", hambatan_asli)
    nama_s, nama_t = f"{S['name']} ({S['code']})", f"{T['name']} ({T['code']})"
    assert (r.status_code, r.json()["detail"]) == (409, f"Selesaikan dulu gabung {nama_t} ke {nama_s}."), r.text
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert ("merge_lock" in s, "merge_target_tertunda" in s, s["status"]) == (False, False, "active"), s
    assert (await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}))["customer_id"] == S["id"]


# ═══ U16 — PLG-AKHIR (I4): kunci gabung basi diambil alih; kunci segar tetap menolak ══════════════════════════════
async def test_PLG12_U16_kunci_basi_diambil_alih(klien, db, siap, monkeypatch):
    """Proses gabung mati SESUDAH langkah 1 titipan (sumber terdebit, penanda tertunda) dan SEBELUM `finally`: kunci
    tertinggal. Hitungan tangan: S 50.000 − 50.000 = 0; T 0 + 50.000 (tepat sekali, saat ulangan mengambil alih kunci
    basi) = 50.000. Kunci segar (1 menit) → 409; kunci basi (ambang + 5 menit) → gabung tuntas, kunci lepas."""
    from services import customer_deposit_service as cds
    from services import customer_merge_service as cms
    h = siap["h"]
    kini = _dt.datetime.now(_dt.timezone.utc)
    segar = f"{(kini - _dt.timedelta(minutes=1)).isoformat()}#hidup001"
    basi = f"{(kini - _dt.timedelta(minutes=cms.MERGE_LOCK_BASI_MENIT + 5)).isoformat()}#mati0001"
    assert (cms.kunci_basi(segar), cms.kunci_basi(basi), cms.kunci_basi("uji-kunci-lain")) == (False, True, False)
    T = await pelanggan(db, nama="Toko T Kunci Basi PLG12")
    S = await pelanggan(db, nama="Toko S Kunci Basi PLG12", deposit_balance=50_000.0, titipan_per_pt={KSC: 50_000.0},
                        titipan_rev=1)
    kredit_asli = cds._kredit_target

    async def _mati(*a, **kw):
        raise RuntimeError("uji: proses mati sebelum kredit tujuan")
    monkeypatch.setattr(cds, "_kredit_target", _mati)
    r = await _gabung(klien, h, T["id"], S["id"])
    monkeypatch.setattr(cds, "_kredit_target", kredit_asli)
    assert r.status_code == 500, r.text
    # keadaan proses mati: kunci tertinggal (di sini dipasang ulang karena `finally` sempat berjalan)
    await db.customers.update_one({"id": S["id"]}, {"$set": {"merge_lock": segar}})
    r = await _gabung(klien, h, T["id"], S["id"])
    assert (r.status_code, r.json()["detail"]) == (409, "Pelanggan sumber sedang/sudah digabung."), r.text
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert (s["deposit_balance"], s[cds.FIELD_GABUNG][KSC]["nominal"], s["merge_lock"]) == (0, 50_000, segar)
    assert await cds.saldo(T["id"], KSC) == 0
    await db.customers.update_one({"id": S["id"]}, {"$set": {"merge_lock": basi}})
    r = await _gabung(klien, h, T["id"], S["id"])
    assert r.status_code == 200, r.text
    assert (await cds.saldo(T["id"], KSC), await cds.saldo(S["id"], KSC)) == (50_000, 0)
    s = await db.customers.find_one({"id": S["id"]}, {"_id": 0})
    assert (s["status"], s["merged_into"], "merge_lock" in s, bool(s.get(cds.FIELD_GABUNG))) == (
        "merged", T["id"], False, False), s
    t = await db.customers.find_one({"id": T["id"]}, {"_id": 0})
    assert [x["amount"] for x in t.get("titipan_pemetaan") or [] if x.get("sebab") == cds.SEBAB_GABUNG] == [50_000]

    # target dengan kunci tertinggal: segar → "sedang digabung" (409, uang tidak bergerak); basi → bukan hambatan,
    # titipan masuk sekali (kredit CAS pada nilai kunci basi itu)
    T2 = await pelanggan(db, nama="Toko T2 Kunci Basi PLG12")
    S2 = await pelanggan(db, nama="Toko S2 Kunci Basi PLG12", deposit_balance=30_000.0,
                         titipan_per_pt={KSC: 30_000.0}, titipan_rev=1)
    await db.customers.update_one({"id": T2["id"]}, {"$set": {"merge_lock": segar}})
    r = await _gabung(klien, h, T2["id"], S2["id"])
    sibuk = cms.PESAN_TARGET_SIBUK.format(tujuan=f"{T2['name']} ({T2['code']})")
    assert (r.status_code, r.json()["detail"]) == (409, sibuk), r.text
    assert (await cds.saldo(T2["id"], KSC), await cds.saldo(S2["id"], KSC)) == (0, 30_000)
    await db.customers.update_one({"id": T2["id"]}, {"$set": {"merge_lock": basi}})
    r = await _gabung(klien, h, T2["id"], S2["id"])
    assert r.status_code == 200, r.text
    assert (await cds.saldo(T2["id"], KSC), await cds.saldo(S2["id"], KSC)) == (30_000, 0)
