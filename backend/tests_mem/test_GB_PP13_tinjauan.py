"""PP-13, tinjauan — nilai sesudah disetujui, potongan yang dilewati, kontrabon buntu, bayar tanpa nominal, dan bulan ditutup."""
import pytest

from pembantu_pp12 import KSC, hari, uid
from test_GB_PP13_potongan_ditawarkan import JT, KAS, MUKA, NILAI, NOTA, bayar, bayar_cb, buat_kontrabon, buat_nota, buat_tagihan, d, kas_keluar, mutasi, selisih_hutang  # noqa: F401

pytestmark = pytest.mark.anyio
BATAS = JT


async def _set(kunci, nilai):
    from services import config_resolver as cr
    await cr.set_value(kunci, nilai, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-13")


async def _lepas(kunci):
    from services import config_resolver as cr
    await cr.clear_layer(kunci, scope_type="entity", scope_id=KSC, actor="uji", reason="uji PP-13")


@pytest.fixture
async def batas(db, d, akun, sesi):   # noqa: F811
    """Satu orang boleh sampai Rp 1.000.000; di atasnya butuh orang kedua. `a` membuat, menyetujui, dan membayar; `b` orang lain."""
    await _set("kontrol.kontrabon.min_orang", "1")
    await _set("kontrol.kontrabon.batas_nominal", BATAS)
    a, b = await akun("manager"), await akun("manager")
    yield {**d, "h": await sesi(a), "h_b": await sesi(b), "h_c": await sesi(await akun("manager")), "a": a, "b": b}
    for k in ("kontrol.kontrabon.min_orang", "kontrol.kontrabon.batas_nominal"):
        await _lepas(k)


async def _pakai(d, h):   # noqa: F811
    return {**d, "h": h}


async def _kas(db, d):   # noqa: F811
    return await kas_keluar(db, d["sup"], d["rek"])


async def tarik(d, cb, ded, alasan="salah potong"):   # noqa: F811
    return await d["k"].post(f"/api/contra-bons/{cb}/deductions/{ded}/tarik", headers=d["h"], json={"note": alasan})


# ═══ 1. Nilai yang naik sesudah disetujui ═══════════════════════════════════════════════════════════════════════════
async def test_tarik_potongan_mengembalikan_ke_persetujuan(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])   # bersih 554.000, disetujui pembuatnya sendiri
    assert (await bayar_cb(d, cb, amount=243_200, potongan_uang_muka=0, potongan_nota_debit=0)).status_code == 200
    c = await db.contra_bons.find_one({"id": cb})
    r = await tarik(d, cb, c["deductions"][0]["id"])
    assert r.status_code == 200 and r.json()["status"] == "verified", r.text
    naik = r.json()["naik_sesudah_disetujui"]
    assert (naik["approved_net"], naik["net_sekarang"]) == (554_000, 1_554_000)
    r = await bayar_cb(d, cb, amount=JT, potongan_uang_muka=0, alasan_potongan="dibayar tunai saja")
    assert r.status_code in (400, 409) and "setuju" in r.text, r.text
    r = await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h"], json={})
    assert r.status_code == 403, r.text   # pembuatnya sendiri, di atas batas
    assert await _kas(db, d) <= BATAS
    r = await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h_b"], json={})
    assert r.status_code == 200 and r.json()["approved_net"] == 1_554_000 and not r.json().get("naik_sesudah_disetujui"), r.text
    r = await bayar_cb(d, cb, amount=JT, potongan_uang_muka=0, alasan_potongan="dibayar tunai saja")
    assert r.status_code == 200, r.text
    assert await selisih_hutang(db) == 0


async def test_yang_menarik_tidak_menyetujui_kenaikannya(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"]), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
    lain = await _pakai(d, d["h_b"])
    assert (await bayar_cb(lain, cb, amount=100_000, potongan_uang_muka=0, potongan_nota_debit=0)).status_code == 200
    c = await db.contra_bons.find_one({"id": cb})
    assert (await tarik(lain, cb, c["deductions"][0]["id"])).status_code == 200
    r = await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h_b"], json={})
    assert r.status_code == 403, r.text


async def test_potongan_yang_dipilih_saat_bayar_ditarik_tidak_perlu_disetujui_lagi(db, d):   # noqa: F811
    bid, _r = await buat_tagihan(db, d["sup"]), await buat_nota(db, d["sup"])
    cb = await buat_kontrabon(d, bid)   # disetujui 2.000.000
    assert (await bayar_cb(d, cb, amount=JT)).status_code == 200
    c = await db.contra_bons.find_one({"id": cb})
    r = await tarik(d, cb, c["deductions"][0]["id"])
    assert r.status_code == 200 and r.json()["status"] == "approved" and not r.json().get("naik_sesudah_disetujui"), r.text


async def test_sengketa_lalu_potongan_dihapus_disetujui_lagi_menurut_nilai_baru(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
    alasan = await db.amendment_reasons.find_one({"applies_to": "contra_bon", "status": {"$ne": "inactive"}})
    k, h = d["k"], d["h"]
    assert (await k.post(f"/api/contra-bons/{cb}/dispute", headers=h, json={"reason_code": alasan["code"], "note": "salah potong"})).status_code == 200
    ded = (await db.contra_bons.find_one({"id": cb}))["deductions"][0]["id"]
    assert (await k.delete(f"/api/contra-bons/{cb}/deductions/{ded}", headers=h)).status_code == 200
    for langkah, kode in (("submit", 200), ("verify", 200), ("approve", 403)):
        r = await k.post(f"/api/contra-bons/{cb}/{langkah}", headers=h, json={})
        assert r.status_code == kode, (langkah, r.text)
    assert await _kas(db, d) == 0


async def test_penghapus_potongan_selama_sengketa_tidak_menyetujui_kenaikannya(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])   # dibuat dan disetujui `a`
    alasan = await db.amendment_reasons.find_one({"applies_to": "contra_bon", "status": {"$ne": "inactive"}})
    k, h = d["k"], d["h_b"]
    assert (await k.post(f"/api/contra-bons/{cb}/dispute", headers=h, json={"reason_code": alasan["code"], "note": "salah potong"})).status_code == 200
    ded = (await db.contra_bons.find_one({"id": cb}))["deductions"][0]["id"]
    assert (await k.delete(f"/api/contra-bons/{cb}/deductions/{ded}", headers=h)).status_code == 200
    for langkah, kode in (("submit", 200), ("verify", 200), ("approve", 403)):
        r = await k.post(f"/api/contra-bons/{cb}/{langkah}", headers=h, json={})
        assert r.status_code == kode, (langkah, r.text)
    r = await k.post(f"/api/contra-bons/{cb}/approve", headers=d["h_c"], json={})
    assert r.status_code == 200 and r.json()["approved_net"] == 1_554_000, r.text


async def test_naik_tetap_menunggu_walau_pt_boleh_bayar_sebelum_disetujui(db, batas):
    d = batas   # noqa: F811
    await _set("contra_bon.block_pay_before_approval", False)
    try:
        bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
        cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
        assert (await bayar_cb(d, cb, amount=100_000, potongan_uang_muka=0, potongan_nota_debit=0)).status_code == 200
        c = await db.contra_bons.find_one({"id": cb})
        assert (await tarik(d, cb, c["deductions"][0]["id"])).json()["status"] == "verified"
        r = await bayar_cb(d, cb, amount=JT, potongan_uang_muka=0, alasan_potongan="dibayar tunai saja")
        assert r.status_code == 409 and await _kas(db, d) == 100_000, r.text
    finally:
        await _lepas("contra_bon.block_pay_before_approval")


async def test_nilai_naik_tanpa_lewat_pintunya_tetap_tidak_terbayar(db, batas):
    """Potongan yang kalah berebut dicabut sesudah kontrabonnya disetujui (balapan): dibayar → kembali menunggu persetujuan."""
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
    from services import contra_bon_service as cbs
    ded = (await db.contra_bons.find_one({"id": cb}))["deductions"][0]["id"]
    await cbs._cabut_potongan_kalah(cb, ded, d["a"])
    r = await bayar_cb(d, cb, amount=JT, potongan_uang_muka=0, alasan_potongan="dibayar tunai saja")
    assert r.status_code == 409 and "disetujui" in r.json()["detail"], r.text
    assert (await db.contra_bons.find_one({"id": cb}))["status"] == "verified" and await _kas(db, d) == 0


async def test_lebih_receh_tidak_melewati_batas_satu_orang(db, batas):
    d = batas   # noqa: F811
    bid = await buat_tagihan(db, d["sup"], 999_000)
    cb = await buat_kontrabon(d, bid)
    r = await d["k"].post(f"/api/contra-bons/{cb}/pay-from-bank-line/{await mutasi(d, 1_003_000)}", headers=d["h"], json={})
    assert r.status_code == 409 and "orang lain" in r.json()["detail"], r.text
    assert await _kas(db, d) == 0
    r = await d["k"].post(f"/api/contra-bons/{cb}/pay-from-bank-line/{await mutasi(d, 1_003_000)}", headers=d["h_b"], json={})
    assert r.status_code == 200, r.text


async def test_bayar_dicicil_dijumlah_untuk_orang_kedua(db, batas):
    """`kontrol.bayar_hutang` membaca jumlah kas kontrabonnya, bukan cicilan yang sedang dibayar."""
    d = batas   # noqa: F811
    await _set("kontrol.bayar_hutang.batas_nominal", BATAS)
    try:
        bid = await buat_tagihan(db, d["sup"])
        cb = await buat_kontrabon(d, bid, sampai="draft")
        for langkah, h in (("submit", d["h"]), ("verify", d["h"]), ("approve", d["h_b"])):
            assert (await d["k"].post(f"/api/contra-bons/{cb}/{langkah}", headers=h, json={})).status_code == 200
        lain = await _pakai(d, d["h_b"])
        assert (await bayar_cb(lain, cb, amount=900_000)).status_code == 200
        r = await bayar_cb(lain, cb, amount=900_000)
        assert r.status_code == 403, r.text   # penyetujunya sendiri, jumlahnya 1.800.000
        assert (await bayar_cb(d, cb, amount=900_000)).status_code == 200
    finally:
        await _lepas("kontrol.bayar_hutang.batas_nominal")


# ═══ 2. Potongan yang dilewati ══════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("pintu", ["tagihan", "kontrabon", "mutasi_tagihan", "mutasi_kontrabon"])
@pytest.mark.parametrize("isian", [{}, {"potongan_uang_muka": 0, "potongan_nota_debit": 0}])
async def test_kas_penuh_melewati_potongan_wajib_alasan(db, d, pintu, isian):   # noqa: F811
    bid = await buat_tagihan(db, d["sup"])
    await buat_nota(db, d["sup"])
    await d["muka"]()
    cb = await buat_kontrabon(d, bid) if "kontrabon" in pintu else ""

    async def kirim(**isi):
        if pintu == "tagihan":
            return await bayar(d, bid, NILAI, **isian, **isi)
        if pintu == "kontrabon":
            return await bayar_cb(d, cb, amount=NILAI, **isian, **isi)
        lid = await mutasi(d, NILAI)
        if pintu == "mutasi_tagihan":
            return await bayar(d, bid, NILAI, bank_line_id=lid, **isian, **isi)
        return await d["k"].post(f"/api/contra-bons/{cb}/pay-from-bank-line/{lid}", headers=d["h"], json={**isian, **isi})
    r = await kirim()
    assert r.status_code == 400 and "Rp 400.000" in r.json()["detail"] and "alasan" in r.json()["detail"], r.text
    assert await _kas(db, d) == 0
    r = await kirim(alasan_potongan="pemasok minta uangnya dulu")
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid})
    (p,) = b["payments"]
    assert sorted((x["jenis"], x["amount"]) for x in p["potongan_dilewati"]) == [("nota_debit", NOTA), ("uang_muka", MUKA)]
    assert p["alasan_dilewati"] == "pemasok minta uangnya dulu"
    assert any("Tidak dipotong" in (t.get("note") or "") and "pemasok minta uangnya dulu" in t["note"] for t in b["timeline"]), b["timeline"]
    if cb:
        c = await db.contra_bons.find_one({"id": cb})
        assert c["payments"][0]["alasan_dilewati"] == "pemasok minta uangnya dulu"
        assert any("Tidak dipotong" in (t.get("note") or "") for t in c["timeline"])


async def test_bayar_sebagian_tidak_melewati_apa_pun(db, d):   # noqa: F811
    bid = await buat_tagihan(db, d["sup"])
    await buat_nota(db, d["sup"])
    r = await bayar(d, bid, 100_000)
    assert r.status_code == 200, r.text
    assert "potongan_dilewati" not in (await db.vendor_bills.find_one({"id": bid}))["payments"][-1]


async def test_kartu_tanya_kn_menanyakan_alasannya(db, d, monkeypatch):   # noqa: F811
    from fastapi import HTTPException
    from services import ai_cards
    monkeypatch.setattr(ai_cards, "_same_pt", lambda *a, **k: None)
    bid = await buat_tagihan(db, d["sup"])
    await buat_nota(db, d["sup"])

    class Api:
        ctx = type("C", (), {"active_entity_id": KSC})()
        entity_header = KSC

        async def call(self, metode, alamat, params=None, json=None, **_k):
            r = await d["k"].request(metode, alamat, headers=d["h"], params=params, json=json)
            assert r.status_code == 200, r.text
            return r.json()
    isi = {"bill_id": bid, "amount": NILAI, "bank_account_id": d["rek"], "paid_at": hari()}
    with pytest.raises(HTTPException) as e:
        await ai_cards._prep_bill_pay(Api(), isi)
    assert "alasan" in str(e.value.detail)
    k = await ai_cards._prep_bill_pay(Api(), {**isi, "alasan_potongan": "pemasok minta uangnya dulu"})
    assert "Tidak dipotong nota debit" in k["plan"]["summary"] and k["args"]["alasan_potongan"] == "pemasok minta uangnya dulu"


# ═══ 3. Kontrabon tanpa potongan yang bayarnya dibatalkan ═══════════════════════════════════════════════════════════
@pytest.mark.parametrize("lama", [False, True])
async def test_kontrabon_tanpa_potongan_tidak_buntu_sesudah_batal_bayar(db, d, lama):   # noqa: F811
    bid = await buat_tagihan(db, d["sup"])
    cb = await buat_kontrabon(d, bid)
    assert (await bayar_cb(d, cb)).status_code == 200
    pay = (await db.contra_bons.find_one({"id": cb}))["payments"][0]["id"]
    assert (await d["k"].post(f"/api/contra-bons/{cb}/payments/{pay}/void", headers=d["h"], json={"note": "salah rekening"})).status_code == 200
    if lama:   # dibatalkan sebelum aturan ini: penandanya masih menyala
        await db.contra_bons.update_one({"id": cb}, {"$set": {"potongan_diterapkan": True}})
    alasan = await db.amendment_reasons.find_one({"applies_to": "contra_bon", "status": {"$ne": "inactive"}})
    r = await d["k"].post(f"/api/contra-bons/{cb}/dispute", headers=d["h"], json={"reason_code": alasan["code"], "note": "salah tagihan"})
    assert r.status_code == 200, r.text
    r = await d["k"].post(f"/api/contra-bons/{cb}/cancel", headers=d["h"], json={"note": "dibuat ulang"})
    assert r.status_code == 200, r.text
    assert (await bayar(d, bid, NILAI)).status_code == 200


# ═══ 4. Kontrabon dibayar tanpa nominal, notanya diambil orang lain ═════════════════════════════════════════════════
@pytest.mark.parametrize("sela", ["nota", "muka"])
async def test_tanpa_nominal_kalah_berebut_potongan_409(db, d, monkeypatch, sela):   # noqa: F811
    from services import ap_payment_service as aps
    a, b = await buat_tagihan(db, d["sup"]), await buat_tagihan(db, d["sup"])
    await buat_nota(db, d["sup"])
    await d["muka"]()
    cb = await buat_kontrabon(d, a)
    asli, sudah = aps._rencana_potongan, []

    async def diselip(*x, **k):
        hasil = await asli(*x, **k)
        if k.get("kontrabon") and not sudah:
            sudah.append(1)
            isi = {"potongan_nota_debit": NOTA, "potongan_uang_muka": 0} if sela == "nota" else {"potongan_nota_debit": 0, "potongan_uang_muka": MUKA}
            r = await bayar(d, b, 0, **isi, alasan_potongan="dipakai tagihan ini dulu")
            assert r.status_code == 200, r.text
        return hasil
    monkeypatch.setattr(aps, "_rencana_potongan", diselip)
    r = await bayar_cb(d, cb)
    assert r.status_code == 409, r.text
    c = await db.contra_bons.find_one({"id": cb})
    assert (c["payments"], c["deductions"], await _kas(db, d)) == ([], [], 0)


# ═══ 5. Bulan ditutup ═══════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("jenis", ["purchase_return", "supplier_advance"])
async def test_bulan_ditutup_jawabannya_sama(db, d, jenis):   # noqa: F811
    a, b = await buat_tagihan(db, d["sup"]), await buat_tagihan(db, d["sup"])
    isi = {"potongan_uang_muka": 0, "alasan_potongan": "satu potongan saja"} if jenis == "purchase_return" else {}
    if jenis == "purchase_return":
        await buat_nota(db, d["sup"], 2 * NOTA)
    else:
        await d["muka"](2 * MUKA)
    assert (await bayar(d, a, 0, **{**isi, **({"potongan_nota_debit": NOTA} if jenis == "purchase_return" else {"potongan_uang_muka": MUKA}),
                                    "alasan_potongan": "sebagian dulu"})).status_code == 200
    cb = await buat_kontrabon(d, b)
    assert (await bayar_cb(d, cb, amount=KAS)).status_code == 200
    c = await db.contra_bons.find_one({"id": cb})
    ded = next(x["id"] for x in c["deductions"] if x["kind"] == jenis)
    pay = (await db.vendor_bills.find_one({"id": a}))["payments"][0]["id"]
    bulan = hari()[:7]
    tutup = uid("pc")
    await db.period_closings.insert_one({"id": tutup, "entity_id": KSC, "status": "closed", "period_key": bulan, "period_label": bulan, "period_type": "month",
                                         "start_date": bulan + "-01", "end_date": bulan + "-31", "period_start": bulan + "-01", "period_end": bulan + "-31"})
    try:
        x = await d["k"].post(f"/api/vendor-bills/{a}/payments/{pay}/void", headers=d["h"], json={"notes": "salah potong"})
        y = await tarik(d, cb, ded)
        assert x.status_code == y.status_code == 409 and x.json()["detail"] == y.json()["detail"], (x.text, y.text)
    finally:
        await db.period_closings.delete_one({"id": tutup})
    assert (await d["k"].post(f"/api/vendor-bills/{a}/payments/{pay}/void", headers=d["h"], json={"notes": "salah potong"})).status_code == 200
    assert (await tarik(d, cb, ded)).status_code == 200
    assert await selisih_hutang(db) == 0


# ═══ Sisa tinjauan: akibat menarik disebut sebelum ditekan, dan kalimat penolakannya ════════════════════════════════
async def test_akibat_menarik_potongan_disebut_sebelum_ditekan(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"], 1_554_000), await d["muka"]()
    rid = await buat_nota(db, d["sup"])
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])   # bersih 554.000
    r = await bayar_cb(d, cb, amount=100_000, potongan_uang_muka=0, potongan_nota_debit=NOTA)   # notanya dipilih saat membayar
    assert r.status_code == 200, r.text
    c = (await d["k"].get(f"/api/contra-bons/{cb}", headers=d["h"])).json()
    ded = {x["kind"]: x["id"] for x in c["deductions"]}
    akibat = c["akibat_tarik"]
    assert akibat[ded["purchase_return"]] == ""
    kalimat = akibat[ded["supplier_advance"]]
    assert "disetujui lagi oleh" in kalimat and "Manajer" in kalimat and "selain Anda" in kalimat, kalimat
    assert rid


async def test_kalimat_penolakan_bagi_yang_menarik(db, batas):
    d = batas   # noqa: F811
    bid, ump = await buat_tagihan(db, d["sup"]), await d["muka"]()
    cb = await buat_kontrabon(d, bid, potongan=[("supplier_advance", ump)])
    lain = await _pakai(d, d["h_b"])
    assert (await bayar_cb(lain, cb, amount=100_000, potongan_uang_muka=0, potongan_nota_debit=0)).status_code == 200
    ded = (await db.contra_bons.find_one({"id": cb}))["deductions"][0]["id"]
    assert (await tarik(lain, cb, ded)).status_code == 200
    r = await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h_b"], json={})
    assert r.status_code == 403 and "Anda yang menaikkan nilainya" in r.json()["detail"] and "mengajukannya" not in r.json()["detail"], r.text
    r = await d["k"].post(f"/api/contra-bons/{cb}/approve", headers=d["h"], json={})
    assert r.status_code == 403 and "Anda yang mengajukannya" in r.json()["detail"], r.text


@pytest.mark.parametrize("pintu", ["tagihan", "kontrabon"])
async def test_bayar_dengan_nota_di_bulan_ditutup_dijawab_seperti_menariknya(db, d, pintu):   # noqa: F811
    bid = await buat_tagihan(db, d["sup"], NOTA)
    await buat_nota(db, d["sup"])
    cb = await buat_kontrabon(d, bid) if pintu == "kontrabon" else ""
    tutup, bulan = uid("pc"), hari()[:7]
    await db.period_closings.insert_one({"id": tutup, "entity_id": KSC, "status": "closed", "period_key": bulan, "period_label": bulan, "period_type": "month",
                                         "start_date": bulan + "-01", "end_date": bulan + "-31"})
    try:
        r = await (bayar_cb(d, cb, amount=0, potongan_nota_debit=NOTA) if cb else bayar(d, bid, 0, potongan_nota_debit=NOTA))
        assert r.status_code == 409 and "sudah ditutup, jadi pemotongan nota debit" in r.json()["detail"], r.text
    finally:
        await db.period_closings.delete_one({"id": tutup})
    r = await (bayar_cb(d, cb, amount=0, potongan_nota_debit=NOTA) if cb else bayar(d, bid, 0, potongan_nota_debit=NOTA))
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
