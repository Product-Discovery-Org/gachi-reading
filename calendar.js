"use strict";

(function () {
  const DAY = 86_400_000;
  const KOREA_OFFSET = 9 * 3_600_000;
  const PAGE_SIZE = 9;
  const WEEKDAYS = ["일", "월", "화", "수", "목", "금", "토"];
  const FORMATS = {
    silent: "침묵 독서",
    optional: "대화 선택 가능",
    discussion: "감상 나눔 있음",
    unknown: "진행 방식 확인",
  };
  const won = new Intl.NumberFormat("ko-KR");
  const timestampFormat = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => entities[character]);
  }

  function safeUrl(value) {
    try {
      const url = new URL(value);
      return url.protocol === "https:" && !url.username && !url.password ? url.href : "";
    } catch {
      return "";
    }
  }

  function isCatalog(data) {
    return Number.isFinite(Date.parse(data?.collectedAt)) &&
      /^\d{4}-\d{2}-\d{2}$/.test(data.updatedAt) &&
      Array.isArray(data.events) && data.events.length > 0 &&
      data.events.every((event) => event && typeof event.region === "string" &&
        typeof event.startsAt === "string" && Number.isFinite(Date.parse(event.startsAt)) &&
        safeUrl(event.sourceUrl) && (!event.backupUrl || safeUrl(event.backupUrl)));
  }

  function readPeriod(value) {
    return value === "weekend" || value === "past" ? value : "upcoming";
  }

  function dateStamp(ts) {
    return new Date(ts + KOREA_OFFSET).toISOString().slice(0, 10);
  }

  function selectPeriod(events, period, now) {
    const weekday = new Date(now + KOREA_OFFSET).getUTCDay();
    const daysToSaturday = weekday === 0 ? -1 : 6 - weekday;
    const saturday = Date.parse(dateStamp(now) + "T00:00:00+09:00") + daysToSaturday * DAY;
    const selected = events.filter((event) => {
      const passed = Date.parse(event.endsAt || event.startsAt) <= now;
      if (period === "past") return passed;
      if (passed) return false;
      if (period !== "weekend") return true;
      const starts = Date.parse(event.startsAt);
      return starts >= saturday && starts < saturday + 2 * DAY;
    });
    if (period === "past") selected.reverse();
    return selected;
  }

  function scheduleSummary(events, now) {
    const active = events.filter((event) => event.registration !== "cancelled");
    const upcoming = selectPeriod(active, "upcoming", now).length;
    const weekend = selectPeriod(active, "weekend", now).length;
    return `다가오는 일정 ${won.format(upcoming)}건 · 이번 주말 ${won.format(weekend)}건`;
  }

  function resultCount(total, visible) {
    return total > visible
      ? `${won.format(total)}개 일정 중 ${won.format(visible)}개`
      : `${won.format(total)}개 일정`;
  }

  function emptyMessage(period, hasFilters) {
    if (hasFilters) return "조건에 맞는 일정이 없어요. 검색어나 필터를 바꿔 보세요.";
    if (period === "weekend") return "이번 주말에 예정된 일정이 없어요.";
    if (period === "past") return "지난 일정이 없어요.";
    return "다가오는 일정이 아직 등록되지 않았어요.";
  }

  function eventStatus(event, now) {
    if (event.registration === "cancelled") return ["cancelled", "취소"];
    if (now >= Date.parse(event.endsAt || event.startsAt)) return ["past", "종료"];
    if (event.opensAt && now < Date.parse(event.opensAt)) {
      const when = dateStamp(Date.parse(event.opensAt)).slice(5).replace("-", "/");
      return ["scheduled", when + " " + event.opensAt.slice(11, 16) + " 접수 예정"];
    }
    const age = (Date.parse(dateStamp(now)) - Date.parse(event.checkedAt)) / DAY;
    if (age <= 2 && event.registration === "closed") return ["closed", "접수 마감·대기"];
    if (age <= 2 && event.registration === "open") return ["open", "최근 확인 시 모집 중"];
    return ["unknown", "접수 원문 확인"];
  }

  function renderCard(event, now) {
    const e = escapeHtml;
    const weekday = WEEKDAYS[new Date(Date.parse(event.startsAt) + KOREA_OFFSET).getUTCDay()];
    const month = Number(event.startsAt.slice(5, 7));
    const day = Number(event.startsAt.slice(8, 10));
    const where = [event.region, event.district, event.venue].filter(Boolean).join(" · ");
    const host = [...new Set([event.organizer, event.source])].join(" · ");
    const [state, status] = eventStatus(event, now);
    const price = event.priceKrw === 0 ? "무료" : event.priceKrw == null ? "" : won.format(event.priceKrw) + "원";
    const checked = /^\d{4}-\d{2}-\d{2}$/.test(event.checkedAt)
      ? `<small class="source-checked">원문 확인 <time datetime="${e(event.checkedAt)}">${event.checkedAt.slice(5).replace("-", "/")}</time></small>`
      : "";
    const backup = safeUrl(event.backupUrl);
    return `<article class="card" id="event-${e(event.id)}">
      <div class="card-head">
        <div class="date-block"><span class="month">${month}월</span><span class="day">${day}</span></div>
        <div class="card-time">
          <time datetime="${e(event.startsAt)}">${weekday} ${e(event.startsAt.slice(11, 16))}</time>
          <p class="where">${e(where)}</p>
        </div>
        <span class="format" data-format="${e(event.format)}">${e(FORMATS[event.format] ?? FORMATS.unknown)}</span>
      </div>
      <div class="card-body">
        <h3>${e(event.title)}</h3><p class="host">${e(host)}</p><p class="event-note">${e(event.note)}</p>
      </div>
      <div class="card-foot">
        <div class="card-meta"><span class="status" data-state="${state}">${status}</span><span class="price">${price}</span>${checked}</div>
        <div class="source-actions">
          ${backup ? `<a class="backup" href="${e(backup)}" target="_blank" rel="noopener noreferrer" aria-label="${e(event.title)} 공지 사본 보기 — 새 탭">공지 사본</a>` : ""}
          <a class="source-button" href="${e(safeUrl(event.sourceUrl))}" target="_blank" rel="noopener noreferrer" aria-label="${e(event.title)} 원문 보기 — 새 탭">원문 보기</a>
        </div>
      </div>
    </article>`;
  }

  const calendar = {
    PAGE_SIZE, FORMATS, isCatalog, readPeriod, selectPeriod, scheduleSummary, resultCount,
    emptyMessage, renderCard, escapeHtml, updateLabel: (stamp) => timestampFormat.format(new Date(stamp)),
  };
  if (typeof module === "object" && module.exports) module.exports = calendar;
  else globalThis.ReadingSchedule = calendar;
})();
