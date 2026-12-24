"""PLG-T4 — satu pintu buat/ubah pelanggan (`services/customer_write_service`), cek kembar lintas PT, PATCH bertipe.

Lingkungan B (database tiruan). Sales = akun peran `sales` yang ditugaskan di PT (`incentive_targets.sales_roster`).
Toko lama disisip langsung (`pembantu_plg.pelanggan`, tanpa baris riwayat). Tiap uji memakai nomor HP sendiri supaya
cek kembar antar-uji tidak saling mengganggu (fixture `pelanggan` semuanya ber-HP `6281200000000`).
"""
from __future__ import annotations

import pytest

import config_registry as registry
from pembantu_plg import pelanggan, riwayat

KSC, KANDA = "ent_ksc", "ent_kanda"
PESAN = {
    "NAMA_SAMA_PIC": "Nama toko tidak boleh sama dengan nama PIC — isi nama toko/brand, misalnya Toko Michi, "
                     "PIC Christine.",
    "KEMUNGKINAN_KEMBAR": "Mungkin toko ini sudah terdaftar. Periksa daftar di bawah; bila memang toko berbeda, tulis "
                          "alasannya lalu simpan lagi.",
    "KEMBAR_DITOLAK": "HP atau NPWP ini sudah dipakai pelanggan lain, dan pengaturan menolak pelanggan kembar.",
    "PEMBUAT_PEMEGANG": "Sales pembuat menjadi pemegang toko; pemegang lain diatur lewat Pindah Sales.",
    "LEWAT_PINDAH_SALES": "Ubah PT atau sales lewat tombol Pindah Sales.",
    "LEWAT_ALAMAT": "Ubah alamat lewat daftar alamat pelanggan.",
}
KOLOM_KEMBAR = {"id", "code", "name", "city", "entity_id", "entity_name", "assigned_sales_name", "sebab"}


def _toko(**kw) -> dict:
    return {"name": "Toko Michi", "pic_name": "Christine", "phone": "0812 3456 789", "address": "Jl. Braga 1",
            "city": "Bandung", **kw}


def _galat(r, kode: str, status: int) -> dict:
    assert r.status_code == status, r.text
    d = r.json()["detail"]
    assert d["code"] == kode, d
    if kode in PESAN:
        assert d["message"] == PESAN[kode], d
    return d


async def _setel(klien, h, key, value, scope_id):
    return await klien.put("/api/config/values", headers=h, json={"items": [
        {"key": key, "value": value, "scope_type": "entity", "scope_id": scope_id, "reason": "uji PLG-T4"}]})


async def _cabut(klien, h, key, scope_id):
    r = await klien.post("/api/config/values/clear", headers=h,
                         json={"key": key, "scope_type": "entity", "scope_id": scope_id, "reason": "pulihkan uji"})
    assert r.status_code == 200, r.text


async def _pt(db, eid: str) -> str:
    e = await db.business_entities.find_one({"id": eid}, {"_id": 0}) or {}
    return e.get("legal_name") or e.get("name") or e.get("short_name") or eid


@pytest.fixture(scope="module")
async def uji(akun, sesi, kepala_admin):
    s1 = await akun("sales", entitas=(KSC,))
    s2 = await akun("sales", entitas=(KSC,))
    sk = await akun("sales", entitas=(KANDA,))   # sales Kanda — bukan daftar sales KSC
    return {"s1": s1, "s2": s2, "sk": sk, "h1": await sesi(s1), "h2": await sesi(s2),
            "hk": await sesi(sk, entitas=KANDA), "adm": kepala_admin, "adm_k": {**kepala_admin, "X-Entity-Id": KANDA}}


# ═══ U1 — sales (akun peran sales, PT KSC) membuat toko lewat form (Review Focus 1) ═════════════════════════════════
async def test_PLG4_U1_sales_seed_membuat_toko(klien, db, uji):
    s1 = uji["s1"]
    r = await klien.post("/api/customers", headers=uji["h1"], json=_toko())
    assert r.status_code == 200, r.text
    out = r.json()
    c = await db.customers.find_one({"id": out["id"]}, {"_id": 0})
    # Hitungan tangan: "0812 3456 789" → angka 08123456789 → awalan 0 diganti 62 → 628123456789.
    assert (c["assigned_sales_id"], c["assigned_sales_name"]) == (s1["id"], s1["name"])
    assert c["phone"] == "628123456789" and c["name"] == "Toko Michi" and c["name_key"] == "michi"
    assert c["pic_name"] == "Christine" and c["contacts"] == []
    assert "type" not in c and "sales_pic" not in c and "created_by" not in c
    assert "customer_group_id" not in c and "allocation_policy" not in c
    assert (c["created_by_id"], c["created_by_name"]) == (s1["id"], s1["name"])
    assert c["status"] == "active" and c["segment"] == "Retail" and c["credit_limit"] == 0
    assert c["entity_id"] == KSC and c["code"].startswith("CUST-")
    assert c["updated_at"] == c["created_at"] and c["owner_since"] == c["created_at"]
    assert [(m["sales_id"], m["role"], m["split_pct"]) for m in c["sales_team"]] == [(s1["id"], "pic", 100.0)]
    utama = [a for a in c["addresses"] if a["is_primary"]]
    assert len(c["addresses"]) == 1 and len(utama) == 1 and utama[0]["address"] == "Jl. Braga 1"
    assert c["city"] == utama[0]["city"]      # mendaftar dengan alamat: domisili dan alamat pertama sekota
    rows = await riwayat(db, c["id"])
    assert [(b["kind"], b["sales_id"], b["entity_id"], b["terbuka"]) for b in rows] == [("buat", s1["id"], KSC, True)]
    jejak = await db.audit_logs.find_one({"action": "customer_created", "entity_id": c["id"]}, {"_id": 0})
    assert jejak, "jejak customer_created tidak ada"


async def test_PLG4_U1b_akun_sales_seed_asli(klien, db, sesi):
    """Akun seed `sales@kainnusantara.id` (bukan akun buatan uji) juga ada di daftar sales KSC."""
    seed = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0})
    r = await klien.post("/api/customers", headers=await sesi("sales@kainnusantara.id"),
                         json=_toko(name="Toko Seed PLG4", pic_name="Wulan", phone="081390000011"))
    assert r.status_code == 200, r.text
    assert r.json()["assigned_sales_id"] == seed["id"]
    assert [b["kind"] for b in await riwayat(db, r.json()["id"])] == ["buat"]


# ═══ U2 — nama toko = PIC ══════════════════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U2_nama_sama_pic(klien, db, uji):
    sebelum = await db.customers.count_documents({})
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Christine", pic_name="christine", phone="081390000021"))
    _galat(r, "NAMA_SAMA_PIC", 400)
    assert await db.customers.count_documents({}) == sebelum


# ═══ U3 — kembar lintas PT: peringatan + alasan ════════════════════════════════════════════════════════════════════
async def test_PLG4_U3_kembar_peringatan(klien, db, uji):
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Kembar Satu", pic_name="Ani", phone="081390000031"))
    assert r.status_code == 200, r.text
    asal = r.json()
    baru = _toko(name="Toko Kembar Dua", pic_name="Budi", phone="+62 813-9000-0031", city="Cimahi")
    r = await klien.post("/api/customers", headers=uji["hk"], json=baru)
    d = _galat(r, "KEMUNGKINAN_KEMBAR", 409)
    # Hitungan tangan: "+62 813-9000-0031" → 6281390000031 = HP toko KSC → satu cocokan, sebab hp saja (nama beda).
    assert len(d["kembar"]) == 1, d
    k = d["kembar"][0]
    assert set(k) == KOLOM_KEMBAR                          # tanpa angka uang
    assert (k["id"], k["entity_id"], k["sebab"]) == (asal["id"], KSC, ["hp"])
    assert k["assigned_sales_name"] == uji["s1"]["name"] and k["entity_name"] == await _pt(db, KSC)
    assert await db.customers.count_documents({"name": "Toko Kembar Dua"}) == 0
    # alasan < 5 huruf → tetap ditolak
    r = await klien.post("/api/customers", headers=uji["hk"], json={**baru, "alasan_kembar": "ok 123"})
    _galat(r, "KEMUNGKINAN_KEMBAR", 409)
    r = await klien.post("/api/customers", headers=uji["hk"], json={**baru, "alasan_kembar": "cabang lain, beda pemilik"})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert c["entity_id"] == KANDA and c["assigned_sales_id"] == uji["sk"]["id"]
    akui = c["kembar_diakui"]
    assert akui["alasan"] == "cabang lain, beda pemilik" and akui["ids"] == [asal["id"]]
    assert akui["oleh_id"] == uji["sk"]["id"] and akui["pada"]
    jejak = await db.audit_logs.find_one({"action": "customer_created", "entity_id": c["id"]}, {"_id": 0})
    assert jejak["reason"] == "cabang lain, beda pemilik"


async def test_PLG4_U3b_kembar_nama_kota(klien, db, uji):
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Sinar Jaya", pic_name="Ani", phone="081390000032"))
    assert r.status_code == 200, r.text
    # "TOKO SINAR JAYA" → kunci "sinar jaya" sama; kota sama (Bandung) → peringatan nama_kota, HP berbeda.
    r = await klien.post("/api/customers", headers=uji["hk"],
                         json=_toko(name="TOKO SINAR JAYA", pic_name="Budi", phone="081390000033"))
    d = _galat(r, "KEMUNGKINAN_KEMBAR", 409)
    assert [k["sebab"] for k in d["kembar"]] == [["nama_kota"]]


# ═══ U4 — pengaturan "Tolak" per PT ════════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U4_kembar_tolak(klien, db, uji):
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Tolak Satu", pic_name="Ani", phone="081390000041"))
    assert r.status_code == 200, r.text
    r = await _setel(klien, uji["adm"], "pelanggan.hp_kembar", "tolak", KANDA)
    assert r.status_code == 200, r.text
    try:
        baru = _toko(name="Toko Tolak Dua", pic_name="Budi", phone="081390000041", alasan_kembar="cabang lain sungguh")
        r = await klien.post("/api/customers", headers=uji["hk"], json=baru)
        _galat(r, "KEMBAR_DITOLAK", 409)
        # PT lain tak terpengaruh: KSC tetap "Beri peringatan".
        r = await klien.post("/api/customers", headers=uji["h2"],
                             json=_toko(name="Toko Tolak Tiga", pic_name="Citra", phone="081390000041"))
        _galat(r, "KEMUNGKINAN_KEMBAR", 409)
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.hp_kembar", KANDA)


# ═══ U5 — sales pembuat = pemegang ═════════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U5_pembuat_pemegang(klien, db, uji):
    s2 = uji["s2"]
    tim = [{"sales_id": s2["id"], "name": s2["name"], "role": "pic", "split_pct": 100}]
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Pemegang", pic_name="Ani", phone="081390000051", sales_team=tim))
    _galat(r, "PEMBUAT_PEMEGANG", 400)
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Pemegang", pic_name="Ani", phone="081390000051",
                                    assigned_sales_id=s2["id"]))
    _galat(r, "PEMBUAT_PEMEGANG", 400)
    # Pendamping boleh sales lain (aktif di daftar sales PT): pemegang tetap pembuatnya.
    tim = [{"sales_id": uji["s1"]["id"], "role": "pic", "split_pct": 70}, {"sales_id": s2["id"], "split_pct": 30}]
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Pemegang", pic_name="Ani", phone="081390000051", sales_team=tim))
    assert r.status_code == 200, r.text
    assert r.json()["assigned_sales_id"] == uji["s1"]["id"]
    # Admin: pemegang wajib aktif di daftar sales PT pelanggan.
    r = await klien.post("/api/customers", headers=uji["adm"],
                         json=_toko(name="Toko Admin Salah", pic_name="Ani", phone="081390000052",
                                    assigned_sales_id=uji["sk"]["id"], entity_id=KSC))
    d = _galat(r, "SALES_BUKAN_DAFTAR", 400)
    assert d["message"] == f"{uji['sk']['name']} bukan sales aktif di {await _pt(db, KSC)}."


# ═══ U6 — data lama yang belum rapi tetap bisa disunting (Review Focus 4) ══════════════════════════════════════════
async def test_PLG4_U6_patch_data_lama_tanpa_paksa(klien, db, uji):
    lama = await pelanggan(db, nama="Bu Rina", sales_id=uji["s1"]["id"], phone="081290001111", type="Retailer",
                           segment="Retailer", sales_pic="Sales Lama")
    await db.customers.update_one({"id": lama["id"]}, {"$unset": {"name_key": ""}})
    # Nama = PIC ("Bu Rina"), HP 08…, tanpa name_key, segmen di luar daftar, type & sales_pic terisi, tanpa riwayat.
    r = await klien.patch(f"/api/customers/{lama['id']}", headers=uji["h1"], json={"data": {"tags": ["vip"]}})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": lama["id"]}, {"_id": 0})
    assert c["tags"] == ["vip"]
    assert (c["phone"], c["name"], c["segment"], c["type"]) == ("081290001111", "Bu Rina", "Retailer", "Retailer")
    assert "name_key" not in c
    assert await riwayat(db, lama["id"]) == []
    # Isian yang dikirim apa adanya (tidak berubah) juga tidak memicu aturan.
    r = await klien.patch(f"/api/customers/{lama['id']}", headers=uji["h1"],
                          json={"data": {"name": "Bu Rina", "phone": "081290001111", "pic_name": "Bu Rina",
                                         "tags": ["vip", "lama"]}})
    assert r.status_code == 200, r.text
    assert (await db.customers.find_one({"id": lama["id"]}, {"_id": 0}))["phone"] == "081290001111"


async def test_PLG4_U6b_patch_aturan_field_berubah(klien, db, uji):
    a = await pelanggan(db, nama="Toko Ubah Satu", sales_id=uji["s1"]["id"], phone="6281390000061")
    b = await pelanggan(db, nama="Toko Ubah Dua", sales_id=uji["s1"]["id"], phone="6281390000062")
    r = await klien.patch(f"/api/customers/{a['id']}", headers=uji["h1"], json={"data": {"name": "Bu Rina"}})
    _galat(r, "NAMA_SAMA_PIC", 400)                       # PIC fixture = "Bu Rina"
    # HP sendiri (bentuk lain) tidak dianggap kembar dengan dirinya; HP toko lain → peringatan.
    r = await klien.patch(f"/api/customers/{a['id']}", headers=uji["h1"], json={"data": {"phone": "0813 9000 0061"}})
    assert r.status_code == 200, r.text
    r = await klien.patch(f"/api/customers/{a['id']}", headers=uji["h1"], json={"data": {"phone": "081390000062"}})
    d = _galat(r, "KEMUNGKINAN_KEMBAR", 409)
    assert [k["id"] for k in d["kembar"]] == [b["id"]]
    r = await klien.patch(f"/api/customers/{a['id']}", headers=uji["h1"],
                          json={"data": {"phone": "081390000062", "name": "toko ubah satu baru",
                                         "alasan_kembar": "pemilik sama, dua toko"}})
    assert r.status_code == 200, r.text
    c = await db.customers.find_one({"id": a["id"]}, {"_id": 0})
    assert (c["phone"], c["name"], c["name_key"]) == ("6281390000062", "Toko Ubah Satu Baru", "ubah satu baru")
    assert c["kembar_diakui"]["ids"] == [b["id"]]
    jejak = await db.audit_logs.find_one({"action": "customer_updated", "entity_id": a["id"]}, {"_id": 0},
                                         sort=[("timestamp", -1)])
    assert jejak and jejak["before"]["phone"] == "6281390000061"


# ═══ U7 — kunci terlarang di PATCH ═════════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U7_patch_field_terlarang(klien, db, uji):
    cus = await pelanggan(db, nama="Toko Terlarang", sales_id=uji["s1"]["id"])
    url = f"/api/customers/{cus['id']}"
    for isi in ({"entity_id": KANDA}, {"assigned_sales_id": uji["s2"]["id"]}, {"assigned_sales_name": "X"},
                {"sales_pic": "X"}):
        _galat(await klien.patch(url, headers=uji["adm"], json={"data": isi}), "LEWAT_PINDAH_SALES", 400)
    # G2-A (keputusan pemilik S2): kota & wilayah = domisili dan diubah di sini; yang lewat daftar alamat hanya alamat kirim.
    _galat(await klien.patch(url, headers=uji["adm"], json={"data": {"addresses": []}}), "LEWAT_ALAMAT", 400)
    for f in ("type", "customer_group_id", "allocation_policy", "credit_limit"):
        r = await klien.patch(url, headers=uji["adm"], json={"data": {f: "Retail"}})
        assert r.status_code == 400 and r.json()["detail"] == {
            "code": "FIELD_USANG", "message": f"Isian {f} tidak dipakai lagi."}, r.text
    r = await klien.patch(url, headers=uji["adm"], json={"data": {"tidak_dikenal": 1}})
    assert r.status_code == 422, r.text                    # extra="forbid"
    r = await klien.patch(url, headers=uji["adm"], json={"data": {"segment": "Grosir"}})
    assert r.status_code == 422, r.text                    # segmen tertutup
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    assert (c["entity_id"], c["assigned_sales_id"], c["city"]) == (KSC, uji["s1"]["id"], "Bandung")


# ═══ U8 — tim sales lewat PATCH ════════════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U8_patch_tim(klien, db, uji):
    s1, s2, sk = uji["s1"], uji["s2"], uji["sk"]
    tim = [{"sales_id": s1["id"], "name": s1["name"], "role": "pic", "split_pct": 60.0},
           {"sales_id": s2["id"], "name": s2["name"], "role": "co", "split_pct": 40.0}]
    cus = await pelanggan(db, nama="Toko Tim", sales_id=s1["id"], team=tim)
    url = f"/api/customers/{cus['id']}"
    ubah = [{**tim[0], "split_pct": 50.0}, {**tim[1], "split_pct": 50.0}]
    r = await klien.patch(url, headers=uji["h2"], json={"data": {"sales_team": ubah}})
    assert r.status_code == 403, r.text                    # pendamping bukan pemegang, tanpa sales_force.assign
    # Pendamping tetap boleh mengubah isian lain (tim dikirim apa adanya = tidak berubah).
    r = await klien.patch(url, headers=uji["h2"], json={"data": {"tags": ["grosir"], "sales_team": tim}})
    assert r.status_code == 200, r.text
    asing = [{**tim[0], "split_pct": 50.0}, {"sales_id": sk["id"], "role": "co", "split_pct": 50.0}]
    d = _galat(await klien.patch(url, headers=uji["h1"], json={"data": {"sales_team": asing}}), "SALES_BUKAN_DAFTAR", 400)
    assert d["message"] == f"{sk['name']} bukan sales aktif di {await _pt(db, KSC)}."
    ganti_pic = [{**tim[0], "role": "co"}, {**tim[1], "role": "pic"}]
    _galat(await klien.patch(url, headers=uji["h1"], json={"data": {"sales_team": ganti_pic}}), "LEWAT_PINDAH_SALES", 400)
    r = await klien.patch(url, headers=uji["h1"], json={"data": {"sales_team": ubah}})
    assert r.status_code == 200, r.text                    # pemegang mengubah porsi
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    # Hitungan tangan: 60/40 → 50/50; PIC tetap S1; total 100.
    assert [(m["sales_id"], m["role"], m["split_pct"]) for m in c["sales_team"]] == [
        (s1["id"], "pic", 50.0), (s2["id"], "co", 50.0)]
    assert c["assigned_sales_id"] == s1["id"]


# ═══ U10 — kode bentrok `uq_code` → nomor baru (paling banyak 3 kali) ═══════════════════════════════════════════════
async def test_PLG4_U10_kode_bentrok_diulang(klien, db, uji, monkeypatch):
    from services import customer_write_service as cws
    terpakai = (await db.customers.find_one({"code": {"$regex": "^CUST-"}}, {"_id": 0, "code": 1}))["code"]
    asli = cws.next_doc_number
    keluar = []

    async def _nomor(*a, **kw):     # deret tertinggal: nomor pertama sudah dipakai pelanggan lain
        kode = terpakai if not keluar else await asli(*a, **kw)
        keluar.append(kode)
        return kode
    monkeypatch.setattr(cws, "next_doc_number", _nomor)
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Kode Bentrok", pic_name="Ani", phone="081390000101"))
    assert r.status_code == 200, r.text
    # Hitungan tangan: percobaan 1 = kode terpakai (bentrok) → percobaan 2 = nomor baru dari deret → 2 nomor diambil.
    assert len(keluar) == 2 and r.json()["code"] == keluar[1] != terpakai
    assert await db.customers.count_documents({"code": terpakai}) == 1

    async def _selalu(*a, **kw):
        return terpakai
    monkeypatch.setattr(cws, "next_doc_number", _selalu)
    r = await klien.post("/api/customers", headers=uji["h1"],
                         json=_toko(name="Toko Kode Bentrok Dua", pic_name="Ani", phone="081390000102"))
    assert r.status_code == 409, r.text                    # 3 kali bentrok → berhenti berkalimat, bukan 500
    assert await db.customers.count_documents({"name": "Toko Kode Bentrok Dua"}) == 0


# ═══ U11 — kebijakan dinilai atas SEMUA cocokan (batas 20 hanya untuk daftar tampil) ═══════════════════════════════
async def test_PLG4_U11_tolak_tidak_terdorong_batas_daftar(klien, db, uji):
    # 21 toko lama ber-nama + kota sama (lebih tua) dan 1 toko ber-HP sama (paling baru). Dulu daftar dipotong 20 baris
    # urut tertua SEBELUM kebijakan dinilai → cocokan HP (tolak) terbuang, alasan meloloskan.
    for i in range(21):
        await pelanggan(db, nama="Toko Ramai PLG4", sales_id=uji["s1"]["id"], city="Kota Bandung",
                        created_at=f"2026-01-{i + 1:02d}", phone=f"62813900002{i:02d}")
    hp = await pelanggan(db, nama="Toko Lain PLG4", sales_id=uji["s1"]["id"], phone="6281390000111")
    r = await _setel(klien, uji["adm"], "pelanggan.hp_kembar", "tolak", KSC)
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/customers", headers=uji["h1"], json=_toko(
            name="toko ramai plg4", pic_name="Ani", phone="081390000111", alasan_kembar="cabang baru di pasar"))
        d = _galat(r, "KEMBAR_DITOLAK", 409)
        # Hitungan tangan: 21 nama_kota + 1 hp = 22 cocokan; tampil paling banyak 20, yang ditolak (hp) di depan.
        assert len(d["kembar"]) == 20 and d["kembar"][0]["id"] == hp["id"] and d["kembar"][0]["sebab"] == ["hp"]
        assert await db.customers.count_documents({"name": "Toko Ramai Plg4"}) == 0
    finally:
        await _cabut(klien, uji["adm"], "pelanggan.hp_kembar", KSC)


# ═══ U12 — tim sales: tulisan bersyarat pemegang (pindah sales menyela) ═══════════════════════════════════════════
async def test_PLG4_U12_tim_bersaing_dengan_pindah_sales(klien, db, uji, monkeypatch):
    from services import customer_ownership as co
    from services import customer_write_service as cws
    s1, s2 = uji["s1"], uji["s2"]
    tim = [{"sales_id": s1["id"], "name": s1["name"], "role": "pic", "split_pct": 60.0},
           {"sales_id": s2["id"], "name": s2["name"], "role": "co", "split_pct": 40.0}]
    cus = await pelanggan(db, nama="Toko Tim Bersaing", sales_id=s1["id"], team=tim)
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    asli = cws._tim_ubah

    async def _sela(existing, raw, actor):   # sesudah PATCH membaca toko, pindah sales S1 → S2 menang lebih dulu
        out = await asli(existing, raw, actor)
        await co.pindah_pengelola(cus["id"], to_sales_id=s2["id"], reason="pindah di tengah suntingan",
                                  kind="pindah_sales", actor=admin)
        return out
    monkeypatch.setattr(cws, "_tim_ubah", _sela)
    ubah = [{**tim[0], "split_pct": 50.0}, {**tim[1], "split_pct": 50.0}]
    r = await klien.patch(f"/api/customers/{cus['id']}", headers=uji["h1"], json={"data": {"sales_team": ubah}})
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "GANTI_BERSAING",
                                  "message": "Pemegang toko ini baru saja berubah. Muat ulang lalu simpan lagi."}
    c = await db.customers.find_one({"id": cus["id"]}, {"_id": 0})
    # Invarian spec §5.1: PIC tim = pemegang (S2, hasil pindah), bukan tim basi ber-PIC S1.
    pic = [m["sales_id"] for m in c["sales_team"] if m["role"] == "pic"]
    assert c["assigned_sales_id"] == s2["id"] and pic == [s2["id"]], c["sales_team"]


# ═══ U9 — pengaturan pelanggan kembar ══════════════════════════════════════════════════════════════════════════════
async def test_PLG4_U9_pengaturan(klien, uji):
    label = {"pelanggan.hp_kembar": "Bila HP sama dengan pelanggan lain",
             "pelanggan.npwp_kembar": "Bila NPWP sama dengan pelanggan lain"}
    for key, teks in label.items():
        e = registry.get(key)
        assert e is not None, f"{key} belum terdaftar"
        assert (e["group"], e["section"], e["type"], e["default"], e["label"]) == (
            "penjualan", "pelanggan", "enum", "peringatan", teks), key
        assert [o["value"] for o in e["options"]] == ["biarkan", "peringatan", "tolak"]
        assert [o["label"] for o in e["options"]] == ["Biarkan", "Beri peringatan", "Tolak"]
        assert e["scopes"] == ["global", "entity"] and tuple(e["permission"]) == ("settings", "manage")
        assert e["bertanggal"] is False
        assert e["consumers"] == ["services/customer_write_service.py:periksa_kembar"]
        assert {"permission", "scopes", "bertanggal"} <= set(registry.eksplisit(key))
        r = await _setel(klien, uji["adm"], key, "kadang", KSC)
        assert r.status_code == 400, (key, r.text)
    bantuan = registry.get("pelanggan.npwp_kembar")["help"]
    assert "NPWP" in bantuan and "cabang" in bantuan.lower()     # cabang satu usaha biasanya berbagi NPWP
