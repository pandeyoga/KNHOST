"""G6-B putaran 5 — koreksi harga yang servernya mati di tengah dituntaskan oleh pintu berikutnya, siapa pun yang datang lebih dulu.

Dulu penyapu baru meneruskannya sesudah 10 menit. Di sela itu uang retur bisa diproses memakai harga lama sementara nota
koreksinya sudah terbit untuk roll yang sama: 4 roll Rp 500 ribu, 1 sudah diretur, 1 menunggu, turun 20 % → nilainya 700 ribu,
padahal 2 roll yang masih dipegang bernilai 800 ribu.

Kini semua pintu yang membaca harga pesanan memegang pesanannya lewat `services/pesanan_tuntas.py`. Pemeriksanya
`Toko.cocok` (`test_GB_G6-B_retur_koreksi`): yang ditanggung pelanggan = roll yang dipegangnya × harga berlaku + PPN.
Versi `kill -9` pada MongoDB asli: skrip peninjau `mt.py koreksi retur`."""
from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

_rk = importlib.import_module("tests_mem.test_GB_G6-B_retur_koreksi")
_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_g7t.ABAIKAN.add("order_work_locks")   # kunci pendek: lepas sendiri sesudah prosesnya mati
dunia, _larik, mesin = _rk.dunia, _rk._larik, _g7t.mesin_mati
KSC, KANDA = _rk.KSC, _rk.KANDA
pytestmark = pytest.mark.anyio
BACKEND = Path(__file__).resolve().parents[1]

#: berkas yang boleh memakai kunci pesanan aslinya, beserta sebabnya
ASLI = {
    "services/pesanan_tuntas.py": "pembungkusnya",
    "services/amendment_service.py": "pelanjut koreksinya sendiri",
    "services/kendala_ambil.py": "pelanjut putusan barang kurangnya sendiri",
    "services/koreksi_sesudah_retur.py": "dipanggil pembungkusnya",
    "services/backorder_service.py": "mengisi kekurangan stok, tidak membaca harga; dipanggil saat kunci dilepas",
    "services/transfer_receipt_service.py": "roll pesanan tiba di gudang lain, tidak membaca harga; satu pesanan yang terhenti tidak boleh menahan satu truk",
    "routers/transfers.py": "roll pesanan berangkat ke gudang lain, tidak membaca harga; satu pesanan yang terhenti tidak boleh menahan satu truk",
    "services/pindah_gudang.py": "pelanjut dan pembatal pembuatan pindahannya sendiri; pintu buatnya lewat pesanan_tuntas",
    "services/roll_ditolak_pesanan.py": "mengganti roll yang ditahan mutu, tidak membaca harga; roll yang berpindah dinilai lagi di tulisannya",
    "services/outbound_task_state.py": "tugas gudang berpindah status, dinilai lagi di tulisannya",
    "routers/wms.py": "tugas gudang berpindah status, dinilai lagi di tulisannya",
    "services/gl_service.py": "kuncinya saldo awal persediaan satu PT",
    "services/inspection_service.py": "kuncinya baris SPK",
    "services/goods_receipt_service.py": "kuncinya satu nomor roll di surat jalan pemasok (BM-1), bukan pesanan",
    "services/qc_pesanan.py": "kuncinya QC satu pesanan, bukan pesanannya; tidak membaca harga, dan roll gantinya lewat roll_ditolak_pesanan",
    "services/bank_service.py": "kuncinya rekening",
    "services/isi_tagihan.py": "kuncinya faktur satu pemasok (PP-15), bukan pesanan",
    "services/marketing_cost_service.py": "kuncinya biaya yang mirip di satu PT (PP-15), bukan pesanan",
    "routers/config.py": "kuncinya layar pengaturan",
    "services/custom_role_service.py": "kuncinya hak akses peran",
    "routers/sample_sales.py": "kuncinya harga sample satu artikel",
    "services/customer_price_service.py": "kuncinya harga satu pelanggan untuk satu barang",
    "services/pricelist_service.py": "kuncinya harga satu barang di satu PT",
    "services/kendaraan_service.py": "kuncinya kendaraan dan sopir",
    "services/muat_pindah.py": "kuncinya satu dokumen pindah gudang",
}


async def _mati_di(db, mesin, kerja, k: int):
    """Jalankan `kerja()` lalu matikan tepat sebelum tulisan ke-`k` (0 = tidak dimatikan) → banyaknya tulisan."""
    from services import pegangan
    mesin.update(aktif=True, n=0, k=k)
    try:
        with pegangan.lingkup():   # satu proses: pegangannya ikut mati
            await kerja()
    except BaseException:  # noqa: BLE001 — proses mati
        if not k:
            raise
    finally:
        mesin.update(aktif=False)
    await db.order_work_locks.delete_many({})   # kunci pendek milik proses yang mati sudah lepas sendiri
    return mesin["n"]


async def _bahan(klien, db, dunia, ent, faktor):
    """4 roll terkirim, dibayar 70 %; 1 sudah diretur, 1 barangnya kembali tetapi uangnya belum diproses; koreksi diajukan."""
    t = await _rk._toko(klien, db, dunia, ent, lunas=False)
    await t.bayar(1_400_000 * t.g)
    await t.retur(["refund"])
    ret = await t.retur(["refund"], uang=False)
    return t, ret, await t.usul(faktor)


async def _sampai_nota_terbit(klien, db, dunia, mesin, ent=KANDA, faktor=0.8):
    """→ keadaan yang matinya tepat sesudah nota koreksinya terbit, sebelum koreksinya tercatat berlaku."""
    for k in range(2, 40):
        t, ret, a = await _bahan(klien, db, dunia, ent, faktor)
        await _mati_di(db, mesin, lambda: t.putus(a), k)
        kini = await db.doc_amendments.find_one({"id": a["id"]})
        if await db.credit_notes.find_one({"amendment_id": a["id"]}) and kini["status"] == "approved":
            return t, ret, a
    raise AssertionError("tidak pernah sampai ke titik itu")


async def _tuntas(db, a) -> bool:
    kini = await db.doc_amendments.find_one({"id": a["id"]})
    return kini["status"] in ("applied", "auto_applied") and "saga_lock" not in kini


# ── tiap titik mati, lalu uang returnya diproses lebih dulu ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("ent, faktor", [(KSC, 0.8), (KANDA, 1.1)])
async def test_G1_uang_retur_diproses_sebelum_penyapu(klien, db, dunia, mesin, ent, faktor):
    t, ret, a = await _bahan(klien, db, dunia, ent, faktor)
    banyak = await _mati_di(db, mesin, lambda: t.putus(a), 0)
    assert banyak >= 10 and await _tuntas(db, a)
    rusak = []
    for k in range(1, banyak + 1):
        t, ret, a = await _bahan(klien, db, dunia, ent, faktor)
        await _mati_di(db, mesin, lambda: t.putus(a), k)
        try:
            await t.proses(ret)
            if (await db.doc_amendments.find_one({"id": a["id"]}))["status"] == "pending_approval":   # belum sempat diputus
                await t.putus(a) if k > 3 else await _putus_lagi(t, a)
            assert await _tuntas(db, a), "koreksinya masih menggantung"
            t.catat(faktor)
            await t.cocok()
        except (AssertionError, Exception) as exc:  # noqa: BLE001
            rusak.append((k, repr(exc)[:300]))
    assert not rusak, f"{len(rusak)} dari {banyak} titik\n" + "\n".join(map(str, rusak))


async def _putus_lagi(t, a):
    """Uang returnya diproses sebelum putusannya tercatat: angkanya berubah, jadi penyetuju melihatnya sekali lagi."""
    from fastapi import HTTPException
    try:
        await t.putus(a)
    except HTTPException as exc:
        assert exc.status_code == 409 and "berubah" in str(exc.detail)
        await t.putus(await t.db.doc_amendments.find_one({"id": a["id"]}, {"_id": 0}))


# ── pintu lain ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _bayar(t, ret, dunia):
    """Dengan harga lama masih tersisa Rp 111 ribu; dengan harga yang sudah diputus tagihannya sudah lebih dibayar."""
    with pytest.raises(AssertionError, match="melebihi sisa tagihan"):
        await t.bayar(100_000)


async def _faktur(t, ret, dunia):
    r = await t.klien.post(f"/api/sales-orders/{t.oid}/tax-invoice", headers=dunia["h1"][t.ent], json={})
    assert r.status_code == 200, r.text


async def _koreksi_kedua(t, ret, dunia):
    await t.koreksi(0.9)


@pytest.mark.parametrize("pintu", [_bayar, _faktur, _koreksi_kedua])
async def test_G2_pintu_lain_ikut_menuntaskan(klien, db, dunia, mesin, pintu):
    t, ret, a = await _sampai_nota_terbit(klien, db, dunia, mesin, ent=KSC)
    t.catat(0.8)
    await pintu(t, ret, dunia)
    assert await _tuntas(db, a), t.log
    await t.cocok()
    await t.proses(ret)
    await t.cocok()


async def test_G3_harga_dibaca_benar_selagi_menggantung(klien, db, dunia, mesin):
    """Notanya sudah terbit = harganya sudah berlaku, walau permintaannya belum tercatat berlaku."""
    from services.amendment_service import effective_order
    t, _ret, _a = await _sampai_nota_terbit(klien, db, dunia, mesin)
    assert [i["price"] for i in (await effective_order(await t.so()))["items"]] == [8_000.0]


async def test_G4_tidak_bisa_dituntaskan_pintunya_menunggu(klien, db, dunia, mesin, monkeypatch):
    """Penyelesaiannya ditolak → pintunya berhenti dengan sebabnya; tidak ada uang yang dihitung dari nilai yang belum pasti."""
    from fastapi import HTTPException
    from services import credit_note_service as cns
    t, ret, a = await _sampai_nota_terbit(klien, db, dunia, mesin)

    async def gagal(*_a, **_k):
        raise HTTPException(status_code=409, detail="Periode buku sedang ditutup.")
    with monkeypatch.context() as m:
        m.setattr(cns, "settle", gagal)
        r = await klien.post(f"/api/sales-returns/{ret['id']}/roll-settlement", headers={**dunia["adm"], "X-Entity-Id": t.ent}, json={
            "rolls": [{"roll_id": ret["roll"][0], "outcome": "refund"}], "payout": "", "refund_account_id": dunia["rek"][t.ent]})
    assert r.status_code == 409 and "belum tuntas" in r.text and "Periode buku sedang ditutup" in r.text, r.text
    assert not (await db.sales_returns.find_one({"id": ret["id"]})).get("settlements")
    await t.proses(ret)
    assert await _tuntas(db, a)
    t.catat(0.8)
    await t.cocok()


def _memakai_kunci_asli(berkas: Path) -> bool:
    return any(isinstance(n, ast.ImportFrom) and n.module == "services.kunci_pesanan" and any(a.name == "kunci_pesanan" for a in n.names)
               for n in ast.walk(ast.parse(berkas.read_text(encoding="utf-8"))))


def test_G5_semua_pintu_lewat_kunci_yang_menuntaskan():
    """Pintu baru yang memegang pesanan harus memakai `services.pesanan_tuntas`, atau didaftar di `ASLI` beserta sebabnya."""
    asli = {str(p.relative_to(BACKEND)) for d in ("services", "routers") for p in (BACKEND / d).rglob("*.py") if _memakai_kunci_asli(p)}
    assert asli == set(ASLI), {"belum lewat pesanan_tuntas": sorted(asli - set(ASLI)), "sudah tidak perlu didaftar": sorted(set(ASLI) - asli)}
