# 같이읽기

읽던 책을 가져가는 국내 독서모임을 기간, 지역, 진행 방식으로 찾는다. 신청은 각 모임 원문에서 진행한다. [같이읽기 열기](https://gachi-reading-calendar.vercel.app)

## 로컬에서 열기

같은 폴더의 `index.html`을 브라우저에서 열면 된다. 로컬 서버를 쓰려면 이 폴더에서 실행한 뒤 `http://127.0.0.1:8766`으로 접속한다.

```sh
python3 -m http.server 8766 --bind 127.0.0.1
```

## 일정 갱신

[GitHub Actions](https://github.com/Product-Discovery-Org/gachi-reading/actions/workflows/refresh-calendar.yml)에 매일 09:17 수집과 12:17·15:17 보완 수집을 설정했다(한국 시간). 예약 실행은 그날 이미 게시된 파일이 있으면 건너뛴다. Actions 화면에서는 강제로 다시 수집할 수 있다. 검증을 통과한 일정은 `catalog` 브랜치의 `snapshot.json`에 게시한다. 해당 파일의 `refresh.event`·`refresh.runId`로 실행 유형과 GitHub 실행을 확인할 수 있다. Vercel은 같은 데이터를 읽어 첫 HTML에 일정 최대 9개를 렌더링한다.

독파민 수집 또는 전체 검증에 실패하면 직전 스냅샷을 계속 제공한다. 소모임의 한 그룹 수집에 실패하면 그 그룹의 직전 일정을 보존한다. 공고 검수용 출처의 오류는 Actions 요약에 기록한다. 데이터 요청이 실패하거나 로컬에서 열면 사이트에 포함된 `events.js`를 표시한다.

로컬 수집에는 Python 3.10 이상과 curl이 필요하다. 인수 없이 실행하면 수집 결과와 검수 후보를 출력한다. `--write`는 검증된 결과를 `events.js`에 저장하고, `--json-output`은 게시용 JSON을 생성한다.

```sh
python3 collect.py
python3 collect.py --write
python3 collect.py --json-output /tmp/reading-calendar.json
```

자동 수집 범위와 사람이 확인할 출처는 [수집 출처 목록](SOURCES.md)에 정리했다. 직접 확인한 회차는 `curated.json`에 추가한다.

자동 수집은 실행마다 각 출처의 robots.txt를 읽고 공개 일정의 날짜·장소·원문 링크를 사용한다. 원문이 그룹 공고인 경우 그곳에서 해당 회차를 고른다. 스냅샷 이후 접수 상태가 바뀔 수 있으며, 확인일이 이틀을 초과하면 화면이 접수 원문 확인을 표시한다.

표지 사진은 ImageGen으로 생성했다.
