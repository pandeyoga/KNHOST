"""G4-B — barang retur sekarang di mana: kolom, saringan, perkiraan tiba, dan linimasanya memakai satu hitungan."""
import itertools
from collections import Counter

import pytest

from core_utils import now_iso
from tests_mem import pembantu_kirim as pk

pytestmark = pytest.mark.anyio
PT = "ent_uji_posisi"


def _jual():
    """Semua bentuk retur jual yang menentukan posisinya: dua alur, tiap status, tiap lokasi roll."""
    from services import return_qc2_flow as qflow
    from services import return_state as st
    status = (st.DRAFT, st.PENDING_APPROVAL, st.APPROVED, st.INSPECTING, st.INSPECTED, *sorted(st.TERMINAL_STATES))
    jemput = ({}, {"jemput": {"status": "dibawa"}}, {"jemput": {"status": "gagal"}})
    tahap = (*qflow.GOODS_ORDER, *qflow.GOODS_TERMINAL, None)
    for s, t, j, pulang in itertools.product(status, dict.fromkeys(tahap), jemput, (0, 1)):
        yield {"flow": "qc2", "status": s, **({"goods_stage": t} if t else {}), "goods_return_pending": pulang, **j}
    jalan = {"stage": "in_transit"}
    lokasi = ({}, {"roll_locations": {}}, {"roll_locations": {"r1": jalan}}, {"roll_locations": {"r1": {"stage": "received"}, "r2": jalan}},
              {"roll_locations": {"r1": {"stage": "received"}}})
    dibawa = ({}, {"return_shipment": {"shipped": True}}, {"return_shipment": {"shipped": False}}, {"shipped_to_store_at": now_iso()},
              {"shipped_to_store_at": ""}, *jemput[1:], {"jemput": {"status": "dibawa", "dikembalikan_pada": now_iso()}})
    for s, l, d, tiba in itertools.product(status, lokasi, dibawa, ({}, {"goods_arrived_at": ""}, {"goods_arrived_at": now_iso()})):
        yield {"status": s, **l, **d, **tiba}


def _beli():
    from services import purchase_return_state as prs
    tolak = ({}, {"supplier_rejected_rolls": []}, {"supplier_rejected_rolls": [{"roll_id": "r1"}]},
             {"supplier_rejected_rolls": [{"roll_id": "r1", "goods_back_at": now_iso()}]},
             {"supplier_rejected_rolls": [{"roll_id": "r1", "goods_back_at": now_iso()}, {"roll_id": "r2", "goods_back_at": ""}]})
    for s, p, t in itertools.product(("draft", "pending_approval", "approved", "rejected", "cancelled"),
                                     (None, "", prs.REQUESTED, prs.SHIPPED, prs.ACCEPTED, prs.REJECTED, prs.GOODS_BACK), tolak):
        yield {"status": s, **({} if p is None else {"supplier_status": p}), **t}


@pytest.mark.parametrize("jenis", ["sales_return", "purchase_return"])
async def test_saringan_daftar_sama_dengan_posisi_tiap_dokumen(db, jenis):
    from services import posisi_retur as pr
    from services.posisi_retur_saring import jumlah, per_status, saringan
    kunci = pr.kunci_jual if jenis == pr.JUAL else pr.kunci_beli
    docs = [{"id": f"d{i}", **d} for i, d in enumerate(_jual() if jenis == pr.JUAL else _beli())]
    koleksi = db[f"uji_posisi_{jenis}"]
    await koleksi.insert_many([dict(d) for d in docs])
    try:
        terlihat = []
        for k in pr.PILIHAN[jenis]:
            ada = {d["id"] async for d in koleksi.find(saringan(jenis, k), {"_id": 0, "id": 1})}
            harus = {d["id"] for d in docs if kunci(d) == k}
            assert harus, k
            assert ada == harus, (k, [d for d in docs if d["id"] in ada ^ harus][:3])
            terlihat += ada
        assert len(terlihat) == len(set(terlihat)) == len(docs)      # setiap retur di tepat satu pilihan
        assert await koleksi.count_documents(saringan(jenis, "tidak-ada")) == 0
        assert saringan(jenis, "") == {}
        for minta in (*pr.PILIHAN[jenis], "gudang,tuntas", ",".join(pr.PILIHAN[jenis]), "tidak-ada", ""):      # jumlahnya dihitung tanpa membaca semuanya
            harus = [d["status"] for d in docs if not minta or kunci(d) in minta.split(",")]
            assert await jumlah(jenis, koleksi, {"id": {"$ne": "x"}}, minta) == len(harus), minta
            assert await per_status(jenis, koleksi, {}, minta) == dict(Counter(harus)), minta
    finally:
        await koleksi.drop()


async def _posisi(jenis, **isi):
    from services import posisi_retur as pr
    return await pr.satu(jenis, {"id": pk.uid("ret"), "entity_id": PT, "number": "RET-1", "customer_name": "Toko Sari", "supplier_name": "PT Benang", **isi})


async def test_perkiraan_tiba_dari_rencana_lama_kirim_ekspedisi_dan_pengaturan(db):
    from services import config_resolver as cr
    kemarin5, h = pk.hari(-5), pk.hari
    qc2 = {"flow": "qc2", "status": "approved", "goods_stage": "with_holder", "items": [{"roll_ids": ["r1"]}]}
    lok = lambda nama, at: {"roll_locations": {"r1": {"stage": "with_holder", "at": f"{at}T03:00:00+00:00", "holder": {"type": "ekspedisi", "name": nama}}}}   # noqa: E731
    # rencana jemput sudah lewat dua hari
    p = await _posisi("sales_return", flow="qc2", status="approved", goods_stage="at_customer", return_plan={"cara": "dijemput", "date": h(-2)})
    assert p["kunci"] == "pelanggan" and p["tiba"] == {"tanggal": h(-2), "dasar": "rencana", "lewat_hari": 2}
    assert p["langkah"][0] == {"teks": "Jadwalkan penjemputan", "oleh": "Logistik", "jalur": "barang"}
    # ekspedisi yang lama kirimnya tertulis di daftar Ekspedisi
    await db.ekspedisi.insert_one({"id": pk.uid("eks"), "nama": "Kilat Uji", "nama_kunci": "kilat uji", "layanan": [{"nama": "Reguler", "perkiraan_hari": "2-4"}, {"nama": "Ekspres", "perkiraan_hari": "1"}]})
    p = await _posisi("sales_return", **qc2, **lok("Kilat  Uji", kemarin5))
    assert p["pemegang"] == "Ekspedisi Kilat  Uji" and p["tiba"] == {"tanggal": h(-1), "dasar": "lama kirim", "lewat_hari": 1}
    # yang tidak tertulis memakai pengaturan PT-nya
    p = await _posisi("sales_return", **qc2, **lok("Tak Dikenal", h(0)))
    assert p["tiba"]["tanggal"] == h(3) and p["tiba"]["lewat_hari"] == 0
    await cr.set_value("returns.perkiraan_hari_ekspedisi", 6, scope_type="entity", scope_id=PT, reason="uji G4-B")
    p = await _posisi("sales_return", **qc2, **lok("Tak Dikenal", h(0)))
    assert p["tiba"]["tanggal"] == h(6)
    p = await _posisi("purchase_return", status="approved", supplier_flow=True, supplier_status="shipped_supplier", ship_method="expedition",
                      carrier="Kilat Uji", ship_date=h(0), shipped_at=now_iso())
    assert (p["kunci"], p["teks"], p["pemegang"], p["tiba"]["tanggal"]) == ("jalan", "Menuju PT Benang", "Ekspedisi Kilat Uji", h(4))


async def test_roll_terpencar_disebut_satu_per_satu():
    p = await _posisi("sales_return", flow="qc2", status="approved", goods_stage="at_customer", goods_counts={"at_customer": 1, "at_warehouse": 2},
                      items=[{"roll_ids": ["a", "b", "c"]}], roll_locations={
                          r: {"stage": "received", "warehouse_id": "w1", "warehouse_name": "Gudang Kopo", "at": now_iso()} for r in ("a", "b")})
    assert p["pecah"] == [{"teks": "Di Gudang Kopo", "roll": 2}, {"teks": "Di pelanggan", "roll": 1}]


async def test_daftar_retur_beli_membawa_posisi_dan_linimasanya(klien, db, kepala_admin):
    h = {**kepala_admin, "X-Entity-Id": pk.KSC}
    kini, wid = now_iso(), pk.uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Kopo B", "entity_id": pk.KSC, "is_active": True})
    dasar = {"entity_id": pk.KSC, "warehouse_id": wid, "supplier_name": "PT Benang", "supplier_flow": True, "status": "approved", "items": [],
             "created_by": "Pembuat Uji", "created_at": kini, "submitted_at": kini, "submitted_by": "Pembuat Uji", "approved_at": kini, "approved_by": "Penyetuju Uji"}
    a, b = pk.uid("pret"), pk.uid("pret")
    await db.purchase_returns.insert_many([
        {**dasar, "id": a, "number": "PR-A", "supplier_status": "requested_supplier"},
        {**dasar, "id": b, "number": "PR-B", "supplier_status": "rejected_supplier", "ship_method": "expedition", "carrier": "JNE", "tracking_no": "R-77",
         "shipped_at": kini, "shipped_by": "Penyetuju Uji", "supplier_rejected_at": kini, "supplier_rejected_by": "Penyetuju Uji", "supplier_reject_reason": "Lewat batas klaim"}])
    r = (await klien.get("/api/purchase-returns", headers=h, params={"posisi": "pemasok", "page": 1, "page_size": 50})).json()
    assert b in {x["id"] for x in r["items"]} and a not in {x["id"] for x in r["items"]}
    baris = next(x for x in r["items"] if x["id"] == b)["posisi"]
    assert baris["teks"] == "Di PT Benang, ditolak" and baris["langkah"] == [{"teks": "Terima barang yang kembali", "oleh": "Gudang Kopo B", "jalur": "barang"}]
    assert (await klien.get(f"/api/purchase-returns/{a}", headers=h)).json()["posisi"]["teks"] == "Masih di Gudang Kopo B"
    t = (await klien.get(f"/api/purchase-returns/{b}/timeline", headers=h)).json()
    assert [(x["kunci"], x["keadaan"]) for x in t["tahap"]] == [("diajukan", "selesai"), ("disetujui", "selesai"), ("dibawa", "selesai"),
                                                                ("keputusan", "selesai"), ("tiba", "sekarang"), ("hasil", "lewat")]
    kirim = next(e for e in t["events"] if e["tahap"] == "dibawa")
    assert kirim["title"] == "Dikirim ke pemasok" and "JNE" in kirim["detail"] and "resi R-77" in kirim["detail"]
    assert t["posisi"]["kunci"] == "pemasok"


async def test_linimasa_retur_beli_ikut_pagar_pt(klien, db, akun, sesi):
    rid = pk.uid("pret")
    await db.purchase_returns.insert_one({"id": rid, "number": "PR-C", "entity_id": pk.KANDA, "status": "draft", "items": [], "created_at": now_iso()})
    lain = await sesi(await akun("md", entitas=(pk.KSC,)))
    assert (await klien.get(f"/api/purchase-returns/{rid}/timeline", headers=lain)).status_code in (403, 404)
    sopir = await sesi(await akun("driver", entitas=(pk.KANDA,)))
    assert (await klien.get(f"/api/purchase-returns/{rid}/timeline", headers=sopir)).status_code == 403


async def test_nama_pemasok_di_posisi_ikut_izinnya(klien, db, akun, sesi, peran_tanpa_acuan):
    """Kalimat posisi menyebut pemasoknya; akun yang tidak boleh melihat pemasok membaca "pemasok"."""
    from services import nama_pemasok
    peran = await peran_tanpa_acuan({"purchase_return": ["view"]}, label="Uji G4-B tanpa pemasok")
    nama = f"PT Benang Rahasia {pk.uid('x')}"
    await db.suppliers.insert_one({"id": pk.uid("sup"), "name": nama, "code": pk.uid("S"), "status": "active"})
    nama_pemasok.lupakan()
    rid, kini = pk.uid("pret"), now_iso()
    await db.purchase_returns.insert_one({"id": rid, "number": "PR-D", "entity_id": pk.KSC, "supplier_name": nama, "supplier_flow": True, "status": "approved", "supplier_status": "shipped_supplier",
                                          "ship_method": "supplier_pickup", "shipped_at": kini, "items": [], "created_at": kini, "submitted_at": kini, "approved_at": kini})
    boleh, tidak = await sesi(await akun("manager")), await sesi(await akun(peran))
    for url in (f"/api/purchase-returns/{rid}", f"/api/purchase-returns/{rid}/timeline"):
        assert (await klien.get(url, headers=boleh)).json()["posisi"]["teks"] == f"Menuju {nama}"
        r = await klien.get(url, headers=tidak)
        assert r.status_code == 200 and nama not in r.text and r.json()["posisi"]["teks"] == "Menuju pemasok", r.text


def test_langkah_tiba_menyebut_tempat_waktu_dan_orang_dari_kejadian_yang_sama():
    """Ringkasan "Tiba di Jakarta" tidak boleh memakai jam dan nama petugas yang memindai di Rancamalang."""
    from services import tahap_retur
    def pindai(stage, gudang, jam, oleh, ke=""):
        return {"stage": stage, "warehouse_name": gudang, "to_warehouse_name": ke, "at": f"2026-12-25T{jam}:00+00:00", "by": oleh, "roll_ids": ["a"]}
    def tiba(tahap, *kejadian):
        ret = {"status": "approved", "flow": "qc2", "approved_at": "x", "goods_stage": tahap, "goods_counts": {tahap: 1}, "journey_events": list(kejadian)}
        events = [{"tahap": "tiba", "at": e["at"], "by": e["by"], "title": e["stage"]} for e in kejadian if e["stage"] != "picked_up"]
        x = next(y for y in tahap_retur.jual(ret, events) if y["kunci"] == "tiba")
        return x["label"], x["pada"][11:16], x["oleh"], x["catatan"]
    ambil, terima = pindai("picked_up", "", "01:00", "Sopir"), pindai("received", "Jakarta", "02:00", "Eko")
    kirim, sampai = pindai("dispatched", "Jakarta", "03:00", "Hana", "Rancamalang"), pindai("arrived", "Rancamalang", "04:00", "Gilang")
    assert tiba("at_warehouse", ambil, terima) == ("Tiba di Jakarta", "02:00", "Eko", "")
    assert tiba("in_transit", ambil, terima, kirim) == ("Tiba di Jakarta", "02:00", "Eko", "lalu dikirim ke Rancamalang")
    assert tiba("at_qc", ambil, terima, kirim, sampai) == ("Tiba di Jakarta", "02:00", "Eko", "lalu tiba di Rancamalang")
    assert tiba("at_qc", sampai) == ("Tiba di Rancamalang", "04:00", "Gilang", "")      # langsung dari toko ke tempat periksa


async def test_kabar_retur_beli_tidak_menyebut_nama_pemasok(db, akun):
    """Satu kabar dibaca orang yang boleh dan yang tidak boleh tahu pemasoknya, jadi namanya tidak pernah ditulis di sana."""
    from services import kabar_retur
    nama, wid = "PT Benang Rahasia", pk.uid("wh")
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Kopo C", "entity_id": pk.KSC, "is_active": True})
    pembuat = await akun("md", entitas=(pk.KSC,))
    dasar = {"entity_id": pk.KSC, "warehouse_id": wid, "supplier_name": nama, "supplier_flow": True, "status": "approved", "items": [], "created_by_id": pembuat["id"], "created_at": now_iso()}
    tolak = lambda *kembali: [{"roll_id": f"r{i}", "roll_no": f"R{i}", "reason": "", **({"goods_back_at": now_iso()} if k else {})} for i, k in enumerate(kembali)]   # noqa: E731
    kasus = {
        "dikirim": ({"supplier_status": "shipped_supplier", "ship_method": "expedition", "carrier": "JNE", "shipped_at": now_iso()}, "JNE"),
        "ditolak": ({"supplier_status": "rejected_supplier", "supplier_reject_reason": f"Kata {nama}: lewat batas klaim"}, "Kata pemasok: lewat batas klaim"),
        "diterima": ({"supplier_status": "accepted_supplier", "supplier_rejected_rolls": tolak(0)}, "1 roll ditolak"),
        "kembali": ({"supplier_status": "accepted_supplier", "supplier_rejected_rolls": tolak(1, 0)}, "Sudah diterima Gudang Kopo C. 1 roll lagi masih di pemasok."),
    }
    for tahap, (isi, sebut) in kasus.items():
        rid = pk.uid("pret")
        await kabar_retur.beli({**dasar, **isi, "id": rid, "number": f"PR-{tahap}"}, tahap, {"id": "lain", "name": "Orang lain"})
        kabar = await db.notifications.find({"ref": {"$regex": f"^{rid}:"}}, {"_id": 0}).to_list(50)
        assert kabar and sebut in kabar[0]["body"], (tahap, [k["body"] for k in kabar])
        assert not [k for k in kabar if "Benang" in f"{k['title']} {k['body']}"], tahap


async def test_unduhan_excel_mengikuti_saringan_posisi(klien, db, kepala_admin):
    """Berkas Excel berisi baris yang sama dengan daftar dan CSV di layar untuk tiap posisi."""
    h, kini, tanda = {**kepala_admin, "X-Entity-Id": pk.KSC}, now_iso(), pk.uid("X")
    dasar = {"entity_id": pk.KSC, "customer_name": tanda, "supplier_name": tanda, "items": [], "created_at": kini}
    jual = [{"status": "approved"}, {"status": "approved", "jemput": {"status": "dibawa"}}, {"status": "inspected", "goods_arrived_at": kini}, {"status": "settled"},
            {"status": "approved", "flow": "qc2", "goods_stage": "at_warehouse"}, {"status": "rejected", "jemput": {"status": "dibawa"}}]
    beli = [{"status": "draft"}, {"status": "approved", "supplier_status": "shipped_supplier"}, {"status": "approved", "supplier_status": "rejected_supplier"}, {"status": "cancelled"}]
    for koleksi, url, bentuk, posisi in (("sales_returns", "sales-returns", jual, ("pelanggan", "jalan", "gudang", "kembalikan", "tuntas", "gudang,tuntas")),
                                         ("purchase_returns", "purchase-returns", beli, ("gudang", "jalan", "pemasok", "tuntas"))):
        await db[koleksi].insert_many([{**dasar, **b, "id": pk.uid("x"), "number": f"{tanda}-{i}"} for i, b in enumerate(bentuk)])
        for k in posisi:
            layar = (await klien.get(f"/api/{url}", headers=h, params={"posisi": k, "q": tanda, "page": 1, "page_size": 100})).json()
            u = await klien.post("/api/export-center/preview", headers=h, json={"limit": 200, "dataset": koleksi, "columns": ["number"], "screen_filter": f"posisi:{k}", "search": tanda})
            assert u.status_code == 200, u.text
            assert {x["number"] for x in u.json()["rows"]} == {x["number"] for x in layar["items"]} != set(), k
            assert u.json()["total"] == layar["total"] == len(layar["items"]) and "Posisi: " in u.json()["filter_text"], k
        u = await klien.post("/api/export-center/preview", headers=h, json={"limit": 10, "dataset": koleksi, "columns": ["number"], "screen_filter": "posisi:entah"})
        assert u.status_code == 422, u.text
