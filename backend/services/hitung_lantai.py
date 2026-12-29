"""BM-1 — "Ada berapa roll di lantai?": satu hitungan akhir sebelum hitungan barang datang selesai.

Satu roll bisa tercatat dua kali bila sebagian dicatat dari labelnya dan sebagian dari ukurannya, atau bila yang mencatat lebih dari satu orang. Bertanya di tiap roll
terlalu sering, karena banyak roll memang sama panjang. Jadi sekali di akhir: orangnya menghitung roll di lantai. Beda dengan yang tercatat = belum bisa selesai, dan
pasangan yang paling mungkin roll yang sama ditunjukkan. Satu orang dengan satu cara tidak ditanya. Dipakai Kedatangan (komputer dan HP) dan Terima per PO.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso

VERSI_LAMA = " Bila isian atau tombol jawabannya tidak muncul, aplikasi ini masih versi lama: tutup, lalu buka lagi."
PALING_SEDIKIT = 3      # pasangan yang ditunjukkan, walau selisihnya satu: yang ukurannya paling dekat belum tentu yang tercatat dua kali


def lot_tertulis(roll: Dict[str, Any]) -> str:
    """Lot yang tertulis di label atau diketik orang; bukan cadangan dari surat jalannya."""
    return str(roll.get("lot_tertulis", roll.get("supplier_lot")) or "").strip()


def lot_beda(a: Any, b: Any) -> bool:
    """Lot keduanya tertulis dan tidak sama. Yang salah satunya tidak menulis lot tidak bisa dibedakan."""
    x, y = str(a or "").strip().upper(), str(b or "").strip().upper()
    return bool(x and y and x != y)


def tolak(kode: str, tanya: str, **lain: Any) -> HTTPException:
    """409 yang harus dijawab orangnya. Layar yang mengenalnya memakai `tanya`; aplikasi yang belum diperbarui hanya menampilkan `message`, jadi di sana ditambah
    kalimat untuk membuka ulang aplikasinya."""
    return HTTPException(status_code=409, detail={"code": kode, "tanya": tanya, "message": tanya + VERSI_LAMA, **lain})


def tolak_versi_lama(roll_id: str) -> None:
    """Aplikasi yang sudah mengenal pertanyaan lantai tetapi belum mengenal "Satukan" mengirim pilihannya sebagai nomor roll yang dibatalkan."""
    if roll_id.startswith("satukan:"):
        raise HTTPException(status_code=409, detail="Aplikasi ini masih versi lama dan belum bisa menyatukan roll. Tutup, lalu buka lagi, dan tekan Selesai hitung sekali lagi.")


def dari_label(r: Dict[str, Any]) -> bool:
    return bool(r.get("supplier_roll_no")) and not r.get("tanpa_label")


def bisa_disatukan(label: Dict[str, Any], ukur: Dict[str, Any]) -> bool:
    """Satu dari label, satu dari ukuran, barangnya sama, lotnya tidak bertentangan."""
    return dari_label(label) and not dari_label(ukur) and label["product_id"] == ukur["product_id"] and not lot_beda(lot_tertulis(label), lot_tertulis(ukur))


def _dua_orang(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """Dua-duanya diketik, oleh dua orang. (Dua label berbeda nomor pasti dua roll.)"""
    return not dari_label(a) and not dari_label(b) and a["roll_no"] < b["roll_no"] and bool(a.get("created_by")) and a.get("created_by") != b.get("created_by") \
        and a["product_id"] == b["product_id"] and not lot_beda(lot_tertulis(a), lot_tertulis(b))


def _jarak_waktu(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    try:
        return abs((datetime.fromisoformat(a["created_at"]) - datetime.fromisoformat(b["created_at"])).total_seconds())
    except (KeyError, TypeError, ValueError):
        return float("inf")


def _pasangan(rolls: List[Dict[str, Any]], banyak: int) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """Pasangan yang paling mungkin roll yang sama: (dari label, dari ukuran), atau dua ukuran yang diketik dua orang. Ukurannya paling dekat dulu, lalu yang dicatat
    paling berdekatan. Yang sudah pernah dijawab "Roll lain" dan yang labelnya sudah diukur ditaruh di belakang. Satu roll sekali."""
    lain = {frozenset((r["id"], r["roll_lain"]["dari"])) for r in rolls if r.get("roll_lain")}
    calon = [((dari_label(a) and bool(a.get("measure_confirmed"))) or frozenset((a["id"], b["id"])) in lain,
              round(abs(float(a.get("length_initial") or 0) - float(b.get("length_initial") or 0)), 2), _jarak_waktu(a, b), a["roll_no"], b["roll_no"], a, b)
             for a in rolls for b in rolls if bisa_disatukan(a, b) or _dua_orang(a, b)]
    terpakai, out = set(), []
    for *_, a, b in sorted(calon, key=lambda x: x[:5]):
        if len(out) < banyak and not {a["id"], b["id"]} & terpakai:
            terpakai |= {a["id"], b["id"]}
            out.append((a, b))
    return out


def _pilihan(a: Dict[str, Any], b: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services.pdf_resolvers import fmt_num
    dua_ukur = not dari_label(a)

    def sebut(r: Dict[str, Any]) -> str:
        cara = "dari label" if dari_label(r) else "diukur"
        return f"{cara} {fmt_num(r.get('length_initial') or 0)} {r.get('unit') or ''}".strip() + (f" oleh {r.get('created_by_name') or 'orang lain'}" if dua_ukur else "")

    def batal(r: Dict[str, Any], lain: Dict[str, Any]) -> Dict[str, Any]:
        return {"key": r["id"], "label": f"Batalkan {r['roll_no']}, {sebut(r)}", "description": f"Mungkin sama dengan {lain['roll_no']}, {sebut(lain)}.", "danger": True}
    satukan = [] if dua_ukur else [{
        "key": f"satukan:{a['id']}:{b['id']}", "label": "Satukan, pakai ukuran hasil ukur", "satukan": {"label": a["id"], "ukur": b["id"], "baris": a.get("grn_line_no")},
        "description": f"{a['roll_no']} ({sebut(a)}) dan {b['roll_no']} ({sebut(b)}) menjadi satu roll: {a['roll_no']}."}]
    return [*satukan, batal(b, a), batal(a, b)]


def periksa(rolls: List[Dict[str, Any]], di_lantai: Optional[int], actor: Dict[str, Any], tercatat: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """→ catatan hitungannya untuk disimpan di dokumennya, atau None bila tidak perlu ditanya. 409 `HITUNG_LANTAI` = belum dihitung, `LANTAI_BEDA` = tidak sama."""
    n = len(rolls) if tercatat is None else tercatat
    if di_lantai is None:
        dua_cara, orang = len({dari_label(r) for r in rolls}) > 1, len({r["created_by"] for r in rolls if r.get("created_by")})
        if not dua_cara and orang < 2:
            return None
        sebab = "Sebagian roll dicatat dari labelnya dan sebagian dari ukurannya" if dua_cara else "Rollnya dicatat lebih dari satu orang"
        raise tolak("HITUNG_LANTAI", f"{sebab}, jadi satu roll bisa tercatat dua kali. Hitung roll yang ada di lantai untuk kedatangan ini. Roll yang ditolak tidak ikut dihitung.")
    if di_lantai == n:
        return {"roll": n, "oleh": actor.get("name") or "", "oleh_id": actor.get("id") or "", "at": now_iso()}
    lebih = n - di_lantai
    pasangan = _pasangan(rolls, max(lebih, PALING_SEDIKIT)) if lebih > 0 else []
    kata = (f"Lebih {lebih} roll. " + ("Yang paling mungkin tercatat dua kali ada di bawah; cocokkan dengan rollnya, lalu pilih." if pasangan
                                       else "Tidak ada pasangan yang cocok. Tutup pertanyaan ini, lalu periksa daftar rollnya.")
            if lebih > 0 else f"Ada {-lebih} roll yang belum dicatat. Tutup pertanyaan ini, lalu catat rollnya.")
    raise tolak("LANTAI_BEDA", f"Di lantai {di_lantai} roll, yang tercatat {n}. {kata}", di_lantai=di_lantai, tercatat=n,
                pasangan=[{"label": {"id": a["id"], "roll_no": a["roll_no"]}, "ukur": {"id": b["id"], "roll_no": b["roll_no"]}} for a, b in pasangan],
                options=[*[o for a, b in pasangan for o in _pilihan(a, b)], {"key": "hitung", "label": "Hitung lagi", "description": "Jumlah di lantainya tadi salah."}])
