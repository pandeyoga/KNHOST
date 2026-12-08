"""DS-T1 — uji hub sinyal `live_bus` (murni async, tanpa fixture)."""
import asyncio

from services import live_bus as lb
from services.live_bus import LiveBus


def _ambil(sub):
    hasil = []
    while True:
        try:
            hasil.append(sub.queue.get_nowait())
        except asyncio.QueueEmpty:
            return hasil


async def test_tepat_hanya_ke_pt_pemilik():
    b = LiveBus()
    a = b.subscribe("u1", ["ent_ksc"])
    k = b.subscribe("u2", ["ent_kanda"])
    b.publish(["sales-orders"], entity_ids=["ent_kanda"], ids=["so_1"], actor={"id": "u9", "name": "Hendra"}, rule=3)
    await b.flush()
    assert _ambil(a) == []
    [ev] = _ambil(k)
    assert ev["exact"] is True and ev["ids"] == ["so_1"] and ev["actor"]["name"] == "Hendra"
    assert ev["entity_ids"] == ["ent_kanda"]
    assert set(ev) == {"seq", "topics", "entity_ids", "exact", "ids", "actor", "origin", "kind", "at"}
    assert ev["at"].endswith("+07:00")


async def test_umum_dibersihkan_dan_dibatasi_cakupan_pelaku():
    b = LiveBus()
    a = b.subscribe("u1", ["ent_ksc"])
    c = b.subscribe("u3", ["ent_lain"])
    b.publish(["rfid"], exact=False, generic_scope=["ent_ksc", "ent_kanda"], ids=["x"],
              actor={"id": "u9", "name": "H"}, origin="tab_1")
    await b.flush()
    [ev] = _ambil(a)
    assert ev["exact"] is False and ev["ids"] == [] and ev["actor"] is None
    assert ev["origin"] == "" and ev["entity_ids"] == []
    assert _ambil(c) == []
    b.publish(["rfid"], exact=False, generic_scope=None)
    await b.flush()
    assert len(_ambil(a)) == 1 and len(_ambil(c)) == 1  # mesin tanpa pelaku -> semua


async def test_user_ids_dan_topik_pelanggan():
    b = LiveBus()
    u1 = b.subscribe("u1", ["ent_ksc"])
    u2 = b.subscribe("u2", ["ent_ksc"])
    b.publish(["notifications"], entity_ids=["ent_ksc"], user_ids=["u1"])
    await b.flush()
    assert len(_ambil(u1)) == 1 and _ambil(u2) == []

    p = b.subscribe("u3", ["ent_ksc"], topics=["outbound"])
    b.publish(["sales-orders"], entity_ids=["ent_ksc"])
    await b.flush()
    assert _ambil(p) == []
    b.publish(["outbound", "wms"], entity_ids=["ent_ksc"])
    await b.flush()
    assert len(_ambil(p)) == 1


async def test_gabung_250ms():
    b = LiveBus()
    s = b.subscribe("u1", ["ent_ksc", "ent_kanda"])
    for i in ("so_1", "so_2", "so_1"):
        b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=[i], origin="tab_a")
    await b.flush()
    [ev] = _ambil(s)
    assert ev["ids"] == ["so_1", "so_2"] and ev["origin"] == "tab_a"

    b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_1"])
    b.publish(["sales-orders"], entity_ids=["ent_kanda"], ids=["so_2"])
    await b.flush()
    assert len(_ambil(s)) == 2

    # origin berbeda dalam satu gabungan -> kosong
    b.publish(["sales-orders"], entity_ids=["ent_ksc"], origin="tab_a")
    b.publish(["sales-orders"], entity_ids=["ent_ksc"], origin="tab_b")
    await b.flush()
    [ev] = _ambil(s)
    assert ev["origin"] == ""

    # versi waktu nyata: tanpa flush manual
    b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_9"])
    b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=["so_8"])
    await asyncio.sleep(lb.COALESCE_S + 0.1)
    [ev] = _ambil(s)
    assert ev["ids"] == ["so_9", "so_8"]


async def test_ids_lebih_dari_50_menjadi_kosong():
    b = LiveBus()
    s = b.subscribe("u1", ["ent_ksc"])
    b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=[f"so_{i}" for i in range(60)])
    await b.flush()
    [ev] = _ambil(s)
    assert ev["ids"] == []

    # menumpuk lewat beberapa publish juga melewati batas, dan tetap kosong
    for i in range(6):
        b.publish(["sales-orders"], entity_ids=["ent_ksc"], ids=[f"x_{i}_{j}" for j in range(10)])
    await b.flush()
    [ev] = _ambil(s)
    assert ev["ids"] == []


async def test_antrean_penuh_menandai_restart():
    b = LiveBus()
    lambat = b.subscribe("u1", ["ent_ksc"])
    sehat = b.subscribe("u2", ["ent_ksc"])
    for i in range(lb.QUEUE_MAX + 1):
        b.publish([f"t{i}"], entity_ids=["ent_ksc"])
        await b.flush()
        if i < lb.QUEUE_MAX:
            _ambil(sehat)
    assert lambat.closed_reason == "restart"
    assert sehat.closed_reason is None
    assert b.stats()["overflow"] == 1
    assert b.stats()["connections"] == 1


async def test_since_dalam_dan_luar_penyangga():
    b = LiveBus()
    b.subscribe("u1", ["ent_ksc"])
    for i in range(5):
        b.publish([f"t{i}"], entity_ids=["ent_ksc"])
        await b.flush()
    assert b.last_seq == 5
    assert [e["seq"] for e in b.since(b.last_seq - 2)] == [4, 5]
    assert b.since(b.last_seq) == []
    for i in range(lb.RING_MAX + 5):
        b.publish([f"u{i}"], entity_ids=["ent_ksc"])
        await b.flush()  # antrean pelanggan sengaja tidak dikuras (kelak ditandai restart)
    assert b.since(1) is None
    assert b.since(b.last_seq + 10) is None  # backend baru restart
    assert len(b.since(b.last_seq - lb.RING_MAX + 1)) == lb.RING_MAX - 1


async def test_stats_menghitung_aturan():
    b = LiveBus()
    b.subscribe("u1", ["ent_ksc"], kind="web")
    b.subscribe("u2", ["ent_ksc"], kind="handheld")
    for r in (1, 2, 4):
        b.publish(["x"], entity_ids=["ent_ksc"], rule=r)
    await b.flush()
    st = b.stats()
    assert st["rules"] == {"1": 1, "2": 1, "3": 0, "4": 1}
    assert st["connections"] == 2 and st["by_kind"] == {"web": 1, "handheld": 1}
    assert st["signals_per_min"] == 1  # tiga publish digabung menjadi satu event


async def test_set_scope_unsubscribe_dan_close_all():
    b = LiveBus()
    s = b.subscribe("u1", ["ent_ksc"])
    b.set_scope(s, ["ent_kanda"])
    b.publish(["x"], entity_ids=["ent_ksc"])
    await b.flush()
    assert _ambil(s) == []
    b.publish(["x"], entity_ids=["ent_kanda"])
    await b.flush()
    assert len(_ambil(s)) == 1
    b.unsubscribe(s)
    assert b.stats()["connections"] == 0
    s2 = b.subscribe("u2", ["ent_ksc"])
    await b.close_all("disabled")
    assert s2.closed_reason == "disabled" and b.stats()["connections"] == 0


async def test_since_tersaring_per_pelanggan():
    b = LiveBus()
    a = b.subscribe("u1", ["ent_ksc"])
    k = b.subscribe("u2", ["ent_kanda"])
    b.publish(["sales-orders"], entity_ids=["ent_kanda"], ids=["so_k"], actor={"id": "u9", "name": "Rahasia"})
    await b.flush()
    b.publish(["notifications"], entity_ids=["ent_ksc"], user_ids=["u3"])
    await b.flush()
    b.publish(["rfid"], exact=False, generic_scope=["ent_kanda"])
    await b.flush()
    b.publish(["rfid"], exact=False, generic_scope=None)
    await b.flush()
    assert [e["seq"] for e in b.since(0)] == [1, 2, 3, 4]          # tanpa pelanggan: semua
    assert [e["seq"] for e in b.since(0, a)] == [4]                # PT lain, notifikasi user lain, umum di luar cakupan
    assert [e["seq"] for e in b.since(0, k)] == [1, 3, 4]
    assert b.since(b.last_seq + 5, a) is None


async def test_publish_tanpa_loop_dari_thread_tetap_terkirim():
    b = LiveBus()
    s = b.subscribe("u1", ["ent_ksc"])
    await asyncio.to_thread(b.publish, ["x"], entity_ids=["ent_ksc"], ids=["a"])
    await asyncio.to_thread(b.publish, ["x"], entity_ids=["ent_ksc"], ids=["b"])
    await asyncio.sleep(lb.COALESCE_S + 0.25)
    [ev] = _ambil(s)
    assert ev["ids"] == ["a", "b"]
    # kunci yang sama tetap bisa dipakai lagi (tidak macet)
    await asyncio.to_thread(b.publish, ["x"], entity_ids=["ent_ksc"], ids=["c"])
    await asyncio.sleep(lb.COALESCE_S + 0.25)
    assert [e["ids"] for e in _ambil(s)] == [["c"]]


async def test_jejak_waktu_dipangkas_saat_flush(monkeypatch):
    b = LiveBus()
    b._flush_times.extend([0.0] * 10)  # sangat lama
    b.publish(["x"], entity_ids=["ent_ksc"])
    await b.flush()
    assert len(b._flush_times) == 1


async def test_antrean_penuh_membangunkan_pembaca_dengan_penanda():
    b = LiveBus()
    s = b.subscribe("u1", ["ent_ksc"])
    for i in range(lb.QUEUE_MAX + 1):
        b.publish([f"t{i}"], entity_ids=["ent_ksc"])
        await b.flush()
    assert s.closed_reason == "restart"
    assert _ambil(s) == [None]
