import KunjunganView from "../../kunjungan/KunjunganView";

/** Kunjungan (G6-D): komponen yang sama dengan layar komputer; rencana, masuk/keluar, tindak lanjut, dan riwayat. */
export function MobileVisits({ user, selectedEntity }) {
  return <KunjunganView hp currentUser={user} selectedEntity={selectedEntity} />;
}
