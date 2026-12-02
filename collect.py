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
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser


ROOT = Path(__file__).resolve().parent
KST = timezone(timedelta(hours=9))
ASSIGNMENT = "globalThis.READING_CALENDAR = "
USER_AGENT = "ReadingCalendar/0.1"
DOK = "https://www.dokpamine.co.kr"
READ365 = "https://read365.kr"
BOOKISH = re.compile(r"침묵\s*독서|폰\s*[-–]?\s*프리\s*북클럽|리딩\s*파티|모각책|각자.{0,20}(?:책을|책 한 권).{0,20}읽")
DOK_CARD = re.compile(r"/meetings/[0-9a-f-]{36}")
DOK_TIME = re.compile(r"(\d{2})\.(\d{2})\s+\([월화수목금토일]\)\s+(\d{2}):(\d{2})")
VENUES = {"더 카페": "금천구", "유희제과": "금천구"}
FORMATS = {"silent", "optional", "discussion", "unknown"}
REGISTRATION = {"unknown", "open", "closed", "cancelled"}


def fetch(url):
    # curl uses the operating system trust store on macOS. No redirects are followed.
    result = subprocess.run(
        ["curl", "--silent", "--show-error", "--fail", "--proto", "=https",
         "--connect-timeout", "5", "--max-time", "12", "--max-filesize", "1048576",
         "--user-agent", USER_AGENT, url],
        capture_output=True, check=True,
    )
    return result.stdout.decode("utf-8")


def public_fetch(url, policies):
    parsed = urlsplit(url)
    origin = f"https://{parsed.netloc}"
    if parsed.scheme != "https" or origin not in {DOK, READ365}:
        raise ValueError("허용 목록에 없는 자동 수집 주소")
    if origin not in policies:
        policy = RobotFileParser(origin + "/robots.txt")
        rules = fetch(policy.url)
        if not re.search(r"^User-agent\s*:", rules, re.IGNORECASE | re.MULTILINE):
            raise ValueError("robots.txt를 읽을 수 없음")
        policy.parse(rules.splitlines())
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


def run(today, write, json_output):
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
    scanned, candidates = read365_candidates(public_fetch(READ365 + "/", policies), today)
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
        "read365Scanned": scanned,
        "reviewCandidates": candidates,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--write", action="store_true", help="검증된 결과로 events.js를 교체")
    output.add_argument("--json-output", type=Path, help="검증된 결과를 JSON으로 저장")
    args = parser.parse_args()
    try:
        report = run(datetime.now(KST).date(), args.write, args.json_output)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"수집 실패. 기존 일정을 보존했습니다. {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
