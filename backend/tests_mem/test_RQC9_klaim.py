"""RQC-T9 — draf klaim retur ke pemasok / makloon dari hasil QC Rancamalang, termasuk bagian ongkir KN.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §2 (RQ-3e, RQ-5), §5.5(7), §6.2
(`return_supplier_claims`), §7 (draf klaim: tanpa jurnal), §12 (`KLAIM_SUDAH_DIPUTUS`), §14 P10/P13/P18. Dunia uji
`pembantu_rqc.dunia_rqc` (ent_ksc, sakelar nyala; harga PO "Pemasok Uji" 32.000/yd, potret HPP Surat Jalan 30.000/yd)
+ SO C (S1 60 yd, S2 40 yd, keduanya asal PO yang sama) + asal PO untuk B1.

Keadaan:
  * `kiriman` (pola RQC6 U4/U5): retur A (R1, `warna_beda` → ongkir KN) dan retur B (B1 + B2, `salah_pesan` → ongkir
    pelanggan) diterima GDJ, satu kiriman ke RCM, tiba, biaya 300.000 → A 100.000 (KN), B 200.000 (pelanggan). Uang
    keduanya diproses (Store Credit). SPK: R1 `stok` B penyebab pemasok; B1 `stok` A pemasok; B2 `buang` makloon.
  * `retur_c`: S1 `stok` A + S2 `buang` BS, keduanya penyebab pemasok, diterima langsung di RCM (tanpa kiriman).
  * `retur_d`: R2 utuh (lot hasil makloon, mitra "Mitra Uji") `stok` A penyebab makloon, langsung di RCM.
Urutan berkas: U1 → U2 → U3 → U4 → U5 → U6 → U7 → U8.

Hitung tangan:
  U1  R1 100 yd × harga PO 32.000 = 3.200.000; ongkir KN = bagian A 100.000 ÷ 1 roll A di kiriman = 100.000;
      total 3.300.000.
  U2  S1 60 × 32.000 = 1.920.000 + S2 40 × 32.000 = 1.280.000 = 3.200.000; tanpa kiriman berbiaya → ongkir 0.
  U3  R2 80 yd, tanpa PO → nilai buku sebelum penurunan 30.000 → 2.400.000; ongkir 0 (langkah klaim gagal sekali lalu
      diulang → tetap satu draf).
  U4  B1 10 × 32.000 = 320.000, ongkir 0 (bagian B 200.000 ditanggung pelanggan); B2 tanpa asal → `belum_diketahui`,
      10 × 30.000 = 300.000.
  U5  diperiksa: 100 × 31.000 = 3.100.000 + ongkir 100.000 = 3.200.000.
"""
from typing import Any, Dict

import pytest

from pembantu_rqc import (KIRIMAN, KSC, ambil, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          pindai, proses_uang, setujui)
from pembantu_rqc_klaim import (KLAIM, asal_pemasok, batal, klaim_retur, periksa, sampai_qc, so_pemasok,
                                teruskan)
from pembantu_rqc_nasib import nasib, terapkan
from pembantu_rqc_qc import isi_baris, spk_retur, tugaskan

DIPUTUS = "Klaim {nomor} sudah {status}."
BELUM_DIPERIKSA = "Klaim {nomor} belum diperiksa — periksa nilainya dulu sebelum diteruskan."
ALASAN = {"code": "ALASAN_WAJIB", "message": "Tulis alasan klaim dibatalkan (minimal 5 huruf)."}
RUJUKAN = {"code": "ALASAN_WAJIB", "message": ("Isi rujukan klaim yang diteruskan manual (minimal 3 huruf), mis. nomor "
                                               "surat ke pemasok/makloon.")}
MAKLOON = ("Klaim makloon belum punya jalur retur beli — pakai Tandai diteruskan manual dengan rujukan "
           "suratnya.")
ROLL_TIDAK_UTUH = ("Roll {roll} tidak lagi utuh di stok (status {status}, sisa {sisa:g} {unit}) — retur beli butuh "
                   "roll utuh di stok atau karantina; teruskan klaim ini manual.")
TERTAUT = "Retur {retur} sudah tertaut retur beli {pr} — klaim pemasok kedua dalam satu retur diteruskan manual."
STOK_B = {"grade": "B", "actual_qty": 100, "fate": "stok", "cause": "pemasok"}
BAG: Dict[str, Any] = {}


def diputus(r, nomor: str, status: str) -> None:
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "KLAIM_SUDAH_DIPUTUS", "message": DIPUTUS.format(nomor=nomor, status=status)}, r.text


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # `_apply` penyelesaian per roll & baris SPK: `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    await so_pemasok(db, d, [("S1", 60.0), ("S2", 40.0)])
    await asal_pemasok(db, d, "B1")
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture(scope="module")
async def kiriman(klien, h_sales, kepala_admin, dunia):
    from services import return_logistics_service as rl
    out: Dict[str, str] = {}
    spk: Dict[str, str] = {}
    for nama, kode, alasan in (("A", ["R1"], "warna_beda"), ("B", ["B1", "B2"], "salah_pesan")):
        [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode], complaint_code=alasan)
        await setujui(klien, kepala_admin, ret["id"])
        spk[nama] = (await tugaskan(klien, kepala_admin, (await spk_retur(ret["id"]))["id"]))["id"]
        nos = [dunia["rolls"][k]["roll_no"] for k in kode]
        await ambil(klien, h_sales, ret["id"], nos)
        await pindai(klien, kepala_admin, ret["id"], "received", nos, dunia["gdj"])
        out[nama] = ret["id"]
    m = await buat_kiriman(klien, kepala_admin, dunia, ["R1", "B1", "B2"])
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{KIRIMAN}/{m['id']}/receive", headers=kepala_admin, json={
        "codes": [dunia["rolls"][k]["roll_no"] for k in ("R1", "B1", "B2")], "warehouse_id": dunia["rcm"]})
    assert r.status_code == 200 and r.json()["status"] == "arrived", r.text
    kk = next(a["code"] for a in await rl.pay_accounts(KSC) if "kecil" in a["name"].lower())
    r = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=kepala_admin,
                        json={"amount": 300_000, "vat_amount": 0, "pay_account_code": kk})
    assert r.status_code == 200, r.text
    assert sorted((a["return_id"], a["amount"], a["bearer"]) for a in r.json()["allocations"]) == sorted([
        (out["A"], 100_000, "kn"), (out["B"], 200_000, "pelanggan")]), r.json()["allocations"]
    for nama, kode in (("A", ["R1"]), ("B", ["B1", "B2"])):
        r = await proses_uang(klien, kepala_admin, out[nama], {dunia["rolls"][k]["id"]: "store_credit" for k in kode})
        assert r.status_code == 200, r.text
    for nama, kode, isian in (("A", "R1", STOK_B),
                              ("B", "B1", {"grade": "A", "actual_qty": 10, "fate": "stok", "cause": "pemasok"}),
                              ("B", "B2", {"grade": "BS", "actual_qty": 10, "fate": "buang", "cause": "makloon"})):
        r = await isi_baris(klien, kepala_admin, spk[nama], dunia["rolls"][kode]["id"], **isian)
        assert r.status_code == 200, r.text
    return {**out, "m": m["id"]}


@pytest.fixture(scope="module")
async def retur_c(klien, h_sales, kepala_admin, dunia):
    return await sampai_qc(klien, h_sales, kepala_admin, dunia, {
        "S1": {"grade": "A", "actual_qty": 60, "fate": "stok", "cause": "pemasok"},
        "S2": {"grade": "BS", "actual_qty": 40, "fate": "buang", "cause": "pemasok"}})


@pytest.fixture(scope="module")
async def retur_d(klien, h_sales, kepala_admin, dunia):
    return await sampai_qc(klien, h_sales, kepala_admin, dunia, {
        "R2": {"grade": "A", "actual_qty": 80, "fate": "stok", "cause": "makloon"}})


# ═══ U1 — R1 nasib stok penyebab pemasok → satu draf KRP- berisi harga PO + bagian ongkir KN ══════════════════════
async def test_RQC9_U1_draf_dari_nasib_pemasok(klien, kepala_admin, db, dunia, kiriman):
    r1, rid = dunia["rolls"]["R1"], kiriman["A"]
    r = await terapkan(klien, kepala_admin, rid, r1["id"])
    assert r.status_code == 200, r.text
    [k] = await klaim_retur(rid)
    assert k["number"].startswith("KSC/KRP-"), k["number"]
    assert (k["party_type"], k["party_id"], k["party_name"], k["po_id"], k["po_number"]) == (
        "pemasok", dunia["pemasok"], "Pemasok Uji", dunia["po"], f"PO-RQC-{dunia['tag']}"), k
    [ln] = k["lines"]
    assert (ln["roll_id"], ln["qty"], ln["unit"], ln["unit_price"], ln["amount"], ln["basis"], ln["fate"]) == (
        r1["id"], 100, "yard", 32_000, 3_200_000, "harga_po", "stok"), ln
    assert (ln["ongkir_share"], ln["book_unit_cost"]) == (100_000, 30_000), ln
    assert "Grade B" in ln["defect_summary"] and "Cacat dari pemasok" in ln["defect_summary"], ln
    assert (k["ongkir_amount"], k["total"], k["status"], k["aktif"]) == (100_000, 3_300_000, "draf", True), k
    f = await nasib(rid, r1["id"])
    harap = ("done", "done", k["id"], k["number"])
    assert (f["status"], f["steps"]["claim"], f["claim_id"], f["claim_number"]) == harap, f
    assert await db.journal_entries.count_documents({"source_id": k["id"]}) == 0   # draf klaim tanpa jurnal (§7)
    r = await klien.get(KLAIM, headers=kepala_admin, params={"status": "draf", "return_id": rid})
    assert r.status_code == 200 and (r.json()["total"], [x["id"] for x in r.json()["items"]]) == (1, [k["id"]]), r.text
    r = await klien.get(f"{KLAIM}/{k['id']}", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["total"] == 3_300_000, r.text
    BAG["A"] = k


# ═══ U2 — roll kedua retur yang sama, pemasok sama → draf yang sama, dua baris ══════════════════════════════════════
async def test_RQC9_U2_draf_digabung_per_pihak(klien, kepala_admin, db, dunia, retur_c):
    from services import return_supplier_claim_service as svc
    s1, s2 = dunia["rolls"]["S1"], dunia["rolls"]["S2"]
    r = await terapkan(klien, kepala_admin, retur_c, s1["id"])
    assert r.status_code == 200, r.text
    [k] = await klaim_retur(retur_c)
    assert ([ln["roll_id"] for ln in k["lines"]], k["ongkir_amount"], k["total"]) == ([s1["id"]], 0, 1_920_000), k
    r = await periksa(klien, kepala_admin, k["id"])
    assert r.status_code == 200 and r.json()["status"] == "diperiksa", r.text
    r = await terapkan(klien, kepala_admin, retur_c, s2["id"])
    assert r.status_code == 200, r.text
    [k2] = await klaim_retur(retur_c)
    assert k2["id"] == k["id"], (k, k2)
    assert [(ln["roll_id"], ln["qty"], ln["unit_price"], ln["amount"], ln["fate"]) for ln in k2["lines"]] == [
        (s1["id"], 60, 32_000, 1_920_000, "stok"), (s2["id"], 40, 32_000, 1_280_000, "buang")], k2["lines"]
    # baris baru sesudah diperiksa → kembali draf (Finance memeriksa ulang nilai yang berubah)
    assert (k2["ongkir_amount"], k2["total"], k2["status"], k2["aktif"]) == (0, 3_200_000, "draf", True), k2
    # langkah klaim diulang (percobaan ulang nasib) → baris tidak digandakan
    ret = await db.sales_returns.find_one({"id": retur_c}, {"_id": 0})
    lagi = await svc.upsert_from_fate(ret, await nasib(retur_c, s1["id"]), {"name": "uji ulang"})
    assert lagi["id"] == k["id"]
    [k3] = await klaim_retur(retur_c)
    assert (len(k3["lines"]), k3["total"]) == (2, 3_200_000), k3


# ═══ U3 — roll dari lot makloon → pihak makloon = mitra tahap terakhir; penyebab ≠ asal → pihak kosong (P18) ══════
async def test_RQC9_U3_makloon_pihak_dari_lot(klien, kepala_admin, db, dunia, retur_d, monkeypatch):
    from services import return_supplier_claim_service as svc
    r2 = dunia["rolls"]["R2"]
    asli, sekali = svc.ongkir_share, []

    async def gagal_sekali(*a, **kw):   # langkah klaim berhenti di tengah sekali → nasib `failed`, ulang meneruskan
        if not sekali:
            sekali.append(1)
            raise RuntimeError("uji: bacaan kiriman gagal")
        return await asli(*a, **kw)
    monkeypatch.setattr(svc, "ongkir_share", gagal_sekali)
    r = await terapkan(klien, kepala_admin, retur_d, r2["id"])
    assert r.status_code == 409 and "berhenti di tengah" in r.json()["detail"], r.text
    f = await nasib(retur_d, r2["id"])
    assert (f["status"], f["steps"]["value"], f["steps"]["claim"]) == ("failed", "done", "started"), f
    assert await klaim_retur(retur_d) == []
    r = await terapkan(klien, kepala_admin, retur_d, r2["id"])
    assert r.status_code == 200, r.text
    assert ((await nasib(retur_d, r2["id"]))["status"], len(await klaim_retur(retur_d))) == ("done", 1)
    [k] = await klaim_retur(retur_d)
    assert (k["party_type"], k["party_id"], k["party_name"], k["makloon_order_id"], k["po_id"]) == (
        "makloon", dunia["mitra"], "Mitra Uji", dunia["mko"], ""), k
    [ln] = k["lines"]
    assert (ln["qty"], ln["unit_price"], ln["amount"], ln["basis"]) == (80, 30_000, 2_400_000, "nilai_buku"), ln
    assert (k["ongkir_amount"], k["total"]) == (0, 2_400_000), k
    asal = await svc.resolve_party(await db.inventory_rolls.find_one({"id": dunia["rolls"]["R1"]["id"]}, {"_id": 0}))
    assert (asal["party_type"], asal["party_id"]) == ("pemasok", dunia["pemasok"]), asal
    kosong = {"party_type": "makloon", "party_id": "", "party_name": "", "po_id": "", "po_number": "",
              "makloon_order_id": ""}
    assert svc.party_for_cause(asal, "makloon") == kosong   # penyebab makloon, asal pemasok → pakai penyebab
    tanpa = await svc.resolve_party({"id": "roll_tanpa_asal"})
    assert svc.party_for_cause(tanpa, "pemasok")["party_type"] == "belum_diketahui"   # tidak menebak
    BAG["D"] = k


# ═══ U4 — retur ber-ongkir pelanggan: bagian ongkir tidak diklaim; tanpa asal → belum diketahui; batal ═══════════
async def test_RQC9_U4_ongkir_pelanggan_tidak_diklaim(klien, kepala_admin, db, dunia, kiriman):
    rid = kiriman["B"]
    m = await db.return_manifests.find_one({"id": kiriman["m"]}, {"_id": 0})
    assert next(a for a in m["allocations"] if a["return_id"] == rid)["amount"] == 200_000   # bagian milik pelanggan
    for kode in ("B1", "B2"):
        r = await terapkan(klien, kepala_admin, rid, dunia["rolls"][kode]["id"])
        assert r.status_code == 200, r.text
    kl = {k["party_type"]: k for k in await klaim_retur(rid)}
    assert set(kl) == {"pemasok", "belum_diketahui"}, kl
    p = kl["pemasok"]
    assert (p["party_name"], p["ongkir_amount"], p["lines"][0]["ongkir_share"], p["total"]) == (
        "Pemasok Uji", 0, 0, 320_000), p
    u = kl["belum_diketahui"]
    assert (u["party_id"], u["ongkir_amount"], u["total"], u["lines"][0]["basis"]) == ("", 0, 300_000,
                                                                                       "nilai_buku"), u
    r = await batal(klien, kepala_admin, u["id"], "abc")
    assert r.status_code == 400 and r.json()["detail"] == ALASAN, r.text
    r = await batal(klien, kepala_admin, u["id"], "asal roll tidak bisa ditelusuri")
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["aktif"], r.json()["cancel_reason"]) == (
        "dibatalkan", False, "asal roll tidak bisa ditelusuri"), r.json()
    diputus(await batal(klien, kepala_admin, u["id"], "batal kedua kali"), u["number"], "dibatalkan")


# ═══ U5 — periksa (harga 31.000) → retur beli R1 terbit; teruskan kedua kali → 409 ═════════════════════════════════
async def test_RQC9_U5_periksa_lalu_retur_beli(klien, kepala_admin, db, dunia, kiriman):
    k, rid, r1 = BAG["A"], kiriman["A"], dunia["rolls"]["R1"]
    r = await teruskan(klien, kepala_admin, k["id"], "retur_beli")   # masih draf: periksa dulu
    assert r.status_code == 409 and r.json()["detail"] == BELUM_DIPERIKSA.format(nomor=k["number"]), r.text
    r = await periksa(klien, kepala_admin, k["id"], {r1["id"]: 31_000})
    assert r.status_code == 200, r.text
    c, ln = r.json(), r.json()["lines"][0]
    assert (c["status"], ln["unit_price"], ln["unit_price_proposed"], ln["amount"], c["ongkir_amount"], c["total"]) == (
        "diperiksa", 31_000, 32_000, 3_100_000, 100_000, 3_200_000), c
    r = await teruskan(klien, kepala_admin, k["id"], "retur_beli")
    assert r.status_code == 200, r.text
    c = r.json()
    [pr] = await db.purchase_returns.find({"origin_sales_return_id": rid}, {"_id": 0}).to_list(5)
    assert (pr["supplier_id"], pr["po_id"], pr["status"], pr["items"][0]["roll_ids"]) == (
        dunia["pemasok"], dunia["po"], "pending_approval", [r1["id"]]), pr
    assert (c["status"], c["aktif"], c["forwarded"]["kind"], c["forwarded"]["purchase_return_id"]) == (
        "diteruskan", False, "retur_beli", pr["id"]), c
    assert "saga_lock" not in c
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (ret["linked_purchase_return_id"], "saga_lock" in ret) == (pr["id"], False), ret
    diputus(await teruskan(klien, kepala_admin, k["id"], "retur_beli"), k["number"], "diteruskan")
    diputus(await periksa(klien, kepala_admin, k["id"], {r1["id"]: 30_000}), k["number"], "diteruskan")
    assert await db.purchase_returns.count_documents({"origin_sales_return_id": rid}) == 1
    assert await db.journal_entries.count_documents({"source_id": k["id"]}) == 0
    # retur jual sudah tertaut: klaim yang rollnya dimuat retur beli itu → diambil ulang (lanjutan sesudah berhenti);
    # roll pemasok kedua di luar retur beli itu → 400 teruskan manual (P13)
    from fastapi import HTTPException
    from services import return_supplier_claim_service as svc
    assert (await svc._retur_beli_ada(ret, [r1["id"]]))["id"] == pr["id"]
    with pytest.raises(HTTPException) as e:
        await svc._retur_beli_ada(ret, [r1["id"], "roll_pemasok_kedua"])
    assert (e.value.status_code, e.value.detail) == (400, TERTAUT.format(retur=ret["number"], pr=pr["number"]))


# ═══ U6 — makloon: retur beli ditolak (400), teruskan manual dengan rujukan ═══════════════════════════════════════
async def test_RQC9_U6_makloon_manual(klien, kepala_admin, db, retur_d):
    k = BAG["D"]
    r = await periksa(klien, kepala_admin, k["id"])
    assert r.status_code == 200 and r.json()["status"] == "diperiksa", r.text
    r = await teruskan(klien, kepala_admin, k["id"], "retur_beli")
    assert r.status_code == 400 and r.json()["detail"] == MAKLOON, r.text
    r = await teruskan(klien, kepala_admin, k["id"], "manual", reference="ab")
    assert r.status_code == 400 and r.json()["detail"] == RUJUKAN, r.text
    r = await teruskan(klien, kepala_admin, k["id"], "manual", reference="surat 12/XII")
    assert r.status_code == 200, r.text
    c = r.json()
    assert (c["status"], c["aktif"], c["forwarded"]["kind"], c["forwarded"]["reference"]) == (
        "diteruskan", False, "manual", "surat 12/XII"), c
    assert await db.purchase_returns.count_documents({"origin_sales_return_id": retur_d}) == 0


# ═══ U7 — izin: lihat saja → periksa 403 (nilai uang tersembunyi); retur beli butuh purchase_return.create ═════════
async def test_RQC9_U7_izin(klien, akun, sesi, peran_tanpa_acuan, retur_c):
    from dependencies import DENIED_HEADER
    [k] = await klaim_retur(retur_c)
    lihat = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view"]}, label="RQC9 lihat saja")))
    r = await klien.get(KLAIM, headers=lihat, params={"return_id": retur_c})
    assert r.status_code == 200 and [x["id"] for x in r.json()["items"]] == [k["id"]], r.text
    x = r.json()["items"][0]
    assert "total" not in x and "unit_price" not in x["lines"][0] and x["lines"][0]["qty"] == 60, x   # tanpa nilai uang
    r = await periksa(klien, lihat, k["id"])
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "sales_return.post", r.text
    proses = await sesi(await akun(await peran_tanpa_acuan({"sales_return": ["view", "post"]},
                                                           label="RQC9 periksa klaim")))
    r = await periksa(klien, proses, k["id"])
    assert r.status_code == 200 and (r.json()["status"], r.json()["total"]) == ("diperiksa", 3_200_000), r.text
    r = await teruskan(klien, proses, k["id"], "retur_beli")
    assert r.status_code == 403 and r.headers.get(DENIED_HEADER) == "purchase_return.create", r.text
    assert (await klaim_retur(retur_c))[0]["status"] == "diperiksa"


# ═══ U8 — roll dibuang (P13) → retur beli ditolak, teruskan manual ════════════════════════════════════════════════
async def test_RQC9_U8_roll_dibuang_teruskan_manual(klien, kepala_admin, db, dunia, retur_c):
    [k] = await klaim_retur(retur_c)
    s2 = dunia["rolls"]["S2"]
    r = await teruskan(klien, kepala_admin, k["id"], "retur_beli")
    assert r.status_code == 400 and r.json()["detail"] == ROLL_TIDAK_UTUH.format(
        roll=s2["roll_no"], status="damaged", sisa=40, unit="yard"), r.text
    assert await db.purchase_returns.count_documents({"origin_sales_return_id": retur_c}) == 0
    r = await teruskan(klien, kepala_admin, k["id"], "manual", reference="BA-07/XII ke Pemasok Uji")
    assert r.status_code == 200 and r.json()["status"] == "diteruskan", r.text
    assert (await db.inventory_rolls.find_one({"id": dunia["rolls"]["S1"]["id"]}, {"_id": 0}))["status"] == "available"
