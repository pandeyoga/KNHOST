"""G1-C — daftar tahap/sumber prospek dan hasil kunjungan datang dari satu sumber (`domain_registry`, lewat `/api/enums`),
konversi prospek meminta nama toko · PIC · HP · kota (alamat jalan boleh menyusul), dan penutupan kunjungan mencatat hasil
beserta pesanannya."""
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
T = "2026-12-20T03:00:00+00:00"


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin, db):
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    for s in (s1, s2):
        await db.hr_employees.insert_one({"id": f"emp_{s['id']}", "user_id": s["id"], "name": s["name"], "entity_id": KSC,
                                          "status": "active"})
    return {"s1": s1, "s2": s2, "h1": await sesi(s1), "h2": await sesi(s2), "adm": kepala_admin}


async def _lead(db, owner, **kw):
    doc = {"id": f"lead_g1c_{uuid.uuid4().hex[:8]}", "entity_id": KSC, "name": "Rina", "company": "", "phone": "",
           "email": "", "stage": "new", "owner_id": owner["id"], "owner_name": owner["name"], "customer_id": None,
           "created_at": T, "updated_at": T, **kw}
    await db.crm_leads.insert_one(dict(doc))
    return doc


def _kode(r, kode):
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == kode, r.json()


# ── satu sumber daftar ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_daftar_tahap_dari_server_semuanya_diterima(klien, db, uji):
    e = (await klien.get("/api/enums", headers=uji["h1"])).json()["enums"]
    tahap = [v["value"] for v in e["lead_stage"]["values"]]
    assert tahap == ["new", "qualified", "proposal", "won", "lost"]
    assert [v["value"] for v in e["lead_stage"]["values"] if v.get("closed")] == ["won", "lost"]
    papan = (await klien.get("/api/crm/leads/board", headers=uji["h1"])).json()["columns"]
    assert [(k["stage"], k["label"]) for k in papan] == [(v["value"], v["label"]) for v in e["lead_stage"]["values"]]
    lead = await _lead(db, uji["s1"])
    for t in tahap:      # setiap pilihan yang ditawarkan layar harus bisa disimpan
        r = await klien.patch(f"/api/crm/leads/{lead['id']}", headers=uji["h1"], json={"stage": t})
        assert r.status_code == 200 and r.json()["stage"] == t, (t, r.text)
    r = await klien.patch(f"/api/crm/leads/{lead['id']}", headers=uji["h1"], json={"stage": "contacted"})
    assert r.status_code == 400
    assert r.json()["detail"] == "Tahap prospek tidak dikenal. Pilih: Baru, Kualifikasi, Penawaran, Menang, atau Kalah."
    assert {"walk_in", "referral", "whatsapp", "instagram", "exhibition", "other", "email", "phone", "web"} == {
        v["value"] for v in e["lead_source"]["values"]}


async def test_prospek_bertahap_lama_tetap_terlihat_di_papan(klien, db, uji):
    lead = await _lead(db, uji["s2"], stage="contacted")
    papan = (await klien.get("/api/crm/leads/board", headers=uji["h2"])).json()["columns"]
    assert lead["id"] in [x["id"] for x in papan[0]["leads"]]      # tahap tak dikenal → kolom pertama, tidak hilang
    angka = (await klien.get("/api/crm/pipeline-stats", headers=uji["h2"])).json()
    assert angka["by_stage"]["new"]["count"] == papan[0]["count"]


# ── konversi ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_konversi_dengan_nama_pic_hp_kota_tanpa_alamat_jalan(klien, db, uji):
    lead = await _lead(db, uji["s1"])                               # prospek tanpa toko, tanpa HP
    url = f"/api/crm/leads/{lead['id']}/convert"
    _kode(await klien.post(url, headers=uji["h1"], json={}), "NAMA_TOKO_KOSONG")
    _kode(await klien.post(url, headers=uji["h1"], json={"name": "Rina"}), "NAMA_SAMA_PIC")
    _kode(await klien.post(url, headers=uji["h1"], json={"name": "Toko Rina Tekstil", "phone": "081622000001"}),
          "KOTA_WAJIB")
    r = await klien.post(url, headers=uji["h1"], json={"name": "Toko Rina Tekstil", "city": "Bandung"})
    assert r.status_code == 400 and "HP" in str(r.json()["detail"])  # HP tetap wajib
    assert (await db.crm_leads.find_one({"id": lead["id"]})).get("customer_id") in (None, "")
    r = await klien.post(url, headers=uji["h1"], json={
        "name": "Toko Rina Tekstil", "pic_name": "Bu Rina Wijaya", "phone": "081622000001", "city": "Bandung"})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": r.json()["customer_id"]}, {"_id": 0})
    assert (c["name"], c["pic_name"], c["phone"]) == ("Toko Rina Tekstil", "Bu Rina Wijaya", "6281622000001")
    assert c["city"] == "Kota Bandung" and c["assigned_sales_id"] == uji["s1"]["id"]
    assert (await db.crm_leads.find_one({"id": lead["id"]}))["stage"] == "won"


async def test_nama_toko_sama_dengan_nama_kontak_bisa_bila_pic_berbeda(klien, db, uji):
    lead = await _lead(db, uji["s1"], name="Makmur Jaya", phone="081622000002")
    r = await klien.post(f"/api/crm/leads/{lead['id']}/convert", headers=uji["h1"],
                         json={"name": "Makmur Jaya", "pic_name": "Pak Hadi", "city": "Bandung"})
    assert r.status_code == 200, r.text
    assert (await db.customers.find_one({"id": r.json()["customer_id"]}))["pic_name"] == "Pak Hadi"


# ── kunjungan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _pesanan(db, owner, cid, nomor, **kw):
    doc = {"id": f"so_{nomor}", "number": nomor, "entity_id": KSC, "customer_id": cid, "customer_name": cid,
           "order_type": "regular", "status": "approved", "payment_status": "unpaid", "grand_total": 1000.0, "items": [],
           "sales_id": owner["id"], "sales_name": owner["name"], "created_by_id": owner["id"], "created_at": T, **kw}
    await db.sales_orders.insert_one(dict(doc))
    return doc


async def test_selesai_kunjungan_mencatat_hasil_dan_pesanan(klien, db, uji):
    e = (await klien.get("/api/enums", headers=uji["h1"])).json()["enums"]
    assert [v["value"] for v in e["visit_outcome"]["values"]] == ["order", "followup", "no_order", "other"]
    await db.customers.insert_many([
        {"id": "g1c_vis", "name": "Toko Kunjungan", "entity_id": KSC, "assigned_sales_id": uji["s1"]["id"], "status": "active"},
        {"id": "g1c_vis2", "name": "Toko Lain", "entity_id": KSC, "assigned_sales_id": uji["s1"]["id"], "status": "active"}])
    so = await _pesanan(db, uji["s1"], "g1c_vis", "KNJ-1")
    beda = await _pesanan(db, uji["s1"], "g1c_vis2", "KNJ-2")
    rekan = await _pesanan(db, uji["s2"], "g1c_vis", "KNJ-3")

    async def mulai():
        r = await klien.post("/api/hr/visits/check-in", headers=uji["h1"], json={"customer_id": "g1c_vis"})
        assert r.status_code == 200, r.text
        return f"/api/hr/visits/{r.json()['id']}/check-out"

    url = await mulai()
    r = await klien.post(url, headers=uji["h1"], json={"outcome": "beres"})
    assert r.status_code == 400 and "Hasil kunjungan" in str(r.json()["detail"])
    for tolak in (beda["id"], rekan["id"], "KNJ-tidak-ada"):       # toko lain · bukan miliknya · tidak ada
        r = await klien.post(url, headers=uji["h1"], json={"outcome": "order", "linked_so_id": tolak})
        assert r.status_code == 400, (tolak, r.text)
    r = await klien.post(url, headers=uji["h1"], json={"outcome": "order", "linked_so_id": so["id"], "notes": "Ambil 3 rol"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["outcome"], v["linked_so_id"], v["linked_so_number"], v["notes"]) == ("order", so["id"], "KNJ-1", "Ambil 3 rol")
    # nomor pesanan yang diketik juga dikenali; hasil selain pesanan tidak membawa tautan
    r = await klien.post(await mulai(), headers=uji["h1"], json={"outcome": "order", "linked_so_id": "KNJ-1"})
    assert r.json()["linked_so_id"] == so["id"]
    r = await klien.post(await mulai(), headers=uji["h1"], json={"outcome": "no_order", "linked_so_id": so["id"]})
    assert (r.json()["outcome"], r.json()["linked_so_id"]) == ("no_order", "")
    # antrean HP versi lama tanpa hasil tetap diterima
    r = await klien.post(await mulai(), headers=uji["h1"], json={})
    assert r.status_code == 200 and r.json()["outcome"] == "other"
