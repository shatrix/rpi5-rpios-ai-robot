# Repeat After Me (Echo) Command

Status: **implemented and validated** (2026-12-25)

Feature category: `REPEAT_COMMAND`

A deterministic, fast "repeat after me" echo command for Shatrox. It extracts
whatever follows a natural trigger phrase and speaks it back through the
existing TTS/follow-up pipeline with no LLM call, no tool execution, and no
external network request.

---

## 1. Goals and Guarantees

- **Fast:** pure Python parsing; target routing/parse decision p95 < **5 ms**
  (measured machine-local p95 is sub-millisecond). No `llama-server` call,
  no filler wait, no external search.
- **Exact echo:** preserves payload case, punctuation, contractions, and
  internal punctuation; collapses repeated spaces; trims leading separator
  punctuation (`:`, `,`, `;`, `-`, etc.) and one pair of surrounding quotes.
  No terminal period is appended to the echoed text.
- **Payload isolation:** words like `stop moving`, `take a picture`,
  `shut down`, `set volume to forty percent`, `search the web for news`, or
  `check your vitals` after the trigger are spoken only; they never reach
  another command route or tool.
- **Bounded:** configurable `max_chars` (default 400); too-long payloads get a
  short refusal instead of speaking unbounded text.
- **Honest empty handling:** a bare trigger (`repeat after me`) or a payload
  that cleans to empty prompts `"What would you like me to repeat?"`.
- **Feature-flagged:** `[repeat_command] enabled = true` in the production
  template (code fallback `false` for tests/CI); setup step 08 migrates
  missing keys and preserves an explicit `enabled=false` rollback.

---

## 2. Trigger Phrases and Parser Design

Parser module: `python/repeat_command.py` (`parse_repeat_command`,
`RepeatRequest`, `resolve_config`).

### Accepted forms

| Family | Examples |
|---|---|
| Core | `repeat after me anything`, `repeat after me: Hello, World!`, `repeat after me, good night` |
| Wake/polite prefixes | `hey jarvis repeat after me ...`, `can you repeat after me ...`, `could you please repeat after me ...`, `please repeat after me ...`, `would you kindly repeat after me ...`, `i want you to repeat after me ...`, `just repeat after me ...` |
| What-I-say | `repeat what i say hello`, `repeat what I said we are live`, `repeat what i tell you good morning`, `repeat exactly what i say ...` |
| Say/echo | `say after me hello`, `echo after me testing one two`, `say exactly hello there`, `echo exactly hello`, `say this hello world`, `say that we made it`, `say the following good night`, `echo this: hello`, `echo hello` |
| Repeat variants | `repeat this hello`, `repeat that hello`, `repeat exactly hello`, `repeat exactly this hello`, `repeat the phrase hello`, `repeat the words hello world`, `repeat the following hello world`, `repeat back to me hello`, `repeat back hello`, `repeat me hello` (ASR dropped "after") |
| Copy | `copy me hello`, `copy after me hello` |
| Optional please | `repeat after me please` (empty prompt / no payload) and `repeat after me please hello` -> `hello` |
| ASR/text normalization | case-insensitive triggers and prefixes; preserves payload case; collapses whitespace; normalizes smart quotes/apostrophes and em/en dashes; accepts colon/comma separators; accepts one pair of outer quotes |

### Negative guards

- Anchored negation prefixes: `don't/do not/never/stop` + `repeat/say/echo/copy`
  (after wake/politeness prefixes) return no match and fall through to chat;
  payload text such as `repeat after me never say never` is still echoed.
- Trigger must be at the start after prefixes, so questions/statements
  (`why did you repeat after me`, `what does repeat after me mean`) do not
  trigger.
- Demonstrative `say/repeat this|that` with only `again` (`say that again`,
  `repeat that again please`) falls through to chat as a request to repeat the
  previous answer rather than echoing the literal word "again".
- Bare `say hello`, `repeat a joke`, `repeat the time`, `copy that`,
  `copy this`, or standalone `repeat` do not trigger (avoids hijacking normal
  chat or other commands).

### Payload extraction

1. Strip leading wake/politeness prefixes with anchored regexes.
2. Match the most specific trigger pattern first; capture everything after it.
3. Strip leading separator punctuation; handle optional leading `please`
   when standalone or followed by a separator/space.
4. Normalize smart quotes/dashes and control characters, collapse whitespace.
5. Strip one matching pair of outer quotes only when there is no same quote
   inside the payload.
6. Return `RepeatRequest(payload, trigger, too_long)`; `too_long` is computed
   against `[repeat_command] max_chars`.

---

## 3. Runtime Integration and Safety

- **Router (`python/system_tools.py`):** `REPEAT_COMMAND` is checked first in
  `detect_command_category()` when `repeat_command_enabled` is true, before
  volume/time/date/stop/camera/motor/Pulse/web-search/vision categories. This
  guarantees payload words never escape as actions. Disabled -> normal prior
  routing.
- **Handler (`python/ai-chatbot.py`):** `_handle_repeat_command()` runs
  directly after `route_selected(category=REPEAT_COMMAND, route=command)`:
  - valid payload -> `_sanitize_spoken_text(payload)` -> save history ->
    Q&A display -> `speak_answer()` (existing streaming or legacy TTS +
    follow-up). Payload is not passed through `_naturalize_response`, so no
    punctuation is added.
  - empty -> `"What would you like me to repeat?"`
  - too long -> `"That's too long for me to repeat."`
  - cancellation/turn checks are performed before history/display/speech.
- **No actions:** handler never calls `execute_tool`, `motor_*`, `set_volume`,
  web search, camera, shutdown, or `llama-server`; tests assert zero LLM/tool
  calls and that `repeat after me stop moving` does not stop motors.
- **Config (`config/ai-chatbot.ini`):**
  ```ini
  [repeat_command]
  enabled = true
  max_chars = 400
  ```
  Code defaults: `enabled=false`, `max_chars=400`. Setup step 08 installs
  `/usr/local/bin/repeat_command.py` and adds missing config keys; explicit
  `enabled=false` is preserved. Rollback: set `enabled=false`, restart
  `ai-chatbot`; repeat phrases return to the existing chat path.
- **Telemetry/privacy:** additive `repeat_command_completed` event with
  `trigger`, `payload_chars`, `empty`, `too_long`, `result_chars`, and
  `latency_ms`, plus existing `route_selected` and `direct_command_completed`
  (`category=REPEAT_COMMAND`). Raw payload/answer text is never logged in
  telemetry or `/var/log/robot-ai.log`; only lengths/enums/timings are
  recorded. Q&A display/history show the spoken reply as normal assistant
  output (same as any reply).
- **No network or disk writes:** pure in-process parsing and normal TTS only.

```mermaid
flowchart LR
    T["Completed VOSK transcript"] --> P["Strip wake/politeness prefixes"]
    P --> N{"Negation guard?"}
    N -->|yes| F["Existing router / chat path"]
    N -->|no| M["Anchored trigger match<br/>repeat after me / say / echo / copy ..."]
    M -->|no match| F
    M -->|match| X["Capture + clean payload<br/>preserve case/punctuation; bound max_chars"]
    X --> H["Direct handler (no LLM/tools)"]
    H --> O["Echo payload text / prompt if empty / refusal if too long"]
    O --> TTS["Existing TTS + history + follow-up"]
    H --> MET["Telemetry: route_selected, repeat_command_completed,<br/>direct_command_completed (lengths only, no payload text)"]
```

---

## 4. Verification

### Local automated coverage

- `tests/unit/test_repeat_command.py` (7 tests):
  - 48 positive corpus fixtures x exact payload/trigger, p95 parse latency
    gate <5 ms.
  - 29 negative corpus fixtures (including `say that again` variants).
  - payload cleaning/preservation (case, punctuation, quotes, smart
    quotes/dashes, contractions, whitespace, `please`, max_chars/too_long,
    config clamps).
  - router precedence/feature flag/payload action words.
  - bot direct path: exact echo, no LLM/stream/tool, telemetry/privacy,
    history/display, empty, too-long, disabled chat fallback, payload
    `stop moving`/`take a picture` no action.
- `tests/e2e/test_chatbot_e2e.py`: real HTTP stub test confirms repeat command
  makes **zero** llama-server requests and zero tool calls.
- `tests/unit/test_contracts.py`: config keys, step 08 install, migration, and
  explicit rollback preservation.
- `scripts-helpers/voice-bench-corpus.json`: `repeat_command_fixtures` (48)
  and `repeat_command_negative_fixtures` (29).

### Pi validation (2026-12-25)

- Deployed with `./deploy-to-rpi.sh <RPI_IP> <user>` and
  `sudo ./setup.sh --force --step 08`: installed
  `/usr/local/bin/repeat_command.py`, updated `ai-chatbot.py`,
  `system_tools.py`, and `voice-bench-corpus.json`, and migrated
  `/etc/ai-chatbot/config.ini` with `repeat_command.enabled`,
  `repeat_command.max_chars` (`enabled = true`, `max_chars = 400`).
- Restarted `ai-chatbot`; all 8 services active (`llama-server`,
  `ai-chatbot`, `shatrox-buttons`, `shatrox-display`,
  `shatrox-touch-monitor`, `shatrox-volume-monitor`,
  `shatrox-motor-control`, `startup-sound`).
- Installed CLI:
  `sudo python3 /usr/local/bin/repeat_command.py "repeat after me anything"`
  -> `{"matched": true, "payload": "anything", "payload_chars": 8,
  "too_long": false, "trigger": "repeat_after_me"}`.
- Installed parser/router checks on Pi: 8 variant/negative cases passed
  (including `Hey Jarvis, can you say after me: Hello, World!`, `repeat what
  I said we are live`, `echo hello`, `copy me good night`, `repeat me hi`,
  `say that again` fallthrough, `don't repeat after me hello` fallthrough);
  payload isolation (`stop moving`, `take a picture`, `search the web for
  news`, `set volume to forty percent`) all routed `REPEAT_COMMAND`;
  disabled feature fell through (`None`); combined parse + router max
  **3.8 ms** on the Pi.
- `sudo bash scripts-helpers/verify-robot.sh`:
  **PASS=17 WARN=0 FAIL=0** (live llama-server health, text, tool-call JSON,
  and vision SLA passed).
- Local: **196 pytest passed**, Ruff, ShellCheck, `py_compile`, `bash -n`,
  `git diff --check` passed; privacy scan remains clean.
- Manual room-mic voice checks remain user-facing in
  `VERIFICATION_GUIDE.md` (core phrases, dropped/misheard variants, payload
  command words, empty trigger, too long, disabled rollback); no live
  room-mic utterance was injected during headless validation.

---

## 5. Files Changed

- `python/repeat_command.py` (new): deterministic parser, config, CLI helper.
- `python/system_tools.py`: `REPEAT_COMMAND` earliest-priority routing params.
- `python/ai-chatbot.py`: feature-flagged config/init, direct handler,
  telemetry, routing call params.
- `config/ai-chatbot.ini`: `[repeat_command]` section.
- `scripts/08-install-services.sh`: installs `repeat_command.py`; existing
  config migration adds `[repeat_command]` keys.
- `scripts-helpers/voice-bench-corpus.json`: repeat fixtures/negatives.
- `tests/unit/test_repeat_command.py`, `tests/unit/test_contracts.py`,
  `tests/e2e/test_chatbot_e2e.py`.
- Docs: `README.md` (complete voice/socket command reference + routing chart),
  `AGENTS.md`, `docs/VOICE_ARCHITECTURE.md` (component/flow/routing charts),
  `docs/plans/VOICE_ROADMAP.md`, `VERIFICATION_GUIDE.md`, this document.
