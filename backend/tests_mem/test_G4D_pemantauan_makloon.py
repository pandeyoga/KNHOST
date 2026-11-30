"""G4-D — pemantauan makloon + stok WIP di mitra (docs/superpowers/plans/2026-11-29-g4-d-pemantauan-makloon.md).

Sisa MK-4 sesudah G2-F: posisi per ARTIKEL lewat satu fungsi agregat (`agregat_posisi`, dipakai nanti MK-1/MK-5), riwayat
catatan progres + lampiran opsional, rantai artikel dengan posisi tiap mata rantai, dan kolom posisi/tenggat Tanya KN.
PT uji `ent_ksc`, admin seed. Fixture = disisipkan langsung (SPK di mitra + roll `subcon`, master produk/template); alur
= lewat API.
"""
import uuid

import pytest

from core_utils import now_iso
from test_G2F_stok_wip_mitra import (KANDA, KSC, hari_ini, posisi, rantai, tambah_hari)  # noqa: F401


def uid(awalan: str) -> str:
    return f"{awalan}_g4d_{uuid.uuid4().hex[:8]}"


async def spk_fix(db, d, *, nomor, mitra, nama_mitra, artikel, nama_artikel, produk_bahan, qty=300.0, tenggat="",
                  unit="kg", entity=KSC, kirim_hari_lalu=3, output_produk="", status="in_process"):
    """Fixture: SPK satu langkah di mitra + satu roll `subcon` (qty × Rp 1.000)."""
    import datetime as _dt
    mko = uid("mko")
    kirim = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=kirim_hari_lalu)).isoformat()
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": nomor, "entity_id": entity, "status": status, "line_code": "",
        "final_output_product_id": artikel, "final_output_name": nama_artikel, "timeline": [], "created_at": now_iso(),
        "steps": [{
            "seq": 1, "status": "issued", "issue_ref": f"{mko}:1", "issued_at": kirim, "makloon_id": mitra,
            "makloon_name": nama_mitra, "stage_label": "Tenun", "input_product_id": produk_bahan,
            "output_product_id": output_produk or artikel, "input_name": "Bahan uji", "input_unit": unit,
            "input_qty": qty, "output_unit": "yard", "expected_output_qty": qty * 5, "due_date": tenggat,
            "due_basis": "kontrak" if tenggat else ""}]})
    await db.inventory_rolls.insert_one({
        "id": uid("roll"), "roll_no": f"RS-{mko[-6:]}", "product_id": produk_bahan, "warehouse_id": d["wh"],
        "owner_entity_id": entity, "entity_id": entity, "unit": unit, "status": "subcon", "length_initial": qty,
        "length_remaining": qty, "unit_cost": 1000.0, "lot": f"LS-{mko[-6:]}", "created_at": now_iso(),
        "bucket_ref": {"type": "subcon", "id": f"{mko}:1", "mko_id": mko, "step": 1}})
    return mko


# ═══ Task 1 — posisi per artikel + fungsi agregat bersama ═════════════════════════════════════════════

async def test_G4D_T1_U1_per_artikel_menjumlah_sama_dengan_per_mitra_dan_baris(klien, kepala_admin, db, rantai):
    """Tiga SPK di mitra: artikel V (300 + 200 kg; satu lewat tenggat) dan artikel G (100 kg), dua mitra. Per artikel:
    V = 2 SPK, 500 kg, 2 roll, Rp 500.000, 1 lewat; G = 1 SPK, 100 kg, Rp 100.000. Σ per_artikel = Σ per_mitra = Σ baris."""
    d = rantai
    t = d["t"]
    mx, my = f"mX_g4d_{t}", f"mY_g4d_{t}"
    a = await spk_fix(db, d, nomor=f"G4DU1A-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"], tenggat=tambah_hari(hari_ini(), -1))
    b = await spk_fix(db, d, nomor=f"G4DU1B-{t}", mitra=my, nama_mitra=f"Mitra Y {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"], qty=200.0)
    c = await spk_fix(db, d, nomor=f"G4DU1C-{t}", mitra=mx, nama_mitra=f"Mitra X {t}", artikel=d["g"],
                      nama_artikel="Artikel G", produk_bahan=d["y"], qty=100.0)
    j = await posisi(klien, kepala_admin, q="G4DU1")
    assert {x["mko_id"] for x in j["items"]} == {a, b, c}
    per = {p["artikel_id"]: p for p in j["per_artikel"]}
    assert set(per) == {d["v"], d["g"]}
    pv, pg = per[d["v"]], per[d["g"]]
    assert (pv["artikel_nama"], pv["spk"], pv["sisa"], pv["sisa_roll"], pv["nilai_di_mitra"], pv["lewat"]) == (
        "Artikel V", 2, [{"unit": "kg", "qty": 500.0}], 2, 500_000.0, 1), pv
    assert (pg["spk"], pg["sisa"], pg["sisa_roll"], pg["nilai_di_mitra"], pg["lewat"]) == (
        1, [{"unit": "kg", "qty": 100.0}], 1, 100_000.0, 0), pg
    # nilai tertinggi dulu (izin nilai ada) — V sebelum G
    assert [p["artikel_id"] for p in j["per_artikel"]] == [d["v"], d["g"]]
    for kolom in ("spk", "sisa_roll", "nilai_di_mitra", "lewat"):
        assert round(sum(p[kolom] for p in j["per_artikel"]), 2) == round(sum(m[kolom] for m in j["per_mitra"]), 2), kolom
    assert sum(p["baris"] for p in j["per_artikel"]) == j["total"] == 3
    # baris membawa artikel & produk keluaran (bahan MK-1/MK-5)
    (rb,) = [x for x in j["items"] if x["mko_id"] == c]
    assert (rb["artikel_id"], rb["artikel_nama"], rb["output_product_id"], rb["input_product_id"]) == (
        d["g"], "Artikel G", d["g"], d["y"])


async def test_G4D_T1_U2_saring_per_artikel(klien, kepala_admin, db, rantai):
    d = rantai
    t = d["t"]
    a = await spk_fix(db, d, nomor=f"G4DU2A-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["v"],
                      nama_artikel="Artikel V", produk_bahan=d["y"])
    b = await spk_fix(db, d, nomor=f"G4DU2B-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["g"],
                      nama_artikel="Artikel G", produk_bahan=d["y"])
    j = await posisi(klien, kepala_admin, q="G4DU2", artikel=d["g"])
    assert [x["mko_id"] for x in j["items"]] == [b] and j["ringkasan"]["baris"] == 1
    assert [p["artikel_id"] for p in j["per_artikel"]] == [d["g"]]
    assert a not in [x["mko_id"] for x in j["items"]]
    kosong = await posisi(klien, kepala_admin, q="G4DU2", artikel="tidak-ada")
    assert kosong["items"] == [] and kosong["per_artikel"] == []


async def test_G4D_T1_U3_tanpa_izin_nilai_dan_agregat_murni(klien, kepala_admin, db, rantai, akun, sesi,
                                                           peran_tanpa_acuan):
    """Tanpa `costing.view`: nilai per artikel `None`, urutan kelompok = nama (tidak membocorkan peringkat nilai).
    `agregat_posisi` murni: kunci asing → ValueError; kunci `tahap` mengelompokkan per label tahap; baris tanpa artikel
    → kelompok "Tanpa artikel"."""
    d = rantai
    t = d["t"]
    await spk_fix(db, d, nomor=f"G4DU3A-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["v"],
                  nama_artikel="Zeta", produk_bahan=d["y"], qty=900.0)
    await spk_fix(db, d, nomor=f"G4DU3B-{t}", mitra=f"mX_g4d_{t}", nama_mitra=f"Mitra X {t}", artikel=d["g"],
                  nama_artikel="Alfa", produk_bahan=d["y"], qty=10.0)
    lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau Artikel G4D")
    h = await sesi(await akun(lihat))
    j = await posisi(klien, h, q="G4DU3")
    assert j["nilai_terlihat"] is False
    assert [p["artikel_nama"] for p in j["per_artikel"]] == ["Alfa", "Zeta"]
    assert all(p["nilai_di_mitra"] is None for p in j["per_artikel"])
    assert {p["sisa"][0]["qty"] for p in j["per_artikel"]} == {900.0, 10.0}   # qty tetap terlihat

    from services.makloon_wip_service import agregat_posisi
    baris = [{"mko_id": "a", "artikel_id": "", "artikel_nama": "", "stage_label": "Tenun", "makloon_id": "m",
              "makloon_name": "M", "input_unit": "kg", "sisa_qty": 5.0, "sisa_roll": 1, "nilai_di_mitra": 50.0,
              "status_tenggat": "lewat"},
             {"mko_id": "b", "artikel_id": "x", "artikel_nama": "X", "stage_label": "Celup", "makloon_id": "m",
              "makloon_name": "M", "input_unit": "yard", "sisa_qty": 7.0, "sisa_roll": 2, "nilai_di_mitra": 70.0,
              "status_tenggat": "aman"}]
    with pytest.raises(ValueError):
        agregat_posisi(baris, "bukan-kunci")
    art = {p["kunci_nama"]: p for p in agregat_posisi(baris, "artikel")}
    assert set(art) == {"Tanpa artikel", "X"} and art["Tanpa artikel"]["lewat"] == 1
    tahap = {p["kunci_nama"]: p["sisa_roll"] for p in agregat_posisi(baris, "tahap")}
    assert tahap == {"Tenun": 1, "Celup": 2}
    mitra = agregat_posisi(baris, "mitra")
    assert len(mitra) == 1 and mitra[0]["sisa"] == [{"unit": "kg", "qty": 5.0}, {"unit": "yard", "qty": 7.0}] \
        and mitra[0]["nilai_di_mitra"] == 120.0 and mitra[0]["spk"] == 2


# ═══ Task 2 — riwayat catatan progres + lampiran opsional ═══════════════════════════════════════════════════════════

PNG = b"\x89PNG\r\n\x1a\n" + b"G4D-uji-lampiran" * 8


@pytest.fixture
def simpanan(tmp_path, monkeypatch):
    """Berkas lampiran uji ditulis ke folder sementara, bukan ke `backend/uploads`."""
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    return tmp_path


async def spk_progres(klien, h, d, qty=1000):
    """SPK 3 langkah, langkah 1 dikirim (di mitra) — lewat API utuh."""
    from test_G2F_stok_wip_mitra import buat_spk, kirim, tiga_langkah
    o = await buat_spk(klien, h, d, material=d["y"], qty=qty, steps=tiga_langkah(d))
    return await kirim(klien, h, d, o["id"], 1)


def url_catat(mko, seq):
    return f"/api/makloon-wip/{mko}/steps/{seq}/progress"


def url_riwayat(mko):
    return f"/api/makloon-wip/{mko}/progress"


def url_lampiran(mko, seq, note_id):
    return f"/api/makloon-wip/{mko}/steps/{seq}/progress/{note_id}/lampiran"


async def catat(klien, h, mko, seq=1, **isi):
    r = await klien.post(url_catat(mko, seq), headers=h, json=isi or {"progress_pct": 40, "note": "Tenun jalan"})
    assert r.status_code == 200, r.text
    return r.json()["steps"][seq - 1]["progress_notes"][-1]


async def test_G4D_T2_U1_catat_unggah_lampiran_riwayat_dan_unduh(klien, kepala_admin, db, rantai, akun, sesi,
                                                                 peran_tanpa_acuan, simpanan):
    """MD (peran kustom `makloon_order` view + update) mencatat progres 60 %, mengunggah foto PNG ke catatan itu. Riwayat
    SPK memuat catatan (siapa, kapan, isi) + lampiran (tanpa `path` server); timeline SPK memuat baris lampiran; unduh
    mengembalikan byte yang sama."""
    d = rantai
    o = await spk_progres(klien, kepala_admin, d)
    rid = await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="Pencatat Lampiran G4D")
    u = await akun(rid)
    h = await sesi(u)
    cat = await catat(klien, h, o["id"], 1, progress_pct=60, qty_done=1200, note="Foto mesin tenun")
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=h,
                         files={"file": ("mesin.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    att = r.json()
    assert att["filename"] == "mesin.png" and att["content_type"] == "image/png" and att["size"] == len(PNG)
    assert "path" not in att and att["uploaded_by"] == u["name"]
    j = (await klien.get(url_riwayat(o["id"]), headers=h)).json()
    (c,) = j["catatan"]
    assert (c["id"], c["seq"], c["by"], c["pct"], c["qty_done"], c["note"]) == (
        cat["id"], 1, u["name"], 60, 1200.0, "Foto mesin tenun")
    assert c["stage_label"] and c["makloon_name"] and c["at"]
    (la,) = c["lampiran"]
    assert la["id"] == att["id"] and "path" not in la
    simpan = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0})
    assert any(t.get("event") == "progress_attachment" and "mesin.png" in t["note"] for t in simpan["timeline"])
    dl = await klien.get(f"{url_riwayat(o['id'])}/{cat['id']}/lampiran/{att['id']}", headers=h)
    assert dl.status_code == 200 and dl.content == PNG and dl.headers["content-type"] == "image/png"
    assert "inline" in dl.headers["content-disposition"]
    dl2 = await klien.get(f"{url_riwayat(o['id'])}/{cat['id']}/lampiran/{att['id']}?download=true", headers=h)
    assert "attachment" in dl2.headers["content-disposition"]


async def test_G4D_T2_U2_izin_catatan_milik_langkah_berkas_sah_dan_batas(klien, kepala_admin, db, rantai, akun, sesi,
                                                                       peran_tanpa_acuan, simpanan):
    """Pemegang `view` saja: unggah 403 (berpesan manusia), tetapi riwayat & unduh 200. Catatan yang bukan milik langkah di
    URL → 404; berkas teks berekstensi .png → 400; tipe tak didukung → 400; lampiran ke-4 → 400."""
    d = rantai
    o = await spk_progres(klien, kepala_admin, d)
    cat = await catat(klien, kepala_admin, o["id"], 1)
    lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau Progres G4D")
    hv = await sesi(await akun(lihat))
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=hv, files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 403 and "akses" in r.json()["detail"].lower(), r.text
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                         files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 200, r.text
    att = r.json()
    assert (await klien.get(url_riwayat(o["id"]), headers=hv)).status_code == 200
    assert (await klien.get(f"{url_riwayat(o['id'])}/{cat['id']}/lampiran/{att['id']}", headers=hv)).status_code == 200
    r = await klien.post(url_lampiran(o["id"], 2, cat["id"]), headers=kepala_admin,
                         files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 404, r.text
    r = await klien.post(url_lampiran(o["id"], 1, "mkp_tidak_ada"), headers=kepala_admin,
                         files={"file": ("a.png", PNG, "image/png")})
    assert r.status_code == 404, r.text
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                         files={"file": ("palsu.png", b"ini teks biasa", "image/png")})
    assert r.status_code == 400, r.text
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                         files={"file": ("a.exe", b"MZ....", "application/octet-stream")})
    assert r.status_code == 400, r.text
    for _ in range(2):
        r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                             files={"file": ("b.png", PNG, "image/png")})
        assert r.status_code == 200, r.text
    r = await klien.post(url_lampiran(o["id"], 1, cat["id"]), headers=kepala_admin,
                         files={"file": ("ke4.png", PNG, "image/png")})
    assert r.status_code == 400 and "3" in r.json()["detail"], r.text
    # lampiran milik catatan lain tidak bisa diunduh lewat catatan ini
    cat2 = await catat(klien, kepala_admin, o["id"], 1, progress_pct=70)
    assert (await klien.get(f"{url_riwayat(o['id'])}/{cat2['id']}/lampiran/{att['id']}",
                            headers=kepala_admin)).status_code == 404


async def test_G4D_T2_U3_riwayat_terbaru_dulu_lintas_langkah_dan_cakupan_pt(klien, kepala_admin, db, rantai, akun,
                                                                           sesi, peran_tanpa_acuan, simpanan):
    """Riwayat urut terbaru dulu; SPK tanpa catatan → daftar kosong; SPK PT lain tidak terbaca dari sesi KSC."""
    d = rantai
    o = await spk_progres(klien, kepala_admin, d)
    assert (await klien.get(url_riwayat(o["id"]), headers=kepala_admin)).json()["catatan"] == []
    c1 = await catat(klien, kepala_admin, o["id"], 1, progress_pct=10)
    c2 = await catat(klien, kepala_admin, o["id"], 1, progress_pct=50)
    # sisipkan catatan langkah 2 (fixture) yang lebih baru
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 2}, {"$set": {
        "steps.$.progress_notes": [{"id": "mkp_l2", "at": "2999-01-01T00:00:00+00:00", "by": "Uji", "by_id": "x",
                                    "pct": 5, "qty_done": None, "promised_date": "", "note": "langkah dua"}]}})
    urut = [c["id"] for c in (await klien.get(url_riwayat(o["id"]), headers=kepala_admin)).json()["catatan"]]
    assert urut == ["mkp_l2", c2["id"], c1["id"]], urut
    lain = await spk_fix(db, d, nomor=f"G4DU3KD-{d['t']}", mitra="m", nama_mitra="M", artikel=d["v"],
                         nama_artikel="V", produk_bahan=d["y"], entity=KANDA)
    # pelaku yang hanya berhak di PT KSC tidak boleh membaca riwayat SPK milik PT KANDA
    rid = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau KSC G4D")
    hk = await sesi(await akun(rid, entitas=("ent_ksc",)))
    assert (await klien.get(url_riwayat(o["id"]), headers=hk)).status_code == 200
    r = await klien.get(url_riwayat(lain), headers=hk)
    assert r.status_code in (403, 404), r.text
    assert (await klien.get(url_riwayat("tidak-ada"), headers=kepala_admin)).status_code == 404


# ═══ Task 3 — rantai artikel dengan posisi tiap mata rantai ═══════════════════════════════════════════════════════════

@pytest.fixture(scope="module")
async def keluarga(db, rantai):
    """Keluarga artikel (kain dasar, O11-1/O11-2): benang Y ← greige G ← PFD P ← jadi J1; greige G juga kain dasar jadi J2
    (satu greige jadi dua artikel). Satu produk per template. Keluarga lain terpisah: greige Z tanpa kain dasar (putus)."""
    t = uuid.uuid4().hex[:6]
    k = {x: f"{x}_g4dk_{t}" for x in ("ty", "tg", "tp", "tj1", "tj2", "tz", "y", "g", "p", "j1", "j2", "z", "lepas")}
    k["t"] = t
    k["wh"] = rantai["wh"]
    tpl = [("ty", "Benang Keluarga", "yarn", ""), ("tg", "Greige Keluarga", "grey", "ty"),
           ("tp", "PFD Keluarga", "pfd", "tg"), ("tj1", "Jadi Merah Keluarga", "finished", "tp"),
           ("tj2", "Jadi Biru Keluarga", "finished", "tg"), ("tz", "Greige Putus", "grey", "")]
    for kunci, nama, tahap, induk in tpl:
        await db.product_templates.insert_one({"id": k[kunci], "name": nama, "stage": tahap, "status": "active",
                                               "base_fabric_template_id": k[induk] if induk else "",
                                               "created_at": now_iso()})
    prod = [("y", "ty", "yarn", "kg"), ("g", "tg", "grey", "yard"), ("p", "tp", "pfd", "yard"),
            ("j1", "tj1", "finished", "yard"), ("j2", "tj2", "finished", "yard"), ("z", "tz", "grey", "yard"),
            ("lepas", "", "finished", "yard")]
    for kunci, tk, tahap, unit in prod:
        await db.products.insert_one({"id": k[kunci], "sku": f"G4DK-{kunci.upper()}-{t}", "name": f"G4D {kunci} {t}",
                                      "stage": tahap, "template_id": k[tk] if tk else "", "base_unit": unit,
                                      "status": "active", "created_at": now_iso()})
    return k


async def rantai_art(klien, h, product_id, **params):
    r = await klien.get(f"/api/makloon-wip/rantai-artikel/{product_id}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def node(j, template_id):
    (n,) = [x for x in j["nodes"] if x["template_id"] == template_id]
    return n


async def roll_gudang(db, k, product, qty, unit="yard", entity=KSC):
    await db.inventory_rolls.insert_one({
        "id": uid("roll"), "roll_no": f"RG-{uuid.uuid4().hex[:6]}", "product_id": product, "warehouse_id": k["wh"],
        "owner_entity_id": entity, "entity_id": entity, "unit": unit, "status": "available",
        "length_initial": float(qty), "length_remaining": float(qty), "unit_cost": 5000.0, "lot": "LG",
        "created_at": now_iso()})


async def test_G4D_T3_U1_posisi_tiap_mata_rantai_dari_kain_dasar(klien, kepala_admin, db, rantai, keluarga):
    """Dari produk jadi Merah: node benang → greige → PFD → jadi Merah berurut tahap (O11-1); jadi Biru (anak lain dari
    greige) tidak ikut karena bukan leluhur/turunan Merah. SPK tenun benang→greige 300 kg di mitra (tenggat kemarin):
    benang `di_mitra` 300 kg/1 roll/1 SPK/1 lewat/Rp 300.000; greige `menuju` = estimasi 1.500 yd; jadi kosong. Dari produk
    benang: turunannya Merah DAN Biru tampil (O11-2) dan `titik` hanya pada benang."""
    d, k = rantai, keluarga
    t = k["t"]
    mko = await spk_fix(db, d, nomor=f"G4DT3U1-{t}", mitra=f"mT_{t}", nama_mitra=f"Penenun {t}", artikel=k["g"],
                        nama_artikel="Greige Keluarga", produk_bahan=k["y"], qty=300.0, output_produk=k["g"],
                        tenggat=tambah_hari(hari_ini(), -1))
    j = await rantai_art(klien, kepala_admin, k["j1"])
    assert [n["template_id"] for n in j["nodes"]] == [k["ty"], k["tg"], k["tp"], k["tj1"]]
    assert [n["tahap"] for n in j["nodes"]] == ["yarn", "grey", "pfd", "finished"]
    assert [n["titik"] for n in j["nodes"]] == [False, False, False, True]
    assert j["lengkap"] is True and j["nilai_terlihat"] is True
    ny, ng, nj = node(j, k["ty"]), node(j, k["tg"]), node(j, k["tj1"])
    assert (ny["di_mitra"]["qty"], ny["di_mitra"]["roll"], ny["di_mitra"]["spk"], ny["di_mitra"]["lewat"],
            ny["di_mitra"]["nilai_di_mitra"]) == ([{"unit": "kg", "qty": 300.0}], 1, 1, 1, 300_000.0)
    assert ng["menuju"] == {"qty": [{"unit": "yard", "qty": 1500.0}], "spk": 1}
    assert ng["di_mitra"]["spk"] == 0 and nj["di_mitra"]["spk"] == 0 and nj["menuju"]["spk"] == 0
    assert ng["induk"] == [k["ty"]] and ny["anak"] == [k["tg"]]
    assert [p["id"] for p in ny["produk"]] == [k["y"]]
    # dari benang: turunan Merah + Biru
    j2 = await rantai_art(klien, kepala_admin, k["y"])
    assert {n["template_id"] for n in j2["nodes"]} == {k["ty"], k["tg"], k["tp"], k["tj1"], k["tj2"]}
    assert [n["template_id"] for n in j2["nodes"] if n["titik"]] == [k["ty"]]
    assert mko   # SPK fixture dipakai


async def test_G4D_T3_U2_stok_gudang_per_mata_rantai_dan_izin(klien, kepala_admin, db, rantai, keluarga, akun, sesi,
                                                              peran_tanpa_acuan):
    """Greige di gudang (2 roll: 400 + 100 yd; satu roll PT lain tidak ikut) tampil di node greige. Peran `makloon_order.view`
    saja: `gudang` None (stok = izin `inventory.view`), nilai None, tetapi qty di mitra tetap terlihat. Peran dengan
    `inventory.view` melihat gudang tetapi tidak nilai."""
    d, k = rantai, keluarga
    await roll_gudang(db, k, k["g"], 400)
    await roll_gudang(db, k, k["g"], 100)
    await roll_gudang(db, k, k["g"], 9999, entity=KANDA)
    await spk_fix(db, d, nomor=f"G4DT3U2-{k['t']}", mitra=f"mT2_{k['t']}", nama_mitra="Penenun U2", artikel=k["g"],
                  nama_artikel="Greige Keluarga", produk_bahan=k["y"], qty=120.0, output_produk=k["g"])
    j = await rantai_art(klien, kepala_admin, k["j1"])
    assert node(j, k["tg"])["gudang"] == {"qty": [{"unit": "yard", "qty": 500.0}], "roll": 2}
    assert j["gudang_terlihat"] is True
    lihat = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau Rantai G4D")
    h = await sesi(await akun(lihat))
    j = await rantai_art(klien, h, k["j1"])
    assert j["gudang_terlihat"] is False and j["nilai_terlihat"] is False
    assert all(n["gudang"] is None for n in j["nodes"])
    assert all(n["di_mitra"]["nilai_di_mitra"] is None for n in j["nodes"])
    assert node(j, k["ty"])["di_mitra"]["qty"]   # qty di mitra tetap terlihat (SPK dari U1 masih di mitra)
    gud = await peran_tanpa_acuan({"makloon_order": ["view"], "inventory": ["view"]}, label="Pantau Rantai Gudang G4D")
    hg = await sesi(await akun(gud))
    jg = await rantai_art(klien, hg, k["j1"])
    assert node(jg, k["tg"])["gudang"]["roll"] == 2 and jg["nilai_terlihat"] is False


async def test_G4D_T3_U3_keluarga_putus_tanpa_template_tidak_ada_dan_cakupan_pt(klien, kepala_admin, db, rantai,
                                                                               keluarga, akun, sesi, peran_tanpa_acuan):
    """Greige tanpa kain dasar (bukan benang) → `lengkap` false, node tetap tampil; produk tanpa template → satu node
    sendiri, tidak lengkap; id tak ada → 404; SPK PT lain tidak terhitung untuk pelaku yang hanya berhak di KSC;
    pelaku tanpa `makloon_order.view` → 403."""
    d, k = rantai, keluarga
    j = await rantai_art(klien, kepala_admin, k["z"])
    assert j["lengkap"] is False and [n["template_id"] for n in j["nodes"]] == [k["tz"]]
    j = await rantai_art(klien, kepala_admin, k["lepas"])
    assert j["lengkap"] is False and len(j["nodes"]) == 1 and j["nodes"][0]["produk"][0]["id"] == k["lepas"]
    assert (await klien.get("/api/makloon-wip/rantai-artikel/tidak-ada", headers=kepala_admin)).status_code == 404
    await spk_fix(db, d, nomor=f"G4DT3U3KD-{k['t']}", mitra="mK", nama_mitra="Mitra KANDA", artikel=k["z"],
                  nama_artikel="Greige Putus", produk_bahan=k["z"], qty=77.0, entity=KANDA, unit="yard")
    rid = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Pantau KSC Rantai G4D")
    hk = await sesi(await akun(rid, entitas=("ent_ksc",)))
    assert node(await rantai_art(klien, hk, k["z"]), k["tz"])["di_mitra"]["spk"] == 0
    semua = await rantai_art(klien, kepala_admin, k["z"], entity_id="all")
    assert node(semua, k["tz"])["di_mitra"]["spk"] == 1
    tanpa = await peran_tanpa_acuan({"inventory": ["view"]}, label="Tanpa Makloon G4D")
    r = await klien.get(f"/api/makloon-wip/rantai-artikel/{k['z']}", headers=await sesi(await akun(tanpa)))
    assert r.status_code == 403, r.text


# ═══ Task 4 — Tanya KN `makloon_status` memuat posisi & tenggat ═════════════════════════════════════════════════════

async def test_G4D_T4_U1_tanya_kn_makloon_memuat_posisi_dan_tenggat(klien, kepala_admin, db, rantai):
    """Daftar SPK berjalan di Tanya KN memuat kolom Posisi (kalimat yang sama dengan layar Stok di Mitra) dan Tenggat
    (tenggat/janji langkah yang kainnya di mitra); tanpa kolom uang; SPK selesai tetap tidak ikut (SPK batal hanya ikut bila
    bahannya masih di mitra — perbaikan tinjauan akhir G4 M-3, `test_G4fix_MT5_tanya_kn_batal`)."""
    from types import SimpleNamespace
    from services import ai_tools
    d = rantai
    t = d["t"]
    tenggat = tambah_hari(hari_ini(), 4)
    aktif = await spk_fix(db, d, nomor=f"G4DT4A-{t}", mitra=f"mT4_{t}", nama_mitra=f"Penenun T4 {t}", artikel=d["g"],
                          nama_artikel="Greige T4", produk_bahan=d["y"], tenggat=tenggat)
    selesai = await spk_fix(db, d, nomor=f"G4DT4S-{t}", mitra=f"mT4_{t}", nama_mitra=f"Penenun T4 {t}", artikel=d["g"],
                            nama_artikel="Greige T4", produk_bahan=d["y"], status="completed")
    user = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    ctx = SimpleNamespace(allowed_entity_ids=[KSC], active_entity_id=KSC, is_cross_entity=False,
                          can_view_combined=False, view_all=False)
    out = await ai_tools.list_records({"record_type": "makloon_orders", "period": None, "filters": [], "limit": 200},
                                      user, ctx)
    kolom = {c["key"]: c for c in out["columns"]}
    assert "posisi" in kolom and "due" in kolom, list(kolom)
    assert not any(k in kolom for k in ("nilai", "value", "unit_cost", "total", "hpp"))
    baris = {r["number"]: r for r in out["rows"]}
    assert f"G4DT4A-{t}" in baris and f"G4DT4S-{t}" not in baris
    r = baris[f"G4DT4A-{t}"]
    assert f"Penenun T4 {t}" in r["posisi"] and "langkah 1/1" in r["posisi"], r["posisi"]
    assert r["due"] == tenggat and aktif and selesai
