#!/usr/bin/env python3
"""Potret stok sebelum dan sesudah rilis, lalu dibandingkan. Hanya membaca; tidak mengubah data.

Di server (wadah backend versi mana pun, skripnya dikirim lewat masukan standar):
    docker exec -i kn-backend python - < scripts/rilis/potret_stok.py > stok_sebelum.json
    …rilis…
    docker exec -i kn-backend python - < scripts/rilis/potret_stok.py > stok_sesudah.json
    python3 scripts/rilis/potret_stok.py banding stok_sebelum.json stok_sesudah.json
Keluar 0 = stok sama persis; 1 = ada yang berubah (disebut satu per satu).
"""
import json
import os
import sys
from collections import Counter

#: koleksi → (isian penanda baris, isian yang harus sama). Isian yang belum ada di versi lama dibaca kosong.
ISI = {
    "inventory_rolls": ("roll_no", ["product_id", "owner_entity_id", "warehouse_id", "bin_id", "lot", "dye_lot", "length_initial",
                                    "length_remaining", "unit", "grade", "stage", "status", "rfid_tag_id", "rfid_epc", "base_unit_cost"]),
    "inventory_balances": ("product_id", ["warehouse_id", "owner_entity_id", "on_hand_qty", "available_qty", "reserved_qty",
                                              "quarantine_qty", "hold_qty", "on_hand_roll_count"]),
    "inventory_movements": ("source_document", ["product_id", "warehouse_id", "roll_id", "direction", "movement_type", "quantity", "unit"]),
    "manual_receipts": ("number", ["status", "warehouse_id", "entity_id", "items"]),
    "manual_issues": ("number", ["status", "warehouse_id", "entity_id", "items"]),
    "goods_receipts": ("number", ["status", "warehouse_id", "entity_id"]),
    "rfid_tags": ("epc", ["roll_id", "status", "warehouse_id"]),
    "products": ("sku", ["name", "base_unit", "status", "harga_pokok", "price"]),
    "warehouses": ("name", ["active", "entity_ids"]),
}


def potret() -> dict:
    from pymongo import MongoClient
    db = MongoClient(os.environ["MONGO_URL"])[os.environ["DB_NAME"]]
    out = {}
    for kol, (nama, isian) in ISI.items():
        baris = {}
        for d in db[kol].find({}, {"_id": 1, "id": 1, nama: 1, **{k: 1 for k in isian}}):
            baris[str(d.get("id") or d["_id"])] = [d.get(nama)] + [d.get(k) for k in isian]
        out[kol] = baris
    return out


def ringkas(p: dict) -> str:
    r = p["inventory_rolls"].values()
    pakai = [x for x in r if (x[8] or 0) > 0]
    per = Counter()
    for x in pakai:
        per[(x[2] or "?", x[3] or "?", x[9] or "?")] += round(float(x[8]), 2)
    baris = [f"  {kol}: {len(v)}" for kol, v in p.items()]
    baris += [f"  sisa di {g} milik {pt}: {n:,.2f} {u}" for (pt, g, u), n in sorted(per.items())]
    return "\n".join(baris)


def _kembar_digabung(a: dict, b: dict) -> None:
    """Baris saldo kembar (barang, gudang, dan PT sama) yang digabung versi baru: diberitahukan, bukan perbedaan. Angkanya
    dihitung ulang dari roll, dan rollnya dibandingkan sendiri. Barisnya dikeluarkan dari kedua sisi."""
    lama, baru = a.get("inventory_balances", {}), b.get("inventory_balances", {})
    per = {}
    for i, x in lama.items():
        per.setdefault(tuple(x[:3]), []).append(i)
    for kunci, ids in per.items():
        sisa = [i for i, x in baru.items() if tuple(x[:3]) == kunci]
        if len(ids) > 1 and len(sisa) == 1:
            print(f"Baris saldo kembar digabung: {kunci[0]} di {kunci[1]} milik {kunci[2]}, {len(ids)} baris menjadi 1, "
                  f"stok fisik {' dan '.join(str(lama[i][3]) for i in ids)} menjadi {baru[sisa[0]][3]}")
            for i in ids:
                lama.pop(i)
            baru.pop(sisa[0])


def banding(a: dict, b: dict) -> int:
    print("SEBELUM\n" + ringkas(a) + "\nSESUDAH\n" + ringkas(b) + "\n")
    _kembar_digabung(a, b)
    beda = 0
    for kol, (_, isian) in ISI.items():
        lama, baru = a.get(kol, {}), b.get(kol, {})
        hilang, lahir = [lama[i][0] for i in lama if i not in baru], [baru[i][0] for i in baru if i not in lama]
        ubah = Counter()
        contoh = {}
        for i in lama.keys() & baru.keys():
            for k, x, y in zip(["nama"] + isian, lama[i], baru[i]):
                if x != y:
                    ubah[k] += 1
                    contoh.setdefault(k, []).append(f"{lama[i][0]}: {x} → {y}")
        beda += len(hilang) + len(lahir) + sum(ubah.values())
        for judul, isi in (("hilang", hilang), ("baru", lahir)):
            if isi:
                print(f"{kol} {judul}: {len(isi)} ({', '.join(map(str, isi[:5]))})")
        for k, n in ubah.items():
            print(f"{kol}.{k} berubah: {n} ({'; '.join(contoh[k][:3])[:300]})")
    print("STOK SAMA PERSIS" if not beda else f"ADA {beda} PERBEDAAN")
    return 1 if beda else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "banding":
        sys.exit(banding(*(json.load(open(f, encoding="utf-8")) for f in sys.argv[2:])))
    json.dump(potret(), sys.stdout, ensure_ascii=False, default=str)
