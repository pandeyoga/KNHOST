"""DS-T5 — tanda PT eksplisit (spec §5.2-2, §5.4a aturan 1, §5.7), tahap 1a: notifikasi, `handheld_tasks.doc_entities`,
tanda PT dokumen di rute tulis handheld, dan penulisan data gudang di luar HTTP (job penjadwal).

Hub adalah singleton proses: tiap uji berlangganan sendiri (`_langganan`) dan melepasnya di akhir. `_sambil` membagikan
dulu sinyal yang masih tertunda (`bus.flush`) dan mengosongkan antrean sebelum aksi, lalu membagikan sinyal aksi itu.

    python -m pytest backend/tests_mem/test_DS5_tanda_eksplisit.py -n 0 -q
"""
import asyncio
import uuid
from contextlib import contextmanager

import pytest

from core_utils import now_iso
from pembantu import pt_uji
from services import handheld_tasks, notification_service
from services.entity_context_service import all_active_entity_ids
from services.handheld_core import HandheldCtx
from services.live_bus import bus

pytestmark = pytest.mark.anyio

KSC, KANDA, PT_LAIN = "ent_ksc", "ent_kanda", "ent_uji_ds5"
GUDANG, GUDANG_LAIN = "wh_uji_ds5", "wh_uji_ds5_lain"


def _id(awal: str) -> str:
    return f"{awal}_ds5{uuid.uuid4().hex[:8]}"


@contextmanager
def _langganan(user_id: str, entitas):
    sub = bus.subscribe(user_id, entitas)
    try:
        yield sub
    finally:
        bus.unsubscribe(sub)


def _ambil(sub):
    hasil = []
    while True:
        try:
            ev = sub.queue.get_nowait()
        except asyncio.QueueEmpty:
            return hasil
        if ev is not None:
            hasil.append(ev)


async def _sambil(aksi, *subs):
    """Jalankan `aksi()` (coroutine) → (hasil aksi, [event per pelanggan])."""
    await bus.flush()
    for s in subs:
        _ambil(s)
    hasil = await aksi()
    await bus.flush()
    return hasil, [_ambil(s) for s in subs]


def _notif(**kw):
    return lambda: notification_service.create_notification(notif_type="uji_ds5", title="Uji DS5",
                                                            body="Sinyal lonceng", **kw)


# ── Notifikasi (spec §5.2-2, §11-6) ─────────────────────────────────────────
async def test_notifikasi_satu_penerima_hanya_ke_pengguna_itu(aplikasi):
    with _langganan("usr_ds5_a", [KANDA]) as a, _langganan("usr_ds5_b", [KANDA]) as b, \
            _langganan("usr_ds5_a", [KSC]) as a_ksc:
        n, (ea, eb, ea_ksc) = await _sambil(_notif(entity_id=KANDA, recipient_user="usr_ds5_a"), a, b, a_ksc)
    assert n and n["recipient_user"] == "usr_ds5_a"
    assert len(ea) == 1, ea
    ev = ea[0]
    assert ev["topics"] == ["notifications"] and ev["exact"] is True and ev["entity_ids"] == [KANDA]
    assert ev["ids"] == [] and ev["actor"] is None and ev["origin"] == ""
    assert eb == [], "pelanggan lain di PT yang sama tidak menerima notifikasi pribadi"
    assert ea_ksc == [], "penerima yang sama tetapi koneksi ber-PT lain tidak menerima"


async def test_notifikasi_tanpa_penerima_ke_semua_pelanggan_pt(aplikasi):
    with _langganan("usr_ds5_a", [KANDA]) as a, _langganan("usr_ds5_b", [KANDA, KSC]) as b, \
            _langganan("usr_ds5_c", [KSC]) as c:
        _, (ea, eb, ec) = await _sambil(_notif(entity_id=KANDA, recipient_role="finance"), a, b, c)
    for evs in (ea, eb):
        assert [(e["topics"], e["exact"], e["entity_ids"]) for e in evs] == [(["notifications"], True, [KANDA])], evs
    assert ec == [], "pelanggan PT lain tidak menerima"


async def test_notifikasi_tanpa_pt_sinyal_umum(aplikasi):
    umum = bus.stats()["rules"]["4"]
    with _langganan("usr_ds5_a", [KANDA]) as a, _langganan("usr_ds5_c", [KSC]) as c:
        _, (ea, ec) = await _sambil(_notif(recipient_user="usr_ds5_a"), a, c)
    assert len(ea) == 1 and ea[0]["exact"] is False and ea[0]["entity_ids"] == [] and ea[0]["topics"] == ["notifications"]
    assert ec == [], "tetap hanya ke penerimanya"
    assert bus.stats()["rules"]["4"] == umum + 1


async def test_notifikasi_tetap_dibuat_bila_sinyal_gagal(aplikasi, db, monkeypatch):
    def rusak(*a, **kw):
        raise RuntimeError("uji: hub rusak")
    monkeypatch.setattr(bus, "publish", rusak)
    n = await _notif(entity_id=KANDA, recipient_user="usr_ds5_a")()
    assert n and await db.notifications.find_one({"id": n["id"]}, {"_id": 1}), "sinyal best-effort"


# ── handheld_tasks.doc_entities ─────────────────────────────────────────────
def _ctx(*entitas):
    return HandheldCtx(device={}, user={}, entity_ids=list(entitas), warehouses=[], user_warehouse_ids=None)


async def test_doc_entities_per_jenis(db):
    so, trf, pa, job, cut, reg = (_id(a) for a in ("so", "trf", "pa", "rpj", "wms", "ccs"))
    wh_bersama, wh_khusus = _id("whb"), _id("whk")
    await db.sales_orders.insert_one({"id": so, "number": "SO-DS5", "entity_id": KANDA})
    await db.warehouse_transfers.insert_one({"id": trf, "entity_id": KSC, "source_entity_id": KSC,
                                             "dest_entity_id": KANDA})
    await db.putaway_orders.insert_one({"id": pa, "owner_entity_id": KANDA})
    await db.rfid_print_jobs.insert_one({"id": job, "owner_entity_id": KSC})
    await db.wms_tasks.insert_one({"id": cut, "task_subtype": "sample_cut", "entity_id": KANDA})
    await db.cycle_count_sessions.insert_one({"id": reg, "mode": "registration", "entity_id": KANDA})
    await db.warehouses.insert_many([{"id": wh_bersama, "sharing_mode": "shared"},
                                     {"id": wh_khusus, "sharing_mode": "dedicated", "entity_ids": [KANDA]}])
    ctx = _ctx(KSC, KANDA)
    de = handheld_tasks.doc_entities
    assert await de(ctx, "outbound_so", f"{so}~{GUDANG}") == [KANDA]
    assert await de(ctx, "outbound_sample", f"{so}~{GUDANG}") == [KANDA]
    assert sorted(await de(ctx, "transfer_in", trf)) == [KANDA, KSC], "transfer antar-PT → kedua PT"
    assert await de(ctx, "putaway_in", pa) == [KANDA]
    assert await de(ctx, "print_verify", job) == [KSC]
    assert await de(ctx, "cutting", cut) == [KANDA]
    assert await de(ctx, "registration", reg) == [KANDA]
    assert await de(ctx, "cycle_count", wh_bersama) == [KANDA, KSC], "gudang bersama: semua PT operator"
    assert await de(ctx, "cycle_count", wh_khusus) == [KANDA], "gudang khusus: hanya PT yang boleh memakainya"
    assert await de(_ctx(KSC), "cycle_count", wh_khusus) == []


async def test_doc_entities_tanpa_dokumen_kosong(db):
    trf = _id("trf")
    await db.warehouse_transfers.insert_one({"id": trf, "entity_id": KSC, "source_entity_id": KSC,
                                             "dest_entity_id": KSC})
    ctx = _ctx(KSC, KANDA)
    de = handheld_tasks.doc_entities
    assert await de(ctx, "transfer_in", trf) == [KSC], "PT ganda dirapikan"
    for kind, doc in (("putaway_in", "pa_tidak_ada"), ("transfer_in", "trf_tidak_ada"), ("print_verify", "x"),
                      ("cutting", "x"), ("registration", "x"), ("cycle_count", "wh_tidak_ada"),
                      ("outbound_so", "so_tidak_ada~wh_x"), ("outbound_so", "tanpa-tanda-gudang"),
                      ("outbound_so", ""), ("jenis_asing", "x")):
        assert await de(ctx, kind, doc) == [], (kind, doc)


# ── Tanda di rute tulis handheld (§5.4a aturan 1) ───────────────────────────
@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, akun, sesi, db):
    """Perangkat handheld di GUDANG (bersama) + dua operator:
    `kepala`     — petugas gudang. G3-A (keputusan pemilik: petugas gudang bekerja per gudang, bukan per PT): PT-nya =
                   semua PT aktif walau penugasannya hanya KSC & KANDA; pagarnya gudang.
    `kepala_ksc` — peran gudang yang disetel "per PT", PT-nya tetap penugasannya: KSC saja (aturan sebelum G3-A)."""
    await db.warehouses.insert_many([
        {"id": GUDANG, "code": "DS5", "name": "Gudang Uji DS5", "sharing_mode": "shared", "active": True},
        {"id": GUDANG_LAIN, "code": "DS5L", "name": "Gudang Lain DS5", "sharing_mode": "shared", "active": True}])
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C72 Uji DS5", "warehouse_id": GUDANG, "code": "C72-DS5",
                               "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    peran = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Gudang Satu PT DS5", "base_role": "warehouse", "description": "peran uji", "traits": {"lingkup_kerja": "pt"}})
    assert peran.status_code == 200, peran.text
    satu_pt = (peran.json().get("role") or peran.json())["id"]
    assert await pt_uji("DS5") == PT_LAIN   # PT ketiga: bukan penugasan operator mana pun
    semua = sorted(await all_active_entity_ids())
    assert {KSC, KANDA, PT_LAIN} <= set(semua), semua
    hasil = {}
    for nama, jabatan, entitas, harap in (("", "warehouse", (KSC, KANDA), semua), ("_ksc", satu_pt, (KSC,), [KSC])):
        operator = await akun(jabatan, entitas=entitas)
        kepala = {"Authorization": (await sesi(operator))["Authorization"], "X-Device-Key": r.json()["api_key"]}
        me = await klien.get("/api/handheld/me", headers=kepala)
        assert me.status_code == 200 and sorted(me.json()["entity_ids"]) == harap, me.text
        assert [w["id"] for w in me.json()["warehouses"]] == [GUDANG], me.text
        hasil.update({f"kepala{nama}": kepala, f"operator{nama}": operator})
    return hasil


async def _pa(db, status: str = "open", gudang: str = GUDANG, pemilik: str = KANDA) -> str:
    pa = _id("pa")
    await db.putaway_orders.insert_one({"id": pa, "pa_number": f"PA-{pa[-8:]}", "owner_entity_id": pemilik,
                                        "status": status, "to_warehouse_id": gudang, "items": [],
                                        "created_at": now_iso()})
    return pa


def _batch(pa: str) -> dict:
    return {"client_batch_id": f"ds5-{uuid.uuid4()}", "kind": "putaway_in", "doc_id": pa,
            "reads": [{"epc": "E2DS5000000000000000ABCD"}]}


async def test_presence_bertanda_pt_dokumen_bukan_pt_rumah(klien, hh, db):
    pa = await _pa(db)
    with _langganan("usr_ds5_kd", [KANDA]) as kd, _langganan("usr_ds5_ks", [KSC]) as ks:
        r, (ekd, eks) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala"],
                                                         json={"kind": "putaway_in", "doc_id": pa}), kd, ks)
    assert r.status_code == 200, r.text
    assert len(ekd) == 1, ekd
    ev = ekd[0]
    assert ev["topics"] == ["presence"] and ev["exact"] is True and ev["entity_ids"] == [KANDA]
    assert ev["ids"] == [pa] and ev["kind"] == "putaway_in" and ev["actor"]["id"] == hh["operator"]["id"]
    assert eks == [], "PT rumah operator (KSC) bukan pemilik dokumen"


async def test_batch_bertanda_pt_dokumen(klien, hh, db):
    pa = await _pa(db)
    aturan_1 = bus.stats()["rules"]["1"]
    with _langganan("usr_ds5_kd", [KANDA]) as kd, _langganan("usr_ds5_ks", [KSC]) as ks:
        r, (ekd, eks) = await _sambil(lambda: klien.post("/api/handheld/batches", headers=hh["kepala"],
                                                         json=_batch(pa)), kd, ks)
    assert r.status_code == 200 and r.json()["status"] == "accepted", r.text
    ev = [e for e in ekd if pa in e["ids"]]
    assert len(ev) == 1, ekd
    assert ev[0]["exact"] is True and ev[0]["entity_ids"] == [KANDA] and ev[0]["kind"] == "putaway_in"
    assert {"handheld", "putaway-orders", "wms"} <= set(ev[0]["topics"])
    assert not [e for e in eks if pa in e["ids"]]
    assert bus.stats()["rules"]["1"] > aturan_1


async def test_batch_konflik_final_tidak_ditandai(klien, hh, db):
    """Dokumen sudah tertutup → hasil final `conflict` (HTTP 200, tidak ada yang berubah): tanpa tanda → sinyal umum
    tanpa id dokumen dan tanpa pelaku."""
    pa = await _pa(db, status="completed")
    with _langganan("usr_ds5_kd", [KANDA]) as kd:
        r, (ekd,) = await _sambil(lambda: klien.post("/api/handheld/batches", headers=hh["kepala"],
                                                     json=_batch(pa)), kd)
    assert r.status_code == 200 and r.json()["status"] == "conflict", r.text
    assert ekd and all(e["exact"] is False and e["ids"] == [] and e["actor"] is None for e in ekd), ekd


def _umum_saja(evs):
    return all(e["exact"] is False and e["ids"] == [] and e["actor"] is None for e in evs)


async def test_presence_dokumen_pt_di_luar_akses_operator_tetap_umum(klien, hh, db):
    """Tinjauan T5 #1 — operator KSC saja menyentuh PA milik KANDA (presence tanpa cek dokumen): PT itu tidak
    beririsan dengan PT operator → tanpa tanda → sinyal umum ber-cakupan PT operator, bukan sinyal tepat ber-id dan
    ber-pelaku ke pelanggan KANDA."""
    pa = await _pa(db)
    with _langganan("usr_ds5_kd", [KANDA]) as kd, _langganan("usr_ds5_ks", [KSC]) as ks:
        r, (ekd, eks) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala_ksc"],
                                                         json={"kind": "putaway_in", "doc_id": pa}), kd, ks)
    assert r.status_code == 200, r.text
    assert not [e for e in ekd if e["exact"] or e["ids"] or e["actor"]], ekd
    assert eks and _umum_saja(eks), eks


async def test_presence_petugas_gudang_bertanda_pt_dokumen_mana_pun(klien, hh, db):
    """G3-A — dokumen PT di luar penugasan petugas, tetapi di gudangnya: tetap bertanda PT DOKUMEN itu saja."""
    pa = await _pa(db, pemilik=PT_LAIN)
    with _langganan("usr_ds5_ln", [PT_LAIN]) as ln, _langganan("usr_ds5_kk", [KSC, KANDA]) as kk:
        r, (eln, ekk) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala"],
                                                         json={"kind": "putaway_in", "doc_id": pa}), ln, kk)
    assert r.status_code == 200, r.text
    assert [(e["exact"], e["entity_ids"], e["ids"]) for e in eln] == [(True, [PT_LAIN], [pa])], eln
    assert not [e for e in ekk if pa in e["ids"]], ekk


async def test_presence_dokumen_gudang_lain_tetap_umum(klien, hh, db):
    """G3-A — pasangan uji "PT di luar akses" untuk petugas gudang: pagarnya gudang, jadi dokumen yang barangnya di gudang
    lain dan bukan PT penugasannya tidak ditandai (tidak ada sinyal ber-id dan ber-pelaku ke PT pemiliknya)."""
    pa = await _pa(db, gudang=GUDANG_LAIN, pemilik=PT_LAIN)
    with _langganan("usr_ds5_ln", [PT_LAIN]) as ln:
        r, (eln,) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala"],
                                                     json={"kind": "putaway_in", "doc_id": pa}), ln)
    assert r.status_code == 200, r.text
    assert _umum_saja(eln), eln


async def test_presence_transfer_antar_pt_menandai_kedua_pt(klien, hh, db):
    """Operator di salah satu PT transfer antar-PT → kedua PT ditandai (PT asal juga melihat perubahan)."""
    trf = _id("trf")
    await db.warehouse_transfers.insert_one({"id": trf, "entity_id": KSC, "source_entity_id": KSC,
                                             "dest_entity_id": KANDA, "status": "dispatched",
                                             "dest_warehouse_id": GUDANG})
    with _langganan("usr_ds5_kd", [KANDA]) as kd:
        r, (ekd,) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala_ksc"],
                                                     json={"kind": "transfer_in", "doc_id": trf}), kd)
    assert r.status_code == 200, r.text
    assert [(e["exact"], sorted(e["entity_ids"]), e["ids"]) for e in ekd] == [(True, [KANDA, KSC], [trf])], ekd


async def test_cek_muat_ids_dokumen_dan_so(klien, hh, db):
    """`ids` cek muat = id dokumen `<so>~<gudang>` DAN id SO (layar detail SO web mencocokkan id SO)."""
    so = _id("so")
    await db.sales_orders.insert_one({"id": so, "number": f"SO-{so[-8:]}", "entity_id": KANDA})
    doc = f"{so}~{GUDANG}"
    with _langganan("usr_ds5_kd", [KANDA]) as kd:
        r, (ekd,) = await _sambil(lambda: klien.post("/api/handheld/presence", headers=hh["kepala"],
                                                     json={"kind": "outbound_so", "doc_id": doc}), kd)
    assert r.status_code == 200, r.text
    assert [(e["exact"], e["ids"], e["kind"]) for e in ekd] == [(True, [doc, so], "outbound_so")], ekd


async def test_batch_ulangan_tidak_ditandai(klien, hh, db):
    """Kiriman ulang badan sama → hasil tersimpan diputar (`replay`), tidak ada yang berubah → sinyal umum."""
    pa = await _pa(db)
    badan = _batch(pa)
    with _langganan("usr_ds5_kd", [KANDA]) as kd:
        r1, (e1,) = await _sambil(lambda: klien.post("/api/handheld/batches", headers=hh["kepala"], json=badan), kd)
        r2, (e2,) = await _sambil(lambda: klien.post("/api/handheld/batches", headers=hh["kepala"], json=badan), kd)
    assert r1.status_code == 200 and not r1.json()["replay"], r1.text
    assert [e["exact"] for e in e1 if pa in e["ids"]] == [True], e1
    assert r2.status_code == 200 and r2.json()["replay"], r2.text
    assert e2 and _umum_saja(e2), e2


async def test_batch_semua_butir_konflik_tidak_ditandai(klien, hh, db):
    """Batch `accepted` yang semua butirnya konflik/ditolak (label di opname: ditolak) → tidak ada yang diterapkan →
    sinyal umum."""
    sid = _id("rvs")
    await db.rfid_verify_sessions.insert_one({"id": sid, "kind": "cycle_count", "warehouse_id": GUDANG,
                                              "status": "open", "expected": [], "scanned_epcs": []})
    badan = {"client_batch_id": f"ds5-{uuid.uuid4()}", "kind": "cycle_count", "doc_id": GUDANG, "session_id": sid,
             "labels": ["LBL-DS5-1", "LBL-DS5-2"]}
    with _langganan("usr_ds5_ks", [KSC]) as ks:
        r, (eks,) = await _sambil(lambda: klien.post("/api/handheld/batches", headers=hh["kepala"], json=badan), ks)
    assert r.status_code == 200 and r.json()["status"] == "accepted", r.text
    assert r.json()["items"] and all(i["conflict"] for i in r.json()["items"]), r.json()
    assert eks and _umum_saja(eks), eks


# ── Penulisan data gudang di luar HTTP: job penjadwal (spec §5.2-2) ─────────
async def test_job_kedaluwarsa_reservasi_bersinyal_pt_pesanan(db):
    from services import scheduler_service
    so, roll = _id("so"), _id("roll")
    await db.sales_orders.insert_one({"id": so, "number": f"SO-{so[-8:]}", "entity_id": KANDA, "status": "reserved",
                                      "reservation_expires_at": "2020-01-01T00:00:00+00:00", "items": [],
                                      "allocations": [], "payments": [], "customer_name": "Uji DS5",
                                      "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": f"R-{roll[-8:]}", "product_id": "prd_ds5_uji",
                                         "warehouse_id": GUDANG, "owner_entity_id": KANDA, "status": "reserved",
                                         "length": 10.0, "length_remaining": 10.0, "unit": "meter", "lot": "L1",
                                         "reserved_ref": {"type": "sales_order", "id": so}, "created_at": now_iso()})
    with _langganan("usr_ds5_kd", [KANDA]) as kd, _langganan("usr_ds5_ks", [KSC]) as ks:
        hasil, (ekd, eks) = await _sambil(scheduler_service._reservation_expiry_job, kd, ks)
    assert hasil["expired"] >= 1
    assert (await db.sales_orders.find_one({"id": so}))["status"] == "expired"
    assert (await db.inventory_rolls.find_one({"id": roll}))["status"] == "available", "roll dilepas ke stok"
    ev = [e for e in ekd if so in e["ids"]]
    assert len(ev) == 1, ekd
    assert ev[0]["exact"] is True and ev[0]["entity_ids"] == [KANDA]
    assert {"inventory", "wms", "sales-orders", "approvals"} <= set(ev[0]["topics"])
    assert not [e for e in eks if so in e["ids"]], "PT lain tidak menerima"
