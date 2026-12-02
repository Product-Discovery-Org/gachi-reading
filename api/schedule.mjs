import { readFileSync } from "node:fs";
import { join } from "node:path";
import config from "../vercel.json" with { type: "json" };
import calendar from "../calendar.js";
import "../events.js";

const template = readFileSync(join(process.cwd(), "index.html"), "utf8");
const bundled = globalThis.READING_CALENDAR;
const catalogUrl = config.rewrites.find((rule) => rule.source === "/catalog.json").destination;
const {
  PAGE_SIZE, isCatalog, readPeriod, selectPeriod, scheduleSummary, resultCount,
  emptyMessage, renderCard, escapeHtml, updateLabel,
} = calendar;

function scriptJson(data) {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}

function structuredEvents(events) {
  const knownEvents = events.filter((event) => event.registration !== "cancelled" &&
    event.venue && event.venue !== "장소는 원문 확인");
  if (!knownEvents.length) return "";
  const data = {
    "@context": "https://schema.org",
    "@type": "ItemList",
    itemListElement: knownEvents.map((event, index) => ({
      "@type": "ListItem",
      position: index + 1,
      item: {
        "@type": "Event",
        name: event.title,
        startDate: event.startsAt,
        endDate: event.endsAt || undefined,
        description: event.note,
        url: event.sourceUrl,
        organizer: { "@type": "Organization", name: event.organizer },
        location: {
          "@type": "Place",
          name: event.venue,
          address: {
            "@type": "PostalAddress",
            addressRegion: event.region,
            addressLocality: event.district || undefined,
            addressCountry: "KR",
          },
        },
      },
    })),
  };
  return `<script type="application/ld+json">${scriptJson(data)}</script>`;
}

export function renderPage(catalog, period, now, isLive) {
  const selected = selectPeriod(catalog.events, period, now);
  const visible = selected.slice(0, PAGE_SIZE);
  const stamp = escapeHtml(catalog.collectedAt);
  const fragments = new Map([
    ["<!-- structured-events -->", period === "past" ? "" : structuredEvents(visible)],
    ["<!-- schedules -->", visible.map((event) => renderCard(event, now)).join("")],
    ['class="schedule-summary" hidden><!-- summary -->', 'class="schedule-summary">' + scheduleSummary(catalog.events, now)],
    ['class="updated" hidden>마지막 업데이트 <time></time>',
      `class="updated">마지막 업데이트 <time datetime="${stamp}">${updateLabel(catalog.collectedAt)}</time>`],
    ["일정을 불러오는 중이에요.", resultCount(selected.length, visible.length)],
  ]);
  if (period !== "upcoming") {
    fragments.set('data-period="upcoming" aria-current="page"', 'data-period="upcoming"');
    fragments.set(`data-period="${period}"`, `data-period="${period}" aria-current="page"`);
  }
  if (!visible.length) {
    fragments.set('class="empty" hidden><!-- empty -->', 'class="empty">' + emptyMessage(period, false));
  }
  if (isLive) {
    fragments.set('<script id="initial-catalog" type="application/json">{}</script>',
      `<script id="initial-catalog" type="application/json">${scriptJson(catalog)}</script>`);
    fragments.set('<script src="events.js" defer></script>', "");
  }
  const pattern = [...fragments.keys()].map((part) => part.replace(/[.*+?^$${}()|[\]\\]/g, "\\$&")).join("|");
  return template.replace(new RegExp(pattern, "g"), (part) => fragments.get(part));
}

export async function GET(request) {
  const period = readPeriod(new URL(request.url).searchParams.get("period"));
  let published;
  try {
    const response = await fetch(catalogUrl, { signal: AbortSignal.timeout(2200) });
    if (response.ok) {
      const incoming = await response.json();
      if (isCatalog(incoming) && Date.parse(incoming.collectedAt) >= Date.parse(bundled.collectedAt)) {
        published = incoming;
      }
    }
  } catch (error) {
    console.warn("Calendar snapshot unavailable", error.message);
  }
  return new Response(renderPage(published ?? bundled, period, Date.now(), Boolean(published)), {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-cache",
      "Vercel-CDN-Cache-Control": published ? "max-age=60" : "no-store",
    },
  });
}
