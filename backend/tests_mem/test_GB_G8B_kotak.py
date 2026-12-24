"""G8-B — Kotak Kerja: satu pekerjaan satu baris, tab menurut siapa yang ditunggu, dan setiap pemegang izin tugas punya isinya."""
from __future__ import annotations

import asyncio

import pytest

from services import kotak_kerja_service

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def o(db, akun, sesi):
    d = {}
    for nama, peran in (("ani", "sales"), ("gudang", "warehouse"), ("mgr", "manager"), ("qc", "qc"), ("fin", "finance")):
        d[nama] = await akun(peran)
        d[f"h_{nama}"] = await sesi(d[nama])
    await db.sales_orders.insert_one({"id": "so_k", "number": "KSC/SO-1", "status": "confirmed", "entity_id": KSC, "customer_id": "c",
                                      "customer_name": "Toko K", "sales_id": d["ani"]["id"], "created_at": "2026-12-20T00:00:00+00:00"})
    await db.sales_orders.insert_one({"id": "so_tunggu", "number": "KSC/SO-2", "status": "waiting_approval", "entity_id": KSC,
                                      "customer_id": "c", "customer_name": "Toko K", "sales_id": d["ani"]["id"],
                                      "created_at": "2026-12-20T00:00:00+00:00"})
    await db.wms_tasks.insert_many([{"id": f"wt_{i}", "flow_type": "outbound", "order_id": "so_k", "order_number": "KSC/SO-1",
                                     "entity_id": KSC, "warehouse_id": "wh_k", "warehouse_name": "Gudang K", "quantity": 10,
                                     "status": "created", "created_at": "2026-12-20T00:00:00+00:00"} for i in (1, 2)])
    return d


async def _kotak(klien, h, tab="giliran"):
    kotak_kerja_service._MEJA_DIMUAT.clear()   # setiap panggilan uji = pemakai yang baru membuka layarnya
    r = await klien.get("/api/kerja/kotak", headers=h, params={"tab": tab, "tunggu_meja": True})
    assert r.status_code == 200, r.text
    j = r.json()
    return j, [(q["id"], x) for q in j["queues"] for x in q["rows"]]


async def test_satu_pekerjaan_satu_baris(klien, o, db):
    from services import tugas_otomatis as oto, turn_notification_service as tns
    doc = await db.sales_orders.find_one({"id": "so_k"}, {"_id": 0})
    await tns.notify_turn("sales_orders", doc)
    _, sebelum = await _kotak(klien, o["h_gudang"])
    assert await db.notifications.count_documents({"ref": {"$regex": "so_k"}}), "giliran gudang dikabarkan"
    assert [q for q, _ in sebelum] == ["tugas_wms"] * 2, "notifikasi gilirannya pekerjaan yang sama dengan antrean gudang: tidak tampil lagi"
    await oto.selaras("ambil_barang")
    j, baris = await _kotak(klien, o["h_gudang"])
    assert [(q, x["title"]) for q, x in baris] == [("tugas_saya", "Ambil barang KSC/SO-1")], "tugas mewakili antrean gudang dan notifikasinya"
    assert j["count"] == 1
    await db.wms_tasks.update_many({"order_id": "so_k"}, {"$set": {"status": "packing", "picked_qty": 10}})
    await oto.selaras("ambil_barang")
    _, baris = await _kotak(klien, o["h_gudang"])
    assert sorted(q for q, _ in baris if q == "tugas_wms") == ["tugas_wms"] * 2, "sesudah diambil, tinggal dikemas: antrean gudangnya tampil lagi"


def test_penerimaan_satu_po_satu_baris():
    from services.kotak_kerja_service import satukan
    wms = [{"ref_id": f"w{i}", "po_id": po, "status": st} for i, (po, st) in enumerate(
        [("po1", "created"), ("po1", "receiving"), ("po1", "qc_check"), ("po2", "receiving"), ("", "receiving")])]
    antre = [{"id": "tugas_wms", "count": 5, "rows": wms}, {"id": "po_terima", "count": 1, "rows": [{"ref_id": "po1"}]}]
    q = {x["id"]: x for x in satukan(antre, [])}
    assert [r["ref_id"] for r in q["tugas_wms"]["rows"]] == ["w2", "w3", "w4"], "per barang diwakili PO-nya; pemeriksaan QC tetap tampil"
    assert (q["tugas_wms"]["count"], q["po_terima"]["count"]) == (3, 1)


async def test_yang_menunggu_orang_lain_ada_di_saya_minta(klien, o):
    _, giliran = await _kotak(klien, o["h_ani"])
    _, minta = await _kotak(klien, o["h_ani"], "minta")
    assert "so_tunggu" not in [x["ref_id"] for _, x in giliran]
    assert [x["ref_id"] for q, x in minta if q == "so_menunggu"] == ["so_tunggu"]


async def test_tugas_ditolak_kembali_ke_giliran_pemberinya(klien, o):
    t = (await klien.post("/api/todo/tasks", headers=o["h_mgr"], json={"title": "Antar berkas", "assignee_id": o["qc"]["id"]})).json()
    _, baris = await _kotak(klien, o["h_qc"])
    assert [(x["ref_id"], x["action"]) for _, x in baris] == [(t["id"], "Jawab")], "peran tanpa meja tetap punya Kotak Kerja"
    await klien.post(f"/api/todo/tasks/{t['id']}/tolak", headers=o["h_qc"], json={"alasan": "Bukan bagian saya"})
    _, baris = await _kotak(klien, o["h_qc"])
    assert baris == []
    _, baris = await _kotak(klien, o["h_mgr"])
    b = next(x for _, x in baris if x["ref_id"] == t["id"])
    assert b["badge"] == "Ditolak" and "Bukan bagian saya" in b["subtitle"] and b["action"] == "Serahkan ulang"
    assert t["id"] not in [x["ref_id"] for _, x in (await _kotak(klien, o["h_mgr"], "minta"))[1]], "sudah menunggu pemberinya lagi"


async def test_meja_peran_diringkas_dan_gagalnya_disebut(klien, o, db, monkeypatch):
    from routers import work_desks as wd

    async def isi(_request, _ent=""):
        return {"queues": [{"id": "uang_masuk", "label": "Uang masuk belum dicatat", "count": 5, "oldest_age_days": 4,
                            "rows": [{"ref_id": "so_x"}]}, {"id": "kosong", "label": "Kosong", "count": 0, "rows": []}]}
    monkeypatch.setattr(wd, "finance_desk", isi)
    _, baris = await _kotak(klien, o["h_fin"])
    meja = [x for q, x in baris if q == "meja:finance-desk"]
    assert [(x["title"], x["subtitle"], x["link"]) for x in meja] == [("Uang masuk belum dicatat", "5 menunggu", "finance-desk")]

    async def rusak(_request, _ent=""):
        raise RuntimeError("x")
    monkeypatch.setattr(wd, "finance_desk", rusak)
    j, _ = await _kotak(klien, o["h_fin"])
    assert "belum termuat" in j["catatan"][0]


async def test_tanpa_izin_tugas_dan_tanpa_meja(klien, akun, sesi, peran_tanpa_acuan):
    h = await sesi(await akun(await peran_tanpa_acuan({"product": ["view"]})))
    assert (await klien.get("/api/kerja/kotak", headers=h)).status_code == 403


async def test_meja_yang_lama_menyusul_tanpa_menahan_daftarnya(klien, o, db, monkeypatch):
    from routers import work_desks as wd
    mulai, dilepas = [], asyncio.Event()

    async def lama(_request, _ent=""):
        mulai.append(1)
        await dilepas.wait()
        return {"queues": [{"id": "uang_masuk", "label": "Uang masuk", "count": 1, "rows": [{"ref_id": "x"}]}]}
    monkeypatch.setattr(wd, "finance_desk", lama)
    monkeypatch.setattr(kotak_kerja_service, "SABAR_MEJA", 0.05)
    kotak_kerja_service._MEJA_DIMUAT.clear()
    j = (await klien.get("/api/kerja/kotak", headers=o["h_fin"])).json()
    assert j["meja_menyusul"] and not j["catatan"] and "meja:finance-desk" not in [q["id"] for q in j["queues"]]
    dilepas.set()
    j = (await klien.get("/api/kerja/kotak", headers=o["h_fin"], params={"tunggu_meja": True})).json()
    assert not j["meja_menyusul"] and "meja:finance-desk" in [q["id"] for q in j["queues"]]
    assert len(mulai) == 1, "pemuatan yang sama dipakai bersama"


# ── satu pekerjaan satu kunci ───────────────────────────────────────────────────────────────────────────────────────
async def test_tugas_manual_tidak_menyembunyikan_pekerjaan_lain(klien, o, db):
    from services import turn_notification_service as tns
    await db.sales_orders.insert_one({"id": "so_m", "number": "KSC/SO-9", "status": "confirmed", "entity_id": KSC, "customer_id": "c",
                                      "customer_name": "Toko M", "sales_id": o["ani"]["id"], "created_at": "2026-12-20T00:00:00+00:00"})
    await db.wms_tasks.insert_one({"id": "wt_m", "flow_type": "outbound", "order_id": "so_m", "order_number": "KSC/SO-9", "entity_id": KSC,
                                   "warehouse_id": "wh_k", "warehouse_name": "Gudang K", "quantity": 10, "status": "created",
                                   "created_at": "2026-12-20T00:00:00+00:00"})
    await tns.notify_turn("sales_orders", await db.sales_orders.find_one({"id": "so_m"}, {"_id": 0}))
    await db.todo_tasks.insert_one({"id": "tdo_manual", "entity_id": KSC, "title": "Foto kainnya", "status": "terbuka", "source": "manual",
                                    "assignee_id": o["gudang"]["id"], "created_by_id": o["mgr"]["id"], "jawaban": "diterima",
                                    "due_sort": "9999-12-31", "priority_rank": 1, "due_date": "", "created_at": "2026-12-20T00:00:00+00:00",
                                    "doc_ref": {"type": "sales_order", "id": "so_m", "number": "KSC/SO-9"}})
    _, baris = await _kotak(klien, o["h_gudang"])
    milik = [(q, x["ref_id"]) for q, x in baris if x["ref_id"] in ("tdo_manual", "wt_m", "so_m")]
    assert sorted(milik) == [("tugas_saya", "tdo_manual"), ("tugas_wms", "wt_m")], "ambil barangnya tetap tampil, sekali"


async def test_yang_sedang_dikerjakan_rekan_tampil_sekali_dengan_namanya(klien, o, db, akun, sesi):
    from services import tugas_otomatis as oto
    rekan = await akun("warehouse")
    await db.users.update_one({"id": rekan["id"]}, {"$set": {"name": "Hendra"}})
    await db.wms_tasks.insert_one({"id": "wt_m2", "flow_type": "outbound", "order_id": "so_m", "order_number": "KSC/SO-9", "entity_id": KSC,
                                   "warehouse_id": "wh_k", "warehouse_name": "Gudang K", "quantity": 10, "status": "created",
                                   "created_at": "2026-12-20T00:00:00+00:00"})
    await oto.selaras("ambil_barang", ["so_m"])
    t = await db.todo_tasks.find_one({"doc_ref.id": "so_m", "aturan": "ambil_barang"})
    assert (await klien.post(f"/api/todo/tasks/{t['id']}/ambil", headers=await sesi(rekan))).status_code == 200
    _, baris = await _kotak(klien, o["h_gudang"])
    milik = [(q, x["badge"], x["action"]) for q, x in baris if x["ref_id"] in ("wt_m", "wt_m2", "so_m", t["id"])]
    assert milik == [("tugas_wms", "Sedang dikerjakan Hendra", "Lihat")]
    # gudang lain pesanan yang sama belum diambil siapa pun: barisnya sendiri
    await db.wms_tasks.insert_one({"id": "wt_m3", "flow_type": "outbound", "order_id": "so_m", "order_number": "KSC/SO-9", "entity_id": KSC,
                                   "warehouse_id": "wh_l", "warehouse_name": "Gudang L", "quantity": 10, "status": "created",
                                   "created_at": "2026-12-20T00:00:00+00:00"})
    _, baris = await _kotak(klien, o["h_gudang"])
    assert sorted(x["badge"] for q, x in baris if q == "tugas_wms" and x["ref_id"].startswith("wt_m")) == ["Sedang dikerjakan Hendra", "created"]


def test_hanya_kunci_yang_sama_yang_digabung():
    from services.kotak_kerja_service import satukan
    so = {"ref_type": "sales_order", "ref_id": "so1"}
    antre = [{"id": "giliran_saya", "count": 3, "rows": [{**so, "status": "shipped"}, {**so, "status": "approved", "x": 1},
                                                         {"ref_type": "sales_return", "ref_id": "r1", "status": "approved", "alur": "qc2"}]}]
    meja = [{"id": "siap_cetak_dokumen", "rows": [so]}, {"id": "siap_dikonfirmasi", "rows": [so]},
            {"id": "retur_terima_qc", "rows": [{"ref_type": "sales_return", "ref_id": "r1", "badge": "approved"}]}]
    q, = satukan(antre, meja)
    assert [r["status"] for r in q["rows"]] == ["shipped", "approved"] and q["rows"][1]["ref_id"] == "r1" and q["count"] == 2, \
        "yang hilang hanya konfirmasi, karena meja Admin Sales memuat pekerjaan yang sama"
    antre = [{"id": "giliran_saya", "count": 1, "rows": [{"ref_type": "sales_return", "ref_id": "r1", "status": "inspecting"}]}]
    assert satukan(antre, [{"id": "retur_terima_qc", "rows": [{"ref_type": "sales_return", "ref_id": "r1", "badge": "inspecting"}]}])[0]["count"] == 0
