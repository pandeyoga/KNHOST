"""PP-01 — penjaga "satu pekerjaan, satu pintu" (INV-PINTU-01…08) terhadap kode aplikasi yang sesungguhnya.

Satu fitur karangan, "retur kilat", disisipkan ke salinan kode di memori: alamat simpan baru, tulisan mutu roll, kas tanpa pembatal, pengaturan yang tidak
dibaca, dan pesan ke tombol yang tidak ada. Setiap pemeriksa harus menahan bagiannya, menyebut pintu resminya, dan tidak menuduh apa pun yang lain.
Kasus kecil tiap pemeriksa ada di `--self-test` masing-masing; di sini dipastikan aturan yang sama bekerja di repo utuh.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[2] / "scripts" / "guardrails"
sys.path.insert(0, str(GUARD))
import _satu_pintu as D  # noqa: E402
import verify_pintu_penjaga as penjaga  # noqa: E402
import verify_satu_pintu as semua  # noqa: E402

KODE = [k for k, _, _ in semua.SEMUA if k != "penjaga"]
MODUL = {k: m for k, _, m in semua.SEMUA}
RUTE = '''"""Retur kilat (karangan uji)."""
from fastapi import APIRouter
from services import retur_kilat_service

router = APIRouter(prefix="/api")


@router.post("/retur-kilat")
async def retur_kilat(body: dict):
    """Mengajukan retur pelanggan dari satu tombol."""
    return await retur_kilat_service.jalankan(body)
'''
LAYANAN = '''"""Retur kilat (karangan uji)."""
from fastapi import HTTPException
from db import db
from services import cash_ledger


async def jalankan(body):
    if not body.get("alasan"):
        raise HTTPException(status_code=409, detail="Alasannya belum diisi. Tekan 'Kilatkan Retur Toko' dulu.")
    await db.inventory_rolls.update_one({"id": body["roll_id"]}, {"$set": {"grade": "B"}})
    return await cash_ledger.create_cash(ref_type="retur_kilat", amount=body["nilai"])
'''
KATALOG = 'from config_registry import E\nE("retur.kilat_boleh", label="Boleh retur kilat")\n'


@pytest.fixture(scope="module")
def asli():
    return D.kini()


@pytest.fixture(scope="module")
def bersih(asli):
    return {k: MODUL[k].periksa(asli) for k in KODE}


@pytest.fixture(scope="module")
def disisipi(asli):
    srv = D.Server({**D.sumber_server(), "routers/retur_kilat.py": RUTE, "services/retur_kilat_service.py": LAYANAN, "config_catalog_kilat.py": KATALOG})
    buku = D.buku()
    buku["angka"] = {**buku["angka"], "Retur kilat hari ini": {"tempat": [{"alamat": "GET /api/x"}, {"alamat": "GET /api/y"}], "tempat_layar": [], "temuan": [], "sumber": "return_service"}}
    k = D.Keadaan(srv, asli.layar, buku, asli.alat)
    return {n: MODUL[n].periksa(k) for n in KODE}


@pytest.mark.parametrize("kode", KODE)
def test_kode_sekarang_hijau(bersih, kode):
    assert [str(m) for m in bersih[kode].baru] == []


#: pemeriksa → (jumlah yang ditahan, potongan yang wajib ada di pesannya)
HARAP = {
    "pekerjaan": (1, ["POST /api/retur-kilat", "routers/retur_kilat.py", "Pintu resminya", "retur", "tanya pemilik"]),
    "yatim": (1, ["POST /api/retur-kilat", "tidak dipanggil", "hapus alamatnya"]),
    "batal": (2, ["Kas jenis 'retur_kilat'", "kas_void_klaim", "tombol di dokumen asalnya"]),
    "kolom": (1, ["services.retur_kilat_service.jalankan", "mutu (grade) roll", "SPK Inspeksi", "Panggil pintunya"]),
    "pengaturan": (1, ["Boleh retur kilat", "tidak dibaca kode mana pun", "value_of"]),
    "angka": (1, ["Retur kilat hari ini", "return_service", "isi `uji`"]),
    "pesan": (1, ["Kilatkan Retur Toko", "retur_kilat_service.py", "persis seperti di layar"]),
}


@pytest.mark.parametrize("kode", KODE)
def test_pelanggaran_buatan_ditahan(disisipi, kode):
    jumlah, isi = HARAP[kode]; pesan = "\n".join(map(str, disisipi[kode].baru))
    assert len(disisipi[kode].baru) == jumlah, pesan
    assert [x for x in isi if x not in pesan] == [], pesan


def test_pintu_kedua_ditahan_walau_didaftarkan(asli):
    """Mendaftarkan alamat baru pada pekerjaan yang sudah punya pintu tidak cukup; yang boleh hanya langkah di dokumen yang sama."""
    srv = D.Server({**D.sumber_server(), "routers/retur_kilat.py": RUTE.replace("await retur_kilat_service.jalankan(body)", "body").replace("from services import retur_kilat_service\n", "")})
    buku = D.buku(); i = "barang_datang.terima"
    for kls in ("pintu", "langkah"):
        buku["rute"] = {**buku["rute"], "POST /api/retur-kilat": {"kelas": kls, "pekerjaan": [i]}}
        baru = MODUL["pekerjaan"].periksa(D.Keadaan(srv, asli.layar, buku, asli.alat)).baru
        assert len(baru) == 1 and "Pintu tambahan" in str(baru[0]) and "Kedatangan Barang (POST /api/goods-receipts" in str(baru[0]), [str(m) for m in baru]


def test_garis_dasar_hanya_boleh_turun(tmp_path, monkeypatch):
    """Di repo git sungguhan: garis dasar yang ditambah ditahan, baik belum maupun sudah di-commit; yang dikurangi lewat."""
    dasar, buku = tmp_path / "scripts/guardrails/baselines/satu_pintu", tmp_path / "scripts/guardrails/data/satu_pintu"
    dasar.mkdir(parents=True); buku.mkdir(parents=True)
    monkeypatch.setattr(D, "AKAR", tmp_path); monkeypatch.setattr(D, "DASAR_DIR", dasar); monkeypatch.setattr(D, "REG_DIR", buku)
    git = lambda *a: subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=uji", "-c", "user.email=uji@contoh.id", *a], check=True, capture_output=True)  # noqa: E731
    tulis = lambda *b: (dasar / "alamat_yatim.json").write_text(json.dumps({"butir": dict.fromkeys(b, "")}))  # noqa: E731
    git("init", "-q"); tulis("POST /a", "POST /b"); (buku / "pemakai_luar.json").write_text('{"isi": {}}'); git("add", "-A"); git("commit", "-qm", "pasang")
    assert penjaga.periksa().baru == []
    tulis("POST /a"); assert penjaga.periksa().baru == []
    git("commit", "-qam", "satu ditutup"); tulis("POST /a", "POST /b")
    ditahan = penjaga.periksa().baru
    assert len(ditahan) == 1 and "bertambah: POST /b" in str(ditahan[0]) and "perbaiki kodenya" in str(ditahan[0])
    git("commit", "-qam", "dinaikkan lagi"); assert len(penjaga.periksa().baru) == 1, "kenaikan yang sudah di-commit tetap terlihat"
    (tmp_path / ".git").rename(tmp_path / "git-hilang")
    assert "Riwayat git tidak terbaca" in str(penjaga.periksa().baru[0])


@pytest.mark.parametrize("kode", [k for k, _, _ in semua.SEMUA])
def test_uji_diri_tiap_pemeriksa(kode, capsys):
    assert MODUL[kode].uji_diri() == 0, capsys.readouterr().out
