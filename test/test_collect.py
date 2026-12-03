import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.robotparser import RobotFileParser

import collect


TODAY = date(2026, 12, 3)
GROUP = collect.SOMOIM_GROUPS[0]
GROUP_URL = f"{collect.SOMOIM}/{GROUP[0]}"
DOK_EVENT = {
    "id": "dok-test", "title": "독파민 테스트 일정", "organizer": "독파민",
    "venue": "테스트 장소", "region": "서울", "source": "독파민",
    "method": "automatic", "note": "현장에서 각자 독서",
    "startsAt": "2026-12-05T11:00+09:00", "sourceUrl": collect.DOK + "/example",
    "format": "discussion", "registration": "unknown", "checkedAt": "2026-12-03",
}
SOMOIM_HTML = """
<h2>정모 일정 <span>2</span></h2>
<p>12/8(화)</p><h3>12월 모임 3</h3>
<p>12/8(화) 오후 7:30</p><p>부산 동래구 탱자나무</p><p>커피값 각출</p>
<p>내일</p><h3>12월 모임 4</h3>
<p>내일 오후 7:30</p><p>다른 장소</p>
<h2>모임 멤버</h2><h3>이 섹션은 수집 대상 밖</h3>
"""


class CollectTest(unittest.TestCase):
    def test_published_schedule_only_with_verified_date_and_venue(self):
        events = collect.collect_somoim(SOMOIM_HTML, GROUP, TODAY)
        self.assertEqual([(e["startsAt"], e["venue"], e["sourceUrl"]) for e in events],
                         [("2026-12-08T19:30+09:00", "탱자나무", GROUP_URL)])
        self.assertEqual(events[0]["registration"], "unknown")
        self.assertEqual(collect.somoim_start("1/2(토) 오전 12:00", date(2026, 12, 31)).isoformat(),
                         "2027-01-02T00:00:00+09:00")
        self.assertIsNone(collect.somoim_start("12/8(월) 오후 7:30", TODAY))
        invalid = SOMOIM_HTML.replace("<span>2</span>", "<span>5</span>")
        with self.assertRaises(ValueError):
            collect.collect_somoim(invalid, GROUP, TODAY)

    def test_robots_honors_the_specific_public_path_and_protected_path(self):
        policy = RobotFileParser()
        policy.parse(collect.robots_rules(
            "User-agent: *\nDisallow: /\nAllow: /public/\n# a comment\nDisallow: /public/members\n"
        ))
        self.assertTrue(policy.can_fetch(collect.USER_AGENT, "https://example.com/public/events"))
        self.assertFalse(policy.can_fetch(collect.USER_AGENT, "https://example.com/public/members"))
        self.assertFalse(policy.can_fetch(collect.USER_AGENT, "https://example.com/admin"))

    def test_seoul_search_returns_review_links_only(self):
        html = """<input name="sch_text" value="독서">
        <a title="자유 독서 모임" onclick="fnDetailPage('S261030183319504849'); return false;">모임</a>
        <a title="맘카페 독서 공간" onclick="fnDetailPage('S241128192225568372'); return false;">공간</a>"""
        scanned, candidates = collect.seoul_candidates(html, collect.SEOUL_RESERVATION)
        self.assertEqual(scanned, 2)
        self.assertEqual([event["title"] for event in candidates], ["자유 독서 모임"])
        self.assertNotIn("startsAt", candidates[0])

    def test_optional_failure_preserves_last_source_rows_but_core_failure_preserves_snapshot(self):
        previous = {"events": collect.collect_somoim(SOMOIM_HTML, GROUP, TODAY)}

        def fetch(url, _policies):
            if url.startswith(collect.DOK):
                return ""
            raise OSError("temporary upstream failure")

        with TemporaryDirectory() as directory:
            target = Path(directory) / "snapshot.json"
            with patch.object(collect, "public_fetch", side_effect=fetch), \
                    patch.object(collect, "collect_dok", return_value=[DOK_EVENT]):
                result = collect.run(TODAY, False, target, previous)
                self.assertEqual(result["somoim"][GROUP[1]]["retained"], 1)
                self.assertIn("error", result["reviewSources"]["책 읽는 대한민국"])
                original = target.read_text()
                self.assertIn(previous["events"][0], json.loads(original)["events"])
            with patch.object(collect, "public_fetch", side_effect=OSError("core failure")):
                with self.assertRaises(OSError):
                    collect.run(TODAY, False, target, previous)
                self.assertEqual(target.read_text(), original)
