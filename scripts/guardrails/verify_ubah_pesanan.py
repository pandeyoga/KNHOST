#!/usr/bin/env python3
"""INV-UBAH-PESANAN-01 (PP-27) — pesanan bisa diubah sampai batas yang benar-benar sudah disiapkan gudang, lewat satu penilai.

  1. SATU PENILAI   status "sudah di gudang" dan yang sudah diambil dinilai `services/ubah_sebagian.py`; mesin dan pintu permintaan tidak
                    membuat daftar status sendiri (`"partially_picked"` dan teman-temannya) dan tidak mengunci seluruh pesanan.
  2. ROLL AMAN      di mesin ubah pesanan, roll hanya dilepas lewat `_release`, yang selalu mengecualikan roll yang sudah diambil.
  3. DITAHAN        tiap pintu yang memulai atau melanjutkan pengambilan (`scan_pick`, `advance`) memanggil `tolak_bila_ditahan`.
  4. DIAJUKAN BATAL tiap pintu di `PINTU_BATAL` memeriksa permintaan batal atau tutup sisa yang menunggu.
  5. SYARAT SAMA    membuat dan mengubah pesanan memakai `minimum_potong.periksa` yang sama.
  6. TIDAK BUNTU    pesan yang dulu menyuruh orang ke pintu yang tertutup tidak kembali.

Uji: `tests_mem/test_PP27_*.py`, `tests/test_bp_PP27_ubah_mongo.py`, `scripts/uji_mati/koreksi_pesanan.py`.

    python scripts/guardrails/verify_ubah_pesanan.py [--self-test]
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Dict, List

BE = Path(__file__).resolve().parents[2] / "backend"
PENILAI, MESIN, PINTU = "services/ubah_sebagian.py", "services/so_override_service.py", "services/permintaan_perubahan_service.py"
STATUS_GUDANG = ("partially_picked", "partially_shipped")   # `picked` juga status roll
AMBIL = ("routers/outbound_picking.py", "routers/wms.py", "services/outbound_picking_service.py")
#: berkas → fungsi yang mengubah pesanan atas perintah orang, dan pemeriksa permintaan batalnya
PINTU_BATAL = {
    "services/lepas_reservasi.py": {"lepas": "_bukan_diajukan_batal", "lepas_semua": "_bukan_diajukan_batal"},
    "services/rencana_ubah.py": {"ubah": "assert_not_pending"},
    "routers/sales_orders_extra.py": {"_ganti_roll": "assert_not_pending"},
    PINTU: {"hambatan": "cancel_request"},
}
SYARAT = {"routers/sales_orders.py": "minimum_potong.periksa(", PINTU: "minimum_potong.periksa("}
BUNTU = ("Pakai Ganti Roll", "Ubah lewat Ganti Roll", "Minta Admin Sales merapikan pesanan", "Rapikan pesanan lewat amandemen", "Minta Admin Sales menyesuaikan SO",
         "tutup sisanya lewat tombol Tutup sisa")


def _fungsi(isi: str) -> Dict[str, ast.AST]:
    return {f.name: f for f in ast.walk(ast.parse(isi)) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}


def _teks(isi: str, f: ast.AST) -> str:
    return ast.get_source_segment(isi, f) or ""


def _panggil(f: ast.AST, nama: str) -> List[ast.Call]:
    return [c for c in ast.walk(f) if isinstance(c, ast.Call) and (getattr(c.func, "attr", "") or getattr(c.func, "id", "")) == nama]


def periksa(berkas: Dict[str, str]) -> List[str]:
    salah: List[str] = []
    for nama in (MESIN, PINTU):
        isi = berkas.get(nama, "")
        pohon = ast.parse(isi)
        for x in ast.walk(pohon):
            if isinstance(x, ast.Constant) and x.value in STATUS_GUDANG:
                salah.append(f"{nama}:{x.lineno}: status gudang `{x.value}` ditulis sendiri, pakai `ubah_sebagian.DI_GUDANG`")
        if "ubah_sebagian.baca(" not in isi:
            salah.append(f"{nama}: tidak menilai yang sudah disiapkan lewat `ubah_sebagian.baca`")
    fungsi = _fungsi(berkas.get(MESIN, ""))
    for n, f in fungsi.items():
        for c in _panggil(f, "release_order_rolls_partial"):
            if n != "_release" or not any(k.arg == "exclude_roll_ids" for k in c.keywords):
                salah.append(f"{MESIN}:{c.lineno} {n}: roll dilepas tanpa mengecualikan yang sudah diambil gudang (pakai `_release`)")
    for nama in AMBIL:
        isi = berkas.get(nama)
        for n, f in _fungsi(isi).items() if isi else []:
            teks = _teks(isi, f)
            mulai = 'assert_can(task, "scan_pick")' in teks or ('"advance"' in teks and "transition(" in teks)
            if mulai and "tolak_bila_ditahan(" not in teks:
                salah.append(f"{nama}:{f.lineno} {n}: barang diambil tanpa memeriksa permintaan perubahan yang menunggu (`tolak_bila_ditahan`)")
    for nama, pintu in PINTU_BATAL.items():
        semua = _fungsi(berkas.get(nama, ""))
        for n, cek in pintu.items():
            if n not in semua:
                salah.append(f"{nama}: fungsi {n} tidak ada lagi, perbarui PINTU_BATAL")
            elif cek not in _teks(berkas[nama], semua[n]):
                salah.append(f"{nama}:{semua[n].lineno} {n}: mengubah pesanan yang sedang diajukan batal (`{cek}`)")
    for nama, tanda in SYARAT.items():
        if tanda not in berkas.get(nama, ""):
            salah.append(f"{nama}: minimum potong tidak diperiksa (`{tanda}…)`)")
    for nama, isi in berkas.items():
        for b in BUNTU:
            if b in isi:
                salah.append(f"{nama}: pesan \"{b}\" menunjuk ke pintu yang tertutup")
    return salah


def _hijau() -> Dict[str, str]:
    """Contoh paling kecil yang memenuhi semua aturan."""
    cek = "async def {n}(o):\n    await {c}(o)\n"
    return {
        MESIN: "async def _release(o):\n    await ubah_sebagian.baca(o)\n    await release_order_rolls_partial(1, 2, 3, 4, exclude_roll_ids=[])\n",
        PINTU: "async def hambatan(o):\n    o.get('cancel_request')\n    await ubah_sebagian.baca(o)\n    await minimum_potong.periksa([], '')\n",
        "routers/sales_orders.py": "async def buat(o):\n    await minimum_potong.periksa([], '')\n",
        "routers/outbound_picking.py": 'async def _ambil(task):\n    _ots.assert_can(task, "scan_pick")\n    await pps.tolak_bila_ditahan(task)\n',
        "services/lepas_reservasi.py": cek.format(n="lepas", c="_bukan_diajukan_batal") + cek.format(n="lepas_semua", c="_bukan_diajukan_batal"),
        "services/rencana_ubah.py": cek.format(n="ubah", c="assert_not_pending"),
        "routers/sales_orders_extra.py": cek.format(n="_ganti_roll", c="assert_not_pending")}


def self_test() -> int:
    h = _hijau()

    def ganti(nama: str, a: str, b: str) -> List[str]:
        assert a in h[nama], (nama, a)
        return periksa({**h, nama: h[nama].replace(a, b)})
    kasus = [
        ("contoh benar hijau", periksa(h) == []),
        ("daftar status sendiri merah", len(periksa({**h, PINTU: h[PINTU] + "X = ('partially_picked', 'confirmed')\n"})) == 1),
        ("tanpa penilai merah", len(ganti(PINTU, "ubah_sebagian.baca(o)", "lain(o)")) == 1),
        ("melepas tanpa kecuali merah", len(ganti(MESIN, ", exclude_roll_ids=[]", "")) == 1),
        ("melepas di luar pintunya merah", len(periksa({**h, MESIN: h[MESIN] + "async def lain():\n    await release_order_rolls_partial(1, exclude_roll_ids=[])\n"})) == 1),
        ("pindai tanpa tahan merah", len(ganti("routers/outbound_picking.py", "    await pps.tolak_bila_ditahan(task)\n", "")) == 1),
        ("ganti roll saat diajukan batal merah", len(ganti("routers/sales_orders_extra.py", "assert_not_pending", "lain")) == 1),
        ("pintu hilang merah", len(ganti("services/rencana_ubah.py", "def ubah", "def ganti")) == 1),
        ("tanpa minimum potong merah", len(ganti("routers/sales_orders.py", "minimum_potong.periksa", "lain")) == 1),
        ("pesan buntu merah", len(periksa({**h, "services/x.py": 'P = "jadi jumlahnya mengikuti roll. Pakai Ganti Roll."\n'})) == 1),
    ]
    gagal = [n for n, ok in kasus if not ok]
    print(f"self-test ubah_pesanan: {len(kasus) - len(gagal)}/{len(kasus)}" + (f" GAGAL {gagal}" if gagal else ""))
    return int(bool(gagal))


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    sumber = {str(p.relative_to(BE)): p.read_text(encoding="utf-8") for d in ("services", "routers") for p in (BE / d).rglob("*.py")}
    hasil = periksa(sumber)
    print("\n".join(hasil) or "INV-UBAH-PESANAN-01: yang belum disiapkan bisa diubah, yang sudah diambil tetap, dan tidak ada pesan buntu")
    sys.exit(int(bool(hasil)))
