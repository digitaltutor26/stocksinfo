# 다음 구현 과제 명세서 (`docs/next-task.md`)

> **기준 문서**: [`docs/requirements.md`](./requirements.md) (FR-06 ~ FR-11 및 R-1 수치 안전성 통합 구현)  
> **구현 담당자(Codex) 안내**: 본 문서는 단일 구현 기준입니다. **기존 96개 테스트와의 하위 호환성을 100% 유지(`store.py` 기존 인터페이스 보존 + JSON 양방향 동기화)**하면서 아래 정의된 모듈, 함수 시그니처, DB 스키마, 이중 대시보드(A안 정적 웹앱 + B안 FastAPI), 테스트 시나리오를 구현하고 결과를 `docs/implementation-result.md`에 기록하세요.

---

## 1. 구현 목표 및 핵심 아키텍처 (JSON 동기화 + `store.py` 하위 호환)

### 1.1 왜 JSON 동기화와 `store.py` 유지를 함께 설계하는가?
1. **기존 테스트 96개 보호 (`store.py` v1 인터페이스 유지)**:
   - 기존 코드와 테스트(`tests/test_store.py`, `tests/web/test_app.py`)는 `store.WATCHLIST_FILE`(`{"us": [...], "kr": [...]}`)과 `store.RECIPIENTS_FILE`(`{"emails": [...]}`), `load_watchlist()`, `save_watchlist()`, `load_recipients()`, `save_recipients()`를 직접 사용합니다.
   - 따라서 이 기존 함수들의 시그니처와 반환 형태는 **그대로 유지**하여 기존 테스트가 단 하나도 깨지지 않게 합니다.
2. **이중 대시보드(A안 정적 웹앱 + B안 로컬 FastAPI) 데이터 단일화**:
   - 정적 웹앱(`dashboard/index.html`, A안)은 브라우저에서 GitHub API로 `config/watchlist.json`, `config/report.json`, `data/latest.json`을 읽고 씁니다.
   - 로컬 FastAPI(`web/app.py`, B안)는 로컬 JSON 파일들과 SQLite(`stocksinfo.db`)를 직접 읽고 씁니다.
   - `store.py`에서 `save_watchlist()` 호출 시 `config/watchlist.json`(v2 확장 스키마)도 자동 동기화하고, 반대로 `save_watchlist_config()` 호출 시 루트 `watchlist.json`(v1)도 자동 갱신하여 **어느 쪽에서 수정하든 두 파일이 항상 일치**하도록 설계합니다.
   - 마찬가지로 `history.py`에서 매수/매도 거래(`record_transaction`)로 보유수량·평단가가 바뀌면 `config/watchlist.json`의 해당 종목 `shares`, `avg_buy_price`에 동기화하고, 정적 웹앱에서 `config/watchlist.json`의 `shares`, `avg_buy_price`를 수정하면 `history.sync_holdings_from_config()`로 SQLite `portfolio_holdings`에 반영합니다.

---

## 2. 구현 범위 (Scope)

### 2.1 과제 1 (`FR-06`, `FR-10`, `FR-11`): `store.py` 종목 자동 환산·종목명 병기 및 v1/v2 JSON 양방향 동기화

1. **종목코드 자동 환산 및 종목명 매핑 (`store.py`)**
   - `DEFAULT_SYMBOL_NAMES: dict[str, str]` 정의:
     ```python
     DEFAULT_SYMBOL_NAMES = {
         "NVDA": "NVIDIA",
         "AAPL": "Apple",
         "TSLA": "Tesla",
         "MSFT": "Microsoft",
         "GOOGL": "Alphabet",
         "AMZN": "Amazon",
         "META": "Meta",
         "005930.KS": "삼성전자",
         "000660.KS": "SK하이닉스",
         "035420.KS": "NAVER",
         "005380.KS": "현대차",
         "069500.KS": "KODEX 200",
         "105560.KS": "KODEX 삼성그룹",
         "122630.KS": "KODEX 레버리지",
     }
     ```
   - `normalize_symbol(market: str, raw: str) -> str`:
     - `sym = (raw or "").strip().upper()`
     - 빈 문자열이면 `""` 반환.
     - `market == "kr"`이고 `sym`이 6자리 숫자(`sym.isdigit() and len(sym) == 6`)이면 `f"{sym}.KS"` 반환 (이미 `.KS` 또는 `.KQ`가 있으면 그대로 반환).
     - 그 외에는 `sym` 반환.
   - `get_symbol_name(symbol: str, custom_names: dict | None = None) -> str | None`:
     - `(custom_names or {}).get(symbol) or DEFAULT_SYMBOL_NAMES.get(symbol)` 반환.
   - `format_symbol_display(symbol: str, custom_names: dict | None = None) -> str`:
     - 종목명 `name`이 있으면 `f"{name} ({symbol})"` 반환 (예: `"삼성전자 (005930.KS)"`, `"NVIDIA (NVDA)"`), 없으면 `symbol` 그대로 반환.

2. **`store.py` v1(`watchlist.json`, `recipients.json`) 유지 + v2(`config/watchlist.json`, `config/report.json`) 동기화**
   - 상수 정의:
     - `CONFIG_DIR = BASE / "config"`
     - `WATCHLIST_CONFIG_FILE = CONFIG_DIR / "watchlist.json"`
     - `REPORT_CONFIG_FILE = CONFIG_DIR / "report.json"`
     - `DEFAULT_EMAIL_BLOCKS = ["portfolio", "focus", "positions", "trade", "calendar", "discovery", "guide"]`
     - `DEFAULT_PROFILES` (`core_holding`: 핵심보유, `watching`: 관찰중, `accumulating`: 장기적립)
   - 기존 함수 **100% 보존**:
     - `load_watchlist() -> dict`: 기존대로 `WATCHLIST_FILE`에서 `{"us": [...], "kr": [...]}` 반환.
     - `save_watchlist(data: dict)`: `WATCHLIST_FILE` 저장 후 `_sync_v1_to_v2_watchlist(data)`를 호출해 `WATCHLIST_CONFIG_FILE`의 종목 목록도 동기화(기존 종목의 `profile`, `shares`, `avg_buy_price`, `memo` 보존).
     - `load_recipients() -> dict` & `save_recipients(data: dict)`: 기존 동작 유지 + `REPORT_CONFIG_FILE`의 `email.recipients`와 동기화.
   - 신규 확장 설정 함수 추가:
     - `load_watchlist_config() -> dict`: `WATCHLIST_CONFIG_FILE`이 있으면 로드하고, 없으면 `load_watchlist()`(v1)로부터 변환하여 `{"version": 2, "profiles": DEFAULT_PROFILES, "symbols": [{"symbol": sym, "name": get_symbol_name(sym) or "", "market": market, "profile": "watching", "shares": 0, "avg_buy_price": 0.0, "memo": ""} ...]}` 형태로 저장 후 반환.
     - `save_watchlist_config(cfg: dict)`: `WATCHLIST_CONFIG_FILE` 저장과 동시에 `WATCHLIST_FILE`(v1 `{"us": [...], "kr": [...]}`)도 갱신하여 양방향 일관성 유지.
     - `load_report_config() -> dict`: `REPORT_CONFIG_FILE` 로드 (없으면 기본 블록 `DEFAULT_EMAIL_BLOCKS`, `send_when_no_signal: "one_line"`, `recipients: load_recipients().get("emails", [])`, `discovery: {"enabled": True, "max_candidates": 3}` 포함한 기본 설정 저장 후 반환).
     - `save_report_config(cfg: dict)`: `REPORT_CONFIG_FILE` 저장과 동시에 `RECIPIENTS_FILE`의 `"emails"`도 동기화.

---

### 2.2 과제 2 (`FR-07`): 개인 포트폴리오, 일일 수익 변화, 매수/매도 원장 및 배당 추적 (`history.py`, `report.py`)

1. **SQLite 테이블 3종 추가 (`history.py`)**
   - `_connect()`에서 기존 `daily_snapshot` 외에 `portfolio_holdings`, `transactions`, `dividend_records` 테이블을 `CREATE TABLE IF NOT EXISTS`로 생성한다.
2. **필수 함수 구현 (`history.py`)**
   - `record_transaction(trade_date: str, symbol: str, side: str, quantity: float, price: float, fee: float = 0.0, memo: str = "") -> dict`:
     - `side`는 `"BUY"` 또는 `"SELL"` (아니면 `ValueError`), `quantity <= 0` 또는 `price < 0` 또는 `fee < 0`이면 `ValueError`.
     - `BUY`: 이동평균 매수가 `new_avg = ((old_qty * old_avg) + (quantity * price) + fee) / (old_qty + quantity)`로 `portfolio_holdings` 갱신.
     - `SELL`: `quantity > old_qty`이면 `ValueError("보유 수량 초과 매도 불가")` 발생; `realized_pnl = round((price - old_avg) * quantity - fee, 2)` 계산 및 잔여 수량 차감(0주면 평단가 0.0).
   - `sync_holdings_from_watchlist_config(watchlist_cfg: dict)`:
     - 정적 웹앱(A안)에서 `config/watchlist.json`의 `shares`, `avg_buy_price`를 수정한 경우, 거래 내역(`transactions`)이 없는 종목에 대해 `portfolio_holdings` 테이블 값을 동기화한다.
   - `get_holdings(only_positive: bool = True) -> list[dict]`
   - `get_transactions(symbol: str | None = None, limit: int = 50) -> list[dict]`
   - `record_dividend(pay_date: str, symbol: str, gross_amount: float, currency: str | None = None, net_amount: float | None = None, memo: str = "") -> dict`:
     - `gross_amount <= 0`이면 `ValueError`.
     - `currency` 미지정 시 `.KS`/`.KQ`는 `"KRW"`, 그 외는 `"USD"`.
     - `net_amount` 미지정 시 원천징수 세율(한국 `KRW` 15.4%, 미국 `USD` 15.0%)을 차감한 세후 추정액 자동 계산.
   - `get_dividends(symbol: str | None = None, limit: int = 50) -> list[dict]`
   - `calculate_portfolio_summary(watchlist_data: dict | None = None, fundamentals_data: dict | None = None, usdkrw_rate: float = 1350.0) -> dict`:
     - 보유종목별 `symbol`, `display_name`, `currency`, `quantity`, `avg_buy_price`, `last_close`(시세 수집 실패/누락 시 `avg_buy_price`로 폴백), `market_value`, `cost_basis`, `unrealized_pnl`, `unrealized_pnl_pct`, `daily_pnl_delta`(`prev_close` 존재 시 `(last_close - prev_close) * quantity`, 없으면 `0.0`)를 계산하고,
     - 전체 합산 `total_value_krw`, `total_cost_krw`, `total_unrealized_pnl_krw`, `total_unrealized_pnl_pct`, `total_daily_delta_krw`, `total_realized_pnl_krw`, `total_dividends_gross_krw`, `total_dividends_net_krw`, `usdkrw_rate`를 반환한다.

---

### 2.3 과제 3 (`FR-08`, `R-1`): 포지션 지표 의미 설명 (`?` 툴팁 및 가이드) 및 비숫자 방어 (`report.py`)

1. **`R-1` 비숫자 수치 방어 (`report.py`)**
   - `_is_finite_number(value) -> bool` (`isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)`)를 추가하여 `format_position_summary`에서 `"Infinity"`, `float("nan")`, `float("inf")` 등이 들어와도 예외 없이 건너뛰도록 수정한다.
2. **6대 핵심 지표 가이드 상수 및 포맷터 (`report.py`)**
   - `METRIC_GUIDE: list[dict[str, str]]` (6종: `week52_pct`, `pct_vs_ma200`, `drawdown_from_high_pct`, `relative_strength_6m_pct`, `trailing_pe`, `volume_ratio`의 `key`, `label`, `desc`).
   - `format_metric_guide() -> str`: `"💡 지표 읽는 법"` 섹션 텍스트 반환.
   - `format_portfolio_section(portfolio_summary: dict | None) -> str`: `"💼 내 포트폴리오 요약"` 섹션 텍스트 반환.
   - `format_trade_section(trade_data: dict | None) -> str`: `"📦 수출입 동향"` 섹션 텍스트 반환.
   - `format_discovery_section(discovery_candidates: list[dict] | None) -> str`: `"🔍 오늘 기사에서 언급된 관심 외 후보"` 섹션 및 필수 경고 문구(`"ⓘ 기사 빈도는 중장기 가치와 상관이 낮습니다. 매수 추천이 아니라 후보 제시입니다."`) 반환.
   - `build_report` 및 `build_no_signal_report`에 선택 인자 `portfolio_summary: dict | None = None`, `trade_data: dict | None = None`, `discovery_candidates: list[dict] | None = None`, `include_guide: bool = False`, `blocks: list[str] | set[str] | None = None`을 추가하여 기존 호출과 100% 하위 호환을 유지하면서 맞춤 블록 조립을 지원한다.

---

### 2.4 과제 4 (`FR-09`, `FR-10`, `FR-11`): 수출입동향 수집, 신규 발굴·발행 및 이중 대시보드(A안 + B안)

1. **`collectors/trade_stats.py` (신규 — 한국 수출입동향 수집기)**
   - `scheduled_trade_events(today: date | None = None, lookahead_days: int = 7) -> list[dict]`:
     - `today`로부터 7일 이내에 매월 1일(`"관세청 전월 수출입동향 발표"`), 11일(`"관세청 1~10일 수출입 현황"`), 21일(`"관세청 1~20일 수출입 현황"`)이 있으면 반환 (월말~익월 1일 경계 포함).
   - `fetch(today: date | None = None) -> dict`:
     - 정기 발표 일정(`events`)과 수출입동향 RSS(`headlines`, 최대 3건), `errors`를 담은 dict 반환 (RSS 실패 시 예외 전파 없이 `errors`에 기록).
2. **`publish.py` (신규 — A안/B안 공통 `data/latest.json` 스냅샷 발행기)**
   - `LATEST_FILE = BASE / "data" / "latest.json"`
   - `build_latest_payload(...) -> dict` 및 `save_latest(payload: dict)`, `load_latest() -> dict | None`:
     - `generated_at`, `market_date`, `portfolio`(포트폴리오 요약), `signals`(탐지된 신호), `positions`(전체 관심종목의 현재가·종목명·52주 밴드·200일선·상대강도·PER·보유수익률), `trade_stats`(수출입동향), `calendar`(이번 주 일정), `discovery`(신규 발굴 후보), `metric_guide`(`METRIC_GUIDE`)를 JSON으로 직렬화해 `data/latest.json`에 저장한다.
3. **B안: 로컬 FastAPI 대시보드 확장 (`web/app.py`, `web/templates/index.html`)**
   - `POST /watchlist/add`: `store.normalize_symbol(market, symbol)` 적용 (`005930` 입력 시 `005930.KS` 자동 환산).
   - `POST /portfolio/transaction`: 매수/매도 거래 추가 (`history.record_transaction` 호출 및 `watchlist_config` 동기화).
   - `POST /portfolio/dividend`: 배당 내역 추가 (`history.record_dividend` 호출).
   - `POST /settings/report`: 이메일 포함 블록(`blocks`: `portfolio`, `focus`, `positions`, `trade`, `calendar`, `discovery`, `guide`) 및 무신호일 발송 설정 저장 (`store.save_report_config`).
   - `GET /api/latest`: `publish.load_latest()` 또는 현재 DB·설정 기반 요약 JSON 반환.
   - `web/templates/index.html`:
     - 관심종목 배지에 `삼성전자 (005930.KS)`처럼 종목명 병기 (`input type="hidden" name="symbol" value="{{ sym }}"` 유지)
     - 💼 포트폴리오 수익 변화 요약 + 매수/매도 및 배당 입력 폼
     - ⚙️ 아침 이메일 포함 섹션(블록) 체크박스 설정 폼
     - 각 지표 옆 `?` 툴팁 및 하단 **"📖 포지션 지표 해석 가이드"** 카드
4. **A안: 서버리스 정적 웹앱 (`dashboard/index.html`)**
   - 단일 HTML+TailwindCSS+Vanilla JS로 구현하여 GitHub Pages/Cloudflare Pages 또는 로컬 정적 파일로 바로 열 수 있게 한다.
   - 3개 탭 구성:
     - **탭 1 (📊 오늘의 브리핑 & 전체 포지션)**: `data/latest.json`을 읽어 포트폴리오 요약, 신호, 전체 포지션 비교표(각 컬럼 헤더에 `?` 툴팁 해설 포함), 수출입동향, 신규 발굴 후보, 주간 일정을 표시.
     - **탭 2 (💼 내 포트폴리오·배당)**: 종목별 보유수량, 평단가, 평가손익, 일일 수익 변화 및 배당 요약 표시.
     - **탭 3 (⚙️ 종목 & 맞춤 메일 설정)**: 종목 추가(6자리 종목번호 자동 `.KS` 환산)·삭제, 보유수량·평단가·감시 프로필 편집, 아침 메일 포함 블록 체크박스 설정 후 GitHub Fine-grained PAT로 `config/watchlist.json`, `config/report.json` 커밋 및 `workflow_dispatch`(`🔄 지금 다시 받기`) 호출 지원.

---

## 3. 수정 및 추가할 파일 목록

| 파일 경로 | 구분 | 주요 변경 내용 |
|---|---|---|
| `store.py` | 수정 | `normalize_symbol`, `DEFAULT_SYMBOL_NAMES`, `get_symbol_name`, `format_symbol_display` 추가 + v1(`watchlist.json`, `recipients.json`) 유지 및 v2(`config/watchlist.json`, `config/report.json`) 양방향 동기화 |
| `history.py` | 수정 | `portfolio_holdings`, `transactions`, `dividend_records` 테이블 및 매수/매도(`record_transaction`), 배당(`record_dividend`), 포트폴리오 요약(`calculate_portfolio_summary`), JSON 동기화 함수 추가 |
| `collectors/trade_stats.py` | 신규 | 한국 수출입동향 정기 발표 일정(매월 1·11·21일) 및 수출입 RSS 헤드라인 수집기 |
| `publish.py` | 신규 | A안/B안 대시보드 공통 뷰 데이터(`data/latest.json`) 생성·저장·로드 모듈 |
| `report.py` | 수정 | `_is_finite_number` 비숫자 방어(R-1), `METRIC_GUIDE`, `format_metric_guide`, `format_portfolio_section`, `format_trade_section`, `format_discovery_section` 및 블록 선택 조립 지원 |
| `main.py` | 수정 | `trade_stats` 수집 연동, 포트폴리오 요약 계산, `publish.save_latest` 호출 및 `report.json` 블록 설정에 따른 이메일 생성(기존 `build_email(watchlist, fundamentals, econ_cal)` 3인자 호출 하위 호환 유지) |
| `web/app.py` | 수정 | `normalize_symbol` 적용, `/portfolio/transaction`, `/portfolio/dividend`, `/settings/report`, `/api/latest` 라우트 추가 |
| `web/templates/index.html` | 수정 | 종목명 병기, 포트폴리오/거래/배당 UI, 이메일 블록 선택 UI, `?` 툴팁 및 지표 해석 가이드 섹션 추가 |
| `dashboard/index.html` | 신규 | 서버리스 정적 웹앱(A안): `data/latest.json` 뷰어 + `?` 툴팁 + GitHub API 기반 `config/*.json` 편집 및 `workflow_dispatch` 트리거 |
| `tests/test_store.py` | 수정 | `normalize_symbol`, `format_symbol_display`, v1↔v2 JSON 양방향 동기화 테스트 추가 |
| `tests/test_history.py` | 수정 | 매수/매도 평단가·실현손익, 초과 매도 방어, 배당 세후 계산, `calculate_portfolio_summary` 테스트 추가 |
| `tests/test_report.py` | 수정 | R-1 비숫자 방어, 포트폴리오·수출입·지표 가이드·신규 발굴 섹션 포맷 테스트 추가 |
| `tests/collectors/test_trade_stats.py` | 신규 | 수출입동향 일정 및 RSS 수집/에러 격리 단위 테스트 추가 |
| `tests/test_publish.py` | 신규 | `data/latest.json` 페이로드 생성 및 저장/로드 테스트 추가 |
| `tests/web/test_app.py` | 수정 | 6자리 한국 종목 자동 환산, 거래·배당 등록, 이메일 블록 설정, 지표 가이드 렌더링 테스트 추가 |
| `docs/implementation-result.md` | 갱신 | 구현 결과 및 전체 `pytest` 실행 결과 기록 |

---

## 4. 완료 조건 (Definition of Done)

1. **`store.py` 하위 호환 및 JSON 동기화 (`FR-06`, `FR-11`)**:
   - 기존 `load_watchlist()`, `save_watchlist()`, `load_recipients()`, `save_recipients()`가 기존 테스트와 100% 호환되어야 하며, `save_watchlist` ↔ `save_watchlist_config`, `save_recipients` ↔ `save_report_config` 간 양방향 동기화가 동작해야 한다.
   - `normalize_symbol("kr", "005930") == "005930.KS"`, `format_symbol_display("005930.KS") == "삼성전자 (005930.KS)"`가 동작해야 한다.
2. **비숫자 방어 (`R-1`)**:
   - `report.format_position_summary({"week52_pct": 80.0}, {"trailing_pe": "Infinity"})` 및 `float("nan")` 입력 시 예외 없이 `"52주 밴드 80.0%"`만 반환해야 한다.
3. **포트폴리오·매수/매도·배당 추적 (`FR-07`)**:
   - `history.record_transaction`으로 매수·매도 시 이동평균 매수가, 잔여 수량, 매도 실현손익이 정확히 계산되고 초과 매도 시 `ValueError`가 발생해야 한다.
   - `history.record_dividend`가 시장별 세후 추정 배당금(미국 15%, 한국 15.4% 차감)을 계산해야 한다.
   - `history.calculate_portfolio_summary`가 종목별 평가손익·전일 대비 일일 수익 변화(`daily_pnl_delta`) 및 원화 환산 총계를 반환해야 한다.
4. **포지션 지표 `?` 가이드 및 맞춤 이메일 블록 (`FR-08`, `FR-10`)**:
   - `report.METRIC_GUIDE`와 `format_metric_guide()`가 6대 핵심 지표를 포함하고, `web/templates/index.html`과 `dashboard/index.html` 모두에서 `?` 툴팁과 지표 가이드가 제공되어야 한다.
   - 이메일 블록 설정(`config/report.json`)을 통해 포함할 섹션을 제어할 수 있어야 한다.
5. **수출입동향 수집 및 `data/latest.json` 발행 (`FR-09`, `FR-11`)**:
   - `collectors/trade_stats.py`가 매월 1·11·21일 발표 일정(7일 이내)과 RSS 헤드라인을 수집(오류 시 `errors` 격리)하고, `publish.py`가 `data/latest.json`을 정상 생성해야 한다.
6. **전체 테스트 통과**:
   - 기존 96개 테스트와 신규 추가된 모든 테스트가 `python3 -m pytest tests/ -q` 실행 시 실패 없이 통과해야 한다.

---

## 5. 테스트할 정상 상황과 예외 상황

### 5.1 정상 상황 (Normal Cases)
1. **한국 6자리 종목번호 자동 환산 및 v1↔v2 JSON 양방향 동기화 (`test_normalize_symbol_and_v1_v2_json_sync`)**
   - **Given**: `store.normalize_symbol("kr", "005930")` 호출 및 `save_watchlist_config`로 종목/보유수량 저장.
   - **When**: `load_watchlist()`(v1) 및 `load_watchlist_config()`(v2) 조회.
   - **Then**: `"005930.KS"`로 정규화되고, v1 `watchlist.json`과 v2 `config/watchlist.json` 양쪽에 모두 반영되며 `format_symbol_display("005930.KS") == "삼성전자 (005930.KS)"`를 반환함.
2. **복수 매수·부분 매도 후 이동평균단가, 실현손익, 일일 수익 변화 계산 (`test_portfolio_buy_sell_and_daily_pnl_summary`)**
   - **Given**: `NVDA` 10주(`$100`) 매수 → 10주(`$120`) 추가 매수(평단가 `$110`, 20주) → 5주(`$130`) 매도(실현손익 `+$100`, 잔여 15주). 당일 `prev_close=125.0`, `last_close=135.0`, `usdkrw_rate=1400.0`.
   - **When**: `history.calculate_portfolio_summary({"NVDA": {"prev_close": 125.0, "last_close": 135.0}}, usdkrw_rate=1400.0)` 호출.
   - **Then**: 보유수량 `15`, 평단가 `110.0`, 미실현손익 `+375.0`(`+22.73%`), 일일 수익 변화(`daily_pnl_delta`) `+150.0`, 누적 실현손익 원화 환산 `140,000`원이 정확히 계산됨.
3. **한·미 배당금 세후 추정액 자동 계산 (`test_record_dividend_calculates_net_amount_by_market`)**
   - **Given**: `NVDA` 세전 `$100.0`, `005930.KS` 세전 `10,000`원 배당 등록.
   - **When**: `history.record_dividend` 호출.
   - **Then**: `NVDA`는 `net_amount == 85.0` (15% 차감), `005930.KS`는 `net_amount == 8460.0` (15.4% 차감)으로 저장됨.
4. **관세청 수출입동향 발표 일정(1·11·21일) 탐지 및 리포트 섹션 출력 (`test_trade_stats_schedule_and_report_section`)**
   - **Given**: `today = date(2026, 8, 9)` (11일 발표 D-2) 및 모킹된 RSS 헤드라인 1건.
   - **When**: `trade_stats.fetch(today=date(2026, 8, 9))` 및 `report.format_trade_section(data)` 실행.
   - **Then**: `"관세청 1~10일 수출입 현황"` 일정과 헤드라인이 포함된 `"📦 수출입 동향"` 섹션이 생성됨.
5. **대시보드(A안·B안) 데이터 발행(`data/latest.json`) 및 맞춤 이메일 블록/지표 가이드 렌더링 (`test_publish_latest_and_dashboard_renders_custom_blocks_and_guide`)**
   - **Given**: 포트폴리오 보유종목 1건, 수출입동향 1건, 이메일 블록 설정(`POST /settings/report`).
   - **When**: `publish.build_latest_payload(...)` 저장 후 `GET /` 및 `GET /api/latest` 요청.
   - **Then**: `data/latest.json`과 대시보드 HTML에 종목명 병기, 포트폴리오 요약, 이메일 블록 체크 상태, `?` 지표 해석 가이드가 모두 정상 포함됨.

### 5.2 예외 및 경계 상황 (Exception & Edge Cases)
1. **`yfinance`에서 `"Infinity"` 또는 `NaN`이 반환된 경우 리포트 포맷 방어 (`test_format_position_summary_skips_non_numeric_values`, R-1)**
   - **Given**: `pos = {"week52_pct": 75.0, "pct_vs_ma200": float("nan")}`, `fund = {"trailing_pe": "Infinity"}`.
   - **When**: `report.format_position_summary(pos, fund)` 호출.
   - **Then**: `ValueError` 없이 유효한 `"52주 밴드 75.0%"`만 반환됨.
2. **보유 수량 초과 매도 시도 방어 (`test_record_transaction_rejects_oversell`)**
   - **Given**: `AAPL` 5주 보유 상태.
   - **When**: `history.record_transaction("2026-08-03", "AAPL", "SELL", 10, 200.0)` 호출.
   - **Then**: `ValueError`가 발생하고 기존 보유 수량(5주)이 유지됨.
3. **잘못된 거래 구분(`side`) 또는 0 이하 수량·배당금 입력 방어 (`test_record_transaction_and_dividend_reject_invalid_inputs`)**
   - **Given**: `side="HOLD"` 또는 `quantity=0` 또는 `gross_amount=-10`.
   - **When**: `record_transaction` / `record_dividend` 호출.
   - **Then**: `ValueError`가 발생함.
4. **보유종목의 당일 시세 수집 실패(`"error"`) 시 포트폴리오 계산 폴백 (`test_calculate_portfolio_summary_handles_missing_market_price`)**
   - **Given**: `NVDA` 10주(평단가 `$100`) 보유 중이나 `watchlist_data = {"NVDA": {"error": "timeout"}}`.
   - **When**: `history.calculate_portfolio_summary(watchlist_data)` 호출.
   - **Then**: 예외 없이 평단가(`$100`)로 폴백하여 `unrealized_pnl == 0.0`, `daily_pnl_delta == 0.0`을 반환함.
5. **수출입동향 RSS 파싱 실패 시 에러 격리 (`test_trade_stats_records_rss_error_without_raising`)**
   - **Given**: `feedparser.parse`에서 네트워크 예외 발생.
   - **When**: `trade_stats.fetch(today=date(2026, 8, 10))` 호출.
   - **Then**: 예외를 던지지 않고 `result["errors"]`에 기록하며 정기 발표 일정(`result["events"]`)은 정상 반환됨.
