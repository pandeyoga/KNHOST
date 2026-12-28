"""RQC-T10 — meja kerja, notifikasi giliran, dan tampilan operator Gudang/QC untuk retur qc2.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.3 (tahap barang), §5.4 (izin per langkah),
§5.5(2)–(4), §9, §14 P7/P9. Dunia uji `pembantu_rqc.dunia_rqc` (ent_ksc, sakelar nyala; harga neto baris SO 50.000/yd,
PPN 11 %) + SO C (`pembantu_rqc_klaim.so_pemasok`: S1 60 yd, S2 40 yd, S3–S6 @ 20 yd, asal PO "Pemasok Uji" 32.000/yd).

Pemakaian roll: U1 R1 · U2 R2 · U3 B1 + B2 (ongkir) dan S1 (klaim) · U5 S2 · U7 S3 · U8 S4 + S5 · U9 S6. U4 dan U6
memakai dokumen tiruan.

Hitung tangan:
  U1  nilai antrean = Σ qty klaim × harga neto baris SO (sebelum PPN, `return_claim_values`) = 100 × 50.000 = 5.000.000.
  U3  retur B Store Credit dulu, kiriman berbiaya 200.000 sesudahnya (satu-satunya retur di kiriman, penanggung
      pelanggan) → `perlu_ditagih` 200.000 (P9). Klaim S1: 60 yd × harga PO 32.000 = 1.920.000, tanpa kiriman → ongkir 0.
"""
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

import pytest

from pembantu_rqc import (KIRIMAN, KSC, ambil, balik, buat_kiriman, buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2,
                          pindai, proses_uang, setujui, vdi)
from pembantu_rqc_klaim import klaim_retur, sampai_qc, so_pemasok
from pembantu_rqc_nasib import terapkan

FINANCE_QC2 = ("retur_qc2_proses_uang", "retur_ongkir_tagih", "retur_klaim_periksa")
GUDANG_QC2 = ("retur_qc2_menunggu_kiriman", "retur_qc2_kembalikan")
IZIN_POST_VIEW = [[["sales_return", "post"], ["sales_return", "view"]]]
UANG_QC2 = {"settlements", "settlements_reversed", "roll_outcomes", "outcome", "ongkir_pelanggan", "compensation"}


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():   # `_apply` penyelesaian per roll memakai `array_filters` (tidak didukung mongomock)
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    await so_pemasok(db, d, [("S1", 60.0), ("S2", 40.0), ("S3", 20.0), ("S4", 20.0), ("S5", 20.0), ("S6", 20.0)])
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


async def antrean(klien, h, url: str, qid: str) -> Dict[str, Any]:
    r = await klien.get(url, headers=h)
    assert r.status_code == 200, r.text
    q = next((x for x in r.json()["queues"] if x["id"] == qid), None)
    assert q is not None, [x["id"] for x in r.json()["queues"]]
    return q


def baris(q: Dict[str, Any], ref_id: str) -> List[Dict[str, Any]]:
    return [x for x in q["rows"] if x["ref_id"] == ref_id]


async def retur_baru(klien, h_sales, h, dunia, kode: List[str], alasan: str = "warna_beda") -> str:
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode], complaint_code=alasan)
    await setujui(klien, h, ret["id"])
    return ret["id"]


# ═══ U1 — Meja Keuangan: retur qc2 `approved` menunggu Finance; hilang sesudah uang diproses ═════════════════════════
async def test_RQC10_U1_meja_finance(klien, kepala_admin, h_sales, akun, sesi, db, dunia):
    r1 = dunia["rolls"]["R1"]
    rid = await retur_baru(klien, h_sales, kepala_admin, dunia, ["R1"])
    h_fin = await sesi(await akun("finance"))
    q = await antrean(klien, h_fin, "/api/finance/desk", "retur_qc2_proses_uang")
    assert q["label"] == "Retur disetujui — proses uang pelanggan" and q["owner"] == "finance", q
    assert q["izin"] == IZIN_POST_VIEW, q["izin"]
    [row] = baris(q, rid)
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (row["ref_type"], row["number"], row["title"], row["value"]) == (
        "sales_return", doc["number"], "Toko Sari", 5_000_000), row
    assert row["entity_id"] == KSC and row["action_kind"] == "open" and "order_id" not in row, row
    assert "1 roll" in row["subtitle"] and "Masih di pelanggan" in row["subtitle"], row["subtitle"]
    # retur qc2 tidak menyelinap ke antrean alur lama (Meja Keuangan "selesai QC", Meja Gudang "terima / QC")
    q_lama = await antrean(klien, kepala_admin, "/api/finance/desk", "retur_putus_nilai")
    assert not baris(q_lama, rid)
    q_gd = await antrean(klien, kepala_admin, "/api/warehouse-admin/desk", "retur_terima_qc")
    assert not baris(q_gd, rid)
    r = await proses_uang(klien, kepala_admin, rid, {r1["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": rid}, {"_id": 0}))["status"] == "credit_settled"
    q = await antrean(klien, h_fin, "/api/finance/desk", "retur_qc2_proses_uang")
    assert not baris(q, rid), q["rows"]


# ═══ U2 — Meja Gudang: barang di gudang terdekat menunggu kiriman ke Rancamalang; hilang sesudah masuk kiriman ══════
async def test_RQC10_U2_meja_gudang_menunggu_kiriman(klien, kepala_admin, h_sales, akun, sesi, db, dunia):
    r2 = dunia["rolls"]["R2"]
    rid = await retur_baru(klien, h_sales, kepala_admin, dunia, ["R2"])
    h_gd = await sesi(await akun("warehouse"))
    url = "/api/warehouse-admin/desk"
    q = await antrean(klien, h_gd, url, "retur_qc2_menunggu_kiriman")
    assert q["label"] == "Barang retur menunggu dikirim ke Rancamalang" and q["value_kind"] == "count", q
    assert not baris(q, rid)                                    # masih di pelanggan: belum ada yang dikirim
    await ambil(klien, h_sales, rid, r2["roll_no"])
    [row] = baris(await antrean(klien, h_gd, url, "retur_qc2_menunggu_kiriman"), rid)
    assert "Dibawa" in row["subtitle"], row                    # dipegang sales: bisa naik kiriman dari toko
    await pindai(klien, kepala_admin, rid, "received", r2["roll_no"], dunia["gdj"])
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert doc["goods_stage"] == "at_warehouse", doc["goods_stage"]
    [row] = baris(await antrean(klien, h_gd, url, "retur_qc2_menunggu_kiriman"), rid)
    assert (row["ref_type"], row["number"], row["value"], row["action_kind"]) == (
        "sales_return", doc["number"], 0, "open"), row
    assert "1 roll" in row["subtitle"] and "Di gudang" in row["subtitle"], row["subtitle"]
    assert "credit" not in str(row).lower() and "Rp" not in row["subtitle"], row   # tanpa nilai uang
    await buat_kiriman(klien, kepala_admin, dunia, ["R2"])
    assert not baris(await antrean(klien, h_gd, url, "retur_qc2_menunggu_kiriman"), rid)


# ═══ U3 — antrean "Ongkir retur perlu ditagih" dan "Draf klaim pemasok menunggu diperiksa" ═════════════════════════
async def test_RQC10_U3_antrean_tagih_dan_klaim(klien, kepala_admin, h_sales, db, dunia):
    b1, b2 = dunia["rolls"]["B1"], dunia["rolls"]["B2"]
    rb = await retur_baru(klien, h_sales, kepala_admin, dunia, ["B1", "B2"], alasan="salah_pesan")
    r = await proses_uang(klien, kepala_admin, rb, {b1["id"]: "store_credit", b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    m = await buat_kiriman(klien, kepala_admin, dunia, ["B1", "B2"], asal="toko")
    r = await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    r = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=kepala_admin,
                        json={"amount": 200_000, "vat_amount": 0, "pay_account_code": ""})
    assert r.status_code == 200, r.text
    [e] = (await db.sales_returns.find_one({"id": rb}, {"_id": 0}))["ongkir_pelanggan"]
    assert (e["amount"], e["status"]) == (200_000, "perlu_ditagih"), e
    q = await antrean(klien, kepala_admin, "/api/finance/desk", "retur_ongkir_tagih")
    assert q["label"] == "Ongkir retur perlu ditagih" and q["izin"] == IZIN_POST_VIEW, q
    [row] = baris(q, rb)
    assert (row["ref_type"], row["value"], row["title"]) == ("sales_return", 200_000, "Toko Sari"), row
    assert [x["id"] for x in row["ongkir_entries"]] == [e["id"]] and m["number"] in row["subtitle"], row
    r = await klien.post(f"/api/sales-returns/{rb}/qc2/ongkir/{e['id']}/billed", headers=kepala_admin,
                         json={"reference": "ND-RQC10"})
    assert r.status_code == 200, r.text
    assert not baris(await antrean(klien, kepala_admin, "/api/finance/desk", "retur_ongkir_tagih"), rb)
    # draf klaim pemasok (pola RQC9): S1 nasib stok, penyebab pemasok
    rc = await sampai_qc(klien, h_sales, kepala_admin, dunia,
                         {"S1": {"grade": "A", "actual_qty": 60, "fate": "stok", "cause": "pemasok"}})
    r = await terapkan(klien, kepala_admin, rc, dunia["rolls"]["S1"]["id"])
    assert r.status_code == 200, r.text
    [k] = await klaim_retur(rc)
    q = await antrean(klien, kepala_admin, "/api/finance/desk", "retur_klaim_periksa")
    assert q["label"] == "Draf klaim pemasok menunggu diperiksa" and q["izin"] == IZIN_POST_VIEW, q
    [row] = baris(q, k["id"])
    assert (row["ref_type"], row["number"], row["title"], row["value"]) == (
        "return_supplier_claim", k["number"], "Pemasok Uji", 1_920_000), row
    assert row["return_id"] == rc and k["return_number"] in row["subtitle"], row
    r = await klien.post(f"/api/sales-returns-claims/{k['id']}/check", headers=kepala_admin,
                         json={"lines": [], "note": "diperiksa Finance uji RQC10"})
    assert r.status_code == 200, r.text
    assert not baris(await antrean(klien, kepala_admin, "/api/finance/desk", "retur_klaim_periksa"), k["id"])


# ═══ U4 — notifikasi giliran: peta qc2 hanya untuk `flow == "qc2"`; retur lama tetap peta lama ═══════════════════════
async def _penerima(db, coll_id: str) -> set:
    uids = [n["recipient_user"] async for n in db.notifications.find({"action_id": coll_id}, {"_id": 0})]
    return {u["role"] async for u in db.users.find({"id": {"$in": uids}}, {"_id": 0, "role": 1})}


async def test_RQC10_U4_notifikasi_qc2(db, akun):
    from services import turn_notification_service as tns
    for peran in ("finance", "warehouse", "warehouse_admin"):
        await akun(peran)
    out = {}
    for flow in ("qc2", ""):
        doc = {"id": f"sr_rqc10_{uuid.uuid4().hex[:8]}", "number": f"RJ/RQC10/{flow or 'lama'}", "entity_id": KSC,
               "status": "approved", "customer_name": "Toko Sari", "flow": flow,
               "created_at": "2026-12-16T03:00:00+00:00", "updated_at": "2026-12-16T03:00:00+00:00"}
        await db.sales_returns.insert_one(dict(doc))
        assert await tns.notify_turn("sales_returns", doc) >= 1
        n = await db.notifications.find_one({"action_id": f"sales_returns:{doc['id']}"}, {"_id": 0})
        out[flow] = (await _penerima(db, f"sales_returns:{doc['id']}"), n["title"])
    roles, title = out["qc2"]
    assert "finance" in roles and not roles & {"warehouse", "warehouse_admin"}, roles
    assert title == "Giliran Anda — Proses uang pelanggan retur: RJ/RQC10/qc2", title
    roles, title = out[""]
    assert "warehouse" in roles and title.startswith("Giliran Anda — Terima barang retur & mulai inspeksi"), (roles, title)
    # peta qc2 per status (spec §5.2): putusan · uang · selesai (pemilik) · ditolak (pemilik, kembalikan barang)
    q2 = {"flow": "qc2"}
    harap = {"pending_approval": (("sales_return", "approve"), "Putuskan boleh retur", False),
             "approved": (("sales_return", "post"), "Proses uang pelanggan retur", False),
             "credit_settled": (None, "Uang retur pelanggan selesai", True),
             "settled": (None, "Uang retur pelanggan selesai", True),
             "rejected": (None, "Retur ditolak — kembalikan barang ke pelanggan", True)}
    for status, (izin, judul, pemilik) in harap.items():
        rule = tns.rule_for("sales_returns", {**q2, "status": status})
        assert (rule.get("permission"), rule["title"], bool(rule.get("owner"))) == (izin, judul, pemilik), status
    assert tns.rule_for("sales_returns", {**q2, "status": "inspecting"}) is None   # tidak dipakai qc2
    assert tns.rule_for("sales_returns", {"status": "approved"}) is tns.TURN_MAP["sales_returns"]["approved"]
    assert tns.rule_for("sales_orders", {"status": "approved", "flow": "qc2"}) is tns.TURN_MAP["sales_orders"]["approved"]


# ═══ U5 — operator Gudang (tanpa `sales_return.view`) melihat retur qc2 menurut tahap barang, tanpa uang ═══════════
async def test_RQC10_U5_operator_lihat_qc2_tanpa_uang(klien, kepala_admin, h_sales, akun, sesi, db, dunia):
    from services import return_operator_view as opv
    s2 = dunia["rolls"]["S2"]
    rid = await retur_baru(klien, h_sales, kepala_admin, dunia, ["S2"])
    await ambil(klien, h_sales, rid, s2["roll_no"])
    await pindai(klien, kepala_admin, rid, "received", s2["roll_no"], dunia["rcm"])
    r = await proses_uang(klien, kepala_admin, rid, {s2["id"]: "store_credit"})
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (doc["status"], doc["goods_stage"], doc["credit_note_amount"] > 0) == ("credit_settled", "at_qc", True), doc
    lama = {"entity_id": KSC, "customer_name": "Toko Lama", "items": [], "created_at": "2026-12-16T03:00:00+00:00"}
    tiruan = {"lama_jalan": {**lama, "status": "approved"}, "lama_selesai": {**lama, "status": "credit_settled"},
              "qc2_di_toko": {**lama, "status": "approved", "flow": "qc2", "goods_stage": "at_customer"},
              "qc2_tuntas": {**lama, "status": "credit_settled", "flow": "qc2", "goods_stage": "done"}}
    for k, v in tiruan.items():
        await db.sales_returns.insert_one({"id": f"sr_rqc10_{k}", "number": f"RJ/RQC10/{k}", **v})
    gd = await akun("warehouse")
    assert await opv.is_operator(gd) is True
    h_gd = await sesi(gd)
    r = await klien.get("/api/sales-returns", headers=h_gd)
    assert r.status_code == 200, r.text
    ids = {x["id"] for x in r.json()["items"]}
    assert rid in ids and "sr_rqc10_lama_jalan" in ids, ids
    assert not ids & {"sr_rqc10_lama_selesai", "sr_rqc10_qc2_di_toko", "sr_rqc10_qc2_tuntas"}, ids
    item = next(x for x in r.json()["items"] if x["id"] == rid)
    assert "credit_note_amount" not in item and item["goods_stage"] == "at_qc", item
    r = await klien.get("/api/sales-returns", headers=h_gd, params={"status": "credit_settled"})
    assert {x["id"] for x in r.json()["items"]} >= {rid} and "sr_rqc10_lama_selesai" not in r.text, r.text
    c = (await klien.get("/api/sales-returns/status-counts", headers=h_gd)).json()
    assert c["credit_settled"] >= 1 and c["all"] == sum(v for k, v in c.items() if k != "all"), c
    r = await klien.get(f"/api/sales-returns/{rid}", headers=h_gd)
    assert r.status_code == 200, r.text
    det = r.json()
    assert "credit_note_amount" not in det and det["goods_stage"] == "at_qc" and det["status"] == "credit_settled", det
    assert not UANG_QC2 & set(det), sorted(det)   # keputusan uang
    assert "source_open" not in r.text and "price" not in str(det.get("items")), det
    for k in ("qc2_di_toko", "lama_selesai"):
        r = await klien.get(f"/api/sales-returns/sr_rqc10_{k}", headers=h_gd)
        assert r.status_code == 403, (k, r.text)
    r = await klien.get(f"/api/sales-returns/{rid}", headers=kepala_admin)   # pemegang `view`: tidak tersentuh
    assert r.status_code == 200 and r.json()["credit_note_amount"] == doc["credit_note_amount"], r.text
    # pembalikan penyelesaian (P14): rencana lama disalin ke `settlements_reversed` — tetap tidak terbaca operator
    r = await balik(klien, kepala_admin, rid)
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert doc["status"] == "approved" and "source_open" in str(doc["settlements_reversed"]), doc.get("settlements_reversed")
    for url in (f"/api/sales-returns/{rid}", "/api/sales-returns"):
        r = await klien.get(url, headers=h_gd)
        assert r.status_code == 200 and rid in r.text, r.text
        for kata in ("settlements_reversed", "source_open", "outcome", "ongkir", "credit_note_amount"):
            assert kata not in r.text, (url, kata)


# ═══ U6 — antrean qc2 mengikuti tabel izin `desk_queue_access` (gagal-tertutup, pintu meja tetap) ═════════════════
async def test_RQC10_U6_izin_antrean(klien, akun, sesi, peran_tanpa_acuan):
    from services import desk_queue_access as dqa
    rid = await peran_tanpa_acuan({"sales_return": ["view", "approve"], "tax_invoice": ["create"]},
                                  label="RQC10 Tanpa Post")
    r = await klien.get("/api/finance/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text
    assert not {q["id"] for q in r.json()["queues"]} & set(FINANCE_QC2), r.json()["queues"]
    rid = await peran_tanpa_acuan({"sales_return": ["view", "post"]}, label="RQC10 Proses Uang")
    r = await klien.get("/api/finance/desk", headers=await sesi(await akun(rid)))
    assert r.status_code == 200, r.text   # `post` = salah satu pintu Meja Keuangan (M43 b)
    assert sorted(q["id"] for q in r.json()["queues"]) == sorted(FINANCE_QC2), r.json()["queues"]
    # izin kerja tanpa izin baca layar tujuan = baris yang 403 → antrean tidak dikirim (editor peran menyiratkan `view` dari
    # aksi apa pun, jadi kasus ini hanya bisa terjadi lewat matriks mentah — diperiksa di tabel)
    for q in FINANCE_QC2:
        assert dqa.boleh_antrean("finance", q, {"sales_return": ["post"]}) is False, q
        assert dqa.boleh_antrean("finance", q, {"sales_return": ["view", "post"]}) is True, q
    for q in GUDANG_QC2:   # baris membuka detail retur: `wms.scan` = izin baca operator; `update` butuh `view`
        assert dqa.boleh_antrean("warehouse_admin", q, {"wms": ["view"], "sales_return": ["update"]}) is False, q
        assert dqa.boleh_antrean("warehouse_admin", q, {"wms": ["view"], "sales_return": ["view", "update"]}) is True, q
        assert dqa.boleh_antrean("warehouse_admin", q, {"wms": ["view", "scan"]}) is True, q
    assert ("sales_return", "post") in dqa.pintu("finance")
    assert dqa.pintu("warehouse_admin") == [("wms", "view")]   # pintu Meja Gudang tidak berubah
    for izin, harap in (({"wms": ["view"]}, set()), ({"wms": ["view", "scan"]}, set(GUDANG_QC2)),
                        ({"wms": ["view"], "sales_return": ["update"]}, set(GUDANG_QC2))):   # editor: + `view`
        rid = await peran_tanpa_acuan(izin, label=f"RQC10 Gudang {uuid.uuid4().hex[:4]}")
        r = await klien.get("/api/warehouse-admin/desk", headers=await sesi(await akun(rid)))
        assert r.status_code == 200, r.text
        assert {q["id"] for q in r.json()["queues"]} & set(GUDANG_QC2) == harap, (izin, r.json()["queues"])
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, str(root / "scripts/guardrails/verify_desk_targets.py")],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout[-2000:]


# ═══ U7 — Meja Gudang: retur ditolak sesudah barang diambil → "kembalikan ke pelanggan" sampai pindai dikembalikan ══
async def test_RQC10_U7_meja_gudang_kembalikan(klien, kepala_admin, h_sales, db, dunia):
    s3 = dunia["rolls"]["S3"]
    rid = await retur_baru(klien, h_sales, kepala_admin, dunia, ["S3"])
    await ambil(klien, h_sales, rid, s3["roll_no"])
    url = "/api/warehouse-admin/desk"
    assert not baris(await antrean(klien, kepala_admin, url, "retur_qc2_kembalikan"), rid)   # belum ditolak
    r = await klien.post(f"/api/sales-returns/{rid}/reject", headers=kepala_admin, json={"notes": "bukan cacat pabrik"})
    assert r.status_code == 200 and r.json()["status"] == "rejected", r.text
    q = await antrean(klien, kepala_admin, url, "retur_qc2_kembalikan")
    assert q["label"] == "Retur ditolak — kembalikan barang ke pelanggan", q
    [row] = baris(q, rid)
    assert "1 roll" in row["subtitle"] and row["badge"] == "ditolak", row
    assert not baris(await antrean(klien, kepala_admin, url, "retur_qc2_menunggu_kiriman"), rid)   # tidak dikirim ke RCM
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/return-to-customer", headers=kepala_admin,
                         json={"codes": [s3["roll_no"]], "note": "retur ditolak, kain diantar balik ke toko"})
    assert r.status_code == 200, r.text
    assert not baris(await antrean(klien, kepala_admin, url, "retur_qc2_kembalikan"), rid)


# ═══ U8 — Meja Admin Sales: qc2 `approved` bukan "proses dokumen"; ambil sebagian roll → baris Gudang bisa dibuka ═════
async def test_RQC10_U8_admin_sales_dan_ambil_sebagian(klien, kepala_admin, h_sales, akun, sesi, db, dunia):
    s4, s5 = dunia["rolls"]["S4"], dunia["rolls"]["S5"]
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": "S4"}, {"kode": "S5"}])
    rid = ret["id"]
    url_sa = "/api/sales-admin/desk"
    assert baris(await antrean(klien, kepala_admin, url_sa, "retur"), rid)   # menunggu putusan: tetap di antrean lama
    await setujui(klien, kepala_admin, rid)
    assert not baris(await antrean(klien, kepala_admin, url_sa, "retur"), rid)   # disetujui = menunggu Finance
    await ambil(klien, h_sales, rid, s4["roll_no"])   # S5 masih di pelanggan
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (doc["goods_stage"], doc["goods_counts"]) == ("at_customer", {"with_holder": 1, "at_customer": 1}), doc
    gd = await akun("warehouse")
    h_gd = await sesi(gd)
    [row] = baris(await antrean(klien, h_gd, "/api/warehouse-admin/desk", "retur_qc2_menunggu_kiriman"), rid)
    assert "1 roll menunggu kiriman" in row["subtitle"], row
    r = await klien.get("/api/sales-returns", headers=h_gd)
    assert r.status_code == 200 and rid in {x["id"] for x in r.json()["items"]}, r.text
    r = await klien.get(f"/api/sales-returns/{rid}", headers=h_gd)
    assert r.status_code == 200 and r.json()["goods_counts"] == {"with_holder": 1, "at_customer": 1}, r.text
    assert s5["id"] in r.text   # roll yang masih di pelanggan tetap terlihat (klaim retur)


# ═══ U9 — "Kembalikan" disaring di DB (retur lama yang tuntas tidak memakan batas); roll Diskon dipegang KN ═════════
async def test_RQC10_U9_kembalikan_diskon_di_db(klien, kepala_admin, h_sales, akun, sesi, db, dunia, monkeypatch):
    from services import return_qc2_desk as rqd
    # PP-05 — antreannya dibaca utuh, tidak lagi dibatasi 500; yang tuntas tetap harus tersaring di basis data, bukan sesudah dibaca
    terbaca, asli = [], rqd.rolls_to_return
    monkeypatch.setattr(rqd, "rolls_to_return", lambda r: (terbaca.append(r["id"]), asli(r))[1])
    s6 = dunia["rolls"]["S6"]
    for i in range(3):   # retur qc2 lama yang tuntas & lebih tua: cocok dengan saringan longgar, bukan pekerjaan
        await db.sales_returns.insert_one({
            "id": f"sr_rqc10_tua{i}", "number": f"RJ/RQC10/tua{i}", "flow": "qc2", "entity_id": KSC,
            "status": "credit_settled" if i else "rejected", "customer_name": "Toko Tua", "goods_stage": "done",
            "goods_counts": {"done": 1}, "goods_return_pending": 0, "roll_outcomes": {"x": {"outcome": "store_credit"}},
            "roll_locations": {"x": {"stage": "received", "is_qc_area": True}}, "items": [{"roll_ids": ["x"]}],
            "created_at": f"2026-01-0{i + 1}T00:00:00+00:00", "updated_at": f"2026-01-0{i + 1}T00:00:00+00:00"})
    rid = await retur_baru(klien, h_sales, kepala_admin, dunia, ["S6"])
    await ambil(klien, h_sales, rid, s6["roll_no"])
    foto = ((await db.sales_returns.find_one({"id": rid}, {"_id": 0})).get("attachments") or [{}])[0].get("id") or "foto"
    r = await klien.post(f"/api/sales-returns/{rid}/compensation", headers=kepala_admin, json={
        "lines": [{"kind": "discount", "product_id": dunia["produk"], "qty": 20, "amount": 100_000,
                   "evidence_ids": [foto]}], "note": "diskon dari foto, kain tetap di toko"})
    assert r.status_code == 200, r.text
    r = await proses_uang(klien, kepala_admin, rid, {s6["id"]: "discount"}, payout="store_credit")
    assert r.status_code == 200, r.text
    doc = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert (doc["status"], doc["goods_stage"], doc["goods_return_pending"]) == ("nego_settled", "not_returning", 1), doc
    url = "/api/warehouse-admin/desk"
    q = await antrean(klien, kepala_admin, url, "retur_qc2_kembalikan")
    [row] = baris(q, rid)
    assert row["badge"] == "roll diskon" and not [x for x in q["rows"] if x["ref_id"].startswith("sr_rqc10_tua")], q
    assert rid in terbaca and not [x for x in terbaca if x.startswith("sr_rqc10_tua")], terbaca
    h_gd = await sesi(await akun("warehouse"))
    r = await klien.get("/api/sales-returns", headers=h_gd)
    assert r.status_code == 200 and rid in {x["id"] for x in r.json()["items"]}, r.text
    r = await klien.get(f"/api/sales-returns/{rid}", headers=h_gd)
    assert r.status_code == 200 and r.json()["goods_return_pending"] == 1 and "discount" not in r.text, r.text
    r = await klien.post(f"/api/sales-returns/{rid}/qc2/return-to-customer", headers=kepala_admin,
                         json={"codes": [s6["roll_no"]], "note": "diskon — kain diantar balik ke toko"})
    assert r.status_code == 200, r.text
    assert (await db.sales_returns.find_one({"id": rid}, {"_id": 0}))["goods_return_pending"] == 0
    assert not baris(await antrean(klien, kepala_admin, url, "retur_qc2_kembalikan"), rid)
    assert (await klien.get(f"/api/sales-returns/{rid}", headers=h_gd)).status_code == 403   # tuntas: bukan pekerjaan
    # INV-RQC-01 (+ `goods_return_pending`) pada semua retur sungguhan modul ini (dokumen tiruan `RJ/RQC10/…` dilewati)
    assert [v for v in await vdi().inv_rqc_01(db) if not v.startswith("RJ/RQC10/")] == []
