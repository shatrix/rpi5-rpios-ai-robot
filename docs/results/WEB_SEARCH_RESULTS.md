# Phase 3 - Brave Web Search Results

Status: **implemented and validated** (2026-12-24)

Design/roadmap: [VOICE_ROADMAP.md](../plans/VOICE_ROADMAP.md) (Phase 3)

Pulse boundary: [PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md](PULSE_SYSTEM_DIAGNOSTICS_RESULTS.md)

This document records the Phase 3 implementation, confirmed decisions, secret
validation, local/Pi test results, privacy/fallback behavior, and rollback.
Phase 3 was implemented before Phase 2 at the user's request; it is independent
of Phase 2A/2B acoustic work and remains feature-flagged.

---

## 1. Confirmed Decisions / Implementation Choices

1. **Trigger policy:** deterministic explicit search phrases plus
   high-precision current-info question hints (`auto_search=true`), plus local
   source follow-ups. No generic LLM tool schema is exposed in v1; the local
   model only summarizes sanitized results with no robot tools available.
   Production template `enabled=true`; code fallback `false` for tests/CI.
2. **Citation/result limit:** source name only, naturally in the answer (no
   domains or raw URLs spoken). Default `max_results=3` (clamped 1-10).
   Default weather unit is **Celsius** (`temperature_unit=celsius`). Weather
   queries without a location use Pi-local `default_location` (for example
   `what's the current weather` -> query `what is the current weather in
   City, Country in celsius`); explicit locations like `weather in Berlin
   tomorrow` are never overridden. Weather queries also get target-unit
   phrasing, Brave receives `units=metric`/`imperial` plus optional Pi-local
   `default_country` (both blank in the public template), snippets/titles are
   pre-converted, and the prompt tells the local model to ignore temperature
   numbers with no explicit C/F unit. Answer post-conversion handles explicit
   F/C values including dual `47 F (9 C)` notation, and source attribution
   selects the result whose converted snippet numbers match the answer. The
   configured city/country are stored only in Pi `/etc/ai-chatbot/config.ini`
   (no automatic GPS/IP geolocation). This prevents the small model from
   relabeling a Fahrenheit/unitless snippet number as Celsius.
3. **Cache:** bounded in-memory TTL cache, default 300 s / max 32 entries, no
   disk writes, per `ai-chatbot` process. Source follow-ups reuse remembered
   source names with no new API call. `cache_ttl_seconds=0` disables caching.
4. **Fallback:** timeout/network/HTTP (including 429)/empty/invalid/too-large
   responses produce plain spoken fallbacks with no fabricated citation. If
   the local summary fails but results exist, a deterministic grounded snippet
   fallback with source attribution is spoken.
5. **Untrusted content:** Brave snippets are stripped of HTML/URLs/control
   characters, bounded in length, and passed to the local model with explicit
   untrusted-data framing. Search content cannot call motor/shutdown/volume
   tools because the summary path exposes no tools and never executes tools.

Other defaults: `timeout=5.0`, `max_query_chars=240`, `max_title_chars=100`,
`max_snippet_chars=220`, `max_response_bytes=262144`, `summary_max_tokens=60`,
`api_key_file=/etc/ai-chatbot/secrets.env`,
`endpoint=https://api.search.brave.com/res/v1/web/search`,
`default_location=` and `default_country=` (blank in public template; Pi-local
values set separately), `temperature_unit=celsius`.

### Trigger summary

- **Explicit:** `search the web/internet/online for X`, `search online for X`,
  `search for X online/on the web`, `look up X`, `lookup X`, `google X`,
  `web search X`, `find information about X`.
- **Current-info hints (`auto_search=true`):** current/today weather/forecast
  questions (`what's the current weather`, `what's the weather today`),
  is-it-raining/snowing/sunny, will-it-rain/snow, temperature in a place,
  latest/breaking/recent news or headlines, price/cost questions,
  scores/standings, latest version/release. Location-less weather queries get
  configured `default_location` appended before the Brave request; explicit
  locations keep priority.
- **Local follow-up:** `where did you find that`, `what was your source`,
  `where is that from` -> answers from remembered source names without a new
  request.
- **Guards:** negations (`do not search...`, `never look up...`, `stop...`),
  statements (`I like...`), and ordinary chat do not trigger external requests.
  `are you online` remains Pulse diagnostics; existing action commands retain
  precedence; DATE/TIME regexes use word boundaries so "today"/"uptime" are not
  misrouted.

---

## 2. Architecture

```mermaid
flowchart LR
    T["Completed VOSK transcript"] --> R["Stage 1 router<br/>WEB_SEARCH triggers/guards"]
    R -->|"no match"| F["Existing local chat / tools"]
    R -->|"source follow-up"| SRC["Remembered source names<br/>no API call"]
    R -->|"query"| C{"In-memory cache hit?"}
    C -->|yes| SUM["Local llama-server summary<br/>no tools, 1-2 sentences"]
    C -->|no| K["Secret loader<br/>raw key or BRAVE_API_KEY=..."]
    K --> B["Brave Search API<br/>q + count only; timeout/size/result bounds"]
    B --> P["Parse + sanitize untrusted snippets<br/>strip HTML/URLs/control chars"]
    P --> CACHE["Bounded TTL cache<br/>300 s / 32 entries / memory only"]
    CACHE --> SUM
    SUM --> OUT["Sanitize markdown/URLs + source attribution<br/>or grounded snippet fallback"]
    OUT --> TTS["Existing TTS / history / follow-up"]
    B -->|"timeout/HTTP/empty/invalid"| ERR["Plain spoken fallback<br/>no fabricated citation"]
    ERR --> TTS
    R --> MET["Telemetry: route_selected, web_search_completed,<br/>direct_command_completed (no query/snippet/key)"]
```

Files changed:
- `python/web_search.py` (new): secret loader, config resolution, Brave client
  with cache and bounds, payload sanitizer/parser, trigger parser, summary
  prompt builder, spoken sanitizer, source attribution, deterministic fallback,
  error messages, CLI manual helper.
- `python/system_tools.py`: `WEB_SEARCH` Stage 1 category (checked before
  vision search) and web-search config parameters; word-boundary DATE/TIME
  routing fixes.
- `python/ai-chatbot.py`: feature-flagged client/config init, `WEB_SEARCH`
  direct handler (`_handle_web_search`), `web_search_completed` +
  `direct_command_completed` telemetry, source-follow-up memory and reset on
  history reset/RESET.
- `python/voice_metrics.py`: added `query`/`prompt`/`snippet`/`snippets` to
  redacted text fields (in addition to existing `brave_api_key` secret field).
- `config/ai-chatbot.ini`: `[web_search]` section.
- `scripts/08-install-services.sh`: installs `/usr/local/bin/web_search.py`
  (0644); existing idempotent migration adds missing `[web_search]` keys and
  preserves explicit `enabled=false`.
- `scripts-helpers/voice-bench-corpus.json`: 26 positive web-search fixtures
  and 25 negative fixtures.
- Tests/docs: `tests/unit/test_web_search.py`,
  `tests/e2e/test_chatbot_e2e.py`, `tests/unit/test_contracts.py`, README,
  AGENTS, architecture, roadmap, verification guide.

---

## 3. Secret Handling and API Key Validation

Validated on the Pi without printing or echoing the key:

- `/etc/ai-chatbot/secrets.env` exists, mode **`0o600`**, owner **root (uid 0)**.
- Current file format is **`BRAVE_API_KEY=...`** (one line, no whitespace in
  key). The loader accepts both this format and a raw key line, comments,
  optional `export`, and matching quotes; loader validation rejects control
  characters/whitespace and returns safe error codes only.
- Live Brave API request returned **HTTP 200** with a web result; initial
  single-query latency **721.0 ms** (no key printed; only status/latency/result
  count recorded).
- Key leakage audit (script reads key locally and prints booleans only):
  **not found** in `/var/log/robot-ai.log`, **not found** in
  `/var/log/robot-voice-metrics.jsonl`, **not found** in the deployed Pi repo.
- Tests verify raw/prefixed/comment/quote/export parsing, missing/invalid key
  error codes, no key in exceptions/results/telemetry/logs, and
  `voice_metrics` redaction of `brave_api_key`, `api_key`, `query`, `prompt`,
  `snippet`, `snippets`, `answer`, and text fields.
- Tests also confirm the key is not present in local summary prompts or spoken
  answers.

---

## 4. Validation Results

### Local CI-parity checks

| Check | Result |
|---|---|
| `pytest -v` | **187 passed** (includes 19 web-search tests + E2E + contracts + adjacent ASR-tolerant/weather tests) |
| `python3 -m py_compile python/*.py` | passed |
| Ruff (`python/`, `tests/`) | passed |
| ShellCheck / `bash -n` | passed |
| Trigger fixtures | **26/26 positive**, **25/25 negative** |
| Routing regression with web search enabled | all **147** Pulse fixtures detect as `SYSTEM_DIAGNOSTICS`; all **30** ASR fixtures keep their expected categories; `search for my keys`, `find my phone`, `take a picture`, volume/motor/shutdown/time/date unchanged |
| Mocked Brave API cases | success, cache hit/TTL/eviction, timeout, network error, HTTP 429/500, malformed JSON, empty results, oversized streamed body/Content-Length, query-empty, missing key |
| Security cases | prompt-injection snippets cannot call `execute_tool`/shutdown/motor; no tools passed to summary LLM; key/query/snippet/answer absent from telemetry and logs |
| Config/install contracts | `[web_search]` required keys, step 08 install/migration, explicit `enabled=false` preserved |

### Pi live validation (deployed via repo + step 08)

- Deployed `web_search.py`, migrated all 13 `[web_search]` keys, restarted
  `ai-chatbot` active; `verify-robot.sh`: **PASS=17 WARN=0 FAIL=0**; all 8
  services active.
- Brave API live queries (spaced 2.5 s):
  - 5-query API-only run: **5/5 success**, 0 errors, API latency p50
    **976.09 ms**, p95 **992.44 ms**, max **1154.66 ms**.
  - Final prompt/config run: API latency ~**0.59-1.19 s**; local LLM summary
    latency ~**2.57-6.61 s**; end-to-end search+summary ~**3.11-7.32 s** across
    tested queries (filler audio plays if the wait exceeds its 1.5 s threshold;
    final TTS follows). Cache repeat measured **0.12 ms** (cached=true).
  - Observed Brave free-tier **HTTP 429** when two requests were sent only
    ~0.3 s apart; treated as graceful `http_error` fallback (no retry/spam).
  - Weather/Celsius live verification with Pi-local `default_location` and
    `default_country` configured (not committed; template blank):
    - `what is the weather tomorrow` -> prepared query `what is the weather
      tomorrow in <CITY>, <COUNTRY> in celsius` -> Brave `units=metric` +
      configured country -> snippets from wetter.com/Met Office/Vreme in
      Celsius -> API 1024 ms, LLM summary 4645 ms -> `"According to wetter.com,
      tomorrow in <CITY> will be cloudy with temperatures between 8 and 9
      degrees Celsius."`
    - `what's the current weather` -> prepared query `what is the current
      weather in <CITY>, <COUNTRY> in celsius` -> API 984 ms, LLM summary
      2894 ms -> `"According to wetter.com, it is currently 8 degrees Celsius
      in <CITY>, <COUNTRY>."`
    - Both answers are ASCII, no Fahrenheit, no URLs, <=2 sentences, and cite
      the source whose numbers were used.
    - Explicit-location unit test confirms `weather in Berlin tomorrow` keeps
      Berlin (plus target-unit phrase), not the configured default location.
    - Regression note: an earlier variant let the 0.8B model relabel
      Fahrenheit/unitless snippet numbers as Celsius (e.g. 53/61 C). The final
      implementation prevents this with query target-unit phrasing, Brave
      `units`/`country`, snippet pre-conversion, unitless-number prompt guard,
      answer conversion, and number-matched citation.
- Representative live answers (2 sentences max, ASCII, no URLs, key not in
  answer/prompt):
  - `"According to Python documentation, Python 3.13 is a major release with
    new features like locals() and improved typing."`
  - `"According to wetter.com, tomorrow in <CITY> will be cloudy with
    temperatures between 8 and 9 degrees Celsius."`
- Missing-key live path returned `missing_key` with spoken fallback
  `"I can't search the web right now because web search isn't configured."`
  and no HTTP request.
- Existing Phase 1/Pulse regressions: full local suite passed; Pi
  `verify-robot.sh` passed all 17 checks including live LLM/VLM/tool SLA and
  camera capture.

### Soak / resource note

The feature adds **no background thread, timer, polling loop, or disk write**;
network activity is on-demand only and the cache is bounded in-memory (max 32
entries per process). No continuous network/resource behavior was added, so a
separate 60-minute soak was not triggered; the Pi live query runs, cache bound
tests, and full `verify-robot.sh` regression passed. If Phase 2A/2B changes
wake/ASR behavior, re-run the voice acceptance phrases on the final baseline.

### Packages

No new Raspberry Pi OS or pip packages are required. `requests` was already a
runtime dependency; the Brave key file already existed on the Pi.

---

## 5. Rollback and Edge Boundaries

- **One-step rollback:** set `[web_search] enabled = false` in
  `/etc/ai-chatbot/config.ini` and restart `ai-chatbot`. Pulse/config migration
  preserves an explicit `false`; `WEB_SEARCH` parsing is skipped and
  search phrases follow the existing local chat path (verified by unit/E2E
  disabled-path tests, no HTTP call).
- **Pulse boundary:** `"are you online"` remains `SYSTEM_DIAGNOSTICS`; explicit
  search/weather/news/price phrases route to `WEB_SEARCH` when enabled.
- **Follow-up behavior:** source follow-ups use remembered source names from
  the last successful search; they do not call Brave or the LLM. History
  timeout/RESET clears remembered sources.
- **Adjacent volume fix:** while finishing Phase 3, absolute volume commands
  now bypass the LLM deterministically and accept ASR-tolerant forms (`set
  volume to 40%`, `volume to forty percent`, `sit volume to forty percent`);
  relative commands (`turn volume up`) keep the scoped Stage 2 tool. Covered
  by `tests/unit/test_system_tools.py`, `tests/unit/test_chatbot_client.py`,
  and the E2E suite.
- **Remaining manual check:** speaking a few Phase 3 phrases into the real room
  microphone (for example "search the web for Raspberry Pi 5 price", "look up
  the latest Raspberry Pi news", "what's the current weather", "what's the
  weather today", then "where did you find that") to confirm VOSK recognition
  and spoken delivery. Automated deterministic parsing, mocked E2E, and live
  Pi API/LLM summary validation are complete; hands-on phrase list is in
  [VERIFICATION_GUIDE.md](../../VERIFICATION_GUIDE.md).

---

## 6. Evidence Locations

- Tests: `tests/unit/test_web_search.py` (19 tests),
  `tests/e2e/test_chatbot_e2e.py` (web-search HTTP summary + no secret leak),
  `tests/unit/test_contracts.py` (config/install/migration contracts)
- Fixtures: `scripts-helpers/voice-bench-corpus.json`
  (`web_search_fixtures`, `web_search_negative_fixtures`, `web_intent_fixtures`)
- Pi runtime logs/telemetry: `/var/log/robot-ai.log`,
  `/var/log/robot-voice-metrics.jsonl` (`route_selected` with
  `category=WEB_SEARCH`, `web_search_completed`, `direct_command_completed`)
- Pi config/secret: `/etc/ai-chatbot/config.ini` `[web_search]`,
  `/etc/ai-chatbot/secrets.env` (`0600 root:root`; never printed/committed)
- Manual client check: `sudo python3 /usr/local/bin/web_search.py "search the
  web for Raspberry Pi 5 price"`