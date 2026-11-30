"""G2-fix putaran tambahan (tinjauan ulang Z-I3) — opname dibukukan sendiri: balapan, Aturan Persetujuan, jalur cadangan.

* Balapan (Important, probe peninjau `test_zz_probe_opname_race.py`): dua Hitung bersamaan untuk SATU rekening, selisih
  sama-sama −3.000 dalam toleransi. Dulu keduanya lolos "satu opname menunggu per rekening" (cek & sisip tidak atomik) dan
  keduanya dibukukan sendiri → dua kas Rp3.000, saldo buku 994.000 padahal uang fisik 997.000. Kini pembukuan sendiri
  memegang KUNCI per rekening (`cash_count_locks`, pola `petty_float_locks`) dan, di bawah kunci itu, tidak membukukan bila
  ada opname lain di rekening itu yang disimpan/berubah sesudah saldo buku opname ini dipotret (`potret_pada`) → opname itu
  menunggu orang kedua (alasan di `alasan_menunggu`, bukan `terbit_error`).
* Putaran 3 (probe `test_zz_probe2_opname_basi_setujui.py`): opname yang ditinggal menunggu dengan POTRET BASI (sebelum kas
  opname lain terbit) dulu masih bisa di-Setujui orang kedua → kas ganda. Kini `_bukukan` (Setujui DAN pembukuan sendiri)
  menolak 409 "Saldo buku opname … sudah berubah sejak dihitung — tolak lalu hitung ulang" bila opname lain di rekening
  itu disetujui, dibatalkan, atau kasnya terbit sesudah potret opname ini; juga jalur Batal opname lama.
* Aturan Persetujuan `cash_count` tersimpan yang membatasi pemutus ke peran tertentu untuk nominal itu (rentang yang
  memuatnya ATAU rentang terendah yang menjaga nilai di bawahnya — keputusan lead) → tidak dibukukan sendiri.
* Jalur cadangan: penghitung yang memegang `cash.approve` (dan tercantum di aturan) menyetujui selisih dalam toleransi
  lewat Setujui (kontrol dua orang tidak menuntut orang kedua di bawah toleransi).
* Putaran 5 (probe `test_zz_probe4_opname.py` Q1/Q2/Q4/Q5): Batal yang diteruskan selalu menaikkan urutan (N1); Batal
  ditahan opname lain yang belum tuntas (N2); kalimat penahan menyebut opname dan tindakannya (N3); pagar compare-and-set
  urutan sebelum kas/pembalikan ditulis + klaim yang sedang berjalan menahan keputusan lain (N4); Batal opname lama
  sesudah opname baru diputus → rekening langsung jatuh tempo hitung ulang (keputusan lead).

Fixture: PT uji baru per kasus, rekening Kas Kasir saldo awal Rp1.000.000; peran kasir Tanpa Acuan.
"""
from __future__ import annotations

import asyncio
import itertools
import uuid

import pytest

from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio
URL = "/api/cash-counts"
_urut = itertools.count(1)


async def _pt(akun, sesi, peran_tanpa_acuan, izin=("view", "create")):
    from schemas_finance import BankAccountCreate
    from services import bank_service
    from services.entity_lifecycle_service import invalidate_status_cache
    kode = f"G2FXRR{next(_urut)}"
    eid = await pt_uji(kode)
    invalidate_status_cache()
    acc = await bank_service.create_account(BankAccountCreate(name=f"Kas Kasir {kode}", account_type="cash",
                                                              cash_type="kas_kasir", entity_id=eid,
                                                              opening_balance=1_000_000), AKTOR_UJI)
    rid = await peran_tanpa_acuan({"cash": list(izin)}, label=f"Kasir {kode}")
    kasir = await akun(rid, entitas=(eid,))
    return {"id": eid, "rek": acc["id"], "rid": rid, "kasir": kasir, "h": await sesi(kasir, entitas=eid)}


async def _kas_opname(db, eid):
    return await db.cash_transactions.find({"ref_type": "cash_count", "entity_id": eid, "status": {"$ne": "void"}},
                                           {"_id": 0}).to_list(10)


async def test_G2fix_Z_I3r_dua_hitung_bersamaan_paling_banyak_satu_kas(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                       monkeypatch):
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    asli = ccs.saldo_buku

    async def lambat(a):   # jendela balapan: potret saldo diperlambat (pola probe peninjau)
        v = await asli(a)
        await asyncio.sleep(0.05)
        return v
    monkeypatch.setattr(ccs, "saldo_buku", lambat)

    async def kirim():
        return await klien.post(URL, headers={**pt["h"], "Idempotency-Key": uuid.uuid4().hex},
                                json={"account_id": pt["rek"], "jumlah_fisik": 997_000, "catatan": "balapan"})
    r1, r2 = await asyncio.gather(kirim(), kirim())
    monkeypatch.setattr(ccs, "saldo_buku", asli)
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    kas = await _kas_opname(db, pt["id"])
    assert len(kas) <= 1, kas
    saldo = await ccs.saldo_buku(await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0}))
    assert saldo == (997_000.0 if kas else 1_000_000.0), (saldo, kas)
    status = sorted(r.json()["status"] for r in (r1, r2))
    assert status in (["disetujui", "menunggu_persetujuan"], ["menunggu_persetujuan", "menunggu_persetujuan"]), status
    for r in (r1, r2):
        if r.json()["status"] == "menunggu_persetujuan":
            assert r.json()["alasan_menunggu"] and not r.json()["terbit_error"], r.json()   # alasan, bukan kegagalan
    assert await db.cash_count_locks.count_documents({"_id": pt["rek"]}) == 0   # kunci rekening dilepas


async def test_G2fix_Z_I3r_kunci_rekening_hidup_menunggu_basi_diambil_alih(klien, db, akun, sesi, peran_tanpa_acuan):
    """FIXTURE kunci rekening: hidup (baru) → opname menunggu orang kedua dengan alasan "sedang dibukukan"; basi (lebih
    dari 300 detik, proses mati) → diambil alih, opname dibukukan sendiri."""
    from core_utils import now_iso
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    await db.cash_count_locks.insert_one({"_id": pt["rek"], "token": "lk_uji", "oleh": "uji", "mulai": now_iso()})
    d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert (d["status"], d["alasan_menunggu"], d["terbit_error"]) == ("menunggu_persetujuan",
                                                                       ccs.PESAN_REKENING_SIBUK, ""), d
    r = await klien.post(f"{URL}/{d['id']}/reject", headers=await sesi("admin@kainnusantara.id", entitas=pt["id"]),
                         json={"alasan": "uji kunci rekening"})
    assert r.status_code == 200, r.text
    await db.cash_count_locks.update_one({"_id": pt["rek"]}, {"$set": {"mulai": "2026-01-01T00:00:00+00:00"}})
    d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert (d["status"], d.get("dibukukan_sendiri")) == ("disetujui", True), d
    assert await db.cash_count_locks.count_documents({"_id": pt["rek"]}) == 0


async def test_G2fix_Z_I3r_opname_lain_sesudah_potret_tidak_dibukukan_sendiri(klien, db, akun, sesi,
                                                                              peran_tanpa_acuan):
    """Berurutan tanpa balapan: opname A dibukukan sendiri, opname B dihitung sesudahnya → B dibukukan (potretnya sudah
    memuat kas A). Fixture: opname C (rekening sama) berubah SESUDAH potret D → D menunggu orang kedua."""
    from core_utils import now_iso
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    b = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 995_000})).json()
    assert (a["status"], b["status"], b["saldo_buku"], b["selisih"]) == ("disetujui", "disetujui", 997_000.0, -2_000.0)
    # D: sisip langsung (FIXTURE, menunggu) dengan potret lama, lalu opname lain di rekening itu berubah sesudahnya
    doc = {**(await db.cash_counts.find_one({"id": b["id"]}, {"_id": 0})), "id": f"opk_g2fxrr_{uuid.uuid4().hex[:6]}",
           "number": "OPK-UJI-D", "status": "menunggu_persetujuan", "potret_pada": "2026-01-01T00:00:00+00:00",
           "cash_id": "", "cash_number": "", "perlakuan": "", "dibukukan_sendiri": False}
    await db.cash_counts.insert_one(dict(doc))
    await db.cash_counts.update_one({"id": b["id"]}, {"$set": {"updated_at": now_iso()}})
    jenis, alasan = await ccs._bukukan_sendiri(doc, pt["kasir"], 5_000.0)
    assert jenis == ccs.MENUNGGU_ALASAN and b["number"] in alasan, (jenis, alasan)
    assert (await db.cash_counts.find_one({"id": doc["id"]}, {"_id": 0}))["status"] == "menunggu_persetujuan"


async def test_G2fix_Z_I3p_aturan_persetujuan_tersimpan_dihormati_dan_jalur_cadangan(klien, db, akun, sesi,
                                                                                     peran_tanpa_acuan):
    """Aturan Persetujuan `cash_count` PT menyebut peran kasir itu sendiri untuk semua nilai → selisih −3.000 (dalam
    toleransi) TIDAK dibukukan sendiri: menunggu. Kasir memegang `cash.approve` → Setujui sendiri lolos (dalam toleransi
    tidak butuh orang kedua; peran tercantum di aturan) → kas Rp3.000, saldo 997.000."""
    from services import approval_policy_service as aps
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan, izin=("view", "create", "approve"))
    rid = f"apl_g2fxrr_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row("cash_count", pt["id"], 1, [pt["rid"]], setara=False),
                                           "id": rid, "version": 1})
    try:
        d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
        assert (d["status"], d["cash_id"], d["terbit_error"]) == ("menunggu_persetujuan", "", ""), d
        assert "Aturan Persetujuan" in d["alasan_menunggu"], d["alasan_menunggu"]
        assert await _kas_opname(db, pt["id"]) == []
        r = await klien.post(f"{URL}/{d['id']}/approve", headers=pt["h"], json={"perlakuan": "selisih_kas"})
        assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text
        assert not r.json().get("dibukukan_sendiri") and r.json()["disetujui_oleh_id"] == pt["kasir"]["id"]
        assert [k["amount"] for k in await _kas_opname(db, pt["id"])] == [3_000.0]
        acc = await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0})
        assert await ccs.saldo_buku(acc) == 997_000.0
    finally:
        await db.approval_policies.delete_one({"id": rid})


async def test_G2fix_Z_I3p_aturan_di_atas_nilai_juga_menahan(klien, db, akun, sesi, peran_tanpa_acuan):
    """Putaran 3 (keputusan lead, tafsir `terendah`): aturan tersimpan hanya untuk selisih ≥ Rp4.000 (peran Admin) →
    selisih −3.000 dijaga rentang terendah itu (`can_decide` membatasi pemutus ke Admin) → TIDAK dibukukan sendiri
    (menunggu); teks bantuan toleransi menyebut Aturan Persetujuan dan rentang terendah."""
    import config_registry as reg
    from services import approval_policy_service as aps
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    rid = f"apl_g2fxrr_{uuid.uuid4().hex[:6]}"
    await db.approval_policies.insert_one({**aps._row("cash_count", pt["id"], 1, ["admin"], setara=False,
                                                      min_amount=4_000), "id": rid, "version": 1})
    try:
        d = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
        assert (d["status"], d["cash_id"], d["terbit_error"]) == ("menunggu_persetujuan", "", ""), d
        assert "Aturan Persetujuan" in d["alasan_menunggu"], d
    finally:
        await db.approval_policies.delete_one({"id": rid})
    teks = reg.require("kontrol.selisih_kas.batas_nominal")["help"]
    assert "Aturan Persetujuan" in teks and "terendah" in teks, teks


POTRET_BASI = "sudah berubah sejak dihitung"


async def test_G2fix_Z_I3s_potret_basi_tidak_bisa_disetujui(klien, db, akun, sesi, peran_tanpa_acuan, monkeypatch):
    """Probe peninjau ulang 2: Hitung 1 memotret saldo, Hitung 2 memotret saldo yang SAMA lalu tertahan; Hitung 1
    dibukukan sendiri (kas −3.000, saldo 997.000); Hitung 2 disimpan dan menunggu (opname lain berubah sesudah potretnya).
    Orang kedua menyetujui Hitung 2 → dulu 200 dan kas kedua (saldo 994.000 ≠ fisik 997.000); kini 409 potret basi, satu
    kas, layar mematikan Setujui (`potret_basi`)."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    asli = ccs.saldo_buku
    panggil = itertools.count(1)
    sudah_baca = asyncio.Event()

    async def lambat(a):
        v = await asli(a)
        n = next(panggil)
        if n == 1:
            await asyncio.wait_for(sudah_baca.wait(), 5)
        elif n == 2:
            sudah_baca.set()
            await asyncio.sleep(0.4)
        return v
    monkeypatch.setattr(ccs, "saldo_buku", lambat)

    async def kirim():
        return await klien.post(URL, headers={**pt["h"], "Idempotency-Key": uuid.uuid4().hex},
                                json={"account_id": pt["rek"], "jumlah_fisik": 997_000, "catatan": "potret basi"})
    r1, r2 = await asyncio.gather(kirim(), kirim())
    monkeypatch.setattr(ccs, "saldo_buku", asli)
    hasil = sorted(r.json().get("status") for r in (r1, r2))
    assert hasil == ["disetujui", "menunggu_persetujuan"], (r1.json(), r2.json())
    d = next(r.json() for r in (r1, r2) if r.json()["status"] == "menunggu_persetujuan")
    h_admin = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    rinci = (await klien.get(f"{URL}/{d['id']}", headers=h_admin)).json()
    assert POTRET_BASI in rinci["potret_basi"], rinci.get("potret_basi")
    r = await klien.post(f"{URL}/{d['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 409 and POTRET_BASI in r.json()["detail"] and "tolak lalu hitung ulang" in \
        r.json()["detail"], r.text
    kas = await _kas_opname(db, pt["id"])
    saldo = await ccs.saldo_buku(await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0}))
    assert (len(kas), saldo) == (1, 997_000.0), (kas, saldo)
    assert (await db.cash_counts.find_one({"id": d["id"]}, {"_id": 0}))["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{URL}/{d['id']}/reject", headers=h_admin, json={"alasan": "potret basi, hitung ulang"})
    assert r.status_code == 200, r.text


async def test_G2fix_Z_I3s_batal_opname_lama_sesudah_potret_menunggu(klien, db, akun, sesi, peran_tanpa_acuan):
    """A: fisik 997.000 → −3.000 dibukukan sendiri (saldo 997.000). B: fisik 990.000 → −7.000 > toleransi → menunggu
    (potret 997.000). A dibatalkan (kas dibalik, saldo 1.000.000) → potret B basi → Setujui B 409; Tolak B lalu hitung
    ulang 990.000 → selisih −10.000 menunggu, potret segar → Setujui 200, saldo 990.000 = fisik."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    h_admin = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert a["status"] == "disetujui", a
    b = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (b["status"], b["saldo_buku"], b["selisih"], b["potret_basi"]) == (
        "menunggu_persetujuan", 997_000.0, -7_000.0, ""), b
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=h_admin, json={"alasan": "uji potret basi"})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    r = await klien.post(f"{URL}/{b['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 409 and POTRET_BASI in r.json()["detail"] and a["number"] in r.json()["detail"], r.text
    assert POTRET_BASI in (await klien.get(f"{URL}/{b['id']}", headers=h_admin)).json()["potret_basi"]
    r = await klien.post(f"{URL}/{b['id']}/reject", headers=h_admin, json={"alasan": "potret basi, hitung ulang"})
    assert r.status_code == 200, r.text
    c = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (c["status"], c["saldo_buku"], c["selisih"], c["potret_basi"]) == (
        "menunggu_persetujuan", 1_000_000.0, -10_000.0, ""), c
    r = await klien.post(f"{URL}/{c['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200, r.text
    acc = await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0})
    assert await ccs.saldo_buku(acc) == 990_000.0


async def test_G2fix_Z_I3m_galat_kunci_rekening_jadi_menunggu_bukan_500(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                        monkeypatch):
    """Minor putaran 3: galat DB saat memasang kunci rekening → opname menunggu bertanda (kegagalan → `terbit_error`)."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)

    async def rusak(*_a, **_k):
        raise RuntimeError("galat DB sesaat (uji)")
    monkeypatch.setattr(ccs, "_kunci_rekening", rusak)
    r = await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["cash_id"]) == ("menunggu_persetujuan", ""), r.json()
    assert "galat DB sesaat" in r.json()["terbit_error"] and not r.json()["alasan_menunggu"], r.json()


# ═══ Putaran 4 (tinjauan ulang 3) — urutan keputusan per rekening, kunci yang sama untuk Setujui & Batal ═════════════
async def test_G2fix_Z_I3u_P1_potret_di_sela_stempel_dan_simpan_kas(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                    monkeypatch):
    """Probe peninjau ulang 3 P1: potret saldo B jatuh SESUDAH stempel waktu kas A (`disetujui_pada`/`created_at`, diambil
    sebelum kas tersimpan) dan SEBELUM kas A benar-benar tersimpan → saldo B tidak memuat kas A, tetapi cek stempel
    (putaran 3) tidak melihatnya → Setujui B 200, dua kas, saldo 994.000 ≠ fisik 997.000 (merah di `49beb2f`). Kini B
    mencatat urutan keputusan rekening SEBELUM membaca saldo; A menaikkannya SESUDAH kasnya tersimpan → Setujui B 409
    potret basi; satu kas, saldo 997.000.
    Putaran 5 (N4) — tiap keputusan menaikkan urutan DUA kali: pagar CAS sebelum kas ditulis (0 → 1) dan sesudah kas
    tersimpan (1 → 2). B membaca urutan saat A sudah lewat pagar tetapi kasnya belum tersimpan → `urutan_potret` 1, urutan
    akhir 2 (dulu 0 dan 1); potret B tetap basi karena 1 ≠ 2."""
    from services import bank_service
    from services import cash_count_service as ccs
    from services import cash_ledger
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    e0, e1, e2 = asyncio.Event(), asyncio.Event(), asyncio.Event()
    c_pesan, c_saldo, c_nomor = itertools.count(1), itertools.count(1), itertools.count(1)
    asli_pesan, asli_saldo, asli_nomor = (bank_service.pesan_saldo_belum_pasti, ccs.saldo_buku,
                                          cash_ledger.next_cash_number)

    async def pesan(*a, **k):
        if next(c_pesan) == 2:                     # B: sudah lolos "masih menunggu" (A belum disisipkan)
            e0.set()
            await asyncio.wait_for(e1.wait(), 5)   # tunggu A sedang memberi nomor kas (stempel sudah diambil)
        return await asli_pesan(*a, **k)

    async def saldo(a):
        n = next(c_saldo)
        if n == 1:
            await asyncio.wait_for(e0.wait(), 5)
        v = await asli_saldo(a)
        if n == 2:                                 # B: saldo dibaca sebelum kas A tersimpan
            e2.set()
        return v

    async def nomor(*a, **k):
        if next(c_nomor) == 1:                     # kas A: sudah distempel, belum tersimpan
            e1.set()
            await asyncio.wait_for(e2.wait(), 5)
        return await asli_nomor(*a, **k)
    monkeypatch.setattr(bank_service, "pesan_saldo_belum_pasti", pesan)
    monkeypatch.setattr(ccs, "saldo_buku", saldo)
    monkeypatch.setattr(cash_ledger, "next_cash_number", nomor)

    async def kirim():
        return await klien.post(URL, headers={**pt["h"], "Idempotency-Key": uuid.uuid4().hex},
                                json={"account_id": pt["rek"], "jumlah_fisik": 997_000, "catatan": "P1"})
    r1, r2 = await asyncio.gather(kirim(), kirim())
    monkeypatch.setattr(bank_service, "pesan_saldo_belum_pasti", asli_pesan)
    monkeypatch.setattr(ccs, "saldo_buku", asli_saldo)
    monkeypatch.setattr(cash_ledger, "next_cash_number", asli_nomor)
    assert sorted(r.json()["status"] for r in (r1, r2)) == ["disetujui", "menunggu_persetujuan"], (r1.text, r2.text)
    b = next(r.json() for r in (r1, r2) if r.json()["status"] == "menunggu_persetujuan")
    assert (b["urutan_potret"], await ccs._urutan(pt["rek"])) == (1, 2), b
    h_admin = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    assert POTRET_BASI in (await klien.get(f"{URL}/{b['id']}", headers=h_admin)).json()["potret_basi"]
    r = await klien.post(f"{URL}/{b['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 409 and POTRET_BASI in r.json()["detail"], r.text
    kas = await _kas_opname(db, pt["id"])
    saldo_akhir = await ccs.saldo_buku(await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0}))
    assert (len(kas), saldo_akhir) == (1, 997_000.0), (kas, saldo_akhir)


async def test_G2fix_Z_I3u_P2_galat_lepas_kunci_bukan_500(klien, db, akun, sesi, peran_tanpa_acuan, monkeypatch):
    """P2: galat DB saat melepas kunci rekening sesudah opname dibukukan sendiri → tetap 200 (keputusan sudah tercatat);
    kunci yang tertinggal diambil alih sesudah 300 detik."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)

    async def rusak(*_a, **_k):
        raise RuntimeError("galat DB sesaat saat lepas kunci (uji)")
    monkeypatch.setattr(ccs, "_lepas_rekening", rusak)
    r = await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})
    assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text
    assert len(await _kas_opname(db, pt["id"])) == 1
    assert await db.cash_count_locks.count_documents({"_id": pt["rek"]}) == 1   # tertinggal; diambil alih sesudah TTL


async def test_G2fix_Z_I3u_P3_setujui_ulang_kas_sendiri_tidak_buntu(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                     monkeypatch):
    """P3: A dibukukan sendiri (−3.000, saldo 997.000). B (fisik 990.000 → −7.000) menunggu. Setujui B terhenti SESUDAH
    kas B tercatat (tulisan akhir gagal). Dulu Setujui ulang B 409 (potret basi) dan Tolak B 409 (kas sudah tercatat) →
    buntu. Kini Setujui ulang B menuntaskan sagannya (kas B yang sama, tanpa kas baru) → 200.
    Putaran 5 (N2, probe peninjau ulang 4 Q4) — Batal A selama B setengah jalan DITAHAN (409, menyebut B dan cara
    menuntaskannya); dulu lolos dan saldo akhir 993.000 ≠ uang fisik B. Hitung tangan sekarang: 1.000.000 − 3.000 (A) −
    7.000 (B) = 990.000 = uang fisik B; tepat satu kas B."""
    from services import atomic_claim
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    h_admin = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert a["status"] == "disetujui", a
    b = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert b["status"] == "menunggu_persetujuan", b
    asli = atomic_claim.finish_set

    def mati(*_a, **_k):
        raise RuntimeError("proses mati sesudah kas tercatat (uji)")
    monkeypatch.setattr(atomic_claim, "finish_set", mati)
    r = await klien.post(f"{URL}/{b['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    monkeypatch.setattr(atomic_claim, "finish_set", asli)
    assert r.status_code == 500, r.text
    kas_b = [k for k in await _kas_opname(db, pt["id"]) if k.get("ref_id") == b["id"]]
    assert len(kas_b) == 1 and (await db.cash_counts.find_one({"id": b["id"]}))["status"] == "menunggu_persetujuan"
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=h_admin, json={"alasan": "uji P3 batal A"})
    assert r.status_code == 409 and b["number"] in r.json()["detail"] and "Setujui ulang" in r.json()["detail"], r.text
    assert (await db.cash_counts.find_one({"id": a["id"]}))["status"] == "disetujui"   # tanpa niat batal, tanpa pembalik
    r = await klien.post(f"{URL}/{b['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text
    assert [k["id"] for k in await _kas_opname(db, pt["id"]) if k.get("ref_id") == b["id"]] == [kas_b[0]["id"]]
    acc = await db.bank_accounts.find_one({"id": pt["rek"]}, {"_id": 0})
    assert await ccs.saldo_buku(acc) == b["jumlah_fisik"] == 990_000.0


async def test_G2fix_Z_I3u_kunci_rekening_dipegang_setujui_dan_batal_409(klien, db, akun, sesi, peran_tanpa_acuan):
    """Setujui dan Batal memegang kunci rekening yang sama dengan pembukuan sendiri: kunci hidup → 409 sementara
    (`X-Idempotency-Retry`), tanpa kas; urutan keputusan naik sesudah kas (Setujui) dan sesudah pembalikan (Batal).
    Putaran 5 (N4) — tiap keputusan menaikkan urutan dua kali (pagar CAS sebelum tulisan + sesudah tulisan): Setujui
    0 → 2, Batal 2 → 4 (dulu 1 dan 2)."""
    from core_utils import now_iso
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    h_admin = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert a["status"] == "menunggu_persetujuan", a
    await db.cash_count_locks.insert_one({"_id": pt["rek"], "token": "lk_uji", "oleh": "uji", "mulai": now_iso()})
    r = await klien.post(f"{URL}/{a['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 409 and r.json()["detail"] == ccs.PESAN_REKENING_DIPROSES, r.text
    assert r.headers.get("x-idempotency-retry") == "true" and await _kas_opname(db, pt["id"]) == []
    await db.cash_count_locks.delete_one({"_id": pt["rek"]})
    r = await klien.post(f"{URL}/{a['id']}/approve", headers=h_admin, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200 and await ccs._urutan(pt["rek"]) == 2, r.text
    await db.cash_count_locks.insert_one({"_id": pt["rek"], "token": "lk_uji", "oleh": "uji", "mulai": now_iso()})
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=h_admin, json={"alasan": "uji kunci batal"})
    assert r.status_code == 409 and r.json()["detail"] == ccs.PESAN_REKENING_DIPROSES, r.text
    await db.cash_count_locks.delete_one({"_id": pt["rek"]})
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=h_admin, json={"alasan": "uji kunci batal"})
    assert r.status_code == 200 and await ccs._urutan(pt["rek"]) == 4, r.text


async def test_G2fix_Z_I3u_opname_lama_tanpa_urutan_pakai_stempel(db, akun, sesi, peran_tanpa_acuan, klien):
    """Cadangan: opname lama tanpa `urutan_potret` dinilai dengan cek stempel waktu (putaran 3). FIXTURE: opname menunggu
    lama berpotret 1 Januari; opname lain di rekening itu disetujui sesudahnya → potret basi."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert a["status"] == "disetujui", a
    lama = {"id": f"opk_g2fxlm_{uuid.uuid4().hex[:6]}", "number": "OPK-LAMA", "account_id": pt["rek"],
            "status": "menunggu_persetujuan", "potret_pada": "2026-01-01T00:00:00+00:00",
            "dihitung_pada": "2026-01-01T00:00:00+00:00"}
    assert POTRET_BASI in await ccs._potret_basi(lama) and a["number"] in await ccs._potret_basi(lama)
    assert await ccs._potret_basi({**lama, "urutan_potret": await ccs._urutan(pt["rek"])}) == ""


# ═══ Putaran 5 (tinjauan ulang 4; probe `test_zz_probe4_opname.py` Q1, Q2, Q4, Q5) ═══════════════════════════════════
async def _saldo(db, rek):
    from services import cash_count_service as ccs
    return await ccs.saldo_buku(await db.bank_accounts.find_one({"id": rek}, {"_id": 0}))


def _rusak_naik_sekali(monkeypatch, ccs):
    """Galat DB sesaat SEKALI pada kenaikan urutan sesudah pembalikan (Batal) — proses berhenti di sela."""
    asli = ccs._naikkan_urutan
    sekali = {"n": 0}

    async def rusak(acc, sebab):
        if "dibatalkan" in sebab and sekali["n"] == 0:
            sekali["n"] += 1
            raise RuntimeError("galat DB sesaat saat menaikkan urutan (uji)")
        return await asli(acc, sebab)
    monkeypatch.setattr(ccs, "_naikkan_urutan", rusak)
    return asli


async def test_G2fix_Z_I3v_N1_batal_diteruskan_naikkan_urutan(klien, db, akun, sesi, peran_tanpa_acuan, monkeypatch):
    """Probe Q1 + Q2. A dibukukan sendiri (−3.000, saldo 997.000); C (fisik 990.000 → −7.000) menunggu dengan potret
    997.000. Batal A: kas A dibalik, lalu galat sesaat sebelum urutan naik → 500, A `batal` pembalik `pending`. Selama itu
    Setujui C ditahan dengan kalimat yang menyebut A dan tindakannya (Teruskan pembatalan). Teruskan Batal A → 200 dan
    urutan naik (dulu tidak, karena kas A sudah dibalik) → potret C basi, Setujui C 409. Dulu C disetujui: saldo 993.000 ≠
    fisik 990.000. Sekarang saldo 1.000.000 (A dibalik, C belum dibukukan); tolak C lalu hitung ulang."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert a["status"] == "disetujui", a
    c = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (c["status"], c["selisih"]) == ("menunggu_persetujuan", -7_000.0), c
    asli = _rusak_naik_sekali(monkeypatch, ccs)
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "uji N1 batal A"})
    monkeypatch.setattr(ccs, "_naikkan_urutan", asli)
    assert r.status_code == 500, r.text
    da = await db.cash_counts.find_one({"id": a["id"]}, {"_id": 0})
    assert (da["status"], da["batal_gl_status"], da.get("saga_lock")) == ("batal", "pending", None), da
    assert [k for k in await _kas_opname(db, pt["id"]) if k["ref_id"] == a["id"]] == []   # kas A sudah dibalik
    # Q2 — penahan berkalimat tindakan: menyebut opname penahan dan "Teruskan pembatalan" di Opname Kas
    rc = await klien.post(f"{URL}/{c['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    assert rc.status_code == 409 and a["number"] in rc.json()["detail"], rc.text
    assert "Teruskan pembatalan" in rc.json()["detail"] and "Opname Kas" in rc.json()["detail"], rc.text
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "uji N1 teruskan batal A"})
    assert r.status_code == 200 and (r.json()["status"], r.json()["batal_gl_status"]) == ("batal", "posted"), r.text
    assert await ccs._urutan(pt["rek"]) > c["urutan_potret"]
    assert POTRET_BASI in (await klien.get(f"{URL}/{c['id']}", headers=adm)).json()["potret_basi"]
    rc = await klien.post(f"{URL}/{c['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    assert rc.status_code == 409 and POTRET_BASI in rc.json()["detail"], rc.text
    assert await _saldo(db, pt["rek"]) == 1_000_000.0


async def test_G2fix_Z_I3v_N1_potret_di_sela_pagar_dan_pembalikan(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                  monkeypatch):
    """N1 ketat: opname D dihitung TEPAT sebelum kas A dibalik (saldo D 997.000 masih memuat kas A; urutan D = urutan
    sesudah pagar Batal), lalu galat sebelum urutan naik sesudah pembalikan → 500. Teruskan Batal A harus menaikkan urutan
    walau tidak ada lagi kas yang dibalik; kalau tidak, D (−7.000 dari saldo yang sudah tidak berlaku) disetujui → saldo
    993.000 ≠ fisik 990.000. Sekarang Setujui D 409 potret basi; tolak, hitung ulang 990.000 → −10.000 → disetujui,
    saldo 990.000 = fisik."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    assert a["status"] == "disetujui", a
    asli_balik = ccs._balik_kas
    di_sela = {}

    async def balik(doc, kas, actor):
        if "d" not in di_sela:   # Hitung D di sela pagar Batal dan pembalikan kas A
            di_sela["d"] = (await asyncio.create_task(klien.post(URL, headers=pt["h"], json={
                "account_id": pt["rek"], "jumlah_fisik": 990_000, "catatan": "di sela"}))).json()
        return await asli_balik(doc, kas, actor)
    monkeypatch.setattr(ccs, "_balik_kas", balik)
    asli = _rusak_naik_sekali(monkeypatch, ccs)
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "uji N1 di sela"})
    monkeypatch.setattr(ccs, "_naikkan_urutan", asli)
    monkeypatch.setattr(ccs, "_balik_kas", asli_balik)
    assert r.status_code == 500, r.text
    d = di_sela["d"]
    assert (d["status"], d["saldo_buku"], d["selisih"]) == ("menunggu_persetujuan", 997_000.0, -7_000.0), d
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "uji N1 teruskan"})
    assert r.status_code == 200 and r.json()["batal_gl_status"] == "posted", r.text
    rd = await klien.post(f"{URL}/{d['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    assert rd.status_code == 409 and POTRET_BASI in rd.json()["detail"], rd.text
    assert await _saldo(db, pt["rek"]) == 1_000_000.0
    r = await klien.post(f"{URL}/{d['id']}/reject", headers=adm, json={"alasan": "potret basi, hitung ulang"})
    assert r.status_code == 200, r.text
    e = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (e["saldo_buku"], e["selisih"], e["potret_basi"]) == (1_000_000.0, -10_000.0, ""), e
    r = await klien.post(f"{URL}/{e['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200, r.text
    assert await _saldo(db, pt["rek"]) == 990_000.0


async def test_G2fix_Z_I3v_N3_penahan_batal_gagal_menunjuk_posting_gagal(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                          paksa_jurnal_gagal):
    """N3 — opname batal yang jurnal pembaliknya GAGAL (`batal_gl_status: failed`) menahan keputusan opname lain di
    rekening itu; kalimat penahan menyebut opname itu dan Keuangan › Posting Gagal (atau Teruskan pembatalan di Opname
    Kas). Diteruskan lewat `POST …/batal` yang sama (tombol "Teruskan pembatalan") → `posted`, penahan hilang."""
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    c = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (a["status"], c["status"]) == ("disetujui", "menunggu_persetujuan"), (a, c)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction_void", kali=1):
        r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "uji N3 batal gagal"})
    assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    rinci = (await klien.get(f"{URL}/{a['id']}", headers=adm)).json()
    assert (rinci["status"], rinci["batal_gl_status"], rinci["batal_tertunda"]) == ("batal", "failed", True), rinci
    rc = await klien.post(f"{URL}/{c['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    detail = rc.json()["detail"]
    assert rc.status_code == 409 and a["number"] in detail and "Keuangan › Posting Gagal" in detail, rc.text
    assert "Teruskan pembatalan" in detail, detail
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": rinci["alasan_batal"]})
    assert r.status_code == 200 and r.json()["batal_gl_status"] == "posted", r.text
    assert await _saldo(db, pt["rek"]) == 1_000_000.0


async def test_G2fix_Z_I3v_N4_ambil_alih_kunci_saat_pemegang_pertama_menulis(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                              monkeypatch):
    """Probe Q5: Z dibukukan sendiri (saldo 997.000); A (fisik 990.000 → −7.000) menunggu. Setujui A macet DI DALAM
    penulisan kas (nomor kas) lebih dari 300 detik (setara `KUNCI_BASI_DETIK` 0); Batal Z mengambil alih kunci rekening.
    Dulu keduanya 200 → saldo 993.000 ≠ fisik A 990.000. Sekarang Setujui A sedang berjalan (klaim opname A) menahan
    Batal Z → 409 sementara yang menyebut A; Setujui A tuntas → saldo 990.000 = fisik A."""
    from services import cash_count_service as ccs
    from services import cash_ledger
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    z = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (z["status"], a["status"]) == ("disetujui", "menunggu_persetujuan"), (z, a)
    masuk, lepas = asyncio.Event(), asyncio.Event()
    asli = cash_ledger.next_cash_number

    async def nomor(*x, **k):
        if not masuk.is_set():
            masuk.set()
            await asyncio.wait_for(lepas.wait(), 5)
        return await asli(*x, **k)
    monkeypatch.setattr(cash_ledger, "next_cash_number", nomor)

    async def setujui_a():
        return await klien.post(f"{URL}/{a['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})

    async def batal_z():
        await asyncio.wait_for(masuk.wait(), 5)
        monkeypatch.setattr(ccs, "KUNCI_BASI_DETIK", 0)
        await asyncio.sleep(0.01)
        try:
            return await klien.post(f"{URL}/{z['id']}/batal", headers=adm, json={"alasan": "uji N4 batal Z"})
        finally:
            lepas.set()
    ra, rz = await asyncio.gather(setujui_a(), batal_z())
    assert rz.status_code == 409 and a["number"] in rz.json()["detail"], rz.text
    assert rz.headers.get("x-idempotency-retry") == "true"
    assert ra.status_code == 200 and ra.json()["status"] == "disetujui", ra.text
    assert (await db.cash_counts.find_one({"id": z["id"]}))["status"] == "disetujui"
    assert await _saldo(db, pt["rek"]) == a["jumlah_fisik"] == 990_000.0


async def test_G2fix_Z_I3v_N4_pagar_urutan_tanpa_klaim_yang_terlihat(klien, db, akun, sesi, peran_tanpa_acuan,
                                                                     monkeypatch):
    """N4 pagar CAS: Setujui A sudah memeriksa ulang sesudah klaim (potret masih berlaku) lalu macet SEBELUM menulis kas;
    kunci saga A dilepas admin (Kunci Saga) dan kunci rekening basi diambil alih Batal Z yang tuntas (saldo 1.000.000).
    Setujui A melanjutkan: dulu kas A tetap ditulis dari potret 997.000 → saldo 993.000; sekarang urutan rekening tidak
    lagi sama dengan yang diperiksa → pagar gagal → 409 potret basi, tanpa kas A."""
    from services import cash_count_service as ccs
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    z = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (z["status"], a["status"]) == ("disetujui", "menunggu_persetujuan"), (z, a)
    masuk, lepas = asyncio.Event(), asyncio.Event()
    asli = ccs._tolak_bila_kas_lain

    async def tahan(doc, perlakuan, emp):
        hasil = await asli(doc, perlakuan, emp)
        if doc.get("saga_lock") and not masuk.is_set():   # pemeriksaan ulang SESUDAH klaim opname A
            masuk.set()
            await asyncio.wait_for(lepas.wait(), 5)
        return hasil
    monkeypatch.setattr(ccs, "_tolak_bila_kas_lain", tahan)

    async def setujui_a():
        return await klien.post(f"{URL}/{a['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})

    async def batal_z():
        await asyncio.wait_for(masuk.wait(), 5)
        await db.cash_counts.update_one({"id": a["id"]}, {"$unset": {"saga_lock": ""}})   # admin melepas kunci saga A
        monkeypatch.setattr(ccs, "KUNCI_BASI_DETIK", 0)
        await asyncio.sleep(0.01)
        try:
            return await klien.post(f"{URL}/{z['id']}/batal", headers=adm, json={"alasan": "uji N4 pagar"})
        finally:
            lepas.set()
    ra, rz = await asyncio.gather(setujui_a(), batal_z())
    assert rz.status_code == 200 and rz.json()["status"] == "batal", rz.text
    assert ra.status_code == 409 and POTRET_BASI in ra.json()["detail"], ra.text
    assert [k for k in await _kas_opname(db, pt["id"]) if k["ref_id"] == a["id"]] == []
    assert (await db.cash_counts.find_one({"id": a["id"]}))["status"] == "menunggu_persetujuan"
    assert await _saldo(db, pt["rek"]) == 1_000_000.0


async def test_G2fix_Z_I3v_batal_opname_lama_sesudah_baru_diputus_jatuh_tempo(klien, db, akun, sesi, peran_tanpa_acuan):
    """Keputusan lead: Batal opname LAMA sesudah opname yang lebih baru diputus tetap boleh (koreksi), tetapi rekening
    LANGSUNG jatuh tempo hitung ulang. A (−3.000 sendiri, saldo 997.000); B fisik 990.000 → −7.000 disetujui orang kedua
    (saldo 990.000 = fisik B, tidak jatuh tempo). Batal A → saldo 990.000 + 3.000 = 993.000 ≠ fisik B: jawaban Batal
    menyebut hitung ulang dan B; `jatuh_tempo` dan Meja Keuangan memuat rekening itu walau jarak opname belum lewat (urutan
    rekening > `urutan_putus` B). Hitung ulang C fisik 993.000 → selesai → tidak jatuh tempo lagi."""
    from core_utils import now_iso
    from pembantu import AKTOR_UJI
    from services import cash_count_service as ccs
    from services import work_desk_service as desks
    pt = await _pt(akun, sesi, peran_tanpa_acuan)
    adm = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    await db.system_settings.update_one({"scope": "__migrations__"}, {"$set": {ccs.PENANDA_AKTIF: now_iso()}},
                                        upsert=True)   # FIXTURE: fitur aktif sekarang → jarak opname belum lewat

    async def tempo():
        return {x["account"]["id"]: x for x in await ccs.jatuh_tempo([pt["id"]])}
    a = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 997_000})).json()
    b = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 990_000})).json()
    assert (a["status"], b["status"]) == ("disetujui", "menunggu_persetujuan"), (a, b)
    r = await klien.post(f"{URL}/{b['id']}/approve", headers=adm, json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200 and r.json()["urutan_putus"] == await ccs._urutan(pt["rek"]), r.text
    assert await _saldo(db, pt["rek"]) == 990_000.0 and pt["rek"] not in await tempo()
    r = await klien.post(f"{URL}/{a['id']}/batal", headers=adm, json={"alasan": "koreksi opname lama"})
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    assert "hitung ulang" in r.json()["hitung_ulang"] and b["number"] in r.json()["hitung_ulang"], r.json()
    assert await _saldo(db, pt["rek"]) == 993_000.0
    baris = (await tempo()).get(pt["rek"])
    assert baris and b["number"] in baris["hitung_ulang"] and "hitung ulang" in baris["hitung_ulang"], baris
    out = await desks.finance_desk(AKTOR_UJI, {"entity_id": pt["id"]}, [pt["id"]])
    q = next(x for x in out["queues"] if x["id"] == "opname_kas_jatuh_tempo")
    meja = {x["ref_id"]: x for x in q["rows"]}
    assert meja[pt["rek"]]["subtitle"] == baris["hitung_ulang"], meja.get(pt["rek"])
    c = (await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": 993_000})).json()
    assert c["status"] == "selesai" and c["urutan_putus"] == await ccs._urutan(pt["rek"]), c
    assert pt["rek"] not in await tempo()
