"""G2-C (SKM-15) — keputusan hanya berhasil sekali: setujui, tolak, batal, dan kirim yang kalah cepat mendapat 409 dan tidak
menimpa keputusan orang lain.

Database tiruan tidak menguji balapan, jadi "orang lain lebih dulu" ditiru: tepat sebelum tulisan keputusan, dokumennya
dipindahkan orang lain. Dua permintaan yang sungguh bersamaan dibuktikan di MongoDB asli (laporan G2-C)."""
import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu import AKTOR_UJI

pytestmark = pytest.mark.anyio
E = "ent_ksc"


def _dok(i: str, **k):
    return {"id": i, "entity_id": E, "number": i, "created_at": now_iso(), "updated_at": now_iso(), "timeline": [], **k}


#: nama → (koleksi, isi dokumen, metode, jalur, badan, keadaan sesudah orang lain memutus)
PINTU = {
    "biaya_tolak": ("landed_cost_vouchers", dict(status="pending_approval", total_cost=1000, components=[], targets=[]),
                    "/landed-costs/{id}/reject", {"notes": "uji tolak"}, {"status": "applied"}),
    "biaya_batal": ("landed_cost_vouchers", dict(status="draft", total_cost=1000, components=[], targets=[]),
                    "/landed-costs/{id}/cancel", {"notes": "uji batal"}, {"status": "applied"}),
    "harga_setuju": ("price_approvals", dict(status="pending", customer_id="c1", product_id="p1", requested_price=1000, unit="meter",
                                             scope="standing", requested_by="orang_lain"),
                     "/price-approvals/{id}/approve", {"decision_notes": "uji setuju"}, {"status": "rejected"}),
    "harga_tolak": ("price_approvals", dict(status="pending", customer_id="c1", product_id="p1", requested_price=1000, unit="meter",
                                            scope="standing", requested_by="orang_lain"),
                    "/price-approvals/{id}/reject", {"decision_notes": "uji tolak"}, {"status": "approved"}),
    "harga_akhiri": ("price_approvals", dict(status="approved", customer_id="c1", product_id="p1", requested_price=1000, unit="meter",
                                             scope="standing", requested_by=""),
                     "/price-approvals/{id}/revoke", {"decision_notes": "uji akhiri"}, {"status": "superseded"}),
    "harga_ajukan": ("price_approvals", dict(status="draft", customer_id="c1", product_id="p1", requested_price=1000, unit="meter",
                                             scope="standing", requested_by=AKTOR_UJI["id"], attachments=[{"id": "bukti"}]),
                     "/price-approvals/{id}/submit", {}, {"status": "approved"}),
    "rfq_kirim": ("rfqs", dict(status="draft", suppliers=[{"supplier_id": "s1", "supplier_name": "P1"}], items=[]),
                  "/rfqs/{id}/send", {}, {"status": "cancelled"}),
    "rfq_batal": ("rfqs", dict(status="open", suppliers=[], items=[]),
                  "/rfqs/{id}/cancel", {"reason": "uji batal"}, {"status": "awarded"}),
    "spek_ajukan": ("md_specs", dict(status="draft", name="Uji", spec_type="woven"), "/rnd/specs/{id}/submit", {}, {"status": "rejected"}),
    "spek_tolak": ("md_specs", dict(status="review", name="Uji"), "/rnd/specs/{id}/reject", {"reason": "uji tolak"},
                   {"status": "approved"}),
    "lembur_setuju": ("hr_overtime", dict(status="pending", employee_id="e1", date="2026-12-01", hours=1),
                      "/hr/overtime/{id}/approve", {}, {"status": "rejected"}),
    "lembur_tolak": ("hr_overtime", dict(status="pending", employee_id="e1", date="2026-12-01", hours=1),
                     "/hr/overtime/{id}/reject", {"reason": "uji tolak"}, {"status": "approved"}),
    "rencana_batal": ("payment_plans", dict(status="active", lines=[], rev=0, doc_type="sales_order", doc_id="so_x"),
                      "/payment-plans/{id}/void", {"reason": "uji batal"}, {"status": "void"}),
    "aturan_bank": ("bank_match_rules", dict(status="suggested", name="Uji"), "/bank-reconciliation/rules/{id}/decide",
                    {"action": "activate"}, {"status": "rejected"}),
    "denda_terbit": ("penalties", dict(status="draft", amount=10000.0, paid_amount=0.0, payments=[]), "/penalties/{id}/issue", {},
                     {"status": "waived"}),
    "denda_bebas": ("penalties", dict(status="draft", amount=10000.0, paid_amount=0.0, payments=[]), "/penalties/{id}/waive",
                    {"reason_code": "penalty_waiver", "note": "uji bebas"}, {"status": "issued"}),
    "denda_ubah": ("penalties", dict(status="issued", amount=10000.0, paid_amount=0.0, payments=[]), "/penalties/{id}/adjust",
                   {"amount": 4000, "reason_code": "penalty_negotiation", "note": "uji ubah"}, {"status": "waived"}),
}


@pytest.fixture
def didahului(monkeypatch, db):
    """Tepat sebelum tulisan keputusan pada `koleksi`, orang lain memindahkan dokumennya ke `jadi`."""
    from services import atomic_claim, pintu_status

    def pasang(koleksi: str, i: str, jadi: dict):
        sudah = []

        async def dulu(kol):
            if kol == koleksi and not sudah:
                sudah.append(1)
                await db[koleksi].update_one({"id": i}, {"$set": jadi})
        for modul, nama in ((pintu_status, "tulis"), (pintu_status, "ambil"), (atomic_claim, "claim")):
            asli = getattr(modul, nama)

            async def bungkus(kol, *a, _asli=asli, **k):
                await dulu(kol)
                return await _asli(kol, *a, **k)
            monkeypatch.setattr(modul, nama, bungkus)
        return sudah
    return pasang


@pytest.mark.parametrize("nama", list(PINTU))
async def test_yang_kalah_409_dan_tidak_menimpa(klien, db, kepala_admin, didahului, nama):
    koleksi, isi, jalur, badan, jadi = PINTU[nama]
    i = f"uji_{nama}"
    await db[koleksi].insert_one(_dok(i, **isi))
    jurnal = await db.journal_entries.count_documents({})
    sudah = didahului(koleksi, i, jadi)
    r = await klien.post("/api" + jalur.format(id=i), json=badan, headers=kepala_admin)
    assert r.status_code == 409, (nama, r.status_code, r.text[:300])
    assert sudah, "keputusan ini belum lewat pintu bersyarat"
    assert r.json()["detail"]["code"] == "STATE_CHANGED"
    akhir = await db[koleksi].find_one({"id": i}, {"_id": 0})
    assert {k: akhir.get(k) for k in jadi} == jadi, (nama, akhir["status"])
    assert "saga_lock" not in akhir and not akhir["timeline"]
    assert await db.journal_entries.count_documents({}) == jurnal


async def test_pintu_status_hanya_dari(aplikasi, db):
    from services import pintu_status
    await db.rfqs.insert_one(_dok("rfq_syarat", status="open"))
    with pytest.raises(HTTPException) as e:
        await pintu_status.tulis("rfqs", {"id": "rfq_syarat"}, {"$set": {"status": "cancelled"}}, hanya_dari="draft")
    assert e.value.status_code == 409 and e.value.detail["current_status"] == "open"
    r = await pintu_status.tulis("rfqs", {"id": "rfq_syarat"}, {"$set": {"status": "cancelled"}}, hanya_dari=("draft", "open"))
    assert r.matched_count == 1
    # Dokumen yang sedang dipegang proses lain tidak boleh diputus di sela-selanya; pemegang kuncinya sendiri boleh.
    await db.rfqs.insert_one(_dok("rfq_kunci", status="open", saga_lock={"action": "rfq_award", "token": "t1", "at": now_iso()}))
    with pytest.raises(HTTPException) as e:
        await pintu_status.ambil("rfqs", {"id": "rfq_kunci"}, {"$set": {"status": "cancelled"}}, hanya_dari="open")
    assert e.value.detail["code"] == "SAGA_IN_PROGRESS"
    dok = await pintu_status.ambil("rfqs", {"id": "rfq_kunci", "saga_lock.token": "t1"}, {"$set": {"status": "awarded"}},
                                   hanya_dari="open")
    assert dok["status"] == "awarded"


async def test_dua_penawaran_pemasok_sama_sama_tersimpan(klien, db, kepala_admin, didahului):
    """Dulu seluruh daftar pemasok ditimpa: penawaran pemasok A yang masuk sepersekian detik lebih dulu hilang."""
    kolom = {"supplier_name": "", "lines": [], "total": 0, "status": "invited"}
    await db.rfqs.insert_one(_dok("rfq_dua", status="open", suppliers=[{"supplier_id": "A", **kolom}, {"supplier_id": "B", **kolom}],
                                  items=[{"line_id": "l1", "product_id": "p1", "quantity": 1, "unit": "meter"}]))
    didahului("rfqs", "rfq_dua", {"suppliers.0.total": 777})
    r = await klien.post("/api/rfqs/rfq_dua/quote", headers=kepala_admin, json={
        "supplier_id": "B", "lines": [{"line_id": "l1", "price": 500, "available": True}], "lead_time_days": 3})
    assert r.status_code == 200, r.text
    d = await db.rfqs.find_one({"id": "rfq_dua"}, {"_id": 0})
    assert d["suppliers"][0]["total"] == 777 and d["suppliers"][1].get("lead_time_days") == 3, d["suppliers"]


async def test_denda_dilepas_bila_jurnalnya_ditolak(klien, db, kepala_admin, paksa_jurnal_gagal):
    await db.penalties.insert_one(_dok("den_gagal", status="draft", amount=10000.0, paid_amount=0.0, payments=[]))
    async with paksa_jurnal_gagal("sisip", entity_id=E, source_type="penalty"):
        r = await klien.post("/api/penalties/den_gagal/issue", json={}, headers=kepala_admin)
        assert r.status_code >= 400
    d = await db.penalties.find_one({"id": "den_gagal"}, {"_id": 0})
    assert d["status"] == "draft" and "saga_lock" not in d
    r = await klien.post("/api/penalties/den_gagal/issue", json={}, headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "issued"


async def test_SKM15_aturan_bank_diputus_dari_status_yang_tampil(klien, db, kepala_admin):
    """Aturan boleh berpindah bolak-balik, jadi yang dibandingkan adalah status yang dilihat pemutusnya."""
    await db.bank_match_rules.insert_one(_dok("bmr_g2c_layar", status="suggested", name="Uji"))

    async def putus(action, dari):
        r = await klien.post("/api/bank-reconciliation/rules/bmr_g2c_layar/decide", headers=kepala_admin, json={"action": action, "dari": dari})
        return r.status_code, (await db.bank_match_rules.find_one({"id": "bmr_g2c_layar"}))["status"]
    assert await putus("activate", "suggested") == (200, "active")
    assert await putus("reject", "suggested") == (409, "active")   # layarnya masih menampilkan "diusulkan"
    assert await putus("reject", "active") == (200, "rejected")


def test_penjaga_menyebut_pelanggaran_dan_gagal(monkeypatch, capsys):
    """Penjaga pernah galat sendiri tepat saat menemukan pelanggaran, jadi sebabnya tidak pernah terbaca."""
    import importlib.util
    import sys
    from pathlib import Path
    jalan = Path(__file__).resolve().parents[2] / "scripts" / "guardrails"
    monkeypatch.syspath_prepend(str(jalan))
    spec = importlib.util.spec_from_file_location("verify_keputusan_sekali", jalan / "verify_keputusan_sekali.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "kumpulkan", lambda *_a: {"services/contoh_uji.py": [(12, "setujui")]})
    monkeypatch.setattr(m.rt, "load_baseline", lambda _n: {})
    monkeypatch.setattr(sys, "argv", ["verify_keputusan_sekali.py"])
    assert m.main() == 1
    assert "setujui:12" in capsys.readouterr().out
