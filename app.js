"use strict";

const $ = (selector) => document.querySelector(selector);
let catalog = globalThis.READING_CALENDAR;
const filters = $("#filters");
const query = $("#query");
const period = $("#period");
const region = $("#region");
const format = $("#format");
const results = $("#results");
const empty = $("#empty");
const count = $("#result-count");
const reset = $("#reset");
const more = $("#more");
const template = $("#event-card");

const PAGE_SIZE = 9;
const DAY = 86_400_000;
const KOREA_OFFSET = 9 * 3_600_000;
const weekdays = ["일", "월", "화", "수", "목", "금", "토"];
const styles = {
  silent: "침묵 독서",
  optional: "대화 선택",
  discussion: "감상 나눔 포함",
  unknown: "진행 방식 확인",
};
const won = new Intl.NumberFormat("ko-KR");
let limit = PAGE_SIZE;

function dateStamp(ts) {
  return new Date(ts + KOREA_OFFSET).toISOString().slice(0, 10);
}

function weekendBounds(now) {
  const today = new Date(now + KOREA_OFFSET);
  const day = today.getUTCDay();
  const daysToSaturday = day === 0 ? -1 : 6 - day;
  const start = Date.parse(dateStamp(now) + "T00:00:00+09:00") + daysToSaturday * DAY;
  return [start, start + 2 * DAY];
}

function eventStatus(event, now) {
  if (event.registration === "cancelled") return ["cancelled", "취소"];
  if (now >= Date.parse(event.endsAt || event.startsAt)) return ["past", "종료"];
  if (event.opensAt && now < Date.parse(event.opensAt)) {
    const when = new Date(event.opensAt);
    const monthDay = dateStamp(when.getTime()).slice(5).replace("-", "/");
    return ["scheduled", monthDay + " " + event.opensAt.slice(11, 16) + " 접수 예정"];
  }
  const age = (Date.parse(dateStamp(now)) - Date.parse(event.checkedAt)) / DAY;
  if (age <= 2 && event.registration === "closed") return ["closed", "접수 마감·대기"];
  if (age <= 2 && event.registration === "open") return ["open", "최근 확인 시 모집 중"];
  return ["unknown", "접수 원문 확인"];
}

function makeCard(event, now) {
  const card = template.content.firstElementChild.cloneNode(true);
  const set = (selector, value) => { card.querySelector(selector).textContent = value; };
  const date = new Date(event.startsAt);
  const weekday = weekdays[new Date(date.getTime() + KOREA_OFFSET).getUTCDay()];
  set(".month", Number(event.startsAt.slice(5, 7)) + "월");
  set(".day", Number(event.startsAt.slice(8, 10)));
  const time = card.querySelector("time");
  time.dateTime = event.startsAt;
  time.textContent = weekday + " " + event.startsAt.slice(11, 16);
  set(".where", [event.region, event.district, event.venue].filter(Boolean).join(" · "));
  set(".format", styles[event.format] ?? styles.unknown);
  card.querySelector(".format").dataset.format = event.format;
  set("h3", event.title);
  set(".host", [...new Set([event.organizer, event.source])].join(" · "));
  set(".event-note", event.note);
  const [state, status] = eventStatus(event, now);
  set(".status", status);
  card.querySelector(".status").dataset.state = state;
  card.querySelector(".status").title = event.checkedAt + " 확인";
  set(".price", event.priceKrw === 0 ? "무료" : event.priceKrw == null ? "" : won.format(event.priceKrw) + "원");
  const source = card.querySelector(".source-button");
  source.href = event.sourceUrl;
  source.setAttribute("aria-label", event.title + " 원문 보기 — 새 탭");
  if (event.backupUrl) {
    const backup = card.querySelector(".backup");
    backup.href = event.backupUrl;
    backup.hidden = false;
    backup.setAttribute("aria-label", event.title + " 공지 사본 보기 — 새 탭");
  }
  return card;
}

function render() {
  const now = Date.now();
  const [sat, mon] = weekendBounds(now);
  const terms = query.value.normalize("NFKC").toLocaleLowerCase("ko").trim().split(/\s+/).filter(Boolean);
  const selected = catalog.events.filter((event) => {
    const start = Date.parse(event.startsAt);
    const passed = Date.parse(event.endsAt || event.startsAt) <= now;
    if (period.value === "past" ? !passed : passed) return false;
    if (period.value === "weekend" && (start < sat || start >= mon)) return false;
    if (region.value && event.region !== region.value) return false;
    if (format.value && event.format !== format.value) return false;
    const searchable = [event.title, event.organizer, event.region, event.district, event.venue,
      event.note, event.source, styles[event.format]].join(" ").normalize("NFKC").toLocaleLowerCase("ko");
    return terms.every((term) => searchable.includes(term));
  });
  if (period.value === "past") selected.reverse();
  const visible = selected.slice(0, limit);
  results.replaceChildren(...visible.map((event) => makeCard(event, now)));
  count.textContent = selected.length > visible.length
    ? won.format(selected.length) + "개 일정 중 " + visible.length + "개"
    : won.format(selected.length) + "개 일정";
  const narrowed = Boolean(terms.length || region.value || format.value || period.value !== "upcoming");
  reset.hidden = !narrowed;
  more.hidden = visible.length >= selected.length;
  empty.hidden = selected.length !== 0;
  empty.textContent = narrowed
    ? "조건에 맞는 일정이 없어요. 검색어나 필터를 바꿔 보세요."
    : "다음 일정이 아직 등록되지 않았어요. 날짜에서 지난 일정을 볼 수 있어요.";
}

function refreshView() {
  const locales = [...new Set(catalog.events.map((event) => event.region))].sort((a, b) => a.localeCompare(b, "ko"));
  const selected = region.value;
  region.options.length = 1;
  for (const name of locales) region.add(new Option(name, name));
  region.value = locales.includes(selected) ? selected : "";
  const lastCollected = catalog.collectedAt?.slice(0, 16).replace("T", " ") ?? catalog.updatedAt;
  $("#updated").textContent = lastCollected + " 업데이트";
  filters.hidden = false;
  render();
}

function isHttps(value) {
  const url = new URL(value);
  return url.protocol === "https:" && !url.username && !url.password;
}

async function loadLatest() {
  try {
    const response = await fetch("./catalog.json", { signal: AbortSignal.timeout(8000) });
    if (!response.ok) return;
    const latest = await response.json();
    const collectedAt = Date.parse(latest?.collectedAt);
    if (!Number.isFinite(collectedAt) || collectedAt <= Date.parse(catalog?.collectedAt) ||
        !/^\d{4}-\d{2}-\d{2}$/.test(latest.updatedAt) ||
        latest.updatedAt < (catalog?.updatedAt ?? "") ||
        !Array.isArray(latest.events) || !latest.events.length ||
        !latest.events.every((event) => event && typeof event.region === "string" &&
          typeof event.startsAt === "string" && Number.isFinite(Date.parse(event.startsAt)) &&
          isHttps(event.sourceUrl) &&
          (!event.backupUrl || isHttps(event.backupUrl)))) return;
    catalog = latest;
    refreshView();
  } catch {
    // Keep the bundled calendar available when the published snapshot cannot be loaded.
  }
}

function start() {
  const refilter = () => { limit = PAGE_SIZE; render(); };
  filters.addEventListener("submit", (event) => { event.preventDefault(); refilter(); });
  query.addEventListener("input", refilter);
  for (const input of [period, region, format]) input.addEventListener("change", refilter);
  reset.addEventListener("click", () => { filters.reset(); refilter(); query.focus(); });
  more.addEventListener("click", () => {
    const firstNewIndex = limit;
    limit += PAGE_SIZE;
    render();
    results.children[firstNewIndex]?.querySelector(".source-button")?.focus({preventScroll: true});
  });
  if (Array.isArray(catalog?.events)) {
    refreshView();
  } else {
    filters.hidden = true;
    empty.hidden = false;
    empty.textContent = "일정 파일을 불러오지 못했어요. 잠시 후 다시 열어 보세요.";
  }
  if (location.protocol !== "file:") loadLatest();
}

start();
