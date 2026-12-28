"""G3-A putaran 3 — meja kerja petugas gudang mengikuti GUDANGNYA: Meja Saya, Kotak Kerja, dan Meja Gudang memuat pekerjaan
semua PT di gudang tempat ia bekerja dan tidak memuat pekerjaan gudang lain (sama dengan daftar tugas gudang).

Kode dokumen: `<jenis>_<pt>_<tempat>`; pt k = KSC (penugasan petugas), n = Kanda (bukan); tempat a = gudangnya, b = gudang
lain, x = gudangnya belum diketahui.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
A, B = "wh_g3m_a", "wh_g3m_b"
PT, TEMPAT = {"k": KSC, "n": KANDA}, {"a": A, "b": B, "x": ""}
#: yang wajib tampil untuk petugas gudang A (KSC): semua PT di gudang A, dan dokumen KSC yang gudangnya belum diketahui
DI_A = {"k_a", "n_a"}
MILIKNYA = {"k_a", "n_a", "k_x"}


@pytest.fixture(scope="module")
async def m(db, akun, sesi, klien, kepala_admin):
    from services import location_scope
    from services.config_resolver import set_value
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji meja gudang")
    location_scope.invalidate()
    await db.warehouses.insert_many([{"id": w, "name": f"Gudang {w[-1].upper()}", "code": w.upper(), "site_id": f"site_{w}", "active": True,
                                      "is_active": True, "sharing_mode": "shared", "entity_ids": []} for w in (A, B)])
    w = now_iso()
    for p, ent in PT.items():
        for t, wh in TEMPAT.items():
            k = f"{p}_{t}"
            dasar = {"entity_id": ent, "created_at": w, "updated_at": w}
            po = {**dasar, "id": f"po_{k}", "po_number": f"PO-{k}", "supplier_name": "Pemasok", "status": "pending",
                  "items": [{"quantity": 10, "unit": "meter"}], "grand_total": 1000}
            await db.purchase_orders.insert_one({**po, **({"warehouse_id": wh} if wh else {})})
            await db.sales_returns.insert_one({**dasar, "id": f"rt_{k}", "number": f"RT-{k}", "status": "approved", "customer_name": "Toko",
                                               "items": [{"roll_ids": [f"rr_{k}"]}]})
            await db.sales_returns.insert_one({
                **dasar, "id": f"rq_{k}", "number": f"RQ-{k}", "status": "approved", "flow": "qc2", "customer_name": "Toko",
                "goods_stage": "at_warehouse" if wh else "with_holder", "items": [{"roll_ids": [f"rs_{k}"]}],
                "roll_locations": {f"rs_{k}": {"stage": "received", "warehouse_id": wh} if wh else {"stage": "with_holder"}}})
            await db.inspections.insert_one({**dasar, "id": f"in_{k}", "number": f"IN-{k}", "status": "draft", "kind": "random_check",
                                             "lines": [{"roll_id": f"ri_{k}"}]})
            await db.sales_orders.insert_one({**dasar, "id": f"so_{k}", "number": f"SO-{k}", "status": "confirmed", "customer_name": "Toko",
                                              "qc_request": {"mode": "full", "status": "waiting"}})
            if not wh:
                continue
            for r, extra in (("rr", {"return_id": f"rt_{k}"}), ("rs", {"return_id": f"rq_{k}"}), ("ri", {}),
                             ("ro", {"reserved_ref": {"type": "sales_order", "id": f"so_{k}"}})):
                await db.inventory_rolls.insert_one({"id": f"{r}_{k}", "roll_no": f"{r}-{k}", "warehouse_id": wh, "owner_entity_id": ent,
                                                     "entity_id": ent, "status": "available", "length_remaining": 5, **extra})
            tugas = {**dasar, "warehouse_id": wh, "warehouse_name": wh, "customer_name": "Toko", "quantity": 5, "unit": "meter"}
            await db.wms_tasks.insert_many([
                {**tugas, "id": f"tk_{k}", "flow_type": "outbound", "status": "picking", "order_id": f"so_{k}", "order_number": f"SO-{k}"},
                {**tugas, "id": f"te_{k}", "flow_type": "outbound", "status": "escalated", "escalation": {"reason": "kurang"}},
                {**tugas, "id": f"tp_{k}", "flow_type": "outbound", "status": "created", "task_subtype": "sample_cut", "picked_qty": 0}])
            await db.shipments.insert_one({**dasar, "id": f"sj_{k}", "shipment_no": f"SJ-{k}", "status": "dispatched", "warehouse_id": wh, "qty": 5})
            await db.warehouse_transfers.insert_one({**dasar, "id": f"tr_{k}", "code": f"TR-{k}", "status": "waiting_approval",
                                                     "source_warehouse_id": wh, "dest_warehouse_id": wh, "items": []})
            await db.logistics_deliveries.insert_one({**dasar, "id": f"lg_{k}", "number": f"LG-{k}", "status": "failed", "shipment_ids": [f"sj_{k}"]})
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Pemantau Gudang Per PT", "description": "peran uji", "base_role": "", "traits": {"lingkup_kerja": "pt"},
        "permissions": {"wms": ["view", "scan"], "purchase_order": ["view"]}})
    assert r.status_code == 200, r.text[:300]
    petugas = await akun("warehouse", entitas=(KSC,))
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": [A]}})
    kepala = await akun("warehouse_admin", entitas=(KSC,))
    yield {"petugas": await sesi(petugas), "kepala": await sesi(kepala), "id": {"petugas": petugas["id"], "kepala": kepala["id"]},
           "per_pt": await sesi(await akun(r.json()["id"], entitas=(KSC,)))}
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji meja gudang")
    location_scope.invalidate()


async def _antrean(klien, h: dict, url: str, **params) -> dict:
    """{id antrean: {kode dokumen uji}}"""
    r = await klien.get(url, headers=h, params=params)
    assert r.status_code == 200, r.text[:300]
    return {q["id"]: {x["ref_id"].split("_", 1)[1] for x in q["rows"] if x["ref_id"][-4:-3] == "_" and x["ref_id"][-3:] in KODE}
            for q in r.json()["queues"]}


KODE = {f"{p}_{t}" for p in PT for t in TEMPAT}


@pytest.mark.parametrize("url", ["/api/desks/me", "/api/kerja/kotak"])
@pytest.mark.parametrize("pt", [KSC, "all"])
async def test_meja_saya_mengikuti_gudang(klien, m, url, pt):
    q = await _antrean(klien, {**m["petugas"], "X-Entity-Id": pt}, url)
    for antrean in ("tugas_wms", "eskalasi_keputusan", "sampel_potong"):
        assert q.get(antrean, DI_A) == DI_A, (antrean, q.get(antrean))
    assert q["tugas_wms"] == DI_A
    assert q["po_terima"] == MILIKNYA and q["retur_terima_qc"] == MILIKNYA, q


async def test_giliran_saya_mengikuti_gudang(klien, db, m):
    """Kabar giliran yang terlanjur dikirim menurut PT: yang barangnya hanya ada di gudang lain tidak tampil. Pesanan dikaitkan
    lewat tugas dan rollnya, PO lewat kolom gudangnya, pindah gudang lewat asal atau tujuannya."""
    jenis = {"sales_orders": ("so", "confirmed", KODE), "purchase_orders": ("po", "pending", KODE),
             "warehouse_transfers": ("tr", "waiting_approval", {k for k in KODE if k[-1] != "x"})}
    await db.notifications.insert_many([
        {"id": f"nt_{siapa}_{a}_{k}", "type": "turn", "recipient_user": uid, "title": f"Giliran Anda: {a}-{k}", "body": "", "read": False,
         "entity_id": PT[k[0]], "action_id": f"{coll}:{a}_{k}", "ref": f"turn:{coll}:{a}_{k}:{st}#{uid}", "created_at": now_iso()}
        for siapa, uid in m["id"].items() for coll, (a, st, kode) in jenis.items() for k in kode])
    try:
        for siapa, boleh in (("petugas", {k for k in KODE if k[-1] != "b"}), ("kepala", KODE)):
            r = await klien.get("/api/desks/me", headers=m[siapa])
            assert r.status_code == 200, r.text[:300]
            baris = {x["ref_id"] for q in r.json()["queues"] if q["id"] == "giliran_saya" for x in q["rows"]}
            for a, _, kode in jenis.values():
                assert {x[3:] for x in baris if x.startswith(f"{a}_")} == kode & boleh, (siapa, a)
    finally:
        await db.notifications.delete_many({"id": {"$regex": "^nt_(petugas|kepala)_"}})


async def test_meja_sama_dengan_daftar_tugas(klien, m):
    r = await klien.get("/api/wms/tasks", headers=m["petugas"])
    assert r.status_code == 200, r.text[:300]
    isi = r.json()
    daftar = {t["id"][3:] for t in (isi if isinstance(isi, list) else isi.get("items") or isi.get("tasks")) if t["id"].startswith("tk_")}
    assert (await _antrean(klien, m["petugas"], "/api/desks/me"))["tugas_wms"] == daftar == DI_A


async def test_meja_gudang_mengikuti_gudang(klien, m):
    q = await _antrean(klien, m["petugas"], "/api/warehouse-admin/desk")
    for antrean in ("sj_belum_diangkut", "outbound", "logistik"):
        assert q[antrean] == DI_A, (antrean, q[antrean])
    for antrean in ("inbound", "retur_terima_qc", "retur_qc2_menunggu_kiriman", "spk", "qc_pesanan"):
        assert q[antrean] == MILIKNYA, (antrean, q[antrean])


@pytest.mark.parametrize("url", ["/api/desks/me", "/api/kerja/kotak", "/api/warehouse-admin/desk"])
async def test_saringan_pt_tetap_bisa_dipakai(klien, m, url):
    """Memilih satu PT di layar menyaring, juga untuk PT di luar penugasannya: yang tampil tetap hanya gudangnya."""
    antrean = "outbound" if "admin" in url else "tugas_wms"
    for pt, kode in ((KANDA, "n_a"), (KSC, "k_a")):
        assert (await _antrean(klien, m["petugas"], url, entity_id=pt))[antrean] == {kode}, pt


async def test_akun_lain_tidak_berubah(klien, m):
    semua = {"k_a", "k_b", "n_a", "n_b"}
    q = await _antrean(klien, m["kepala"], "/api/desks/me")
    assert q.get("tugas_wms", semua) == semua and q["eskalasi_keputusan"] == semua, q
    q = await _antrean(klien, m["kepala"], "/api/warehouse-admin/desk")
    assert q["outbound"] == semua and q["persetujuan_gudang"] == semua and q["inbound"] == KODE
    q = await _antrean(klien, m["per_pt"], "/api/warehouse-admin/desk")
    assert q["outbound"] == {"k_a", "k_b"}, "peran per PT: PT penugasannya, gudang mana pun"


async def test_isi_meja_tersimpan_dibedakan_gudangnya():
    """Isi meja disimpan sebentar dengan kunci cakupannya: petugas yang pindah gudang tidak mendapat meja gudang lamanya."""
    from types import SimpleNamespace
    from services.lingkup_gudang import CakupanMeja
    a, b = (CakupanMeja(SimpleNamespace(pt_tugas=["ent_ksc"], warehouse_ids=[w])) for w in ("wh_a", "wh_b"))
    assert a == b and repr(a) != repr(b)


# ── MEJA-PERAN sisa E (T-41) — pilihan di pemilih lokasi menyaring Meja Gudang ───────────────────────────────────────
MEJA = "/api/warehouse-admin/desk"
SEMUA_ANTREAN = ("sj_belum_diangkut", "outbound", "logistik", "inbound", "retur_terima_qc", "retur_qc2_menunggu_kiriman", "spk", "qc_pesanan", "persetujuan_gudang")


@pytest.mark.parametrize("pilihan", [f"wh:{A}", f"site:site_{A}"])
async def test_gudang_yang_dipilih_menyaring_meja_untuk_semua_pt(klien, m, kepala_admin, pilihan):
    """Kepala gudang dan Admin memilih satu gudang (atau satu lokasi): hanya pekerjaan gudang itu, milik PT mana pun. PT yang sedang
    dipilih Admin tidak ikut menyaring (gudang adalah tempat), dan yang gudangnya belum diketahui tampil di "Semua gudang"."""
    for h, params in ((m["kepala"], {}), (kepala_admin, {}), ({**kepala_admin, "X-Entity-Id": KSC}, {"entity_id": KSC})):
        q = await _antrean(klien, {**h, "X-Location-Scope": pilihan}, MEJA, **params)
        assert {a: q[a] for a in SEMUA_ANTREAN} == {a: DI_A for a in SEMUA_ANTREAN}, params


async def test_semua_gudang_dan_batas_peran_tidak_berubah(klien, m):
    q = await _antrean(klien, {**m["kepala"], "X-Location-Scope": "all"}, MEJA)
    assert q["outbound"] == {"k_a", "k_b", "n_a", "n_b"} and q["inbound"] == KODE
    q = await _antrean(klien, {**m["per_pt"], "X-Location-Scope": f"wh:{A}"}, MEJA)
    assert q["outbound"] == {"k_a"}, "peran per PT: gudang yang dipilih, tetap hanya PT penugasannya"
    q = await _antrean(klien, {**m["petugas"], "X-Location-Scope": f"wh:{B}"}, MEJA)
    assert q["outbound"] == DI_A and q["inbound"] == MILIKNYA, "petugas berpagar tidak bisa melebar ke gudang lain"


async def test_kotak_kerja_menghitung_meja_gudang_yang_sama(klien, m):
    """Jumlah di Kotak Kerja dibaca dari pintu meja yang sama, dan simpanannya dibedakan menurut gudang yang dipilih."""
    for pilihan, jumlah in (("all", 4), (f"wh:{A}", 2), (f"wh:{B}", 2), ("all", 4)):
        h = {**m["kepala"], "X-Location-Scope": pilihan}
        r = await klien.get("/api/kerja/kotak", headers=h, params={"tunggu_meja": True})
        assert r.status_code == 200, r.text[:300]
        kotak = {x["ref_id"].split(":")[1]: x["jumlah"] for q in r.json()["queues"] if q["id"] == "meja:warehouse-admin-desk" for x in q["rows"]}
        meja = {q["id"]: q["count"] for q in (await klien.get(MEJA, headers=h)).json()["queues"] if q["count"]}
        assert kotak == meja and meja["sj_belum_diangkut"] == jumlah, pilihan
