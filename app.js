"use strict";

const $ = (selector) => document.querySelector(selector);
const {
  PAGE_SIZE, FORMATS, isCatalog, readPeriod, selectPeriod, scheduleSummary, resultCount,
  emptyMessage, renderCard, updateLabel,
} = globalThis.ReadingSchedule;
const initial = JSON.parse($("#initial-catalog").textContent);
let catalog = isCatalog(initial) ? initial : globalThis.READING_CALENDAR;
const filters = $("#filters");
const query = $("#query");
const periodNav = $(".period-nav");
const periodLinks = [...periodNav.querySelectorAll("[data-period]")];
let period = readPeriod(new URLSearchParams(location.search).get("period"));
const region = $("#region");
const format = $("#format");
const results = $("#results");
const empty = $("#empty");
const count = $("#result-count");
const reset = $("#reset");
const more = $("#more");
let limit = PAGE_SIZE;

function render() {
  for (const link of periodLinks) {
    if (link.dataset.period === period) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const now = Date.now();
  const terms = query.value.normalize("NFKC").toLocaleLowerCase("ko").trim().split(/\s+/).filter(Boolean);
  const selected = selectPeriod(catalog.events, period, now).filter((event) => {
    if (region.value && event.region !== region.value) return false;
    if (format.value && event.format !== format.value) return false;
    const searchable = [event.title, event.organizer, event.region, event.district, event.venue,
      event.note, event.source, FORMATS[event.format]].join(" ").normalize("NFKC").toLocaleLowerCase("ko");
    return terms.every((term) => searchable.includes(term));
  });
  const visible = selected.slice(0, limit);
  results.innerHTML = visible.map((event) => renderCard(event, now)).join("");
  count.textContent = resultCount(selected.length, visible.length);
  const hasFilters = Boolean(terms.length || region.value || format.value);
  reset.hidden = !hasFilters && period === "upcoming";
  more.hidden = visible.length >= selected.length;
  empty.hidden = selected.length !== 0;
  empty.textContent = emptyMessage(period, hasFilters);
}

function refreshView() {
  const locales = [...new Set(catalog.events.map((event) => event.region))].sort((a, b) => a.localeCompare(b, "ko"));
  const selected = region.value;
  region.options.length = 1;
  for (const name of locales) region.add(new Option(name, name));
  region.value = locales.includes(selected) ? selected : "";
  const updated = $("#updated time");
  updated.dateTime = catalog.collectedAt;
  updated.textContent = updateLabel(catalog.collectedAt);
  $("#updated").hidden = false;
  const summary = $("#schedule-summary");
  summary.textContent = scheduleSummary(catalog.events, Date.now());
  summary.hidden = false;
  filters.hidden = false;
  render();
}

async function loadLatest() {
  try {
    const response = await fetch("./catalog.json", { cache: "no-cache" });
    if (!response.ok) return;
    const latest = await response.json();
    if (!isCatalog(latest) || Date.parse(latest.collectedAt) <= Date.parse(catalog?.collectedAt)) return;
    catalog = latest;
    refreshView();
  } catch {
    // Keep the calendar that already loaded.
  }
}

function updatePeriodUrl({ push = false } = {}) {
  if (location.protocol === "file:") return;
  const url = new URL(location.href);
  if (period === "upcoming") url.searchParams.delete("period");
  else url.searchParams.set("period", period);
  if (push) {
    url.hash = "schedule";
    history.pushState(null, "", url);
  } else {
    history.replaceState(null, "", url);
  }
}

function start() {
  const refilter = () => { limit = PAGE_SIZE; render(); };
  filters.addEventListener("submit", (event) => { event.preventDefault(); refilter(); });
  query.addEventListener("input", refilter);
  periodNav.addEventListener("click", (event) => {
    const link = event.target.closest("[data-period]");
    if (!link || filters.hidden || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (period === link.dataset.period) return;
    period = link.dataset.period;
    updatePeriodUrl({ push: true });
    refilter();
  });
  window.addEventListener("popstate", () => {
    period = readPeriod(new URLSearchParams(location.search).get("period"));
    if (!filters.hidden) refilter();
  });
  for (const input of [region, format]) input.addEventListener("change", refilter);
  reset.addEventListener("click", () => {
    filters.reset();
    period = "upcoming";
    updatePeriodUrl();
    refilter();
    query.focus();
  });
  more.addEventListener("click", () => {
    const firstNewIndex = limit;
    limit += PAGE_SIZE;
    render();
    results.children[firstNewIndex]?.querySelector(".source-button")?.focus({ preventScroll: true });
  });
  if (isCatalog(catalog)) {
    refreshView();
  } else {
    count.textContent = "";
    empty.hidden = false;
    empty.textContent = "일정을 불러오지 못했어요. 잠시 후 다시 열어 보세요.";
  }
  if (!isCatalog(initial) && location.protocol !== "file:") loadLatest();
}

start();
