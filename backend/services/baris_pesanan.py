"""P1-G — barang yang sama di beberapa baris pesanan: angkanya milik BARIS, bukan milik barang.

Pesanan dari Pesanan Khusus boleh memuat satu barang di dua baris (jumlah dan harga masing-masing). Dulu tiap pembaca mengambil
baris pertama yang barangnya cocok, atau menulis ke semuanya: melepas roll menghilangkan sebagian Pending, satu kedatangan menambah
kedua baris, dan kiriman baris kedua ditagih dengan harga baris pertama. Aturannya sekarang satu, di berkas ini:

* Id baris = `rencana_kirim.kunci_baris`: `<barang>`, lalu `<barang>#2`, dan seterusnya. Alokasi dan baris Pending barang yang kembar
  membawanya (`line_id`).
* Tidak ber-id (data lama, roll pilihan sendiri): dibagi menurut urutan baris sampai jumlahnya habis.
* Kiriman: baris yang disebut rencana kirimnya dulu, lalu id baris alokasinya, lalu urutan baris.
* Retur: roll dikreditkan dengan harga baris tempat roll itu dikirim (`roll_ke_baris`), dan barisnya ikut tercatat di notanya
  (`lines[].baris`). Retur tanpa roll, dan nota lama tanpa catatan itu: menurut urutan baris (`urai`).
* Barang yang hanya ada di satu baris tidak lewat pembagian apa pun, dan dokumennya tidak ber-`line_id`.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from services import rencana_kirim as rk

EPS = 0.01
RECEH = 0.005   # sisa pembulatan jumlah


def dasar(it: Dict[str, Any]) -> float:
    """Jumlah baris dalam satuan dasar."""
    return float(it.get("base_quantity") or it.get("quantity") or 0)


def kembar(order: Dict[str, Any], product_id: Any) -> bool:
    return sum(1 for i in order.get("items") or [] if i.get("product_id") == product_id) > 1


def ada_kembar(order: Dict[str, Any]) -> bool:
    barang = [i.get("product_id") for i in order.get("items") or []]
    return len(set(barang)) < len(barang)


def tanda(items: List[Dict[str, Any]], item: Dict[str, Any]) -> Dict[str, str]:
    """`{"line_id": …}` untuk alokasi dan Pending baris itu; {} bila barangnya hanya ada di satu baris."""
    if not kembar({"items": items}, item.get("product_id")):
        return {}
    return {"line_id": next(lid for lid, it in rk.kunci_baris(items) if it is item)}


def cari(items: List[Dict[str, Any]], product_id: Any, line_id: Any = "", index: Optional[int] = None) -> Optional[int]:
    """Urutan baris yang dituju di `items`: menurut id barisnya, lalu menurut `index` bila barangnya cocok, lalu baris pertama barang itu
    (data lama, atau barisnya sudah berubah). None = barangnya tidak ada."""
    isi = [(n, lid, bool(it.get("is_sample"))) for n, (lid, it) in enumerate(rk.kunci_baris(items)) if it.get("product_id") == product_id]
    calon = [n for n, lid, _ in isi if line_id and lid == line_id] + [n for n, _, _ in isi if n == index] + \
        [n for n, _, _ in sorted(isi, key=lambda x: x[2])]
    return calon[0] if calon else None


def baris(order: Dict[str, Any], product_id: Any) -> List[Tuple[str, Dict[str, Any]]]:
    """[(id baris, baris)] barang itu yang stoknya dicadangkan. Baris sample tidak ikut: panjangnya dipotong tugasnya sendiri."""
    semua = [(lid, it) for lid, it in rk.kunci_baris(order.get("items") or []) if it.get("product_id") == product_id]
    return [x for x in semua if not x[1].get("is_sample")] or semua


def _dahulukan(isi: List[Tuple[str, Dict[str, Any]]], line_id: Any) -> List[Tuple[str, Dict[str, Any]]]:
    return sorted(isi, key=lambda x: x[0] != line_id) if line_id else isi


def _ruang(it: Dict[str, Any], isi: float = 0.0) -> float:
    """Yang masih bisa dipegang baris itu; yang ditunggu dari PT lain punya hitungannya sendiri."""
    return max(0.0, round(dasar(it) - float(it.get("intercompany_pending_qty") or 0) - isi, 4))


def _bagi(jumlah: float, ruang: List[float]) -> List[float]:
    """`jumlah` dibagi menurut urutan sampai habis; yang tidak muat di mana pun ikut yang pertama."""
    if len(ruang) == 1:
        return [jumlah]
    out, sisa = [], jumlah
    for r in ruang:
        out.append(round(min(sisa, max(r, 0.0)), 4))
        sisa = round(sisa - out[-1], 4)
    return [round(q + sisa, 4) if n == 0 else q for n, q in enumerate(out)]


# ── stok: Pending dan yang dipegang ─────────────────────────────────────────────────────────────────────────────────
def terisi(order: Dict[str, Any], product_id: Any, jumlah: float, line_id: Any = "") -> None:
    """Stok sebanyak `jumlah` datang untuk barang itu: `reserved_qty` naik dan `backorder_qty` turun di baris yang menunggunya."""
    isi = _dahulukan(baris(order, product_id), line_id)
    for (_lid, it), got in zip(isi, _bagi(jumlah, [float(it.get("backorder_qty", 0) or 0) for _, it in isi])):
        if got > 0:
            it["reserved_qty"] = round(float(it.get("reserved_qty", 0) or 0) + got, 2)
            it["backorder_qty"] = round(max(0.0, float(it.get("backorder_qty", 0) or 0) - got), 2)


def keluar(items: List[Dict[str, Any]], product_id: Any, jumlah: float, line_id: Any = "") -> List[Tuple[str, Dict[str, Any], float]]:
    """Kebalikan `terisi`: yang dipegang berkurang dan menjadi Pending. → [(id baris, baris, jumlahnya)]."""
    isi = [x for x in baris({"items": items}, product_id) if not x[1].get("is_sample")]
    isi = _dahulukan(sorted(isi, key=lambda x: -float(x[1].get("reserved_qty") or 0)), line_id)
    out = []
    for (lid, it), q in zip(isi, _bagi(jumlah, [float(it.get("reserved_qty") or 0) for _, it in isi])):
        if q > 0:
            it["reserved_qty"] = round(max(float(it.get("reserved_qty") or 0) - q, 0.0), 2)
            it["backorder_qty"] = round(float(it.get("backorder_qty") or 0) + q, 2)
            out.append((lid, it, q))
    return out


def ukuran_turun(items: List[Dict[str, Any]], product_id: Any, jumlah: float, line_id: Any = "") -> List[Tuple[Dict[str, Any], float]]:
    """[(baris, pengurangannya)] bila barang itu jadi dipesan `jumlah` lebih sedikit. Isinya belum diubah."""
    isi = _dahulukan(baris({"items": items}, product_id), line_id)
    return [(it, q) for (_lid, it), q in zip(isi, _bagi(jumlah, [dasar(it) for _, it in isi])) if q > 0]


def pending_milik(backorders: Iterable[Dict[str, Any]], product_id: Any, line_id: Any) -> Optional[Dict[str, Any]]:
    """Baris Pending yang masih terbuka milik baris itu; yang tidak ber-id = data lama, yang pertama."""
    buka = [b for b in backorders if b.get("product_id") == product_id and b.get("status") not in ("fulfilled", "closed")]
    return next((b for b in buka if b.get("line_id") == line_id), None) or next((b for b in buka if not b.get("line_id")), None)


def bagi_pegang(order: Dict[str, Any], product_id: Any, rolls: List[Dict[str, Any]]) \
        -> List[Tuple[str, Dict[str, Any], List[Dict[str, Any]], float]]:
    """Roll yang kini dipegang pesanan dibagi ke baris barangnya → [(id baris, baris, rollnya, jumlahnya)]. Roll yang alokasinya
    ber-id tetap di barisnya; sisanya mengisi baris menurut urutan, dan kelebihan satu roll terhitung di baris berikutnya."""
    def panjang(r: Dict[str, Any]) -> float:
        return float(r.get("length_remaining", 0) or 0)

    isi = baris(order, product_id)
    if len(isi) == 1:
        return [(isi[0][0], isi[0][1], list(rolls), round(sum(panjang(r) for r in rolls), 2))]
    asal = {(e.get("reservation_id") or e.get("roll_id")): a["line_id"] for a in order.get("allocations") or [] if a.get("line_id")
            for e in a.get("rolls") or []}
    per = {lid: it for lid, it in isi}
    milik: Dict[str, List[Dict[str, Any]]] = {lid: [] for lid in per}
    jumlah: Dict[str, float] = {lid: 0.0 for lid in per}
    lain = []
    for r in rolls:
        lid = asal.get(r.get("reservation_id") or r.get("id"))
        if lid in per:
            milik[lid].append(r)
            jumlah[lid] = round(jumlah[lid] + panjang(r), 4)
        else:
            lain.append(r)
    for r in lain:
        n = panjang(r)
        tuju = [lid for lid in per if _ruang(per[lid], jumlah[lid]) > RECEH] or [list(per)[-1]]
        milik[tuju[0]].append(r)
        for lid in tuju:
            q = min(n, _ruang(per[lid], jumlah[lid]))
            jumlah[lid], n = round(jumlah[lid] + q, 4), round(n - q, 4)
        jumlah[tuju[-1]] = round(jumlah[tuju[-1]] + max(n, 0.0), 4)
    return [(lid, per[lid], milik[lid], round(jumlah[lid], 2)) for lid in per]


async def susun(ctx: Any, order: Dict[str, Any], product_id: str, rolls: List[Dict[str, Any]], gudang: Dict[str, Any], jelas: str,
                penanda: Optional[Dict[str, Any]] = None) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Sesudah roll pesanan ditukar atau dilepas orang: `reserved_qty`, `backorder_qty`, dan jumlah roll tiap baris barang itu ditulis
    ke `order["items"]`. → (alokasi barang itu, baris Pending-nya), menggantikan yang lama. `penanda` ditambahkan ke tiap Pending."""
    from services import alokasi_pesanan as ap
    from services.roll_service import allocations_from_reserved_rolls
    alokasi: List[Dict[str, Any]] = []
    tunggu: List[Dict[str, Any]] = []
    for _lid, it, milik, dipegang in bagi_pegang(order, product_id, rolls):
        kurang = round(dasar(it) - dipegang - float(it.get("intercompany_pending_qty") or 0), 2)
        it["reserved_qty"], it["backorder_qty"] = dipegang, kurang if kurang > EPS else 0.0
        if it.get("qty_rolls") is not None:
            it["qty_rolls"] = len(milik)
        ikat = tanda(order["items"], it)
        baru = allocations_from_reserved_rolls(product_id, milik, gudang, status="allocated") if milik else []
        alokasi += [{**a, "allocation_explanation": jelas, **ikat} for a in baru]
        if it["backorder_qty"] > EPS:
            segar = await ap.penanda_segar(ctx, order, product_id, it["backorder_qty"])
            tunggu.append(ap.baris_kekurangan(it, order.get("entity_id"), ap.kota_kirim(order), dipegang, it["backorder_qty"],
                                              {**segar, **(penanda or {}), **ikat}))
    return alokasi, tunggu


def tanpa_baris(order: Dict[str, Any], buang: Iterable[str]) -> Dict[str, Any]:
    """PP-27 — baris-baris ber-id `buang` keluar dari pesanan: alokasi, Pending, dan kiriman milik baris yang tersisa memakai id barunya
    (`<barang>#2` menjadi `<barang>` bila tinggal satu). Alokasi dan Pending baris yang keluar ikut hilang. → isian pesanan."""
    buang, urut, baru = set(buang), {}, {}
    for lid, it in rk.kunci_baris(order.get("items") or []):
        if lid not in buang:
            pid = str(it.get("product_id") or "")
            urut[pid] = urut.get(pid, 0) + 1
            baru[lid] = pid if urut[pid] == 1 else f"{pid}#{urut[pid]}"

    def pindah(x: Dict[str, Any]) -> Dict[str, Any]:
        lid, pid = x.get("line_id"), str(x.get("product_id") or "")
        if not lid or lid not in baru:
            return x
        lain = {k: v for k, v in x.items() if k != "line_id"}
        return {**lain, "line_id": baru[lid]} if urut[pid] > 1 else lain
    out: Dict[str, Any] = {f: [pindah(x) for x in order.get(f) or [] if x.get("line_id") not in buang] for f in ("allocations", "backorders")}
    if order.get("rencana_kirim"):
        out["rencana_kirim"] = [{**r, "baris": [{**b, "line_id": baru[b["line_id"]]} for b in r.get("baris") or [] if b.get("line_id") in baru]}
                                for r in order["rencana_kirim"]]
    return out


def dibatalkan(order: Dict[str, Any], lid: str) -> Optional[List[Dict[str, Any]]]:
    """Alokasi milik satu baris barang yang kembar; None bila alokasinya belum menyebut barisnya (pesanan lama), jadi tidak bisa dipisah."""
    pid = lid.split("#")[0]
    milik = [a for a in order.get("allocations") or [] if a.get("product_id") == pid]
    return None if any(not a.get("line_id") for a in milik) else [a for a in milik if a["line_id"] == lid]


# ── uang: baris yang keluar lewat satu surat jalan ──────────────────────────────────────────────────────────────────
def per_kiriman(order: Dict[str, Any], kiriman: Iterable[Dict[str, Any]], satu: Dict[str, Any]) -> List[Tuple[Dict[str, Any], float]]:
    """[(baris, jumlah dasar)] surat jalan `satu`; `kiriman` = semua surat jalan pesanan itu."""
    semua = {s.get("id"): s for s in (*kiriman, satu)}
    return kiriman_ke_baris(order, semua.values())[satu.get("id") or ""]


def kiriman_ke_baris(order: Dict[str, Any], kiriman: Iterable[Dict[str, Any]]) -> Dict[str, List[Tuple[Dict[str, Any], float]]]:
    """{id surat jalan: [(baris, jumlah dasar)]}. Surat jalan yang lebih dulu berangkat menghabiskan barisnya lebih dulu; yang melebihi
    jumlah pesanan tidak punya baris."""
    semua = rk.kunci_baris(order.get("items") or [])
    per, sisa = dict(semua), {lid: dasar(it) for lid, it in semua}
    alokasi = {a.get("id"): a for a in order.get("allocations") or []}
    rencana = {r["id"]: {b["line_id"]: float(b["qty_dasar"]) for b in r["baris"]} for r in rk.baca(order)} if rk.dipecah(order) else {}
    out: Dict[str, List[Tuple[Dict[str, Any], float]]] = {}
    for s in sorted(kiriman, key=lambda x: (str(x.get("created_at") or ""), str(x.get("id") or ""))):
        a = alokasi.get(s.get("allocation_id")) or {}
        milik = [(lid, it) for lid, it in semua if it.get("product_id") == s.get("product_id")]
        contoh = a.get("source") == "sample_cut"
        milik = _dahulukan([x for x in milik if bool(x[1].get("is_sample")) == contoh] or milik, a.get("line_id"))
        perlu, isi = float(s.get("qty") or 0), {}
        jatah = rencana.get(s.get("rencana_id") or "")
        for batas in ([jatah] if jatah else []) + [None]:
            for lid, _it in milik:
                q = min(perlu, sisa[lid], *([] if batas is None else [batas.get(lid, 0.0)]))
                if q <= RECEH:
                    continue
                isi[lid] = round(isi.get(lid, 0.0) + q, 4)
                sisa[lid], perlu = round(sisa[lid] - q, 4), round(perlu - q, 4)
                if batas is not None:
                    batas[lid] = round(batas[lid] - q, 4)
        out[s.get("id") or ""] = [(per[lid], q) for lid, q in isi.items()]
    return out


def nilai_kiriman(order: Dict[str, Any], kiriman: Iterable[Dict[str, Any]], satu: Dict[str, Any], nilai: float) \
        -> List[Tuple[Optional[Dict[str, Any]], float, float]]:
    """[(baris, jumlah, nilai)] surat jalan `satu` yang seluruhnya bernilai `nilai`; jumlah dan nilainya habis terbagi."""
    from services.gl_service import _order_line_total
    from services.incentive_facts import bagi_bobot
    pid, qty = satu.get("product_id"), float(satu.get("qty") or 0)
    keluar = per_kiriman(order, kiriman, satu) if kembar(order, pid) else []
    if not keluar:
        return [(next((i for i in order.get("items") or [] if i.get("product_id") == pid), None), qty, nilai)]
    harga = [_order_line_total(it) * q / dasar(it) for it, q in keluar]
    return [(it, n, v) for (it, _q), n, v in zip(keluar, bagi_bobot(qty, [q for _, q in keluar]), bagi_bobot(nilai, harga))]


def sebagian(it: Dict[str, Any], q: float) -> Dict[str, Any]:
    """Baris itu sebanyak `q` satuan dasar."""
    utuh = dasar(it)
    if q == utuh or utuh <= 0:
        return it
    out = {**it, "quantity": float(it.get("quantity") or 0) * q / utuh, "base_quantity": q}
    if it.get("line_total") is not None:
        out["line_total"] = float(it["line_total"]) * q / utuh
    return out


# ── uang: baris asal barang yang diretur ────────────────────────────────────────────────────────────────────────────
def urai(isi: List[Tuple[str, float]], jumlah: float, milik: Iterable[Tuple[str, float]] = ()) -> List[float]:
    """`jumlah` diambil dari baris-baris `isi` [(id baris, sisanya)]: baris yang disebut `milik` [(id baris, jumlahnya)] dulu, lalu
    menurut urutan. → yang diambil dari tiap baris. Yang tidak muat di baris mana pun tidak ikut dibagi."""
    ambil = [0.0] * len(isi)
    for tuju, batas in (*milik, (None, jumlah)):
        for n, (lid, sisa) in enumerate(isi):
            if tuju is None or tuju == lid:
                q = max(min(batas, jumlah, sisa - ambil[n]), 0.0)
                ambil[n], batas, jumlah = ambil[n] + q, batas - q, jumlah - q
    return ambil


def roll_ke_baris(order: Dict[str, Any], kiriman: Iterable[Dict[str, Any]]) -> Dict[str, List[Tuple[str, float]]]:
    """{roll: [(id baris, jumlahnya)]} untuk roll yang sudah dikirim dan barangnya ada di beberapa baris. Satu surat jalan yang mengisi
    beberapa baris dibagi menurut urutan rollnya; roll yang dikirim dua kali memakai surat jalan terakhir."""
    kiriman = [s for s in kiriman if kembar(order, s.get("product_id"))]
    id_baris = {id(it): lid for lid, it in rk.kunci_baris(order.get("items") or [])}
    keluar = kiriman_ke_baris(order, kiriman) if kiriman else {}
    out: Dict[str, List[Tuple[str, float]]] = {}
    for s in sorted(kiriman, key=lambda x: str(x.get("created_at") or "")):
        isi = [[id_baris[id(it)], q] for it, q in keluar[s.get("id") or ""]]
        for r in s.get("rolls") or []:
            panjang = float(r.get("length") or 0)
            ambil = urai([(lid, q) for lid, q in isi], panjang)
            for b, q in zip(isi, ambil):
                b[1] -= q
            dapat = [(b[0], q) for b, q in zip(isi, ambil) if q > RECEH] or [(b[0], panjang) for b in isi[-1:]]
            if dapat and r.get("roll_id"):
                out[r["roll_id"]] = dapat
    return out


async def baris_roll(order: Dict[str, Any]) -> Dict[str, List[Tuple[str, float]]]:
    """`roll_ke_baris` dari surat jalan pesanan itu; {} bila tidak ada barang kembar."""
    if not ada_kembar(order):
        return {}
    from services import gl_service as gl
    return roll_ke_baris(order, await gl._order_shipments(order.get("id") or ""))


def milik_retur(item: Dict[str, Any], per_roll: Dict[str, List[Tuple[str, float]]]) -> List[Tuple[str, float]]:
    """Baris asal roll-roll satu baris retur, untuk `urai`."""
    return [x for r in item.get("roll_ids") or [] for x in per_roll.get(r) or []]


async def urut_keluar(order: Dict[str, Any], items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`items` (isi pesanan ini, harganya boleh sudah dikoreksi) dengan bagian yang sudah dikirim di depan dan yang belum di belakang,
    untuk pembaca yang menghabiskan baris menurut urutannya (retur, koreksi). Baris barang kembar membawa `line_id`-nya. Tidak ada
    barang kembar → apa adanya."""
    if not ada_kembar({"items": items}):
        return items
    from services import gl_service as gl
    items = [{**it, **tanda(items, it)} for it in items]
    isi = {**order, "items": items}
    pergi: Dict[int, float] = {}
    for bagian in kiriman_ke_baris(isi, await gl._order_shipments(order.get("id") or "")).values():
        for it, q in bagian:
            pergi[id(it)] = round(pergi.get(id(it), 0.0) + q, 4)
    dulu, nanti = [], []
    for it in items:
        q, n = dasar(it), pergi.get(id(it), 0.0)
        if not kembar(isi, it.get("product_id")) or q - n <= RECEH:
            dulu.append(it)
        elif n <= RECEH:
            nanti.append(it)
        else:
            dulu.append(sebagian(it, n))
            nanti.append(sebagian(it, round(q - n, 4)))
    return dulu + nanti
