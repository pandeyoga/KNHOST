"""G1-B (TAX-S) Tugas 6 — kas manual tidak lagi diam-diam membebankan setor pajak ke 6-4000 (14-RB-04)
(`docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`).

Sebelum unit ini: kas KELUAR manual "Setor PPN Oktober" berkategori Operasional/Lain-lain tercatat dan dijurnal
Dr 6-4000 Beban Operasional Lainnya / Cr kas (`gl_service._cash_out_contra`: tidak ada kata kunci pajak), sehingga
hutang PPN tidak pernah turun. Kini kas keluar manual yang kategori atau keterangannya memuat kata di pengaturan
`tax.setor_pajak_kata_kas_manual` ditolak 400 dan diarahkan ke dokumen Setor pajak. Putaran 1 (I-3): bawaan = FRASA
setoran, bukan kata "ppn"/"pph" lepas, supaya beban sah seperti "Servis AC + PPN 11%" tetap diterima. Kas masuk (mis.
restitusi) tidak diperiksa. G1-fix (U-M3): bawaan hanya frasa setor PPN/PPh (setor/setoran PPN/PPh, setor pajak PPh/PPN);
"setor pajak", "ntpn", "kode billing", "e-billing", "billing pajak" keluar dari bawaan (juga PBB/denda yang sah sebagai
beban) — `test_G1fix_U_pagar_kas.py`.

Persiapan (FIXTURE, sisip langsung): rekening kas besar `ba_g1bk_*` di ent_ksc dan ent_kanda. Kas manual & pengaturan
lewat API (ALUR), sesi admin seed.
"""
import pytest

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "tax.setor_pajak_kata_kas_manual"
DITOLAK = [("Operasional", "Setor PPN Oktober 2026"), ("Lain-lain", "setoran ppn masa okt"),
           ("Operasional", "setor PPh21 karyawan"), ("Lain-lain", "Setor pajak PPN 0123ABCD"),
           ("Operasional", "Setor  pajak PPh 4(2) sewa gudang"),   # spasi ganda tetap terbaca (putaran 1, M-2)
           ("Setoran PPh 23", "jasa angkut")]
#: Putaran 1 (I-3) — beban sah yang MENYEBUT PPN/PPh tetap diterima (bawaan kata = frasa setoran, bukan "ppn"/"pph").
BOLEH = [("Operasional", "Beli ATK kantor"), ("Operasional", "Servis AC + PPN 11%"),
         ("Operasional", "Beli ATK termasuk PPN"), ("Lain-lain", "Biaya notaris (PPN)"),
         ("Operasional", "Jasa angkut, PPh 23 dipotong"), ("Operasional", "Pajak kendaraan (PKB) truk B 1234"),
         ("Lain-lain", "Biaya suppnya mesin")]


async def _rekening(db, ent, tag):
    rek = f"ba_g1bk_{tag}"
    if not await db.bank_accounts.find_one({"id": rek}):
        await db.bank_accounts.insert_one(
            {"id": rek, "name": f"Rekening G1BK {tag}", "account_type": "cash", "cash_type": "kas_besar",
             "entity_id": ent, "is_active": True, "status": "active", "opening_balance": 5_000_000})
    return rek


def _isi(rek, kategori, ket, arah="out"):
    return {"cash_type": "kas_besar", "direction": arah, "amount": 50_000, "category": kategori, "description": ket,
            "account_id": rek}


async def test_G1B_T6_U1_kas_keluar_setor_pajak_ditolak(klien, db, kepala_admin):
    rek = await _rekening(db, KSC, "a")
    h = {**kepala_admin, "X-Entity-Id": KSC}
    for kat, ket in DITOLAK:
        r = await klien.post("/api/cash-transactions", headers=h, json=_isi(rek, kat, ket))
        assert r.status_code == 400, (kat, ket, r.text)
        assert "Pajak › PPN & PPh › Setor pajak" in r.json()["detail"], r.text
    assert await db.cash_transactions.count_documents({"account_id": rek}) == 0


async def test_G1B_T6_U2_yang_bukan_setor_pajak_tetap_jalan(klien, db, kepala_admin):
    rek = await _rekening(db, KSC, "b")
    h = {**kepala_admin, "X-Entity-Id": KSC}
    for kat, ket in BOLEH:
        r = await klien.post("/api/cash-transactions", headers=h, json=_isi(rek, kat, ket))
        assert r.status_code == 200, (kat, ket, r.text)
    # Kas MASUK berkata PPN (restitusi) tidak diperiksa: perilaku lama.
    r = await klien.post("/api/cash-transactions", headers=h, json=_isi(rek, "Lain-lain", "Restitusi PPN 2025", "in"))
    assert r.status_code == 200, r.text


async def test_G1B_T6_U3_daftar_kosong_per_pt_mematikan_pagar_hanya_pt_itu(klien, db, kepala_admin):
    rek_ksc, rek_kanda = await _rekening(db, KSC, "c"), await _rekening(db, KANDA, "d")
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": [], "scope_type": "entity", "scope_id": KANDA, "reason": "uji G1-B pagar kas"}]})
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/cash-transactions", headers={**kepala_admin, "X-Entity-Id": KANDA},
                             json=_isi(rek_kanda, "Operasional", "Setor PPN Oktober"))
        assert r.status_code == 200, r.text
        r = await klien.post("/api/cash-transactions", headers={**kepala_admin, "X-Entity-Id": KSC},
                             json=_isi(rek_ksc, "Operasional", "Setor PPN Oktober"))
        assert r.status_code == 400, r.text
    finally:
        await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": KUNCI, "scope_type": "entity", "scope_id": KANDA, "reason": "pulihkan sesudah uji G1-B"})


async def test_G1B_T6_U4_kata_tambahan_dari_pengaturan(klien, db, kepala_admin):
    rek = await _rekening(db, KSC, "e")
    h = {**kepala_admin, "X-Entity-Id": KSC}
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": ["setor ppn", "setor pajak", "ntpn", "pbb"], "scope_type": "global",
        "scope_id": "", "reason": "uji G1-B kata tambahan"}]})
    assert r.status_code == 200, r.text
    try:
        r = await klien.post("/api/cash-transactions", headers=h, json=_isi(rek, "Operasional", "Bayar PBB gudang"))
        assert r.status_code == 400 and '"pbb"' in r.json()["detail"], r.text
    finally:
        await klien.post("/api/config/values/reset", headers=kepala_admin, json={
            "key": KUNCI, "reason": "pulihkan sesudah uji G1-B"})
