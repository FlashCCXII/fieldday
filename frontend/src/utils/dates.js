// "Oct 17, 2026" from an ISO timestamp (null stays null).
export const fmtDate = (iso) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : null;
