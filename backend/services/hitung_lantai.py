"""BM-1 — "Ada berapa roll di lantai?": satu hitungan akhir sebelum hitungan barang datang selesai.

Satu roll bisa tercatat dua kali bila sebagian dicatat dari labelnya dan sebagian dari ukurannya. Bertanya di tiap roll terlalu sering, karena banyak roll memang sama
panjang. Jadi sekali di akhir, dan hanya bila kedua cara itu dipakai: orangnya menghitung roll di lantai. Beda dengan yang tercatat = belum bisa selesai, dan
pasangan yang paling mungkin roll yang sama ditunjukkan. Dipakai Kedatangan (komputer dan HP) dan Terima per PO.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso

PALING_SEDIKIT = 3      # pasangan yang ditunjukkan, walau selisihnya satu: yang ukurannya paling dekat belum tentu yang tercatat dua kali


def lot_tertulis(roll: Dict[str, Any]) -> str:
    """Lot yang tertulis di label atau diketik orang; bukan cadangan dari surat jalannya."""
    return str(roll.get("lot_tertulis", roll.get("supplier_lot")) or "").strip()


def lot_beda(a: Any, b: Any) -> bool:
    """Lot keduanya tertulis dan tidak sama. Yang salah satunya tidak menulis lot tidak bisa dibedakan."""
    x, y = str(a or "").strip().upper(), str(b or "").strip().upper()
    return bool(x and y and x != y)


def _dari_label(r: Dict[str, Any]) -> bool:
    return bool(r.get("supplier_roll_no")) and not r.get("tanpa_label")


def _jarak_waktu(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    try:
        return abs((datetime.fromisoformat(a["created_at"]) - datetime.fromisoformat(b["created_at"])).total_seconds())
    except (KeyError, TypeError, ValueError):
        return float("inf")


def _pasangan(rolls: List[Dict[str, Any]], banyak: int) -> List[Dict[str, Any]]:
    """[(roll dari label, roll dari ukuran)] yang paling mungkin roll yang sama: barangnya sama, lotnya tidak bertentangan, ukurannya paling dekat, lalu yang dicatat
    paling berdekatan. Yang sudah pernah dijawab "Roll lain" dan yang labelnya sudah diukur ditaruh di belakang. Satu roll sekali."""
    lain = {frozenset((r["id"], r["roll_lain"]["dari"])) for r in rolls if r.get("roll_lain")}
    calon = [(bool(a.get("measure_confirmed")) or frozenset((a["id"], b["id"])) in lain, round(abs(float(a.get("length_initial") or 0) - float(b.get("length_initial") or 0)), 2),
              _jarak_waktu(a, b), a["roll_no"], b["roll_no"], a, b)
             for a in rolls if _dari_label(a) for b in rolls
             if not _dari_label(b) and a["product_id"] == b["product_id"] and not lot_beda(lot_tertulis(a), lot_tertulis(b))]
    terpakai, out = set(), []
    for *_, a, b in sorted(calon, key=lambda x: x[:5]):
        if len(out) < banyak and not {a["id"], b["id"]} & terpakai:
            terpakai |= {a["id"], b["id"]}
            out.append({"label": a, "ukur": b})
    return out


def periksa(rolls: List[Dict[str, Any]], di_lantai: Optional[int], actor: Dict[str, Any], tercatat: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """→ catatan hitungannya untuk disimpan di dokumennya, atau None bila tidak perlu ditanya. 409 `HITUNG_LANTAI` = belum dihitung, `LANTAI_BEDA` = tidak sama."""
    from services.pdf_resolvers import fmt_num
    n = len(rolls) if tercatat is None else tercatat
    if di_lantai is None:
        if not any(_dari_label(r) for r in rolls) or all(_dari_label(r) for r in rolls):
            return None
        raise HTTPException(status_code=409, detail={
            "code": "HITUNG_LANTAI", "message": "Sebagian roll dicatat dari labelnya dan sebagian dari ukurannya, jadi satu roll bisa tercatat dua kali. "
                                                "Hitung roll yang ada di lantai untuk kedatangan ini. Roll yang ditolak tidak ikut dihitung."})
    if di_lantai == n:
        return {"roll": n, "oleh": actor.get("name") or "", "oleh_id": actor.get("id") or "", "at": now_iso()}

    def sebut(r: Dict[str, Any]) -> Dict[str, Any]:
        return {"id": r["id"], "roll_no": r.get("roll_no") or "", "ukuran": f"{fmt_num(r.get('length_initial') or 0)} {r.get('unit') or ''}".strip(), "lot": lot_tertulis(r)}
    lebih = n - di_lantai
    pasangan = [{k: sebut(r) for k, r in p.items()} for p in _pasangan(rolls, max(lebih, PALING_SEDIKIT))] if lebih > 0 else []
    pilihan = []
    for p in pasangan:
        a, b = p["label"], p["ukur"]
        pilihan += [{"key": b["id"], "label": f"Batalkan {b['roll_no']}, diukur {b['ukuran']}", "description": f"Mungkin sama dengan {a['roll_no']}, dari label {a['ukuran']}.", "danger": True},
                    {"key": a["id"], "label": f"Batalkan {a['roll_no']}, dari label {a['ukuran']}", "description": f"Mungkin sama dengan {b['roll_no']}, diukur {b['ukuran']}.", "danger": True}]
    kata = (f"Lebih {lebih} roll. " + ("Yang paling mungkin tercatat dua kali ada di bawah; cocokkan dengan rollnya, lalu batalkan salah satunya." if pasangan
                                       else "Tidak ada pasangan yang cocok. Tutup pertanyaan ini, lalu periksa daftar rollnya.")
            if lebih > 0 else f"Ada {-lebih} roll yang belum dicatat. Tutup pertanyaan ini, lalu catat rollnya.")
    raise HTTPException(status_code=409, detail={
        "code": "LANTAI_BEDA", "message": f"Di lantai {di_lantai} roll, yang tercatat {n}. {kata}", "di_lantai": di_lantai, "tercatat": n, "pasangan": pasangan,
        "options": [*pilihan, {"key": "hitung", "label": "Hitung lagi", "description": "Jumlah di lantainya tadi salah."}]})
