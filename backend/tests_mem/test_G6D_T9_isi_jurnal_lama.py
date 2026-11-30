"""G6-D T9 (kartu pihak Bagian 4, E8; rancangan §6 "Isi jurnal lama", §9 bagian 4; keputusan M11, M46) — skrip ID pihak
untuk jurnal LAMA `backend/scripts/isi_pihak_jurnal.py`. DISIAPKAN, tidak dijalankan terhadap data nyata (H3: menunggu
cadangan K2 + izin tertulis pemilik).

  --cek (bawaan, baca-saja)   laporan per PT per akun pihak (baris, terpetakan, tak terpetakan per jenis jurnal + contoh,
                              campuran, di periode tertutup, nilai) + SIDIK.
  --apply --sidik <x>         per jurnal tulis bersyarat (baris lama tidak berubah sejak dibaca) → baris akun pihak yang
                              pihaknya ditemukan pemeta diberi `party_*` (`party_src="isi_lama"`) + `party_backfill_run`;
                              akun/debit/kredit identik sebelum-sesudah; catatan per jurnal di `journal_party_backfills`.
  --batalkan [--apply]        putaran terakhir (atau `--run-id`) dicabut persis (baris kembali seperti sebelum).

Persiapan: jurnal "lama" = FIXTURE (sisip langsung ke `journal_entries` tanpa bidang pihak, seperti jurnal sebelum G6-D)
atas dokumen sumber FIXTURE (tagihan pemasok, kwitansi kas pelanggan) + satu jurnal tanpa dokumen (tak terpetakan) dan
satu jurnal baru yang sudah dicap pintu posting (tidak disentuh). PT `ent_ksc`.

    python -m pytest backend/tests_mem/test_G6D_T9_isi_jurnal_lama.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

REPO = Path(__file__).resolve().parents[2]
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
CUS, SUP = "cus_g6d9", "sup_g6d9"
SIMPAN: dict = {}


def _id(awal: str) -> str:
    return f"{awal}_g6d9_{uuid.uuid4().hex[:8]}"


def _skrip():
    sys.path.insert(0, str(REPO / "backend" / "scripts"))
    import isi_pihak_jurnal as s
    return s


def _je_lama(st: str, sid: str, baris) -> dict:
    return {"id": _id("je"), "number": _id("JE-LAMA"), "date": HARI_INI, "source_type": st, "source": st,
            "source_id": sid, "status": "posted", "entity_id": KSC, "created_at": now_iso(), "lines": [
                {"account_code": a, "account_name": "", "debit": float(d), "credit": float(c), "description": "lama"}
                for a, d, c in baris]}


async def _potret(db) -> list:
    return [je async for je in db.journal_entries.find({}, {"_id": 0}).sort("id", 1)]


@pytest.fixture(scope="module")
async def dunia(db):
    from services import gl_service as gl
    bill, bill2, kas, rc = _id("vb"), _id("vb"), _id("cash"), _id("arc")
    await db.vendor_bills.insert_many([{"id": bill, "bill_number": "VB-G6D9", "supplier_id": SUP, "entity_id": KSC},
                                       {"id": bill2, "bill_number": "VB-G6D9-2", "supplier_id": SUP, "entity_id": KSC}])
    await db.ar_receipts.insert_one({"id": rc, "number": "AR-G6D9", "customer_id": CUS, "entity_id": KSC})
    await db.cash_transactions.insert_one({"id": kas, "number": "KAS-G6D9", "ref_type": "ar_receipt", "ref_id": rc,
                                           "entity_id": KSC})
    lama = [_je_lama("vendor_bill", bill, [("1-1300", 500_000, 0), ("2-1100", 0, 500_000)]),
            _je_lama("cash_transaction", kas, [("1-1100", 300_000, 0), ("2-1400", 0, 300_000)]),
            _je_lama("manual", "", [("6-4000", 70_000, 0), ("1-1200", 0, 70_000)])]       # tanpa dokumen: tak terpetakan
    await db.journal_entries.insert_many([dict(x) for x in lama])                            # FIXTURE "jurnal lama"
    baru = await gl._insert_entry(   # noqa: SLF001 — jurnal baru: sudah dicap pintu posting, tidak disentuh skrip
        lines=[{"account_code": "1-1300", "debit": 1_000, "credit": 0},
               {"account_code": "2-1100", "debit": 0, "credit": 1_000}],
        description="baru", date=now_iso(), source_type="vendor_bill", source_id=bill2, entity_id=KSC,
        created_by="uji")
    return {"lama": lama, "baru": baru, "bill": bill, "kas": kas}


async def test_G6D_T9_U1_cek_tidak_menulis_dan_melaporkan(db, dunia):
    s = _skrip()
    sebelum = await _potret(db)
    lap = await s.lapor()
    assert await _potret(db) == sebelum                                   # mode lapor: tidak menulis apa pun
    pt = next(p for p in lap["per_pt"] if p["entity_id"] == KSC)
    akun = {a["kode"]: a for a in pt["akun"]}
    assert (akun["2-1100"]["baris"], akun["2-1100"]["terpetakan"]) == (1, 1)
    assert (akun["2-1400"]["baris"], akun["2-1400"]["terpetakan"]) == (1, 1)
    assert akun["1-1200"]["tak_terpetakan"] == {"manual": {"jumlah": 1, "contoh": [dunia["lama"][2]["number"]]}}
    assert akun["2-1100"]["nilai"] == 500_000 and lap["rencana"] == 2 and lap["sidik"]
    SIMPAN["sidik"] = lap["sidik"]


async def test_G6D_T9_U2_sidik_beda_ditolak(db, dunia):
    s = _skrip()
    with pytest.raises(ValueError, match="Sidik"):
        await s.terapkan("sidik-salah", oleh="uji")


async def test_G6D_T9_U3_apply_mengisi_identik_dan_idempoten(db, dunia):
    from services import party_statement_service as pss
    s = _skrip()
    rk_sebelum = await pss.rekening_pemasok(SUP, KSC, HARI_INI, HARI_INI)
    rkp_sebelum = await pss.gabungan_pelanggan(CUS, KSC, HARI_INI, HARI_INI)
    lama = {je["id"]: je for je in dunia["lama"]}
    hasil = await s.terapkan(SIMPAN["sidik"], oleh="uji")
    assert hasil["diubah"] == 2 and hasil["run_id"]
    SIMPAN["run"] = hasil["run_id"]
    for jid, asal in lama.items():
        kini = await db.journal_entries.find_one({"id": jid}, {"_id": 0})
        assert [(ln["account_code"], ln["debit"], ln["credit"]) for ln in kini["lines"]] == \
            [(ln["account_code"], ln["debit"], ln["credit"]) for ln in asal["lines"]]      # akun/debit/kredit identik
        assert {k: v for k, v in kini.items() if k not in ("lines", "party_backfill_run")} == \
            {k: v for k, v in asal.items() if k != "lines"}                               # nomor, tanggal, status sama
    vb = await db.journal_entries.find_one({"id": dunia["lama"][0]["id"]}, {"_id": 0})
    b = next(ln for ln in vb["lines"] if ln["account_code"] == "2-1100")
    assert (b["party_type"], b["party_id"], b["party_src"], b["party_status"]) == ("pemasok", SUP, "isi_lama", "ada")
    assert not any(k.startswith("party_") for k in vb["lines"][0])
    kas = await db.journal_entries.find_one({"id": dunia["lama"][1]["id"]}, {"_id": 0})
    assert next(ln for ln in kas["lines"] if ln["account_code"] == "2-1400")["party_id"] == CUS
    manual = await db.journal_entries.find_one({"id": dunia["lama"][2]["id"]}, {"_id": 0})
    assert manual == lama[dunia["lama"][2]["id"]]                         # tak terpetakan: tidak disentuh
    baru = await db.journal_entries.find_one({"id": dunia["baru"]["id"]}, {"_id": 0})
    assert "party_backfill_run" not in baru and baru["lines"][1]["party_src"] == "dokumen"
    assert await db.journal_party_backfills.count_documents({"run_id": SIMPAN["run"]}) == 2
    # uji emas: rekening koran pemasok identik sebelum/sesudah isi jurnal lama
    assert await pss.rekening_pemasok(SUP, KSC, HARI_INI, HARI_INI) == rk_sebelum
    rkp = await pss.gabungan_pelanggan(CUS, KSC, HARI_INI, HARI_INI)
    assert rkp == rkp_sebelum and rkp["closing"]["titipan"] == 300_000
    # ulang: tidak ada lagi yang diubah
    lagi = await s.terapkan((await s.lapor())["sidik"], oleh="uji")
    assert lagi["diubah"] == 0


async def test_G6D_T9_U4_batalkan_memulihkan_persis(db, dunia):
    s = _skrip()
    kering = await s.batalkan(apply=False)
    assert kering["run_id"] == SIMPAN["run"] and kering["dipulihkan"] == 0 and kering["akan_dipulihkan"] == 2
    hasil = await s.batalkan(apply=True, oleh="uji")
    assert hasil["dipulihkan"] == 2 and hasil["dilewati"] == []
    for asal in dunia["lama"]:
        kini = await db.journal_entries.find_one({"id": asal["id"]}, {"_id": 0})
        assert kini == asal, kini                                          # baris kembali persis, penanda putaran hilang
    assert await db.journal_party_backfills.count_documents({"run_id": SIMPAN["run"], "dibatalkan_pada": {"$ne": ""}}) == 2
    assert (await s.batalkan(apply=True, oleh="uji"))["run_id"] == ""      # tidak ada lagi putaran untuk dibatalkan


def test_G6D_T9_U5_bantuan_bawaan_mode_lapor():
    out = subprocess.run([sys.executable, str(REPO / "backend" / "scripts" / "isi_pihak_jurnal.py"), "--help"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    for kata in ("--cek", "--apply", "--sidik", "--batalkan"):
        assert kata in out.stdout, kata
    js = (REPO / "scripts" / "kartu_pihak" / "cek_pihak_jurnal_vps.js").read_text(encoding="utf-8")
    assert "countDocuments" in js and "updateOne" not in js and "updateMany" not in js and "insert" not in js
