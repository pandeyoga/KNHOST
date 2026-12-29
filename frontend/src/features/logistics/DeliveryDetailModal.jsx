import { useEffect, useState } from "react";
import { X, Camera, MapPin, CheckCircle2, Truck, PackageCheck, Flag, AlertTriangle, RotateCcw, Save, LocateFixed, Navigation, Phone, MessageCircle, ExternalLink } from "lucide-react";
import { askConfirm, askReason } from "../../services/confirmService";
import KNDatePicker, { formatDateId } from "../../components/KNDatePicker";
import DetailPopup from "../../components/DetailPopup";
import DeliveryPhoto from "./DeliveryPhoto";
import MediaLightbox from "../../components/MediaLightbox";
import PositionMap from "./PositionMap";
import { openOrderJourney } from "./logisticsDeepLink";
import { addPosition, deletePhoto, deletePosition, fleetAvailability, getDelivery, photoUrl, transitionDelivery, updateDelivery, uploadPhoto, STATUS_LABEL, STEPS, PICKUP_STEPS, PICKUP_STATUS_LABEL, mapsUrl, telUrl, waUrl, shortWib, fileStampWib, uniqueNos } from "./logisticsApi";
import PickupHandoverPanel from "./PickupHandoverPanel";
import ManifestPanel from "./ManifestPanel";
import Obrolan from "../kerja/Obrolan";
import ArmadaIsian from "./ArmadaIsian";
import { TandaKirim } from "../orders/kiriman/PosisiPesanan";
import OngkirForm from "./rencana/OngkirForm";
import { LangkahEkspedisi, ResiSurat, SampaiForm, sebutSampai } from "./rencana/ekspedisiKirim";
import TanggalTerima, { sebutTerima } from "./TanggalTerima";
import Button from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import { formatDate, formatDateTime, todayWib } from "../../utils/formatters";
import ErrorNotice from "../../components/ErrorNotice";
import { apiErrorText } from "../../utils/apiError";

// FB-02 — detail pengiriman: tahapan, foto muat/POD (wajib), posisi, data ekspedisi/armada,
// serah terima pickup (kode + identitas) untuk pesanan yang diambil sendiri.
// Fase 4 · R3 (L-03) — dua `.modal-card` buatan sendiri (memuat + rincian) → DetailModal `framed` (kepala & × sendiri
// tetap, layar penuh di HP). Esc/klik latar lewat cangkang baku dan tetap TERKUNCI selama aksi berjalan (`busy`).
export default function DeliveryDetailModal({ id, canManage, canUpdate, canOpenOrder, onClose, onChanged, currentUser }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  const [pos, setPos] = useState({ location: "", note: "", lat: null, lng: null });
  const [gpsBusy, setGpsBusy] = useState(false);
  function takeGps() {
    if (!navigator.geolocation) { setErr("Perangkat ini tidak mendukung GPS."); return; }
    setGpsBusy(true); setErr("");
    navigator.geolocation.getCurrentPosition(
      (g) => { setPos((p) => ({ ...p, lat: +g.coords.latitude.toFixed(6), lng: +g.coords.longitude.toFixed(6) })); setGpsBusy(false); },
      (e) => { setErr(`GPS gagal: ${e.message}`); setGpsBusy(false); },
      { enableHighAccuracy: true, timeout: 10000 });
  }
  const [receiver, setReceiver] = useState("");
  const [terima, setTerima] = useState(todayWib);      // C43 — batas retur dihitung dari tanggal ini
  // P1-B (D4) — hanya isian yang diubah di layar ini; sisanya dibaca dari `d`, jadi simpanan orang lain tidak dikembalikan.
  const [edit, setEdit] = useState({});
  const [armada, setArmada] = useState(null);
  const [ongkir, setOngkir] = useState(false);
  const [sampai, setSampai] = useState(false);

  async function refresh() {
    try { const r = await getDelivery(id); setD(r); setReceiver((v) => v || r.receiver_name_hint || ""); }
    catch (e) { setErr(apiErrorText(e, "Gagal memuat pengiriman.")); }
  }
  useEffect(() => { setEdit({}); setTerima(todayWib()); refresh(); }, [id]); // eslint-disable-line
  const pakaiArmada = canManage && d?.mode === "own_fleet" && !d.perjalanan_id && !["delivered", "completed"].includes(d.status);
  useEffect(() => { if (pakaiArmada) fleetAvailability({}).then(setArmada).catch(() => setArmada(null)); }, [pakaiArmada, d?.status]);
  // L-11 — Esc menutup lapisan teratas saja (kini lewat DetailModal); selama aksi berjalan pop-up tidak ditutup.
  const closeSafe = () => { if (!busy) onClose(); };

  async function run(label, fn, ok) {
    setBusy(label); setErr(""); setMsg("");
    try { await fn(); setMsg(ok); await refresh(); await onChanged(); }
    catch (e) { setErr(apiErrorText(e, "Gagal memproses.")); return e; }
    finally { setBusy(""); }
    return null;
  }
  async function simpan() {
    const isi = Object.fromEntries(Object.entries(edit).filter(([k, v]) => String(v ?? "") !== String(d[k] ?? "")));
    if (!Object.keys(isi).length) { setMsg(""); setErr("Belum ada isian yang diubah."); return; }
    const dilihat = Object.fromEntries(Object.keys(isi).map((k) => [k, d[k] ?? null]));
    const galat = await run("save", () => updateDelivery(id, { ...isi, dilihat }).then(() => setEdit({})), "Data pengiriman tersimpan.");
    const usang = galat?.response?.data?.detail?.isian;
    if (!Array.isArray(usang)) return;      // isian yang baru saja diubah orang lain: nilai terbarunya yang tampil, ketikan lain tetap
    setEdit((x) => Object.fromEntries(Object.entries(x).filter(([k]) => !usang.some((u) => u.field === k))));
    await refresh();
  }
  const go = (to, extra = {}) => run(to, () => transitionDelivery(id, { to, ...extra }), `Keadaan menjadi ${STATUS_LABEL[to]}.`);
  const CONFIRM_TEXT = {
    loaded: ["Tandai barang sudah DIMUAT?", "Setelah ini pengiriman siap berangkat. Bila salah, gudang/manajer bisa membongkar kembali dengan alasan."],
    in_transit: ["Kendaraan BERANGKAT sekarang?", "Status menjadi Dalam perjalanan; sopir mulai mencatat posisi."],
    delivered: ["Tandai terkirim?", `Diterima ${receiver.trim()}, ${formatDate(terima)}. Nama, tanggal, dan foto bukti terima tidak bisa diubah lagi.`],
    completed: ["SELESAIKAN pengiriman?", "Pengiriman ditutup; foto dan data tidak bisa diubah lagi."],
  };
  async function goConfirmed(to, extra = {}) {
    const [title, description] = CONFIRM_TEXT[to] || [`Ubah status ke ${STATUS_LABEL[to]}?`, ""];
    if (await askConfirm({ title, description, confirmLabel: STATUS_LABEL[to] })) go(to, extra);
  }
  async function unload() {
    const reason = await askReason({ title: "Bongkar muatan dan kembali disiapkan?", description: "Untuk salah tekan \"Tandai dimuat\". Alasan tersimpan di riwayat.", confirmLabel: "Bongkar", reasonPlaceholder: "Contoh: salah tekan / barang belum lengkap" });
    if (reason) go("prepared", { reason });
  }
  async function fail() {
    const reason = await askReason({ title: "Tandai gagal kirim?", description: "Alasan tersimpan di riwayat pengiriman.", confirmLabel: "Gagal kirim", reasonPlaceholder: "Contoh: alamat tidak ditemukan / penerima tidak ada", danger: true });
    if (reason) go("failed", { reason });
  }
  function onPick(kind) {
    return (e) => { const file = e.target.files?.[0]; e.target.value = ""; if (!file) return; run(`photo-${kind}`, () => uploadPhoto(id, file, kind), kind === "load" ? "Foto muat terunggah." : "Foto bukti terima terunggah."); };
  }

  if (!d) return <DetailPopup open onClose={closeSafe} title="Rincian pengiriman" testId="logistics-detail"><p className="text-fs-13 text-kn-text-2">{err || "Memuat…"}</p></DetailPopup>;
  const isPickup = d.mode === "self_pickup";
  const urus = canUpdate && d.boleh_diurus !== false;      // sopir melihat kiriman se-PT, mengisi hanya yang ditugaskan kepadanya
  const steps = isPickup ? PICKUP_STEPS : STEPS;
  const stepLabel = (s) => (isPickup ? PICKUP_STATUS_LABEL[s] : STATUS_LABEL[s]);
  const stepIdx = d.status === "failed" ? -1 : steps.indexOf(d.status);
  const photos = d.photos || [];
  const loadP = photos.filter((p) => p.kind === "load"), podP = photos.filter((p) => p.kind === "pod");
  const editable = canManage && !["delivered", "completed"].includes(d.status);
  const armadaDiubah = editable && !d.perjalanan_id;      // armada kiriman yang ikut perjalanan diganti di perjalanannya
  const active = !isPickup && ["loaded", "in_transit"].includes(d.status);
  const ekspedisi = d.mode === "expedition";      // dibawa kurir: tanpa foto terima, resi menyusul, ditandai sampai admin logistik
  const kirim = { id: d.id, status: d.status, tracking_no: d.tracking_no || "", bisa_resi: !d.digantikan };

  return (
    <DetailPopup open onClose={closeSafe} title={d.number} maxWidth="max-w-4xl" testId="logistics-detail"
      subtitle={[d.customer_name, `surat jalan ${uniqueNos(d).join(", ")}`].filter(Boolean).join(", ")}
      badges={(
        <>
          <StatusBadge status={d.status} domain="delivery" label={d.status_label} testId="logistics-detail-status" />
          <span className="text-fs-13 font-normal text-kn-text-2" data-testid="logistics-detail-mode">{d.mode_label}</span>
          {d.is_multi_order && <span className="text-fs-13 font-normal text-kn-text-2" data-testid="logistics-detail-multi">{(d.order_ids || []).length} pesanan</span>}
        </>)}
      actions={canOpenOrder ? (
        <Button icon={ExternalLink} testId="logistics-detail-open-order" title="Buka perjalanan pesanan"
          onClick={() => { onClose(); openOrderJourney(d.order_id); }}>Pesanan {d.order_number}</Button>
      ) : <span className="text-fs-13 text-kn-text-2">Pesanan {d.order_number}</span>}>
      <div>
        {!isPickup && <ManifestPanel deliveryId={d.id} currentUser={currentUser} />}
        {!isPickup && d.destination && (
          <div className="flex items-center gap-2 mt-1.5 flex-wrap">
            <span className="flex items-center gap-1 text-fs-12 text-kn-neutral"><MapPin size={12} className="text-kn-action" /> {d.destination}</span>
            <a data-testid="logistics-detail-nav" href={mapsUrl(d.destination)} target="_blank" rel="noopener noreferrer" className="secondary-button btn-sm" title="Buka Google Maps ke alamat tujuan"><Navigation size={12} /> Navigasi</a>
            {d.receiver_phone && (<>
              <span className="flex items-center gap-1 text-fs-12 text-kn-neutral ml-1" data-testid="logistics-detail-phone"><Phone size={12} className="text-kn-action" /> {d.receiver_name_hint ? `${d.receiver_name_hint}, ` : ""}{d.receiver_phone}</span>
              <a data-testid="logistics-detail-call" href={telUrl(d.receiver_phone)} className="secondary-button btn-sm"><Phone size={12} /> Telepon</a>
              <a data-testid="logistics-detail-wa" href={waUrl(d.receiver_phone)} target="_blank" rel="noopener noreferrer" className="secondary-button btn-sm "><MessageCircle size={12} /> WhatsApp</a>
            </>)}
          </div>
        )}

        {(d.posisi || []).length > 0 && (
          <div className="mt-2 grid gap-1" data-testid="logistics-posisi">
            {d.posisi.map((p) => <TandaKirim key={p.order_id} selalu posisi={p} sebut={`Pesanan ${p.order_number}: `} testId={`logistics-posisi-${p.order_id}`} />)}
          </div>)}

        {/* Stepper */}
        {ekspedisi ? <div className="mt-3"><LangkahEkspedisi diserahkan={d.departed_at} surat={[kirim]} testId="logistics-langkah" /></div> : <div className="flex items-center gap-1 mt-3" data-testid="logistics-stepper">
          {steps.map((s, i) => (
            <div key={s} className="flex-1 flex flex-col items-center">
              <div className={`h-2 w-full rounded-full ${i <= stepIdx ? (isPickup ? "bg-kn-special-text" : "bg-kn-action") : "bg-kn-neutral-soft"}`} />
              <span className={`text-fs-12 mt-1 ${i === stepIdx ? `font-bold ${isPickup ? "text-kn-special-text" : "text-kn-action"}` : "text-kn-text-2"}`}>{stepLabel(s)}</span>
            </div>
          ))}
        </div>}
        {ekspedisi && d.status !== "cancelled" && <div className="mt-3"><ResiSurat kirim={kirim} bolehIsi={canManage} onSelesai={async () => { await refresh(); await onChanged(); }} testId="logistics-resi" /></div>}
        {d.status === "failed" && <div className="notice-bar danger !my-2 !py-1.5" data-testid="logistics-fail-reason"><AlertTriangle size={13} /><span className="text-fs-12"><b>Gagal kirim:</b> {d.fail_reason}{d.digantikan ? `. Dikirim ulang dengan ${d.digantikan.perjalanan} (${d.digantikan.number}).` : ""}</span></div>}
        <ErrorNotice message={err} testId="logistics-detail-error" />
        {msg && <div className="notice-bar success !my-2 !py-1.5" data-testid="logistics-detail-msg"><span className="text-fs-12">{msg}</span></div>}

        {canUpdate && !urus && <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="logistics-bukan-tugas">Kiriman ini bukan tugas Anda, jadi hanya bisa dilihat.</p>}

        {isPickup && <PickupHandoverPanel d={d} canUpdate={urus} canManage={canManage} onDone={async (m) => { setMsg(m); setErr(""); await refresh(); await onChanged(); }} />}
        {isPickup && urus && d.status === "delivered" && (
          <div className="flex items-center gap-2 mt-2" data-testid="logistics-actions"><button data-testid="logistics-act-completed" className="primary-button !py-1.5" disabled={!!busy} onClick={() => goConfirmed("completed")}><CheckCircle2 size={13} /> Selesaikan</button></div>
        )}

        {/* Aksi tahapan */}
        {urus && !isPickup && (
          <div className="flex flex-wrap items-center gap-2 mt-2" data-testid="logistics-actions">
            {/* L-7 — syarat tahapan ditampilkan DI ATAS tombol, sebelum ditekan */}
            <p className="w-full text-fs-12 text-kn-text-2 -mb-0.5" data-testid="logistics-step-hint">
              {d.status === "prepared" ? (loadP.length ? "Foto muat sudah ada, siap ditandai dimuat." : "Unggah dulu foto barang naik kendaraan, baru bisa ditandai dimuat.")
                : ekspedisi && d.status === "in_transit" ? (canManage ? "Tekan Tandai sampai begitu ekspedisinya mengabari barangnya tiba. Fotonya tidak diminta." : "Ditandai sampai oleh admin logistik.")
                : d.status === "loaded" ? (ekspedisi ? "Siap diserahkan ke kurir. Nomor resinya boleh menyusul." : (d.vehicle_plate && d.driver_name ? "Plat dan sopir sudah diisi, siap berangkat." : "Pilih dulu kendaraan dan sopirnya di bawah, simpan, baru bisa berangkat."))
                : d.status === "in_transit" ? `Sebelum ditandai terkirim: foto bukti terima ${podP.length ? "sudah ada" : "belum ada"}, nama penerima ${receiver.trim() ? "sudah diisi" : "belum diisi"}.` : ""}
            </p>
            {d.status === "prepared" && <button data-testid="logistics-act-loaded" className="primary-button !py-1.5" disabled={!!busy || !loadP.length} title={!loadP.length ? "Unggah foto muat dulu" : ""} onClick={() => goConfirmed("loaded")}><Truck size={13} /> Tandai dimuat</button>}
            {d.status === "loaded" && <button data-testid="logistics-act-in_transit" className="primary-button !py-1.5" disabled={!!busy} onClick={() => goConfirmed("in_transit")}><Flag size={13} /> Berangkat</button>}
            {d.status === "loaded" && canManage && <button data-testid="logistics-act-unload" className="secondary-button !py-1.5" disabled={!!busy} onClick={unload} title="Salah tekan dimuat? Kembalikan ke disiapkan dengan alasan"><RotateCcw size={13} /> Bongkar, kembali disiapkan</button>}
            {ekspedisi && d.status === "in_transit" && canManage && <Button jenis="utama" icon={PackageCheck} disabled={!!busy} onClick={() => setSampai(true)} testId="logistics-act-sampai">Tandai sampai</Button>}
            {!ekspedisi && d.status === "in_transit" && (
              <div className="flex flex-wrap items-end gap-2">
                <input data-testid="logistics-receiver" className={`form-input !w-[200px] ${!receiver.trim() ? "!border-kn-warning-text" : ""}`} placeholder="Nama penerima *" value={receiver} onChange={(e) => setReceiver(e.target.value)} />
                <div className="w-[210px]"><TanggalTerima value={terima} onChange={setTerima} berangkat={d.departed_at} testId="logistics-tanggal-terima" /></div>
                <button data-testid="logistics-act-delivered" className="primary-button !py-1.5" disabled={!!busy || !receiver.trim() || !podP.length} title={!podP.length ? "Unggah foto bukti terima dulu" : !receiver.trim() ? "Isi nama penerima" : ""} onClick={() => goConfirmed("delivered", { receiver_name: receiver.trim(), received_at: terima })}><PackageCheck size={13} /> Tandai terkirim</button>
              </div>
            )}
            {d.status === "delivered" && <button data-testid="logistics-act-completed" className="primary-button !py-1.5" disabled={!!busy} onClick={() => goConfirmed("completed")}><CheckCircle2 size={13} /> Selesaikan</button>}
            {active && <button data-testid="logistics-act-failed" className="secondary-button !py-1.5 text-kn-danger-text" disabled={!!busy} onClick={fail}><AlertTriangle size={13} /> Gagal kirim</button>}
            {d.status === "failed" && canManage && !d.digantikan && <button data-testid="logistics-act-prepared" className="secondary-button !py-1.5" disabled={!!busy} onClick={() => go("prepared")}><RotateCcw size={13} /> Jadwalkan ulang</button>}
          </div>
        )}

        {/* Foto */}
        <div className="grid sm:grid-cols-2 gap-3 mt-3">
          {!isPickup && <PhotoBlock title="Foto muat" hint="Barang naik kendaraan" kind="load" list={loadP} d={d} canUpdate={urus && d.status !== "completed"} onPick={onPick("load")} onDel={(pid) => run("del", () => deletePhoto(id, pid), "Foto dihapus.")} busy={busy} />}
          {(!ekspedisi || podP.length > 0) && <PhotoBlock title={isPickup ? "Foto bukti serah terima" : "Bukti terima"} hint={isPickup ? "Pengambil bersama barang" : "Di tujuan, bersama penerima"} kind="pod" list={podP} d={d} canUpdate={urus && d.status !== "completed"} onPick={onPick("pod")} onDel={(pid) => run("del", () => deletePhoto(id, pid), "Foto dihapus.")} busy={busy} />}
        </div>
        {d.pod && !isPickup && <p className="text-fs-12 text-kn-success-text mt-1.5" data-testid="logistics-pod-info">{ekspedisi ? <><b>{sebutSampai(d.pod)}</b>, ditandai {d.pod.by}</> : <><b>Diterima oleh {d.pod.receiver_name}</b>, {sebutTerima(d.pod)}</>}</p>}

        {/* Posisi */}
        {!isPickup && <div className="mt-4 border-t border-kn-divider pt-3" data-testid="logistics-positions">
          <div className="flex items-center justify-between"><span className="flex items-center gap-1.5 text-fs-12 font-semibold"><MapPin size={14} /> Riwayat posisi ({(d.positions || []).length})</span></div>
          {urus && active && (
            <div className="flex flex-wrap gap-2 mt-2">
              <input data-testid="logistics-pos-location" className="form-input flex-1 min-w-[160px]" placeholder="Lokasi saat ini *" value={pos.location} onChange={(e) => setPos({ ...pos, location: e.target.value })} />
              <input data-testid="logistics-pos-note" className="form-input flex-1 min-w-[160px]" placeholder="Catatan" value={pos.note} onChange={(e) => setPos({ ...pos, note: e.target.value })} />
              <button type="button" data-testid="logistics-pos-gps" className={`secondary-button ${pos.lat != null ? "!border-kn-success-text !text-kn-success-text" : ""}`} disabled={gpsBusy} onClick={takeGps} title="Ambil koordinat GPS ponsel">
                <LocateFixed size={13} /> {gpsBusy ? "Mencari…" : pos.lat != null ? `${pos.lat}, ${pos.lng}` : "Ambil GPS"}
              </button>
              <button data-testid="logistics-pos-submit" className="secondary-button" disabled={!!busy || pos.location.trim().length < 2} onClick={() => run("pos", () => addPosition(id, pos), "Posisi dicatat.").then(() => setPos({ location: "", note: "", lat: null, lng: null }))}>Catat</button>
            </div>
          )}
          <div className="mt-2"><PositionMap positions={d.positions || []} /></div>
          <div className="mt-2 divide-y divide-kn-divider">
            {(d.positions || []).slice().reverse().map((p) => (
              <div key={p.id} className="py-1.5 text-fs-12 flex items-center gap-1" data-testid={`logistics-pos-${p.id}`}><span className="flex-1 min-w-0"><b>{p.location}</b>{p.note ? `, ${p.note}` : ""}{p.lat != null && p.lng != null && <span className="ml-1.5 text-fs-12 text-kn-action " data-testid={`logistics-pos-gps-${p.id}`}>{p.lat}, {p.lng}</span>}<span className="text-fs-12 text-kn-text-2 ml-2">{formatDateTime(p.at)}, {p.by}</span></span>
                {canManage && !["delivered", "completed"].includes(d.status) && <button type="button" data-testid={`logistics-pos-del-${p.id}`} className="icon-button !p-1 text-kn-danger-text" title="Hapus posisi yang salah" onClick={async () => { if (await askConfirm({ title: "Hapus posisi ini?", description: `${p.location}. Penghapusan tercatat di riwayat.`, confirmLabel: "Hapus", danger: true })) run("delpos", () => deletePosition(id, p.id), "Posisi dihapus."); }}><X size={12} /></button>}</div>
            ))}
            {(d.positions || []).length === 0 && <p className="text-fs-12 text-kn-text-2 py-1">Belum ada posisi tercatat.</p>}
          </div>
        </div>}

        {/* Data ekspedisi / armada */}
        <div className="grid gap-2 sm:grid-cols-3 mt-3" data-testid="logistics-info">
          {d.mode === "expedition" ? (<>
            <Field label="Ekspedisi" k="courier_name" edit={edit} setEdit={setEdit} editable={armadaDiubah} d={d} />
            <Field label="Layanan" k="service_level" edit={edit} setEdit={setEdit} editable={armadaDiubah} d={d} />
          </>) : d.mode === "own_fleet" ? (armadaDiubah ? (
            <ArmadaIsian nilai={{ ...d, ...edit }} semula={d} ubah={(isi) => setEdit((x) => ({ ...x, ...isi }))} armada={armada} tanggal={d.status === "in_transit" ? "" : edit.eta ?? d.eta}
              namaTes={{ kendaraan: "logistics-edit-vehicle_id", plat: "logistics-edit-vehicle_plate", sopir: "logistics-edit-driver_user_id", nama: "logistics-edit-driver_name" }} />
          ) : (<>
            <Field label="Kendaraan" k="vehicle_plate" d={d} />
            <Field label="Sopir" k="driver_name" d={d} />
            {editable && <p className="text-fs-13 text-kn-text-2 sm:col-span-3" data-testid="logistics-ikut-perjalanan">Kendaraan dan sopir kiriman ini mengikuti perjalanannya. Gantilah di perjalanan itu.</p>}
          </>)) : (
            <div className="grid gap-1"><label className="field-label">Tanggal ambil di pesanan</label><p className="text-fs-12 font-semibold" data-testid="logistics-val-pickup_date">{d.pickup_date ? formatDateId(d.pickup_date) : "—"}</p></div>
          )}
          <Field label={isPickup ? "Tanggal ambil" : "Perkiraan tiba"} k="eta" type="date" edit={edit} setEdit={setEdit} editable={editable} d={d} />
          {!isPickup && <div className="sm:col-span-2"><Field label="Tujuan" k="destination" edit={edit} setEdit={setEdit} editable={editable} d={d} /></div>}
          <Field label={isPickup ? "Telepon pelanggan" : "Telepon penerima"} k="receiver_phone" type="tel" edit={edit} setEdit={setEdit} editable={editable} d={d} />
        </div>
        {(editable || (canManage && d.bisa_catat_ongkir)) && <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
          {canManage && d.bisa_catat_ongkir && <Button kecil disabled={!!busy} onClick={() => setOngkir(true)} testId="logistics-ongkir">Catat ongkir</Button>}
          {editable && <button data-testid="logistics-save-info" className="secondary-button" disabled={!!busy} onClick={simpan}><Save size={13} /> Simpan data</button>}</div>}
        {sampai && <SampaiForm kiriman={[{ id: d.id, surat_jalan: uniqueNos(d).join(", ") || d.number, nama: d.customer_name, berangkat: d.departed_at }]} onClose={() => setSampai(false)} onSaved={async () => { await refresh(); await onChanged(); }} />}
        {ongkir && <OngkirForm sumber={{ jenis: "pengiriman", id: d.id, number: d.number }} onClose={() => setOngkir(false)} onSaved={() => setOngkir(false)} />}

        {/* Riwayat */}
        <details className="mt-3"><summary className="text-fs-12 font-bold text-kn-text-2 cursor-pointer">Riwayat ({(d.timeline || []).length})</summary>
          <div className="mt-1 divide-y divide-kn-divider" data-testid="logistics-timeline">
            {(d.timeline || []).slice().reverse().map((t) => <div key={t.id} className="py-1 text-fs-12"><b>{t.action}</b>{t.to_status ? `, menjadi ${STATUS_LABEL[t.to_status]}` : ""}{t.note ? `. ${t.note}` : ""}<span className="text-fs-12 text-kn-text-2 ml-2">{formatDateTime(t.at)}, {t.by}</span></div>)}
          </div></details>
        <div className="mt-3"><Obrolan tipe="logistics_delivery" id={d.id} judul="Obrolan kiriman ini" /></div>
      </div>
    </DetailPopup>
  );
}

function Field({ label, k, type = "text", edit, setEdit, editable, d }) {
  return (
    <div className="grid content-start gap-1"><label className="field-label">{label}</label>
      {editable ? (type === "date"
        ? <KNDatePicker data-testid={`logistics-edit-${k}`} value={edit[k] ?? d[k] ?? ""} onChange={(v) => setEdit({ ...edit, [k]: v })} placeholder="Pilih tanggal" />
        : <input data-testid={`logistics-edit-${k}`} type={type} className="form-input" value={edit[k] ?? d[k] ?? ""} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />)
        : <p className="text-fs-12 font-semibold" data-testid={`logistics-val-${k}`}>{type === "date" ? (d[k] ? formatDateId(d[k]) : "—") : (d[k] || "—")}</p>}
    </div>
  );
}

function PhotoBlock({ title, hint, kind, list, d, canUpdate, onPick, onDel, busy }) {
  const locked = ["delivered", "completed"].includes(d.status);
  const [view, setView] = useState(-1);   // UAT 24 Okt (P17) — foto bisa diperbesar
  return (
    <div className="border-t border-kn-divider pt-3" data-testid={`logistics-photos-${kind}`}>
      <div className="flex items-center justify-between"><span className="flex items-center gap-1.5 text-fs-12 font-semibold"><Camera size={14} /> {title} ({list.length})</span><span className="text-fs-12 text-kn-text-2">{hint}</span></div>
      <div className="flex flex-wrap gap-2 mt-2">
        {list.map((p) => (
          <div key={p.id} className="relative w-[88px]" data-testid={`logistics-photo-${p.id}`}>
            <button type="button" className="block aspect-square w-full overflow-hidden rounded-md border border-kn-divider bg-kn-neutral-soft hover:border-kn-action"
              onClick={() => setView(list.indexOf(p))} data-testid={`logistics-photo-open-${p.id}`} aria-label={`Perbesar ${title}`}><DeliveryPhoto url={photoUrl(d.id, p.id)} alt={title} /></button>
            <span className="block text-fs-12 text-kn-text-2 truncate mt-0.5" title={[formatDateTime(p.at), p.by, p.note].filter(Boolean).join(", ")}>{shortWib(p.at)}, {p.by}</span>
            {canUpdate && !locked && <button data-testid={`logistics-photo-del-${p.id}`} className="absolute -top-1.5 -right-1.5 bg-white rounded-full shadow p-0.5 text-kn-danger-text" onClick={() => onDel(p.id)}><X size={12} /></button>}
          </div>
        ))}
        {canUpdate && (
          <label data-testid={`logistics-upload-${kind}-label`} className={`w-[88px] aspect-square rounded-md border-2 border-dashed border-kn-field-border flex flex-col items-center justify-center text-kn-text-2 cursor-pointer hover:border-kn-action hover:text-kn-action ${busy === `photo-${kind}` ? "opacity-50 pointer-events-none" : ""}`}>
            <Camera size={16} /><span className="text-fs-12 mt-1">{busy === `photo-${kind}` ? "Mengunggah…" : "Ambil / unggah"}</span>
            <input data-testid={`logistics-upload-${kind}`} type="file" accept="image/*" capture="environment" className="hidden" onChange={onPick} />
          </label>
        )}
      </div>
      {view >= 0 && <MediaLightbox items={list.map((p) => ({ url: photoUrl(d.id, p.id), filename: `${title} ${fileStampWib(p.at)}.jpg`,
        content_type: "image/jpeg", caption: [title, p.by].filter(Boolean).join(", ") }))} index={view} onClose={() => setView(-1)} testId={`logistics-photo-lightbox-${kind}`} />}
    </div>
  );
}
