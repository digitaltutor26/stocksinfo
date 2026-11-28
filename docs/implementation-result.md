# 구현 결과

## 변경한 파일과 내용

`docs/requirements.md`의 FR-01·FR-04 및 `docs/next-task.md`의 계획 범위 안에서 구현했다. 작업 시작 시 기존 수정 파일은 없었다.

| 파일 | 변경 내용 |
| --- | --- |
| `main.py` | 미사용 시황 수집기 import·호출 제거. 거시 일정은 항상, 관심종목 위치·펀더멘털은 종목이 있을 때만 수집하며 거시 일정 내부 오류와 수집기 예외를 `_errors`에 유지한다. 지정된 컨텍스트 키 상수를 추가하고 신호에 뉴스 최대 3건, 위치·펀더멘털을 첨부한다. `None` 지표와 오류 데이터를 제외하며 기존 2인자 호출을 지원한다. `build_email`에서 LLM과 리포트로 데이터를 연결한다. |
| `report.py` | `format_position_summary` 추가. 유효한 지표만 지정된 순서·소수점·부호로 출력한다. 기존 호출과 호환되는 선택 인자를 추가하고 빨강·노랑 신호 바로 아래에 공백 4칸과 `└ `로 요약을 출력한다. 유효 지표가 없으면 기존 출력을 유지한다. |
| `summarizer/openrouter_client.py` | `position`·`fundamentals` 수치를 인용하여 중장기 맥락을 설명하고, 없는 숫자는 계산하거나 창작하지 않도록 프롬프트를 보강한다. |
| `tests/test_main.py` | 활성 수집기만 호출, 빈 관심종목, 오류 병합, LLM 컨텍스트 및 리포트 연결, 뉴스 개수 제한, 키 필터링, 0 유지, `None` 제외, 입력 보존, 오류 데이터·기존 호출 호환성을 검증한다. |
| `tests/test_report.py` | 전체·부분 지표 포맷, 빈 값·오류·0, 데이터 소스별 독립 처리, 빨강·노랑 신호 요약, 컨텍스트 없는 기존 출력 호환성을 검증한다. |
| `docs/implementation-result.md` | 변경 내용, 검증 결과, 남은 제한을 기록한다. |

보조 수집기 파일과 해당 단위 테스트는 보존했다. 신호 0건 시 LLM을 호출하지 않는 기존 동작도 유지했다.

## 실행한 테스트와 결과

- 변경 전 `python3 -m pytest tests/ -q`: **80 passed, 1 warning**.
- 변경 후 `python3 -m pytest tests/ -q`: **94 passed, 1 warning** (1.44초).
- `PYTHONPYCACHEPREFIX=/private/tmp/tai-stock-pycache python3 -m compileall -q main.py report.py summarizer/openrouter_client.py tests/test_main.py tests/test_report.py`: 성공. 기본 캐시 경로 쓰기는 샌드박스 권한으로 실패하여 캐시 출력을 허용된 임시 디렉터리로 지정해 재검증했다.
- `git diff --check`: 통과.

이 환경에는 `python` 명령이 없어 명세의 `python -m pytest tests/ -q`를 동일한 모듈 실행 방식인 `python3 -m pytest tests/ -q`로 실행했다. 별도 lint·typecheck 설정은 저장소에 없어 구문 컴파일과 diff 검사를 수행했다.

## 미해결 사항

- 계획된 기능의 미해결 사항은 없다.
- 기존 환경 경고 1건: Python 3.9.6의 LibreSSL 2.8.3에 대해 urllib3 v2가 `NotOpenSSLWarning`을 출력한다. 변경 전·후 동일하며 테스트 실패는 없다. 환경 변경은 이번 범위에서 제외했다.
- 외부 데이터 API·실제 OpenRouter 응답·SMTP 발송은 실연동하지 않았다. 테스트에서는 해당 외부 호출을 모킹해 기능과 회귀 동작을 검증했다.

## 추가 장애 대응: 무료 LLM 모델 404

사용자가 제공한 GitHub Actions 오류 로그에서 `interpret_signals`의 모든 모델 시도 실패가 `build_email` 밖으로 전파되어 정상 브리핑 대신 오류 알림을 발송하는 경로를 확인했다. 마지막 모델 `openai/gpt-oss-20b:free`의 무료 제공 중단이 404로 보고되었다. 앞선 모델의 개별 실패 원인은 제공된 로그만으로 확정할 수 없다.

이 변경은 최초 next-task 계획 밖의 장애 대응이며, 수정 전 대화에서 범위와 처리 방식을 설명했다. 앞선 구현 변경을 보존했다.

- `summarizer/openrouter_client.py`: 고정 무료 모델 목록을 `openrouter/free`로 교체했다. [OpenRouter 공식 문서](https://openrouter.ai/docs/guides/routing/routers/free-router)에 따라 현재 이용 가능한 무료 모델로 라우팅한다. 유료 모델로 자동 전환하지 않는다.
- `main.py`: LLM 해설 호출 예외를 해당 호출 경계에서 기록하고, AI 해설 생략 안내와 기존 결정론적 신호·위치 요약·일정·면책문을 포함한 브리핑을 계속 생성한다. 수집·저장·SMTP 오류 처리 경로는 유지한다.
- `tests/test_main.py`: 전체 모델 실패 시에도 리포트 내용이 보존되고 원본 오류는 로그에만 기록되는 테스트, `main()`이 오류 알림 대신 정상 브리핑을 발송 함수로 전달하는 통합 테스트를 추가했다.
- `tests/summarizer/test_openrouter_client.py`: 운영 모델 목록 개수와 무관하게 폴백 순회 테스트가 의미를 유지하도록 테스트용 모델 2개를 주입했다.

검증:

- 수정 전 추가한 실패 재현 테스트: **1 failed, 15 passed**. 원래의 `RuntimeError` 전파를 재현했다.
- 수정 후 `python3 -m pytest tests/ -q`: **96 passed, 1 warning**, 1.33초.
- 변경 Python 파일의 `compileall` 검사 및 `git diff --check`: 통과.

남은 제한: 무료 라우터도 가용성·한도에 따라 실패할 수 있으나 이 경우 해설 없이 브리핑을 생성한다. 실제 API·SMTP는 모킹했으며 실발송을 검증하지 않았다. GitHub Actions에 반영하려면 이번 로컬 변경을 커밋·푸시해야 한다. 이번 작업에서 원격 반영이나 워크플로 실행은 수행하지 않았다. 기존 LibreSSL 경고는 동일하다.

## 2026-11-04 재발 조사 및 운영 적용 상태

### 확인한 사실

- 앞 절의 "원격 반영 미수행"은 당시 기록이다. 이후 커밋 `c6b1b40e293005747eb528b223b2409edf59941a`를 `digitaltutor26/stocksinfo`의 `main`에 푸시했다. GitHub API로 원격 반영을 재확인했다.
- 해당 저장소는 `luludaniel/stocksinfo`의 포크이며, 기본 브랜치는 `main`이다. 조회 시 포크의 Actions 실행 이력은 0건이었다.
- 원본 `luludaniel/stocksinfo`에서는 2026-11-04 02:31:15 UTC(11:31:15 KST)에 예약 실행이 시작되어 실패했다. 실행 커밋은 `9859b5edb7826f35dde0ec767331a77125d7e13d`였다.
- 실행 URL: https://github.com/luludaniel/stocksinfo/actions/runs/41761276940
- 원본 저장소의 `main.py` 224행은 `detail_text = interpret_signals(enriched_signals)`, 289행은 `email_body = build_email(`이며, 사용자가 받은 오류 로그의 코드·행 번호와 일치한다. 원본의 요약 모듈에는 고정 무료 모델 목록이 남아 있다.

### 원인과 수정 효과

포크에만 적용한 수정이 원본의 예약 실행에는 반영되지 않았다. 원본에 LLM 장애 대응을 적용하면, 모델 호출 실패가 브리핑 생성 전체를 중단시키는 이번 경로를 막을 수 있다. 무료 모델의 가용성 자체나 데이터 수집·리포트 포맷·SMTP 등 다른 장애까지 해결됐다는 뜻은 아니다.

### 상태와 완료 기준

**현재 상태: 운영 해결 미확인.** 원본 저장소에는 이번 세션에서 변경을 적용하지 않았으며, 실제 메일 발송 성공도 확인하지 않았다. 이전의 "다음 예약 실행부터 적용" 안내는 포크와 원본의 실행 차이를 확인하지 못한 설명이었다.

해결 완료 기록에는 다음 증거가 필요하다.

1. 원본 저장소에 수정이 반영된 커밋과 브랜치.
2. 해당 커밋 기준 테스트 및 Actions 실행 결과·실행 URL.
3. LLM 실패 시에도 결정론적 브리핑을 발송하는 회귀 검증.
4. 실제 브리핑 메일 수신 확인. SMTP 성공 로그와 수신 확인은 구분해 기록한다.

원본 저장소 변경 권한·대상에 대한 사용자 확인이 남아 있다. 적용 및 검증 후 이 문서에 수정 파일, 결과, 남은 문제를 추가한다. 현재 단계에서는 운영 해결 완료로 표시하지 않는다.

## 2026-11-06 원본 저장소 반영 PR

사용자가 실제 발송 저장소 적용을 승인하여 원본 `luludaniel/stocksinfo`의 최신 main(`9859b5edb7826f35dde0ec767331a77125d7e13d`)을 별도 작업 폴더에 복제한 뒤 필요한 장애 대응만 구현했다. 기존 로컬 변경과 대화 기록은 보존했다.

- 원본 쓰기 권한 조회 결과: `pull=true`, `push=false`, `admin=false`. 원본에 직접 푸시·병합할 수 없으므로 포크의 별도 브랜치를 통해 PR을 생성했다.
- 브랜치: `digitaltutor26:fix/free-router-briefing-fallback`
- 수정 커밋: `ce73a70b066f2440e0285e9a1cc7b4ce6f1dfc00`
- 원본 대상 PR: https://github.com/luludaniel/stocksinfo/pull/5
- 조회 상태: **OPEN / MERGEABLE**, 대상 브랜치 `main`. 자동 검사 목록은 비어 있었다.

변경 파일:

1. 원본 `main.py`: 해설 호출 예외를 기록하고 해설 생략 안내로 대체해 브리핑·저장 파이프라인을 계속한다.
2. 원본 `summarizer/openrouter_client.py`: 고정 무료 모델 목록을 `openrouter/free`로 변경한다. 원본의 종목 발굴 함수와 API 키 import 방어 코드를 보존했다.
3. 원본 `tests/test_main.py`: 해설 실패 시 리포트 내용 보존 및 발송·스냅샷·대시보드 저장 지속 회귀 테스트 2개를 추가했다.
4. 원본 `tests/summarizer/test_openrouter_client.py`: 폴백 순회 테스트에 테스트 전용 모델 2개를 주입했다.
5. 원본 `docs/llm-failure-fix.md`: 문제, 변경, 검증 결과 및 운영 확인 조건을 기록했다.

검증 결과:

- 원본 코드에 회귀 테스트를 먼저 추가: **2 failed, 32 passed**. 제공된 RuntimeError 전파 경로를 동일하게 재현했다.
- 수정 후 원본 전체 `python3 -m pytest tests/ -q`: **184 passed, 1 warning**, 1.76초.
- `git diff --check`: 통과. 수정 커밋 후 별도 작업 트리는 깨끗하다.
- 외부 API·메일은 모킹했다. 기존 LibreSSL 경고 1건은 동일하다.

**남은 사항: 원본 소유자의 PR 병합 및 운영 실행·수신 확인.** 원본 main에 아직 반영되지 않았으므로 운영 해결 완료가 아니며, 병합 전에는 동일한 오류 메일이 계속 발생할 수 있다. 원본 워크플로를 수동 실행하거나 실메일을 추가 발송하지 않았다. 병합 후 적용 커밋 기준 Actions 실행 결과와 실제 수신을 확인해 완료 기록을 추가해야 한다.

## 2026-11-06 병합 확인

GitHub API로 PR #5의 **MERGED** 상태를 확인했다.

- 병합 커밋: `93b1d56a47a21f736dffe146dd845c35102e9dfe`
- 병합 시각: 2026-11-06 02:54:06 UTC (11:54:06 KST)
- PR: https://github.com/luludaniel/stocksinfo/pull/5
- 조회된 최근 실행은 같은 날 02:41:15 UTC(11:41:15 KST)에 시작된 예약 실행이며, 병합 전 커밋 `9859b5e`로 실행되어 실패했다. https://github.com/luludaniel/stocksinfo/actions/runs/42151899592
- 조회 시 병합 이후 실행은 아직 없었다. 따라서 수정 반영은 확인됐으나 운영 실행 성공·실제 메일 수신은 아직 미확인이다.

이번 수정으로 LLM 모델 호출 예외가 정상 브리핑 전체를 중단시키던 경로는 처리된다. 다른 수집·저장·SMTP 장애까지 방지한다는 보장은 아니다. 다음 실행의 커밋과 발송 결과를 확인해 운영 해결 여부를 갱신해야 한다.

## 2026-11-13 완료 범위 재확인

GitHub API로 최근 5회(11월 8~12일) 원본 예약 실행이 모두 성공한 것을 확인했다. 최신 실행 https://github.com/luludaniel/stocksinfo/actions/runs/43146706692 에서 `Run tests`, `Run morning report`, `Persist snapshot history and dashboard data` 단계 모두 성공했다. 따라서 이전에 미확인이었던 병합 후 운영 파이프라인 성공은 확인됐다. 실제 수신함 도착 여부는 별도 사용자 확인이 필요하다.

완료 범위:

- 최초 next-task의 위치·펀더멘털 연결 및 수집기 정리: 포크 `digitaltutor26/stocksinfo`의 `c6b1b40`에 구현·테스트 완료.
- 실제 발송 원본의 무료 LLM 장애 대응: PR #5 병합 및 이후 운영 실행 성공 확인.

전체 후속 작업까지 완료된 것은 아니다. 로컬 검토 문서 `docs/review-result.md`의 숫자가 아닌 요약 지표 방어(R-1), 요구사항·현황 문서 정리(R-2/R-4), 추가 표시·테스트 개선 권고는 별도로 남아 있다. 최초 기능 구현 전체를 원본에 옮긴 것은 아니며, 원본에는 별도 기능을 보존하기 위해 LLM 장애 대응만 적용했다. 이번 조회에서는 코드를 수정하거나 새로 배포하지 않았다.

---

## 2026-11-15 FR-06 ~ FR-09 및 R-1 구현 (next-task 2차)

구현 기준: 갱신된 `docs/next-task.md`(FR-06~FR-09, R-1). 구현 담당: Claude Code (이 세션은 앞서 검토 담당이었으므로, 이번 구현의 검토는 다른 세션이나 다른 모델이 맡는 것을 권장한다). 모든 변경은 **커밋하지 않은 상태**다.

### 변경한 파일

| 파일 | 구분 | 내용 |
| --- | --- | --- |
| `store.py` | 수정 | `KR_SUFFIXES`, `DEFAULT_SYMBOL_NAMES`(명세 14종), `normalize_symbol`, `get_symbol_name`, `format_symbol_display` |
| `history.py` | 수정 | `portfolio_holdings`·`transactions`·`dividend_records` 테이블(여러 문장을 실행하려고 `executescript` 사용), `record_transaction`, `get_holdings`, `get_transactions`, `record_dividend`, `get_dividends`, `calculate_portfolio_summary` |
| `collectors/trade_stats.py` | 신규 | 관세청 1·11·21일 발표 일정(오늘~7일 후, 양끝 포함, 월말·연말 넘김 처리), Google News RSS 헤드라인 최대 3건, 실패 시 `errors`에 기록 |
| `collectors/fx_rate.py` | 신규 (명세 외) | `KRW=X` 최근 종가 조회. 요구사항 4.1절(환율 기준)을 충족하려고 추가했다. 실패하면 기본 1,350원을 쓴다 |
| `report.py` | 수정 | `_is_finite_number`(R-1), `METRIC_GUIDE`(6종), `format_metric_guide`, `format_portfolio_section`, `format_trade_section`. `build_report`·`build_no_signal_report`에 `portfolio_summary`·`trade_data`·`include_guide` 선택 인자 추가 (기본값이면 기존 출력과 동일) |
| `signals.py` | 수정 (명세 외) | 요구사항 4.4절에 따라 PER 밴드·목표주가 판정에 유한수 검사 추가. 당일 값이나 저장된 이력에 `"Infinity"`가 있어도 신호 엔진이 멈추지 않는다 |
| `main.py` | 수정 | `_collect_extras()`(수출입·환율, 서로 독립적으로 실패 처리), `_portfolio_summary()`, `build_email`에 `trade_data`·`usdkrw_rate` 선택 인자 추가, 이메일에 포트폴리오·수출입·지표 가이드 포함, 보유종목을 시세 수집 대상에 추가 |
| `web/app.py` | 수정 | `/watchlist/add`에 `normalize_symbol` 적용, `POST /portfolio/transaction`, `POST /portfolio/dividend`(입력 오류 시 500 대신 안내 메시지와 함께 리다이렉트), 대시보드 컨텍스트(`symbol_names`, `metric_guide`, `portfolio_summary`, `transactions`, `dividends`, `trade_stats`). 보유종목 시세는 저장된 최근·직전 스냅샷 종가로 계산한다(대시보드에서는 네트워크 호출 없음) |
| `web/templates/index.html` | 수정 | 종목 배지에 종목명 병기(hidden `value="{{ sym }}"`는 유지), 포트폴리오 요약·보유 표·매수/매도·배당 입력 폼·최근 내역, 수출입 일정 카드, `?` 툴팁과 "📖 포지션 지표 해석 가이드" 카드 |
| `tests/…` | 추가·수정 | 아래 참고 |
| `docs/requirements.md` | 수정 | 5절 구현 현황표만 갱신 |

### 기존 테스트 수정 (2건, 동작 변경 아님)

- `tests/web/test_app.py`의 `client` 픽스처에 `history.DB_FILE` 격리를 추가했다. 대시보드가 DB를 읽게 되면서, 격리하지 않으면 테스트가 저장소의 실제 `stocksinfo.db`에 빈 테이블을 만든다. 실제로 한 번 발생했고, 새 테이블이 모두 0건임을 확인한 뒤 `git checkout -- stocksinfo.db`로 되돌렸다.
- `tests/test_main.py::test_main_sends_briefing_instead_of_error_email_when_llm_unavailable`에 `main._collect_extras` 모킹을 추가했다. 모킹하지 않으면 실제 RSS·환율 네트워크 호출이 일어난다.

### 실행한 테스트와 결과

- 변경 전 `python3 -m pytest tests/ -q`: 96 passed
- 변경 후 `python3 -m pytest tests/ -q`: **149 passed** (1.29초, 네트워크 호출 없음)
- 명세 5.1·5.2의 테스트 10건을 같은 이름으로 추가했다. 이 밖에 경계 케이스도 추가했다: 수수료 반영, 전량 매도 후 0 처리, NaN·inf 입력 거부, 보유 없이 매도, 원화 합산, 잘못된 환율, 연말 넘김, 일정 범위 양끝 포함, 웹 입력 오류, 스냅샷 기반 대시보드 평가.
- 실제 앱 확인: 임시 DB·JSON 경로로 uvicorn을 띄우고 curl로 다음을 확인했다. `000660` 입력 → `SK하이닉스 (000660.KS)`, NVDA 매수 등록, 보유 수량 초과 매도 → "보유 수량 초과 매도 불가" 안내, 삼성전자 배당 10,000원 → 세후 8,460원, 가이드·수출입 카드 렌더링. 저장소의 `stocksinfo.db`와 `watchlist.json`은 변경되지 않았다.

### 명세와 다르게 하거나 판단한 부분

1. **이메일 연동**: next-task의 파일 목록에는 `main.py`가 없지만, 2.4절 제목과 FR-07·08·09(이메일 표시)를 충족하려고 연결했다. 이메일에는 지표 가이드가 항상 포함된다(`include_guide=True`).
2. **`calculate_portfolio_summary`의 `fundamentals_data`**: 명세에 맞춰 인자는 받지만 현재 사용하지 않는다.
3. **매도 수량 비교**: 부동소수점 오차 때문에 정상 전량 매도가 거부되지 않도록 `1e-9` 허용 오차를 두었다.

### 남은 제한과 미구현 (요구사항 기준)

- FR-06: 6자리 코드는 항상 `.KS`로 변환한다(코스닥은 `.KQ`를 직접 입력해야 함). 종목명은 고정 사전 14종뿐이며, 그 외 종목은 코드만 표시된다. 이메일의 신호 줄과 ⚪ 줄에는 종목명을 병기하지 않았다(기존 출력 형식 테스트와의 호환 때문). 무신호일 종목별 1줄 현황(FR-06.3)은 next-task 범위 밖이다.
- FR-07: `owner` 다중 포트폴리오, yfinance 배당 이력 기반 연간 예상 배당, 총수익률은 next-task 범위 밖이다.
- FR-09: ECOS·공공데이터 API 정량 수치는 미구현이다. 대시보드에는 일정만 표시하고 헤드라인은 이메일에만 넣는다(대시보드 로딩 시 네트워크 호출을 피하기 위함).
- **개인정보 주의**: 포트폴리오·거래·배당은 `stocksinfo.db`에 저장된다. GitHub Actions는 매일 이 DB를 커밋·푸시하며, `digitaltutor26/stocksinfo`는 **공개 저장소**다. 이메일에 포트폴리오를 넣으려면 보유 내역이 담긴 DB가 저장소에 있어야 하므로, 현재 구조로는 보유 종목·수량·거래 내역이 공개된다. 운영 전에 저장 방식 결정이 필요하다(예: 비공개 저장소, 포트폴리오만 별도 DB나 Secrets로 분리).
