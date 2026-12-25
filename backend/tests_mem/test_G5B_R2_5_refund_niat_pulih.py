"""G5-B putaran perbaikan 2 — butir 5 (NB-R6): niat pengembalian dana pemasok lewat kasus (`terima_refund_supplier`) yang
tertahan sesudah proses mati punya JALAN PULIH (probe-b3 P1/P1b dijadikan uji).

Dulu: versi kolam tersimpan di isi niat; ulang (panel/layar kasus) memakai versi basi → 409 selamanya, niat `pending`
terus mengurangi uang muka tersedia, kasus macet. Kini:
* langkah kunci kolam yang belum tercatat (proses mati sebelum/ sesudah menaikkan versi) memeriksa ULANG di bawah niat
  yang sudah tertulis: versi segar dulu, lalu sisa kolam TANPA niat kasus ini; cukup → versi segar dinaikkan, niat
  diteruskan (idempoten: kenaikan versi oleh niat itu sendiri tidak menahan);
* `kunci_kolam_versi` tidak ikut dibandingkan saat Selesaikan ulang dari layar kasus (isi sama → diteruskan);
* sisa tidak cukup lagi → niat yang belum berefek DICABUT (409 "Muat ulang"), berhenti mengurangi uang muka tersedia.

Fixture disisipkan langsung: pemasok `sup_r25*`, rekening `rek_r25`; U3 menyisip satu pemakaian `dipesan` 400.000 (penulis
yang menilai sebelum niat tertulis). Kasus lewat API. Hitungan tangan: kasus uang muka 500.000; refund 200.000 → tersedia
300.000 sesudah tuntas; U3: sisa 500.000 − 400.000 = 100.000 < 200.000 → niat dicabut, tersedia 100.000.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah

KSC = "ent_ksc"
REK = "rek_r25"
ADMIN = {"id": "u_r25", "name": "Admin R25", "role": "admin"}


class Mati(BaseException):
    """Proses mati: tidak ditangkap `except Exception` mana pun."""


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R25", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    return {}


def _isi(aksi, sup, nominal):
    isi = {"action": aksi, "reason_code": "supplier_advance", "supplier_id": sup, "amount": nominal}
    if aksi == "terima_refund_supplier":
        isi["account_id"] = REK
    return isi


async def _kasus(klien, h, sup, nominal):
    r = await klien.post("/api/finance-cases", headers=h, json={
        "case_type": "lebih_bayar_supplier", "amount": nominal, "supplier_id": sup, "entity_id": KSC,
        "source": {"kind": "manual", "label": "uji pulih niat"}})
    assert r.status_code == 200, r.text
    return r.json()


async def _refund_mati(db, klien, h, sup, monkeypatch, *, sesudah_naik):
    """Kasus uang muka 500.000 tuntas; kasus refund 200.000 mati di langkah kunci kolam (sebelum/sesudah naik versi)."""
    from services import finance_case_actions as fca
    from services import finance_case_service as fcs
    await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": f"Pemasok {sup}", "entity_id": KSC,
                                   "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    from pembantu_lebih_bayar import lebih_bayar   # P1-F — uang muka hanya dari kelebihan bayar yang nyata
    await lebih_bayar(db, sup, KSC, 500_000)
    c0 = await _kasus(klien, h, sup, 500_000)
    r = await klien.post(f"/api/finance-cases/{c0['id']}/resolve", headers=h, json=_isi("uang_muka_supplier", sup, 500_000))
    assert r.status_code == 200, r.text
    case = await _kasus(klien, h, sup, 200_000)
    asli = fca._naik_kolam_refund

    async def _mati(*a, **kw):
        if sesudah_naik:
            await asli(*a, **kw)
        raise Mati()
    monkeypatch.setattr(fca, "_naik_kolam_refund", _mati)
    from schemas_finance_case import CaseResolveInput   # isi dibentuk seperti pintu HTTP (`routers/finance_cases.resolve_case`)
    body = CaseResolveInput(**_isi("terima_refund_supplier", sup, 200_000)).model_dump()
    body["allocations"] = []
    with pytest.raises(Mati):
        await fcs.resolve(case["id"], body, ADMIN, None)
    monkeypatch.undo()
    await db.finance_cases.update_one({"id": case["id"]}, {"$unset": {"saga_lock": ""}})   # Kunci Saga dilepas admin
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert c["resolution_intent"]["status"] == "pending" and not c["resolution_intent"].get("steps")
    return case


async def _tersedia(sup):
    from services import supplier_advance_service as sas
    return (await sas.uang_muka_tersedia(KSC, sup, "usaha"))["tersedia"]


async def test_G5B_R2_5_U1_mati_sebelum_naik_versi_lalu_kolam_berubah_layar_kasus_meneruskan(
        klien, kepala_admin, db, siap, monkeypatch):
    from services import supplier_advance_service as sas
    case = await _refund_mati(db, klien, kepala_admin, "sup_r25a", monkeypatch, sesudah_naik=False)
    v = await sas.versi_kolam(KSC, "sup_r25a", "usaha")
    assert await sas.naikkan_versi(KSC, "sup_r25a", "usaha", v)          # penulis lain di sela (tanpa memakai uang)
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=kepala_admin,
                         json=_isi("terima_refund_supplier", "sup_r25a", 200_000))
    assert r.status_code == 200, r.text
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert c["status"] == "resolved" and (c.get("resolution_intent") or {}).get("status") != "pending"
    assert await jumlah("cash_transactions", {"ref_type": "finance_case", "ref_id": case["id"]}) == 1
    assert await _tersedia("sup_r25a") == 300_000


async def test_G5B_R2_5_U2_mati_sesudah_naik_versi_sendiri_panel_meneruskan(klien, kepala_admin, db, siap,
                                                                           monkeypatch):
    from services import finance_case_service as fcs
    case = await _refund_mati(db, klien, kepala_admin, "sup_r25b", monkeypatch, sesudah_naik=True)
    doc = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    await fcs.resume_resolution(doc, ADMIN)                              # ulang panel: tanpa penulis lain
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert c["status"] == "resolved" and (c.get("resolution_intent") or {}).get("status") != "pending"
    assert await jumlah("cash_transactions", {"ref_type": "finance_case", "ref_id": case["id"]}) == 1
    assert await _tersedia("sup_r25b") == 300_000


async def test_G5B_R2_5_U3_sisa_tidak_cukup_niat_dicabut_berhenti_mengurangi(klien, kepala_admin, db, siap,
                                                                            monkeypatch):
    from services import finance_case_service as fcs
    case = await _refund_mati(db, klien, kepala_admin, "sup_r25c", monkeypatch, sesudah_naik=False)
    c0 = await db.finance_cases.find_one({"resolution.action": "uang_muka_supplier", "supplier_id": "sup_r25c"},
                                         {"_id": 0, "id": 1})
    await db.uang_muka_pemakaian.insert_one({
        "id": "ump_pakai_r25c", "entity_id": KSC, "pihak_id": "sup_r25c", "ledger": "usaha", "pintu": "bayar_tagihan",
        "dokumen_nomor": "VB-R25C", "nominal": 400_000, "status": "dipesan", "gl_status": "pending",
        "sumber": [{"jenis": "kasus", "id": c0["id"], "nomor": "", "nominal": 400_000}]})
    from services import supplier_advance_service as sas            # penulis itu menaikkan versi (pola `pesan`)
    assert await sas.naikkan_versi(KSC, "sup_r25c", "usaha", await sas.versi_kolam(KSC, "sup_r25c", "usaha"))
    assert await _tersedia("sup_r25c") == 0                             # 500.000 − 400.000 − niat 200.000 (dibatasi 0)
    doc = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    with pytest.raises(RuntimeError) as e:
        await fcs.resume_resolution(doc, ADMIN)
    assert "Muat ulang" in str(e.value)
    c = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert not c.get("resolution_intent") and c["status"] != "resolved" and "saga_lock" not in c
    assert await jumlah("cash_transactions", {"ref_type": "finance_case", "ref_id": case["id"]}) == 0
    assert await _tersedia("sup_r25c") == 100_000                        # niat dicabut berhenti mengurangi
