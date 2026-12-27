import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { formatDateKeyInZone, stepMonth, Timeline } from "./Timeline";

it("formats timestamps in engagement IANA timezone instead of UTC", () => {
  // 2027-02-01T02:00:00Z is 2027-01-31 in America/Los_Angeles (UTC-8)
  expect(
    formatDateKeyInZone("2027-02-01T02:00:00Z", "America/Los_Angeles"),
  ).toBe("2027-01-31");
  expect(formatDateKeyInZone("2027-02-01T02:00:00Z", "UTC")).toBe("2027-02-01");
  expect(formatDateKeyInZone("2027-03-15", "America/Los_Angeles")).toBe(
    "2027-03-15",
  );
  expect(formatDateKeyInZone("2027-02-01T02:00:00Z", "Invalid/Zone")).toBe(
    "2027-02-01",
  );
});

it("steps months across year boundaries cleanly", () => {
  expect(stepMonth({ year: 2027, month: 0 }, -1)).toEqual({
    year: 2026,
    month: 11,
  });
  expect(stepMonth({ year: 2027, month: 11 }, 1)).toEqual({
    year: 2028,
    month: 0,
  });
});

it("renders month toolbar, timezone badge, and highlights today in engagement timezone", () => {
  const html = renderToStaticMarkup(
    createElement(Timeline, {
      current: "2027-02-01T02:00:00Z",
      timezone: "America/Los_Angeles",
      rows: [
        {
          id: "CAL-1",
          title: "Late evening cutoff",
          scheduled_at: "2027-02-01T02:00:00Z",
          status: "SCHEDULED",
        },
      ],
    }),
  );
  expect(html).toContain("January 2027");
  expect(html).toContain("America/Los_Angeles");
  expect(html).toContain("Previous month");
  expect(html).toContain("Next month");
  expect(html).toContain(
    'class="today"><span>31</span><p>Late evening cutoff</p>',
  );
});
