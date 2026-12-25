#!/usr/bin/env python3
"""INV-PUTUS-01 — keputusan dokumen hanya berhasil sekali.

KENAPA. Setujui, tolak, batal, dan kirim dulu memeriksa status dokumen lalu menulisnya dengan saringan `{"id": …}` saja. Dua orang
yang menekan bersamaan sama-sama lolos pemeriksaan dan sama-sama berhasil: yang terakhir menimpa keputusan yang pertama,
padahal efek sampingnya (jurnal, notifikasi, dokumen turunan) sudah terlanjur dua kali.

APA YANG DIPERIKSA (statik). Di `services/` dan `routers/`, tulisan ke satu dokumen yang berisi KEPUTUSAN harus bersyarat.
Yang dihitung keputusan:
  1. status dokumen diisi nilai `STATUS_PUTUSAN`, juga status baris (`payments.$.status`, `escalation.status`);
  2. daftar persetujuan (`DAFTAR_PUTUSAN`) ditulis utuh: putusan di dalamnya ikut tertimpa walau status dokumennya tidak disentuh
     (dulu "Setujui pesanan" menghapus penolakan yang baru masuk);
  3. daftar atau bagian lain yang statusnya baru diubah di fungsi itu lalu ditulis utuh;
  4. dokumennya diganti utuh (`replace_one`, `pintu_status.ganti`).
Syarat yang sah, salah satu:
  · `pintu_status.tulis/ambil(..., hanya_dari=…)`;
  · saringannya (juga yang disusun fungsi di berkas yang sama) menyebut status/tahap, waktu diputus, `saga_lock`, atau penanda versi
    (`version`, `rev`, `updated_at`);
  · fungsinya memegang dokumen lebih dulu (`atomic_claim.claim…`, kunci pesanan);
  · komentar `# putus-ok: <alasan>` di tulisannya atau tepat di atasnya, untuk yang memang tidak bisa didahului orang lain.
Yang belum begitu dihitung per berkas; jumlahnya hanya boleh TURUN (`baselines/keputusan_sekali.json`).

SIAPA YANG MENEGAKKAN. Membaca kode selalu punya celah (status lewat variabel, `dict(...)`, pembantu, saringan yang disusun di
tempat lain), jadi penegak utamanya `services/pintu_status.py` saat tulisannya terjadi: tanpa status asal dan tanpa alasan tertulis
menjadi galat di uji (`KN_PINTU_KETAT=1`) dan peringatan di log saat produksi. Penjaga ini menangkap yang tidak pernah dijalankan
uji dan yang tidak lewat pintu.

Pakai: python scripts/guardrails/verify_keputusan_sekali.py [--daftar] [--update] [--self-test]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, B, G, Guard, R, X, Y  # noqa: E402
import _ratchet as rt  # noqa: E402

BACKEND = ROOT / "backend"
NAMA = "keputusan_sekali"
TULIS = {"update_one", "find_one_and_update"}
GANTI = {"replace_one", "find_one_and_replace"}
DAFTAR_PUTUSAN = {"pending_approvals", "approval_chain", "approvals", "approvers"}
STATUS_PUTUSAN = {"approved", "rejected", "cancelled", "void", "voided", "waived", "issued", "pending_approval", "review", "submitted",
                  "sent", "closed", "confirmed", "awarded", "decided", "revoked", "disetujui", "ditolak", "dibatalkan", "batal"}
BACA = re.compile(r"^(find\w*|count_documents|distinct|aggregate)$")
FIELD = re.compile(r"^(\w*status|stage|state)$")
SYARAT = re.compile(r"status|stage|state|saga_lock|LOCK|version|\brev\b|updated_at|decided_at|decision\.at|kunci|token|masih_seperti")
ALASAN = re.compile(r"#\s*putus-ok:\s*(\S.{19,})")
PEGANG = re.compile(r"\bclaim\w*\(|_pegang\(|\bkunci_\w+\(|ambil_alih\w*\(|\bterkunci\(|\bkunci\(")


def _isi(n: ast.AST, tugas: Dict[str, List[ast.AST]], dalam: int = 0) -> List[ast.AST]:
    """Nilai sebuah ungkapan beserta isi variabel lokalnya (tiga lapis)."""
    out = [n]
    if dalam < 3:
        for x in ast.walk(n):
            if isinstance(x, ast.Name):
                for v in tugas.get(x.id, []):
                    out += _isi(v, tugas, dalam + 1)
    return out


def _tanpa_bacaan(n: ast.AST) -> Iterator[ast.AST]:
    """Isi ungkapan tanpa saringan bacaan database: `ada = await db.x.find_one({"status": {"$nin": [...]}})` bukan nilai yang ditulis."""
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and BACA.match(n.func.attr):
        return
    yield n
    for x in ast.iter_child_nodes(n):
        yield from _tanpa_bacaan(x)


def _nama_utuh(n: ast.AST) -> Iterator[str]:
    """Nama variabel yang dipakai utuh (`sets`, `**sets`), bukan sekadar dibaca salah satu isinya (`doc["x"]`, `doc.get("x")`)."""
    if isinstance(n, (ast.Subscript, ast.Attribute)) and isinstance(n.value, ast.Name):
        return
    if isinstance(n, ast.Name):
        yield n.id
    for x in ast.iter_child_nodes(n):
        yield from _nama_utuh(x)


def _pasangan(ubah: List[ast.AST], tambahan: Dict[str, List[Tuple[str, ast.AST]]]) -> List[Tuple[str, ast.AST]]:
    """Semua kolom yang ditulis beserta nilainya, termasuk yang ditambahkan belakangan (`sets["x"] = …`). Kolom di dalam `$push`
    dan sejenisnya diberi awalan "+": isinya ditambahkan, tidak menimpa daftar yang ada."""
    out: List[Tuple[str, ast.AST]] = []
    for akar in ubah:
        menambah = {id(v) for d in _tanpa_bacaan(akar) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values)
                    if isinstance(k, ast.Constant) and k.value in ("$push", "$addToSet", "$pull", "$unset")}
        for d in _tanpa_bacaan(akar):
            if isinstance(d, ast.Dict):
                out += [("+" * (id(d) in menambah) + k.value, v) for k, v in zip(d.keys, d.values)
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        for nama in _nama_utuh(akar):
            out += tambahan.get(nama, [])
    return out


def _teks(n: ast.AST, tugas: Dict[str, List[ast.AST]]) -> str:
    return " ".join(ast.unparse(x) for x in _isi(n, tugas))


def _berubah_status(fn: ast.AST, tugas: Dict[str, List[ast.AST]]) -> List[str]:
    """Asal (teks) setiap baris atau bagian dokumen yang statusnya diubah di tempat: `for e in doc.get("K"): e["status"] = …`."""
    elemen = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign):
            elemen |= {t.value.id for t in n.targets if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name)
                       and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str) and FIELD.match(t.slice.value)}
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update" and isinstance(n.func.value, ast.Name):
            if any(isinstance(a, ast.Dict) and any(isinstance(k, ast.Constant) and isinstance(k.value, str) and FIELD.match(k.value)
                                                   for k in a.keys) for a in n.args):
                elemen.add(n.func.value.id)
    asal = []
    for n in ast.walk(fn):
        if isinstance(n, (ast.For, ast.AsyncFor)) and elemen & {x.id for x in ast.walk(n.target) if isinstance(x, ast.Name)}:
            asal.append(_teks(n.iter, tugas))
        elif isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in elemen for t in n.targets) \
                and not isinstance(n.value, ast.Dict):
            asal.append(_teks(n.value, tugas))
    return asal


def _putusan(pasangan: List[Tuple[str, ast.AST]], asal: List[str]) -> bool:
    for k, v in pasangan:
        if FIELD.match(k.lstrip("+").split(".")[-1]) and any(isinstance(c, ast.Constant) and c.value in STATUS_PUTUSAN for c in ast.walk(v)):
            return True
        if k in DAFTAR_PUTUSAN:
            return True
        if re.match(r"^[a-z]\w*$", k) \
                and any(re.search(rf"""(\.get\(|\[)['"]{re.escape(k)}['"]""", a) for a in asal):
            return True
    return False


def _fungsi_saringan(tree: ast.AST) -> Dict[str, str]:
    """Isi `return` fungsi di berkas ini: saringan yang disusun `_syarat(doc)` dinilai dari isinya."""
    return {f.name: " ".join(ast.unparse(r.value) for r in ast.walk(f) if isinstance(r, ast.Return) and r.value)
            for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)}


def _bersyarat(saring: ast.AST, tugas: Dict[str, List[ast.AST]], tambahan: Dict[str, List[Tuple[str, ast.AST]]],
               fungsi: Dict[str, str]) -> bool:
    for x in _isi(saring, tugas):
        teks = ast.unparse(x) + " " + " ".join(k for nama in _nama_utuh(x) for k, _ in tambahan.get(nama, []))
        teks += " " + " ".join(fungsi.get(c.func.id, "") for c in ast.walk(x) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name))
        if SYARAT.search(teks):
            return True
    return False


def _beralasan(baris: List[str], c: ast.Call) -> bool:
    awal = c.lineno - 1
    while awal > 0 and baris[awal - 1].strip().startswith("#"):
        awal -= 1
    return any(ALASAN.search(b) for b in baris[awal:c.end_lineno])


def periksa(src: str, alasan: Optional[List[int]] = None) -> List[Tuple[int, str]]:
    """Tulisan keputusan tanpa syarat. `alasan` (bila diberi) diisi baris yang lolos karena `putus-ok`."""
    tree, baris = ast.parse(src), src.splitlines()
    fungsi = _fungsi_saringan(tree)
    out: Dict[int, str] = {}
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        tulisan = [c for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                   and c.func.attr in TULIS | GANTI | {"tulis", "ambil", "ganti"} and len(c.args) >= 2]
        if not tulisan or PEGANG.search(ast.unparse(fn)):
            continue
        tugas: Dict[str, List[ast.AST]] = {}
        tambahan: Dict[str, List[Tuple[str, ast.AST]]] = {}
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        tugas.setdefault(t.id, []).append(n.value)
                    elif isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) and isinstance(t.slice, ast.Constant):
                        tambahan.setdefault(t.value.id, []).append((str(t.slice.value), n.value))
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "update" \
                    and isinstance(n.func.value, ast.Name):
                tambahan.setdefault(n.func.value.id, []).extend(_pasangan(list(n.args), {}))
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value:
                tugas.setdefault(n.target.id, []).append(n.value)
        asal = _berubah_status(fn, tugas)
        for c in tulisan:
            pemilik, utuh = ast.unparse(c.func.value), False
            koleksi = re.match(r"^(_?db|database)[.\[]", pemilik) or (isinstance(c.func.value, ast.Name) and any(
                re.match(r"^(_?db|database)[.\[]", ast.unparse(v)) for v in tugas.get(pemilik, [])))
            if pemilik.split(".")[-1] == "pintu_status" and c.func.attr in ("tulis", "ambil", "ganti") and len(c.args) >= 3:
                saring, ubah, utuh = c.args[1], c.args[2], c.func.attr == "ganti"
            elif c.func.attr in TULIS | GANTI and koleksi:
                saring, ubah, utuh = c.args[0], c.args[1], c.func.attr in GANTI
            else:
                continue
            if any(k.arg == "hanya_dari" or (k.arg is None and "hanya_dari" in ast.unparse(k.value)) for k in c.keywords):
                continue
            if any(k.arg == "upsert" for k in c.keywords) or not (utuh or _putusan(_pasangan(_isi(ubah, tugas), tambahan), asal)):
                continue
            if _bersyarat(saring, tugas, tambahan, fungsi):
                continue
            if _beralasan(baris, c):
                if alasan is not None:
                    alasan.append(c.lineno)
                continue
            out[c.lineno] = fn.name
    return sorted(out.items())


def kumpulkan(alasan: Optional[Dict[str, List[int]]] = None) -> Dict[str, List[Tuple[int, str]]]:
    hasil = {}
    for akar in ("services", "routers"):
        for p in sorted((BACKEND / akar).rglob("*.py")):
            rel, sah = p.relative_to(BACKEND).as_posix(), []
            t = periksa(p.read_text(encoding="utf-8"), sah)
            if t:
                hasil[rel] = t
            if sah and alasan is not None:
                alasan[rel] = sah
    return hasil


def uji_diri() -> int:
    f = "async def f(x):\n    d = await db.a.find_one({'id': x})\n    if d['status'] != 'draft': raise E\n    %s\n"
    kasus = [
        ("saringan id saja", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 1),
        ("lewat variabel", f % "u = {'status': 'rejected'}\n    await db.a.find_one_and_update({'id': x}, {'$set': u})", 1),
        ("pintu tanpa syarat", f % "await pintu_status.tulis('a', {'id': x}, {'$set': {'status': 'cancelled'}})", 1),
        ("status putusan bersyarat nilai", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'void' if d else 'draft'}})", 1),
        ("field status lain", f % "await db.a.update_one({'id': x}, {'$set': {'approval_status': 'approved'}})", 1),
        ("pintu bersyarat", f % "await pintu_status.tulis('a', {'id': x}, {'$set': {'status': 'approved'}}, hanya_dari='draft')", 0),
        ("saringan menyebut status", f % "await db.a.update_one({'id': x, 'status': 'draft'}, {'$set': {'status': 'approved'}})", 0),
        ("saringan lewat variabel", f % "q = {'id': x, 'status': 'draft'}\n    await db.a.update_one(q, {'$set': {'status': 'void'}})", 0),
        ("dipegang lebih dulu", f % "await _saga.claim('a', x, 'ok')\n    await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 0),
        ("status hanya di saringan bacaan", f % "u = await db.b.find_one({'status': {'$nin': ['cancelled']}})\n    await db.a.update_one({'id': x}, {'$set': {'b_id': u['id']}})", 0),
        ("status baris", f % "await db.a.update_one({'id': x, 'bayar.id': 1}, {'$set': {'bayar.$.status': 'voided'}})", 1),
        ("daftar persetujuan ditulis utuh", f % "await db.a.update_one({'id': x}, {'$set': {'pending_approvals': d['pending_approvals']}})", 1),
        ("daftar persetujuan ditambahkan belakangan", f % "u = {'n': 1}\n    u['pending_approvals'] = p\n    await db.a.update_one({'id': x}, {'$set': u})", 1),
        ("daftar persetujuan lewat pintu", f % "await pintu_status.tulis('a', {'id': x}, {'$set': {'approval_chain': rantai}})", 1),
        ("baris diputus lalu daftarnya ditulis utuh", f % "for e in d.get('klaim') or []:\n        e['status'] = s\n    await db.a.update_one({'id': x}, {'$set': {'klaim': d['klaim']}})", 1),
        ("bagian dokumen diputus lalu ditulis utuh", f % "k = d.get('klaim') or {}\n    k.update({'status': s})\n    await db.a.update_one({'id': x}, {'$set': {'klaim': k}})", 1),
        ("dokumen diganti utuh", f % "await db.a.replace_one({'id': x}, d)", 1),
        ("dokumen diganti utuh lewat pintu", f % "await pintu_status.ganti('a', {'id': x}, d)", 1),
        ("koleksi lewat variabel", f % "k = db.a\n    await k.update_one({'id': x}, {'$set': {'status': 'approved'}})", 1),
        ("alasan terlalu pendek", f % "# putus-ok: aman\n    await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 1),
        ("daftar persetujuan, pemegang kunci", f % "await db.a.update_one({'id': x, 'saga_lock.token': t}, {'$set': {'pending_approvals': p}})", 0),
        ("daftar persetujuan, masih seperti dibaca", f % "await db.a.update_one({'id': x, **masih_seperti(d)}, {'$set': {'pending_approvals': p}})", 0),
        ("menambah satu entri", f % "await db.a.update_one({'id': x}, {'$push': {'pending_approvals': p}})", 0),
        ("saringan disusun fungsi sendiri", "def _cas(d):\n    return {'id': d['id'], 'rev': d['rev']}\n\n" + f % "await db.a.update_one(_cas(d), {'$set': {'status': 'void'}})", 0),
        ("baris bersyarat", f % "await db.a.update_one({'id': x, 'bayar': {'$elemMatch': {'id': 1, 'status': 'done'}}}, {'$set': {'bayar.$.status': 'voided'}})", 0),
        ("daftar lain yang tidak diputus", f % "for e in d.get('klaim') or []:\n        e['status'] = s\n    await db.a.update_one({'id': x}, {'$set': {'catatan': d['catatan']}})", 0),
        ("dokumen diganti utuh bersyarat", f % "await db.a.replace_one({'id': x, 'updated_at': d['updated_at']}, d)", 0),
        ("beralasan di tempat", f % "# putus-ok: hanya arsip, putusannya di pintu lain\n    await db.a.update_one({'id': x}, {'$set': {'status': 'approved'}})", 0),
        ("bukan putusan", f % "await db.a.update_one({'id': x}, {'$set': {'status': 'active', 'name': 'approved'}})", 0),
    ]
    salah = 0
    for nama, src, harap in kasus:
        ada = len(periksa(src))
        ok = ada == harap
        salah += not ok
        print(f"  {G if ok else R}{'OK' if ok else 'SALAH'}{X} {nama}: {ada} (harap {harap})")
    print(f"{G if not salah else R}SELF-TEST {'PASS' if not salah else 'FAIL'}{X} — {len(kasus) - salah}/{len(kasus)}")
    return 1 if salah else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return uji_diri()
    beralasan: Dict[str, List[int]] = {}
    temuan = kumpulkan(beralasan)
    n_alasan = sum(len(v) for v in beralasan.values())
    kini = {k: len(v) for k, v in temuan.items()}
    if "--daftar" in sys.argv:
        for k, v in temuan.items():
            for ln, fn in v:
                print(f"{k}:{ln} {fn}")
        for k, v in beralasan.items():
            print(f"{k}:{', '.join(map(str, v))} beralasan (putus-ok)")
        print(sum(kini.values()))
        return 0
    if "--init" in sys.argv:
        rt.write_baseline(NAMA, kini, "INV-PUTUS-01 — tulisan status keputusan tanpa syarat; jumlahnya hanya boleh turun.")
        return 0
    dasar = rt.load_baseline(NAMA)
    if "--update" in sys.argv:
        rt.write_baseline(NAMA, rt.tightened(kini, dasar), "INV-PUTUS-01 — tulisan status keputusan tanpa syarat; jumlahnya hanya boleh turun.")
        dasar = rt.load_baseline(NAMA)
    naik, baru, turun = rt.compare(kini, dasar)
    g = Guard("INV-PUTUS-01", "keputusan hanya berhasil sekali")
    for rel, n, b in naik + baru:
        baris = ", ".join(f"{fn}:{ln}" for ln, fn in temuan[rel])
        g.add(f"{rel}: {n} keputusan tanpa syarat status (batas {b}) — {baris}. Pakai "
              "`pintu_status.tulis/ambil(..., hanya_dari=…)` atau saringan yang menyebut keadaan yang tadi dibaca.")
    g.bump(sum(1 for akar in ("services", "routers") for _ in (BACKEND / akar).rglob("*.py")) - len(naik) - len(baru))
    if turun:
        print(f"{Y}Berkurang di {len(turun)} berkas; kencangkan dengan --update.{X}")
    print(f"{B}{sum(kini.values())} tulisan lama belum bersyarat di {len(kini)} berkas (batas {sum(dasar.values())}); "
          f"{n_alasan} lolos dengan alasan di tempatnya{X}")
    return g.finish()


if __name__ == "__main__":
    sys.exit(main())
