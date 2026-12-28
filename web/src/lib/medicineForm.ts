// What the patient's own medicine form and the staff prescription editor share.

export type Frequency = "fixed_times" | "daily" | "weekly" | "every_x_day";

/** Today as YYYY-MM-DD in the browser's time zone, the form a date input takes. */
export function todayISO(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
