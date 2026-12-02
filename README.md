# 같이읽기

각자 고른 책을 현장에서 읽는 국내 침묵·자유 독서모임을 날짜, 지역, 대화 방식으로 찾는다. 신청은 각 모임의 원문에서 진행한다. [같이읽기 열기](https://gachi-reading-calendar.vercel.app)

## 로컬에서 열기

같은 폴더의 `index.html`을 브라우저에서 열면 된다. 로컬 서버를 쓰려면 이 폴더에서 실행한 뒤 `http://127.0.0.1:8766`으로 접속한다.

```sh
python3 -m http.server 8766 --bind 127.0.0.1
```

## 일정 갱신

[GitHub Actions](https://github.com/Product-Discovery-Org/gachi-reading/actions/workflows/refresh-calendar.yml)가 매일 오전 9시 17분(한국 시간)에 수집을 시작하도록 설정했다. Actions 화면에서 수동 실행도 할 수 있다. 검증을 통과한 일정은 `catalog` 브랜치의 `snapshot.json`에 게시되고, Vercel 사이트는 `/catalog.json`을 통해 같은 데이터를 읽는다. 수집이 실패하면 직전 스냅샷을 계속 제공한다. 데이터 요청이 실패하거나 로컬에서 열면 사이트에 포함된 `events.js`를 표시한다.

로컬 수집에는 Python 3.10 이상과 curl이 필요하다. 인수 없이 실행하면 수집 결과와 검수 후보를 출력한다. `--write`는 검증된 결과를 `events.js`에 저장하고, `--json-output`은 게시용 JSON을 생성한다.

```sh
python3 collect.py
python3 collect.py --write
python3 collect.py --json-output /tmp/reading-calendar.json
```

| 출처 | 처리 방식 |
|---|---|
| [독파민](https://www.dokpamine.co.kr/meetings?view=month) | 공개 월간 달력의 이번 달과 다음 달에서 독서 회차의 일시·장소·링크를 수집한다. 잔여석이나 참석 예정 인원은 복제하지 않는다. |
| [책 읽는 대한민국](https://read365.kr/) | 문화기관 공고에서 침묵 독서 관련 후보를 찾는다. 게시 기간과 행사 시각이 같은지 담당자 확인이 필요해 결과만 출력한다. |
| 당근·문토·Meetup·예스24·서울문화포털 | 직접 확인한 공고를 `curated.json`에서 관리한다. 회차가 변경되면 원문을 다시 확인하고 파일을 갱신한다. |

자동 수집은 실행마다 각 출처의 robots.txt를 읽고 공개 일정의 날짜·장소·원문 링크를 사용한다. 원문이 그룹 공고인 경우 그곳에서 해당 회차를 고른다. 스냅샷 이후 접수 상태가 바뀔 수 있으며, 확인일이 이틀을 초과하면 화면이 접수 원문 확인을 표시한다.

표지 사진은 ImageGen으로 생성했다.
