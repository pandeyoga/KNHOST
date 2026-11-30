"""G4-B T3 (keputusan pemilik D6, 29 Nov: "SO dengan langkah harga khusus muncul di dua antrean Meja Saya ('SO menunggu
ACC' & 'Harga khusus') — disatukan? Ya, tampil di satu tempat").

Satu tempat = baris SO di "SO menunggu ACC" (dialog SO menyebut jenis langkahnya, termasuk Harga Khusus; memutus di sana
juga memutus permintaan harga khusus). Permintaan harga khusus PER PESANAN yang langkahnya ada di baris SO yang SAMA-SAMA
tampil bagi pelaku tidak digandakan di antrean "Harga khusus". Tetap di "Harga khusus": harga langganan (tanpa pesanan),
harga khusus untuk pesanan yang tidak menunggu ACC, pelaku yang tidak melihat "SO menunggu ACC" (izin), dan pelaku yang
hanya bisa memutusnya lewat pintu harga khusus (tidak lewat langkah SO) — supaya tidak ada keputusan yang kehilangan
tempat.

Fixture: SO `waiting_approval` + `pending_approvals` disisipkan langsung (pola `test_MEJA_G3_baris_persetujuan.py`),
permintaan harga khusus `price_approvals` disisipkan langsung; Aturan Persetujuan per jenis lewat baris kebijakan (fixture).

    python -m pytest backend/tests_mem/test_G4B_T3_satu_antrean.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _antrean(desk_json, qid):
    return next((q for q in desk_json["queues"] if q["id"] == qid), None)


def _ref(q):
    return {r["ref_id"] for r in (q or {}).get("rows") or []}


async def _aturan(db, kind: str, roles):
    from services import approval_policy_service as aps
    rid = f"g4b3_{kind.replace('.', '_')}_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row(kind, KSC, 1, list(roles), setara=False), "id": rid, "version": 1})
    return rid


async def _harga(db, *, so_id: str = "", status: str = "pending") -> str:
    pid = f"pra_g4b3_{uuid.uuid4().hex[:8]}"
    t = now_iso()
    await db.price_approvals.insert_one({
        "id": pid, "status": status, "entity_id": KSC, "so_id": so_id, "customer_name": "Toko Satu Tempat",
        "product_name": "Katun G4B", "normal_price": 100_000, "requested_price": 90_000, "unit": "yard",
        "requested_by_id": "usr_sales_lain", "requested_by_name": "Sari", "created_at": t, "updated_at": t})
    return pid


async def _so(db, status: str, harga_ids=(), lain=()) -> str:
    sid = f"so_g4b3_{uuid.uuid4().hex[:8]}"
    t = now_iso()
    entri = [{"id": f"apr_{h}", "type": "special_price", "ref_id": h, "amount": 90_000, "status": "pending",
              "requested_at": t, "requested_by": "Sari", "requested_by_id": "usr_sales_lain"} for h in harga_ids]
    entri += [{"status": "pending", "requested_at": t, "requested_by": "Sari", **e} for e in lain]
    await db.sales_orders.insert_one({
        "id": sid, "number": f"SO-G4B3-{sid[-4:]}", "status": status, "entity_id": KSC, "grand_total": 5_000_000,
        "customer_name": "Toko Satu Tempat", "created_at": t, "updated_at": t, "items": [], "pending_approvals": entri})
    return sid


@pytest.fixture(scope="module")
async def data(db):
    """SO A menunggu ACC dengan langkah harga khusus HA; harga langganan HL; harga khusus HD untuk SO B yang masih draf."""
    ha, hl = await _harga(db), await _harga(db)
    so_a = await _so(db, "waiting_approval", (ha,))
    await db.price_approvals.update_one({"id": ha}, {"$set": {"so_id": so_a}})
    hd = await _harga(db)
    so_b = await _so(db, "draft", (hd,))
    await db.price_approvals.update_one({"id": hd}, {"$set": {"so_id": so_b}})
    return {"ha": ha, "hl": hl, "hd": hd, "so_a": so_a, "so_b": so_b}


async def _meja(klien, h) -> dict:
    r = await klien.get("/api/desks/me", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ── U1 — Manajer: SO berlangkah harga khusus hanya di "SO menunggu ACC"; langganan & SO draf tetap di "Harga khusus" ──
async def test_G4B_T3_U1_manajer_satu_tempat(klien, db, akun, sesi, data):
    aturan = [await _aturan(db, "sales_order.harga_khusus", ["manager"]), await _aturan(db, "price", ["manager"])]
    try:
        m = await _meja(klien, await sesi(await akun("manager")))
        so_acc, hk = _antrean(m, "so_acc"), _antrean(m, "harga_khusus")
        assert data["so_a"] in _ref(so_acc)
        baris = next(r for r in so_acc["rows"] if r["ref_id"] == data["so_a"])
        assert (baris["approval_id"], baris["approval_type"], baris["can_decide"]) == (
            f"apr_{data['ha']}", "special_price", True), baris
        assert data["ha"] not in _ref(hk), _ref(hk)
        assert {data["hl"], data["hd"]} <= _ref(hk)
        assert hk["count"] == len(hk["rows"])   # hitungan antrean ikut (tanpa baris ganda)
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


# ── U2 — pelaku tanpa "SO menunggu ACC" (tanpa izin pesanan) tetap melihat harga khusus per pesanan ─────────────────
async def test_G4B_T3_U2_tanpa_antrean_so_tetap_di_harga_khusus(klien, db, akun, sesi, peran_tanpa_acuan, data):
    rid = await peran_tanpa_acuan({"price_approval": ["view", "approve"], "nominal": ["harga_jual"]},
                                  label="Pemutus Harga Saja G4B")
    aturan = [await _aturan(db, "price", [rid])]
    try:
        m = await _meja(klien, await sesi(await akun(rid)))
        assert _antrean(m, "so_acc") is None
        hk = _antrean(m, "harga_khusus")
        assert data["ha"] in _ref(hk) and next(r for r in hk["rows"] if r["ref_id"] == data["ha"])["can_decide"] is True
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


# ── U3 — pelaku yang hanya bisa memutus lewat pintu harga khusus (bukan langkah SO) tetap mendapat barisnya ───────────
async def test_G4B_T3_U3_hanya_bisa_lewat_pintu_harga(klien, db, akun, sesi, peran_tanpa_acuan, data):
    rid = await peran_tanpa_acuan({"order": ["view", "approve"], "price_approval": ["view", "approve"],
                                   "nominal": ["harga_jual"]}, label="Pemutus Harga Bukan SO G4B")
    aturan = [await _aturan(db, "sales_order.harga_khusus", ["manager"]), await _aturan(db, "price", [rid])]
    try:
        m = await _meja(klien, await sesi(await akun(rid)))
        so_acc, hk = _antrean(m, "so_acc"), _antrean(m, "harga_khusus")
        assert data["so_a"] in _ref(so_acc)
        assert next(r for r in so_acc["rows"] if r["ref_id"] == data["so_a"])["can_decide"] is False
        assert data["ha"] in _ref(hk) and next(r for r in hk["rows"] if r["ref_id"] == data["ha"])["can_decide"] is True
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


# ── U4 — tata letak rakit (peran tanpa kategori) yang bisa memutus lewat langkah SO: satu tempat juga ───────────────
async def test_G4B_T3_U4_rakit_satu_tempat(klien, db, akun, sesi, peran_tanpa_acuan, data):
    rid = await peran_tanpa_acuan({"order": ["view", "approve"], "price_approval": ["view", "approve"],
                                   "nominal": ["harga_jual"]}, label="Pemutus SO Harga G4B")
    aturan = [await _aturan(db, "sales_order.harga_khusus", [rid]), await _aturan(db, "price", [rid])]
    try:
        m = await _meja(klien, await sesi(await akun(rid)))
        assert m["role"] == "rakit"
        assert data["so_a"] in _ref(_antrean(m, "so_acc"))
        assert data["ha"] not in _ref(_antrean(m, "harga_khusus"))
    finally:
        await db.approval_policies.delete_many({"id": {"$in": aturan}})


# ── U5 — pemanggil lama `manager_queues` tanpa tanda satukan tidak berubah (dua antrean apa adanya) ─────────────────
async def test_G4B_T3_U5_pembangun_lama_tanpa_satukan(db, akun, data):
    from services.role_desk_service import manager_queues
    qs = {q["id"]: q for q in await manager_queues({"entity_id": KSC}, [KSC], actor=await akun("manager"))}
    assert data["ha"] in _ref(qs["harga_khusus"])
