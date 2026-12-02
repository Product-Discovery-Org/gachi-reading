import assert from "node:assert/strict";
import test from "node:test";
import { GET, renderPage } from "../api/schedule.mjs";

const now = Date.parse("2026-12-02T21:00:00+09:00");
const sample = {
  updatedAt: "2026-12-02",
  collectedAt: "2026-12-02T20:00:00+09:00",
  events: [
    { id: "past", title: "지난 모임", startsAt: "2026-12-01T19:00:00+09:00" },
    { id: "saturday", title: "토요일 모임", startsAt: "2026-12-05T19:00:00+09:00" },
    { id: "sunday", title: "일요일 모임", startsAt: "2026-12-06T19:00:00+09:00" },
    { id: "monday", title: "월요일 모임", startsAt: "2026-12-07T09:00:00+09:00" },
  ].map((event) => ({
    region: "서울", district: "마포구", venue: "책방", source: "책방", organizer: "책방",
    format: "silent", sourceUrl: "https://example.com/reading", ...event,
  })),
};

function selectedPeriod(html) {
  return [...html.matchAll(/data-period="([^"]+)" aria-current="page"/g)].map((match) => match[1]);
}

function visibleEvents(html) {
  return [...html.matchAll(/<article class="card" id="event-([^"]+)"/g)].map((match) => match[1]);
}

test("each period link works in the initial HTML and has exactly one current state", () => {
  const expectations = {
    upcoming: ["saturday", "sunday", "monday"],
    weekend: ["saturday", "sunday"],
    past: ["past"],
  };
  for (const [period, events] of Object.entries(expectations)) {
    const html = renderPage(sample, period, now, true);
    assert.deepEqual(selectedPeriod(html), [period]);
    assert.deepEqual(visibleEvents(html), events);
    for (const value of Object.keys(expectations)) {
      assert.ok(html.includes('href="?period=' + value + '#schedule"'));
    }
    assert.match(html, /class="source-button" href="https:\/\/example.com\/reading"/);
    assert.equal(html.includes("application/ld+json"), period !== "past");
  }
});

test("a weekend with no schedules renders an empty state before scripts run", () => {
  const html = renderPage({ ...sample, events: [] }, "weekend", now, true);
  assert.deepEqual(selectedPeriod(html), ["weekend"]);
  assert.match(html, /id="empty" class="empty">이번 주말에 예정된 일정이 없어요/);
});

test("failed snapshot response still renders the requested period", async (t) => {
  t.mock.method(globalThis, "fetch", async () => new Response("", { status: 503 }));
  const response = await GET(new Request("https://example.com/?period=weekend"));
  const html = await response.text();
  assert.equal(response.headers.get("Vercel-CDN-Cache-Control"), "no-store");
  assert.deepEqual(selectedPeriod(html), ["weekend"]);
  assert.match(html, /<script src="events.js" defer><\/script>/);
});
