"""PLB-T11 — laporan pergerakan pelanggan (ringkasan per sales, daftar toko, riwayat pindah) + Tanya KN diselaraskan.
Lingkungan B (database tiruan). Hari ini disuntik (`hari_ini` = 2026-12-11; Tanya KN lewat `now_wib` palsu).

Data (PT `ent_ksc`, batas 60 hari bawaan, periode 2026-11-01..2026-11-30). Tanggal `YYYY-MM-DD` di pembantu = pukul 10.00 WIB.
Nilai pesanan = `grand_total` − `ppn_amount` (ekspresi laporan top pelanggan); pembantu `pesanan` memberi PPN 0, jadi
Rp1.000.000 = nilai bersih Rp1.000.000.

  Toko  Pemegang & riwayat                    Belanja (atribusi pesanan = pembuat)        Hitungan tangan (hari ini 2026-12-11)
  A     S1                                    09-01 Rp100.000; 11-05 Rp1.000.000 (S1)     aktif; hari = 11-05 → 12-11 = 25 + 11 = 36
  B     S1, owner_since 2026-01-01            terakhir 09-15 (S1)                          hari = 15 (Sep) + 31 + 30 + 11 = 87 → tanpa_belanja
  C     S2                                    pertama 11-20 Rp500.000 (S2)                 baru; hari = 10 + 11 = 21
  D     S2 lalu lepas 11-10                   —                                            lepas; hari = 20 + 11 = 31 (patokan owner_since 11-10)
  E     S1 lalu S2 11-15                      terakhir 10-20 (S1), Rp300.000 + bayar       hari = 15 + 11 = 26 (patokan owner_since 11-15) → diam
                                              Rp250.000 pada 11-20

Ringkasan: S1 {dipegang A,B = 2; belanja A = 1; tanpa B = 1; baru 0; masuk 0; keluar E = 1}.
           S2 {dipegang C,E = 2; belanja C = 1; tanpa 0; baru C = 1; masuk E = 1; keluar D = 1}. Lepas {dipegang D = 1}.

Review akhir I6 — laporan periode November dibaca PADA akhir periode (2026-11-30, karena hari ini sudah lewat): hari tanpa
belanja daftar toko = A 11-05 → 11-30 = 25; B 09-15 → 11-30 = 15 + 31 + 30 = 76; C 11-20 → 10; D (owner_since 11-10) 20;
E (owner_since 11-15) 15. Status sama (B 76 ≥ 60 tanpa belanja). Tanya KN (`toko_tanpa_belanja`) tetap keadaan hari ini.
"""
import datetime
import types

import pytest

from pembantu_plg import pelanggan, pesanan

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
HARI = "2026-12-11"
DARI, SAMPAI = "2026-11-01", "2026-11-30"
S: dict = {}


def _waktu(tgl: str, jam: str = "03:00:00") -> str:
    return f"{tgl}T{jam}+00:00"


def _baris(cus, *, sales, valid_from, valid_to, kind, terbuka=False, ent=KSC, by="Admin Uji", reason="uji"):
    return {"id": f"coh_plb11_{cus['id']}_{kind}_{valid_from[:10]}", "customer_id": cus["id"], "entity_id": ent,
            "sales_id": sales["id"] if sales else "", "sales_name": sales["name"] if sales else "",
            "valid_from": valid_from, "valid_to": valid_to, "terbuka": terbuka, "kind": kind, "reason": reason,
            "by_id": "adm", "by_name": by, "ref": "", "created_at": valid_from}


@pytest.fixture(scope="module")
async def data(db, akun, kepala_admin):
    from services import customer_balance_service as cbs
    await db.customers.delete_many({})   # basis uji bersih: hanya toko A–E di PT ini
    s1, s2 = await akun("sales", entitas=(KSC,)), await akun("sales", entitas=(KSC,))
    a1, a2 = [(s1["id"], 1.0)], [(s2["id"], 1.0)]
    A = await pelanggan(db, nama="Toko Alfa PLB11", sales_id=s1["id"], created_at="2026-08-01",
                        owner_since=_waktu("2026-08-01"))
    B = await pelanggan(db, nama="Toko Bravo PLB11", sales_id=s1["id"], created_at="2026-01-01",
                        owner_since=_waktu("2026-01-01"))
    C = await pelanggan(db, nama="Toko Citra PLB11", sales_id=s2["id"], created_at="2026-11-18",
                        owner_since=_waktu("2026-11-18"))
    D = await pelanggan(db, nama="Toko Delta PLB11", sales_id="", created_at="2026-08-01",
                        owner_since=_waktu("2026-11-10"))
    E = await pelanggan(db, nama="Toko Eka PLB11", sales_id=s2["id"], created_at="2026-08-01",
                        owner_since=_waktu("2026-11-15"))
    await pesanan(db, A, created_at="2026-09-01", total=100_000, attribution=a1)
    await pesanan(db, A, created_at="2026-11-05", total=1_000_000, attribution=a1)
    await pesanan(db, B, created_at="2026-09-15", total=200_000, attribution=a1)
    await pesanan(db, C, created_at="2026-11-20", total=500_000, attribution=a2)
    so_e = await pesanan(db, E, created_at="2026-10-20", total=300_000, attribution=a1, payments=[
        {"id": "pay_plb11_e", "amount": 250_000.0, "date": "2026-11-20", "method": "transfer", "kind": "kas"}])
    for c in (A, B, C, E):
        await cbs.refresh(c["id"], KSC)
    await db.customer_owner_history.insert_many([
        _baris(A, sales=s1, valid_from=_waktu("2026-08-01"), valid_to=None, kind="buat", terbuka=True),
        _baris(B, sales=s1, valid_from=_waktu("2026-01-01"), valid_to=None, kind="buat", terbuka=True),
        _baris(C, sales=s2, valid_from=_waktu("2026-11-18"), valid_to=None, kind="buat", terbuka=True),
        _baris(D, sales=s2, valid_from=_waktu("2026-08-01"), valid_to=_waktu("2026-11-10"), kind="buat"),
        _baris(D, sales=None, valid_from=_waktu("2026-11-10"), valid_to=None, kind="lepas", terbuka=True,
               by="Sistem", reason="tanpa belanja"),
        _baris(E, sales=s1, valid_from=_waktu("2026-08-01"), valid_to=_waktu("2026-11-15"), kind="buat"),
        _baris(E, sales=s2, valid_from=_waktu("2026-11-15"), valid_to=None, kind="pindah_sales", terbuka=True,
               by="Admin Sales", reason="pindah wilayah")])
    # Uang masuk E (kwitansi posted) + fakta penagihan hasil `incentive_facts` — pemegang E kini S2, pesanan dibuat S1.
    await db.ar_receipts.insert_one({"id": "rc_plb11_e", "entity_id": KSC, "customer_id": E["id"], "status": "posted",
                                     "receipt_date": "2026-11-20T03:00:00+00:00", "amount": 250_000.0,
                                     "customer_name": E["name"], "number": "RC-PLB11-E"})
    from services import incentive_facts as fk
    _, koleksi = await fk.rows_for([so_e])
    assert koleksi, "fakta penagihan pesanan E harus terbentuk"
    await db.fact_collections.insert_many([dict(r) for r in koleksi])
    S.update(s1=s1, s2=s2, A=A, B=B, C=C, D=D, E=E,
             adm=await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0}))
    return S


def _ctx():
    return types.SimpleNamespace(allowed_entity_ids=[KSC], is_cross_entity=False, can_view_combined=False,
                                 active_entity_id=KSC, view_all=False)


# ═══ U1 — ringkasan per sales ═════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB11_U1_ringkasan(data):
    from services import customer_movement as cm
    baris = await cm.ringkasan([KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI)
    per = {r["sales_id"]: r for r in baris}
    kolom = ("dipegang", "belanja_periode", "tanpa_belanja", "baru", "pindah_masuk", "pindah_keluar")
    s1, s2 = data["s1"]["id"], data["s2"]["id"]
    assert [per[s1][k] for k in kolom] == [2, 1, 1, 0, 0, 1]
    assert [per[s2][k] for k in kolom] == [2, 1, 0, 1, 1, 1]
    assert [per[""][k] for k in kolom] == [1, 0, 0, 0, 0, 0] and per[""]["sales_name"] == "Lepas"
    assert per[s1]["sales_name"] == data["s1"]["name"]
    assert set(per) == {s1, s2, ""}


# ═══ U2 — daftar toko + belanja terakhir sama di semua pembaca ════════════════════════════════════════════════════════
async def test_PLB11_U2_daftar(data, db, monkeypatch):
    from services import ai_tools, customer_movement as cm
    from services.customer_picker import cari_toko
    from services.customer_service import customer_360
    hal = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI)
    assert set(hal) == {"items", "total", "page", "page_size", "has_more"} and hal["total"] == 5
    per = {r["customer_id"]: r for r in hal["items"]}
    A, B, C, D, E = (data[k] for k in "ABCDE")
    assert [(per[x["id"]]["status"], per[x["id"]]["nilai_belanja_periode"]) for x in (A, B, C, D, E)] == [
        ("aktif", 1_000_000), ("tanpa_belanja", 0), ("baru", 500_000), ("lepas", 0), ("diam", 0)]
    assert [per[x["id"]]["hari_tanpa_belanja"] for x in (A, B, C, D, E)] == [25, 76, 10, 20, 15]   # pada 2026-11-30
    kini = {r["customer_id"]: r for r in (await cm.daftar_toko([KSC], date_from="2026-12-01", date_to="2026-12-31",
                                                                hari_ini=HARI))["items"]}
    assert [kini[x["id"]]["hari_tanpa_belanja"] for x in (A, B, C, D, E)] == [36, 87, 21, 31, 26]   # periode berjalan
    assert per[B["id"]]["batas"] == 60 and per[B["id"]]["sales_id"] == data["s1"]["id"]
    assert per[D["id"]]["sales_id"] == "" and per[D["id"]]["sales_name"] == ""
    assert [r["customer_id"] for r in hal["items"]][0] == B["id"]   # urutan bawaan: hari tanpa belanja menurun
    assert set(per[B["id"]]) >= {"customer_id", "name", "code", "city", "entity_id", "entity_name", "sales_id",
                                 "sales_name", "last_order_at", "hari_tanpa_belanja", "batas", "nilai_belanja_periode",
                                 "status", "kasus_status"}
    saring = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, status="tanpa_belanja", hari_ini=HARI)
    assert [r["customer_id"] for r in saring["items"]] == [B["id"]] and saring["total"] == 1
    cari = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, q="Citra", hari_ini=HARI)
    assert [r["customer_id"] for r in cari["items"]] == [C["id"]]
    s2 = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, sales_id=data["s2"]["id"], hari_ini=HARI)
    assert {r["customer_id"] for r in s2["items"]} == {C["id"], E["id"]}
    h2 = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, page=2, page_size=2, hari_ini=HARI)
    assert (len(h2["items"]), h2["total"], h2["has_more"]) == (2, 5, True)
    # belanja terakhir B (2026-09-15) sama di daftar toko, pemilih toko, kartu 360, dan Tanya KN
    assert per[B["id"]]["last_order_at"] == "2026-09-15"
    pick = {r["id"]: r for r in (await cari_toko(data["adm"], [KSC], q="PLB11", page_size=200, hari_ini=HARI))["items"]}
    assert pick[B["id"]]["last_order_at"] == "2026-09-15"
    assert (await customer_360(B["id"]))["stats"]["last_order_date"] == "2026-09-15"
    _hari_palsu(monkeypatch, ai_tools)
    res = await ai_tools.list_records({"record_type": "inactive_customers", "limit": 500}, data["adm"], _ctx())
    assert [r["last_order"] for r in res["rows"]] == ["2026-09-15"]


# ═══ U3 — riwayat pindah ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB11_U3_riwayat(data):
    from services import customer_movement as cm
    hal = await cm.riwayat_pindah([KSC], date_from=DARI, date_to=SAMPAI)
    assert hal["total"] == 2
    d, e = hal["items"]
    assert (d["tanggal"], d["customer_id"], d["dari_sales"], d["ke_sales"], d["kind"]) == (
        "2026-11-10", data["D"]["id"], data["s2"]["name"], "Lepas", "lepas")
    assert (e["tanggal"], e["customer_id"], e["dari_sales"], e["ke_sales"], e["kind"], e["by_name"]) == (
        "2026-11-15", data["E"]["id"], data["s1"]["name"], data["s2"]["name"], "pindah_sales", "Admin Sales")
    assert {"name", "dari_pt", "ke_pt", "reason"} <= set(e) and e["reason"] == "pindah wilayah"
    # baris pertama toko (buat) tidak dihitung; di luar periode kosong
    assert (await cm.riwayat_pindah([KSC], date_from="2026-12-01", date_to="2026-12-31"))["items"] == []
    assert [r["customer_id"] for r in (await cm.riwayat_pindah(
        [KSC], date_from=DARI, date_to=SAMPAI, sales_id=data["s1"]["id"]))["items"]] == [data["E"]["id"]]


# ═══ U4 — cakupan sales (HTTP) ════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB11_U4_cakupan_sales(data, klien, sesi, kepala_admin):
    h1 = await sesi(data["s1"])
    par = {"entity_id": KSC, "date_from": DARI, "date_to": SAMPAI}
    r = await klien.get("/api/customer-movement/stores", headers=h1, params={**par, "sales_id": data["s2"]["id"]})
    assert r.status_code == 200, r.text   # sales_id = S2 dari S1 diabaikan
    assert {x["customer_id"] for x in r.json()["items"]} == {data["A"]["id"], data["B"]["id"]}
    r = await klien.get("/api/customer-movement/summary", headers=h1, params={**par, "sales_id": data["s2"]["id"]})
    assert r.status_code == 200, r.text
    assert [x["sales_id"] for x in r.json()["items"]] == [data["s1"]["id"]]
    r = await klien.get("/api/customer-movement/moves", headers=h1, params=par)   # S1 hanya melihat peralihan miliknya
    assert [x["customer_id"] for x in r.json()["items"]] == [data["E"]["id"]]
    # Admin melihat semuanya
    r = await klien.get("/api/customer-movement/stores", headers=kepala_admin, params=par)
    assert r.json()["total"] == 5
    r = await klien.get("/api/customer-movement/summary", headers=kepala_admin, params=par)
    assert {x["sales_id"] for x in r.json()["items"]} >= {data["s1"]["id"], data["s2"]["id"], ""}
    # Izin customer.view wajib; status tak dikenal ditolak
    r = await klien.get("/api/customer-movement/stores", headers=kepala_admin, params={**par, "status": "ngawur"})
    assert r.status_code == 400


# ═══ U5 — Tanya KN ════════════════════════════════════════════════════════════════════════════════════════════════════
def _hari_palsu(monkeypatch, ai_tools):
    from services.analytics_time import WIB
    monkeypatch.setattr(ai_tools, "now_wib", lambda: datetime.datetime(2026, 12, 11, 10, 0, tzinfo=WIB))


async def test_PLB11_U5_tanya_kn(data, monkeypatch):
    from services import ai_tools
    _hari_palsu(monkeypatch, ai_tools)

    async def tanya(**kw):
        return await ai_tools.list_records({"record_type": "inactive_customers", "limit": 500, **kw},
                                           data["adm"], _ctx())
    res = await tanya()   # tanpa `days` = batas PT (60): hanya B
    assert [(r["customer"], r["sales"], r["last_order"], r["days"]) for r in res["rows"]] == [
        (data["B"]["name"], data["s1"]["name"], "2026-09-15", 87)]
    assert [c["label"] for c in res["columns"]] == ["Pelanggan", "Kota", "Sales", "Belanja terakhir", "Hari tanpa belanja"]
    s2 = {"filters": [{"dimension": "sales_person", "op": "in", "values": [data["s2"]["id"]]}]}
    assert (await tanya(**s2))["rows"] == []
    s2n = {"filters": [{"dimension": "sales_person", "op": "in", "values": [data["s2"]["name"]]}]}
    assert (await tanya(**s2n))["rows"] == []
    s1 = {"filters": [{"dimension": "sales_person", "op": "in", "values": [data["s1"]["name"]]}]}
    assert len((await tanya(**s1))["rows"]) == 1
    # `days` eksplisit = ambang itu (hari ≥ days; hitungan tangan di kepala berkas): ambang 30 → B 87, D 31 (A 36 juga);
    # E (26) baru ikut pada ambang 20; C (21) ikut pada ambang 20 juga.
    nama = {k: data[k]["name"] for k in "ABCDE"}
    assert {r["customer"] for r in (await tanya(days=30))["rows"]} == {nama["A"], nama["B"], nama["D"]}
    assert {r["customer"] for r in (await tanya(days=20))["rows"]} == set(nama.values())


async def test_PLB11_U5b_tindak_lanjut_asisten(data, monkeypatch):
    from services import ai_actions, ai_tools, analytics_engine as engine
    _hari_palsu(monkeypatch, ai_tools)
    from services.analytics_time import WIB
    monkeypatch.setattr(ai_actions, "now_wib", lambda: datetime.datetime(2026, 12, 11, 10, 0, tzinfo=WIB))
    sc = await engine.build_scope(data["adm"], _ctx())
    kartu = (await ai_actions._reminders("customer_followup", {}, data["adm"], sc))["reminders"]
    assert [(k["customer"], k["last_order"]) for k in kartu] == [(data["B"]["name"], "2026-09-15")]


# ═══ U6 — kasus terbuka ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_PLB11_U6_kasus(data):
    from services import customer_dormancy as dorm, customer_dormancy_cases as dc, customer_movement as cm
    sebelum = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI)
    assert {r["kasus_status"] for r in sebelum["items"]} == {""}
    row = next(r for r in await dorm.daftar_toko_pt(KSC, HARI) if r["customer_id"] == data["B"]["id"])
    assert await dc.buka_kasus(row) is not None
    sesudah = {r["customer_id"]: r["kasus_status"] for r in (await cm.daftar_toko(
        [KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI))["items"]}
    assert sesudah[data["B"]["id"]] == "terbuka" and sum(1 for v in sesudah.values() if v) == 1


# ═══ U7 — penagihan per sales menurut atribusi ════════════════════════════════════════════════════════════════════════
async def test_PLB11_U7_penagihan_per_sales(data):
    from services import analytics_engine as engine
    from services.analytics_time import period_from_args
    sc = await engine.build_scope(data["adm"], _ctx())
    p = period_from_args({"preset": "custom", "from": DARI, "to": SAMPAI})
    # E dibuat S1, kini dipegang S2; kwitansi Rp250.000 → angka S1 (atribusi pesanan), bukan S2 (pemegang kini).
    per_sales = await engine._src_collections(["collections_amount"], ["sales_person"], None, p, [], sc, [], None)
    assert per_sales == {(data["s1"]["id"],): {"collections_amount": 250_000.0}}
    total = await engine._src_collections(["collections_amount"], [], None, p, [], sc, [], None)
    assert total == {(): {"collections_amount": 250_000.0}}   # tanpa dimensi sales: kwitansi seperti semula
    saring = await engine._src_collections(["collections_amount"], ["sales_person"], None, p, [
        {"dimension": "sales_person", "op": "in", "values": [data["s2"]["id"]]}], sc, [], None)
    assert saring == {}


# ═══ U7b — angka penagihan per sales Tanya KN = capaian penagihan layar insentif ══════════════════════════════════════
async def test_PLB11_U7b_sama_dengan_capaian_insentif(data, db, akun):
    from services import analytics_engine as engine, incentive_achievement as ia, incentive_definitions as idef
    from services import incentive_facts as fk
    from services.analytics_time import period_from_args
    s3 = await akun("sales", entitas=(KSC,))
    F = await pelanggan(db, nama="Toko Foksi PLB11", sales_id=s3["id"], created_at="2026-10-01")

    def bayar(i, jumlah, tgl, kind, **kw):
        return {"id": f"pay_plb11_f{i}", "amount": float(jumlah), "date": tgl, "method": "transfer", "kind": kind, **kw}
    so = await pesanan(db, F, created_at="2026-11-02", total=500_000, attribution=[(s3["id"], 1.0)], payments=[
        bayar(1, 100_000, "2026-11-10", "kas"), bayar(2, 60_000, "2026-11-12", "deposit"),
        bayar(3, 40_000, "2026-11-14", "titipan_bank"), bayar(4, -30_000, "2026-11-20", "kas", reverses="pay_plb11_f1"),
        bayar(5, 25_000, "2026-11-22", "saldo_kredit")])
    _, koleksi = await fk.rows_for([so])
    await db.fact_collections.insert_many([dict(r) for r in koleksi])
    # Hitung tangan (jenis uang dibayar bawaan = kas + deposit + titipan_bank): 100.000 + 60.000 + 40.000 − 30.000 (pembalik
    # kas) = 170.000; saldo_kredit 25.000 bukan uang dibayar → tidak masuk. Giro belum cair ikut terhitung (tidak ada di sini).
    per = await ia.resolve_period(KSC, "month", "2026-11")
    capaian = await ia.achievement(KSC, per, await idef.current_definition(KSC), ia.saringan(), "sales")
    uang_insentif = {r["key"]: r["uang_masuk"] for r in capaian["rows"]}[s3["id"]]
    assert uang_insentif == 170_000
    sc = await engine.build_scope(data["adm"], _ctx())
    p = period_from_args({"preset": "custom", "from": DARI, "to": SAMPAI})
    kn = await engine._src_collections(["collections_amount"], ["sales_person"], None, p, [], sc, [], None)
    assert kn[(s3["id"],)]["collections_amount"] == uang_insentif
    # Σ per sales = total fakta (S1 250.000 dari E + S3 170.000), konsisten dengan insentif untuk semua sales
    semua = {r["key"]: r["uang_masuk"] for r in capaian["rows"]}
    assert {k[0]: v["collections_amount"] for k, v in kn.items()} == {k: v for k, v in semua.items() if v}


# ═══ U8 — galat tanggal berbentuk kode, tanpa izin customer.view → 403 ═════════════════════════════════════════════════
async def test_PLB11_U8_galat_dan_izin(data, klien, sesi, kepala_admin, akun, peran_tanpa_acuan):
    r = await klien.get("/api/customer-movement/summary", headers=kepala_admin, params={"date_from": "11/2026"})
    assert r.status_code == 400 and r.json()["detail"] == {"code": "TANGGAL_TIDAK_SAH",
                                                          "message": "Tanggal harus berformat TTTT-BB-HH."}
    r = await klien.get("/api/customer-movement/moves", headers=kepala_admin,
                        params={"date_from": "2026-11-30", "date_to": "2026-11-01"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "TANGGAL_TIDAK_SAH"
    peran = await peran_tanpa_acuan({"sales_force": ["view"]}, label="PLB11 Tanpa Pelanggan")
    h = await sesi(await akun(peran, entitas=(KSC,)), entitas=KSC)
    for rute in ("summary", "stores", "moves"):
        assert (await klien.get(f"/api/customer-movement/{rute}", headers=h)).status_code == 403



# ═══ Review akhir I6 — periode lampau milik pemegang PADA akhir periode (KP-2) ══════════════════════════════════════
async def test_PLB11_U9_periode_lampau_milik_pemegang_saat_itu(data, db):
    """Toko X: S1 memegang sejak 1 Agu, menjual Rp100.000 pada 1 Sep dan Rp400.000 pada 10 Nov; X pindah ke S2 pada 3 Des
    dan S2 menjual Rp250.000 pada 5 Des. Laporan November
    (dibaca 11 Des) menghitung X dan belanjanya untuk S1; laporan Desember menghitung X untuk S2.

    Hitung tangan November (acuan 30 Nov): S1 dipegang A, B, X = 3; belanja A (5 Nov) + X (10 Nov) = 2; tanpa belanja B
    = 1 (X: belanja terakhir ≤ 30 Nov = 10 Nov → 20 hari, belanja 5 Des diabaikan). S2 dipegang C, E = 2; belanja C = 1.
    Desember (acuan 11 Des): S1 dipegang A, B = 2, keluar X = 1; S2 dipegang C, E, X = 3, belanja X (5 Des, S2) = 1,
    masuk X = 1; X: patokan max(5 Des, serah 3 Des) = 5 Des → 6 hari."""
    from services import customer_balance_service as cbs
    from services import customer_movement as cm
    s1, s2 = data["s1"], data["s2"]
    X = await pelanggan(db, nama="Toko Xenia PLB11", sales_id=s2["id"], created_at="2026-08-01",
                        owner_since=_waktu("2026-12-03"))
    for tgl, nilai in (("2026-09-01", 100_000), ("2026-11-10", 400_000)):   # belanja pertama September → bukan "baru"
        await pesanan(db, X, created_at=tgl, total=nilai, attribution=[(s1["id"], 1.0)], sales_id=s1["id"],
                      sales_name=s1["name"])
    # Belanja SESUDAH akhir periode November (5 Des, S2): laporan November tetap memakai belanja terakhir ≤ 30 Nov.
    await pesanan(db, X, created_at="2026-12-05", total=250_000, attribution=[(s2["id"], 1.0)])
    await cbs.refresh(X["id"], KSC)
    await db.customer_owner_history.insert_many([
        _baris(X, sales=s1, valid_from=_waktu("2026-08-01"), valid_to=_waktu("2026-12-03"), kind="buat"),
        _baris(X, sales=s2, valid_from=_waktu("2026-12-03"), valid_to=None, kind="pindah_sales", terbuka=True)])
    kolom = ("dipegang", "belanja_periode", "tanpa_belanja", "baru", "pindah_masuk", "pindah_keluar")

    nov = {r["sales_id"]: r for r in await cm.ringkasan([KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI)}
    assert [nov[s1["id"]][k] for k in kolom] == [3, 2, 1, 0, 0, 1]
    assert [nov[s2["id"]][k] for k in kolom] == [2, 1, 0, 1, 1, 1]
    daftar = await cm.daftar_toko([KSC], date_from=DARI, date_to=SAMPAI, sales_id=s1["id"], hari_ini=HARI)
    per = {r["customer_id"]: r for r in daftar["items"]}
    assert set(per) == {data["A"]["id"], data["B"]["id"], X["id"]} and daftar["total"] == 3
    x = per[X["id"]]
    assert (x["sales_id"], x["sales_name"], x["status"], x["nilai_belanja_periode"], x["hari_tanpa_belanja"],
            x["last_order_at"]) == (s1["id"], s1["name"], "aktif", 400_000, 20, "2026-11-10")
    assert X["id"] not in {r["customer_id"] for r in (await cm.daftar_toko(
        [KSC], date_from=DARI, date_to=SAMPAI, sales_id=s2["id"], hari_ini=HARI))["items"]}

    des = {r["sales_id"]: r for r in await cm.ringkasan([KSC], date_from="2026-12-01", date_to="2026-12-31",
                                                         hari_ini=HARI)}
    assert [des[s1["id"]][k] for k in kolom] == [2, 0, 1, 0, 0, 1]
    assert [des[s2["id"]][k] for k in kolom] == [3, 1, 0, 0, 1, 0]
    kini = await cm.daftar_toko([KSC], date_from="2026-12-01", date_to="2026-12-31", sales_id=s2["id"], hari_ini=HARI)
    xd = {r["customer_id"]: r for r in kini["items"]}[X["id"]]
    assert (xd["sales_id"], xd["status"], xd["nilai_belanja_periode"], xd["hari_tanpa_belanja"], xd["last_order_at"]) == (
        s2["id"], "aktif", 250_000, 6, "2026-12-05")
    # Toko yang dibuat SESUDAH akhir periode tidak ikut dihitung di periode itu.
    Y = await pelanggan(db, nama="Toko Yasmin PLB11", sales_id=s1["id"], created_at="2026-12-05")
    nov2 = {r["sales_id"]: r for r in await cm.ringkasan([KSC], date_from=DARI, date_to=SAMPAI, hari_ini=HARI)}
    assert nov2[s1["id"]]["dipegang"] == 3
    await db.customers.delete_one({"id": Y["id"]})


# ═══ Review akhir I5 — pencarian daftar toko menemukan toko tanpa `name_key` ═══════════════════════════════════════
async def test_PLB11_U10_cari_tanpa_name_key(data, db):
    from services import customer_movement as cm
    Z = await pelanggan(db, nama="Toko Zamrud Lawas PLB11", sales_id=data["s1"]["id"], created_at="2026-08-01")
    await db.customers.update_one({"id": Z["id"]}, {"$unset": {"name_key": ""}})
    hasil = await cm.daftar_toko([KSC], q="zamrud law", hari_ini=HARI)
    assert [r["customer_id"] for r in hasil["items"]] == [Z["id"]]
    assert (await cm.daftar_toko([KSC], q="(.*", hari_ini=HARI))["items"] == []
    await db.customers.delete_one({"id": Z["id"]})
