"""BARANG-BARU-CST (22 Des 2026) — daftarkan barang baru opname Gudang Woven PT Cipta Sandang (produksi, SEKALI JALAN).

Perintah pemilik 22 Des 2026 (setuju JHY & BAG, setuju gudang Rancamalang · Gudang Woven, "didaftarkan sesudah deploy TAPI
JANGAN dicetak — saya coba cetak sendiri dari ERP"; "warna angka dicatat apa adanya"). Sumber: berkas persiapan
`Persiapan_Barang_Baru_CST_Woven_2026-12-22.xlsx` (lembar "Pemasok", "Induk & Varian", "Roll (BMM)"; 134 roll, 10.235 yd).

Yang dibuat (semuanya di buku PT Cipta Sandang `ent_6ebaa8f9768c`, kode PT `CS`):
  1. Pemasok "MR. JAE HYUN" kode singkat JHY dan "PT. BUDI AGUNG" kode singkat BAG — urutan & klaim atomik sama dengan
     `POST /api/suppliers` (`kode_produk_service.siapkan_kode_pemasok` → nomor `SUP-` → tulis; gagal → klaim dilepas).
     Sudah ada (nama sama, PT sama, kode sama) → dipakai ulang.
  2. Induk artikel kode baru (`product_template_service.create_template`, jalur `POST /api/product-templates`):
     "SNOWY SILKY" (JHY) dan "CERUTY UL" (BAG) — kategori Woven (WV), asal Lokal, kain jadi woven, satuan yard; kode
     `CS-WV26NNNNNN-L-JHY|BAG` dibuat sistem. Sumbu: Warna (nama warna PERSIS seperti berkas, mis. "10 - 960") × Grade A.
  3. Varian lewat generator induk (`generate_variants`, jalur `POST …/generate-variants`): nomor warna 001.. urut berkas
     (HITAM, BW, 10 - 960 / MOCCA, BW), grade A tanpa akhiran.
  4. Barang Masuk Manual (mode adaptasi) satu per pemasok di gudang `wh_84d3c289de81`, lot `000000`, satuan yard, panjang
     per roll urut lembar "Roll (BMM)", TANPA HPP (`manual_receipt_service.create` → `post`; roll + mutasi per roll, tanpa
     jurnal). TIDAK ADA job cetak label — pemilik mencetak sendiri dari ERP.

Semua tulisan lewat LAPISAN LAYANAN yang sama dengan router (nomor, klaim kode, penghitung, mutasi, audit tetap berlaku);
pelaku = akun admin aktif yang SUDAH ADA (bawaan admin aktif pertama; `--akun` untuk akun lain) dengan nama pelaku
"Skrip pendaftaran barang baru (perintah pemilik 22 Des 2026)" di jejak audit/dokumen.

Aman diulang: pemasok dikenali dari nama + PT (+ kode), induk dari nama + PT pendaftar + pemasok, varian dari induk + warna,
BMM dari catatan bertanda `[BARANG-BARU-CST-2026-12-22]` + `[<kode pemasok>]`. Jalan ulang sesudah sukses tidak membuat
apa pun; sesudah gagal di tengah melanjutkan dari titik berhenti (draf BMM diposting, posting terputus diambil alih).

  # di VPS (berkas sudah disalin ke kontainer, mis. /tmp/barang_baru_cst.xlsx):
  docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_2026_12_22 \
      --cek --berkas /tmp/barang_baru_cst.xlsx
  docker exec -i -w /app/backend kn-backend python -m scripts.opname_awal.daftar_barang_baru_cst_2026_12_22 \
      --terapkan --berkas /tmp/barang_baru_cst.xlsx --backup-ok

Kode keluar: 0 = selesai/rencana bersih · 2 = penghalang (tidak ada yang ditulis) · 1 = gagal di tengah (jalankan ulang).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]          # backend/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")                           # hanya dev; env kontainer (DB_NAME, MONGO_URL) tidak ditimpa

TANDA = "[BARANG-BARU-CST-2026-12-22]"
AKTOR = "Skrip pendaftaran barang baru (perintah pemilik 22 Des 2026)"
PT = "ent_6ebaa8f9768c"
KODE_PT = "CS"
KATEGORI = "Woven"
KODE_KATEGORI = "WV"
ASAL = "lokal"
GRADE = "A"
GUDANG = "wh_84d3c289de81"
NAMA_GUDANG = "Rancamalang · Gudang Woven"
LOT = "000000"
SATUAN = "yard"
LINI = "woven"
JUMLAH_ROLL = 134
TOTAL_YARD = 10235.0
BERKAS_BAWAAN = "/tmp/barang_baru_cst.xlsx"
#: Rencana yang disetujui pemilik 22 Des 2026. Berkas HARUS cocok persis (nama, kode, urutan warna, jumlah roll & yard);
#: panjang per roll dibaca dari berkas.
RENCANA: List[Dict[str, Any]] = [
    {"pemasok": "MR. JAE HYUN", "kode": "JHY", "bmm": "BMM-1", "induk": "SNOWY SILKY",
     "warna": [("HITAM", 12, 1118.0), ("BW", 46, 4193.0), ("10 - 960", 7, 623.0)]},
    {"pemasok": "PT. BUDI AGUNG", "kode": "BAG", "bmm": "BMM-2", "induk": "CERUTY UL",
     "warna": [("MOCCA", 52, 3275.0), ("BW", 17, 1026.0)]},
]
WIB = timezone(timedelta(hours=7))
EPS = 1e-6


def log(msg: str = "") -> None:
    print(msg, flush=True)


def jam() -> str:
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")


def yd(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") if abs(x - round(x)) < EPS else f"{x:,.2f}"


class Penghalang(Exception):
    """Keadaan yang harus diputus manusia — tidak ada yang ditulis."""


# ─── Berkas persiapan ────────────────────────────────────────────────────────────────────────────────────────────────
def _teks(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _angka(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _kolom(head: Tuple[Any, ...], perlu: List[str], lembar: str) -> Dict[str, int]:
    nama = [_teks(h) for h in head]
    kurang = [h for h in perlu if h not in nama]
    if kurang:
        raise Penghalang(f"Lembar '{lembar}' tanpa kolom {kurang} (kolom ada: {nama}).")
    return {h: nama.index(h) for h in perlu}


def baca_berkas(path: str) -> Dict[str, Any]:
    """Baca & periksa berkas persiapan terhadap RENCANA. → `{sha256, rencana: [{…, warna: [{warna, panjang[]}]}]}`."""
    import openpyxl
    p = Path(path)
    if not p.is_file():
        raise Penghalang(f"Berkas {path} tidak ada (salin dulu ke kontainer).")
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
    try:
        for nm in ("Pemasok", "Induk & Varian", "Roll (BMM)"):
            if nm not in wb.sheetnames:
                raise Penghalang(f"Berkas tanpa lembar '{nm}' (ada: {wb.sheetnames}).")
        salah: List[str] = []
        per_artikel = {r["induk"]: r for r in RENCANA}
        harap = {(r["induk"], w): (n, t) for r in RENCANA for (w, n, t) in r["warna"]}

        # Lembar Pemasok
        rows = list(wb["Pemasok"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["Nama pemasok (dari berkas)", "PT pemilik catatan", "Kode singkat (usulan)",
                             "Jumlah artikel", "Jumlah roll"], "Pemasok")
        sup = {}
        for r in rows[1:]:
            nama = _teks(r[k["Nama pemasok (dari berkas)"]])
            if nama:
                sup[nama] = r
        if sorted(sup) != sorted(x["pemasok"] for x in RENCANA):
            salah.append(f"Pemasok di berkas {sorted(sup)} ≠ rencana {[x['pemasok'] for x in RENCANA]}")
        for x in RENCANA:
            r = sup.get(x["pemasok"])
            if not r:
                continue
            if _teks(r[k["Kode singkat (usulan)"]]).upper() != x["kode"]:
                salah.append(f"Kode singkat {x['pemasok']} di berkas '{_teks(r[k['Kode singkat (usulan)']])}' ≠ "
                             f"{x['kode']} (disetujui pemilik)")
            if not _teks(r[k["PT pemilik catatan"]]).upper().startswith(KODE_PT):
                salah.append(f"PT pemasok {x['pemasok']} di berkas '{_teks(r[k['PT pemilik catatan']])}' bukan {KODE_PT}")
            if _angka(r[k["Jumlah roll"]]) != float(sum(n for _, n, _ in x["warna"])):
                salah.append(f"Jumlah roll pemasok {x['pemasok']} di berkas {r[k['Jumlah roll']]} ≠ "
                             f"{sum(n for _, n, _ in x['warna'])}")

        # Lembar Induk & Varian
        rows = list(wb["Induk & Varian"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["Jenis", "Nama artikel", "Warna", "Nomor warna", "PT pendaftar", "Kategori", "Asal",
                             "Pemasok", "Grade", "Jumlah roll", "Total yard"], "Induk & Varian")
        induk_brk: List[str] = []
        varian_brk: Dict[str, List[Tuple[str, str, Any, Any, str]]] = {}
        for r in rows[1:]:
            jenis = _teks(r[k["Jenis"]]).upper()
            if not jenis:
                continue
            art = _teks(r[k["Nama artikel"]])
            x = per_artikel.get(art)
            if not x:
                salah.append(f"Artikel '{art}' di lembar Induk & Varian tidak ada di rencana")
                continue
            if _teks(r[k["PT pendaftar"]]).upper() != KODE_PT or not _teks(r[k["Kategori"]]).startswith(KATEGORI) \
                    or not _teks(r[k["Asal"]]).upper().startswith("L") or _teks(r[k["Pemasok"]]) != x["pemasok"]:
                salah.append(f"Baris {jenis} {art}: PT/kategori/asal/pemasok tidak sesuai rencana "
                             f"({_teks(r[k['PT pendaftar']])} · {_teks(r[k['Kategori']])} · {_teks(r[k['Asal']])} · "
                             f"{_teks(r[k['Pemasok']])})")
            if jenis == "INDUK":
                induk_brk.append(art)
            else:
                varian_brk.setdefault(art, []).append((_teks(r[k["Warna"]]), _teks(r[k["Nomor warna"]]),
                                                       _angka(r[k["Jumlah roll"]]), _angka(r[k["Total yard"]]),
                                                       _teks(r[k["Grade"]]).upper()))
        if induk_brk != [x["induk"] for x in RENCANA]:
            salah.append(f"Induk di berkas {induk_brk} ≠ rencana {[x['induk'] for x in RENCANA]}")
        for x in RENCANA:
            got = varian_brk.get(x["induk"], [])
            want = [(w, f"{i:03d}", float(n), float(t), GRADE) for i, (w, n, t) in enumerate(x["warna"], start=1)]
            if got != want:
                salah.append(f"Varian {x['induk']} di berkas {got} ≠ rencana {want}")

        # Lembar Roll (BMM)
        rows = list(wb["Roll (BMM)"].iter_rows(values_only=True))
        k = _kolom(rows[0], ["No", "Dokumen BMM (usulan)", "Artikel", "Warna", "Grade", "LOT", "Roll ke-",
                             "Panjang (yard)", "Satuan", "Gudang (usulan)"], "Roll (BMM)")
        panjang: Dict[Tuple[str, str], List[float]] = {}
        no_harap = 1
        for i, r in enumerate(rows[1:], start=2):
            if all(_teks(c) == "" for c in r):
                continue
            if r[k["No"]] is None and _teks(r[k["Dokumen BMM (usulan)"]]).upper() == "TOTAL":
                break
            pfx = f"Roll (BMM) baris {i}: "
            if _angka(r[k["No"]]) != float(no_harap):
                salah.append(pfx + f"No {r[k['No']]} (harus {no_harap})")
            no_harap += 1
            art, warna = _teks(r[k["Artikel"]]), _teks(r[k["Warna"]])
            x = per_artikel.get(art)
            if not x or (art, warna) not in harap:
                salah.append(pfx + f"artikel/warna '{art}' / '{warna}' tidak ada di rencana")
                continue
            if _teks(r[k["Dokumen BMM (usulan)"]]) != f"{x['bmm']} · {x['pemasok']}":
                salah.append(pfx + f"dokumen '{_teks(r[k['Dokumen BMM (usulan)']])}' ≠ '{x['bmm']} · {x['pemasok']}'")
            if _teks(r[k["Grade"]]).upper() != GRADE:
                salah.append(pfx + f"grade '{_teks(r[k['Grade']])}' (harus {GRADE})")
            lot = r[k["LOT"]]
            if not (_teks(lot) == LOT or (_angka(lot) == 0.0)):
                salah.append(pfx + f"LOT '{_teks(lot)}' (harus {LOT})")
            if _teks(r[k["Satuan"]]).casefold() != SATUAN:
                salah.append(pfx + f"satuan '{_teks(r[k['Satuan']])}' (harus {SATUAN})")
            if _teks(r[k["Gudang (usulan)"]]) != NAMA_GUDANG:
                salah.append(pfx + f"gudang '{_teks(r[k['Gudang (usulan)']])}' (harus {NAMA_GUDANG})")
            lst = panjang.setdefault((art, warna), [])
            if _angka(r[k["Roll ke-"]]) != float(len(lst) + 1):
                salah.append(pfx + f"Roll ke- {r[k['Roll ke-']]} (harus {len(lst) + 1})")
            q = _angka(r[k["Panjang (yard)"]])
            if q is None or not (0 < q <= 1000):
                salah.append(pfx + f"panjang '{_teks(r[k['Panjang (yard)']])}' (harus angka 0 < x ≤ 1.000)")
                continue
            lst.append(q)
        total_roll = sum(len(v) for v in panjang.values())
        total_yard = round(sum(sum(v) for v in panjang.values()), 4)
        if total_roll != JUMLAH_ROLL or abs(total_yard - TOTAL_YARD) > EPS:
            salah.append(f"Total lembar Roll (BMM) {total_roll} roll / {yd(total_yard)} yd ≠ "
                         f"{JUMLAH_ROLL} roll / {yd(TOTAL_YARD)} yd")
        for (art, warna), (n, t) in harap.items():
            v = panjang.get((art, warna), [])
            if len(v) != n or abs(sum(v) - t) > EPS:
                salah.append(f"{art} {warna}: lembar Roll {len(v)} roll / {yd(sum(v))} yd ≠ {n} roll / {yd(t)} yd")
        if salah:
            raise Penghalang("Berkas tidak cocok dengan rencana yang disetujui pemilik:\n    - " + "\n    - ".join(salah))
    finally:
        wb.close()
    out = []
    for x in RENCANA:
        out.append({**x, "warna": [{"warna": w, "roll": n, "yard": t, "panjang": panjang[(x["induk"], w)]}
                                   for (w, n, t) in x["warna"]]})
    return {"sha256": sha, "path": str(p), "rencana": out, "total_roll": total_roll, "total_yard": total_yard}


# ─── Bacaan keadaan (hanya baca) ─────────────────────────────────────────────────────────────────────────────────────
def kode_opsi_warna(warna: str) -> str:
    """Kode opsi sumbu warna = aturan bawaan `catalog_rules.normalize_axes` (huruf/angka, huruf besar, ≤16)."""
    return re.sub(r"[^A-Za-z0-9]", "", warna)[:16].upper()


def _kunci_nama(s: Any) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def catatan_bmm(x: Dict[str, Any]) -> str:
    roll = sum(w["roll"] for w in x["warna"])
    yard = sum(w["yard"] for w in x["warna"])
    return (f"Barang baru opname Gudang Woven — {x['induk']} dari {x['pemasok']} ({x['kode']}): "
            f"{len(x['warna'])} warna, {roll} roll, {yd(yard)} yard, lot {LOT}. Didaftarkan skrip atas perintah pemilik "
            f"22 Des 2026; label dicetak pemilik dari ERP. {TANDA} [{x['kode']}]")


def deskripsi_induk(x: Dict[str, Any], a: argparse.Namespace) -> str:
    return (f"Barang baru opname Gudang Woven PT Cipta Sandang (berkas Persiapan_Barang_Baru_CST_Woven_2026-12-22.xlsx), "
            f"pemasok {x['pemasok']}. Didaftarkan skrip atas perintah pemilik 22 Des 2026. Lebar {a.lebar:g} m & gramasi "
            f"{a.gramasi:g} g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master Produk. "
            f"Harga jual & HPP belum diisi. {TANDA}")


async def cari_aktor(email: str) -> Dict[str, Any]:
    from db import db
    proj = {"_id": 0, "password_hash": 0}
    if email:
        u = await db.users.find_one({"email": email.strip().lower(), "status": "active"}, proj)
        if not u:
            raise Penghalang(f"Akun aktif {email} tidak ditemukan.")
    else:
        u = await db.users.find_one({"role": "admin", "status": "active", "training_batch": {"$exists": False}}, proj,
                                    sort=[("created_at", 1)])
        if not u:
            raise Penghalang("Tidak ada akun admin aktif.")
    return u


async def pemasok_ada(x: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Baris pemasok rencana yang SUDAH ADA (nama sama — setelah ejaan baku `nama_usaha` — di buku PT ini) + penghalang."""
    from db import db
    from services.text_normalize import nama_usaha
    nama = {x["pemasok"], nama_usaha(x["pemasok"])}
    rows = [s async for s in db.suppliers.find({"entity_id": PT}, {"_id": 0})]
    sama = [s for s in rows if s.get("name") in nama]
    mirip = [s for s in rows if s not in sama and _kunci_nama(s.get("name")) == _kunci_nama(x["pemasok"])]
    hal: List[str] = []
    if mirip:
        hal.append(f"Pemasok bernama mirip '{x['pemasok']}' sudah ada di buku PT CS: "
                   f"{[(s['id'], s.get('name'), s.get('kode_singkat')) for s in mirip]} — STOP & tanya pemilik "
                   "(jangan membuat kembaran).")
    if len(sama) > 1:
        hal.append(f"Ada {len(sama)} pemasok '{x['pemasok']}' di buku PT CS: {[s['id'] for s in sama]} — STOP & tanya.")
        return None, hal
    s = sama[0] if sama else None
    if s and (s.get("kode_singkat") or "") != x["kode"]:
        hal.append(f"Pemasok '{s.get('name')}' ({s['id']}) sudah ada dengan kode singkat '{s.get('kode_singkat') or ''}' "
                   f"(rencana {x['kode']}) — STOP & tanya.")
    if s and str(s.get("status") or "active") != "active":
        hal.append(f"Pemasok '{s.get('name')}' ({s['id']}) berstatus {s.get('status')} — STOP & tanya.")
    return s, hal


async def periksa_kode_pemasok(x: Dict[str, Any], sup: Optional[Dict[str, Any]]) -> List[str]:
    """Kode singkat rencana tidak dipakai/diklaim identitas pemasok lain (P-10)."""
    from db import db
    from services import kode_produk_service as kps
    identitas = kps.identitas_pemasok(sup) if sup else ""
    hal = []
    lain = await kps.pemakai_kode_lain(x["kode"], identitas)
    if lain:
        hal.append(f"Kode singkat {x['kode']} sudah dipakai pemasok lain: {lain.get('name')} ({lain.get('id')}, buku "
                   f"{lain.get('entity_id')}) — STOP & tanya.")
    klaim = await db[kps.KOLEKSI_KLAIM].find_one({"_id": x["kode"]}, {"_id": 0})
    if klaim and klaim.get("identitas") != identitas:
        pemegang = await db.suppliers.find_one(kps._q_identitas(klaim.get("identitas") or ""), {"_id": 0, "id": 1})
        sebab = ("pemegangnya tidak ada (klaim yatim — restart kn-backend sesudah 10 menit membersihkannya)"
                 if not pemegang else "milik pemasok lain")
        hal.append(f"Kode singkat {x['kode']} sudah diklaim identitas {klaim.get('identitas')} — {sebab}.")
    return hal


async def induk_ada(x: Dict[str, Any], sup: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], List[str],
                                                                               List[str]]:
    """Induk rencana yang SUDAH ADA (nama + PT pendaftar + pemasok) + penghalang + catatan."""
    from db import db
    rx = {"$regex": f"^{re.escape(x['induk'])}$", "$options": "i"}
    rows = [t async for t in db.product_templates.find({"name": rx}, {"_id": 0})]
    hal, cat = [], []
    milik = [t for t in rows if t.get("pt_pendaftar") == PT and sup and t.get("supplier_id") == sup["id"]]
    lain_cs = [t for t in rows if t not in milik and t.get("pt_pendaftar") == PT]
    lain = [t for t in rows if t not in milik and t not in lain_cs]
    if lain_cs:
        hal.append(f"Induk '{x['induk']}' sudah ada di PT CS dengan pemasok lain: "
                   f"{[(t['id'], t.get('sku_prefix'), t.get('supplier')) for t in lain_cs]} — STOP & tanya.")
    if lain:
        cat.append(f"Induk bernama '{x['induk']}' juga ada di PT lain/format lama: "
                   f"{[(t['id'], t.get('sku_prefix'), t.get('pt_pendaftar')) for t in lain]} — tidak disentuh.")
    if len(milik) > 1:
        hal.append(f"Ada {len(milik)} induk '{x['induk']}' PT CS pemasok {x['kode']}: {[t['id'] for t in milik]} — "
                   "STOP & tanya.")
        return None, hal, cat
    t = milik[0] if milik else None
    if t:
        pola = rf"^{KODE_PT}-{KODE_KATEGORI}\d{{8}}-L-{x['kode']}$"
        salah = []
        if not re.match(pola, str(t.get("sku_prefix") or "")):
            salah.append(f"kode {t.get('sku_prefix')}")
        if str(t.get("category") or "").casefold() != KATEGORI.casefold() or t.get("origin") != ASAL:
            salah.append(f"kategori/asal {t.get('category')}/{t.get('origin')}")
        if t.get("status") != "active":
            salah.append(f"status {t.get('status')}")
        opsi = {o.get("label") for a in t.get("axes") or [] if a.get("key") == "color" for o in a.get("options") or []}
        kurang = [w["warna"] for w in x["warna"] if w["warna"] not in opsi]
        if kurang:
            salah.append(f"warna {kurang} tidak ada di sumbu induk")
        if salah:
            hal.append(f"Induk '{x['induk']}' ({t['id']}) sudah ada tetapi tidak sesuai rencana: {'; '.join(salah)} — "
                       "STOP & tanya.")
    return t, hal, cat


async def varian_ada(x: Dict[str, Any], tpl: Optional[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], List[str],
                                                                                 List[str]]:
    """Varian induk per warna rencana (grade A) + penghalang (kode/nomor warna tidak sesuai urutan) + catatan."""
    from db import db
    if not tpl:
        return {}, [], []
    rows = [p async for p in db.products.find({"template_id": tpl["id"]}, {"_id": 0})]
    per: Dict[str, Dict[str, Any]] = {}
    hal, cat = [], []
    for i, w in enumerate(x["warna"], start=1):
        hit = [p for p in rows if p.get("color") == w["warna"] and str(p.get("grade") or "A").upper() == GRADE]
        if len(hit) > 1:
            hal.append(f"Varian {x['induk']} {w['warna']} grade A ganda: {[p['sku'] for p in hit]} — STOP & tanya.")
        elif hit:
            p = hit[0]
            harus = f"{tpl['sku_prefix']}-{i:03d}"
            if p.get("sku") != harus or p.get("status") != "active":
                hal.append(f"Varian {x['induk']} {w['warna']} sudah ada sebagai {p.get('sku')} ({p.get('status')}) — "
                           f"rencana {harus} (nomor warna urut berkas) — STOP & tanya.")
            per[w["warna"]] = p
    lain = [p.get("sku") for p in rows if p not in per.values()]
    if lain:
        cat.append(f"Induk {tpl['sku_prefix']} punya varian lain di luar rencana: {lain} — tidak disentuh.")
    return per, hal, cat


async def bmm_ada(x: Dict[str, Any], sup: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Dokumen BMM bertanda pemasok ini (bukan batal) + penghalang."""
    from db import db
    from services import manual_receipt_service as mr
    q = {"entity_id": PT, "$and": [{"note": {"$regex": re.escape(TANDA)}},
                                   {"note": {"$regex": re.escape(f"[{x['kode']}]")}}]}
    rows = await db[mr.COLL].find(q, {"_id": 0}).sort("created_at", 1).to_list(20)
    hal = []
    batal = [d for d in rows if d.get("status") == "cancelled"]
    hidup = [d for d in rows if d.get("status") != "cancelled"]
    if batal:
        hal.append(f"BMM bertanda {x['kode']} pernah DIBATALKAN: {[d.get('number') for d in batal]} — STOP & tanya "
                   "(pembatalan = keputusan orang; skrip tidak membuat ulang).")
    if len(hidup) > 1:
        hal.append(f"Ada {len(hidup)} BMM bertanda {x['kode']}: {[d.get('number') for d in hidup]} — STOP & tanya.")
        return None, hal
    d = hidup[0] if hidup else None
    if d and sup and d.get("supplier_id") != sup["id"]:
        hal.append(f"BMM {d.get('number')} menunjuk pemasok {d.get('supplier_id')} (harus {sup['id']}) — STOP & tanya.")
    if d and d.get("warehouse_id") != GUDANG:
        hal.append(f"BMM {d.get('number')} di gudang {d.get('warehouse_id')} (harus {GUDANG}) — STOP & tanya.")
    return d, hal


def baris_bmm(x: Dict[str, Any], varian: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{"product_id": varian[w["warna"]]["id"], "lot": LOT, "grade": GRADE, "unit": SATUAN, "unit_cost": None,
             "bin_id": None, "lengths": list(w["panjang"])} for w in x["warna"]]


def bmm_cocok(doc: Dict[str, Any], x: Dict[str, Any], varian: Dict[str, Dict[str, Any]]) -> List[str]:
    """Isi draf/dokumen BMM sama dengan rencana (produk, lot, grade, satuan, panjang urut, tanpa HPP, tanpa rak)."""
    want = baris_bmm(x, varian)
    got = doc.get("lines") or []
    if len(got) != len(want):
        return [f"{len(got)} baris (harus {len(want)})"]
    salah = []
    for i, (g, w) in enumerate(zip(got, want), start=1):
        if g.get("product_id") != w["product_id"] or g.get("lot") != LOT or str(g.get("grade")).upper() != GRADE \
                or str(g.get("unit")).casefold() != SATUAN or g.get("unit_cost") not in (None, 0) or g.get("bin_id"):
            salah.append(f"baris {i} produk/lot/grade/satuan/HPP/rak")
        gl = [float(v) for v in g.get("lengths") or []]
        if len(gl) != len(w["lengths"]) or any(abs(a - b) > EPS for a, b in zip(gl, w["lengths"])):
            salah.append(f"baris {i} panjang roll")
    return salah


async def hitung_cetak() -> Dict[str, int]:
    from db import db
    return {"rfid_print_jobs": await db.rfid_print_jobs.count_documents({}),
            "roll_label_prints": await db.roll_label_prints.count_documents({})}


async def periksa(data: Dict[str, Any], a: argparse.Namespace) -> Dict[str, Any]:
    """Semua pemeriksaan awal TANPA menulis apa pun → keadaan + penghalang + catatan."""
    from fastapi import HTTPException
    from db import db
    from entity_scope import allowed_entities_for
    from services import adaptasi_service, kode_produk_service as kps, line_scope, location_scope
    from services import registration_freeze, warehouse_scope_service as whscope
    from services.book_date import periksa_periode_dokumen_409, tanggal_buku

    hal: List[str] = []
    cat: List[str] = []
    k: Dict[str, Any] = {"hal": hal, "cat": cat}

    async def jaga(teks: str, coro) -> None:
        try:
            await coro
        except HTTPException as exc:
            det = exc.detail
            hal.append(f"{teks}: {det.get('message') if isinstance(det, dict) else det}")
        except Exception as exc:  # noqa: BLE001 — penolakan layanan lain (ValueError, ClosedPeriodError, …)
            hal.append(f"{teks}: {exc}")

    ent = await db.business_entities.find_one({"id": PT}, {"_id": 0, "id": 1, "legal_name": 1, "short_name": 1,
                                                           "kode_produk": 1, "status": 1})
    if not ent:
        raise Penghalang(f"PT {PT} tidak ditemukan.")
    k["pt"] = ent
    if (ent.get("kode_produk") or "") != KODE_PT:
        hal.append(f"Kode produk PT {ent.get('legal_name')} = '{ent.get('kode_produk') or ''}' (harus {KODE_PT}).")
    kat = await db.product_categories.find_one({"name": {"$regex": f"^{KATEGORI}$", "$options": "i"}},
                                               {"_id": 0, "name": 1, "kode2": 1})
    if not kat or (kat.get("kode2") or "") != KODE_KATEGORI:
        hal.append(f"Kategori {KATEGORI}: kode2 '{(kat or {}).get('kode2') or ''}' (harus {KODE_KATEGORI}).")
    if not await adaptasi_service.mode_aktif(PT):
        hal.append(f"Mode adaptasi inventory PT {ent.get('short_name')} MATI — BMM tidak bisa dicatat.")
    wh = await db.warehouses.find_one({"id": GUDANG}, {"_id": 0})
    k["gudang"] = wh
    if not wh:
        hal.append(f"Gudang {GUDANG} tidak ditemukan.")
    else:
        if wh.get("name") != NAMA_GUDANG:
            cat.append(f"Nama gudang {GUDANG} = '{wh.get('name')}' (berkas: '{NAMA_GUDANG}').")
        if wh.get("active") is False:
            hal.append(f"Gudang {wh.get('name')} NONAKTIF.")
        if not whscope.is_usable(wh, PT):
            hal.append(f"Gudang {wh.get('name')} tidak boleh dipakai PT {ent.get('short_name')}.")
        await jaga("Gudang dibekukan pendaftaran awal", registration_freeze.assert_movable(
            action="mencatat Barang Masuk Manual", to_warehouse_id=GUDANG, to_bin_id=""))
    k["tanggal"] = tanggal_buku()
    await jaga("Periode buku", periksa_periode_dokumen_409(PT, k["tanggal"], jenis="Barang Masuk Manual"))

    aktor0 = await cari_aktor(a.akun)
    k["aktor"] = {**aktor0, "name": AKTOR}
    k["akun"] = aktor0
    if PT not in await allowed_entities_for(aktor0):
        hal.append(f"Akun {aktor0.get('email')} tidak ditugaskan ke PT {ent.get('short_name')}.")
    await jaga(f"Lokasi kerja akun {aktor0.get('email')}",
               location_scope.assert_warehouse(aktor0, GUDANG, "mencatat Barang Masuk Manual di gudang ini"))
    await jaga("Lini produk", line_scope.normalize_product({"line_code": LINI, "fabric_type": "woven"}, entity_id=PT))

    # Nomor urut artikel berikutnya (tanpa menulis) — kode perkiraan.
    yy = k["tanggal"][2:4]
    bagian = {"pt": KODE_PT, "kat": KODE_KATEGORI, "yy": yy, "asal": "L"}
    k["urut_terakhir"] = await kps.urut_terakhir(PT, bagian)
    lain26 = await db.product_templates.count_documents({"sku_prefix": {"$regex": f"^{KODE_PT}-{KODE_KATEGORI}{yy}"}})
    k["induk_cswv"] = lain26

    k["item"] = []
    for x in data["rencana"]:
        it: Dict[str, Any] = {"x": x}
        sup, h = await pemasok_ada(x)
        hal.extend(h)
        hal.extend(await periksa_kode_pemasok(x, sup))
        if not sup:
            from services import group_partner_service as grp
            await jaga(f"Pemasok {x['pemasok']}", grp.assert_new_supplier_allowed(x["pemasok"], "", host_entity_id=PT))
        tpl, h, c = await induk_ada(x, sup)
        hal.extend(h)
        cat.extend(c)
        var, h, c = await varian_ada(x, tpl)
        hal.extend(h)
        cat.extend(c)
        doc, h = await bmm_ada(x, sup)
        hal.extend(h)
        if doc and doc.get("status") in ("draft", "posting") and len(var) == len(x["warna"]):
            salah = bmm_cocok(doc, x, var)
            if salah:
                hal.append(f"BMM {doc.get('number')} ({doc.get('status')}) isinya berbeda dari rencana: "
                           f"{'; '.join(salah)} — diubah orang? STOP & tanya.")
        if doc and doc.get("status") == "posting":
            from services import manual_receipt_service as mr
            if not mr.bisa_diambil_alih(doc):
                hal.append(f"BMM {doc.get('number')} sedang diposting (detak < {mr.KLAIM_BASI_MENIT} menit) — tunggu "
                           "lalu jalankan ulang.")
        if doc and doc.get("status") not in ("draft", "posting", "posted"):
            hal.append(f"BMM {doc.get('number')} berstatus {doc.get('status')} — STOP & tanya.")
        it.update(sup=sup, tpl=tpl, var=var, doc=doc)
        k["item"].append(it)
    k["cetak"] = await hitung_cetak()
    return k


def cetak_rencana(k: Dict[str, Any], data: Dict[str, Any]) -> int:
    """Cetak apa yang AKAN dibuat (atau sudah ada). → jumlah langkah tulis yang tersisa."""
    sisa = 0
    urut = k["urut_terakhir"]
    for it in k["item"]:
        x, sup, tpl, var, doc = it["x"], it["sup"], it["tpl"], it["var"], it["doc"]
        log(f"  ▸ {x['induk']} · pemasok {x['pemasok']} ({x['kode']})")
        if sup:
            log(f"    pemasok   : SUDAH ADA {sup['id']} {sup.get('code')} '{sup.get('name')}' kode singkat "
                f"{sup.get('kode_singkat')}")
        else:
            from services.text_normalize import nama_usaha
            sisa += 1
            log(f"    pemasok   : AKAN DIBUAT '{x['pemasok']}' (tersimpan '{nama_usaha(x['pemasok'])}' — ejaan baku "
                f"otomatis layar Pemasok) kode singkat {x['kode']} di buku PT CS (nomor SUP- dibuat sistem)")
        if tpl:
            log(f"    induk     : SUDAH ADA {tpl['id']} {tpl.get('sku_prefix')}")
            prefix = tpl["sku_prefix"]
        else:
            sisa += 1
            urut += 1
            prefix = f"{KODE_PT}-{KODE_KATEGORI}{k['tanggal'][2:4]}{urut:06d}-L-{x['kode']}"
            log(f"    induk     : AKAN DIBUAT '{x['induk']}' · {KATEGORI} · Lokal · kain jadi woven · {SATUAN} · "
                f"kode perkiraan {prefix} (nomor final dibuat sistem)")
        for i, w in enumerate(x["warna"], start=1):
            p = var.get(w["warna"])
            status = f"SUDAH ADA {p['sku']}" if p else f"AKAN DIBUAT {prefix}-{i:03d}"
            log(f"    varian    : {w['warna']:<9} grade {GRADE} → {status} · {w['roll']} roll · {yd(w['yard'])} yd")
        if len(var) < len(x["warna"]):
            sisa += 1
        roll = sum(w["roll"] for w in x["warna"])
        yard = sum(w["yard"] for w in x["warna"])
        if not doc:
            sisa += 2
            log(f"    BMM       : AKAN DIBUAT draf + POSTING · {NAMA_GUDANG} · lot {LOT} · {len(x['warna'])} baris · "
                f"{roll} roll · {yd(yard)} yd · tanpa HPP · tanpa rak")
        elif doc.get("status") == "posted":
            log(f"    BMM       : SUDAH DIPOSTING {doc.get('number')} ({doc.get('total_rolls')} roll)")
        else:
            sisa += 1
            log(f"    BMM       : {doc.get('number')} berstatus {doc.get('status')} → AKAN DIPOSTING "
                f"{'(lanjutan posting terputus) ' if doc.get('status') == 'posting' else ''}· {roll} roll")
    return sisa


# ─── Tulis (lapisan layanan yang sama dengan router) ─────────────────────────────────────────────────────────────────
async def buat_pemasok(x: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Cermin `routers/suppliers.create_supplier` (KODE §5.1 / P-10): format & ganda kode → pagar pemasok grup → klaim
    ATOMIK kode singkat → nomor `SUP-` → tulis (gagal → klaim dilepas) → audit `supplier_created`."""
    from fastapi import HTTPException
    from db import db
    from core_utils import new_id, now_iso, safe_doc
    from dependencies import audit
    from routers.suppliers import _clean_bank, _next_supplier_code
    from schemas import SupplierCreate
    from services import group_partner_service as _grp, kode_produk_service as _kode
    from services.label_decoder_service import normalize_pattern as _normalize_label_pattern
    from services.return_policy_service import ORIGIN_TYPES, normalize_supplier_policy
    from services.text_normalize import nama_orang, nama_usaha
    from services.wilayah_service import normalize_location

    payload = SupplierCreate(name=x["pemasok"], kode_singkat=x["kode"], entity_id=PT, origin_type="local",
                             goods_type="Kain woven",
                             notes=f"Pemasok barang baru opname Gudang Woven (perintah pemilik 22 Des 2026). {TANDA}",
                             created_by=AKTOR)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama supplier wajib diisi")
    kode_singkat = _kode.normalisasi_kode("pemasok", payload.kode_singkat)
    await _kode.tolak_kode_ganda("pemasok", kode_singkat)
    await _grp.assert_new_supplier_allowed(payload.name, payload.npwp, host_entity_id=payload.entity_id)
    sid = new_id("sup")
    prep = await _kode.siapkan_kode_pemasok({"id": sid}, kode_singkat) if kode_singkat else None
    try:
        code = await _next_supplier_code()
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    origin_type = (payload.origin_type or "local").strip().lower()
    if origin_type not in ORIGIN_TYPES:
        origin_type = "local"
    return_policy = normalize_supplier_policy(payload.return_policy.dict() if payload.return_policy else None)
    doc = {
        "id": sid, "code": code, "kode_singkat": kode_singkat, "name": nama_usaha(payload.name),
        "npwp": payload.npwp.strip(), "pic_name": nama_orang(payload.pic_name), "phone": payload.phone.strip(),
        "email": payload.email.strip(), "address": payload.address.strip(), "city": payload.city.strip(),
        "goods_type": payload.goods_type.strip(), "payment_term_code": payload.payment_term_code,
        "lead_time_days": int(payload.lead_time_days or 0), "entity_id": payload.entity_id, "notes": payload.notes,
        "status": "active", "origin_type": origin_type, "country": (payload.country or "").strip(),
        **normalize_location(payload.model_dump()), "return_policy": return_policy, "bank": _clean_bank(payload.bank),
        "label_pattern": _normalize_label_pattern(payload.label_pattern), "created_by": payload.created_by,
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    try:
        await db.suppliers.insert_one(doc)
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    await audit(aktor["name"], "supplier_created", "supplier", doc["id"],
                {"code": code, "name": doc["name"], "npwp": doc["npwp"], "origin_type": origin_type},
                scope_entity_id=PT)
    return safe_doc(doc)


def sumbu_induk(x: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Warna (nama PERSIS berkas; kode opsi bawaan) × Grade A (bentuk pilihan grade bawaan layar: kode XA)."""
    from services.variant_axes import grade_sku_code
    return [{"key": "color", "label": "Warna",
             "options": [{"code": kode_opsi_warna(w["warna"]), "label": w["warna"], "value": "", "hex": ""}
                         for w in x["warna"]]},
            {"key": "grade", "label": "Grade",
             "options": [{"code": grade_sku_code(GRADE), "label": GRADE, "value": GRADE, "hex": ""}]}]


async def buat_induk(x: Dict[str, Any], sup: Dict[str, Any], aktor: Dict[str, Any],
                     a: argparse.Namespace) -> Dict[str, Any]:
    """Cermin `routers/product_templates.create_template`: PT pendaftar dalam penugasan → lini → eksklusivitas →
    `create_template` (nomor artikel dikonsumsi paling akhir) → audit `product_template_created`."""
    from fastapi import HTTPException
    from db import db
    from dependencies import audit
    from entity_scope import allowed_entities_for
    from schemas import ProductTemplateCreate
    from services import line_scope, product_exclusivity, product_template_service as svc

    data = ProductTemplateCreate(
        name=x["induk"], category=KATEGORI, fabric_type="woven", motif="Polos", stage="finished",
        description=deskripsi_induk(x, a), base_unit=SATUAN, base_price=0, harga_pokok=0, gramasi=a.gramasi,
        lebar=a.lebar, pt_pendaftar=PT, asal=ASAL, supplier_id=sup["id"], axes=sumbu_induk(x), line_code=LINI,
        exclusivity="umum").model_dump()
    if PT not in await allowed_entities_for(aktor):
        raise HTTPException(status_code=403, detail="PT pendaftar di luar penugasan akun.")
    await line_scope.normalize_product(data, entity_id=PT)
    line_scope.assert_can_order(aktor, data)
    await product_exclusivity.normalize(db, data)
    try:
        tpl = await svc.create_template(data, aktor["name"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(aktor["name"], "product_template_created", "product_template", tpl["id"],
                {"name": tpl["name"], "axes": len(tpl.get("axes", [])), "sku_prefix": tpl.get("sku_prefix", ""),
                 "pt_pendaftar": tpl.get("pt_pendaftar", ""), "supplier_id": tpl.get("supplier_id", "")},
                scope_entity_id=PT)
    return tpl


async def buat_varian(tpl: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Cermin `routers/product_templates.generate_variants` (tanpa isian override) → audit `variants_generated`."""
    from fastapi import HTTPException
    from dependencies import audit
    from schemas import VariantGenerateIn
    from services import product_template_service as svc
    try:
        res = await svc.generate_variants(tpl["id"], VariantGenerateIn().model_dump(), actor=aktor, entity_id=PT)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(aktor["name"], "variants_generated", "product_template", tpl["id"],
                {"created": res["created"], "skipped": res["skipped"]}, scope_entity_id=PT)
    return res


async def buat_bmm(x: Dict[str, Any], sup: Dict[str, Any], varian: Dict[str, Dict[str, Any]],
                   aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Cermin `routers/manual_receipt.create_manual_receipt`: pagar mode adaptasi + lokasi kerja → `create` → audit
    `manual_receipt_created`. Tanpa HPP baris (kosong = HPP master; Finance melengkapinya di Lengkapi HPP)."""
    from routers.manual_receipt import BmmIn, _jejak, _pagar_tulis
    from services import manual_receipt_service as svc
    payload = BmmIn(warehouse_id=GUDANG, date="", supplier_name=sup["name"], supplier_id=sup["id"],
                    supplier_dn_number="", note=catatan_bmm(x), lines=baris_bmm(x, varian)).model_dump()
    await _pagar_tulis(aktor, PT, payload["warehouse_id"])
    doc = await svc.create(payload, aktor, PT)
    await _jejak(aktor, "created", doc)
    return doc


async def posting_bmm(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Cermin `routers/manual_receipt.post_manual_receipt`: lokasi kerja → `post` (roll per panjang + mutasi, tanpa
    jurnal; terputus → diambil alih) → audit `manual_receipt_posted`."""
    from routers.manual_receipt import _jejak
    from services import location_scope, manual_receipt_service as svc
    await location_scope.assert_warehouse(aktor, doc.get("warehouse_id") or "",
                                          "mencatat Barang Masuk Manual di gudang ini")
    out = await svc.post(doc["id"], aktor)
    await _jejak(aktor, "posted", out, {"roll_ids": out.get("roll_ids") or []})
    return out


async def terapkan(k: Dict[str, Any], a: argparse.Namespace) -> List[str]:
    """Langkah tulis berurutan per artikel; tiap langkah membaca ulang keadaan (jalan ulang melanjutkan). → log langkah."""
    from db import db
    aktor = k["aktor"]
    dibuat: List[str] = []
    for it in k["item"]:
        x = it["x"]
        sup, h = await pemasok_ada(x)
        if h:
            raise Penghalang("; ".join(h))
        if not sup:
            sup = await buat_pemasok(x, aktor)
            dibuat.append(f"pemasok {sup['code']} {sup['name']} ({sup['kode_singkat']})")
            log(f"  + pemasok {sup['id']} {sup['code']} '{sup['name']}' kode singkat {sup['kode_singkat']}")
        tpl, h, _ = await induk_ada(x, sup)
        if h:
            raise Penghalang("; ".join(h))
        if not tpl:
            tpl = await buat_induk(x, sup, aktor, a)
            dibuat.append(f"induk {tpl['sku_prefix']} {tpl['name']}")
            log(f"  + induk {tpl['id']} {tpl['sku_prefix']} '{tpl['name']}'")
        var, h, _ = await varian_ada(x, tpl)
        if h:
            raise Penghalang("; ".join(h))
        if len(var) < len(x["warna"]):
            res = await buat_varian(tpl, aktor)
            log(f"  + varian {x['induk']}: dibuat {res['created']}, sudah ada {res['skipped']}")
            var, h, _ = await varian_ada(x, tpl)
            if h or len(var) < len(x["warna"]):
                raise Penghalang(f"Varian {x['induk']} tidak lengkap sesudah generate: {h or sorted(var)}")
            dibuat.extend(f"varian {var[w['warna']]['sku']}" for w in x["warna"])
        doc, h = await bmm_ada(x, sup)
        if h:
            raise Penghalang("; ".join(h))
        if not doc:
            doc = await buat_bmm(x, sup, var, aktor)
            dibuat.append(f"BMM {doc['number']} (draf)")
            log(f"  + BMM {doc['id']} {doc['number']} draf · {doc['total_rolls']} roll · {yd(doc['total_qty'])} yd")
        salah = bmm_cocok(doc, x, var)
        if salah:
            raise Penghalang(f"BMM {doc.get('number')} berbeda dari rencana: {'; '.join(salah)}")
        if doc.get("status") != "posted":
            doc = await posting_bmm(doc, aktor)
            dibuat.append(f"BMM {doc['number']} diposting ({len(doc.get('roll_ids') or [])} roll)")
            log(f"  + BMM {doc['number']} DIPOSTING · {len(doc.get('roll_ids') or [])} roll lahir")
            if doc.get("varian_grade") or doc.get("varian_grade_peringatan"):
                log(f"    ! varian grade: {doc.get('varian_grade')} {doc.get('varian_grade_peringatan')}")
        it.update(sup=sup, tpl=tpl, var=var, doc=await db.manual_receipts.find_one({"id": doc["id"]}, {"_id": 0}))
    return dibuat


# ─── Periksa hasil & ringkasan ───────────────────────────────────────────────────────────────────────────────────────
async def periksa_hasil(k: Dict[str, Any], cetak_awal: Dict[str, int]) -> Tuple[List[str], List[str]]:
    """Bandingkan database dengan rencana (pemasok, induk, varian, BMM, roll, mutasi, job cetak). → (ringkasan, salah)."""
    from db import db
    from services import manual_receipt_service as mr
    out, salah = [], []
    total_roll, total_yard = 0, 0.0
    for it in k["item"]:
        x, sup, tpl, var, doc = it["x"], it["sup"], it["tpl"], it["var"], it["doc"]
        if not (sup and tpl and doc and len(var) == len(x["warna"])):
            salah.append(f"{x['induk']}: belum lengkap (pemasok/induk/varian/BMM)")
            continue
        out.append(f"pemasok  {sup['id']} {sup.get('code')} '{sup.get('name')}' kode singkat {sup.get('kode_singkat')} "
                   f"(buku {sup.get('entity_id')})")
        out.append(f"induk    {tpl['id']} {tpl['sku_prefix']} '{tpl['name']}' · {tpl.get('category')} · "
                   f"{tpl.get('origin')} · pemasok {tpl.get('supplier')}")
        if doc.get("status") != "posted":
            salah.append(f"BMM {doc.get('number')} status {doc.get('status')}")
        rolls = {r["id"]: r async for r in db.inventory_rolls.find(
            {"acquired.via": mr.SOURCE, "acquired.ref_id": doc["id"]}, {"_id": 0})}
        ids = list(doc.get("roll_ids") or [])
        if sorted(ids) != sorted(rolls):
            salah.append(f"BMM {doc.get('number')}: roll_ids {len(ids)} ≠ roll lahir {len(rolls)}")
        per_produk: Dict[str, List[Dict[str, Any]]] = {}
        for rid in ids:
            r = rolls.get(rid)
            if r:
                per_produk.setdefault(r["product_id"], []).append(r)
        for i, w in enumerate(x["warna"], start=1):
            p = var[w["warna"]]
            rs = per_produk.get(p["id"], [])
            panjang = [float(r.get("length_initial") or 0) for r in rs]
            ok = (len(rs) == w["roll"] and all(abs(a1 - b1) < EPS for a1, b1 in zip(panjang, w["panjang"]))
                  and all(r.get("owner_entity_id") == PT and r.get("warehouse_id") == GUDANG
                          and r.get("dye_lot") == LOT and str(r.get("unit")) == SATUAN
                          and r.get("status") == "available" and not r.get("rfid_tag_id") for r in rs))
            if p.get("sku") != f"{tpl['sku_prefix']}-{i:03d}":
                salah.append(f"varian {p.get('sku')} (harus {tpl['sku_prefix']}-{i:03d})")
            if not ok:
                salah.append(f"roll {p.get('sku')}: {len(rs)} roll {panjang[:5]}… (harus {w['roll']} roll "
                             f"{w['panjang'][:5]}…, PT/gudang/lot/satuan/status/tanpa tag)")
            out.append(f"varian   {p['sku']:<26} {w['warna']:<9} grade {p.get('grade')} · {len(rs)} roll · "
                       f"{yd(sum(panjang))} yd · lot {sorted({r.get('lot') for r in rs})} dye_lot "
                       f"{sorted({r.get('dye_lot') for r in rs})}")
            total_roll += len(rs)
            total_yard += sum(panjang)
        mov = await db.inventory_movements.count_documents({"movement_type": mr.SOURCE, "source_doc_id": doc["id"]})
        if mov != len(ids):
            salah.append(f"BMM {doc.get('number')}: {mov} mutasi (harus {len(ids)})")
        tag = await db.rfid_tags.count_documents({"roll_id": {"$in": ids}}) if ids else 0
        job = await db.rfid_print_jobs.count_documents({"items.roll_id": {"$in": ids}}) if ids else 0
        cetak_roll = await db.roll_label_prints.count_documents({"roll_id": {"$in": ids}}) if ids else 0
        if tag or job or cetak_roll:
            salah.append(f"BMM {doc.get('number')}: {tag} tag RFID, {job} job cetak, {cetak_roll} label tercetak "
                         "(harus 0 — pemilik mencetak sendiri dari ERP)")
        out.append(f"BMM      {doc.get('number')} ({doc['id']}) · {doc.get('status')} · {len(ids)} roll · "
                   f"{yd(float(doc.get('total_qty') or 0))} yd · mutasi {mov} · tag RFID {tag} · job cetak {job}")
    cetak = await hitung_cetak()
    out.append(f"TOTAL    {total_roll} roll · {yd(total_yard)} yd · job cetak seluruh ERP {cetak['rfid_print_jobs']} "
               f"(awal {cetak_awal['rfid_print_jobs']}) · label tercetak {cetak['roll_label_prints']} "
               f"(awal {cetak_awal['roll_label_prints']})")
    if total_roll != JUMLAH_ROLL or abs(total_yard - TOTAL_YARD) > EPS:
        salah.append(f"total {total_roll} roll / {yd(total_yard)} yd (harus {JUMLAH_ROLL} / {yd(TOTAL_YARD)})")
    return out, salah


async def utama(a: argparse.Namespace) -> int:
    import os
    import request_context
    log(f"BARANG-BARU-CST · {'TERAPKAN' if a.terapkan else 'CEK (tanpa menulis)'} · {jam()}")
    log(f"  DB {os.environ.get('DB_NAME')} · berkas {a.berkas}")
    try:
        data = baca_berkas(a.berkas)
        log(f"  berkas sha256 {data['sha256']} · {data['total_roll']} roll · {yd(data['total_yard'])} yd · cocok rencana")
        k = await periksa(data, a)
    except Penghalang as exc:
        log(f"PENGHALANG — tidak ada yang ditulis:\n  {exc}")
        return 2
    ent, wh, akun = k["pt"], k["gudang"] or {}, k["akun"]
    log(f"  PT {ent.get('legal_name')} ({ent['id']}, kode {ent.get('kode_produk')}) · gudang {wh.get('code')} "
        f"'{wh.get('name')}' · tanggal dokumen {k['tanggal']} · mode adaptasi aktif")
    log(f"  pelaku: akun {akun.get('email')} ({akun.get('role')}, {akun.get('id')}) dengan nama '{AKTOR}'")
    awalan = f"{KODE_PT}-{KODE_KATEGORI}{k['tanggal'][2:4]}"
    log(f"  nomor artikel {awalan}: terakhir {k['urut_terakhir']} (induk {awalan}… yang ada: {k['induk_cswv']}) · "
        f"lebar {a.lebar:g} m · gramasi {a.gramasi:g} g/m² (PERKIRAAN)")
    log(f"  job cetak sekarang: {k['cetak']['rfid_print_jobs']} · label QR {k['cetak']['roll_label_prints']} "
        "(skrip TIDAK membuat job cetak)")
    log("RENCANA")
    sisa = cetak_rencana(k, data)
    for c in k["cat"]:
        log(f"  catatan: {c}")
    if k["hal"]:
        log("PENGHALANG — tidak ada yang ditulis:")
        for h in k["hal"]:
            log(f"  - {h}")
        return 2
    if not a.terapkan:
        log(f"CEK selesai: {sisa} langkah tulis tersisa{' — semua sudah terdaftar' if not sisa else ''}. "
            "Tidak ada yang ditulis.")
        if not sisa:
            out, salah = await periksa_hasil(k, k["cetak"])
            for s in out:
                log(f"  {s}")
            for s in salah:
                log(f"  SALAH: {s}")
            return 2 if salah else 0
        return 0
    request_context.set_actor(k["aktor"])
    request_context.set_active_entity(PT)
    cetak_awal = k["cetak"]
    log("TERAPKAN")
    try:
        dibuat = await terapkan(k, a)
    except Penghalang as exc:
        log(f"PENGHALANG di tengah — berhenti (yang sudah dibuat tetap; jalankan ulang sesudah diputus): {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001 — galat layanan: laporkan apa adanya, jalankan ulang melanjutkan
        det = getattr(exc, "detail", None)
        log(f"GAGAL di tengah: {type(exc).__name__}: {det if det is not None else exc}")
        log("  Yang sudah dibuat tetap ada; jalankan ulang --terapkan untuk melanjutkan (tidak menggandakan).")
        return 1
    finally:
        from services import doc_posting_claim as dpc
        if dpc.TUGAS_LATAR:   # kompensasi posting terlindung yang masih berjalan — tunggu sampai selesai
            await asyncio.gather(*list(dpc.TUGAS_LATAR), return_exceptions=True)
    if dibuat:
        from dependencies import audit
        await audit(AKTOR, "barang_baru_cst_didaftarkan", "script", "daftar_barang_baru_cst_2026_12_22",
                    {"dibuat": dibuat, "berkas_sha256": data["sha256"], "akun": akun.get("email")},
                    reason="Perintah pemilik 22 Des 2026: daftarkan barang baru CST Woven, jangan dicetak",
                    scope_entity_id=PT)
    log(f"  {len(dibuat)} langkah tulis dikerjakan" + ("" if dibuat else " — semua sudah terdaftar sebelumnya"))
    out, salah = await periksa_hasil(k, cetak_awal)
    log("RINGKASAN")
    for s in out:
        log(f"  {s}")
    if salah:
        log("PERIKSA HASIL — TIDAK SESUAI:")
        for s in salah:
            log(f"  - {s}")
        return 1
    log(f"SELESAI {jam()} — label TIDAK dicetak (pemilik mencetak dari ERP: Barang Masuk Manual › Cetak label).")
    return 0


def args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Daftarkan barang baru CST Woven 22 Des 2026 (pemasok, induk, varian, BMM).")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cek", action="store_true", help="hanya membaca berkas + database, tampilkan rencana & penghalang")
    mode.add_argument("--terapkan", action="store_true", help="benar-benar membuat (butuh --backup-ok)")
    ap.add_argument("--berkas", default=BERKAS_BAWAAN, help=f"berkas persiapan .xlsx (bawaan {BERKAS_BAWAAN})")
    ap.add_argument("--backup-ok", action="store_true", help="menyatakan deploy/backup.sh sudah dijalankan & berhasil")
    ap.add_argument("--akun", default="", help="email akun pelaku (bawaan: admin aktif pertama)")
    ap.add_argument("--lebar", type=float, default=1.48, help="lebar kain (m) PERKIRAAN — bawaan 1,48 (58\")")
    ap.add_argument("--gramasi", type=float, default=160.0, help="gramasi PERKIRAAN g/m² — bawaan 160")
    a = ap.parse_args(argv)
    if a.terapkan and not a.backup_ok:
        ap.error("--terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu)")
    if not (0.5 <= a.lebar <= 4 and 30 <= a.gramasi <= 800):
        ap.error("lebar 0,5–4 m dan gramasi 30–800 g/m²")
    return a


if __name__ == "__main__":
    sys.exit(asyncio.run(utama(args())))
