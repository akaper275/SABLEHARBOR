import { useEffect, useState } from "react";
import { str, type Row } from "./api";
import { Table } from "./components";

export function normalizeTimezone(timeZone?: string): string {
  const candidate = (timeZone ?? "").trim() || "UTC";
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: candidate });
    return candidate;
  } catch {
    return "UTC";
  }
}

export function formatDateKeyInZone(
  raw: string,
  timeZone?: string,
): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return trimmed;
  const date = new Date(trimmed);
  if (Number.isNaN(date.valueOf())) return null;
  const tz = normalizeTimezone(timeZone);
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(date);
  const year = parts.find((p) => p.type === "year")?.value;
  const month = parts.find((p) => p.type === "month")?.value;
  const day = parts.find((p) => p.type === "day")?.value;
  if (!year || !month || !day) return null;
  return `${year}-${month}-${day}`;
}

function parseMonthYear(key: string): { year: number; month: number } {
  const match = /^(\d{4})-(\d{2})-\d{2}$/.exec(key);
  if (!match) return { year: 2026, month: 0 };
  return {
    year: Number(match[1]),
    month: Math.max(0, Math.min(11, Number(match[2]) - 1)),
  };
}

export function stepMonth(
  current: { year: number; month: number },
  delta: -1 | 1,
): { year: number; month: number } {
  const nextMonth = current.month + delta;
  if (nextMonth < 0) return { year: current.year - 1, month: 11 };
  if (nextMonth > 11) return { year: current.year + 1, month: 0 };
  return { year: current.year, month: nextMonth };
}

export function Timeline({
  rows,
  current,
  timezone,
}: {
  rows: Row[];
  current: string;
  timezone?: string;
}) {
  const tz = normalizeTimezone(timezone);
  const todayKey = formatDateKeyInZone(current, tz) ?? "2026-01-01";
  const currentYm = parseMonthYear(todayKey);
  const [viewMonth, setViewMonth] = useState(currentYm);

  useEffect(() => {
    setViewMonth(currentYm);
  }, [currentYm.year, currentYm.month]);

  const { year, month } = viewMonth;
  const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const offset = new Date(Date.UTC(year, month, 1)).getUTCDay();
  const trailing = (7 - ((offset + days) % 7)) % 7;
  const monthLabel = new Intl.DateTimeFormat("en-US", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month, 1)));
  const isCurrentMonth =
    year === currentYm.year && month === currentYm.month;

  return (
    <>
      <div className="calendar-toolbar">
        <button
          type="button"
          onClick={() => setViewMonth((prev) => stepMonth(prev, -1))}
        >
          Previous month
        </button>
        <div className="calendar-heading">
          <strong>{monthLabel}</strong>
          <span className="badge">{tz}</span>
        </div>
        <div className="actions">
          <button
            type="button"
            disabled={isCurrentMonth}
            onClick={() => setViewMonth(currentYm)}
          >
            Current month
          </button>
          <button
            type="button"
            onClick={() => setViewMonth((prev) => stepMonth(prev, 1))}
          >
            Next month
          </button>
        </div>
      </div>
      <div className="calendar-grid" aria-label="Engagement calendar">
        {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => (
          <strong key={d}>{d}</strong>
        ))}
        {Array.from({ length: offset }, (_, i) => (
          <div className="outside" key={`blank${i}`} />
        ))}
        {Array.from({ length: days }, (_, i) => {
          const key = `${year}-${String(month + 1).padStart(2, "0")}-${String(i + 1).padStart(2, "0")}`;
          return (
            <div key={key} className={key === todayKey ? "today" : ""}>
              <span>{i + 1}</span>
              {rows
                .filter((r) => {
                  const rawDate = r.scheduled_at ?? r.due_at ?? r.simulated_at;
                  return (
                    typeof rawDate === "string" &&
                    formatDateKeyInZone(rawDate, tz) === key
                  );
                })
                .map((r) => (
                  <p key={r.id}>{str(r.title ?? r.kind)}</p>
                ))}
            </div>
          );
        })}
        {Array.from({ length: trailing }, (_, i) => (
          <div className="outside" key={`trailing${i}`} />
        ))}
      </div>
      <Table
        memoryKey="calendar"
        rows={rows}
        columns={[
          { key: "id", label: "Calendar event" },
          { key: "title", label: "Activity" },
          { key: "scheduled_at", label: "Scheduled" },
          { key: "status", label: "State" },
          { key: "request_id", label: "Linked PBC" },
        ]}
      />
    </>
  );
}
