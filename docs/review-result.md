# 검토 결과 (`docs/review-result.md`)

- **검토일**: 2026-11-03
- **검토 기준**: `docs/requirements.md`, `docs/next-task.md`(커밋 `803e671`), `docs/implementation-result.md`
- **검토 대상**: `main` 브랜치의 커밋되지 않은 변경 6개 파일 (`git diff` 기준, +263/−40)
  - `main.py`, `report.py`, `summarizer/openrouter_client.py`
  - `tests/test_main.py`, `tests/test_report.py`, `tests/summarizer/test_openrouter_client.py`
- **검토자 원칙**: 소스코드는 수정하지 않았다. 재현 확인은 별도 실행으로만 수행했다.

---

## 1. 종합 판정

| 항목 | 결과 |
|---|---|
| 명세(next-task) 기능 요구사항 | **충족**. 시그니처, 키 이름, 문자열 포맷, 하위 호환을 명세대로 구현함 |
| 완료 조건(DoD) 1~6 | **충족** (아래 2절) |
| 테스트 실행 | `python3 -m pytest tests/ -q` 결과 **96 passed, 1 warning** (검토자가 직접 재실행해 확인함) |
| 머지 가능 여부 | **조건부 승인**. 아래 R-1(중간)은 머지 전 수정을 권장하고, R-2(범위 밖 변경)는 문서 정리가 필요함 |

---

## 2. 완료 조건(DoD) 대조

| DoD | 근거 | 판정 |
|---|---|---|
| 1. `collect_all`이 `us_market`/`kr_market`/`news`를 호출하지 않음 | `main.py:11` import 제거, `main.py:34-36` collectors에 `economic_cal`만 남음. 테스트 `test_collect_all_runs_only_active_collectors`, `test_collect_all_with_empty_symbols` | 충족 |
| 2. `related_news`/`position`/`fundamentals` 첨부, `None` 제외 | `main.py:109-128`. 테스트 `test_attach_related_news_filters_keys_and_preserves_inputs`, `..._handles_errored_fundamentals`, `..._handles_missing_or_errored_positions` | 충족 |
| 3. `format_position_summary` 포맷 | `report.py:20-36`. 테스트 `test_format_position_summary_*` 4건 | 충족 |
| 4. 요약 줄 포함/생략, 기존 출력 동일 | `report.py:53-73`, `report.py:106-109`. 테스트 `test_report_calls_without_context_preserve_output` | 충족 |
| 5. 전체 테스트 통과 | 96 passed | 충족 (아래 참고 1) |
| 6. 결과 보고서 작성 | `docs/implementation-result.md` 존재 | 충족 |

> **참고 1**: 로컬에는 `python` 명령이 없어 `python3`로 실행했다(검토자 환경도 동일). CI(`.github/workflows/daily_report.yml`)는 Python 3.11에서 `python -m pytest`를 실행하므로 DoD 문구와 일치한다. 로컬은 3.9.6이지만 `main.py`와 `report.py` 모두 `from __future__ import annotations`가 있어 `dict | None` 표기가 3.9에서도 문제없다.

명세 5.1·5.2에 정의된 테스트 9건이 모두 같은 이름으로 존재한다. 명세에 없는 보강 테스트(0 값 유지, 입력 불변성, 데이터 소스별 독립 처리, 빨강/노랑 모두 요약)도 추가되어 있다.

---

## 3. 발견 사항

심각도: **높음**(장애·오동작) / **중간**(특정 조건에서 장애) / **낮음**(품질·문서)

### R-1. [중간] `trailing_pe` 등이 숫자가 아니면 리포트 생성 전체가 실패함

- **파일**: `report.py:29-34` (`format_position_summary`), 호출 경로 `main.py:151-154` → `report.build_report` → `build_header`
- **근거**:
  - `collectors/fundamentals.py:54`는 `info.get("trailingPE")`를 형 변환 없이 그대로 저장한다. Yahoo Finance는 상황에 따라 `trailingPE`를 문자열 `"Infinity"`로 돌려주는 사례가 알려져 있다.
  - 검토자 재현 결과:
    ```
    format_position_summary({}, {"trailing_pe": "Infinity"})
    → ValueError: Unknown format code 'f' for object of type 'str'
    format_position_summary({}, {"trailing_pe": float("nan")}) → "PER nan배"
    format_position_summary({}, {"trailing_pe": float("inf")}) → "PER inf배"
    ```
  - 이 예외는 `build_email`의 LLM `try/except` 밖에서 발생한다. 그래서 `main()`의 최상위 예외 처리로 넘어가고, 수신자에게는 정상 브리핑 대신 **오류 알림 메일**이 발송된다. 이번 변경 전에는 `report.py`가 이 값을 포맷하지 않았으므로 **이번 변경으로 새로 생긴 장애 경로**다.
  - 참고로 같은 값은 `signals.py:100-104`(PER 밴드 판정)에서도 문제를 일으킬 수 있다. 다만 그쪽은 20개 이상의 샘플이 있어야 실행되는 기존 경로다.
- **수정 제안**:
  1. `format_position_summary`에서 각 값이 유한한 실수일 때만 출력한다. 예: `isinstance(v, (int, float)) and math.isfinite(v)`인지 확인하는 헬퍼 `_num(v)`를 두고, 통과하지 못한 항목은 건너뛴다.
  2. 근본적으로는 수집 단계(`collectors/fundamentals.py`)에서 숫자 필드를 `float`로 정규화하고 `"Infinity"`, `NaN`은 `None`으로 바꾸는 편이 낫다. 단, 수집기 변경은 이번 next-task 범위 밖이므로 별도 과제로 등록할 것.
  3. 테스트 추가: `test_format_position_summary_skips_non_numeric_values`에서 `"Infinity"`, `nan`, `inf`를 넣었을 때 예외 없이 해당 항목만 빠지는지 확인한다.

### R-2. [중간] 명세 범위 밖 변경(LLM 장애 대응)이 같은 작업에 섞여 있고, 요구사항 문서와 충돌함

- **파일**: `summarizer/openrouter_client.py:12-14`, `main.py:146-150`, `tests/test_main.py`(LLM 실패 테스트 2건), `tests/summarizer/test_openrouter_client.py:50`
- **근거**:
  - `docs/next-task.md` 2.3절의 `openrouter_client.py` 수정 범위는 "`SYSTEM_PROMPT` 규칙 추가"뿐이다. 그런데 실제로는 다음이 함께 변경되었다.
    - 무료 모델 3개 폴백 목록이 `MODELS = ["openrouter/free"]` 1개로 교체됨
    - `build_email`이 LLM 예외를 삼키고 안내 문구로 대체함
  - `docs/implementation-result.md` 33~50행에 범위 밖 장애 대응이라고 스스로 밝히고 있다. 하지만 `docs/requirements.md:44`는 여전히 "무료 LLM 모델 **폴백 체인**"이라고 적혀 있다. LLM 실패 시 해설 없이 발송한다는 정책도 요구사항 어디에도 없다.
  - 모델이 하나뿐이라 `interpret_signals`의 폴백 반복문(`openrouter_client.py:47-55`)은 사실상 의미가 없어졌다. 테스트는 모델 2개를 주입해 이 반복문을 검증하므로 통과하지만, 운영 설정과는 다른 조건이다.
  - 동작 자체는 타당하다고 판단한다. 해설이 실패해도 결정론적인 신호 리포트를 발송하는 것은 FR의 "숫자는 규칙 엔진이 만든다"는 원칙과도 맞는다.
- **수정 제안**:
  1. `docs/requirements.md`에 "LLM 해설 실패 시 신호·요약·일정·면책문은 그대로 발송하고, 해설 자리에 안내 문구를 넣는다"는 요구사항을 추가하고, 44행의 "폴백 체인" 설명을 갱신한다.
  2. 커밋을 둘로 나눈다. ① FR-01/FR-04 구현, ② LLM 장애 대응. 리뷰와 되돌리기가 쉬워진다.
  3. `openrouter/free` 하나만 의존하지 말고 `["openrouter/free", <검증된 고정 무료 모델 1개>]`처럼 2단 폴백을 유지하는 방안을 검토한다. 라우터 자체가 장애일 때를 대비하기 위함이다.

### R-3. [낮음] 같은 종목에 신호가 여러 개면 동일한 요약 줄이 반복 출력됨

- **파일**: `report.py:53-73`
- **근거**: `signals.py`는 한 종목에 대해 `ma200_cross`, `week52_high`, `volume_spike`, `valuation_band` 등 여러 신호를 동시에 낼 수 있다(`signals.py:40-116`). `build_header`는 신호 줄마다 요약을 붙이므로, 예를 들어 NVDA 노란 신호가 3개면 똑같은 `└ 52주 밴드 …` 줄이 3번 찍힌다. 명세(2.2절 "각 신호 줄 직후")를 문자 그대로 따른 결과라 명세 위반은 아니고, 메일 가독성의 문제다.
- **수정 제안**: 섹션(🔴/🟡) 안에서 종목별로 첫 신호에만 요약을 붙이거나(`seen` 집합 사용), 명세를 "종목별 1회"로 바꾼 뒤 구현한다. 어느 쪽이든 명세를 먼저 정한 뒤 테스트 `test_build_header_prints_summary_once_per_symbol`를 추가한다.

### R-4. [낮음] 요구사항 문서의 구현 현황표가 갱신되지 않음

- **파일**: `docs/requirements.md:114`, `docs/requirements.md:117`
- **근거**: FR-01은 "부분 완료 … 미사용 수집기를 여전히 호출 중", FR-04는 "미구현 (이번 구현 대상)"으로 남아 있다. 이번 변경으로 두 항목 모두 해소되었다.
- **수정 제안**: 머지와 함께 두 행을 "완료"로 갱신하고 비고에 이번 커밋을 적는다.

### R-5. [낮음] 테스트 보강 필요

현재 테스트는 명세의 정상·예외 케이스를 모두 다룬다. 다만 아래 위험은 검증하지 않는다.

| 누락된 검증 | 관련 파일 | 제안 테스트 |
|---|---|---|
| 숫자가 아닌 지표 값(`"Infinity"`, `NaN`) | `report.py` | R-1의 `test_format_position_summary_skips_non_numeric_values` |
| ⚪ 정상 종목 줄에는 요약이 붙지 않음 | `report.py:76-` | `build_header`에 신호 없는 관심종목을 넣고 `└`가 1개만 나오는지 확인 |
| LLM 페이로드가 실제로 JSON 직렬화 가능함 | `openrouter_client.py:37` (`json.dumps`) | `_attach_related_news` 결과를 `json.dumps`로 감싸 예외가 없는지 확인. 현재 테스트는 `interpret_signals`를 통째로 모킹해서 이 단계를 거치지 않는다 |
| 같은 종목 다중 신호 | `report.py` | R-3의 테스트 |
| `build_email`에서 리포트 생성(포맷) 자체가 실패하는 경우 | `main.py:151` | R-1 수정 후, 비정상 `trailing_pe`로 `build_email`을 호출해도 리포트가 생성되는지 확인 |

---

## 4. 명세와 다르지만 문제없는 부분 (참고)

- `ThreadPoolExecutor(max_workers=6)`가 `3`으로 줄었다(`main.py:41`). 동시에 실행되는 수집기가 최대 3개이므로 적절하다.
- `report.format_position_summary`의 오류 처리 순서가 명세와 약간 다르다. 명세는 "`None`이거나 `error`면 `{}`"이고, 구현은 `pos or {}` 처리 뒤 `error`를 확인한다. 결과는 같다.
- 수집기 파일(`collectors/us_market.py`, `kr_market.py`, `news.py`)과 그 단위 테스트는 명세대로 삭제하지 않고 보존했다.

---

## 5. 권장 조치 순서

1. **R-1 수정** 및 테스트 추가 (머지 전 권장)
2. **R-2** 요구사항 문서 갱신과 커밋 분리
3. **R-4** 구현 현황표 갱신
4. **R-3** 표시 정책 결정 후 반영 (다음 과제로 미뤄도 됨)
5. **R-5** 나머지 테스트 보강

---

# 검토 2: 개정 설계(FR-06 ~ FR-11)와 기존 코드·구현의 정합성

- **검토일**: 2026-11-28
- **검토 기준**: 개정된 `docs/requirements.md`, `docs/next-task.md` (둘 다 2026-11-28 10시에 수정되었고 아직 커밋 전)
- **검토 대상**:
  - 기존 코드 (`main` = `c6b1b40`)
  - 커밋하지 않은 FR-06~FR-09 및 R-1 구현 (2026-11-15에 작성, `docs/implementation-result.md`의 "2026-11-15" 절)
- **테스트**: `python3 -m pytest tests/ -q` 결과 **149 passed**
- **검토자 원칙**: 소스코드는 수정하지 않았다.

> **전제**: 구현(11/15)이 설계 개정(11/28)보다 먼저 이루어졌다. 그래서 구현은 개정 전 명세를 기준으로 하며, 개정에서 추가된 아래 항목은 구현되어 있지 않다.
> - FR-10 (메일 블록 설정, focus, discovery)
> - FR-11 (`publish.py`, `data/latest.json`, `dashboard/index.html`(A안), `config/*.json` v1/v2 동기화)
> - `/settings/report`, `/api/latest` 라우트

## 1. 종합 판정

| 항목 | 결과 |
|---|---|
| 기존 코드와 FR-06~09 구현의 정합성 | **양호**. 기존 인터페이스(`load_watchlist`, `save_watchlist`, `build_email` 3인자 호출)를 유지하며, 모든 테스트가 통과함 |
| 개정 설계와 기존 운영 구조의 정합성 | **충돌 있음**. 아래 D-1~D-3은 구현 착수 전에 결정이 필요함 |
| 권장 | D-1, D-2 결정 → D-3 문서 정리 → FR-10/FR-11 구현 순으로 진행 |

## 2. 발견 사항

심각도: **높음**(운영 또는 데이터 충돌) / **중간**(원칙·구현 불일치) / **낮음**(품질·문서)

### D-1. [높음] 공개 저장소에 개인 자산 정보가 노출됨
- **파일**:
  - `docs/requirements.md` FR-11-3 (A안: GitHub Pages에서 `data/latest.json`을 읽음)
  - `.github/workflows/daily_report.yml:45-55` (`stocksinfo.db`를 매일 커밋)
- **근거**:
  - `digitaltutor26/stocksinfo`는 PUBLIC 저장소다.
  - `data/latest.json`에는 보유종목, 평가금액, 손익이 담긴다.
  - `stocksinfo.db`에는 FR-07 이후 `transactions`와 `dividend_records`가 함께 저장된다.
  - 따라서 설계대로 운영하면 매매 원장 전체가 공개된다.
- **수정 제안**: 다음 중 하나를 결정해 요구사항에 명시한다.
  - ① 저장소를 비공개로 전환한다.
  - ② 개인 원장은 별도 DB(예: `portfolio.db`)에 두고 `.gitignore`에 추가한다. 이 경우 A안 대시보드는 비공개 저장소나 비공개 호스팅에서만 연다.

### D-2. [높음] `stocksinfo.db`를 두 곳에서 따로 씀 (바이너리 충돌)
- **파일**: `.github/workflows/daily_report.yml:47-55`, `web/app.py`의 `/portfolio/*` 라우트, 요구사항 FR-11-3의 `/push`
- **근거**:
  - Actions는 매일 스냅샷을 커밋하고 `git pull` 없이 `git push`만 한다.
  - 로컬 대시보드(B안)는 같은 파일에 거래를 기록한다.
  - 두 쪽이 어긋나면 SQLite 바이너리는 병합할 수 없어 한쪽 데이터를 잃는다.
  - 반대로 로컬 원장을 push하지 않으면, 운영 메일의 포트폴리오 섹션은 계속 비어 있다.
- **수정 제안**:
  - 스냅샷(Actions가 쓰는 데이터)과 원장(사용자가 쓰는 데이터)을 파일 단위로 분리한다.
  - 원장은 텍스트 형식(JSON/CSV)으로 관리해 git으로 병합할 수 있게 하는 방안을 검토한다.
  - 워크플로에 `git pull --rebase`를 추가한다.

### D-3. [높음] 설계 문서 안의 불일치
- **파일**: `docs/requirements.md` FR-07·FR-11, `docs/next-task.md` 1.1·2.2절
- **근거**:
  - "단일 진실 공급원"이라고 하면서, 보유수량과 평단가를 `config/watchlist.json`과 SQLite `portfolio_holdings` 두 곳에 저장한다.
  - 동기화 함수 이름이 세 가지로 다르다.
    - `sync_holdings_from_watchlist()` (requirements FR-07)
    - `sync_holdings_from_config()` (next-task 1.1)
    - `sync_holdings_from_watchlist_config(cfg)` (next-task 2.2)
  - 동기화 조건이 "거래 내역이 없는 종목만"이다. 그래서 거래 기록이 있는 종목의 수량을 A안에서 수정하면 알림 없이 무시된다. 이때 어느 쪽 값을 우선할지 정해져 있지 않다.
  - FR-11-1에 `load_watchlist_Config()` 오타(대문자 C)가 있다.
- **수정 제안**:
  - 보유 정보의 원본을 하나로 정한다. 권장안은 원장이며, JSON은 원장에서 파생해 읽기 전용으로 둔다.
  - 함수 이름을 하나로 통일한다.
  - 두 쪽 값이 충돌할 때의 규칙(거부, 경고, 조정 거래 생성 중 하나)을 명시한다.

### D-4. [중간] 기존 핵심 설계 원칙이 요구사항에서 삭제됨
- **파일**: `docs/requirements.md` 1절 (`git diff`로 확인)
- **근거**:
  - 다음 원칙이 문서에서 빠졌다.
    - 일간 시황 노이즈 배제
    - 정보 축 A~D 정의
    - "신호 0건이면 LLM을 호출하지 않고 단문 리포트를 보낸다"
    - "LLM은 숫자를 창작하지 않고, 진입가·손절가를 제시하지 않는다"
  - 이 원칙들은 코드에는 여전히 남아 있다 (`summarizer/openrouter_client.py:25-27`, `main.py`의 무신호 분기). 그런데 단일 기준 문서에서 빠졌기 때문에, 이후 구현자가 이를 어길 위험이 있다.
- **수정 제안**: 1절에 위 원칙을 복원하고, 신규 원칙(포트폴리오, 맞춤 블록)과 함께 적는다.

### D-5. [중간] FR-03.2가 "구현 완료" 절에 있지만 실제로는 구현되지 않음
- **파일**: `docs/requirements.md` FR-03-2, `signals.py`
- **근거**: 종목별 감시 프로필(`core_holding`, `watching`, `accumulating`)과 `overrides`를 적용하는 코드가 `signals.py`에 없다 (`profile`/`override` 검색 결과 0건).
- **수정 제안**: FR-03.2를 FR-10 범위(미구현)로 옮기고, 함수 시그니처와 테스트를 next-task에 정의한다.

### D-6. [중간] FR-01이 `news.fetch()`를 다시 도입해 기존 테스트와 충돌함
- **파일**: `docs/requirements.md` FR-01-1, `tests/test_main.py:108-120`
- **근거**:
  - 이전 과제(Candidate A)의 완료 조건 1번은 "`collect_all`에서 news를 호출하지 않는다"였다. 기존 테스트도 이를 검증한다.
  - 개정 설계는 discovery를 활성화하면 `news.fetch()`를 호출하도록 한다.
  - 또 개정 설계는 `trade_stats.fetch()`를 `collect_all` 안에서 병렬로 실행하도록 한다. 반면 현재 구현은 별도 `_collect_extras()`에서 순차 실행한다 (`main.py:131`).
- **수정 제안**:
  - "discovery 블록이 활성화된 경우에만 호출한다"는 조건과 기존 테스트 수정 범위를 next-task에 명시한다.
  - `trade_stats`를 어디서 실행할지 하나로 정한다.

### D-7. [중간] 신호 없는 날 메일 구성이 기존 원칙·개정 설계 모두와 다름
- **파일**: `main.py:174-178`, `report.py:183`
- **근거**:
  - 현재 구현은 신호 없는 날에도 포트폴리오, 수출입동향, 지표 가이드를 항상 붙인다 (`include_guide=True`로 고정).
  - 기존 원칙은 단문 리포트였다.
  - 개정 설계의 기본값은 `send_when_no_signal: "one_line"`이며, 블록 선택은 `email.blocks`로 하게 되어 있다.
- **수정 제안**: FR-10 구현 시 `report.json` 설정에 따라 블록을 조립하도록 바꾸고, `include_guide`를 고정값에서 설정값으로 바꾼다.

### D-8. [중간] 설계의 기준 저장소와 운영 저장소가 다름
- **파일**: `docs/requirements.md` 머리말 ("기준 저장소: digitaltutor26/stocksinfo")
- **근거**:
  - 실제 메일은 `luludaniel/stocksinfo`가 발송한다.
  - 이 저장소는 fork와 코드가 다르다 (테스트 184개, news 수집기 포함, 커밋 `b8a594e`).
  - fork의 Actions는 실행 이력이 없다.
  - 명세의 "기존 96개 테스트"는 fork 기준이라, 운영 반영 시 충돌이 확실하다.
- **수정 제안**: 기준 저장소를 하나로 정한다. fork를 계속 쓴다면 upstream과 동기화한 다음 FR-06 이후 작업을 진행한다.

### D-9. [중간] 메일에서 종목명 병기(FR-06.2)가 일부만 구현됨
- **파일**: `report.py:153`, `report.py:167`, `report.py:176`
- **근거**:
  - 포트폴리오 섹션은 `삼성전자 (005930.KS)` 형식으로 표시된다.
  - 신호 줄(🔴/🟡)과 ⚪ 정상 범위 줄은 여전히 티커만 표시된다.
  - FR-06.1의 이름 출처 중 watchlist의 `name` 필드와 `fundamentals.py`의 `name`도 사용하지 않는다.
- **수정 제안**: `build_header`에서 `store.format_symbol_display`를 사용하고, 테스트를 추가한다. 종목명이 길어지면 `:<8` 정렬이 깨지므로 출력 형식도 함께 정한다.

### D-10. [낮음] 기타
- `docs/session-chat-log.md`는 "로컬 전용"이라고 적혀 있지만 `.git/info/exclude`에 없다 (제외 목록에는 `session-logs/`만 있음). `git add -A` 한 번이면 공개 저장소에 올라간다. 제외 목록에 추가할 것을 권장한다.
- 요구사항 문서에서 구현 현황표(구 5절)가 삭제되었다. 그래서 부분 구현 상태(FR-06/07/09 부분, FR-10/11 미구현)를 추적할 수 없다. 표를 복원할 것을 권장한다.
- 보유만 하고 관심종목이 아닌 종목도 신호 판정, ⚪ 정상 범위 목록, 스냅샷 저장 대상에 포함된다 (`main.py:198-204`). 구현에서 생긴 동작이지만 문서화되어 있지 않다. 요구사항에 명시할 것을 권장한다.
- next-task 5절에 정의된 테스트 중 `test_normalize_symbol_and_v1_v2_json_sync`와 `test_publish_latest_...`가 없다. 둘 다 미구현 기능의 테스트다. 나머지 8개는 같은 이름으로 존재한다.

## 3. 정합성이 확인된 부분
- R-1(비숫자 방어)과 1차 검토의 R-2(LLM 장애 시 결정론적 리포트 발송)가 개정 요구사항 FR-04.3과 FR-04.4에 반영되었다.
- `store.load_watchlist`, `store.save_watchlist`, `build_email(watchlist, fundamentals, econ_cal)` 호출은 하위 호환된다.
- 수출입동향 일정 계산과 포트폴리오 계산이 개정 명세의 수치 예시와 일치하며, 테스트로 검증된다.
  - 평단가 $110, 실현손익 140,000원
  - 배당 세후 85.0 / 8,460원
  - 1·11·21일 발표 일정 (월말·연말 경계 포함)

## 4. 권장 조치 순서
1. **D-1, D-2**: 저장소 공개 여부와 원장 저장 위치를 결정한다 (설계 결정, 구현 전 필수).
2. **D-3, D-4, D-5, D-8**: 설계 문서를 정리한다. 원본 데이터 단일화, 함수 이름 통일, 원칙 복원, 기준 저장소 확정.
3. **D-6, D-7, D-9**: FR-10/FR-11 구현 시 함께 반영한다.
4. **D-10**: 즉시 처리할 수 있는 항목이다 (`docs/session-chat-log.md` 제외 목록 추가, 현황표 복원).
