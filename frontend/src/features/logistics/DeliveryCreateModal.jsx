import { useEffect, useRef, useState } from "react";
import KNDatePicker from "../../components/KNDatePicker";
import { KeyRound, Truck } from "lucide-react";
import FormModal from "../../components/FormModal";
import Button from "../../components/Button";
import SearchInput from "../../components/SearchInput";
import KNSelect from "../../components/KNSelect";
import MoneyInput from "../../components/MoneyInput";
import ArmadaIsian from "./ArmadaIsian";
import { createDelivery, fleetAvailability, unassignedShipments, MODE_LABEL } from "./logisticsApi";
import { apiErrorText } from "../../utils/apiError";
import { formatDate, formatQty } from "../../utils/formatters";

// FB-02 — buat pengiriman dari Surat Jalan yang belum diangkut. L07 LN-071: satu armada boleh membawa SJ
// dari beberapa pesanan (tiap pesanan tetap punya SJ sendiri); pesanan ambil sendiri tidak digabung.
// Moda mengikuti metode pemenuhan pesanan: pesanan AMBIL → "Diambil pelanggan" (kode pickup),
// pesanan KIRIM → ekspedisi (resi + biaya) atau armada sendiri (kendaraan master + sopir).
// Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP; Esc berlapis & klik latar lewat
// cangkang baku, terkunci saat menyimpan; galat di kaki pop-up). Testid `logistics-create-modal`/`-submit` tetap.
// G1-E (SJ-2, keputusan O13-1) — satu baris = satu NOMOR Surat Jalan (server mengelompokkan; `shipment_ids` = semua baris
// barangnya). Memilih baris memilih seluruh nomor itu: satu kertas SJ naik SATU kendaraan (server juga menyertakannya).
const idsOf = (s) => (s?.shipment_ids?.length ? s.shipment_ids : [s?.id].filter(Boolean));
const EMPTY = { courier_name: "", service_level: "", tracking_no: "", shipping_cost: 0, vehicle_id: "", vehicle_plate: "", driver_name: "", driver_user_id: "", eta: "", destination: "", receiver_phone: "", notes: "" };

export default function DeliveryCreateModal({ params, onClose, onCreated, preselectShipmentId = "" }) {
  const [ships, setShips] = useState([]);
  const [fleet, setFleet] = useState({ vehicles: [], drivers: [] });
  const [picked, setPicked] = useState([]);
  const [mode, setMode] = useState("expedition");
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [loadingShips, setLoadingShips] = useState(true);
  // PP-05 (PG-401) — dicari dan dihitung server atas SEMUA surat jalan yang menunggu; dulu hanya 500 baris terbaru, jadi yang paling lama tidak bisa dipilih.
  const [shipQ, setShipQ] = useState("");
  const [halaman, setHalaman] = useState(1);
  const [total, setTotal] = useState(0);
  const urutan = useRef(0), pertama = useRef(true);

  useEffect(() => {
    const ke = ++urutan.current;
    const jeda = setTimeout(() => {
      unassignedShipments({ ...params, page: halaman, page_size: 50, ...(shipQ.trim() ? { q: shipQ.trim() } : {}), ...(preselectShipmentId ? { sertakan: preselectShipmentId } : {}) }).then((d) => {
        if (ke !== urutan.current) return;
        const rows = Array.isArray(d) ? d : d?.items || [];
        setTotal(Array.isArray(d) ? rows.length : d?.total || 0);
        // yang sudah dicentang tetap di daftar walau tidak cocok dengan kata cari
        setShips((lama) => { const tetap = halaman > 1 ? lama : lama.filter(isPicked); return [...tetap, ...rows.filter((r) => !tetap.some((x) => x.id === r.id))]; });
        if (pertama.current) {
          const pre = rows.find((r) => preselectShipmentId && idsOf(r).includes(preselectShipmentId));
          if (pre) { setPicked(idsOf(pre)); applyShipment(pre); }
        }
        pertama.current = false; setLoadingShips(false);
      }).catch((e) => { if (ke === urutan.current) { setErr(apiErrorText(e, "Gagal memuat surat jalan.")); setLoadingShips(false); } });
    }, shipQ.trim() && halaman === 1 ? 300 : 0);
    return () => clearTimeout(jeda);
  }, [shipQ, halaman]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    fleetAvailability(params).then(setFleet).catch(() => setFleet({ vehicles: [], drivers: [] }));
  }, []); // eslint-disable-line

  const isPicked = (s) => idsOf(s).some((id) => picked.includes(id));
  const pickedShip = ships.find(isPicked);
  const pickedOrder = pickedShip?.order_id;
  const isPickupOrder = pickedShip?.fulfillment_method === "ambil";
  const pickedRows = ships.filter(isPicked);
  const pickedOrders = [...new Set(pickedRows.map((s) => s.order_id))];
  // T1 — satu SO × satu gudang di satu kendaraan seharusnya SATU Surat Jalan; SJ terpisah yang terlanjur terbit (kirim per
  // baris) diberi tahu, tidak ditolak (nomor & tagihannya sudah ada).
  const splitSo = pickedRows.filter((s, i) => pickedRows.findIndex((x) => x.order_id === s.order_id
    && x.warehouse_id === s.warehouse_id) !== i).map((s) => s.order_number);
  const sisa = total - ships.filter((s) => !isPicked(s)).length - (shipQ.trim() ? 0 : pickedRows.length);
  const blocked = (s) => pickedOrder && s.order_id !== pickedOrder && (isPickupOrder || s.fulfillment_method === "ambil");

  function applyShipment(s) {
    if (s.fulfillment_method === "ambil") { setMode("self_pickup"); setF((x) => ({ ...x, destination: "", eta: s.pickup_date || "" })); }
    else { setMode((m) => (m === "self_pickup" ? "expedition" : m)); setF((x) => ({ ...x, destination: x.destination || s.shipping_address || "", eta: x.eta || s.delivery_date || "" })); }
  }
  function toggle(s) {
    const ids = idsOf(s);
    if (isPicked(s)) { const next = picked.filter((x) => !ids.includes(x)); setPicked(next); if (!next.length) { setMode("expedition"); setF(EMPTY); } return; }
    if (blocked(s)) { setErr("Pesanan yang diambil sendiri tidak bisa digabung dengan pesanan lain dalam satu pengiriman."); return; }
    setErr(""); setPicked([...picked, ...ids]);
    if (!picked.length) applyShipment(s);
    else if (s.order_id !== pickedOrder) setF((x) => ({ ...x, destination: "" }));
  }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });

  async function save() {
    if (!picked.length) { setErr("Pilih minimal 1 Surat Jalan."); return; }
    setBusy(true); setErr("");
    try { const d = await createDelivery({ shipment_ids: picked, mode, ...f, shipping_cost: Number(f.shipping_cost) || 0 }); onCreated(d.id); }
    catch (e) { setErr(apiErrorText(e, "Gagal membuat pengiriman.")); }
    finally { setBusy(false); }
  }

  const modeOpts = isPickupOrder
    ? [{ value: "self_pickup", label: MODE_LABEL.self_pickup }]
    : [{ value: "expedition", label: "Ekspedisi" }, { value: "own_fleet", label: "Armada sendiri" }];

  return (
    <FormModal open onClose={onClose} size="lg" icon={Truck} title="Buat pengiriman" testId="logistics-create-modal"
      busy={busy} error={err}
      footer={(
        <div className="flex items-center justify-end gap-2">
          <Button onClick={onClose} disabled={busy}>Batal</Button>
          <Button jenis="utama" testId="logistics-create-submit" sibuk={busy} onClick={save} disabled={busy || !ships.length || !picked.length}>{mode === "self_pickup" ? "Siapkan pengambilan" : "Buat Pengiriman"}</Button>
        </div>
      )}>
      <div className="grid gap-1">
        <label className="text-fs-12 font-bold text-kn-text-2">Surat jalan yang diangkut *</label>
        {loadingShips ? <p className="text-fs-12 text-kn-text-2">Memuat Surat Jalan…</p>
          : ships.length === 0 && !shipQ.trim() ? <p className="text-fs-12 text-kn-text-2" data-testid="logistics-no-shipments">Semua surat jalan sudah punya pengiriman.</p> : (
          <>
          {(total > 8 || shipQ) && (
            <SearchInput testId="logistics-ship-search" placeholder="Cari nomor surat jalan, pesanan, pelanggan, atau barang"
              ariaLabel="Cari Surat Jalan" value={shipQ} onChange={(v) => { setHalaman(1); setShipQ(v); }} />
          )}
          <div className="max-h-[200px] overflow-auto rounded-lg border border-kn-divider divide-y divide-kn-divider">
            {ships.length === 0 && <p className="px-2.5 py-2 text-fs-12 text-kn-text-2" data-testid="logistics-ship-nomatch">Tidak ada Surat Jalan yang cocok.</p>}
            {ships.map((s) => (
              <label key={s.id} className={`flex items-center gap-2 px-2.5 py-1.5 text-fs-12 cursor-pointer hover:bg-kn-neutral-soft ${blocked(s) ? "opacity-50" : ""}`} data-testid={`logistics-ship-${s.id}`}>
                <input type="checkbox" checked={isPicked(s)} onChange={() => toggle(s)} className="h-4 w-4 accent-kn-action" />
                <span className="font-bold text-kn-action">{s.shipment_no}</span>
                {s.fulfillment_method === "ambil" && <span>diambil sendiri</span>}
                <span className="font-semibold">{s.order_number}</span>
                <span className="text-kn-text-2 truncate">{[s.customer_name, s.product_name].filter(Boolean).join(", ") || "Data surat jalan tidak lengkap"}{Number(s.lines) > 1 ? `, ${s.lines} barang` : ""}{s.qty_text ? `, ${s.qty_text}` : Number(s.qty) > 0 ? `, ${formatQty(s.qty)} ${s.unit || ""}` : ""}</span>
              </label>
            ))}
            {sisa > 0 && <div className="px-2.5 py-1.5"><Button kecil jenis="teks" testId="logistics-ship-lagi" onClick={() => setHalaman((h) => h + 1)}>Tampilkan lagi, masih ada {sisa.toLocaleString("id-ID")}</Button></div>}
          </div>
          </>
        )}
      </div>

      {pickedOrders.length > 1 && (
        <div className="notice-bar info !mt-3 !py-1.5" data-testid="logistics-multi-order-notice"><Truck size={13} />
          <span className="text-fs-12">Satu armada untuk <b>{pickedOrders.length} pesanan</b>. Tiap pesanan tetap memakai surat jalannya sendiri. Alamat tujuan yang dikosongkan berarti semua alamat pesanan.</span></div>
      )}
      {splitSo.length > 0 && (
        <div className="notice-bar warning !mt-3 !py-1.5" data-testid="logistics-split-so-notice"><Truck size={13} />
          <span className="text-fs-12">Pesanan <b>{[...new Set(splitSo)].join(", ")}</b> naik kendaraan ini dengan lebih dari satu Surat Jalan dari gudang yang sama. Lain kali pakai <b>Kirim satu muatan</b> di Ambil &amp; Kirim agar satu kendaraan = satu Surat Jalan per pesanan.</span></div>
      )}
      {isPickupOrder && (
        <div className="notice-bar info !mt-3 !py-1.5" data-testid="logistics-pickup-notice"><KeyRound size={13} />
          <span className="text-fs-12">Pesanan ini <b>diambil sendiri oleh pelanggan</b>{pickedShip?.pickup_date ? ` (${formatDate(pickedShip.pickup_date)})` : ""}. Sistem akan membuat <b>kode pickup</b>; tidak ada alamat kirim, sopir, atau kendaraan.</span></div>
      )}

      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 mt-3">
        <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Jenis pengiriman</label>
          <KNSelect data-testid="logistics-mode" value={mode} onValueChange={setMode} className="field" disabled={isPickupOrder || !picked.length} options={modeOpts} />
          {!picked.length && <span className="text-fs-12 text-kn-text-2" data-testid="logistics-mode-hint">Pilih Surat Jalan dulu.</span>}</div>
        <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">{mode === "self_pickup" ? "Tanggal ambil" : "Perkiraan tiba"}</label>
          <KNDatePicker data-testid="logistics-eta" value={f.eta} onChange={(v) => setF((x) => ({ ...x, eta: v }))} placeholder={mode === "self_pickup" ? "Tanggal pelanggan datang" : "Pilih tanggal"} /></div>

        {mode === "expedition" && (<>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2 flex items-center gap-1">Nama ekspedisi</label>
            <input data-testid="logistics-courier" className="field" placeholder="mis. JNE, SiCepat, Indah Cargo" value={f.courier_name} onChange={set("courier_name")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Nomor resi</label>
            <input data-testid="logistics-tracking" className="field" placeholder="boleh diisi nanti, wajib sebelum berangkat" value={f.tracking_no} onChange={set("tracking_no")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Layanan</label>
            <input data-testid="logistics-service" className="field" placeholder="mis. REG, YES, Cargo" value={f.service_level} onChange={set("service_level")} /></div>
          <div className="grid gap-1"><label className="text-fs-12 font-bold text-kn-text-2">Biaya kirim <span className="font-normal normal-case">(opsional)</span></label>
            <MoneyInput testId="logistics-shipping-cost" value={f.shipping_cost} onChange={(v) => setF((x) => ({ ...x, shipping_cost: v }))} /></div>
        </>)}
        {mode === "own_fleet" && (<>
          <ArmadaIsian nilai={f} ubah={(isi) => setF((x) => ({ ...x, ...isi }))} armada={fleet} tanggal={f.eta}
            namaTes={{ kendaraan: "logistics-vehicle-select", plat: "logistics-plate", sopir: "logistics-driver-select", nama: "logistics-driver" }} />
          {!(f.vehicle_plate && f.driver_name) && <p className="text-fs-13 text-kn-text-2 sm:col-span-2" data-testid="logistics-armada-nanti">Kendaraan dan sopir boleh dipilih nanti di rincian pengiriman, tetapi wajib sebelum berangkat.</p>}
        </>)}
        {mode !== "self_pickup" && (
          <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">Alamat tujuan</label>
            <input data-testid="logistics-destination" className="field" value={f.destination} onChange={set("destination")} /></div>
        )}
        <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">{mode === "self_pickup" ? "Telepon pelanggan (untuk mengirim kode pickup)" : "Telepon penerima"}</label>
          <input data-testid="logistics-receiver-phone" type="tel" className="field" placeholder="Dikosongkan = dari kontak pelanggan" value={f.receiver_phone} onChange={set("receiver_phone")} /></div>
        <div className="grid gap-1 sm:col-span-2"><label className="text-fs-12 font-bold text-kn-text-2">Catatan</label>
          <input data-testid="logistics-notes" className="field" value={f.notes} onChange={set("notes")} /></div>
      </div>
    </FormModal>
  );
}
