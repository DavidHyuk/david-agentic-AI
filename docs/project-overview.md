# 프로젝트 구조 개요 — david-agentic-ai

David Choi의 David 및 English Hermes profile을 버전 관리하는
리포지토리입니다. 이 저장소가 두 profile의 단일 진실 원천이며,
`bootstrap/stage.py`는 David profile을 `~/.hermes`로,
`stage_english_profile.py`는 tutor와 podcast skill을 함께 가진 English
profile을 `~/.hermes/profiles/english`로 동기화합니다.

2026년 12월 12일 Jun의 같은 유형 3문제 추천 기준으로 `pytest -q` 1,092개가 통과했습니다.

---

## Codex 사용량 제한 자동 복구

`scripts/codex_auto_resume.py`와 `bootstrap/install_codex_auto_resume.sh`는
Hermes staging과 별도로 설치하는 host 내부 수명주기 도구입니다.
`codex-auto-resume.service`가 Codex root session의 structured usage-limit
종료를 10초마다 감지하고, 서버 reset + 90초에 `codex exec resume --json`으로
같은 session의 작업을 재개합니다. structured quota window와 오류 메시지의
`try again at …` 현지 시각을 읽고, 해제 시각이 없을 때만 실패 + 5시간 + 90초를
사용합니다. 오류 발생 날짜를 기준으로 자정 넘김을 처리하며, parser 업그레이드는
기존 대기 예약의 시간을 같은 job ID로 정정합니다.
최초 설치 시 최근 24시간의 미해결 제한만 복구하며, 이후 감시는
서비스 downtime 중 추가된 실패도 처리합니다. 폴더·모델·reasoning effort·
마지막 실제 turn의 파일 접근 권한을 유지하고 unattended approval은 never로
설정합니다. 기존 `<SESSION_ID> HH:MM` 명령은 tmux sleep 대신 영속 예약을
저장합니다. `now`, `status`, `cancel`, `exclude` 명령을 지원합니다.

최대 3개 독립 systemd worker와 owner-only SQLite/JSONL state
(`~/.local/state/codex-auto-resume/`)를 사용합니다. watcher 재시작은 진행 중
worker를 종료하지 않고, 수동 새 turn은 대기 예약을 취소합니다. 새 quota 실패는
다시 예약하고 다른 실패는 자동 반복하지 않습니다. 시작·완료 event와 exit code로
실행을 검증하며 불명확한 crash는 `needs_review`로 남겨 중복 요청을 막습니다.
실행 직전에 원래 usage-limit 종료가 여전히 최신 상태인지 확인하며, 정상 완료·
수동 중단·이미 재개한 session은 자동 실행 및 수동 시간 예약 모두 거부합니다.
열린 TUI가 idle session의 writer를 소유하면 같은 local daemon에 `turn/start`를
전달하고 기존 rollout으로 완료를 확인합니다. active turn은 건드리지 않습니다.
같은 daemon에 연결된 기존 TUI는 재접속 없이 진행 메시지·도구 출력·최종 답변을
받습니다. 별도 앱이나 `--no-daemon` 소유자는 잠금을 해제해야 복구가 가능합니다.
이는 기존 Codex task 유지 도구이므로 Hermes profile/gateway/bot/cron 및
Observatory room을 추가하지 않습니다. 별도 user-facing Hermes workflow가 없으며,
운영 기록은 `codex-auto-resume status`와 systemd journal에서 확인합니다.
핵심 기술은 Python 표준 라이브러리, SQLite WAL, JSONL, systemd user service와
Unix WebSocket JSON-RPC입니다. 격리된 synthetic quota 종료와 2초 대기로 실제
Codex 도구의 파일 생성을 검증했고, writer 충돌 경로에서도 session 수는 1개였습니다.
추가 live TUI 검증에서 화면을 유지한 채 같은 RPC 경로의 진행·도구 결과·최종
답변이 표시되는 것을 각각 캡처하고 생성 파일을 확인했습니다.

## 전체 아키텍처

공유 DGX Spark provider는 qwen4-spark Docker 배포의 vLLM이 Qwen4-35B-A3B
FP8(DFlash2 추측 디코딩, 서버 최대 256K)을 :8003 admission proxy 뒤에서
서빙합니다. Hermes profile은 별도로 64K를 사용합니다. 이전 기본값이던
Qwen3.8 Flash-Next FP4-Local(Strata)와 GGUF llama.cpp는 복구 경로로
보존합니다. `local-model/eval/interactive_latency.py`와
`experiment_tracker.py`는 이 provider를 변경하지 않고 대화형 지연을 측정하고,
기존 MTP 결과를 통합한 로컬 HTML 및 선택적 Langfuse/LangSmith export를 만듭니다.
실제 도구 실행·메시지 전달까지 포함하는 측정은 아닙니다.
실험 도구이므로 새 Observatory room이나 cron을 추가하지 않습니다.
웹 캐릭터 대화는 동일한 Hermes session의 `/chat/stream`을 통해 부분 답변부터
보여 주며, 실패 시 자동 재실행 없이 기록을 확인하도록 안내합니다.
Langfuse Cloud 초기 설정과 실험 비교 방법은 `docs/langfuse-quickstart.md`에 있습니다.
2026-10-04 Cloud의 `david-agent-performance`에 6 experiments / 105 traces /
570 performance scores를 업로드하고 read API로 전량 조회를 확인했습니다.
David/English의 새 Hermes 대화는 `config/plugins/david-langfuse/` observer plugin이
Langfuse `production` 환경에 agent/LLM/tool spans와 제한된 질문·답변을 자동 기록합니다.
SDK background export를 사용하며, 실제 전달을 관측한 streaming 요청만 visible TTFT를
기록합니다. tool 본문·이미지·system prompt는 제외하고 native prefill/TPS를 추정하지 않습니다.
`bootstrap/stage_conversation_tracing.py`는 지정된 owning profile 하나만 변경합니다.

작업실 웹 대화는 기본 `빠른 답변`에서 캐릭터 지시, 현재 질문과 최근 3개
왕복(최대 6,000자)을 모델에 보내고 thinking과 도구를 끕니다. Jun의 질문별
제출 코드와 학습 근거는 최근 대화 뒤에 붙여 앞부분의 캐시를 재사용할 수 있습니다.
`전체 문맥 · 도구`를 선택하면 기존 추론·도구·HQ 프로젝트 검색을 쓸 수 있으며
Hermes는 전체 대화 기록을 계속 보관합니다. 기존 `leetcode-latency` plugin을
default profile에 설치하는 `bootstrap/stage_leetcode_latency.py`를 사용합니다.
적용 범위는 공유 로컬 Flash-Next를 사용하는 7개 작업실 웹 세션입니다.
같은 모델의 캐시 없는 비교에서 Jun의 첫 응답은 43.1초에서 3.0초,
Ellie의 첫 응답은 48.9초에서 1.5초로 줄었습니다. 각 작업실의 예제 질문
한 쌍씩 측정했습니다. [작업실 prefill 측정](benchmarks/office-chat-prefill-2026-11-22.md)
이전 Jun schema 축소 측정은 `local-model/eval/leetcode_latency.py`에 있습니다.
추가 4 experiments / 26 distinct traces /
154 scores의 Cloud read-back과 복제 Jun의 native TTFT 첫 질문 25.35초 / 후속
1.27초를 확인했습니다. 이 수치는 MTP OFF일 때의 과거 검증입니다.
전환 전 llama.cpp 구성은 MTP ON, 128K 슬롯 두 개, host prompt-cache 상한 12GiB였습니다.
20GiB 설정에서는 가용 메모리 5.9GiB가 admission 기준 6.45GiB 아래로 떨어졌습니다.
캐시 상한을 `--cache-ram 12288`로 낮춘 뒤 모델과 gateway를 복구하고 가용 메모리
35.7GiB를 관측했습니다. 상한을 낮추면 오래된 prefix가 더 일찍 제거될 수 있습니다.
공유 proxy가 memory/2슬롯/온도 대기를 관리하고85°C부터 CPUQuota200%,
90°C 이후1%로 실행량을 줄여 진행 중 연결/문맥을 보존합니다.92°C 중단은
제거했고 메모리/GPU 위험도 강제 종료 대신 새 요청 대기와 실행량 제한으로
처리합니다. watchdog은 추론/보호 중 gateway 재시작을 미룹니다. 실제 OOM,
하드웨어 보호 및 client timeout 무중단은 보장하지 않습니다. background
시작 기준75°C,10초 회복 조건과 기존 incident hold 수동 검토는 유지합니다.
David8개/English5개 cron 및 ClawGram timer를 점검했고 모델/세 gateway
PID를 유지해 정책을 적용했습니다. 전체 David691개, ClawGram347 passed/
2 skipped입니다.20GiB 전체 cache/장기 냉각/재부팅 검증은 미완료입니다.
종료 당시4GiB였고24GiB는 시작 전이었으며 이전 OOM과 온도를 구분합니다.
`docs/benchmarks/jun-cache20-cooperative-2026-10-04.md`를 참고하세요.
복구 관련 Cloud5 experiments/40 traces/235 scores의 ID·값·정책 metadata를
read-back 확인했으며 이전 전송은 중복하지 않았습니다.
이전 검증에서는 provider 128K × 2와 agent 64K를 유지한 채 MTP ON으로
Q8_0 shared head/draft 2, host prompt cache 4GiB, available stop 20GiB를
적용했습니다. 당시 available <32GiB/free <4GiB 및 지속 GPU thermal stop은
유지하며 ClawGram 사진 진입은 별도 24/8GiB입니다. 동일 feature build의
완료된 hint는 26.60→32.75 TPS, 긴 코드 검토는 25.21→29.49 TPS였고
cold TTFT는 조금 늘었습니다. 새 3 experiments / 20 traces / 120 scores의
Cloud read-back을 확인했습니다. 별도 native Hermes 검증은 첫 질문
27.80초 / 후속 2.43초이며 입력이 달라 이전 검증과 matched 비교하지 않습니다.
당시 전체681개 테스트가 통과했습니다. cache/guard 예산을 experiment metadata로
보존하며 품질·열·동시성·출력 길이 한계는
`docs/benchmarks/jun-mtp-2026-10-04.md`에 있습니다.
결과와 메모리 보호 중단·복구는 `docs/benchmarks/jun-latency-2026-10-04.md`에 있습니다.
별도 specialist 및 ClawGram profile에는 자동 배포하지 않습니다. LangGraph state의
Studio snapshot 경로와 Graph/Sessions 조회는 `docs/agent-observability.md`를 따릅니다.

```
DGX Spark (128GB 통합 메모리)
  └── admission proxy :8003 → qwen4-spark Docker vLLM :18080
        └── Qwen4-35B-A3B FP8 (서버 최대 256K, agent 64K, DFlash2 추측 디코딩)
                │
                ├── David Hermes gateway ── David Telegram bot
                │     ├── dedicated paper group: Tue/Fri top-three papers digest
                │     ├── dedicated interview group: Staff / MLE drill
                │     ├── dedicated system-design group: architecture coach
                │     ├── dedicated LeetCode group: coding coach
                │     ├── private chat: combined weekly review
                │     └── Chromium CDP :19222
                │
                └── English Hermes gateway ── English Telegram bot
                      ├── tutor feedback / SRS
                      └── Morning Echo group: saved watch history and captions; automation paused

arXiv / Hugging Face
        │
        └── papers_ingest.py ── SQLite ── daily systemd timer

KakaoTalk Channel
        │
        └── Open Builder → Tailscale Funnel HTTPS :10000 → kakao_webhook.py → ~/english-lessons/

Tailscale browser → Hermes HQ :8788 (tailnet IP + loopback)
        ├── read-only sessions / schedules / memory / logs
        ├── study workbenches → coach feedback / SRS / notes / reading list
        ├── Morning Echo → watched links / source date / collection status
        └── HQ mission → Kanban graph → specialist workers → HQ synthesis
```

HQ의 기존 대화 참고 기능에 선택적 ChatGPT export archive가 추가됩니다.
`scripts/chatgpt_archive.py`는 재사용한 임시 데스크톱 runtime에서 별도의
ChatGPT Chromium profile을 열고 SSH 터널 `18781`로 직접 로그인을 받습니다.
기본 `login`은 내보내기 없이 로그인 화면을 열며, `sync-sidebar`로 관찰한 제목과
링크를 검색하고 `read-browser <id>`로 선택한 대화의 화면 본문을 저장합니다.
사이드바와 렌더링된 본문은 부분 관찰이며 전체 계정 백업으로 표시하지 않습니다.
`login --request-export`는 화면에서 내보내기를 한 번 요청하며, 실제 ZIP을
가져오면 SQLite export 검색을 우선합니다. 이메일 접근은 연결하지 않습니다. 개인 컴퓨터의
새 로컬 터미널에서 터널을 실행해야 하며 DGX SSH 셸에서 실행하면 맥북의
`localhost`에 연결되지 않습니다. 상태·대화 수는 기존 HQ 작업실에 표시하고,
실제 대화는 명시적 검색·선택 요청에서만 읽습니다. `~/.hermes/data/chatgpt/`
아래 owner-only browser/download/SQLite 및 sidebar index/개별 본문 cache를 보관하며 기존 YouTube 계정과
분리합니다. 새 agent/skill/room/profile/bot/cron 없이 David/HQ의 참고 자료
연결 도구로 유지합니다.

실제 로그인 후 Export 확인 시 ChatGPT가 추가 앱/이메일 인증으로 이동할 수
있습니다. HQ는 `awaiting_verification`을 표시하며 이를 요청 접수로 간주하지
않습니다. 앱 승인 오류가 나면 원격 화면의 **Try with email**에서 본인이 코드를
입력합니다. responsive 화면의 숨겨진 profile 버튼을 제외하고, 현재 Export
버튼의 accessible name을 인식하여 설정 화면 변경에도 대응합니다.
이메일 인증 후에도 인증 화면이 반복되면 `verification_loop` 상태로 멈추며,
이미 로그인한 일반 대화 화면은 추가 인증 없이 읽을 수 있습니다. 최신 메시지
DOM과 이전 DOM을 지원하고 저장 전 선택한 대화 ID를 재검증합니다.
기존 전체 사이드바 제목·링크 290개 관찰 후, 현재 본문 수집 범위는 사용자가
지정한 **Silicon Valley Career 2027** 프로젝트로 좁혔습니다. `sync-project`는
프로젝트 main 목록의 같은 project-ID 링크만 기록하며 `read-project`는 해당
9개 대화의 본문만 수집하고, 기존 scroll 관찰 완료 cache를 재수집하지 않습니다.
현재 메시지 116개를 로컬에 저장했고, 전체 계정 또는 모든 turn의 완료를 뜻하지 않습니다.

선택 프로젝트의 `chatgpt-project-sync`와 연결 알림은 일시 중지 상태입니다.
아카이브와 벡터 색인은 보관하며, 스케줄을 재개하면 매일 03:17 LA에 갱신합니다.
`chatgpt_project_sync.sh` → `chatgpt_archive.py sync-daily`가 기존 로그인 profile로
임시 브라우저만 실행하고 프로젝트 목록·본문·벡터 색인을 함께 준비한 뒤 게시합니다.
Hermes `--no-agent` script cron + local delivery로 LLM과 Telegram 알림을 사용하지
않고, 새 profile·bot·room을 만들지 않습니다. 기존 HQ에서 일정·마지막 시도/성공을
보여줍니다. 성공은 LA 날짜로 중복 방지하며 browser/read/index lock과 25분 실행
제한을 둡니다. 겹치는 원문으로 연속성을 검증한 부분 관찰만 병합하며 수집·embedding·
게시 실패에는 기존 cache/index를 보존합니다. cron script timeout은 1800초입니다.
ChatGPT 화면이 추가한 빈 줄은 연속성 비교에서만 허용합니다. 저장된 원문·
코드 들여쓰기·수평 공백·문자열 내부 공백은 그대로 유지하고, 실제 본문 변경은
겹침으로 인정하지 않습니다. 따라서 화면의 빈 줄 변화로 전체 동기화를 중단하지 않습니다.

`scripts/chatgpt_rag.py`는 이 프로젝트 manifest와 각 cache의 URL·ID·role을
검증한 뒤 실제 tokenizer offset 기준으로 254개 검색 구간을 만들었습니다.
pinned `intfloat/multilingual-e5-small`을 CPU에서 실행하여 한국어·영어
384차원 벡터를 생성하고 owner-only `project-rag.db`를 원자적으로 교체합니다.
cosine 검색과 의미 있는 literal term의 reciprocal ranks를 결합합니다.
본문은 embedding API로 보내지 않으며 별도 vector 서버나 model service를
추가하지 않습니다. optional 환경은 `~/.hermes/venvs/chatgpt-rag`, 의존성 선언은
`bootstrap/requirements-chatgpt-rag.txt`입니다. 색인 후에는 브라우저 없이 조회됩니다.
source fingerprint가 달라지거나 프로젝트가 바뀌면 검색·원문 조회를 막아
재색인하도록 하고, 실패한 build는 이전 snapshot을 보존합니다.

기존 David/HQ agent가 `search` → `read --neighbors` → 근거 평가 및 최대 3회
질문 재작성/세분화/원문 언어 검색 → 출처 링크 답변을 수행하도록 연결했습니다.
과거 user 사실과 assistant 조언을 구분하며 근거가 없으면 확인되지 않은 내용을
만들지 않습니다. 기존 HQ에는 프로젝트명과 준비 상태·대화/메시지/구간 수만
표시합니다. 새 room/profile/bot/cron 없이 기존 참고 자료 기능을 확장합니다.

로그인 터널은 `-F /dev/null`과 실제 DGX 주소(`david@10.0.0.50`)를 사용하여
기존 `ssh dgx`의 기본 `8501` forwarding 충돌을 피합니다.
`ClearAllForwardings=yes`는 명령줄 `-L`도 제거하므로 로그인 터널에 사용하지
않습니다. 이 옵션은 별도 터널 없이 쿠키를 전달하는 SSH 명령에만 유지합니다.
SSH 터널은 원격 화면을 보는 동안만 유지하면 됩니다. 종료해도 서버의 저장
데이터는 남으며, live 본문 조회에는 제한 시간 내의 DGX browser가 필요합니다.
DGX 모니터 연결이나 Google 계정 로그인은 이 경로의 필수 조건이 아닙니다.

---

## 디렉터리 구조

```
David-Agent/
├── config/                    # 에이전트 핵심 설정
│   ├── soul/
│   │   └── SOUL.md            # 에이전트 인격(Identity) 정의
│   ├── memory/
│   │   ├── USER.md            # David에 대한 고정 프로필 (≤1375자)
│   │   └── MEMORY.md          # 런타임 장기 기억 시드 (≤2200자)
│   ├── config.fragment.yaml       # 기본 설정 (Qwen4-35B-A3B FP8)
│   ├── config.fragment.qwen36.yaml  # Qwen3.6 FP8 설정
│   └── config.fragment.minimax.yaml # MiniMax-M2.7 설정
│
├── skills/                    # David profile 스킬 3개
│   ├── research/
│   │   └── papers-digest/     # LLM/LVM 논문 소화
│   ├── career/
│   │   └── interview-prep/    # MLE 드릴 + Coding / System Design Coach
│   │       └── references/    # 커리큘럼 + 질문 은행 + 코치·회사별 전략
│   └── productivity/
│       └── calendar-assistant/ # 비활성; 추후 Google 캘린더 브리핑
│
├── profiles/                  # 격리된 English + headless 전문 에이전트 identity
│   ├── english/               # 영어 전용 Telegram profile
│   ├── papers/                # 논문·연구 worker SOUL
│   ├── interview/             # MLE interview worker SOUL
│   ├── coding/                # coding worker SOUL
│   ├── design/                # system-design worker SOUL
│   └── specialists.yaml       # 역할 설명과 허용 skill 매핑
│
├── scripts/                   # 스킬이 호출하는 Python 헬퍼 (→ ~/.hermes/scripts/)
│   ├── papers_ingest.py       # arXiv/HF 메타데이터 수집·중복 병합·실행 이력
│   ├── papers_digest.py       # 새 논문 카탈로그 읽기 전용 조회
│   ├── pokemon_card_benchmark.py # 기존 Vision API의 해상도별 수동 평가
│   ├── interview_progress.py  # 학습 자료 렌더링·힌트·진도·적응형 복습·주간 통계
│   ├── leetcode_sync.py       # owner-only 세션 연결 + 읽기 전용 풀이 이력 snapshot
│   ├── leetcode_review.py     # 실제 코드·학습 근거 기반 Jun 풀이 요약 cache
│   ├── leetcode_refresh.sh    # 기존 06:35 cron의 source sync + 요약 준비
│   ├── account_login.py # 작업실별 계정 상태·기존 로그인 helper 실행·카카오 설정 복사
│   ├── leetcode_browser_login.py # Jun 버튼으로 원격 로그인·실제 제출 코드 자동 갱신
│   ├── interview_trends.py    # HN·GitHub·논문 실시간 인터뷰 트렌드 수집
│   ├── kakao_webhook.py       # Kakao 채널 피드백 수신·발신자 allowlist·로컬 큐
│   ├── kakao_tunnel_url.py    # 현재 터널·고정 HTTPS 주소 검증과 비밀 스킬 URL 원자 갱신
│   ├── english_intake.py      # 새 레슨 탐지 + 이번 주 세션 조회 + 처리 상태 관리
│   ├── english_srs.py         # Leitner SRS 덱 (추가/리뷰/통계/취약 카드)
│   ├── export_youtube_cookies.py # MacBook에서 YouTube 쿠키만 내보내기
│   ├── youtube_history.py     # SSH 쿠키 연결 + headless 시청 기록 수집
│   ├── youtube_browser_login.py # SSH 터널로 DGX Chromium 직접 로그인
│   ├── chatgpt_archive.py     # ChatGPT 직접 로그인·내보내기·로컬 대화 검색
│   ├── chatgpt_project_sync.sh # 선택 프로젝트 일일 수집·원자적 RAG 갱신
│   ├── chatgpt_rag.py         # 선택 프로젝트 CPU 임베딩·벡터 검색·인용 원문
│   ├── english_podcast.py     # 선택한 영상 대본·긴 문장 연습 / 요청 시 채널 대본
│   ├── agenda.py              # 캘린더 이벤트 포맷팅 + 충돌 감지
│   ├── cron_health.py         # cron tick lock / jobs.json 건강 검사 (+ 선택적 gateway restart)
│   ├── connection_health.py   # 외부 연결 장애·복구 → Hermes Telegram 홈 알림, HQ 상태
│   ├── reward_system.py       # 실제 완료 증거 → Career Cash·연속 달성·가상 오퍼
│   ├── observatory.py         # 기록·학습·Kanban orchestration API + 관제실
│   └── wait_for_vllm.py       # gateway 시작 전 /v1/models readiness gate
│
├── .codex/                    # Codex 훅 (Stop 후 테스트·자동 git commit/push)
│   ├── hooks.json
│   ├── hooks/auto_git_commit.py # Codex-owned 구현 (Cursor도 재사용)
│   └── hooks/README.md
├── .cursor/                   # Cursor IDE 훅 (동일 구현 공유)
│   └── hooks.json             # `.codex/hooks/auto_git_commit.py` 위임
│
├── cron/
│   └── jobs.yaml              # 9개 Telegram 알림 + LeetCode 무전송 동기화 스케줄
│
├── bootstrap/                 # 설치 및 동기화 자동화
│   ├── install.sh             # 원클릭 설치 (Hermes + 설정 + 모델)
│   ├── install_papers_service.sh # 논문 수집 user service/timer 설치
│   ├── hermes-papers-ingest.{service,timer}
│   ├── install_cron_watchdog.sh # cron 정지 자동 복구 설치
│   ├── hermes-cron-watchdog.{service,timer}
│   ├── hermes-gateway-cron-recovery.conf # gateway 종료 45초 상한
│   ├── stage_english_profile.py # profile → ~/.hermes/profiles/english
│   ├── stage_specialist_profiles.py # headless 전문 profile staging
│   ├── install_youtube_history.sh # SSH/cron 공용 Playwright venv 설치
│   ├── install_youtube_history_desktop.py # sudo 없는 임시 DGX 로그인 화면 설치
│   ├── install_english_bot.sh # English Telegram bot gateway 설치
│   ├── hermes-english-podcast-sync.{service,timer} # 과거 대본 timer (자동 실행 중단)
│   ├── install_observatory.sh # 관제실 UI staging + Tailscale IP 전용 서비스
│   ├── hermes-gateway-english-vllm.conf # 모델 readiness + 종료 제한
│   ├── stage.py               # repo → ~/.hermes 멱등 동기화
│   └── register_cron.py       # jobs.yaml → hermes cron 등록
│
├── apps/
│   └── glass/                 # MemoMind One 렌즈 복습·대화와 학습 화면 유지, 스마트폰 연결 설정과 선택형 IMU 진단
│                              # 커스텀 플러그인 영어 복습·자동 청취 회화. Hi Memo OpenClaw 연동은 보류
│
├── local-model/               # 로컬 LLM 서버 관리
│   ├── eval/                  # 합성 에이전트 과제·블라인드 평가·속도 측정
│   │   └── requirements-pokemon.txt # 격리된 카드 Vision 평가 의존성
│   ├── setup_vllm.sh          # 격리된 CUDA 호환 vLLM 환경 생성
│   ├── model_preflight.py     # 체크포인트 양자화·컨텍스트 사전검사
│   ├── run_flash_next_nvfp4.py # 복구용 FP4-Local Strata 서버 실행 (레거시)
│   ├── flash-next-nvfp4*.conf # 복구용 모델·admission 호환 systemd drop-in
│   ├── run_flash_next.sh      # 복구용 4비트 GGUF llama.cpp 실행 (이전 기본)
│   ├── run_model.sh           # 레거시 vLLM 서버 실행 (qwen/qwen-hybrid/qwen36/minimax)
│   ├── install_service.sh     # hermes-vllm user 서비스 + gateway readiness 설치
│   ├── hermes-gateway-vllm.conf # gateway → vLLM 의존성/readiness drop-in
│   ├── restart_service.sh     # vLLM 서비스 재시작 및 API 준비 대기
│
├── browser/                   # Built-in Browser 런타임 + living-office 관제실 UI
│   ├── observatory/          # anime living office·검색·기록·리플레이·workbench
│   ├── setup_browser.sh       # agent-browser 고정 설치 + user service 설치
│   ├── hermes-browser.service # localhost-only Chromium CDP
│   └── browser_smoke.py       # 탐색·클릭·DOM·snapshot E2E 검사
│
├── mcp/                       # 외부 서비스 MCP 통합
│   ├── google-calendar.yaml   # 비활성; 공식 Calendar MCP 읽기 전용 템플릿
│   ├── setup_google_calendar.py # OAuth client 설정 + 권한 고정
│   └── calendar_smoke.py      # MCP discovery + Hermes E2E 검사
│
├── models/                    # 로컬 모델 가중치 저장소 (gitignore됨)
│   ├── Qwen/                  # Qwen 계열 모델
│   └── MiniMax/               # MiniMax-M2.7 모델
│
├── tests/                     # pytest suite
│   ├── conftest.py
│   ├── test_benchmark_agents.py # 이전 평가 데이터·요청/도구/블라인드 검증
│   ├── test_agent_suite_v2.py # 120개 합성 사례와 네 버킷 검증
│   ├── test_benchmark_suite_v2.py # 로컬 API runner·점수·resume·paired 요약
│   ├── test_papers_ingest.py
│   ├── test_papers_digest.py
│   ├── test_papers_service.py
│   ├── test_interview_progress.py # 커리큘럼·적응형 설계 인터뷰·solution gate·리포트·staged CLI
│   ├── test_interview_trends.py  # 트렌드 수집 (normalization, ranking, cache, network stub)
│   ├── test_english_intake.py
│   ├── test_english_srs.py
│   ├── test_youtube_history.py # 날짜/채널 선택·SSH 쿠키 연결·미연결 SILENT
│   ├── test_youtube_browser_login.py # localhost 화면·로그인 감지·독립 sync·종료
│   ├── test_youtube_history_desktop_install.py # Ubuntu 패키지 경로·SHA256 검증
│   ├── test_export_youtube_cookies.py # YouTube-only export/import 검증
│   ├── test_english_podcast.py # 자막·일일 배정·시청 영상 긴 문장 추출
│   ├── test_english_podcast_service.py # 과거 대본 timer 유지/중단 검증
│   ├── test_agenda.py
│   ├── test_skills.py         # 스킬 frontmatter 스키마 검증
│   ├── test_cron_jobs.py      # cron 스키마 검증
│   ├── test_cron_health.py    # cron tick lock / jobs.json 건강 검사
│   ├── test_cron_watchdog.py  # 자동 복구 systemd wiring 검증
│   ├── test_observatory.py    # 기록 조회·HTTP 경계·학습 저장·중복/동시 쓰기
│   ├── test_auto_git_commit.py # stop 훅 안전 필터·커밋 메시지 검증
│   ├── test_stage.py          # stage.py 멱등성 검증
│   └── test_stage_specialist_profiles.py # 전문 profile 격리·재현성
│
└── docs/
    └── benchmarks/           # 모델별 에이전트 과제 비교·해석·한계
    ├── dev-history.md         # 버전 이력
    ├── project-overview.md    # 이 문서
    └── study/
        ├── hermes-agent-memory-and-context.md # Hermes memory/context 학습 노트
        └── hermes-profiles-vs-subagents.md # 지속형 profile과 sub-agent 설계
```

---

## 주요 컴포넌트 설명

### 1. `config/soul/SOUL.md` — 에이전트의 인격
Hermes가 어떤 존재인지, 어떻게 행동해야 하는지를 정의합니다.
David를 아는 장기 파트너로서 선제적이고(proactive), 고밀도 정보 전달을, 인터뷰 준비와 항상 연결합니다.

### 2. `config/memory/` — 장기 기억 시드
- **USER.md**: David의 고정 프로필 (직군, 목표, 커뮤니케이션 스타일)
- **MEMORY.md**: 기술 환경, 설치된 스킬, 엔드포인트, 데이터 경로 등 런타임 참조 정보

두 파일은 Hermes의 캐릭터 크기 제한 안에서 가장 중요한 사실을 압축해서 담습니다.
`stage.py` 는 기존 메모리가 있으면 덮어쓰지 않아서, Hermes가 대화하며 쌓은 기억이 재설치 시에도 보존됩니다.

### 3. profile별 절차적 스킬
각 스킬은 `SKILL.md` 하나로 구성된 선언형 절차서입니다. 언제 쓰는지, 무엇을 입력받는지, 어떤 순서로 실행하는지, 어떤 포맷으로 출력하는지를 명시합니다.

| 스킬 | 카테고리 | 핵심 기능 |
|------|----------|-----------|
| `papers-digest` | research | 새 논문 카탈로그에서 LLM/LVM 후보를 뽑아 인터뷰 관련성과 항목별 원문 링크 제공 |
| `interview-prep` | career | 매일 180분 이직 준비 + 월/수/금 Staff MLE 드릴 + 화/목/토 Core 코딩 + 일요일 설계 인터뷰 |
| `english-practice` | English profile / learning | 저장된 레슨 녹음·교정 파일·SRS 카드. 자동 코칭 일시 중지 |
| `english-podcast-coach` | English profile / learning | 저장된 YouTube 시청 기록과 대본 연습. 정기 알림 일시 중지 |
| `calendar-assistant` | productivity | **비활성/보존** — 추후 Google Calendar 브리핑 |

새 agent형 기능은 audience·credential·privacy·identity/memory·model/tool
configuration·failure lifecycle을 실제로 분리해야 하는 근거가 없으면 가장 잘
맞는 기존 profile의 별도 skill과 state path로 추가합니다. 기능 이름만 분리하기
위해 새 gateway나 Telegram bot token을 만들지 않는 것이 기본 정책입니다.
Chat destination은 별도로 판단합니다. 반복 콘텐츠가 상호작용형 대화를 묻거나
history/search·알림 제어의 이점이 있으면 같은 bot을 별도 Telegram group에
연결하고, 전용 chat ID가 없을 때 기본 채팅으로 조용히 fallback하지 않습니다.

### 4. `scripts/` — 결정론적 데이터 레이어
스킬이 직접 DB 쿼리나 파일 파싱을 하지 않고, 헬퍼 스크립트를 CLI로 호출합니다.
스크립트는 repo-relative import 없이 standalone으로 유지돼 `~/.hermes/scripts/`에서 독립 실행됩니다.
모든 agent 지침과 skill 예시는 호스트에 실제 존재하는 `python3` 실행 파일을
명시하며, 설치되지 않은 `python` alias를 탐색하거나 재시도하지 않습니다.

| 스크립트 | 역할 |
|----------|------|
| `papers_ingest.py` | arXiv 4개 카테고리 + HF Daily Papers 메타데이터 수집, source/run provenance 저장 |
| `papers_digest.py` | SQLite 카탈로그 읽기 전용 조회 → 추천/최신/인기 digest |
| `interview_progress.py` | 코딩 커리큘럼 + 적응형 설계 인터뷰 선택/단계 gate/답변·평가 저장/주간 통계 |
| `leetcode_sync.py` | 로컬 브라우저 로그인·숨김 세션 입력·검증, 선택적 세션 복구, owner-only Accepted 코드와 Min Stack 이후 문제별 Ask Leet 대화 갱신 |
| `leetcode_review.py` | Accepted 코드와 기록된 배움으로 접근법·정답·복잡도·복습 힌트·경계 조건 및 그대로 말할 영어 면접 스크립트·한글 뜻을 붙인 암기 표현을 사전 요약. loopback 모델 background admission 사용, 근거 fingerprint로 변경 감지, owner-only 원자 저장, `list`는 cache만 조회 |
| `leetcode_refresh.sh` | 기존 06:35 LeetCode 유지보수 cron에서 Accepted 코드와 Ask Leet 대화를 갱신하고 요약 준비. 기존 coding room·소유 profile 사용 |
| `account_login.py` | Jun/HQ ChatGPT·Rina Google/YouTube 계정 재연결을 기존 helper와 bounded transient unit으로 시작·재사용·종료. 서비스별 준비 상태만 노출하고 Ellie의 카카오 스킬 URL은 명시적 복사 요청에만 반환 |
| `leetcode_browser_login.py` | 기존 임시 desktop runtime과 Jun 재연결 버튼을 사용. bounded transient user unit으로 실행하고 대시보드가 loopback noVNC :18782 화면·WebSocket을 중계. 15분 로그인 제한·별도 임시 profile·계정 검증 후 세션 저장, desktop 종료 후 실제 코드·요약 갱신 |
| `interview_trends.py` | HN·GitHub·논문 DB에서 실시간 인터뷰 트렌드 수집·캐시 |
| `english_intake.py` | 새 레슨 탐지, Telegram 파일 저장, 이번 주 세션 조회, 처리 상태 관리 |
| `kakao_tunnel_url.py` | 재부팅·자동 복구 시 현재 systemd invocation의 임시 주소만 검증하고 비밀 URL을 갱신. --public-origin 설치는 고정 HTTPS 주소를 검증·기억하고 임시 터널 비활성화. Tailscale은 공개 DoH DNS·실제 외부 ingress·TLS를 검증해 내부 MagicDNS 성공을 공개 연결로 오인하지 않음. 카카오 등록·배포는 관리자센터에서 별도 확인 |
| `english_srs.py` | Leitner SRS 덱 (카드 추가/리뷰/통계/취약 카드 랭킹). note는 한국어 부연설명, 선택 note_en은 영어 참고이며 add --note-en으로 저장 |
| `english_podcast.py` | 시청 영상의 대본 긴 문장 추출과 요청 시 채널 대본 준비 |
| `youtube_history.py` | SSH stdin 쿠키 연결, GUI 없는 headless 시청 기록 수집, 18시 링크 메시지 |
| `youtube_browser_login.py` | DGX Chromium 직접 로그인, 임시 localhost noVNC, 연결과 재실행 검증 |
| `chatgpt_archive.py` | ChatGPT 로그인·선택 프로젝트 목록/본문 관찰·공식 export import |
| `chatgpt_project_sync.sh` | 기존 로그인으로 선택 프로젝트 일일 수집·RAG 갱신, 같은 날 중복 실행 방지 |
| `chatgpt_rag.py` | 프로젝트 범위 검증·token chunk·CPU E5 embedding·로컬 hybrid retrieval·출처 조회 |
| `export_youtube_cookies.py` | MacBook 브라우저에서 live YouTube 쿠키만 private 파일로 내보내기 |
| `agenda.py` | 캘린더 이벤트 포맷팅 + 충돌·여유 슬롯 감지 |
| `cron_health.py` | cron tick lock·stale·마지막 실행 실패와 David Observatory API 응답 정지 감지, profile별 단발 재시도와 gateway 복구 |
| `connection_health.py` | ChatGPT 동기화/계정·YouTube 계정/기록·LeetCode private code·카카오 공개 수신·외부 자료 cron 장애/복구 감지. 기존 Hermes Telegram 홈 알림, 장애 중복 방지·전송 재시도, HQ 안전 상태·최근 기록 |
| `reward_system.py` | 코딩·설계·영어 SRS·논문 완료 증거를 멱등 Career Cash ledger와 일일/주간 미션으로 변환 |
| `wait_for_vllm.py` | 지정한 served model이 `/v1/models`에 나타날 때까지 gateway 시작 대기 |

### 5. `cron/jobs.yaml` — 선언형 스케줄
Telegram 알림과 로컬 동기화를 YAML에서 설정합니다. 영어 알림 5개는 일시 중지 상태입니다.
Calendar 연동을 재개할 때까지 `morning-brief`는 등록하지 않습니다.

| 잡 | 시간 | 내용 |
|----|------|------|
| `papers-digest` | 08:50 화/금 | 전용 Telegram 논문 그룹: 가장 핫한 LLM/LVM 논문 3편 |
| `chatgpt-project-sync` | 일시 중지 (재개 시 매일 03:17 LA) | 전송 없음: Silicon Valley Career 2027 아카이브·로컬 RAG 갱신 |
| `leetcode-company-import` | 15분마다 | Jun의 로컬 Chrome Export 확인과 실제 등록·갱신 알림 |
| `interview-prep` | 매일 07:00 LA | Interview 그룹과 Practice Room: 180분 이직 계획. 월/수/금 Staff MLE 드릴 포함 |
| `coding-coach` | 12:10 화/목/토 | 전용 LeetCode 그룹: 35분 Core·DP 과제, 묶음 2개 완료 후 기업 기출 진단, 격주 토요일 Core 진단 |
| `leetcode-history-sync` | 매일 06:35 | 전송 없음: 읽기 전용 Accepted 풀이 이력·Ask Leet 대화 갱신 및 요약 준비 |
| `system-design-coach` | 12:15 일요일 | 전용 System Design 그룹: 주 1회 45분 General/ML/Agent 인터뷰 |
| `career-rewards-daily` | 매일 21:25 | David bot: 새 Career Cash가 있을 때만 잔액·연속 달성·주간 진척 요약 |
| `weekly-review` | 18:05 일요일 | David bot: 코딩 진단과 설계 피드백, 다음 주 연습 및 지원 단계 |

영어 팟캐스트 평일·주말 알림과 튜터 intake·SRS·주간 복습을 일시 중지했습니다.
기존 English profile과 Telegram 목적지, 학습 기록은 보존합니다. 카카오 수신
서비스는 중지 상태이며 watchdog은 정지된 카카오·YouTube 연동의 장애 알림을 생략합니다.

매일 코딩 75분, MLE 면접 65분, 지원·네트워킹 40분을 배정합니다. Practice Room
**Today’s Plan**에는 활동 이름과 시간만 먼저 표시하고, 세부 지시·연습 자료·노트는
펼쳐서 봅니다. 계획은 기존 David 프로필의 `interview-prep` 일정과 방문 기록에 연결됩니다. Jun의
처음 보는 Medium은 12월 5일부터 격주 토요일에 진행 가능한 문제가 있을 때 배정합니다.
유형을 숨기고 35분 독립 풀이와 영어 설명을 연습합니다. 최근 10회 결과가 Practice Room과
일요일 운영 요약에 표시되며 과제 생성은 학습 완료로 집계하지 않습니다.

`interview-prep`은 회사별 코딩 준비 질문에
`references/company-coding-strategy.md`를 읽습니다. OpenAI/Anthropic의 공식
채용 안내와 공개 지원자 경험을 서로 다른 근거 수준으로 다룹니다. Practical Coding은
별도의 60분 구현 연습 트랙이며, 기존 코딩 cron은 LeetCode Core를 계속 운영합니다.

논문 수집은 Hermes cron이 아니라 별도 `hermes-papers-ingest.timer`가 매일
08:00에 수행합니다. 따라서 모델이나 gateway가 일시적으로 내려가도
메타데이터 수집은 독립적으로 실행되며, 08:50 digest는 완성된 카탈로그만
읽습니다.

주제별 전송 대상은 저장소에 chat ID를 기록하지 않고 `~/.hermes/.env`의
`PAPERS_TELEGRAM_CHAT_ID`, `INTERVIEW_TELEGRAM_CHAT_ID`,
`LEETCODE_TELEGRAM_CHAT_ID`, `SYSTEM_DESIGN_TELEGRAM_CHAT_ID`에서 읽습니다.
`register_cron.py`가 각 값을
`telegram:<chat_id>`로 변환하며, 값이 없거나 숫자가 아니면 등록을 중단해
기존 개인 채팅으로 잘못 전송되는 것을 방지합니다. Staff/MLE, System
Design, Coding Coach는 각각 Interview, System Design, LeetCode 그룹을
사용합니다. 모든 진도를 함께 다루는 `weekly-review`는 David의 기존 개인
채팅에 유지됩니다.

`hermes-cron-watchdog.timer`는 다른 예약 작업과 시작 분이 겹치지 않는 5분
간격으로 David와 설치된 English profile의 tick lock과 다음 실행 시각을
각각 검사합니다. 예약 직후 15분은 정상 기동 유예로 처리합니다. lock이
20분 넘게 유지되거나 다음 실행 시각이 유예를 넘기면 해당 profile의 gateway를 재시작하고,
`hermes-gateway-cron-recovery.conf`가 멈춘 worker의 종료 대기를 45초로
제한합니다. 따라서 하나의 agent job이 영구 대기해도 이후 스케줄 전체가
며칠간 조용히 멈추지 않습니다. 개별 job 실패는 정상 gateway를 재시작하지
않고 profile별로 한 번만 다시 queue합니다. 재시도 결과도 실패하면 실행
시각이 바뀌어도 추가 재시도를 막고, 성공 상태를 확인한 뒤에만 해당 job의
재시도 한도를 초기화합니다. 기존 `cron/retry-state.json` 키도 그대로
인식하여 배포 직후 재시도 루프를 막습니다. David gateway는 자격증명을 읽지 않는 loopback Observatory API
응답 검사도 함께 수행하므로, 포트만 열고 HTTP 요청을 처리하지 못하는 상태도
다음 watchdog 주기에 재시작합니다. `register_cron.py`는 동일한 선언의 기존 job을 삭제하지 않고
보존하므로 배포 중 pending 실행 시각과 실패/재시도 상태도 유지됩니다.

watchdog 재시작은 해당 profile의 기존 Telegram 홈에 감지 원인·수행 조치·
재시작 후 건강 검사 결과·해결 방법을 보냅니다. David/English systemd
종료·시작 hook은 OOM, timeout, 비정상 종료와 정상 종료 후 재기동도
보고하고 watchdog 알림과 중복을 피합니다. 요청자를 알 수 없는 정상
종료는 원인을 단정하지 않습니다. 최신 보고와 전달 상태는 profile별
`cron/last-restart-notice.json`에 보관하고 전송 실패 시 다음 watchdog에서
전송만 재시도합니다. 기존 프로필 운영 알림이므로 새 agent·room은 만들지 않습니다.

같은 5분 watchdog의 첫 단계는 `connection_health.py --notify`입니다. 외부
연결 장애와 확인된 복구는 David의 기존 Hermes Telegram 홈으로 모아 보내고,
같은 미해결 장애는 반복하지 않습니다.
ChatGPT 원문 동기화와 해당 예약 작업의 실패는 하나의 장애로 합치고, 성공/실패
근거의 시각을 비교합니다. 최신 동기화 성공 뒤에 남은 과거 cron 실패는 새 장애로
알리지 않습니다. 이전 중복 상태 키는 미해결 여부와 전송 대기를 유지하며 합칩니다.
카카오 공개 네트워크 오류는 15분 이상 연속 4회 실패할 때 알리고, 복구는
10분 이상 연속 3회 성공한 뒤 알립니다. 공개 네트워크의 다음 장애 알림은 이전
장애 알림에서 6시간이 지난 뒤 허용하며, 그때까지 지속되는 장애는 다시 알립니다.
unknown 또는 10분을 넘는 검사 공백은 확인 구간을 초기화합니다. 로컬 수신
중단·계정/동기화 실패 기록은 첫 검사에서 알립니다. Funnel 공개 IP를 병렬로
검사하여 DNS 순서나 한쪽 ingress 지연으로 전체 연결을 장애로 판정하지 않습니다.
일부 경로 지연은 실제 카카오 메시지에도 영향을 줄 수 있습니다.
확인되지 않은 연결은 복구로 처리하지 않고, 알림 전송 실패는 다음 검사에서
재시도합니다. 개인 대화·쿠키·비밀 URL·원본 오류는 알림에 포함하지 않습니다.
`data/observatory/connection-health.json`에 안전한 관측·최근 100개 사건·전송
대기 상태를 저장하고 HQ의 **외부 연결 상태와 알림** 카드에서 최신 10개 사건을
보여줍니다. 기존 HQ room·profile·bot을 사용하며 독립 agent·gateway·cron을
추가하지 않습니다. `python3 scripts/connection_health.py`는 읽기 전용 검사입니다.
카카오 `--probe-only`는 저장된 URL에 빈 body를 보내 공개 ingress 응답만 확인하며,
피드백 저장·URL 변경·관리자센터 배포 검증은 수행하지 않습니다. YouTube는
`data/youtube-history/sync-status.json`에 고정된 성공/실패 근거를 저장합니다.

English profile의 두 skill은 저장소가 단일 진실 원천입니다. staging은
런타임에서 자동 생성된 관리 대상 외 skill을 제거하고,
English profile에서는 background skill creation과 curator를 비활성화합니다.


### 6. `local-model/` — LLM 백엔드
`hermes-vllm.service`는 2026-12-13부터 기본 모델을 `Qwen4-35B-A3B` FP8로
서빙합니다. 실행 주체는 `/home/david/workspace/qwen4-spark`의 Docker 배포로,
고정 이미지 vLLM이 DFlash2 `k=3` 추측 디코딩, FP8 KV 캐시, Marlin MoE
백엔드로 :18080에서 응답합니다(서버 최대 컨텍스트 262,144, GPU 활용률
0.60). user 서비스에는 `99-qwen4-spark.conf` drop-in이 중첩돼
`spark.sh start k3`를 oneshot으로 실행하며, drop-in 설치와 Hermes/English
설정 전환은 같은 디렉터리의 `switch_hermes.py`(install/restore)가 관리합니다.
설치·고정 버전·복구는 `/home/david/workspace/qwen4-spark/README.md`를
따릅니다. 메인·English gateway와 ClawGram은 계속 8003 admission proxy를
사용하고, proxy는 레거시 모델 ID(`Qwen3.8-Flash-Next-FP4-Local`,
`Qwen3.8-Flash-Next-UD-IQ4_XS`)를 `Qwen4-35B-A3B`로 연결합니다. Hermes
profile은 검증된 64K 컨텍스트 설정을 유지합니다.

이전 기본값인 Qwen3.8 Flash-Next는 복구 경로로 보존합니다. Strata
0.1.67/CUDA의 FP4-Local(128K × 2 슬롯, MTP 초안, loopback 8004, 이미지
입력을 포함한 기존 OpenAI 호환 경로)는 `run_flash_next_nvfp4.py`와
`flash-next-nvfp4*.conf` drop-in으로, 93.7GB GGUF 기반 llama.cpp 서버는
`run_flash_next.sh`로 복구합니다. admission proxy의 메모리·슬롯·온도 기준
동작과 Flash-Next 런처가 NVIDIA GPU 없이 CPU-only 대체 실행을 거부하고
systemd가 해당 종료 코드를 자동 재시작하지 않는 정책은 복구 구성에서
유지됩니다. `run_model.sh`는 Qwen3.6 FP8 등 5가지 vLLM 대안용으로
유지합니다. Qwen3.8 27B FP8도 `qwen38-27b` 선택지로 실행할 수 있으나,
2026-09-29 시험은 도구·이미지 smoke 후 호스트 장애로 중단돼 운영 대안으로
검증되지 않았습니다.

설치기는 `hermes-gateway.service`에 systemd drop-in도 배치합니다. Gateway는
`hermes-vllm.service`를 요구하고 `wait_for_vllm.py`가 `Qwen4-35B-A3B`를
확인한 뒤에만 시작하므로, 재부팅 직후 cron이 모델 로딩보다 먼저 실행되는
경합을 방지합니다. `journalctl --user -u hermes-vllm.service -f`로 로그를
확인합니다.

현재 서비스는 `systemctl --user restart hermes-vllm.service`로 재시작합니다.
`restart_service.sh`의 GPU 예약 옵션은 레거시 vLLM 런처용입니다. 기존 SSD
스왑은 일반 호스트 메모리 압박에 대응하지만, GPU 할당까지 보장하지는 않습니다.
모델 가중치는 이 설정 repo 밖에 보관합니다: 현재 Qwen4 체크포인트는
`/home/david/workspace/qwen4-spark/cache/huggingface/hub`, 복구용 GGUF 등
레거시 체크포인트는 `/home/david/workspace/models/`에 둡니다.
새 논문 메타데이터 수집에는 LLM이 필요 없습니다.

`scripts/pokemon_card_benchmark.py`는 `~/workspace/David-Agent/pokemon-card-benchmark/`에서 실행하는
독립 카드 Vision 평가 도구입니다. 레거시 `127.0.0.1:8004/v1` Flash-Next
엔드포인트(현재 기본 서비스에는 포함되지 않음)를 직접 호출하며
`/v1/models` 검사와 read-only `/slots` idle 대기 후 순차 요청합니다.
각 추론 전 MemAvailable 40GiB/MemFree 24GiB 및 memory full PSI < 0.1의
보수적 admission 조건을 검사합니다. JSONL 행마다 fsync하며 비정상 재부팅으로
손상된 마지막 행은 원문을 보존하고 부분 보고서에서 제외합니다. 이 검사만으로
CUDA/driver/firmware 장애에서 서버 생존이 보장되지는 않습니다.
2026-10-10 사용자 업데이트·재부팅 후 실행 중 커널 6.17.0-1021, 드라이버
580.159.03과 기존 모델 API·GRUB 기본값을 확인했습니다. 당시 메모리 여유
약 35.7GiB가 admission 기준에 미달해 최초 확인은 전송 전에 차단했습니다.
40/24GiB는 에이전트가 선택한 미검증 기준이며 NVIDIA 권장값이 아닙니다.
사용자 허용에 따라 한 실행의 두 floor를 0으로 지정한 뒤 0.3MP 한 장은
정상 응답했지만 전체 평가는 2/28건 완료 후 다음 8MP 요청 중 호스트를
다시 잃었습니다. 원인은 미확정이며 추가 추론·클럭·펌웨어 변경은 하지 않았습니다.
이후 사용자가 GPU 범위 300–2200MHz를 적용해 재실행한 batch는 28/28건을
정상 완료했습니다. 재부팅 없이 기존 API가 살아 있고 원본 해시가 보존됐습니다.
511개 저장 샘플의 GPU 최대값은 79°C·73.47W·2190MHz, 보드 최대 93.1°C,
가용 메모리 최소 27.10GiB입니다. 한 번의 성공으로 원인이나 장기 안정성을
확정하지 않습니다. 최초 실행은 정답 미입력으로 정확도 N/A였고, Langfuse 실험 7개·항목
28개·측정 점수 196개를 업로드한 뒤 API 재조회했습니다. 영수증은 완료 run의
`langfuse-receipt.json`에 보관합니다.
`local-model/eval/experiment_tracker.py import-pokemon`은 완료된 카드 run의
사진/해상도 조합과 입력 해시를 검사해 해상도별 실험을 가져옵니다. 같은 사진의
항목 ID는 조건 간 유지하며, 사람 정답이 있는 필드만 정확도 점수로 올립니다.
지연·unknown·오류 비율과 run 전체 호스트 통계·보고된 클럭 범위를 기록하고,
사진·파일명·예측·원문 응답은 내보내지 않습니다. 실제 요청 시각/TTFT는 없어
span duration을 만들지 않으며 `wall_s`를 실측 지연 점수로 사용합니다.
JPG/PNG/HEIC, EXIF, 전체 사진 Lanczos 축소, 업스케일 없는
0.3/2/3/5/8/12MP·Original을 지원합니다. 원본/제출 이미지 해시, 원문 API 응답,
같은 프롬프트/JSON schema/temperature=0 설정을 실행별 보관합니다.
현재 작업 폴더는 저장소 내부로 이동했으며 `.gitignore`로 사진·정답·실행 결과를
제외합니다. 현재 폴더 및 스크립트의 저장소 위치에서 작업 폴더를 찾고, 없으면
기존 홈 경로를 사용합니다. `pokebot_ground_truth.csv`를 우선 선택하며 `--truth`로
정답 경로를 명시할 수 있습니다. 사람이 입력하는 정답이 없으면 정확도는 N/A이며,
정답 입력 후 API 재호출 없이 재채점할 수 있습니다. CSV/JSON/한국어 Markdown,
오답·unknown·오류 상세와 PNG/SVG 정확도/지연 그래프를 생성하고,
고정 입력/정답/추론 설정을 검증하는 Fine-tuning 전후 비교를 지원합니다.
현재 `tcg-symbol-number-v3`는 카드 방향을 기준으로 HP 옆 오른쪽 상단 타입 아이콘을 분류하고,
포켓몬 이름·도감 타입·그림·공격/약점/저항력 아이콘에서 추론하지 않도록 지시합니다.
TCG Type Accuracy를 이름·HP·카드 번호와 별도로 표·실패 상세·그래프에 표시하며,
기존 JSON `pokemon_type_*` 키도 유지합니다. Langfuse 점수는 `tcg_type_accuracy`입니다.
프롬프트 버전/해시는 dataset ID와 별도로 기록해 같은 사진의 프롬프트 실험을
비교할 수 있습니다. 구 프롬프트 결과를 재채점해도 원문/metadata를 바꾸지 않으며,
이동한 이미지 경로는 해시 확인 후 파생 결과에서만 갱신합니다. 카드 번호는 왼쪽
아래의 collector/set-total만 반환하고 별도 확장팩/레어리티를 제외합니다. JSON
schema의 번호 pattern과 타입 enum을 요청마다 적용하며 형식 위반을 후처리로
고치지 않고 오류로 기록합니다.
이전 `tcg-symbol-v2` run도 28/28건·API/파싱 오류 없이 완료했습니다. TCG 타입은 전 조건
3/4이며 0.3MP의 엄격한 이름 점수 2/4는 두 이름의 `ex` 앞 공백 차이입니다.
457개 저장 샘플의 GPU 최대 78°C·73.36W, 가용 메모리 최소 19.43GiB였고
재부팅·원본 변경이 없습니다. 사람 정답을 반영한 두 프롬프트 실험 14개·항목
56개·점수 616개를 Langfuse에 업로드하고 ID/값을 재조회했습니다.
`scripts/pokemon_type_references.py`는 공식 SWSH11 규칙서 4페이지에서 11개 타입
아이콘을 Crop하고 영어 라벨 CSV, 입력용 범례 PNG와 PDF/페이지/아이콘 해시·출처를
저장합니다. 평가 카드의 정답을 모델에 보여주지 않는 독립된 참조 자료입니다.
선택적 `refine`은 저장된 완료 run의 해상도별 이미지에서 공통 좌표의 HP 옆/번호
영역을 잘라 범례와 함께 순차 재인식합니다. 이름/HP는 parent 응답을 재사용하며
전체 이미지 응답, ROI 원문, 실제 Crop 좌표/크기/해시, 단계별 지연을 보존합니다.
합산 HTTP 시간은 저장된 parent와 새 ROI의 합이며 live pipeline 시간으로 주장하지
않습니다. `--guided-card`로 세워 크게 촬영한 조건을 명시하며 카드 자동 검출은
없습니다. `crop_labels.csv/json`은 사람이 입력한 원본 카드 정답에서 파생한 개발
평가 라벨이고 학습 전 Crop 가시성을 확인해야 합니다. 입력 참조/ROI 정책/지연
범위는 Langfuse metadata로 내보내지만 이미지와 라벨 문자열은 로컬에 보관합니다.
최종 Crop+범례 v2는 타입 28/28, 2MP 이상 카드 번호 24/24를 맞혔으며
0.3MP 번호는 2/4로 두 숫자 오독이 남았습니다. 두 Crop batch와 전체 v3의
0.3MP/2MP smoke를 합친 64개 새 요청이 오류/재부팅 없이 완료됐습니다.
새 16개 실험·64개 항목·704개 점수를 Langfuse에 업로드하고 전부 재조회했습니다.
비교 리포트/그래프와 native Crop 검토 그림은 작업 폴더의
`comparisons/full-v2-vs-crop-reference-v2-gpu2200/`에 있습니다.
`scripts/pokemon_benchmark_dataset.py`는 기존 한국어 스마트폰 사진 4장을 보존하고
커뮤니티 PokemonTCG 저장소의 commit 고정 JSON/영문 카드 이미지 26장과 정답을
받아 별도 `datasets/tcg30` manifest를 만듭니다. 공개 카드에는 타입 11종이 포함되며,
이미지 해시·출처·원본 크기·카드 사각형 좌표·라벨 출처를 보존합니다.
선택적 `simulate`는 0.3MP/2MP 원본 구도 baseline과 카드 면적 점유율 30/50/80%,
clean/blur/noise/JPEG/combined 조건을 960건 순차 평가합니다. 업스케일 없이 원본
해상도 제한과 실제 점유율/크기를 기록하고 출처별 정확도·matched clean 대비 차이,
raw evidence와 CSV/JSON/Markdown/PNG/SVG를 저장합니다. `--prepare-only`와
같은 manifest/정답/프롬프트/추론 설정의 `--resume-run`을 지원합니다. 이는 실제
StackChan의 센서/렌즈/펌웨어를 보정한 재현이 아닙니다. Langfuse에는 손상 강도,
점유율·출처 그룹·실제 크기·범위를 내보내고 사진/라벨은 로컬에 보관합니다.
선택적 foreground `watch`는 안정된 입력 변경을 감지해 전체 snapshot을 평가합니다.
프로필·봇·cron·서비스·Tailscale·모델 프로세스를 변경하지 않는 수동 내부 평가
도구이므로 새 Observatory agent/room은 추가하지 않습니다.
[사용법과 판단 기준](pokemon-card-benchmark.md)을 참고하세요.

`local-model/eval/`은 120개 합성 사례로 모델 서빙 계층을 비교하는 내부 평가
도구입니다. 30개씩 `short_task`, `multi_tool`, `long_horizon`, `context_heavy`
네 버킷으로 구성합니다. 도구 결과는 고정된 합성 스크립트만 사용하고, 응답의
JSON 필수 부분집합을 결정적으로 채점하며, 일부 근거 문자열은 명시적이고
대소문자를 구분하지 않는 `$contains` 기대값을 사용합니다. 한국어 요약 필드는
`$language: ko`로 한글 포함 여부를 확인하고 사실 필드를 별도로 채점합니다.
`run_overnight_v2.sh`
한 번으로 main/English gateway와 cron watchdog을 일시 중지하고 Flash-Next,
Qwen3.6 35B를 순차 실행한 뒤 EXIT trap으로 원래 운영 상태를 복원할 수 있습니다.
원시 로그와 결과는 git-ignored run directory에 저장합니다. 같은 사례를 두
모델에 순차 실행하고, 사례별 paired 성공·실패와 버킷별 지연 및 토큰 수를
요약합니다. context 크기는 문자 수에서 추산하므로 tokenizer 실측이 아닙니다.
완료된 결과는 `blind_judge_bundle_v2.py`로 모델명과 자동 점수를 제거한
A/B 묶음(전체 120개면 위치 60/60 균형)과 별도 매핑으로 분리하고,
`judge_rubric_v2.md`에 고정한 의미 기준으로 추가 검토할 수 있습니다.
호스트 중단 시 `--allow-partial`은 공통 완료 사례만 익명화하고 제외 사례를
명시합니다. [2026-09-30 v2 비교](benchmarks/qwen36-vs-flashnext-v2-2026-09-30.md)는
short/multi-tool/long-horizon 각 30개가 완료됐고 context-heavy는 2/30에서
중단된 결과입니다. 120개는 Codex가 입력·모의 도구·기대 정답을 만든 합성
사례이며 실제 Hermes 사용 기록의 표본이나 사람이 정답을 붙인 데이터가 아닙니다.
반복 템플릿, 6턴 상태 유지, 생성된 긴 filler와 JSON 제약은 운영 작업을 대표하지
않습니다. 92개 공통 사례 중 12개의 판정이 모호했으며, 블라인드 LLM 판정과
모호한 문항 제외 민감도 분석을 결정적 점수와 분리해 기록합니다.
2026-10-01에는 이전 부팅 로그·메모리·GPU·서비스를 조사하고 운영 모델을 내린
뒤 Qwen3.6 eager/동시 요청 1개/prefill 배치 2048로 별도 스모크 실행했습니다.
첫 짧은 문항은 한국어 번역 근거와 영어 substring 기대값 차이로 채점 실패해
중단됐습니다. 복구 중 스왑 사용 증가와 NVIDIA 할당 경고가 나타나 추가 적재를
중단했습니다. 이후 별도 KV 8GiB·eager·prefix-off·prefill 배치 512·CPU quota
및 열 제어 실행에서 Qwen 120개를 모두 완료했습니다. 결정적 통과는 72/120
(short 25, tools 6, six-turn 12, context 29)이며 원래 Flash는 110/120입니다.
290/290 요청의 서버 prefill/decode TPS와 TTFT를 확보했습니다. 기존 120/92개 결과와 해시는 보존하고
변경된 서빙 설정의 결과는 합치지 않습니다. 재부팅 원인은 확정되지 않았고
메모리 제한이나 eager 실행이 재부팅 방지를 보장하지 않습니다.
운영 Flash-Next endpoint, main/English gateway, watchdog timer는 복구됐습니다.
ClawGram gateway의 기존 Qwen3.6 readiness 모델 불일치는 남아 있습니다.
정확도·속도·안정성을 구분하며 현재 Flash-Next 운영 유지 판단은 잠정적입니다.
실제 정답률이나 보편적 모델 우열은 개인정보를 제거한 실제 작업·도구 흐름과
사람 검토로 후속 평가해야 합니다.
runner 2.3은 요청별 client TTFT·추정 decode TPS, vLLM histogram 차이의
server TTFT·prefill/decode TPS, llama.cpp native timings와 실제 처리/캐시
prompt 토큰 수도 기록합니다. `--server-metrics-url`은 단일 요청만 완료된
차이를 귀속하고, 측정 실패와 채점 실패를 구분하며 exporter 조회 시간을 과제
지연에서 제외합니다. prefix 캐시가 있으면 실제 새 KV 토큰 수를 우선 사용합니다.
현재 관련 변경 후 `pytest -q`는 499개가 통과했습니다.
추가 KV 진단에서는 기존 19.92GiB 예산과 마지막 2.8% 사용률을 확인했고,
KV 8GiB·prefix-off 설정에서도 40K를 통과했습니다. 온도 여유가 먼저 감소해
작은 prefill 배치·CPU quota·열 제어를 적용한 별도 실행에서 55K와 요청별
성능 지표까지 확보했습니다. 제어 중 대기 시간을 포함하므로 무제한 속도로
해석하지 않습니다. 기존 재부팅 원인은 여전히 미확정이며 세부 실행/결과는
벤치 보고서에 구분합니다. Flash의 추가 성능 측정은 사용자 요청에 따라
강제 정지·냉각 대기를 없애고 운영 설정 그대로 별도 실행합니다. 2초 상태 조회와
15초 커널 로그 확인만 유지하며, 이전 제어된 Flash 결과와 분리합니다.
캐시 재사용과 Qwen의 CPU 제한 차이도 함께 기록합니다. 무정지 Flash 실행은
15개/50요청 측정 후 첫 긴 문맥 처리에서 85°C·온도 여유 −1°C·thermal slowdown을
관측해 중단했습니다. 새 무정지 Flash context 결과는 없으며 원래 120개 완주와
별도로 해석합니다. endpoint/main/English/watchdog는 복구됐습니다. 이후 사용자 지정 88°C 정책으로
진행 중 요청을 정지하지 않고, 다음 문항 전에만 필요 시 84°C까지 기다리는 별도
Flash 실행을 120개 전체 완료했습니다. 통과 110/120(context 30/30), 338/338 요청
성능 지표 확보, 최대 87°C, 강제 정지·냉각 대기 각 0회입니다. Qwen의 기록된
637.59초 대기를 뺀 과제 시간과 phase별 보정 추정치를 원본 시간과 분리해 표로
기록했습니다. 이전 로그에 절대 요청 시각이 없어 phase 보정값은 추정이며 CPU
제한과 하드웨어 열 스로틀링까지 제거한 실제 무제어 속도는 아닙니다. 운영
Flash/main/English/watchdog는 최종 active 상태를 확인했습니다.
이는 실제 Hermes E2E, 실도구, 외부 데이터 조회 또는 운영 품질을 측정하지
않으며, 프로덕션 전환 근거로 단독 사용하지 않습니다. 사용자 대상 일정이나
동작이 없는 내부 도구이므로 별도 에이전트·cron·Telegram 목적지·Observatory
room을 만들지 않습니다. 사용법과 제한은 [벤치마크 안내](../local-model/eval/README.md)에
있습니다. 이전 14개 사례의 기록은 [2026-09-29 비교 보고서](benchmarks/qwen36-vs-qwen38-2026-09-29.md)에
남아 있으며 새 v2 결과로 취급하지 않습니다.

### 7. browser 격리

Hermes 내장 브라우저 도구를 그대로 사용하고 직접 Playwright 코드는 추가하지
않습니다. ARM64 DGX Spark에서 Snap Chromium 자동 실행이 멈추는 문제를 피하기
위해 Chromium을 localhost 전용 CDP 서비스(`127.0.0.1:19222`)로 먼저 실행하고,
Hermes가 고정된 `agent-browser 0.33.0`을 통해 연결합니다. 외부 클라우드 브라우저
자격 증명은 사용하지 않습니다.

---

## 에이전트가 발전하고 있는가?

**예, 발전하고 있습니다.** 세 가지 방향으로 진행 중입니다.

### 방향 1 — 로컬 모델 성능 향상 (추론 속도·품질)

| 버전 | 모델 | 엔진 | 속도 | 컨텍스트 | 상태 |
|------|------|------|------|----------|------|
| v0.1.0 | gpt-oss-120b | llama.cpp | 기준 | 64K | 구버전 |
| v0.1.1 | Qwen3.5-122B-A10B-AWQ | vLLM | ~14 tok/s | 64K | 레거시 (`qwen`) |
| v0.1.1 | Qwen3.5-122B AutoRound INT4 | vLLM | ~51 tok/s | 64K | 다운로드 완료 (`qwen-hybrid`) |
| v0.4.0 | Qwen3.6-35B-A3B-FP8 | vLLM | 진단 평가 중앙값 51.22 decode tok/s | 운영 128K, 비교는 64K | 레거시 대안 (`qwen36`) |
| v1.22.1 | Qwen3.8-Flash-Next-UD-IQ4_XS | llama.cpp | 진단 평가 중앙값 28.84 decode tok/s | 공유 128K × 2 | 복구용 |
| v1.24.0 | Qwen3.8-27B-FP8 | vLLM | 부분 실행 약 7.9 decode tok/s; 호스트 장애로 미완료 | 비교 설정 64K | 실험용 (`qwen38-27b`), 운영 미검증 |
| v1.56.0 | Qwen3.8-Flash-Next-FP4-Local | Strata | 11.4K 토큰 첫 응답 5.5초 | 공유 128K × 2 | 복구용 (이전 기본) |
| — | Qwen4-35B-A3B-FP8 | vLLM Docker (qwen4-spark) | DFlash2 k=3; 실측은 qwen4-spark/benchmark_results.md | 서버 256K, Hermes 64K | 현재 기본 |
| — | MiniMax-M2.7-AWQ-4bit | vLLM | 대안 MoE | 64K | 옵션 (`minimax`) |

레거시 모델은 `bash local-model/run_model.sh <모델명>`으로 실행할 수 있습니다.

### 방향 2 — 기억(Memory) 품질 향상

David agent는 `~/.hermes/memories/`, English agent는
`~/.hermes/profiles/english/memories/`에 독립적으로 기억을 누적합니다.
Tutor와 podcast skill은 이 English memory를 공유하므로 같은 학습자 이해를
중복 profile 없이 활용합니다.
profile별 seed-only 정책이 기존 기억을 덮어쓰지 않아 재설치 후에도 누적된
사용자 이해와 학습 맥락이 보존됩니다.

### 방향 3 — 스킬 커버리지 확대

v0.1.0에서 4개의 핵심 스킬로 시작해, 더 많은 도메인을 커버하는 방향으로 설계되어 있습니다.
`skills/` 또는 `profiles/<name>/skills/` 아래에 skill을 추가해 어느 agent가
능력을 소유할지 명확히 선택합니다.

---

## 발전을 이끄는 핵심 기술

### 기존 VLM의 카드 해상도 평가
- Requests는 기존 llama.cpp OpenAI 호환 API를 직접 호출하고, Pillow의
  EXIF transpose/Lanczos와 pillow-heif가 원본을 보존한 JPG/PNG/HEIC 처리를
  담당합니다. Matplotlib Agg는 화면 서버 없이 PNG/SVG 그래프를 생성합니다.
- JSON schema, 고정 파라미터, JSONL 즉시 저장, SHA-256 입력 snapshot,
  ground truth 재채점 및 표준 라이브러리 Wilson/exact McNemar 분석으로
  해상도 및 Fine-tuning 전후 비교를 재현합니다. 별도 로컬 venv만 사용하며
  서버·gateway·서비스·cron·Telegram/Observatory 라우팅은 추가하지 않습니다.

### 프로젝트 범위의 Agentic Vector RAG
- Hermes가 검색어 재작성·근거 확인을 제어하고, 별도 standalone Python helper가
  tokenizer offsets / CPU PyTorch / Transformers E5 mean pooling / NumPy cosine /
  SQLite BLOB vectors로 해당 프로젝트만 검색합니다. 실제 공개 모델 revision을
  고정하며 원문·역할·대화 링크·문자 위치를 함께 유지합니다.
- SQL snapshot과 scope/fingerprint 검증으로 다른 프로젝트 및 stale 자료를
  차단합니다. 렌더링 관찰의 범위를 넘는 전체 수집을 주장하지 않고, 브라우저
  로그인·공식 export와 독립적으로 이미 색인된 원문을 조회합니다.

### Hermes HQ 관제실
- `scripts/observatory.py` + `browser/observatory/`의 HTML/CSS/JavaScript
  (`app.js`, `workbench.js`, `office.js`, `style.css`, `workbench.css`, `office.css`):
  Python 표준 라이브러리 HTTP 서버와 로컬 HTML/CSS/JavaScript. CDN 없이
  애니메이션 에이전트 오피스, 세션 날짜별 리플레이, 검색·페이지네이션 제공.
- 모든 화면은 GitHub Dark 계열의 차콜 배경과 파란 액션 색상을 기본으로
  사용합니다. 오피스 가구·이름표·대화, 작업실 카드·입력창·코드, 기록·스케줄을
  공통 CSS 색상 토큰으로 통일하고 정상/장애는 녹색/붉은색으로 구분합니다.
  HTML과 CSS에 dark color scheme을 선언하여 Chrome 다크 환경의 네이티브
  폼 컨트롤도 어울리게 표시합니다. 업데이트 후 페이지 새로고침으로 적용됩니다.
- 메인 오피스는 여성 4명, 남성 2명, 중성적인 Hermes 1명의 통일된 SD
  애니메이션 캐스트를 사용합니다. 투명 캐릭터 시트는
  `browser/observatory/assets/hermes-agent-cast.png`와 여성 English tutor
  `ellie-english-tutor.png`에 보관하고 installer가
  정적 UI와 함께 staging합니다. 데스크톱과 모바일 모두 하나의 큰 사무실을
  공유하며 모바일에서는 좌우 스크롤과 캐릭터 선택 버튼을 제공합니다.
- 전문 에이전트는 평소 역할별 워크스테이션에 머물고, 팀장 Hermes는 오피스를
  연 뒤 수초 내에 섞인 방문 deck에서 무작위 팀원을 찾아가 점검 대화를 합니다.
  한 deck 안에서는 전 팀원을 한 번씩 방문하며, 상대별 여러 대사 중 직전 대사를
  제외하고 골라 같은 상대와 같은 문장이 짧은 시간 안에 반복되지 않습니다.
  따라서 이동은 반복되는 고정 경로가 아니라
  리더십 방문이라는 읽을 수 있는 상태 변화입니다. 사무실은 담당자 이름을 먼저
  보여주는 `IRIS · THEO / RESEARCH & REASONING`과
  `JUN · MINA / CODE · SYSTEM DESIGN` 벽면 명패, Espresso Coffee Club과
  라운지와 흡음 패널형 Listening Studio,
  협업 테이블과 자료·리뷰 보드로 업무 영역을 구분합니다. 명패는 캐릭터 레이어와
  분리되어 데스크톱·모바일 축소 화면에서도 캐릭터가 가리지 않습니다. 각 방에는 실제
  저장 상태에서 계산한 사용자의 다음 행동(읽기 대기 논문, 미완료 과제, SRS 복습
  수 등)을 보여주는 클릭 가능한 카드가 있어 해당 작업실로 바로 이동합니다.
  캐릭터 이름과 현재 목적은 항상 읽을 수 있는 상태 카드로 표시합니다.
  말풍선은 약 3.2–6초의 짧고 무작위인 휴지 간격으로 각 방의 실제
  `David 다음 행동`을 우선 표시하고, 역할별 일상 대사와 무작위 두 캐릭터의
  `TEAM CHAT`을 섞습니다. 같은 방·대화 장면은 연속 반복하지 않으며 선택 시
  즉시 인사합니다. 다음 행동은 저장된 데이터이고 팀 대화는
  실제 업무로 오인하지 않도록 표시한 연출입니다. 수동 말풍선은 모델을 호출하거나
  음성을 재생하지 않으며, 숨겨진 화면과 기록 리플레이에서는 중단됩니다.
  캐릭터 위에 마우스를 올리면 진행 중인 팀 대화를 방해하지 않는 범위에서 최근
  기록과 David의 다음 행동을 즉시 보여줍니다. Hermes의 팀원 방문과 팀원끼리의
  대화는 모두 네 문장을 번갈아 말하는 2회 왕복으로 진행하며, 답변 사이에 읽을
  시간을 두고 마지막 답변까지 유지합니다. 대화 중간에는 별개의 다음 행동 알림으로
  말풍선을 덮어쓰지 않습니다. 무대는 실제 컨테이너 폭을 관찰해 780px
  기준 장면을 자동 축소하므로 MacBook 전체 화면과 분할 창 모두 사무실 전체를 먼저
  보여줍니다. 사용자가 확대했을 때만 좌우 스크롤이 생깁니다. 모바일에서는 `−/＋`
  버튼과 두 손가락 핀치로 사무실·가구·캐릭터 전체를 60–140% 확대/축소합니다.
  100% 미만으로 축소해도 무대 배경 폭은 컨테이너 끝까지 채우고 고정 크기 캐릭터와
  라벨만 상대적으로 작아지므로 오른쪽에 빈 띠가 생기지 않습니다.
  축소 화면에서도 워크스테이션 간격을 유지하고 상단 캐릭터 및 English Lounge 명패에는
  별도 오프셋을 적용합니다. 실제 오피스 컨테이너 폭 900px 이하에서는 compact
  mode를 적용합니다.
  이 모드는 캐릭터 위 업무 설명을 숨기고 작은 이름 pill만 남기되, 말풍선은 크기와
  여백만 줄여 말하는 캐릭터 머리 위에 직접 표시합니다. 각 말풍선은 live status로
  보조 기술에도 전달됩니다. 다음 행동 카드는 2열로 넓혀 Galaxy Fold 가로 화면에서도
  캐릭터와 텍스트가 서로 가리는 영역을 줄입니다.
  Hermes가 가까운 팀원에게 말을 걸 때 두 말풍선은 좌우 바깥쪽으로 이동하며, 네 번째
  답변은 약 4초 동안 유지되고 중간에 다음 행동 문구로 덮어쓰지 않습니다.
  데스크톱과 노트북에서는 사이드바 가장자리의 `‹`를 눌러 왼쪽으로 접고 오피스를
  전체 창 너비로 확장할 수 있으며 `›`로 원복합니다. 선택은 브라우저에 저장되고,
  모바일 상단 내비게이션은 저장값과 관계없이 항상 유지됩니다.
  위치는 10초 갱신에도 유지되고, 캐릭터 선택·일시정지·동작 감소 설정 및
  숨겨진 탭에서는 이동을 멈춥니다. 일상 동작은 브라우저 연출이며 gateway 또는
  read-only Kanban DB에서 확인된 작업만 `LIVE`, 막힌 Kanban 임무만
  `BLOCKED`로 표시하여 장식과 운영 상태를 혼동하지 않습니다.
- 메인 **Forge Ahead**에는 현재 과제를 표시하는 **LeetCode**와 **System Design**이
  먼저 나옵니다. 운영 집계와 최근 활동은 **Workspace Status**에서 확인합니다.
  Ellie와 Rina는 일정이 일시 중지된 동안 사무실과 아래 캐릭터 목록에서
  **On break**로 표시됩니다. 이 동안 자동 말풍선과 활동 제안은 쉬고, 작업실과
  과거 기록은 계속 열 수 있습니다. 캐릭터 상태와 작업실 바로가기는 영어로 표시합니다.
- 캐릭터 클릭은 해당 작업실로 바로 이동합니다. 입장할 때마다 왼쪽 LLM 대화창을
  기본으로 접어 현재 과제·진척·노트가 작업실 전체 너비를 사용합니다.
  상단 **LLM 채팅 열기**를 누르면 대화창을 펼치고 입력창에 포커스를 주며,
  **LLM 채팅 숨기기**로 다시 접습니다. 대화 기록과 입력 중인 초안은 유지하고,
  대화창을 연 경우 데스크톱은 나란히, 모바일은 세로로 배치합니다.
  작업실 동반 캐릭터는 잘림 없는 전신 비율로 표시되고, 작업실 경로는
  브라우저 히스토리에 기록되어 Back으로 이전 Observatory 화면에 돌아갑니다. 웹 전용 대화는 기존 HQ API의 `office_<room>` 세션에 보존하고
  각 Observatory room으로 기록을 분류합니다. 이는 HQ의 시각적 역할이며
  English profile의 개인 학습 메모리를 자동 공유하지 않습니다. 모델 호출은
  사용자의 전송 시에만 발생합니다. 새 profile·bot·gateway·cron은 없습니다.
  대화 세션 준비 단계의 gateway 응답은 15초로 제한해 고장 시 화면에 명확한
  오류를 표시하며, 실제 모델 생성은 최대 10분까지 기다립니다.
- 캠퍼스 방 클릭으로 학습 작업실을 엽니다. 코딩·시스템 디자인은 미완료
  과제 재개, `시:분:초` 타이머(예: `02:58:33`), 실제 연습 결과 제출을 제공하고,
  타이머 시간은 24시간을 넘어도 누적합니다. English는 정답 확인과
  SRS 채점, Morning Echo는 실제 시청 링크·수집 날짜·최근 성공 수집 상태,
  Papers는 읽기 목록과 읽음 표시를 제공합니다. MLE는 저장된
  드릴과 답안 노트, HQ는 미완료 과제·복습 카드·읽을 논문을 모아 보여줍니다.
  오늘 과제를 완료한 뒤 한 문제를 더 요청하면 번호가 붙은 당일 과제로
  저장되어 Telegram과 작업실이 같은 미완료 상태를 봅니다. Coding 작업실의
  **작업 이어가기 · 새 문제**는 언제나 다음 미해결 커리큘럼 문제를 고르고,
  별도 **복습하기**가 이전 due/약점 문제를 고릅니다.
- Papers, MLE Interview, LeetCode, System Design 작업실에는 방별 영속 세션을
  사용하는 직접 대화 입력창이 있습니다. 로컬 Hermes API로 답을 만든 뒤
  질문과 답을 해당 Telegram 그룹에도 기록합니다. 브라우저에는 API key,
  bot token, chat ID를 노출하지 않습니다.
- 명시적인 저장 요청만 기존 `interview_progress.py` / `english_srs.py`를
  호출합니다. 피드백은 중복 완료를 방지하며 SRS는 파일 잠금·리뷰 횟수로
  동시 저장과 오래된 채점을 보호합니다. 노트·읽기 활동은
  `data/observatory/workspace.json`에 버전과 함께 저장하고, 이전 노트도
  기록 보관소에서 조회합니다. 저장 API는 동일 출처·JSON·전용 헤더와 입력을
  검증합니다. 초안·타이머는 브라우저에 남습니다.
- HQ Command Center는 명시적으로 제출한 목표를 `hermes-hq` Kanban 보드의
  triage에 기록합니다. Qwen decomposer가 2~6개의 의존 작업으로 나누고 역할
  설명에 따라 papers/interview/coding/design/english/clawgram으로 배정합니다. 각 worker는
  결과·오류·실행 시도를 영속적으로 남기며, 의존 작업이 끝나면 default HQ가
  최종 결과를 종합합니다. 작업 카드에서 댓글, 재배정, 중지, 재시도가 가능합니다.
- 전문 프로필은 repo의 SOUL과 허용 skill만 배포하는 headless agent이며 별도
  Telegram gateway를 실행하지 않습니다. 로컬 Qwen의 안정성을 위해 dispatcher는
  동시 worker를 1개로 제한합니다. 대시보드 대화 역시 자동 채점은 하지 않습니다.
- 프로필별 `state.db`는 SQLite 읽기 전용으로 조회합니다. gateway PID와
  프로세스 시작 시각으로 가동 여부를 검사하고, 세션 종료 미기록을 실행 중으로
  간주하지 않습니다. cron ID가 바뀐 과거 작업은 저장된 요청으로 분류합니다.
- 기록 보관소: 학습 과제/실제 피드백, SRS 카드, 논문 초록/링크, 현재 메모리,
  보관된 cron 본문, 레슨 텍스트, gateway 로그. 요청 덤프·인증 파일·내부 추론·
  음성·압축 로그는 제외합니다. ClawGram 등 설치된 프로필의 Hermes 기록도
  관찰하지만 외부 프로젝트의 데이터베이스와 운영 설정은 관리하지 않습니다.
- `install_observatory.sh`가 `hermes-observatory.service`를 설치하고
  loopback + Tailscale IPv4의 8788 포트만 엽니다. Tailscale 연결 기기에서
  접속하며, 별도 8443 HTTPS Serve를 추가할 수 있습니다. `https.env`에 대상 HTTPS
  주소를 설정하면 기존 HTTP 홈 주소를 열 때 HTTPS로 이동합니다. 기본 접근
  제어는 tailnet 정책이며 앱 로그인은 별도로 없습니다. Hermes agent API는
  자동 생성 key로 인증하고 `127.0.0.1:8642`에만 열립니다. 외부 사이트의
  링크로 메인 화면을 열 수 있으며, 교차 사이트 API 요청은 차단합니다.
- 캠퍼스와 Mission Board는 10초 간격 조회. 일반 agent replay는 기존 세션
  기록을 사용하고, HQ orchestration은 Kanban DB에 task graph, comment, run,
  outcome을 별도로 보존합니다.

### Strata (공유 Flash-Next 서빙 엔진)

- **NVFP4**: GB10에서 routed expert를 4비트로 읽고 프롬프트 prefill을 실행합니다.
- **INT8 KV, MTP**: 128K 슬롯 두 개와 각 슬롯의 2토큰 초안 생성을 지원합니다.
- **OpenAI 호환 API**: 스트리밍, 도구 호출·결과, 이미지 입력과 JSON 출력을 서빙합니다.
  [비교 측정](benchmarks/office-chat-prefill-2026-11-22.md)

### vLLM (대안 LLM 서빙 엔진)
- **PagedAttention**: KV 캐시를 페이지 단위로 관리 → 긴 컨텍스트에서 메모리 낭비 최소화
- **Prefix Caching**: 반복되는 프롬프트 앞부분을 캐싱 → 스킬의 시스템 프롬프트 재계산 없음
- **Continuous Batching**: 여러 요청을 동시에 처리 → 처리량 향상
- **Multi-Token Prediction (MTP)**: 이전 공유 llama.cpp에 Q8_0 head/draft 2를 적용했습니다.
  실제 Jun workload에서 생성 속도 개선을 측정했으며 TTFT 개선과는 구분합니다.
- **FP8 KV Cache**: KV 캐시를 FP8로 저장 → 같은 VRAM으로 더 긴 시퀀스 처리

### AWQ / AutoRound 양자화 (모델 압축)
- **AWQ (Activation-aware Weight Quantization)**: 활성화 분포를 고려해 4비트로 압축 → 품질 손실 최소화
- **AutoRound INT4 (Intel)**: AWQ 대비 더 정교한 보정(calibration) → 같은 4비트에서 더 높은 품질
  - Qwen3.5-122B AWQ → AutoRound 전환 시 추론 속도 약 3.6× 향상 예상 (~14 → ~51 tok/s)

### Hermes Agent 프레임워크 (Nous Research)
- **Native profiles**: gateway, Telegram token, SOUL, memory, session, skill,
  MCP를 agent별로 격리하면서 같은 vLLM endpoint를 공유
- **선언형 스킬(Declarative Skills)**: SKILL.md 파일 하나가 절차 전체를 정의 → 코드 없이 에이전트 능력 추가
- **장기 기억(Persistent Memory)**: 대화 간 기억 유지로 에이전트가 David를 더 깊이 이해할수록 유용해짐
- **Cron 스케줄러**: YAML 선언으로 주기적 Telegram 알림 → 에이전트가 먼저 행동하는 proactive 패턴
- **MCP (Model Context Protocol)**: 외부 서비스를 표준 도구로 연결. Google
  Calendar 템플릿은 추후 재활성화를 위해 보존됩니다.

### 스페이스드 리피티션(Leitner SRS)
- `english_srs.py`의 Leitner 박스 알고리즘 → 맞힌 카드는 나중에, 틀린 카드는 다음날 재등장
- 영어 교정 데이터를 단순 저장이 아닌 **점진적 장기 학습**으로 전환
- Ellie의 오늘의 영어 복습에서 한국어 부연설명을 먼저, 기존 영어 설명을 `영어 참고`로
  함께 표시합니다. 설명을 보충해도 정답·카드 ID·박스·복습 횟수·다음 일정은 보존합니다.

### YouTube 시청 기록 기반 Podcast English
- 정기 전달은 일시 중지입니다. 이 섹션은 기존 18:00 시청 기반 연습을
  재개할 때의 운영 방식입니다. Morning Echo에서 저장 자료를 볼 수 있습니다.
- DGX Spark는 SSH 접속 서버이며 GUI가 없습니다. 개인 컴퓨터에서 휴대폰과 같은
  계정/채널로 로그인하고 `export_youtube_cookies.py`로 YouTube 쿠키만
  내보낸 뒤, SSH stdin으로 `youtube_history.py connect --cookies-stdin`에
  전달합니다. 서버는 headless Chromium에서 로그인과 기록 읽기를 검증합니다.
  쿠키 값은 명령 인자·채팅·로그에 남기지 않으며 unrelated domain은 제외합니다.
  Chrome 내부 만료 시간을 Unix seconds로 바꿔 내보내며, 서버도 이전 export를
  호환 처리합니다. 쿠키 적용과 실제 로그인 검증은 독립적으로 확인합니다.
  선호 연결 방식은 `youtube_browser_login.py`의 임시 DGX Chromium 직접
  로그인입니다. `install_youtube_history_desktop.py`가 Ubuntu 24.04 arm64에
  사용자 권한으로 full Chromium, Xvfb, x11vnc, noVNC와 websockify를 준비합니다.
  임시 systemd user 실행은 20분 뒤 끝나며, Windows 로컬 SSH 터널의
  `127.0.0.1:18780`에서 화면을 조작합니다. 로그인 완료 시 YouTube 쿠키만
  서버에 저장하고 임시 화면을 닫은 뒤 connect와 별도 sync를 모두 검증합니다.
  Google 비밀번호는 브라우저에 직접 입력하고 쿠키 파일 내보내기는 필요 없습니다.
  `login-status.json`의 안전한 상태만 기존 podcast Observatory room에 표시합니다.
  Windows Chrome에서는 LOCALLY 확장의 시크릿 모드 허용 후 별도 시크릿
  세션에서 로그인하고 같은 탭을 `youtube.com/robots.txt`로 이동해 Netscape
  형식으로 내보낸 뒤 시크릿 창을 닫습니다. 로컬 PowerShell의 `scp`로 private
  data 경로에 올리고 서버에서 `connect --cookies-file`로 가져옵니다. README에
  전체 명령이 있습니다. 일반 브라우저 탭의 인증 갱신 때문에 export가 거부될
  수 있으므로 첫 연결과 별도 `sync` 모두 검증하고 임시 파일을 삭제합니다.
  공식 API는 시청 기록을 제공하지 않으므로 계정 만료나 UI 변경 시 재연결이
  필요합니다. 로그인 미확인 상태의 `notify`는 브라우저를 열지 않고 `[SILENT]`입니다.
- `install_youtube_history.sh`가 `~/.hermes/venvs/youtube-history/`에
  Playwright와 맞는 headless shell, yt-dlp를 설치하며 English installer가 호출합니다.
  브라우저는 같은 venv의 `browsers/`에 설치해 Hermes HOME 변경 영향을 받지
  않습니다. Snap Chromium에서는 YouTube `ERR_ACCESS_DENIED`가 재현되어
  이 workflow의 기본 실행 파일을 교체했습니다. 공용 Hermes CDP는 그대로입니다. SSH 연결과 18:00
  cron은 그 환경의 절대 Python 경로를 사용해 Conda/시스템 Python 차이를
  피합니다. `ssh -o ClearAllForwardings=yes dgx`로 불필요한 기본 port
  forwarding 충돌 없이 쿠키를 전달합니다.
- 인증 브라우저는 `~/.hermes/data/youtube-history/browser/`, private snapshot과
  필터링된 `session.json`은 `~/.hermes/data/youtube-history/`입니다.
  쿠키는 owner-only로 network 접속 전에 저장하고 성공 시 갱신합니다. 실패
  후 `connect --saved-cookies`로 서버에서 재시도할 수 있으며, 연결 성공
  marker는 실제 인증·기록 읽기가 확인된 뒤에만 씁니다. `authentication.json`은
  로그인 확인을 별도로 저장하므로 읽기 실패 시에도 쿠키를 재전송하지 않고
  서버에서 재시도할 수 있습니다. Observatory도 로그인/수집 상태를 구분합니다.
  새 브라우저 실행마다 저장된 세션을 복원하며, 실제 로그아웃 응답에는 확인
  marker를 제거하고 이전 snapshot과 private session은 보존합니다.
  새 YouTube lockup의 제목·채널 class와 과거 renderer를 함께 지원합니다. 오류는 고정된
  실패 단계와 whitelist network code만 표시하며 쿠키나 페이지를 출력하지 않습니다. 단발 브라우저
  프로세스를 사용하므로 새 profile, gateway, bot, 상시 service가 없습니다.
- 시청 기록 최신순으로 과거 날짜까지 검색합니다. `English Goal Podcast`나
  `Daily English Podcast` 채널 또는 제목에 `Podcast`가 포함된 영상(대소문자
  무관) 중 한 편을 고릅니다. 채널 우선순위는 없고 영어 제목만으로는
  선택하지 않습니다. Shorts는 제외합니다. 시청 완료나
  시청 시간을 추정하지 않습니다. 수집 기록에 해당 영상이 없으면 `[SILENT]`; 최대
  20회 스크롤 내에서 못 찾으면 오류를 보고합니다. 오류 시 이전 snapshot을
  보존하며 전달하지 않습니다. 평일마다 가장 최근 링크를 보내므로 전날과 같을
  수 있습니다. snapshot 날짜는 시청 날짜가 아니라 수집 날짜입니다.
- 같은 평일 18시 메시지에 `english_podcast.py practice`로 선택한 영상의 영어
  대본에서 20~45단어 완결 문장 두 개를 추출합니다. en-orig 원본을 우선하고 없을 때만 en 자막을 요청해 중복 요청을 피합니다.
  접속사·관계절 표현을 우선하며 원문·타임스탬프에 한국어 뜻, 끊어 말하기, 재사용 구조, 개인
  말하기 과제를 덧붙입니다. 실제 SRS 취약 카드와 대조해 같은 영상의
  8~25단어 후보에서 약점 보완용 문장도 1~2개 골라줍니다. 20:05 추가
  코칭도 이 원문을 사용하고 독립된 생성 문장을 새로 추천하지 않습니다. 자동 자막은 표시하고, 대본이나 적합한 문장을
  못 구하면 링크와 사유만 전달합니다. 다른 영상이나 이전 연습 원문을
  대체하지 않습니다. `english-podcast/watched/`의 caption·transcript·metadata와
  현재 `practice.json`, 날짜별 `practice/` 기록은 기존 assignment/SRS와 분리합니다.
- 토·일 18:00 `english-podcast-weekend-review`가 `english_podcast.py review`로
  이번 주 월~금 원문 기록만 읽습니다. 반복 영상은 합치고 토요일은 듣기·
  쉐도잉, 일요일은 회상·문장 재작성(바로 아래 정답)으로 복습합니다.
  기록이 없으면 `[SILENT]`; 새 시청 기록·영상·대본은 가져오지 않습니다.
  현재 `review.json`도 기존 podcast 방에서 같은 English 소유·세션 라우팅으로
  표시하며 별도 profile/bot/service나 빈 방을 만들지 않습니다.
- 아침 09:15 추천과 08:25 자동 대본 timer는 계속 비활성입니다. 기존
  `english_podcast.py prepare`는 나중의 명시적인 재활성화를 위해 보존하되,
  현재 후속 연습은 선택한 평일 영상이나 그 주의 대본 기록을 사용합니다.
- Observatory의 기존 `Morning Echo`는 `english` 소유를 유지하며 일정,
  현재·과거 세션, 안전한 연결 상태, 실제 시청 링크와 날짜를 같은 podcast
  방에서 확인합니다. 현재 선택 영상과 날짜가 일치하는 긴 문장 원문·패턴·
  듣기 링크도 표시하며 한국어 뜻·응용 과제는 Telegram에서 확인합니다.
  저장된 쿠키 내용은 Observatory에 제공하지 않습니다.

### 인터뷰 학습 코치 (interview_progress.py)
- 모든 작업실 상단은 “Jun과 함께하는 LeetCode Gym” 형식의 하나의 프레임으로
  통합합니다. 기록·새로고침 버튼과 기존 풀이 현황을 유지하고 중복 제목·소개 문구를
  없앱니다. Jun은 상단에 전체 150문제와 Core, 기초, 핵심 변형, 추가 학습의
  진행률을 표시합니다. 추가 학습은 DP, 선택 문제, 보충 연습을 포함합니다.
  각 항목을 누르면 설명과 태그가 붙은 문제를 커리큘럼에서 확인할 수 있습니다.
  **오늘 학습**에서 현재 문제, 배정 이유, 타이머, **풀이 결과 기록**과
  **복습·실전 연습**을 볼 수 있습니다. 커리큘럼 문제 제목을 누르면 해당
  과제가 오늘 학습에 열리고, 완료한 문제는 복습으로 열립니다. 타이머로 잰 시간은 결과 기록에서
  수정할 수 있습니다. **커리큘럼**, **풀이 기록**, **기업 자료 · 설정**은 탭으로 엽니다.
  같은 구현 패턴의 문제가 있는 경우, 오늘 문제 제목 옆 **같은 유형 복습**에 두 문제의
  링크가 표시됩니다. 좁은 화면에서는 제목 아래에 표시됩니다. 링크를 누르면 오늘 학습에
  과제가 열리며, 묶음을 연 뒤에는 같은 날 문제를 바꾸거나 결과를 저장해도 세 문제가 유지됩니다.
  완료 목록은 평가 기록과 ChatGPT 학습 기록을 날짜순으로 합치며,
  같은 문제·같은 날짜의 근거는 한 항목에 모읍니다. Jun의 답변에는 공유 coach state의
  최신 완료 목록·LeetCode Accepted 근거와 pattern별 실제 배움을 전달하므로 제출
  코드가 없어도 완료를 압니다. Reverse String도 완료 사실을 표시하되 확인되지 않은
  풀이 과정은 비워 둡니다.
  Jun 작업실에서는 Dashboard ↔ Telegram 질문 영역·작업실 노트·최근 기록과
  노트 활동 카드를 제거하고 기존 웹 대화와 학습 완료 기록을 유지합니다.
  풀이 기록은 최신 문제 순의 클릭 가능한 목록으로, 항목을 열면 사전 저장된
  정답·접근법·복잡도·복습 힌트·경계 조건 및 실제 Accepted 코드를 확인합니다.
  각 문제의 **영어 면접 스크립트 · 그대로 말하기**에는 문제 확인·접근법과 선택 이유·
  코드와 예제 설명·정당성과 경계 조건·시간/공간 복잡도의 1인칭 영어 대본과
  개선점/트레이드오프 후속 답변을 표시합니다. 1~5를 순서대로 읽고 외우며,
  대본에서 가져온 표현에는 한글 뜻을 붙입니다. 실제 코드의 자료구조·메모리
  할당·라이브러리 비용을 설명하고 제안하는 개선은 현재 구현과 구분합니다.
  review schema v2 fingerprint로 기존 풀이도 같은 prepare 경로에서 대본을 보충합니다.
  요약 보기를 열면 정답과 풀이에 LeetCode에서 가져온 실제 Accepted 원본 코드가
  바로 표시됩니다. 요약 준비 중에도 원본 코드는 볼 수 있습니다. Python 소스는
  언어 표시·고정폭 글꼴·들여쓰기·줄바꿈·가로 스크롤·문법 색상을 적용합니다.
  Jun의 설명은 원본 아래에 표시하고, 이전 요약이 반복하거나 다시 쓴 코드는
  표시하지 않습니다. source의 HTML 문자는 escape합니다.
  새로고침·다시 불러오기 버튼은 현재 작업실 경로를 유지한 채 페이지 전체를
  다시 열어 최신 화면 코드와 스타일도 적용합니다. 자동 갱신은 데이터만 읽습니다.
  각 작업실에 계정·연결 설정 카드가 있습니다. Jun에서는 풀이 기록과 학습 완료
  기록 아래 맨 하단에 배치합니다. Jun은 LeetCode·ChatGPT,
  Rina는 Google/YouTube, Ellie는 카카오 챗봇 관리자센터·채널 관리·스킬 URL 복사를
  제공합니다. ChatGPT 연결은 HQ와 같은 저장 profile을 재사용하고 로그인 확인 뒤
  창을 닫습니다. 내보내기를 자동 요청하지 않습니다. Google 연결은 기존 YouTube
  helper와 세션 재실행 검증을 재사용합니다. 일반 상태 API에는 쿠키·계정 신원·
  카카오 비밀 URL을 넣지 않으며 복사 요청은 Ellie의 명시적 same-origin action입니다.
  로그인 창은 LeetCode :96 / YouTube :97 / ChatGPT :98과 각각의 loopback 포트를
  사용하며 같은 대시보드 주소로 static/WebSocket 연결을 중계합니다. 새 방·봇·
  profile·상시 서비스·일정은 추가하지 않습니다. 인증 표시와 자료 갱신 오류를 구분합니다.
  실제 받은 힌트와 생성된 복습 힌트를 구분합니다. 풀이 요약은 실제 Accepted
  코드를 필수로 요구하며 노트로 구현을 대신하지 않습니다. 코드 없는 완료 항목과
  이전의 notes-only cache는 준비 대기로 남습니다. 계정 인증 실패 시 공개 완료
  기록은 유지하면서 재로그인 필요를 표시하며, 재연결 후 누락 코드를 가져와
  요약을 준비합니다. 별도의 학습 완료 기록은 유지합니다.
  모니터 없는 DGX에서는 `leetcode_browser_login.py`가 기존 YouTube desktop
  runtime을 재사용해 Jun 버튼으로 임시 수동 로그인 창을 엽니다. 개인 PC의
  Windows/Mac 브라우저에서 대시보드와 같은 주소로 화면과 입력을 전달하며
  모니터나 SSH 포트 전달이 필요하지 않습니다. WebSocket Origin을 검증합니다.
  bounded transient user unit이 요청·SSH 종료 이후에도 창을 유지하고
  중복 실행은 기존 창을 재사용합니다. 진단 로그는 owner-only로 저장합니다.
  loopback :18782 및 :15903, 별도 display :96을 사용하고 15분 후 종료합니다.
  로그인 Chromium은 자동화 launcher 대신 일반 native process로 실행하고,
  loopback CDP로 발급된 LeetCode cookie만 읽습니다. 로그인 조작은 사용자에게
  맡기며 User-Agent나 automation property를 바꾸지 않습니다. Google의 승인 여부는
  별개입니다. 임시 수동 로그인 Chromium에는 `--password-store=basic`을 적용하여
  DGX desktop keyring 대기로 쿠키 조회와 Playwright attach가 막히고 15초 후
  noVNC까지 종료되는 문제를 해결합니다. 설정은 삭제되는 임시 profile에만 적용하며
  기존 Playwright 쿠키 확인·동일 계정 검증·종료 처리를 유지합니다. 로그인 창이
  실패하거나 만료되면 Jun에서 다시 열어야 합니다. 현재 LeetCode의 `signin_btn`
  버튼과 이전 submit 버튼을 모두 인식합니다. 실제 noVNC 화면 연결과 20초 이상
  유지, 설정된 비밀번호의 동일 계정 로그인 및 제출 코드 동기화 `ok`를 확인했습니다.
  Google이 거부하면 PC의 평소
  Chrome에서 로그인한 LeetCode의
  LEETCODE_SESSION을 Jun의 마스킹 입력으로 연결할 수 있습니다. 값은 stdin으로
  검증 CLI에 전달하고 브라우저 저장소나 명령 인자에 남기지 않습니다. 입력은
  제출 즉시 비우며 같은 계정 검증 후에만 저장하고 background 코드·요약 갱신을
  시작합니다. 로그인 대기 중 동기화는 작업실을 막지 않습니다. 재시작 시 TIME_WAIT
  연결을 활성 listener로 오인하지 않습니다.
  로그인과 계정 검증 후에만 세션을 저장하고 desktop 종료 뒤 코드·요약을 갱신합니다.
  기존 Jun 작업실에 로그인 준비 상태를 표시하며 새 profile·gateway·상시 서비스·
  room·일정은 추가하지 않습니다. LeetCode 발급 세션의 수명은 서버 정책입니다.
  정상 동기화 응답에서 서버가 재발급한 세션·CSRF cookie는 같은 계정으로
  재검증한 뒤 저장합니다. 삭제 cookie나 익명 세션으로 기존 자격을 덮어쓰지
  않으며, signed cookie의 기간을 로컬에서 바꾸지 않습니다. 서버 갱신은 따르지만
  로그아웃·강제 만료·추가 인증을 무기한 피할 수 있다는 보장은 없습니다.
  선택적으로 `LEETCODE_LOGIN` / `LEETCODE_PASSWORD`를 process 환경이나
  `~/.hermes/leetcode-login.env`(0600)에 설정하면 전체 source sync의 인증 실패 시
  기존 browser runtime으로 자동 재로그인을 시간당 최대 1회 시도합니다.
  격리된 headless worker는 90초 제한과 process-group 종료를 적용하며,
  동일 계정 인증 후에만 세션을 저장하고 코드 수집을 이어갑니다. 실패 시 기존
  세션·코드를 보존합니다. 통계 전용 갱신은 로그인하지 않고, 비밀번호는 명령
  인자·로그·snapshot·Telegram·Observatory 응답에 넣지 않습니다.
  11월 15일 실제 DGX 확인에서는 로그인 폼 전에 Cloudflare 확인 화면이 나와,
  환경변수 설정만으로 무인 복구가 보장되지는 않습니다. CAPTCHA·MFA·OAuth는
  사용자가 완료합니다. 기존 Coding 방·profile·cron의 내부 자료 복구이며 새
  agent·방·서비스는 추가하지 않습니다. 풀이 기록의 연결 설정 이동 버튼과 실제
  맨 아래 계정 카드 안내를 맞췄고, 로그인 링크에 포커스가 있어도 상태를 계속
  확인하여 연결 완료 후 작업실을 갱신하고 오래된 재로그인 문구를 없앱니다.
  `data/interview/leetcode_reviews.json`에 owner-only cache를 저장하며 코드·학습
  근거·계정 변경 시 요약을 갱신합니다. 클릭은 cache 조회이며, 기존 06:35
  유지보수 cron과 작업실 background refresh가 요약을 미리 준비합니다. 새 profile,
  bot, room 또는 일정은 만들지 않습니다.
  Rina 작업실에는 긴 문장 원문 및 중복을 제외한 짧은 문장·표현 후보 최대 4개를
  타임스탬프·듣기 링크와 함께 표시합니다. 오늘 준비 전에는 최신 저장 자료를 실제
  날짜와 함께 보여주고, 현재 자료와 별도 필드로 구분합니다. 준비 실패 시에도 유효한
  최신 보관 자료를 읽습니다. 주말 복습 영상의 원문 문장도 작업실에 표시합니다.
  화면 조회는 기존 자료만 읽으며 새 영상·대본 다운로드나 일정 변경을 유발하지 않습니다.
- 2026년 12월 2일 Min Stack Accepted부터 문제별 Ask Leet의 사용자 메시지와 답변을
  `data/interview/leetcode_ask_leet.json`에 계정별 근거로 저장합니다. 기존 06:35
  LeetCode 갱신과 Jun의 백그라운드 갱신이 이후 Accepted 문제를 확인합니다.
  **Jun → 풀이 기록 → 문제 → Ask Leet**에서 원문을 볼 수 있으며, Jun은 문제별
  복습과 관련 질문에 이 대화와 실제 제출 코드를 사용합니다. 갱신 실패 시 저장된
  원문을 보존합니다.
- 레거시 `import-coding-history --file PRIVATE_JSON`은 선택 프로젝트에 속한 ChatGPT
  cache의 질문·힌트와 LeetCode의 실제 Accepted 시각을 검증해 `external_coding`에
  배운 점·원문·출처를 저장합니다. 알려진 커리큘럼 문제는 완료 처리하고 다음 신규
  문제 선택과 선행 조건에 반영합니다. 명시적 복습 과제와 기존 평가 이력은 보존하며,
  시간·자신감·독립 풀이·수치 힌트 단계가 없으면 평가 통계를 만들지 않습니다.
  동일 import는 중복되지 않고, 충돌·잘못된 근거는 batch 전체를 저장하지 않습니다.
  기존 LeetCode 작업실에서 새 과제와 원문 링크를 먼저 보여줍니다. 실제 힌트와 배운 점은
  **풀이 기록**에서 확인합니다. 기존 coding 작업실과 소유 profile을 재사용합니다.
  문제를 언급한 작업실 채팅에도 해당 배움을 전달하므로 제출 코드가 없어도
  실제 질문·힌트 기준으로 설명할 수 있습니다.
  Jun의 **풀이 기록**에서 LeetCode 전체 해결 수, Easy / Medium / Hard 집계,
  문제별 풀이 요약과 실제 제출 코드를 함께 확인합니다. 연결 상태는
  **기업 자료 · 설정 → 계정·연결 설정**에서 확인합니다.
  모든 작업실에서 캐릭터 소개를 작업실 제목 옆의 작은 상단 카드로 옮기고,
  아래 현재 작업은 기본으로 전체 너비를 사용합니다. 상단 **LLM 채팅 열기**로
  펼친 대화는 확보된 높이에서 이력을 독립적으로 스크롤하고 입력창을 유지합니다.
  데스크톱에서는 현재 작업과 나란히, 작은 화면에서는 대화·작업을 위아래로
  표시합니다. 작업실에서 Escape는 열린 대화창의 입력창으로 돌아갑니다.
- 기존 `interview-prep` 스킬 안에서 동작하며, `stage.py`가 standalone helper와
  `references/coach_catalog.json`을 그대로 배포합니다. 모델/엔진 구성은 현재
  Qwen3.8 Flash-Next 4비트 llama.cpp 64K 설정을 공유합니다.
- Jun의 **Core Curriculum**은 Array / HashMap / String 6개, Two Pointers 6개,
  Sliding Window 6개, Stack / Queue 4개, Tree / BST / BFS / DFS 10개,
  Graph / BFS / DFS 10개, Heap / Priority Queue 6개, Binary Search 6개로
  대표 문제 54개의 기록을 보여줍니다. 입문용 Easy 14개와 주력 Medium 40개로
  구성합니다. 선택·변형·복습도 Easy와 Medium으로 운영하며 기존 Hard는 기록에
  보존합니다. **Optional Curriculum**의 Intervals / Sorting,
  Prefix Sum, Linked List, Backtracking은 각각 2개이며 주제를 직접 선택해 풉니다.
  Dynamic Programming은 Climbing Stairs부터 시작하는 5문제 묶음으로 열 수
  있습니다. Core 대표 54개를 마치면 남은 DP를 배정합니다. Practical Coding은
  별도 실무형 트랙으로 표시합니다.
- Tree는 Maximum Depth, Invert Binary Tree, Diameter of Binary Tree 순으로
  시작하고 Graph는 Number of Provinces, Number of Islands 순으로 시작합니다.
  두 블록의 신규 문제는 커리큘럼에 표시된 순서로 배정합니다. 12월 1일 6개월
  Premium 자료에서 두 블록의 Google 일치는 18→20개, 14개 기업 전체 일치는
  89→97건입니다. Tree와 Graph의 복습 초기 가중치는 각각 20%입니다.
- Core 8개와 Optional 4개 주제에 Easy 기초 15개를 별도로 둡니다. Jun은 풀이
  링크 앞에 짧은 개념과 예제를 보여주고, 관련 문제가 완료되기 전에 기초를 먼저
  배정합니다. Tree BFS는 111번의 큐 순회, 637번의 레벨별 평균, 102번의
  레벨 묶기, 199번의 응용 순서로 진행합니다. 기초 진행률은 Core 대표 문제
  진행률과 별도입니다.
- **Jun → 커리큘럼 → 유형별 5문제**는 DP 5문제를 포함한 150문제를
  풀이 패턴이 비슷한 30개 묶음으로 보여줍니다. Tree BFS, 재귀 DFS, BST와
  고정·가변 윈도우 등의 목록에서 문제 링크, 완료 수, 복습일을 볼 수 있습니다.
  해시의 빈도·누적 상태, 2D 배열의 순회·제자리 변경, 문자열의 인덱스·경계도
  각각 Easy부터 시작하는 5문제 묶음입니다.
  각 묶음의 **면접 팁 · 한국어 / English**를 펼치면 유형 판단, 풀이 접근,
  시간·공간복잡도, 말로 연습할 문장을 두 언어로 볼 수 있습니다.
  전체 커리큘럼을 열면 오늘 학습에 표시된 문제가 속한 카테고리와 묶음이 자동으로 펼쳐집니다.
  **배정 순서 · 스킵 기록**에서 기존 커리큘럼과 과제 전환 기능을 사용합니다.
- 유형 묶음 두 개를 완료할 때마다 **오늘 학습**과 기존 코딩 배정에서
  유형을 숨긴 **기업 기출 Medium 진단**을 엽니다. 완료한 유형에 해당하는
  Medium 후보를 최신 6개월 Premium 목록과 대조합니다. 이미 배정한 문제와
  저장된 Accepted 문제는 제외합니다. 익숙한 문제를 제외하면 같은 차례에서
  다른 문제를 열 수 있습니다. 결과에는 35분 내 독립 풀이, 경계 조건
  테스트와 시간·공간 복잡도 설명 여부가 반영됩니다.
- Jun의 **LeetCode Premium 출제 제보**는 사용자가 Chrome Extension에서 저장한
  원본 CSV를 감지합니다. DGX Downloads와 전용 수신 폴더를 기존 David 프로필의
  `leetcode-company-import`에서 15분마다 확인합니다. 다른 PC는 Jun에서 폴더를
  연결하거나 원본을 직접 등록할 수 있습니다. 기존 Jun room과 LeetCode Telegram을
  사용하며, 과거 스케줄 실행은 해당 작업실의 백그라운드 작업으로 분류합니다.
- **대상 기업과 갱신 간격**은 Export 가능하지만 등록된 CSV가 없는 회사와
  확장 프로그램에 없는 회사를 보여줍니다. 기본 대상에는 Airbnb, DoorDash,
  TikTok, Bloomberg, Databricks, Stripe, Pinterest 등도 포함됩니다.
- `interview_progress.py`는 파일명에서 회사·기간·Export 날짜를 읽고
  `title_slug,url,is_outdated` 행 순서와 전체 유효 문제 수를 정규화합니다.
  원본은 `company-exports/`, 등록 이력과 추천 전후는
  `leetcode_company_evidence.json`에 보관합니다. 대상 기업과 갱신 주기 기본
  14일은 작업실에서 설정할 수 있습니다. 문제·회사마다 한 기간의 순위를 쓰며,
  최신 정상 스냅샷을 기준으로 추천·복습을 갱신합니다.
- Priority Score의 기본값은 순위·최신성 30%, 공통 기업 20%, 대표성 20%,
  취약점·복습 25%, 난이도 5%입니다. 비교 가능한 기업 근거가 쌓이면 유형
  순서를 조정하며, 진행 중 과제와 Core 54문제의 완료 이력은 이어갑니다.
- Core 대표 문제는 여러 회사의 동일 기간 Premium 목록에서 확인된 범위와
  목록 크기로 정규화한 순위를 비교해 검토합니다. 학습 이력이 없는 자리에서
  핵심 패턴을 유지하며 교체하고, 기존 문제는 핵심 변형으로 남깁니다.
- 적응형 복습의 초기 가중치는 Tree, Graph, Array / HashMap / String 각각 20%,
  Two Pointers와 Sliding Window 각각 10%, Heap 8%, Binary Search 7%,
  Stack / Queue 5%입니다. 엔진은 복습 경과 시간, 취약점, 독립 풀이율 및 힌트
  의존도를 적용합니다. 대표 문제 뒤에는 핵심 변형과 Blind Review를 이어갑니다.
  주제별 숙련도는 최근 평가에서의 독립 풀이율, 35분 내 독립 풀이 및 변형 풀이로
  표시합니다. 표현은 코딩하면서 영어로 연습하고 실제 진행 여부를 선택해 기록합니다.
- **스킵 기록 → 다시 풀기**는 원래 과제, 힌트, 해설 열람 기록을 보존합니다.
  주제 전환은 진행 중인 과제와 타이머를 일시정지합니다. 기존 coding room,
  Telegram 목적지와 `coach_state.json`을 공유하며 문제 ID로 진행률을 집계합니다.
  즉시 복습은 **복습하기**나 **Blind Review**에서 열 수 있습니다.

- 설계 코치는 General 40% / ML 25% / LLM·Agent 35%를 초기 목표로 하며,
  완료 이력·점수·반복 실수와 취약 주제를 반영해 다음 시나리오를
  결정합니다. 기본은 Standard senior이며 최근 4.0 이상이 2회 연속일 때만
  한 단계 올리고, 2.75 미만이면 한 단계 낮춥니다.
- 설계 순서는 문제 → 명확화 → 제안 설계 → 면접관 추가 질문 →
  10개 공통 + track별 세부 rubric 평가 → reference design입니다.
  완료되지 않은 인터뷰는 다음 주에도 계속하며, 같은 ISO 주에 두 번째 신규
  문제를 만들지 않습니다. 피드백 전에는 reference design을 열 수 없습니다.
- 새 cron push는 날짜별 assignment일 뿐 완료가 아닙니다. 실제 결과를 받은 후에만
  `~/.hermes/data/interview/coach_state.json`에 기록하고 커리큘럼을 진행합니다.
- 코딩은 날짜·문제·패턴·시간·독립 해결 여부·최고 힌트·해설 열람·자신감·교훈·복습일을
  기록합니다. 설계는 원본 답변·추가 질문/답변·10개 공통 rubric·ML 6개 또는
  Agent 8개 추가 rubric·강점·취약점·실수·review topic을 1–5 근거 점수와 함께 기록합니다.
- 해설 열람/자신감 ≤2/힌트 3단계 → 2일, 힌트 2단계 또는 자신감 3 → 7일,
  독립 해결/자신감 ≥4 → 21일. 예전 기준으로 잡힌 미도래 힌트 3단계 복습일은
  `refresh-coding-review-dates`로 앞당깁니다. 대표 문제 진행 중에는 정기 과제와 별도
  복습 요청을 운영합니다. 대표 문제 이후에는 정기 슬롯에서 핵심 응용과 복습을
  함께 운영합니다. 설계는 최저 차원
  점수/자신감을 기준으로 같은 간격을 적용하고 일요일에 전달합니다.
- 힌트는 관찰 → 알고리즘/자료구조 → 의사코드 순서로 요청당 하나씩 제공합니다.
  전체 해설은 3단계 이후 다시 명시적으로 요청해야 합니다.
- Python 표준 라이브러리만 사용하며 runtime scraping/cookies/network 의존성이 없습니다.
  파일 잠금 + atomic replace로 저장하고 동일 assignment 결과 재시도는 중복 기록하지
  않습니다. 기존 MLE `progress.md`와 트렌드 cache는 계속 유지합니다.
- 선택적으로 `leetcode_sync.py login --headed`이 임시 local GUI Chromium을 열어
  사용자가 Cloudflare/MFA와 로그인을 직접 완료하도록 합니다. 임시 profile은 삭제되고
  비밀번호는 저장하지 않습니다. snapshot은 최근 문제별 최신 Accepted 실제 코드도
  owner-only로 보관해 과거 풀이 설명에 쓰며, headless 로그인은 Cloudflare를 우회하지 않고 차단을
  명시하며, GUI가 없을 때 숨김 세션 입력 `connect`가 fallback입니다. `0600` 세션 파일과
  별도 `0600` 풀이 snapshot을 만들며 코드 제출·계정 변경은 없습니다. 매일 06:35 cron과
  Coding Coach 직전 동기화가 최근 정답/난이도별 해결 수를 갱신하고 LeetCode Gym
  Observatory 입장·다시 불러오기는 `sync --stats-only`로 최대 분당 한 번 동기화한 뒤
  같은 화면 요청에서 최신 커리큘럼 완료 상태와 계정 풀이 수를 표시합니다.
  보고하지 않은 풀이도 전체 해결 수에 포함하고 코치 완료 기록은
  별도로 유지합니다. 제출 코드 수집 실패에도 계정 통계는 갱신하고 계정 조회 실패는
  마지막 저장 시각과 갱신 실패를 표시합니다. 작업실 입장 시 최대 5분마다
  `sync --missing-only`를 백그라운드로 실행해 보고하지 않은 최근 문제의 Accepted
  코드도 내려받고 기존 문제 코드를 누적 보관합니다. 실제 코드 보관 수·수집 시각·
  세션 만료 오류를 표시하고 웹 캐릭터 및 Telegram 작업실 대화에 일치하는 코드를
  제공합니다. 공개 풀이 수 조회 성공이 비공개 코드 접근 성공을 뜻하지는 않습니다. 안전한 필드만 제공하며 백그라운드 동기화 세션은 archive 검색에는
  남지만 전체 및 LeetCode Gym 최근 기록과 최신 세션 카드에서는 숨깁니다.
- 일요일 18시 보고서는 월요일부터의 완료 세션, 신규/복습, 평균 시간, 힌트/해설 사용,
  최신 취약 패턴, 설계 주제, 최저 설계 차원과 다음 주 집중 영역을 논문 리뷰에 합칩니다.
  CLI 배포/기록 예시는 README의 Interview study coach 절을 참조합니다.

### Career Cash 보상 UX

- 코딩 `$30`, 시스템 설계 `$45`, 영어 SRS 수행일 `$10`, 논문 완독 `$20`을
  기존 완료 데이터에서만 지급합니다. 하루 한 영역이면 일일 미션 완료, 서로
  다른 두 영역이면 `$15` 콤보입니다.
- 주간 미션은 코딩 3회·설계 1회·영어 3일·논문 1편이며 모두 충족하면 `$150`을
  지급합니다. ledger ID와 파일 잠금/atomic replace로 중복 지급하지 않습니다.
- 오피스 중앙 HUD에는 잔액·연속 달성·다음 가상 오퍼 진행률이 표시됩니다. HUD를
  클릭하면 다음 카드까지 남은 CASH, 활동별 획득액·주간 진척·콤보/주간 보너스와
  해당 작업실 바로가기를 확인할 수 있습니다.
  새 보상은 담당 캐릭터의 점프와 코인 샤워, 담당 캐릭터→Hermes 축하 말풍선으로
  시각화되며 모션 감소 설정에서는 장식 애니메이션을 멈춥니다.
- `$250/$500/$1000/$2000`에 recruiter/onsite/offer 테마의 게임 카드가 열리지만
  실제 현금이나 채용 연락이 아님을 UI와 Telegram에 항상 표시합니다.
- 여러 학습 room의 완료를 합치는 낮은 빈도의 HQ 요약이므로 기존 David profile,
  private Telegram, Hermes HQ room을 재사용합니다. 새 profile·gateway·bot·빈 room은
  만들지 않았고 21:25에 새 보상이 있을 때만 한 번 알립니다.

### 실시간 트렌드 수집 (interview_trends.py)
- **HN Algolia API**: 포인트 임계값 + 최신 윈도우로 고품질 ML 인터뷰 담론 수집
- **GitHub Search API**: stars·recency 기준 뜨는 인터뷰 준비 레포 + ML 툴링
- **Hermes paper catalog**: frontier 필러 grounding (매일 갱신되는 arXiv/HF 메타데이터)
- **소스 라운드로빈 랭킹**: GitHub 별점이 HN/논문 신호를 압도하지 않도록 소스별 인터리브
- 네트워크 실패 시 graceful degradation — 드릴이 절대 깨지지 않음, ~7초 소요

### 멱등 부트스트랩 (재현 가능한 설정)
- `stage.py`의 deep-merge + backup 방식 → 리포지토리가 항상 런타임의 진실 원천
- 실험적 설정을 시도 후 재설치해도 기억과 기존 설정이 보존됨

### 검증 후 자동 commit/push
- Codex `Stop`과 Cursor `stop` 훅이 동일한 Python 구현을 공유
- allowlist 경로만 stage하고 secret·runtime·DB·모델·binary asset 제외
- `pytest -q` 성공 후에만 Conventional Commit 생성
- upstream push 실패 시 `.git/codex-auto-commit.log`에 원인을 남기고 다음
  Stop 이벤트에서 재시도

---

## 정리

이 프로젝트는 **"오늘 더 좋은 에이전트"** 를 목표로 두 트랙이 동시에 진행됩니다.

1. **하드웨어/엔진 트랙** — 같은 128GB GPU에서 더 빠르고 품질 좋은 추론을 얻기 위해 vLLM + 양자화 기술을 지속 업그레이드합니다.
2. **소프트웨어/기억 트랙** — Hermes의 장기 기억과 스킬 선언형 구조를 활용해, 대화가 쌓일수록 David의 목표(Staff MLE 취업, 연구 동향, 영어 향상)에 더 맞춤화된 파트너로 성장합니다.
3. **실시간 데이터 트랙** — 정적 시드 데이터(question-bank.md 등)를 라이브 신호(HN, GitHub, arXiv)로 대체해, 에이전트의 지식이 항상 현재 시점을 반영하도록 합니다.

### 2026-10-03 모델 진단 안전 경계

`local-model/eval/guarded_diagnostic.py`는 CPU 전용 진단을 별도 systemd
cgroup에서 실행합니다. 기본 RAM 상한 1GiB, 스왑 금지, 90초 제한과 운영
메모리 12GiB 여유를 적용하고, 자체 진단만 중단하며 fsync 로그를 남깁니다.
`gguf_metadata.py`는 큰 tokenizer 배열이나 가중치를 mmap하지 않고 필요한
헤더·텐서 형태만 읽습니다. 3개 shard 검증은 최대 약 4.54MiB로 완료됐습니다.
이 내부 진단은 사용자 대상 일정·상태·대화가 없어 Observatory room이나
새 Hermes profile/서비스를 추가하지 않습니다. GPU 드라이버 및 호스트 종료를
보장해서 막는 경계는 아닙니다. 종료 당시 무제한 읽기의 메모리 부담은
재현했으나 재부팅의 최종 원인은 아직 미확정입니다.
Flash에는 CPU에서 해시를 계산하는 모델 내부 PLE n-gram이 실제로 존재합니다.
추측 디코딩의 `speculative=false`와 구분해야 하며, 합성 CPU 해시 실험의
약 8.6ms는 실제 embedding 조회·복사·GPU 연산 시간을 포함하지 않습니다.
세부 증거와 사용법은 [진단 사고 보고서](benchmarks/flash-prefill-diagnostic-incident-2026-10-03.md)에 있습니다.

현재 전체 `pytest -q` 검증에는 ChatGPT 선택 branch·Unicode 검색·원자적 교체·
ZIP 경로 격리·credential 오류 출력 방지 및 HQ source 상태 검증도 포함됩니다.
2026-10-04 Codex quota 복구·writer 충돌·최종 상태 재확인 검증 후 전체
638개 테스트가 통과했습니다. 이후 코딩 대화 학습 import·원자적 거부·중복 방지·
커리큘럼 진행·작업실 경과일·학습 근거 전달 검증 이후 Jun 풀이 집계를 상단으로
옮기고 모든 작업실의 상단 소개·확장 대화 배치를 적용한 변경까지 전체 666개가
통과했습니다. 이후 일일 프로젝트 script cron·부분 원문 병합·게시 rollback·Jun 최신
완료 근거와 통합 작업실 기록 검증까지 전체 680개가 통과했습니다.
Jun 사전 풀이 요약의 근거 변경·Accepted 코드 freshness·실패 보존·동시 실행
잠금·background provider 경계 및 재인증 상태·실제 코드 필수 조건을 포함한
원격 계정 재연결·CSRF 전달·동일 계정의 서버 cookie 갱신 검증까지 포함한
현재 전체 테스트는 1,060 passed입니다. 7개 작업실의 빠른 답변 요청 범위,
현재 질문·근거 보존과 HQ 전체 문맥 검색 지시를 검증합니다.
작업실 타이머의 시:분:초 표시와
시간 경계·24시간 이상 누적·일시정지/재개·초기화 검증을 포함합니다.
카카오 연결 알림의 부분 경로 지연·지속
장애/복구 확인·알림 간격 제한을 검증하는 15개 회귀 사례와 작업실 채팅의
기본 숨김·열기/접기·초안 보존·방 이동 시 초기화를 검증하는 사례를 포함합니다.
실행 중인 UI도 Chromium에서 1440px·820px·390px의 7개 작업실 전체를
확인하여 기본 전체 너비와 대화 열기/접기, 배치·포커스·초안 보존을 검증했습니다.
LeetCode 환경변수 자동 로그인·동일 계정 검증·실패 보존·시간당 시도 제한·worker
시간 초과 종료·보안 확인/외부 redirect 중단·비밀번호 출력 방지 및 재연결 UI의
추가 23개 사례를 포함합니다. 실제 Chromium에서 연결 설정 이동과 로그인 링크
포커스 중 상태 갱신, 성공 상태 모의 응답 후 오래된 경고 제거도 확인했습니다.
기존 카드 실험 export 12개 테스트는
완료 조합·해시·개인 정보·정답 분모·unknown·시각·안정적 ID를 검증합니다.
추가 8개는 이동한 폴더 검색, 사용자 정답 CSV 보존/새 행 추가, 도감 타입과 TCG
타입의 분리 채점, 원문을 보존하는 이미지 경로 복구, 프롬프트 간 dataset ID 공유를
검증합니다.
추가 18개는 ROI 경계/실제 픽셀 보존, 독립 범례 요청의 두 필드 계약, 번호 형식
거부와 prefix/leading zero 보존, parent 원문/이름/HP, 합산 지연/라벨 출처,
11개 참조 아이콘 추출과 범례/ROI 실험의 개인정보 제외를 검증합니다.
추가 19개는 11타입 카드 선택/인쇄 번호 규칙, 면적 기반 구도·업스케일 금지,
재현 가능한 손상·원본 보존, offline preparation, fsync 결과 재개·정답 비노출,
손상 강도에 따른 export identity와 출처별 metadata를 검증합니다.
추가 4개는 합성 실험의 전후 비교에서 이미지 해시·설정·누락된 조합을 검사하며,
추가 8개는 Wilson 구간의 0%/100% 경계에서 그래프 오차 막대가 음수가 되지 않도록 검증합니다.
실제 새 합성 평가 30장×32조건=960회는 오류 0건으로 저장·검증됐고,
Langfuse의 32 experiments/960 items/10,560 scores를 readback까지 확인했습니다.
합성 run의 `report`는 저장된 30장 정답을 사용해 출처별 표·그래프를 재생성합니다.
카드 Vision 평가의 원본 보존·EXIF·HEIC,
픽셀 예산/업스케일 금지, 정답 분모, 오류/unknown 구분, API 원문/재시도 금지,
idle/memory guard, 손상된 JSONL 마지막 행 복구, 중복 크기 쌍 제외,
재채점과 비교 거부를 포함한 37개 테스트가
추가됐습니다. ChatGPT 화면 빈 줄 변화의 안전한 부분 병합,
코드 공백 변경 거부·중복 장애 키 이전·최신 성공 근거 우선순위도 검증합니다.
Jun 스킵/재개·주제 왕복·Hard 끝 전환·
힌트 노출 보존·stale 요청·목록 렌더링과 외부 연결 장애/복구·알림 중복 방지·
전송 실패 재시도·개인 자료 제외·기존 홈 라우팅·카카오 probe를 포함합니다.
gateway 재시작 원인·해결 방법 알림,
systemd 종료 상태 구분, 중복 알림 방지, 프로필별 전송과 실패 재시도를 포함합니다. 카카오 터널의 현재 invocation 식별,
피드백을 저장하지 않는 공개 연결 검증, 비밀 URL 원자 저장·실패 보존 및
고정 주소 재사용·Ellie 상태 표시·Funnel 공개 DNS와 내부 MagicDNS 분리,
공개 IP로의 연결·hostname TLS·빈 probe body 검증과 공개 IP 순서/부분 지연,
지속 장애·안정 복구 확인, 검사 공백 및 6시간 알림 제한 회귀 검증을 포함합니다.
현재 DGX의 영어 피드백 공개 수신은 고정 Tailscale Funnel HTTPS :10000을 사용하며,
최초 설치 때 두 공개 ingress IP에서 약 160ms의 실제 Kakao schema 응답을
확인했습니다. 10월 26일에는 한쪽 TLS가 4초 검사를 초과하고 약 9.9초 뒤
연결되는 현상을 재현하여, 단일 IP 검사에 따른 장애/복구 알림 반복을 수정했습니다.
기존 Quick Tunnel은 비활성화됐고 서버·Funnel은 재부팅 후에도 자동으로 재개합니다.
카카오 관리자센터의 URL 교체·배포 후 10월 7일 23:06:36·23:06:53 PDT에
실제 피드백 두 건의 HTTP 200 응답과 개별 원문 파일 저장을 확인했습니다.
이 검증은 카카오 수집 경로 복구를 확인하며, SRS 분석 완료를 의미하지 않습니다.
서버 해제 시각·자정 넘김·기존 예약 migration과
David·English 자동 tracing의 도구 인자 제외,
session 묶음과 visible TTFT 처리 검증을 포함합니다.

2026-10-04 대화 streaming·Langfuse private 설정·numeric score 검증 후 전체
`pytest -q`는 549 passed입니다. 웹 helper와 office client의 배포 및 health를
확인했고 공유 model PID, 요청당 128K와 두 슬롯을 유지했습니다.
