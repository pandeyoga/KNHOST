"""G2-B — linimasa per dokumen, jaring penulis status lama, pemegang + tenggat, kesehatan, dan kamus status bersama."""
import datetime
import json
import pathlib

import pytest

import doc_status_registry as kamus
from db import db
from services import doc_events, doc_refs_service

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _pencatat_sehat(monkeypatch, tmp_path):
    """Gangguan yang dibuat satu uji tidak terbawa ke uji berikutnya, juga tidak lewat berkas antreannya."""
    monkeypatch.setattr(doc_events, "_berkas_antrean", lambda: tmp_path / "antrean" / "doc_events.jsonl")
    doc_events._JEDA["sampai"] = 0.0
    doc_events._TERTUNDA.clear()
    doc_events._BERKAS.update(dimuat=False, berisi=False)


KSC = "ent_ksc"


def _kini(geser=0):
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=geser)).isoformat()


async def _isi(koleksi, **doc):
    await db[koleksi].delete_many({"id": doc["id"]})
    await db[koleksi].insert_one({"entity_id": KSC, "updated_at": _kini(), **doc})


async def test_dokumen_lama_memakai_riwayatnya_sendiri(klien, kepala_admin):
    await _isi("sales_orders", id="so_lama", number="SO-LAMA", status="confirmed", created_at="2026-10-01T01:00:00+00:00",
               created_by="sales@kainnusantara.id", sales_id="user_sales_01", delivery_date="2026-12-30", status_history=[
                   {"status": "draft", "timestamp": "2026-10-01T01:00:00+00:00", "user": "Rina"},
                   {"status": "confirmed", "timestamp": "2026-10-02T01:00:00+00:00", "user": "Budi", "note": "Sudah ditelepon"}])
    r = await klien.get("/api/documents/kejadian/sales_order/so_lama", headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [(k["label_dari"], k["label_ke"], k["actor_name"]) for k in d["kejadian"]] == [
        ("", "Draf", "Rina"), ("Draf", "Terkonfirmasi", "Budi")]
    assert d["kejadian"][1]["note"] == "Sudah ditelepon"
    assert d["pemegang"]["pic_id"] == "user_sales_01" and d["pemegang"]["due_at"] == "2026-12-30"
    assert await db.doc_events.count_documents({"doc_id": "so_lama"}) == 0, "membaca linimasa tidak memigrasi data lama"


async def test_riwayat_lama_yang_terputus_ditandai(aplikasi):
    """Status pesanan dari kemajuan gudang dulu berganti tanpa jejak: linimasa menandainya, tidak mengarang waktunya."""
    await _isi("sales_orders", id="so_ptus", number="SO-PTUS", status="picked", created_at="2026-10-01T01:00:00+00:00",
               status_history=[{"status": "reserved", "timestamp": "2026-10-01T01:00:00+00:00", "user": "Rina"}])
    d = await doc_events.linimasa("sales_order", await db.sales_orders.find_one({"id": "so_ptus"}, {"_id": 0}))
    assert d["terputus"] is True and [k["status_ke"] for k in d["kejadian"]] == ["reserved"]


async def test_riwayat_yang_mulai_belakangan_tidak_disebut_dibuat(aplikasi):
    """Tugas yang riwayatnya baru mulai saat dieskalasi: dibuat 08.19 oleh Budi, bukan 08.33 oleh petugas eskalasi."""
    await _isi("wms_tasks", id="wms_blk", type="outbound", status="created", created_by="Budi", created_at="2026-12-12T08:19:15+00:00",
               status_history=[{"status": "escalated", "timestamp": "2026-12-12T08:33:34+00:00", "user": "Eko"},
                               {"status": "created", "timestamp": "2026-12-12T08:33:35+00:00", "user": "Dewi"}])
    d = await doc_events.linimasa("picking_task", await db.wms_tasks.find_one({"id": "wms_blk"}, {"_id": 0}))
    assert [(k["event"], k["status_ke"], k["actor_name"]) for k in d["kejadian"]] == [
        ("dibuat", "", "Budi"), ("status", "escalated", "Eko"), ("status", "created", "Dewi")]


async def test_riwayat_lama_disambung_catatan_baru_tanpa_ganda(aplikasi):
    await _isi("sales_orders", id="so_smb", number="SO-SMB", status="picked", created_at="2026-10-01T01:00:00+00:00",
               status_history=[{"status": "draft", "timestamp": "2026-10-01T01:00:00+00:00", "user": "Rina"},
                               {"status": "picked", "timestamp": _kini(-1), "user": "Budi"}])
    dok = await db.sales_orders.find_one({"id": "so_smb"}, {"_id": 0})
    await doc_events.catat_kejadian("sales_order", dok, "status", "draft", "picked", "Budi")
    d = await doc_events.linimasa("sales_order", dok)
    assert [k["status_ke"] for k in d["kejadian"]] == ["draft", "picked"] and d["terputus"] is False


async def test_jaring_menangkap_penulis_yang_belum_lewat_pintu(aplikasi):
    """Penulis lama yang mengubah status langsung tetap tercatat sesudah auditnya."""
    await _isi("purchase_orders", id="po_jr", po_number="PO-JR", status="draft", created_at=_kini())
    assert await doc_events.selaraskan("purchase_orders", "po_jr")
    await db.purchase_orders.update_one({"id": "po_jr"}, {"$set": {"status": "pending", "updated_at": _kini(1)}})
    assert await doc_events.selaraskan("purchase_orders", "po_jr")
    assert await doc_events.selaraskan("purchase_orders", "po_jr") is None
    rows = await db.doc_events.find({"doc_id": "po_jr"}, {"_id": 0}).sort("at", 1).to_list(9)
    assert [(k["event"], k["status_dari"], k["status_ke"]) for k in rows] == [("dibuat", "", "draft"), ("status", "", "pending")]
    assert (rows[1]["actor"]["name"], rows[1]["note"]) == ("", "tidak tercatat siapa"), "tidak ada bukti siapa yang memindahkannya"


async def test_jaring_tidak_mengarang_riwayat_dokumen_lama(aplikasi):
    await _isi("purchase_orders", id="po_tua", po_number="PO-TUA", status="completed", created_at="2026-01-01T00:00:00+00:00")
    assert await doc_events.selaraskan("purchase_orders", "po_tua") is None


async def test_pemegang_dokumen_baru_diisi_dari_pembuatnya(aplikasi):
    """Pesanan khusus, sample, dan SPK makloon hanya menyimpan nama pembuat; id akunnya disimpan saat lahir."""
    from request_context import reset, set_actor
    set_actor({"id": "user_md_01", "name": "MD Uji", "email": "md@uji.id"})
    try:
        for koleksi, i in (("special_orders", "sord_pic"), ("md_samples", "smp_pic"), ("design_requests", "dsr_pic")):
            await _isi(koleksi, id=i, number=i, status="draft", created_by="md@uji.id", created_at=_kini())
            await doc_events.selaraskan(koleksi, i)
    finally:
        reset()
    assert (await db.special_orders.find_one({"id": "sord_pic"}))["pic_id"] == "user_md_01"
    assert (await db.md_samples.find_one({"id": "smp_pic"}))["pic_id"] == "user_md_01"
    assert "pic_id" not in await db.design_requests.find_one({"id": "dsr_pic"}), "desain dipegang desainernya, bukan peminta"
    assert (await db.doc_events.find_one({"doc_id": "sord_pic"}))["pic_id"] == "user_md_01"


async def test_pindah_tangan_dan_tenggat_tercatat(aplikasi):
    await _isi("design_requests", id="dsr_pt", number="DSR-1", status="assigned", assigned_to="user_a", due_date="2026-12-30",
               created_at=_kini())
    await doc_events.selaraskan("design_requests", "dsr_pt")
    await db.design_requests.update_one({"id": "dsr_pt"}, {"$set": {"assigned_to": "user_b", "updated_at": _kini(1)}})
    await doc_events.selaraskan("design_requests", "dsr_pt")
    await db.design_requests.update_one({"id": "dsr_pt"}, {"$set": {"due_date": "2027-01-05", "updated_at": _kini(2)}})
    await doc_events.selaraskan("design_requests", "dsr_pt")
    rows = await db.doc_events.find({"doc_id": "dsr_pt"}).sort("at", 1).to_list(9)
    assert [(k["event"], k["pic_id"], k["due_at"]) for k in rows] == [
        ("dibuat", "user_a", "2026-12-30"), ("ditugaskan", "user_b", "2026-12-30"), ("tenggat", "user_b", "2027-01-05")]


async def test_tugas_gudang_dimiliki_gudang(klien, kepala_admin):
    await _isi("wms_tasks", id="wms_lm", flow_type="outbound", order_number="SO-1", status="picking",
               warehouse_id="wh_lm", created_at=_kini(), assigned_to="user_wh_01")
    await db.warehouses.insert_one({"id": "wh_lm", "name": "Gudang Uji", "entity_id": KSC})
    r = await klien.get("/api/documents/kejadian/picking_task/wms_lm", headers=kepala_admin)
    p = r.json()["pemegang"]
    assert (p["pemilik"], p["pic_id"], p["warehouse_name"]) == ("gudang", "", "Gudang Uji")


async def test_pagar_pt_pemilik_dan_izin(klien, akun, sesi, kepala_admin):
    await _isi("sales_orders", id="so_pt", number="SO-PT", status="draft", entity_id="ent_kanda", sales_id="user_x")
    sales = await akun("sales", entitas=(KSC,))
    h = await sesi(sales)
    assert (await klien.get("/api/documents/kejadian/sales_order/so_pt", headers=h)).status_code == 404
    await _isi("crm_leads", id="lead_org", name="Toko Prospek", stage="new", owner_id="user_lain")
    assert (await klien.get("/api/documents/kejadian/lead/lead_org", headers=h)).status_code == 403
    await _isi("crm_leads", id="lead_ku", name="Toko Ku", stage="won", owner_id=sales["id"])
    r = await klien.get("/api/documents/kejadian/lead/lead_ku", headers=h)
    assert r.status_code == 200 and r.json()["status_label"] == "Menang" and r.json()["selesai"] is True
    assert (await klien.get("/api/documents/kejadian/entah/x", headers=kepala_admin)).status_code == 404
    assert (await klien.get("/api/documents/kejadian/vendor_bill/x", headers=kepala_admin)).json()["kejadian"] == []


async def test_nominal_di_catatan_mengikuti_izin(klien, akun, sesi, peran_tanpa_acuan):
    await _isi("purchase_orders", id="po_nom", po_number="PO-NOM", status="pending", created_at="2026-10-01T00:00:00+00:00",
               status_history=[{"status": "pending", "timestamp": "2026-10-01T00:00:00+00:00", "user": "A", "note": "Nilai Rp 5.000.000"}])
    peran = await peran_tanpa_acuan({"document": ["view"]}, label="Hanya dokumen G2B")
    h = await sesi(await akun(peran, entitas=(KSC,)))
    r = await klien.get("/api/documents/kejadian/purchase_order/po_nom", headers=h)
    assert r.status_code == 200 and "5.000.000" not in r.text


async def test_kegagalan_pencatat_terlihat_di_kesehatan(klien, kepala_admin, monkeypatch):
    class Rusak:
        def __getattr__(self, _):
            raise RuntimeError("penyimpanan penuh")
    asli = doc_events._koleksi
    monkeypatch.setattr(doc_events, "_koleksi", lambda: Rusak())
    assert await doc_events.catat_kejadian("sales_order", {"id": "so_g", "number": "SO-G", "updated_at": "1"}, "status", "a", "b") is None
    k = (await klien.get("/api/config/health", headers=kepala_admin)).json()["kejadian"]
    assert k["gagal"] >= 1 and k["tertunda"] >= 1 and any("SO-G" in c for c in k["contoh"])
    monkeypatch.setattr(doc_events, "_koleksi", asli)
    k = (await klien.get("/api/config/health", headers=kepala_admin)).json()["kejadian"]
    assert k["tertunda"] == 0 and await db.doc_events.count_documents({"doc_id": "so_g"}) == 1


async def test_satu_kamus_untuk_server_dan_layar(klien, kepala_admin):
    enums = (await klien.get("/api/enums", headers=kepala_admin)).json()["doc_status"]
    assert set(enums) == set(kamus.JENIS)
    layar = json.loads((pathlib.Path(__file__).parents[2] / "frontend/src/utils/kamusStatus.json").read_text(encoding="utf-8"))
    assert layar == json.loads(json.dumps(kamus.kamus_layar()))


# ── Putaran 2: yang tidak tercatat dikatakan tidak tercatat ────────────────────────────────────────────────────────
async def _linimasa(jenis, doc_id):
    m = kamus.JENIS[jenis]
    return await doc_events.linimasa(jenis, await db[m["koleksi"]].find_one({"id": doc_id}, {"_id": 0}))


async def _kejadian(jenis, doc_id, at, dari, ke, event="status"):
    kid = f"evt_{doc_id}_{at}_{ke}"
    await db.doc_events.insert_one({"_id": kid, "id": kid, "at": at, "doc_type": jenis, "doc_id": doc_id, "event": event,
                                    "status_dari": dari, "status_ke": ke, "pic_id": "", "due_at": "",
                                    "actor": {"id": "", "name": "Rina"}, "note": ""})


async def test_dokumen_lama_tanpa_riwayat_ditampilkan_apa_adanya(aplikasi):
    await _isi("sales_orders", id="so_tanpa", number="SO-T", status="done", created_by="Budi", created_at="2026-10-01T01:00:00+00:00")
    d = await _linimasa("sales_order", "so_tanpa")
    assert [(k["event"], k["label_ke"], k["at"][:10]) for k in d["kejadian"]] == [("dibuat", "", "2026-10-01")]
    assert d["terputus"] is True and d["status_label"] == "Selesai"


async def test_dokumen_yang_baru_dibuat_langsung_bertanggal(aplikasi):
    await _isi("sales_orders", id="so_barusan", number="SO-B", status="draft", created_by="Budi", created_at=_kini())
    d = await _linimasa("sales_order", "so_barusan")
    assert [(k["event"], k["label_ke"]) for k in d["kejadian"]] == [("dibuat", "Draf")] and d["terputus"] is False
    # riwayat dokumennya dan catatan kejadiannya sama-sama menyebut pembuatannya: satu baris saja
    await _isi("sales_orders", id="so_barusan", number="SO-B", status="draft", created_by="Budi", created_at=_kini(),
               status_history=[{"status": "draft", "timestamp": _kini(), "user": "Budi"}])
    assert await doc_events.selaraskan("sales_orders", "so_barusan")
    d = await _linimasa("sales_order", "so_barusan")
    assert [(k["event"], k["label_ke"], k["lubang"]) for k in d["kejadian"]] == [("dibuat", "Draf", False)]


async def test_kejadian_pertama_dokumen_lama_tidak_mengarang_status_awalnya(aplikasi):
    """Dibuat Oktober, catatan pertamanya Desember: statusnya saat dibuat tidak diketahui, dan itu bukan bukti ada perpindahan
    yang hilang."""
    await _isi("sales_orders", id="so_des", number="SO-D", status="picked", created_at="2026-10-01T01:00:00+00:00")
    await _kejadian("sales_order", "so_des", "2026-12-24T01:00:00+00:00", "confirmed", "picked")
    d = await _linimasa("sales_order", "so_des")
    assert [(k["event"], k["status_ke"], k["lubang"]) for k in d["kejadian"]] == [("dibuat", "", False), ("status", "picked", False)]
    assert d["terputus"] is False


async def test_lubang_di_tengah_linimasa_bertanda(aplikasi):
    await _isi("sales_orders", id="so_lub", number="SO-L", status="done", created_at="2026-12-24T01:00:00+00:00")
    await _kejadian("sales_order", "so_lub", "2026-12-24T01:00:01+00:00", "", "draft", "dibuat")
    await _kejadian("sales_order", "so_lub", "2026-12-24T02:00:00+00:00", "draft", "confirmed")
    await _kejadian("sales_order", "so_lub", "2026-12-24T05:00:00+00:00", "picked", "shipped")   # confirmed → picked hilang
    await _kejadian("sales_order", "so_lub", "2026-12-24T06:00:00+00:00", "shipped", "shipped", "tenggat")
    await _kejadian("sales_order", "so_lub", "2026-12-24T07:00:00+00:00", "shipped", "done")
    d = await _linimasa("sales_order", "so_lub")
    assert [(k["status_ke"], k["lubang"]) for k in d["kejadian"]] == [
        ("draft", False), ("confirmed", False), ("shipped", True), ("shipped", False), ("done", False)]
    assert d["terputus"] is False


async def test_lubang_antara_riwayat_lama_dan_catatan_baru(aplikasi):
    await _isi("sales_orders", id="so_smb2", number="SO-S2", status="shipped", created_at="2026-10-01T01:00:00+00:00",
               status_history=[{"status": "reserved", "timestamp": "2026-10-01T01:00:00+00:00", "user": "Rina"}])
    await _kejadian("sales_order", "so_smb2", "2026-12-24T01:00:00+00:00", "picked", "shipped")
    d = await _linimasa("sales_order", "so_smb2")
    assert [(k["status_ke"], k["lubang"]) for k in d["kejadian"]] == [("reserved", False), ("shipped", True)]


async def test_dua_perpindahan_beradu_waktu_diurutkan_menurut_rantainya(aplikasi):
    """Dua orang memindahkan hampir bersamaan; catatannya bisa bertukar sepersekian detik."""
    await _isi("sales_orders", id="so_adu", number="SO-A", status="picked", created_at="2026-12-24T01:00:00+00:00")
    await _kejadian("sales_order", "so_adu", "2026-12-24T01:00:01+00:00", "", "approved", "dibuat")
    await _kejadian("sales_order", "so_adu", "2026-12-24T02:00:00.100000+00:00", "confirmed", "picked")
    await _kejadian("sales_order", "so_adu", "2026-12-24T02:00:00.101000+00:00", "approved", "confirmed")
    d = await _linimasa("sales_order", "so_adu")
    assert [(k["status_ke"], k["lubang"]) for k in d["kejadian"]] == [
        ("approved", False), ("confirmed", False), ("picked", False)]
    assert d["terputus"] is False
    assert await doc_events.selaraskan("sales_orders", "so_adu") is None, "yang terakhir menurut rantainya sudah sama"


async def test_label_menyebut_cara_penyelesaiannya(aplikasi):
    assert [kamus.label("sales_return", s) for s in ("refund_settled", "credit_settled", "nego_settled", "settled")] == [
        "Selesai · refund", "Selesai · saldo pelanggan", "Selesai · nego", "Selesai · per roll (campuran)"]
    uji = {"number": "SMP-U", "status": "decided", "purpose": "revalidation", "created_at": "2026-12-01T00:00:00+00:00"}
    for i, (putusan, harap) in enumerate((({"result": "pass"}, "Lulus uji ulang"), ({"result": "fail"}, "Gagal, diputus PIC"),
                                          ({"result": "fail", "override": True}, "Gagal, override PIC"))):
        await _isi("md_samples", id=f"smp_u{i}", decision=putusan, **uji)
        await _kejadian("md_sample", f"smp_u{i}", "2026-12-02T00:00:00+00:00", "pending_pic", "decided")
        d = await _linimasa("md_sample", f"smp_u{i}")
        assert (d["status_label"], d["kejadian"][-1]["label_ke"]) == (harap, harap)
        assert doc_refs_service.node_of("md_sample", {"id": f"smp_u{i}", "decision": putusan, **uji})["status_label"] == harap
    assert kamus.label("md_sample", "decided") == "Pemenang dipilih", "sample biasa tetap"
    assert "status_label" not in doc_refs_service.node_of("md_sample", {"id": "smp_b", "status": "decided"})


async def test_retur_beli_disetujui_belum_selesai_sampai_barangnya_beres(klien, kepala_admin):
    for i, (sup, selesai) in enumerate((("requested_supplier", False), ("shipped_supplier", False), ("rejected_supplier", False),
                                        ("accepted_supplier", True), ("goods_back", True), ("", True))):
        await _isi("purchase_returns", id=f"prt_u{i}", number=f"RB-{i}", status="approved", supplier_status=sup,
                   created_at="2026-12-01T00:00:00+00:00")
        r = await klien.get(f"/api/documents/kejadian/purchase_return/prt_u{i}", headers=kepala_admin)
        assert r.status_code == 200 and r.json()["selesai"] is selesai, (sup, r.text)
