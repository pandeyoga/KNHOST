"""PLB-T2 (Tahap 2, T1 spec §6.3-§6.4) — penjaga nama toko di pesanan + pemilih toko di server. Lingkungan B.

Data: PT ent_ksc, sales S1 dan S2, admin A, hari ini 2026-12-11. Toko: Michi (S1, Bandung, belanja terakhir
2026-10-12), Sari (S2), Abadi (tanpa pemegang), Umum (shared_walk_in), Nonaktif (inactive), Kanda (di ent_kanda).

Hitung tangan:
  U5 hari sejak belanja Michi = 12 Okt -> 11 Des 2026 = (19 sisa Okt) + 30 (Nov) + 11 (Des) = 60.
  U4 40 toko di KSC: 35 milik S1, 5 milik S2. Halaman 1 (30) = 30 milik S1, total 40 -> has_more. Halaman 2 =
     5 milik S1 + 5 `lain` (S2).
"""
import uuid

import pytest

from pembantu_plg import pelanggan
from services import customer_picker as pk

KSC, KANDA = "ent_ksc", "ent_kanda"
HARI = "2026-12-11"
PESAN = ("Nama toko {nama} belum lengkap (kosong, terlalu pendek, atau sama dengan PIC). "
         "Lengkapi nama toko di CRM & Pelanggan dulu.")


def _u(awal):
    return f"{awal}_plb2_{uuid.uuid4().hex[:8]}"


async def _balans(db, cus, tanggal, ent=KSC):
    await db.customer_balances.insert_one({"customer_id": cus["id"], "entity_id": ent, "last_order_at": tanggal,
                                           "first_order_at": tanggal})


@pytest.fixture(scope="module")
async def uji(db, akun, sesi, kepala_admin):
    async def _s(nama):
        u = await akun("sales", entitas=(KSC,))
        await db.users.update_one({"id": u["id"]}, {"$set": {"name": nama}})
        return {**u, "name": nama}
    s1, s2 = await _s("Sales S1 PLB2"), await _s("Sales S2 PLB2")
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    return {"s1": s1, "s2": s2, "adm": adm, "h_adm": kepala_admin, "h_s1": await sesi(s1)}


@pytest.fixture(scope="module")
async def toko(db, uji):
    t = {}
    t["michi"] = await pelanggan(db, nama="Michi PLB2", sales_id=uji["s1"]["id"], code="MCH-PLB2",
                                 phone="6281234567890")
    await _balans(db, t["michi"], "2026-10-12")
    t["sari"] = await pelanggan(db, nama="Sari PLB2", sales_id=uji["s2"]["id"])
    t["abadi"] = await pelanggan(db, nama="Abadi PLB2")
    t["umum"] = await pelanggan(db, nama="Umum PLB2", shared_walk_in=True)
    t["nonaktif"] = await pelanggan(db, nama="Nonaktif PLB2", status="inactive")
    t["digabung"] = await pelanggan(db, nama="Digabung PLB2", status="merged")
    t["blokir"] = await pelanggan(db, nama="Blokir PLB2", status="blocked", sales_id=uji["s1"]["id"])
    t["kanda"] = await pelanggan(db, nama="Kanda PLB2", ent=KANDA)
    return t


async def test_PLB2_U1_nama_toko_di_pesanan(klien, db, uji):
    from fastapi import HTTPException
    from services.customer_order_guard import periksa_pelanggan_pesanan
    cus = await pelanggan(db, nama="Christine", pic_name="Christine", sales_id=uji["s1"]["id"])
    body = {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
            "payment_term_code": "NET30", "items": [{"product_id": "prd_x", "quantity": 1, "unit": "meter"}]}
    r = await klien.post("/api/sales-orders", headers=uji["h_adm"], json=body)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {"code": "NAMA_TOKO_BELUM_SAH", "message": PESAN.format(nama="Christine")}
    await periksa_pelanggan_pesanan(cus, uji["adm"], KSC, pengganti_retur=True)   # lanjutan tetap lolos
    umum = await pelanggan(db, nama="X", pic_name="X", shared_walk_in=True)
    await periksa_pelanggan_pesanan(umum, uji["adm"], KSC)                       # pelanggan umum lolos
    ok = await pelanggan(db, nama="Toko Michi Dua", pic_name="Christine", sales_id=uji["s1"]["id"])
    await periksa_pelanggan_pesanan(ok, uji["adm"], KSC)                         # nama sah lolos
    with pytest.raises(HTTPException) as e:
        await periksa_pelanggan_pesanan(cus, uji["adm"], KSC)
    assert e.value.status_code == 409


async def test_PLB2_U2_baris_terkunci_tanpa_detail(db, uji, toko):
    t = toko
    rows = {r["id"]: r for r in (await pk.cari_toko(uji["s1"], [KSC], q="PLB2", page_size=200, hari_ini=HARI))["items"]}
    m = rows[t["michi"]["id"]]
    assert (m["relasi"], m["bisa_pilih"], m["kunci"]) == ("milik", True, "")
    assert m["addresses"] and m["phone"] == "6281234567890"
    assert m["pic_name"] == "Bu Rina"                                     # PLB-T3 perbaikan: kartu checkout membaca PIC dari baris
    s = rows[t["sari"]["id"]]
    assert (s["relasi"], s["bisa_pilih"], s["kunci"]) == ("lain", False, "TOKO_SALES_LAIN")
    assert s["assigned_sales_name"] == "Sales S2 PLB2"
    assert m["tax_profile"] == {"always_tax_invoice": False} and "for_order" not in m
    for k in ("pic_name", "phone", "addresses", "sales_team", "segment", "status", "shared_walk_in", "tax_profile",
              "for_order", "credit_limit"):
        assert k not in s, k
    a = rows[t["abadi"]["id"]]
    assert (a["relasi"], a["bisa_pilih"], a["kunci"]) == ("lepas", False, "TOKO_LEPAS") and not ({"pic_name", "phone", "addresses", "tax_profile"} & set(a))
    u = rows[t["umum"]["id"]]
    assert (u["relasi"], u["bisa_pilih"], u["kunci"]) == ("umum", True, "")
    adm = {r["id"]: r for r in (await pk.cari_toko(uji["adm"], [KSC], q="PLB2", page_size=200, hari_ini=HARI))["items"]}
    assert (adm[t["sari"]["id"]]["relasi"], adm[t["sari"]["id"]]["bisa_pilih"]) == ("akses", True)
    # M3: pengguna PT boleh memesan toko lepas (sama dengan penjaga pesanan); sales tetap terkunci
    ab = adm[t["abadi"]["id"]]
    assert (ab["relasi"], ab["bisa_pilih"], ab["kunci"]) == ("lepas", True, "") and ab["addresses"]
    assert "addresses" not in a


async def test_PLB2_U3_cari(db, uji, toko):
    t = toko
    async def ids(q):
        return {r["id"] for r in (await pk.cari_toko(uji["s1"], [KSC], q=q, hari_ini=HARI))["items"]}
    assert t["michi"]["id"] in await ids("michi plb2")
    assert t["michi"]["id"] in await ids("0812-3456-7890")
    assert await ids("MCH-PL") >= {t["michi"]["id"]}
    assert await ids("(.*") == set()   # regex di-escape: tidak galat, tidak cocok apa pun


async def test_PLB2_U4_urutan_halaman(db, uji):
    await db.customers.delete_many({"name_key": {"$regex": "^halaman"}})
    sid = uji["s1"]["id"]
    for i in range(35):
        await pelanggan(db, nama=f"Halaman A{i:02d}", sales_id=sid, ent="ent_halaman")
    for i in range(5):
        await pelanggan(db, nama=f"Halaman B{i:02d}", sales_id=uji["s2"]["id"], ent="ent_halaman")
    await db.business_entities.update_one({"id": "ent_halaman"}, {"$set": {"id": "ent_halaman", "name": "PT Halaman",
                                                                          "status": "active"}}, upsert=True)
    p1 = await pk.cari_toko(uji["s1"], ["ent_halaman"], q="halaman", page=1, page_size=30, hari_ini=HARI)
    assert (p1["total"], p1["has_more"], len(p1["items"])) == (40, True, 30)
    assert {r["relasi"] for r in p1["items"]} == {"milik"}
    p2 = await pk.cari_toko(uji["s1"], ["ent_halaman"], q="halaman", page=2, page_size=30, hari_ini=HARI)
    assert [r["relasi"] for r in p2["items"]] == ["milik"] * 5 + ["lain"] * 5 and p2["has_more"] is False
    assert p2["items"][0]["entity_name"] == "PT Halaman"


async def test_PLB2_U5_belanja_terakhir(db, uji, toko):
    t = toko
    r = next(x for x in (await pk.cari_toko(uji["s1"], [KSC], q="Michi PLB2", hari_ini=HARI))["items"]
             if x["id"] == t["michi"]["id"])
    assert (r["last_order_at"], r["hari_sejak_belanja"]) == ("2026-10-12", 60)
    s = next(x for x in (await pk.cari_toko(uji["s1"], [KSC], q="Sari PLB2", hari_ini=HARI))["items"]
             if x["id"] == t["sari"]["id"])
    assert (s["last_order_at"], s["hari_sejak_belanja"], s["verification_status"]) == ("", None, "belum")


async def test_PLB2_U6_cakupan(db, uji, klien, toko):
    t = toko
    ids = {r["id"] for r in (await pk.cari_toko(uji["adm"], [KSC, KANDA], q="PLB2", page_size=200,
                                                hari_ini=HARI))["items"]}
    assert t["blokir"]["id"] in ids and t["kanda"]["id"] in ids
    assert not ({t["nonaktif"]["id"], t["digabung"]["id"]} & ids)
    only = {r["id"] for r in (await pk.cari_toko(uji["adm"], [KSC], q="PLB2", page_size=200, hari_ini=HARI))["items"]}
    assert t["kanda"]["id"] not in only
    r = await klien.get("/api/customer-picker?q=Kanda%20PLB2", headers=uji["h_adm"])
    assert r.status_code == 200 and r.json()["total"] == 0, r.text   # PT aktif KSC: Kanda tak muncul
    r = await klien.get("/api/customer-picker?q=Michi%20PLB2&entity_id=ent_kanda", headers=uji["h_s1"])
    assert r.status_code == 403


# ═══ Review akhir I5 — toko tanpa `name_key` (data lama) tetap ditemukan lewat nama ═══════════════════════════════
async def test_PLB2_U7_cari_toko_tanpa_name_key(db, uji):
    lama = await pelanggan(db, nama="Toko Lawas Michiko PLB2", sales_id=uji["s1"]["id"])
    kosong = await pelanggan(db, nama="Toko Kunci Kosong PLB2", sales_id=uji["s1"]["id"])
    await db.customers.update_one({"id": lama["id"]}, {"$unset": {"name_key": ""}})
    await db.customers.update_one({"id": kosong["id"]}, {"$set": {"name_key": ""}})

    async def ids(q):
        return {r["id"] for r in (await pk.cari_toko(uji["s1"], [KSC], q=q, hari_ini=HARI))["items"]}
    assert lama["id"] in await ids("lawas mich")      # potongan nama, huruf kecil
    assert lama["id"] in await ids("MICHIKO")         # tanpa beda huruf besar-kecil
    assert kosong["id"] in await ids("kunci kosong")  # `name_key` kosong juga
    assert lama["id"] not in await ids("(.*")          # regex di-escape
    assert lama["id"] not in await ids("tidak ada")
