"""Refresh the local reading calendar from public pages and checked listings."""

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.robotparser import RobotFileParser


ROOT = Path(__file__).resolve().parent
KST = timezone(timedelta(hours=9))
ASSIGNMENT = "globalThis.READING_CALENDAR = "
USER_AGENT = "ReadingCalendar/0.1"
DOK = "https://www.dokpamine.co.kr"
READ365 = "https://read365.kr"
SEOUL_CULTURE = "https://culture.seoul.go.kr"
SEOUL_RESERVATION = "https://yeyak.seoul.go.kr"
SOMOIM = "https://www.somoim.co.kr"
BOOKISH = re.compile(r"침묵\s*독서|폰\s*[-–]?\s*프리\s*북클럽|리딩\s*파티|모각책|각자.{0,20}(?:책을|책 한 권).{0,20}읽")
REVIEW_TITLE = re.compile(BOOKISH.pattern + r"|자유\s*독서|독서\s*(?:동아리|모임)|북\s*클럽")
DOK_CARD = re.compile(r"/meetings/[0-9a-f-]{36}")
DOK_TIME = re.compile(r"(\d{2})\.(\d{2})\s+\([월화수목금토일]\)\s+(\d{2}):(\d{2})")
VENUES = {"더 카페": "금천구", "유희제과": "금천구"}
FORMATS = {"silent", "optional", "discussion", "unknown"}
REGISTRATION = {"unknown", "open", "closed", "cancelled"}
SOMOIM_DATE = re.compile(r"(\d{1,2})/(\d{1,2})\(([월화수목금토일])\) (오전|오후) (\d{1,2}):(\d{2})")
# These groups publish regular events with a consistent reading format. Mixed-format
# groups are admitted only when an individual card identifies the reading session.
SOMOIM_GROUPS = (
    ("7de488ac-f1e4-11ef-80c8-0aa321ac23bd1", "각자 도생 책모임", "부산", "동래구",
     re.compile(r"\d{1,2}월 모임(?: \d+)?"),
     "각자 책을 약 90분 읽고 책 소개와 감상을 나눠요. 커피값은 원문에서 확인해 주세요."),
    ("e8ecfc50-5ded-11ef-8866-0a1462fd69751", "떡잎도서관", "부산", "부산진구",
     re.compile(r".*자유\s*독서.*"),
     "각자 책을 읽고 대화를 나눠요. 식사 비용과 참여 조건은 원문에서 확인해 주세요."),
)


def fetch(url, *, errors="strict"):
    # curl uses the operating system trust store on macOS. No redirects are followed.
    result = subprocess.run(
        ["curl", "--silent", "--show-error", "--fail", "--proto", "=https",
         "--connect-timeout", "5", "--max-time", "12", "--max-filesize", "1048576",
         "--user-agent", USER_AGENT, url],
        capture_output=True, check=True,
    )
    return result.stdout.decode("utf-8", errors=errors)


def robots_rules(text):
    # RobotFileParser versions used by the runners pick the first matching rule.
    # Put more specific paths first, as RFC 9309 requires.
    lines = [line.split("#", 1)[0].strip() for line in text.splitlines()
             if not line.lstrip().startswith("#")]
    cleaned = "\n".join(lines)
    return re.sub(
        r"(?im)(?:^(?:allow|disallow)\s*:[^\n]*(?:\n|$))+",
        lambda block: "\n".join(sorted(block[0].splitlines(), key=lambda rule: (
            -len(rule.partition(":")[2].strip()), not rule.lower().startswith("allow"),
        ))) + ("\n" if block[0].endswith("\n") else ""),
        cleaned,
    ).splitlines()


def public_fetch(url, policies):
    parsed = urlsplit(url)
    origin = f"https://{parsed.netloc}"
    if parsed.scheme != "https" or origin not in {DOK, READ365, SEOUL_CULTURE, SEOUL_RESERVATION, SOMOIM}:
        raise ValueError("허용 목록에 없는 자동 수집 주소")
    if origin not in policies:
        policy = RobotFileParser(origin + "/robots.txt")
        rules = fetch(policy.url, errors="replace")
        if not re.search(r"^User-agent\s*:", rules, re.IGNORECASE | re.MULTILINE):
            raise ValueError("robots.txt를 읽을 수 없음")
        policy.parse(robots_rules(rules))
        policies[origin] = policy
    if not policies[origin].can_fetch(USER_AGENT, url):
        raise ValueError("robots.txt에서 허용하지 않는 주소")
    return fetch(url)


class DokCalendar(HTMLParser):
    """Extract rendered event cards, without reading any member or application data."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.card = None
        self.capture = None
        self.range_label = ""
        self.cancelled = False
        self.in_link = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()
        if tag == "div" and any(c.endswith("__card") for c in classes):
            self.cancelled = attrs.get("data-canceled") == "true"
        if tag == "a" and any(c.endswith("__cardLink") for c in classes):
            self.card = {"path": attrs.get("href", ""), "cancelled": self.cancelled}
            self.in_link = True
        fields = {"__partBadge": "title", "__date": "date", "__location": "venue", "__rangeLabel": "month"}
        for suffix, field in fields.items():
            if (field == "month" or self.in_link) and any(c.endswith(suffix) for c in classes):
                self.capture = (tag, field, [])
                break

    def handle_data(self, data):
        if self.capture:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if self.capture and tag == self.capture[0]:
            _, field, chunks = self.capture
            value = " ".join("".join(chunks).split())
            if field == "month":
                self.range_label = value
            else:
                self.card[field] = value
            self.capture = None
        if tag == "a" and self.in_link:
            self.cards.append(self.card)
            self.card = None
            self.in_link = False


class ReadingEvents(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "button" and "mb_w_card" in attrs.get("class", "").split():
            self.rows.append(attrs)


class SeoulListings(HTMLParser):
    def __init__(self, origin):
        super().__init__()
        self.origin = origin
        self.links = {}
        self.found_results = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if (tag == "input" and attrs.get("name") == "sch_text"
                and attrs.get("value") == "독서"):
            self.found_results = True
        if tag != "a" or not attrs.get("title"):
            return
        if self.origin == SEOUL_CULTURE:
            parsed = urlsplit(attrs.get("href", ""))
            ids = parse_qs(parsed.query).get("cultcode", [])
            if (parsed.netloc or parsed.scheme
                    or parsed.path != "/culture/culture/cultureEvent/view.do"
                    or len(ids) != 1 or not ids[0].isdigit()):
                return
            path = parsed.path + "?" + urlencode({"cultcode": ids[0], "menuNo": "200009"})
        else:
            match = re.fullmatch(r"fnDetailPage\('([A-Z]\d{18})'\);\s*return false;",
                                 attrs.get("onclick", ""))
            if not match:
                return
            path = "/web/reservation/selectReservView.do?rsv_svc_id=" + match[1]
        self.links[self.origin + path] = attrs["title"].strip()


def seoul_candidates(html, origin):
    parser = SeoulListings(origin)
    parser.feed(html)
    if origin == SEOUL_CULTURE and not parser.links:
        raise ValueError("서울문화포털 목록에서 행사 링크를 확인할 수 없음")
    if origin == SEOUL_RESERVATION and not parser.found_results:
        raise ValueError("서울시 예약 검색 결과에서 요청한 검색어를 확인할 수 없음")
    return len(parser.links), [
        {"title": title, "sourceUrl": link}
        for link, title in parser.links.items() if REVIEW_TITLE.search(title)
    ]


class SomoimSchedule(HTMLParser):
    """Read only the published meeting cards, excluding members and board posts."""

    def __init__(self):
        super().__init__()
        self.expected = None
        self.in_schedule = False
        self.capture = None
        self.cards = []

    def handle_starttag(self, tag, attrs):
        if tag == "h2" or self.in_schedule and (
                tag == "h3" or tag == "p" and self.cards and len(self.cards[-1]) < 3):
            self.capture = (tag, [])

    def handle_data(self, data):
        if self.capture:
            self.capture[1].append(data)

    def handle_endtag(self, tag):
        if not self.capture or tag != self.capture[0]:
            return
        text = " ".join("".join(self.capture[1]).split())
        self.capture = None
        if tag == "h2":
            count = re.fullmatch(r"정모 일정\s*(\d+)", text)
            self.in_schedule = count is not None
            if count:
                self.expected = int(count[1])
        elif tag == "h3":
            self.cards.append([text])
        else:
            self.cards[-1].append(text)


def somoim_start(label, today):
    match = SOMOIM_DATE.fullmatch(label)
    if not match:
        return None  # Relative labels can be stale in cached pages.
    month, day, weekday, half, hour, minute = match.groups()
    for year in (today.year, today.year + 1):
        try:
            start = datetime(year, int(month), int(day), int(hour) % 12
                             + (12 if half == "오후" else 0), int(minute), tzinfo=KST)
        except ValueError:
            continue
        if (1 <= int(hour) <= 12 and 0 <= (start.date() - today).days <= 62
                and "월화수목금토일"[start.weekday()] == weekday):
            return start
    return None


def collect_somoim(html, group, today):
    group_id, organizer, region, district, title_rule, note = group
    parser = SomoimSchedule()
    parser.feed(html)
    if parser.expected is None or parser.expected != len(parser.cards):
        raise ValueError("소모임의 공개 정모 카드 구조가 바뀜")
    events = []
    for card in parser.cards:
        if len(card) != 3 or not card[2]:
            raise ValueError("소모임 정모 카드에서 장소를 확인할 수 없음")
        title, label, venue = card
        start = somoim_start(label, today)
        if not title_rule.fullmatch(title) or not start:
            continue
        events.append({
            "id": f"somoim-{group_id}-{start:%Y%m%d%H%M}",
            "title": f"{organizer} · {title}",
            "organizer": organizer,
            "startsAt": start.isoformat(timespec="minutes"),
            "region": region,
            "district": district,
            "venue": venue.removeprefix(f"{region} {district} "),
            "format": "discussion",
            "note": note,
            "source": "소모임",
            "sourceUrl": f"{SOMOIM}/{group_id}",
            "registration": "unknown",
            "checkedAt": today.isoformat(),
            "method": "automatic",
        })
    return events

def collect_dok(html, month, checked):
    parser = DokCalendar()
    parser.feed(html)
    if parser.range_label != f"{month.year}년 {month.month}월":
        raise ValueError("독파민 달력에 요청한 월이 보이지 않음")
    events = []
    for card in parser.cards:
        match = DOK_TIME.fullmatch(card.get("date", ""))
        if not DOK_CARD.fullmatch(card["path"]) or not match or not card.get("title"):
            raise ValueError("독파민 일정 카드 형식 변경")
        card_month, day, hour, minute = map(int, match.groups())
        if card_month != month.month:
            raise ValueError("달력의 월과 일정 카드의 월이 다름")
        venue = card.get("venue", "").removeprefix("📍").strip()
        if not venue or card["title"] not in {"미라클 모닝", "퇴근 후 독서", "주말 정모"}:
            continue
        start = datetime(month.year, card_month, day, hour, minute, tzinfo=KST)
        events.append({
            "id": "dok-" + card["path"].split("/")[-1],
            "title": f"독파민 {card['title']}",
            "organizer": "독파민",
            "startsAt": start.isoformat(timespec="minutes"),
            "region": "서울" if venue in VENUES else "지역 확인",
            "district": VENUES.get(venue, ""),
            "venue": venue,
            "format": "discussion",
            "note": "각자 가져온 책을 1시간 함께 읽고 짧게 소개해요.",
            "source": "독파민",
            "sourceUrl": DOK + card["path"],
            "registration": "cancelled" if card["cancelled"] else "unknown",
            "checkedAt": checked,
            "method": "automatic",
        })
    return events


def read365_candidates(html, today):
    parser = ReadingEvents()
    parser.feed(html)
    if not parser.rows:
        raise ValueError("책 읽는 대한민국 일정 카드 형식 변경")
    candidates = {}
    for attrs in parser.rows:
        title = attrs.get("data-subject", "")
        url = attrs.get("data-href", "")
        end = attrs.get("data-end", "")
        if (not url.startswith(READ365 + "/monthly_book/") or end < today.isoformat()
                or not BOOKISH.search(title + " " + attrs.get("data-content", ""))):
            continue
        candidates[url] = {
            "title": title,
            "listedFrom": attrs.get("data-start", ""),
            "listedUntil": end,
            "venue": attrs.get("data-place", ""),
            "sourceUrl": url,
        }
    return len({row.get("data-href") for row in parser.rows}), list(candidates.values())


def valid_time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != KST.utcoffset(None):
        raise ValueError("일정은 한국 시간 오프셋(+09:00)이 필요함")
    return stamp


def merge(curated, collected, today):
    result = {}
    ids = set()
    for event in [*curated, *collected]:
        for key in ("id", "title", "organizer", "venue", "region", "source", "method", "note"):
            if not isinstance(event.get(key), str) or not event[key].strip():
                raise ValueError(f"필수 필드 누락: {key}")
        start = valid_time(event["startsAt"])
        if event.get("endsAt") and valid_time(event["endsAt"]) <= start:
            raise ValueError(f"종료 시각이 시작 시각 이전: {event['id']}")
        if event.get("opensAt") and valid_time(event["opensAt"]) > start:
            raise ValueError(f"접수 시작일이 행사 시작일 이후: {event['id']}")
        url = urlsplit(event["sourceUrl"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("원문 링크는 자격 증명 없는 HTTPS 주소만 허용")
        if event.get("backupUrl"):
            backup = urlsplit(event["backupUrl"])
            if backup.scheme != "https" or not backup.hostname or backup.username or backup.password:
                raise ValueError("공지 사본도 자격 증명 없는 HTTPS 주소만 허용")
        price = event.get("priceKrw")
        if price is not None and (type(price) is not int or price < 0):
            raise ValueError(f"잘못된 참가비: {event['id']}")
        if (event["format"] not in FORMATS or event["registration"] not in REGISTRATION
                or event["method"] not in {"automatic", "manual"}
                or date.fromisoformat(event["checkedAt"]) > today):
            raise ValueError(f"잘못된 형식 또는 확인일: {event['id']}")
        fingerprint = (url._replace(fragment="").geturl(), start)
        if fingerprint in result:
            continue
        if event["id"] in ids:
            raise ValueError(f"중복 일정 ID: {event['id']}")
        ids.add(event["id"])
        result[fingerprint] = event
    return sorted(
        result.values(),
        key=lambda event: (valid_time(event["startsAt"]), event["title"]),
    )


def write_snapshot(path, snapshot, javascript=False):
    body = json.dumps(snapshot, ensure_ascii=False, indent=2)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write((ASSIGNMENT + body + ";" if javascript else body) + "\n")
            file.flush()
            temp.chmod(0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def run(today, write, json_output, previous=None):
    policies = {}
    curated = json.loads((ROOT / "curated.json").read_text(encoding="utf-8"))
    month = today.replace(day=1)
    next_month = (month + timedelta(days=32)).replace(day=1)
    checked = today.isoformat()
    automatic = []
    for target in (month, next_month):
        url = f"{DOK}/meetings?view=month&date={target.isoformat()}"
        automatic.extend(collect_dok(public_fetch(url, policies), target, checked))
    if not automatic:
        raise ValueError("독파민 두 달 일정이 모두 비어 있음. 기존 카탈로그를 보존합니다.")
    group_reports = {}
    for group in SOMOIM_GROUPS:
        group_id, name, *_ = group
        try:
            group_events = collect_somoim(public_fetch(f"{SOMOIM}/{group_id}", policies), group, today)
            group_reports[name] = {"collected": len(group_events)}
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            group_events = [
                event for event in (previous or {}).get("events", [])
                if event["id"].startswith(f"somoim-{group_id}-")
            ]
            group_reports[name] = {"error": str(error), "retained": len(group_events)}
        automatic.extend(group_events)
    reviews = {}
    review_sources = (
        ("책 읽는 대한민국", READ365 + "/", lambda html: read365_candidates(html, today)),
        ("서울문화포털", SEOUL_CULTURE + "/culture/culture/cultureEvent/list.do?menuNo=200009",
         lambda html: seoul_candidates(html, SEOUL_CULTURE)),
        ("서울시 공공서비스예약", SEOUL_RESERVATION + "/web/search/selectPageListTotalSearch.do?"
         + urlencode({"h_search1": "독서"}), lambda html: seoul_candidates(html, SEOUL_RESERVATION)),
    )
    for name, url, parse in review_sources:
        try:
            scanned, candidates = parse(public_fetch(url, policies))
            reviews[name] = {"scanned": scanned, "candidates": candidates}
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            # Discovery-only sources cannot invalidate already verified event data.
            reviews[name] = {"error": str(error)}
    events = merge(curated, automatic, today)
    snapshot = {
        "updatedAt": checked,
        "collectedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "events": events,
    }
    if write:
        write_snapshot(ROOT / "events.js", snapshot, javascript=True)
    if json_output:
        write_snapshot(json_output, snapshot)
    return {
        "written": bool(write or json_output),
        "collectedAt": snapshot["collectedAt"],
        "published": len(events),
        "automatic": sum(event["method"] == "automatic" for event in events),
        "manual": sum(event["method"] == "manual" for event in events),
        "somoim": group_reports,
        "reviewSources": reviews,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--write", action="store_true", help="검증된 결과로 events.js를 교체")
    output.add_argument("--json-output", type=Path, help="검증된 결과를 JSON으로 저장")
    parser.add_argument("--previous", type=Path, help="일부 출처 장애 시 보존할 직전 게시 스냅샷")
    args = parser.parse_args()
    try:
        previous = json.loads(args.previous.read_text(encoding="utf-8")) if args.previous else None
        report = run(datetime.now(KST).date(), args.write, args.json_output, previous)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"수집 실패. 기존 일정을 보존했습니다. {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
