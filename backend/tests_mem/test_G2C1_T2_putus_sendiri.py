"""G2-C1 T2 — satu pintu "putus sendiri": izin per aksi menggantikan nama peran Admin + aturan jumlah pemegang izin.

Keputusan pemilik (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- M7 (b): hak menyetujui buatan sendiri = izin per aksi (bawaan Admin, bisa diberikan ke peran lain).
- O0-1: ≥ 2 pemegang izin setuju di PT → wajib orang kedua; hanya 1 → ia boleh menyetujui sendiri, tercatat.
Rencana: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md` Tugas 2.

Fixture: peran uji `02_STANDAR.md` §6 (Tanpa Acuan, Manajer Kosong) lewat `POST /api/access/roles`; PO disisipkan langsung
berstatus menunggu (fixture); Aturan Persetujuan PO PT `ent_ksc` = "semua pemegang izin" lewat API (supaya peran tanpa
acuan bisa memutus jenjangnya). "Satu-satunya pemegang izin" dibuat dengan menonaktifkan sementara akun lain yang
memegang izin memutus aksi itu (fixture), lalu dipulihkan.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio


def pesan(label: str) -> str:
    return (f"{label} harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. "
            "Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang.")


async def atur(key, value, ent="ent_ksc"):
    if ent:
        await resolver.set_value(key, value, scope_type="entity", scope_id=ent, reason="uji G2-C1", actor="uji")
    else:
        await resolver.set_value(key, value, scope_type="global", reason="uji G2-C1", actor="uji")


async def cabut(key, ent="ent_ksc"):
    if ent:
        await resolver.clear_layer(key, scope_type="entity", scope_id=ent, actor="uji", reason="uji G2-C1")
    else:
        e = __import__("config_registry").require(key)
        await resolver.set_value(key, e["default"], scope_type="global", reason="uji G2-C1 pulihkan", actor="uji")


@asynccontextmanager
async def sendirian(db, aksi, kecuali_id):
    """Fixture: akun aktif lain yang memegang izin memutus `aksi` dinonaktifkan sementara, lalu dipulihkan."""
    from config_catalog_kontrol import izin_putus
    from dependencies import permission_matrix
    m = await permission_matrix()
    roles = [r for r, p in m.items() if any(a in ((p or {}).get(res) or []) for res, a in izin_putus(aksi))]
    rows = await db.users.find({"role": {"$in": roles}, "status": "active", "id": {"$ne": kecuali_id}},
                               {"_id": 0, "id": 1}).to_list(5000)
    ids = [x["id"] for x in rows]
    await db.users.update_many({"id": {"$in": ids}}, {"$set": {"status": "nonaktif_uji"}})
    try:
        yield ids
    finally:
        await db.users.update_many({"id": {"$in": ids}}, {"$set": {"status": "active"}})


async def _po(db, ent, pembuat, total=1000000):
    po = {"id": f"po_g2c1_{uuid.uuid4().hex[:8]}", "po_number": f"PO-G2C1-{uuid.uuid4().hex[:12]}", "entity_id": ent,
          "status": "waiting_approval", "approval_status": "pending", "required_approval_role": "manager",
          "approval_chain": [{"level": 1, "label": "Manager", "required_role": "manager", "status": "pending",
                              "approved_by": "", "approved_by_id": "", "approved_at": ""}],
          "approval_level_current": 1, "created_by": pembuat["name"], "created_by_id": pembuat["id"],
          "supplier_id": "", "supplier_name": "Pemasok Uji", "items": [], "total_amount": total,
          "grand_total": total, "timeline": [], "created_at": now_iso(), "updated_at": now_iso()}
    await db.purchase_orders.insert_one(dict(po))
    return po


@pytest.fixture(scope="module")
async def kebijakan_po_semua(klien, kepala_admin):
    r = await klien.put("/api/approval-policies/purchase_order", headers=kepala_admin, json={
        "entity_id": "ent_ksc", "expected_version": 0, "reason": "uji G2-C1 — semua pemegang izin",
        "levels": [{"level": 1, "tiers": [{"min_amount": 0, "any_holder": True}]}]})
    assert r.status_code == 200, r.text
    yield
    await klien.delete("/api/approval-policies/purchase_order", headers=kepala_admin,
                       params={"entity_id": "ent_ksc", "reason": "uji G2-C1 selesai"})


@pytest.fixture(scope="module")
async def pembeli(akun, sesi, peran_tanpa_acuan):
    """Dua peran Tanpa Acuan berizin setujui PO: satu dengan izin putus sendiri PO, satu tanpa."""
    rid_izin = await peran_tanpa_acuan({"purchase_order": ["view", "approve", "reject"],
                                        "putus_sendiri": ["setujui_po"]}, label="Pembeli Putus Sendiri G2C1")
    rid_biasa = await peran_tanpa_acuan({"purchase_order": ["view", "approve", "reject"]}, label="Pembeli Biasa G2C1")
    a = await akun(rid_izin, entitas=("ent_ksc", "ent_kanda"))
    b = await akun(rid_biasa, entitas=("ent_ksc", "ent_kanda"))
    return {"izin": a, "biasa": b, "h_izin": await sesi(a), "h_biasa": await sesi(b)}


# ── U1/U2 — alur HTTP nyata: setujui PO buatan sendiri ─────────────────────────────────────────────────────────────
async def test_G2C1_T2_U1_tanpa_acuan_berizin_putus_sendiri_setujui_po_sendiri(klien, db, pembeli,
                                                                              kebijakan_po_semua):
    from services.dual_control import OUTCOME_IZIN
    po = await _po(db, "ent_ksc", pembeli["izin"])
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=pembeli["h_izin"])
    assert r.status_code == 200, r.text
    log = await db.approval_matrix_log.find({"doc_id": po["id"], "stage": "setujui_po"}, {"_id": 0}).to_list(10)
    assert [(x["outcome"], x["action"], x["actor_id"], x["reasons"]) for x in log] == [
        (OUTCOME_IZIN, "approve", pembeli["izin"]["id"], ["izin_putus_sendiri"])]
    assert "memegang izin memutuskan dokumen sendiri" in log[0]["note"]


async def test_G2C1_T2_U2_tanpa_izin_putus_sendiri_ditolak_karena_ada_pemegang_lain(klien, db, pembeli,
                                                                                   kebijakan_po_semua):
    po = await _po(db, "ent_ksc", pembeli["biasa"])
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=pembeli["h_biasa"])
    assert (r.status_code, r.json().get("detail")) == (403, pesan("Persetujuan PO")), r.text
    # orang kedua (pemegang izin lain) memutus → lolos tanpa jejak putus sendiri
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=pembeli["h_izin"])
    assert r.status_code == 200, r.text
    assert await db.approval_matrix_log.count_documents({"doc_id": po["id"], "outcome": {"$regex": "^diputuskan"}}) == 0


# ── U3 — tolak sendiri tercatat sebagai tolak ─────────────────────────────────────────────────────────────────────
async def test_G2C1_T2_U3_tolak_sendiri_tercatat_tindakan_sebenarnya(db, pembeli):
    from services.dual_control import OUTCOME_IZIN, tolak_bila_pelaku_sama
    u = pembeli["izin"]
    dok = {"id": f"po_g2c1_{uuid.uuid4().hex[:6]}", "entity_id": "ent_ksc", "created_by_id": u["id"]}
    hasil = await tolak_bila_pelaku_sama("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]], tindakan="reject")
    assert hasil == {"dua_orang": True, "sendiri": True, "admin_sendiri": True}
    log = await db.approval_matrix_log.find_one({"doc_id": dok["id"]}, {"_id": 0})
    assert (log["outcome"], log["action"]) == (OUTCOME_IZIN, "reject")
    assert log["note"].startswith(f"{u['name']} menolak sendiri “Persetujuan PO”")


# ── U4/U5 — satu-satunya pemegang izin (O0-1) ────────────────────────────────────────────────────────────────────
async def test_G2C1_T2_U4_satu_satunya_pemegang_izin_boleh_sendiri(db, akun, peran_tanpa_acuan):
    from services.dual_control import OUTCOME_SATU, pemegang_lain, periksa, tolak_bila_pelaku_sama
    rid = await peran_tanpa_acuan({"purchase_order": ["view", "approve"]}, label="Pembeli Tunggal G2C1")
    u = await akun(rid, entitas=("ent_ksc", "ent_kanda"))
    dok = {"id": f"po_g2c1_{uuid.uuid4().hex[:6]}", "entity_id": "ent_ksc", "created_by_id": u["id"]}
    # Persetujuan PO bawaan "harus dua orang"; Admin, Manajer, Finance seed memegang `purchase_order.approve` di ent_ksc
    # → ditolak (tanpa izin putus sendiri)
    assert await pemegang_lain("setujui_po", "ent_ksc", u) >= 2
    res = await periksa("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]])
    assert (res["dua_orang"], res["ditolak"]) == (True, True)
    async with sendirian(db, "setujui_po", u["id"]):
        assert await pemegang_lain("setujui_po", "ent_ksc", u) == 0
        res = await periksa("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]])
        assert (res["ditolak"], res["admin_sendiri"], res["alasan_sendiri"]) == (False, True, "satu_pemegang")
        await tolak_bila_pelaku_sama("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]])
    log = await db.approval_matrix_log.find_one({"doc_id": dok["id"]}, {"_id": 0})
    assert (log["outcome"], log["reasons"]) == (OUTCOME_SATU, ["satu_pemegang"])
    assert "satu-satunya pemegang izin memutus di PT ini" in log["note"]


async def test_G2C1_T2_U5_sakelar_satu_pemegang_per_pt(db, akun, peran_tanpa_acuan):
    from services.dual_control import periksa
    rid = await peran_tanpa_acuan({"purchase_order": ["view", "approve"]}, label="Pembeli Tunggal 2 G2C1")
    u = await akun(rid, entitas=("ent_ksc", "ent_kanda"))
    await atur("kontrol.satu_pemegang_boleh_sendiri", False, "ent_ksc")
    try:
        async with sendirian(db, "setujui_po", u["id"]):
            ksc = await periksa("setujui_po", {"entity_id": "ent_ksc"}, u, "ent_ksc", pengaju=[u["id"]])
            kanda = await periksa("setujui_po", {"entity_id": "ent_kanda"}, u, "ent_kanda", pengaju=[u["id"]])
        assert ksc["ditolak"] is True and ksc["pesan"] == pesan("Persetujuan PO")
        assert (kanda["ditolak"], kanda["alasan_sendiri"]) == (False, "satu_pemegang")   # PT lain tidak ikut berubah
    finally:
        await cabut("kontrol.satu_pemegang_boleh_sendiri", "ent_ksc")


async def test_G2C1_T2_U5b_pemegang_dihitung_per_pt(db, akun, peran_tanpa_acuan):
    # Pemegang izin yang hanya ditugaskan di ent_kanda tidak dihitung di ent_ksc.
    from services.dual_control import pemegang_lain
    rid = await peran_tanpa_acuan({"cash": ["view", "approve"]}, label="Kasir PT G2C1")
    u = await akun(rid, entitas=("ent_ksc",))
    lain = await akun(rid, entitas=("ent_kanda",))
    async with sendirian(db, "kas_keluar_manual", u["id"]):
        await db.users.update_one({"id": lain["id"]}, {"$set": {"status": "active"}})
        assert await pemegang_lain("kas_keluar_manual", "ent_ksc", u) == 0
        assert await pemegang_lain("kas_keluar_manual", "ent_kanda", u) == 1


# ── U6–U8 — daftar selalu-dua-orang, sakelar izin, titik tanpa pengecualian ──────────────────────────────────────
async def test_G2C1_T2_U6_aksi_selalu_dua_orang_menutup_kedua_jalan(db, akun, peran_tanpa_acuan):
    from services.dual_control import periksa
    rid = await peran_tanpa_acuan({"accounting": ["view", "manage"], "putus_sendiri": ["pindah_saldo_kas"]},
                                  label="Akuntan Putus Sendiri G2C1")
    u = await akun(rid)
    dok = {"entity_id": "ent_ksc"}
    res = await periksa("pindah_saldo_kas", dok, u, "ent_ksc", pengaju=[u["id"]])
    assert (res["ditolak"], res["alasan_sendiri"]) == (True, "")            # izin ada, tetapi aksi selalu dua orang
    async with sendirian(db, "pindah_saldo_kas", u["id"]):
        res = await periksa("pindah_saldo_kas", dok, u, "ent_ksc", pengaju=[u["id"]])
    assert res["ditolak"] is True                                           # satu-satunya pemegang pun tidak
    await atur("kontrol.admin_tetap_dua_orang", [], "ent_ksc")
    try:
        res = await periksa("pindah_saldo_kas", dok, u, "ent_ksc", pengaju=[u["id"]])
        assert (res["ditolak"], res["alasan_sendiri"]) == (False, "izin_putus_sendiri")
    finally:
        await cabut("kontrol.admin_tetap_dua_orang", "ent_ksc")


async def test_G2C1_T2_U7_sakelar_izin_putus_sendiri_mati(db, pembeli):
    from services.dual_control import periksa
    u = pembeli["izin"]
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    await atur("kontrol.admin_boleh_sendiri", False, "ent_ksc")
    try:
        for aktor in (u, adm):
            res = await periksa("setujui_po", {"entity_id": "ent_ksc"}, aktor, "ent_ksc", pengaju=[aktor["id"]])
            assert res["ditolak"] is True, aktor["role"]
        res = await periksa("setujui_po", {"entity_id": "ent_kanda"}, u, "ent_kanda", pengaju=[u["id"]])
        assert res["alasan_sendiri"] == "izin_putus_sendiri"                # PT lain tetap
    finally:
        await cabut("kontrol.admin_boleh_sendiri", "ent_ksc")


async def test_G2C1_T2_U8_titik_tanpa_pengecualian(db, pembeli):
    from services.dual_control import tolak_bila_pelaku_sama
    u = pembeli["izin"]
    dok = {"entity_id": "ent_ksc", "created_by_id": u["id"]}
    with pytest.raises(HTTPException) as e:
        await tolak_bila_pelaku_sama("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]], kecualikan_admin=False)
    assert e.value.status_code == 403
    async with sendirian(db, "setujui_po", u["id"]):
        with pytest.raises(HTTPException):
            await tolak_bila_pelaku_sama("setujui_po", dok, u, "ent_ksc", pengaju=[u["id"]], kecualikan_admin=False)


# ── U9 — Admin tetap seperti hari ini (izin bawaan) ──────────────────────────────────────────────────────────────
async def test_G2C1_T2_U9_admin_dari_izin_bawaan(db):
    from services.dual_control import periksa, punya_izin_putus_sendiri
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    assert await punya_izin_putus_sendiri(adm, "setujui_po") is True
    res = await periksa("setujui_po", {"entity_id": "ent_ksc"}, adm, "ent_ksc", pengaju=[adm["id"]])
    assert (res["ditolak"], res["alasan_sendiri"]) == (False, "izin_putus_sendiri")


async def test_G2C1_T2_U9b_manajer_kosong_tidak_punya_izin(akun, peran_manajer_kosong):
    from services.dual_control import periksa, punya_izin_putus_sendiri
    u = await akun(await peran_manajer_kosong())
    assert await punya_izin_putus_sendiri(u, "setujui_po") is False
    res = await periksa("setujui_po", {"entity_id": "ent_ksc"}, u, "ent_ksc", pengaju=[u["id"]])
    assert res["ditolak"] is True


# ── U10 — layar bertanya ke server (tanpa rute baru) ─────────────────────────────────────────────────────────────
async def test_G2C1_T2_U10_can_decide_me_menilai_kontrol(klien, pembeli, kebijakan_po_semua):
    q = {"doc_kind": "purchase_order", "entity_id": "ent_ksc", "amount": 1000000, "kontrol": "setujui_po"}
    r = await klien.get("/api/approval-policies/can-decide/me", headers=pembeli["h_izin"],
                        params={**q, "pengaju_id": pembeli["izin"]["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["allowed"] is True
    assert {k: r.json()["kontrol"][k] for k in ("sendiri", "ditolak", "alasan_sendiri")} == {
        "sendiri": True, "ditolak": False, "alasan_sendiri": "izin_putus_sendiri"}
    r = await klien.get("/api/approval-policies/can-decide/me", headers=pembeli["h_biasa"],
                        params={**q, "pengaju_id": pembeli["biasa"]["id"]})
    assert r.json()["kontrol"]["ditolak"] is True and r.json()["kontrol"]["pesan"] == pesan("Persetujuan PO")
    r = await klien.get("/api/approval-policies/can-decide/me", headers=pembeli["h_biasa"],
                        params={**q, "pengaju_id": "usr_orang_lain"})
    assert r.json()["kontrol"]["sendiri"] is False and r.json()["kontrol"]["ditolak"] is False
    r = await klien.get("/api/approval-policies/can-decide/me", headers=pembeli["h_biasa"],
                        params={**q, "kontrol": "aksi_palsu"})
    assert r.status_code == 400, r.text
    r = await klien.get("/api/approval-policies/can-decide/me", headers=pembeli["h_biasa"],
                        params={"doc_kind": "purchase_order", "entity_id": "ent_ksc"})
    assert "kontrol" not in r.json()                                         # tanpa parameter = jawaban lama


# ── U11 — tab Kontrol dua orang memuat sakelar baru ──────────────────────────────────────────────────────────────
async def test_G2C1_T2_U11_aturan_memuat_satu_pemegang(klien, kepala_admin):
    r = await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": "ent_ksc"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["satu_pemegang_boleh_sendiri"] is True
    assert j["sumber_admin"]["satu_pemegang_boleh_sendiri"] == "default"
    import config_registry as registry
    e = registry.require("kontrol.satu_pemegang_boleh_sendiri")
    assert (e["type"], e["default"], e["scopes"], e["risk"], e["requires_reason"]) == (
        "bool", True, ["global", "entity"], "high", True)
    assert registry.require("kontrol.admin_boleh_sendiri")["label"] == "Izin memutuskan dokumen sendiri berlaku"
    assert registry.require("kontrol.admin_tetap_dua_orang")["label"] == "Aksi yang selalu dua orang"
