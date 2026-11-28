# StocksInfo 통합 요구사항 명세서 (`docs/requirements.md`)

> **기준 저장소**: `https://github.com/digitaltutor26/stocksinfo`  
> **문서 목적**: 현행 파이프라인(FR-01 ~ FR-05)과 사용자 맞춤 확장 요구사항(FR-06 ~ FR-11: 종목 자동 환산·종목명 병기, 포트폴리오·매수/매도·배당 추적, 지표 `?` 가이드, 수출입동향, 이메일 블록 맞춤 설정 및 신규 종목 발굴, 정적 웹앱(A안)+FastAPI(B안) 이중 대시보드 및 `store.py` JSON 동기화)을 **단일 기준(Single Source of Truth)**으로 통합 정의한다.

---

## 1. 서비스 개요 및 핵심 설계 원칙

- **서비스명**: StocksInfo (중장기 보유 투자자용 포트폴리오·신호 기반 맞춤 모닝 브리핑 & 대시보드 서비스)
- **대상 사용자**: 한·미 주식을 중장기 보유·운용하는 개인 투자자 (이메일 소비 시간 2~3분, 무료 데이터 소스 기반)
- **핵심 설계 원칙**:
  1. **내 포트폴리오 & 내가 원하는 정보만 받는 맞춤 브리핑**:
     - 보유·관심종목의 **실질 수익 변화(일일 손익 증감, 총수익률), 매수/매도 원장 및 배당금 추적, 위치·펀더멘털 신호, 오늘 볼 우선순위(`focus`), 관심종목 밖 신규 발굴(`discovery`), 한국 수출입동향(`trade`)**을 제공한다.
     - 사용자는 대시보드에서 **아침 이메일에 포함할 섹션(블록)과 종목별 알림 규칙(프로필)을 직접 선택·수정**할 수 있다.
  2. **직관적인 종목 표기 및 `?` 지표 가이드 제공**:
     - 티커(`NVDA`)나 6자리 종목번호(`005930`) 어느 쪽으로 입력하더라도 시스템이 표준 심볼(`005930.KS`)과 종목명(`삼성전자`)으로 자동 환산하고, 모든 화면과 이메일에서 **`종목명 (티커/종목번호)`**로 병기한다.
     - 52주 밴드, 200일선 이격도, 6M 상대강도, PER 밴드 등 모든 포지션 지표에는 **`?` 툴팁 해설 및 지표 해석 가이드**를 제공한다.
  3. **이중 대시보드(서버리스 정적 웹앱 A안 + 로컬 FastAPI B안) 공존 및 `store.py` 단일 JSON 동기화**:
     - 스마트폰/외부 브라우저에서 언제든 접속해 GitHub API로 설정을 바꾸고 즉시 재발송(`workflow_dispatch`)할 수 있는 **정적 웹앱(`dashboard/index.html`, A안)**과, 내 PC에서 SQLite 원장·설정을 직접 제어하는 **로컬 FastAPI 대시보드(`web/app.py`, B안)**를 동시에 지원한다.
     - 두 대시보드가 충돌하지 않도록 **`store.py`가 단일 진실 공급원(Single Source of Truth)** 역할을 맡아 `config/watchlist.json`, `config/report.json`, `data/latest.json`, `stocksinfo.db`를 양방향 동기화하고, 구버전 `watchlist.json`/`recipients.json`(v1 스키마)과도 100% 하위 호환을 유지한다.
  4. **결정론적 규칙 엔진 우선 및 무료 LLM 장애 폴백**:
     - 모든 수익률·지표 계산과 신호 판정은 Python 코드가 수행하며, 무료 LLM 라우터(`openrouter/free`) 장애 시에도 결정론적 브리핑 리포트는 중단 없이 정상 발송한다.

---

## 2. 시스템 아키텍처 및 데이터 동기화 구조

```
       [A안: 모바일/웹 정적 대시보드]                 [B안: 로컬 FastAPI 대시보드]
          (dashboard/index.html)                           (web/app.py)
                    │                                            │
     GitHub Contents/Actions API 호출              로컬 파일/SQLite 직접 제어 + git push
                    ▼                                            ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                공통 저장소 계층 (store.py + history.py + publish.py)         │
│                                                                              │
│  1. config/watchlist.json (v2) : 종목 목록, 종목명, 시장, 감시 프로필,       │
│     (구 watchlist.json 하위호환)  개별 신호 오버라이드, 보유수량(shares),    │
│                                   평단가(avg_buy_price), 메모                │
│  2. config/report.json         : 이메일 포함 블록(blocks) ON/OFF,            │
│     (구 recipients.json 호환)     무신호일 발송 방식, 수신자, 발굴/우선순위  │
│  3. stocksinfo.db (SQLite)     : daily_snapshot(시계열), portfolio_holdings, │
│                                   transactions(매수/매도), dividend_records  │
│  4. data/latest.json           : 아침 배치(publish.py)가 생성하는 최신       │
│                                   포지션·포트폴리오 수익·신호·수출입·발굴    │
│                                   통합 스냅샷 (A안/B안 공통 뷰 데이터)       │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. 기능 요구사항 명세 — 기본 파이프라인 (FR-01 ~ FR-05, 구현 완료)

### FR-01. 데이터 수집 (`collectors/`, `main.collect_all`)
1. `watchlist_stocks.fetch(all_symbols)`(축 A 위치 지표), `fundamentals.fetch(all_symbols)`(축 C 펀더멘털·일정), `economic_cal.fetch()`(축 D 거시 일정), `trade_stats.fetch()`(FR-09 수출입동향), 그리고 `discovery` 활성화 시 `news.fetch()`를 병렬 실행한다.

### FR-02. 일별 스냅샷 영속화 (`history.py`)
1. SQLite(`stocksinfo.db`) `daily_snapshot` 테이블에 `(date, symbol)` 기본키로 `last_close`, `trailing_pe`, `target_mean_price`, `volume`을 일별 `UPSERT`한다.

### FR-03. 규칙 기반 신호 탐지 (`signals.py`)
1. 종목별로 ① 200일선 돌파(`ma200_cross`), ② 52주 신고가/신저가(`week52_high`/`week52_low`), ③ 거래량 급증(`volume_spike`), ④ 실적발표 임박(`earnings_soon`), ⑤ PER 자체 밴드 이탈(`valuation_band`, 최소 20샘플 기준 ±1σ), ⑥ 애널리스트 목표주가 주간 변화(`target_price_change`, ±3.0% 이상) 6종을 판정한다.
2. 종목별 감시 프로필(`core_holding`, `watching`, `accumulating`) 및 개별 `overrides` 설정이 주어지면 해당 종목에 허용된 신호 타입과 임계값만 적용한다.

### FR-04. 신호 맥락 결합, LLM 해설 및 리포트 포맷 (`main.py`, `report.py`, `summarizer/openrouter_client.py`)
1. 신호 발생 시 각 신호 객체에 `related_news`(최대 3건), `position`(축 A 핵심 지표), `fundamentals`(축 C 핵심 지표)를 첨부하여 LLM에 전달한다.
2. 리포트 헤더의 각 신호 아래에 `    └ 52주 밴드 ... · 200일선 ... · 6M 상대강도 ... · PER ...배` 요약 줄을 출력한다.
3. `yfinance`에서 `"Infinity"`, `NaN` 등 비숫자가 반환되더라도 `math.isfinite()` 검증으로 포맷 오류를 방어한다(R-1).
4. 무료 LLM(`openrouter/free`) 호출 실패 시 예외를 로깅하고 결정론적 브리핑 본문을 정상 발송한다.

### FR-05. 이메일 발송 (`delivery/email_sender.py`)
1. 등록된 수신자 이메일로 멀티파트(Plain Text + HTML) 브리핑을 발송하며, 이메일 하단에 대시보드 접속 안내/링크를 포함할 수 있다.

---

## 4. 신규 확장 기능 요구사항 (FR-06 ~ FR-11)

### FR-06. 티커/종목번호 자동 환산 및 종목명 병기 (`store.py`, `report.py`, `web/app.py`)
1. **유연한 종목 입력 및 자동 환산 (`store.normalize_symbol`)**:
   - 한국 종목을 6자리 숫자(예: `005930`, `000660`)만 입력해도 표준 심볼(`005930.KS`)로 자동 정규화한다(이미 `.KS`/`.KQ`가 있으면 대문자 정규화).
   - 미국 티커(`nvda`, `aapl`)는 대문자로 정규화하고, 한·미 종목에 대해 종목명(`삼성전자`, `SK하이닉스`, `NVIDIA`, `Apple` 등)을 매핑한다(`DEFAULT_SYMBOL_NAMES` + `watchlist` 내 `name` 필드 + `fundamentals.py` 수집 `name`).
2. **전 구간 종목명 + 코드 병기 (`store.format_symbol_display`)**:
   - 이메일 브리핑과 대시보드 모든 곳에서 **`삼성전자 (005930.KS)`**, **`NVIDIA (NVDA)`** 형태로 종목명과 코드를 함께 표시한다.
3. **정상 범위 종목의 위치·수익 요약 표시**:
   - 신호가 없는 날이나 `⚪ 정상 범위` 종목에도 티커만 나열하지 않고 현재가·보유수익률·위치 요약을 함께 확인할 수 있게 한다.

### FR-07. 개인 포트폴리오, 일일 수익 변화 및 매수·매도·배당 추적 (`history.py`, `store.py`, `report.py`)
1. **JSON ↔ SQLite 포트폴리오 양방향 동기화**:
   - 정적 웹앱(A안)에서도 보유수량과 평단가를 수정·조회할 수 있도록 `config/watchlist.json`의 각 종목 항목에 `"shares"`(보유수량)와 `"avg_buy_price"`(평균매수가) 필드를 둔다.
   - SQLite(`stocksinfo.db`)에는 상세 원장 테이블 3종(`portfolio_holdings`, `transactions`, `dividend_records`)을 두며:
     - 매수(`BUY`)/매도(`SELL`) 거래 기록(`record_transaction`) 시 이동평균 매수가, 잔여 수량, **매도 실현손익(`realized_pnl`)**을 자동 계산하고 `portfolio_holdings` 및 `watchlist.json`의 보유수량·평단가를 동기화한다.
     - 정적 웹앱(A안)을 통해 `config/watchlist.json`의 `shares`/`avg_buy_price`가 직접 수정된 경우에도 `sync_holdings_from_watchlist()`를 통해 SQLite `portfolio_holdings`와 자동 동기화한다.
2. **일일 수익 변화(Daily PnL Delta) 및 원화 환산 총계**:
   - 보유종목별 **평가금액, 매입원금, 미실현 평가손익(금액 및 수익률 %), 전일 대비 일일 수익 변화(`(last_close - prev_close) * quantity`)**를 산출한다.
   - 미국 주식(`USD`)과 한국 주식(`KRW`)을 당일 원/달러 환율(`usdkrw_rate`, 기본 1,350원 또는 `KRW=X` 수집값)로 환산한 **원화 총 평가액, 총 미실현 손익, 전일 대비 총 일일 수익 변화, 누적 실현손익, 누적 배당금(세전/세후)**을 계산한다.
3. **배당 추적 (`record_dividend`, `get_dividends`)**:
   - 배당금 기록 시 시장별 원천징수 세율(미국 `USD` 15.0%, 한국 `KRW` 15.4%)을 적용한 **세후 추정 실수령액(`net_amount`)**을 자동 산출한다.

### FR-08. 포지션 지표 의미 설명 (`?` 툴팁 및 지표 해석 가이드) (`report.py`, `web/`, `dashboard/`)
1. 6대 핵심 포지션 지표(`52주 밴드`, `200일선 이격도`, `52주 고점 대비 낙폭`, `6M 상대강도`, `PER 및 자체 밴드`, `거래량 배수`)의 정의와 해석 기준을 담은 `METRIC_GUIDE` 상수를 정의한다.
2. 웹 대시보드(A안·B안 공통)의 각 지표 헤더 옆에 **`?` 툴팁 아이콘**과 **"📖 포지션 지표 해석 가이드"** 섹션을 제공하고, 이메일 리포트에서도 `guide` 블록 활성화(`include_guide=True`) 시 하단에 `"💡 지표 읽는 법"` 가이드를 출력한다.

### FR-09. 수출입동향 정보 수집 및 브리핑 포함 (`collectors/trade_stats.py`, `report.py`)
1. 관세청 수출입동향 정기 발표 일정(매월 1일: 전월 수출입동향, 11일: 1~10일 수출입 현황, 21일: 1~20일 수출입 현황 — D-7 이내)을 자동 계산한다.
2. 수출입동향 RSS(`"수출입동향" OR "관세청 수출"`)에서 최신 헤드라인(최대 3건)을 수집하고 에러 발생 시 `errors` 리스트에 격리 기록한다.
3. 브리핑 리포트(`📦 수출입 동향`)와 대시보드(`data/latest.json`의 `trade_stats`)에 일정과 헤드라인을 노출한다.

### FR-10. 이메일 구성 블록 맞춤화, 우선순위(`focus`) 및 신규 종목 발굴(`discovery`) (`store.py`, `recommend.py`, `discovery.py`, `report.py`)
1. **이메일 구성 설정 (`config/report.json` 및 `store.load_report_config` / `save_report_config`)**:
   - 사용자가 아침 메일에 포함할 블록 목록(`email.blocks`)을 선택할 수 있다:
     - `"portfolio"`: 💼 내 포트폴리오 수익 변화 및 배당 요약
     - `"focus"`: 🎯 오늘 먼저 볼 우선순위 신호 (`recommend.rank_focus`)
     - `"positions"`: 📈 관심종목 신호 및 정상 종목 현재가·위치 요약
     - `"trade"`: 📦 한국 수출입동향 요약
     - `"calendar"`: 📅 이번 주 실적·배당락·경제 일정
     - `"discovery"`: 🔍 당일 뉴스 기반 관심종목 밖 신규 후보 종목 (`discovery.build_discovery` — `yfinance` 실존 검증 및 *"매수 추천이 아닌 후보 제시"* 경고 문구 필수)
     - `"guide"`: 💡 하단 지표 읽는 법 요약 가이드
   - 종목별 감시 프로필(`core_holding`: 핵심보유, `watching`: 관찰중, `accumulating`: 장기적립) 및 종목별 신호 오버라이드를 지원한다.

### FR-11. 이중 대시보드(정적 웹앱 A안 + FastAPI B안) 및 `store.py` 하위 호환·동기화 (`store.py`, `publish.py`, `web/app.py`, `dashboard/index.html`)
1. **`store.py` v1/v2 무중단 호환 규칙**:
   - 기존 코드 및 기존 96개 테스트와의 완벽한 하위 호환을 위해:
     - `load_watchlist()`는 기존과 동일하게 `{"us": [...], "kr": [...]}` 구조를 기본 반환하되(또는 v1/v2 호환 헬퍼 제공), 확장 설정 파일(`config/watchlist.json`, `config/report.json`)을 읽고 쓰는 `load_watchlist_Config()` / `save_watchlist_config()` / `load_report_config()` / `save_report_config()`를 함께 제공하여 루트 `watchlist.json`·`recipients.json`과 `config/*.json`을 자동 동기화한다.
     - 따라서 기존 테스트(`monkeypatch.setattr("store.WATCHLIST_FILE", ...)`, `load_watchlist()["us"]`)는 단 하나도 깨지지 않으면서, 대시보드(A안/B안)에서는 종목별 프로필·보유수량·평단가·메일 블록 설정을 모두 편집할 수 있다.
2. **`publish.py` (`data/latest.json` 발행)**:
   - 아침 배치 또는 수동 실행 시 최신 신호, 종목별 포지션(`positions`), 포트폴리오 수익 요약(`portfolio`), 수출입동향(`trade_stats`), 우선순위(`focus`), 신규 발굴(`discovery`), 주간 일정(`calendar`), 지표 가이드(`metric_guide`)를 `data/latest.json`으로 직렬화하여 저장한다.
3. **A안 정적 웹앱 (`dashboard/index.html`) & B안 로컬 FastAPI (`web/app.py`)**:
   - **B안 (`web/app.py`, `web/templates/index.html`)**: 로컬 브라우저에서 종목 추가(6자리 숫자 자동 `.KS` 환산), 매수/매도 거래 등록, 배당 등록, 이메일 포함 블록 체크박스 설정, `?` 지표 가이드 확인, 즉시 실행(`/run-now`), GitHub 푸시(`/push` — `watchlist.json`, `recipients.json`, `config/*.json`, `data/latest.json` 반영)를 모두 수행한다.
   - **A안 (`dashboard/index.html`)**: GitHub Pages/Cloudflare Pages 등 서버 없이 브라우저 단독으로 `data/latest.json`, `config/watchlist.json`, `config/report.json`을 읽고(로컬 파일 또는 GitHub Contents API),① 브리핑/포지션(`?` 툴팁 포함), ② 포트폴리오/수익 현황, ③ 종목·메일 블록 설정 편집(GitHub API 커밋 및 `workflow_dispatch` 즉시 갱신 트리거) 3개 탭을 제공한다.
