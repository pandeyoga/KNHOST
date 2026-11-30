"""G6-A T10 (VB-3, MK-1) — sisi server layar: daftar usulan jurnal menerima beberapa status (panel "Menunggu persetujuan"
memuat draf berulang), menu Tagihan/Jurnal Berulang ada di modul pemilik izinnya, dataset unduhan templat terdaftar dan
terklasifikasi nominal, dan kolom "draf terakhir" tidak menampilkan id teknis untuk usulan jurnal.
"""
import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def test_G6A_T10_U1_daftar_usulan_beberapa_status(klien, kepala_admin, db):
    h = {**kepala_admin, "X-Entity-Id": KSC}
    await db.journal_proposals.insert_many([
        {"id": "jprop_t10_p", "entity_id": KSC, "status": "pending", "payload": {}, "total_debit": 1.0, "proposed_at": "a"},
        {"id": "jprop_t10_d", "entity_id": KSC, "status": "draft", "payload": {}, "total_debit": 2.0, "proposed_at": "b",
         "recurring_template_id": "rtpl_t10", "period": "2026-11"},
        {"id": "jprop_t10_x", "entity_id": KSC, "status": "rejected", "payload": {}, "total_debit": 3.0, "proposed_at": "c"}])
    r = await klien.get("/api/gl/journal-proposals", headers=h, params={"status": "pending,draft"})
    assert r.status_code == 200, r.text
    ids = {x["id"] for x in r.json()["items"]}
    assert {"jprop_t10_p", "jprop_t10_d"} <= ids and "jprop_t10_x" not in ids
    r = await klien.get("/api/gl/journal-proposals", headers=h, params={"status": "pending"})
    assert {x["id"] for x in r.json()["items"]} & {"jprop_t10_d", "jprop_t10_x"} == set()


def test_G6A_T10_U2_menu_di_modul_pemilik_izin():
    from access_modules import MODULE_BY_ID
    assert "recurring-bills" in MODULE_BY_ID["vendor_biaya"]["nav"]          # expense_bill.view
    assert "recurring-journals" in MODULE_BY_ID["accounting"]["nav"]        # accounting.view


def test_G6A_T10_U3_dataset_unduhan_templat():
    import nominal_registry as nr
    from services import export_registry as er
    ds = {d["id"]: d for d in er.DATASETS} if hasattr(er, "DATASETS") else {}
    if not ds:
        for name in dir(er):
            v = getattr(er, name)
            if isinstance(v, list) and v and isinstance(v[0], dict) and "columns" in v[0]:
                ds.update({d["id"]: d for d in v})
    for did, perm, kind in (("recurring_bills", ("expense_bill", "view"), "tagihan"),
                            ("recurring_journals", ("accounting", "view"), "jurnal")):
        assert ds[did]["perm"] == perm and ds[did]["stages"] == [{"$match": {"kind": kind}}]
        assert did in nr.EKSPOR


async def test_G6A_T10_U4_draf_terakhir_jurnal_tanpa_id_teknis(db):
    from services import recurring_template_service as rts
    await db.journal_proposals.insert_one({"id": "jprop_rec_t10", "entity_id": KSC, "status": "draft",
                                           "recurring_template_id": "rtpl_t10_j", "period": "2026-12"})
    out = await rts._draf_terakhir(rts.JURNAL, ["rtpl_t10_j"])
    assert out["rtpl_t10_j"]["nomor"] == "" and out["rtpl_t10_j"]["period"] == "2026-12"
