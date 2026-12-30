# Arabic / Egyptian Arabic On-Device Feasibility Spike (Pi 5 4 GB)

Date: 2026-12-30  
Status: **Paused after Gate 1 (PASS), Gate 2 (PASS), and Gate 3 (BLOCKED on noisy mic + autoregressive ASR; CTC FastConformer next)**  
Scope: **100% on-device Raspberry Pi 5 (4 GB RAM, `aarch64`, CPU only).** No LAN/GPU offload, no cloud APIs, and zero runtime modifications to the production English robot stack.

---

## 1. Executive Summary

| Gate | Target Component | Best Tested Candidate | Size / RAM | Pi 5 Latency | Status |
|---|---|---|---|---|---|
| **Gate 1 (TTS)** | Egyptian Arabic + English code-switching voice | `oddadmix/tiny-voca-neural-egyptian-code-switching` (`fp32` ONNX + ARM64 `espeak-ng-arz`, zero PyTorch) | `26 MB` ONNX (`121-239 MiB` RSS) | `170-256 ms` / 4-6 s clip (`24-28x` RT) | **PASSED** (~80% Egyptian accuracy by ear; needs RMS loudness tuning) |
| **Gate 2 (LLM)** | Egyptian Arabic conversation + English comparison | `IFM/Jais-3-0.9B-Q4_K_M.gguf` (`reasoning_effort=low`, `--jinja`) | `636 MB` GGUF (`1.25 GiB` RSS) | `1.2-4.9 s` (`11.1-12.1 tok/s`, `4.3-5.5 s` boot) | **PASSED** (fluent Masri; beat `Qwen3.5-0.8B` 5-2-1 in English; text-only / no vision) |
| **Gate 3 (ASR)** | Native Egyptian speech recognition on robot USB mic | `sherpa-onnx-moonshine-base-ar` (`119 MB`) & `moeshawky/faster-whisper-small-egyptian-arabic` (`483 MB`) | `365 MiB` / `512 MiB` RSS | `233-401 ms` (Moonshine) / `5.1-51.0 s` (Whisper Small) | **FAILED on real mic** (10x-30x USB mic noise floor + autoregressive hallucination loops) |

**Key takeaway:**
- On-device **voice (`tiny-voca`)** and **brain (`Jais-3-0.9B`)** are both proven viable on a 4 GB Pi 5 with ~`1.5-1.8 GiB` free headroom.
- On-device **ears (ASR)** are the remaining blocker: `faster-whisper-small` is 9-20x too slow on Pi 5 CPU, and both Moonshine and Whisper hallucinate badly on noisy short mic clips. The next candidate is **`NAMAA-Space/EgypTalk-ASR-v2`** (NVIDIA FastConformer Hybrid Large 115M, CC-BY-4.0, 200+ h native Egyptian), exported once to `sherpa-onnx` INT8 CTC ONNX (~`115 MB`) and re-tested alongside the upcoming Poly Calisto 3200 speakerphone.

**Legacy branch note:** `remotes/origin/arabic-support` (`82fc703`, Dec 2025) predates Phase 1 streaming, Parakeet ASR, and Phases A1-A3b; it uses MSA-biased VOSK MGB-2 (`318 MB`), an old Ollama model, and `espeak-ng` fallback. Do **not** merge or rebase it; start clean if/when Arabic support is implemented.

---

## 2. Persistent Archive on the Raspberry Pi

All downloaded models, compiled binaries, scripts, and recorded WAV files were moved out of `/tmp` and `/var/tmp` into a persistent, reboot-safe location on the NVMe root filesystem (~`2.1 GB` total):

```text
/var/lib/ai-chatbot/arabic-spike/
├── tiny-voca/                          # 486 MB (ONNX + phonemizer + ARM64 espeak-ng-arz build)
│   ├── tiny-voca-neural-egyptian-fp32.onnx   # 26.0 MB fp32 ONNX (opset 17, Apache-2.0)
│   ├── code/                           # arz_frontend, dizione, tiny_voca text frontend
│   ├── phonemizer/                     # CMUdict + g2p.npz (1.8 MB LFS binary fetched)
│   └── espeak-arz/build/               # Compiled ARM64 espeak-ng fork with Cairene `arz` voice
├── jais3/                              # 636 MB
│   ├── Jais-3-0.9B-Q4_K_M.gguf         # 635.3 MB K2 Horizon GGUF (Apache-2.0)
│   ├── run_compare_and_speak.py        # Qwen3.5 vs Jais-3 English bench + live Masri LLM->TTS
│   └── server_prodflags.log
├── asr/                                # 990 MB
│   ├── egy_corpus.json                 # 20-phrase Egyptian command + chat test corpus
│   ├── human_wavs/                     # 20 real human 16 kHz mono WAV recordings from USB mic
│   ├── prompt_wavs/                    # 20 pre-synthesized tiny-voca prompts + start/done beeps
│   ├── synth_wavs/                     # 5 Jais-3 -> tiny-voca WAVs (raw + _safe.wav)
│   ├── sherpa-onnx-moonshine-base-ar-quantized-2026-02-27/  # 135 MB extracted (.ort + tokens)
│   ├── fw-small-egy/                   # moeshawky/faster-whisper-small-egyptian-arabic (483 MB)
│   ├── venv/                           # Isolated venv (faster-whisper 1.2.1, ctranslate2 4.9.5)
│   ├── prep_prompts.py
│   ├── record_egy.py
│   └── bench_moonshine.py
└── cache/
    └── arz_frontend/                   # Pre-built paradigm cache (saves 98.4 s first-run build)
```

All hardcoded paths inside the four helper scripts under `/var/lib/ai-chatbot/arabic-spike/` were updated to point to this persistent tree, and the relocated `venv/bin/python` was verified (`import faster_whisper` -> `1.2.1`).

---

## 3. Gate 1: On-Device Egyptian Arabic TTS

### 3.1 Candidate Landscape (HF Sweep, On-Device CPU Filter)

Every studio-natural Egyptian TTS checked on Hugging Face (`mohammedaly22/VoiceTut-TTS` `2.34 GB` OmniVoice / `1.29 GB` Q8_0 GGUF, `rassmos/egyptian-arabic-tts-GGUF` VoxCPM `874 MB` + `1.91 GB` mmproj, `NAMAA-Space/NAMAA-Egyptian-TTS` Chatterbox 536M, `MAdel121/f5-tts-egyptian-arabic`, `ehabnegm/higgs-tts-3-4b-egyptian-v3`, `abdullah-khaled/xtts-egyptian-arabic`) is 500M-4B GPU/high-RAM class and not viable on a 4 GB Pi 5 CPU.

CPU-viable candidates verified on Hugging Face:

| Model | Size / Format | License | Dialect | Notes |
|---|---|---|---|---|
| **`oddadmix/tiny-voca-neural-egyptian-code-switching`** | `26.0 MB` fp32 ONNX + `51.6 MB` `espeak-ng-arz` source (`5.73M` params) | Apache-2.0 weights/code; GPL-3.0 `espeak-ng` fork | Egyptian Cairene + English code-switching (`arzcs_male`, `arzcs_female`) | **Tested on Pi 5.** Takes plain unvocalized Arabic + Latin English; zero PyTorch needed with ONNX Runtime. |
| **`Rabe3/kemetone`** | `312.1 MB` `kemetone.pth` (Kokoro-82M / `Nabra-82M` base, **PyTorch only, no ONNX in repo**) | Apache-2.0 | Egyptian Cairene (24 kHz) | Not tested yet. Model card examples are all fully diacritized Egyptian Arabic; unvocalized Masri needs an Egyptian-aware diacritizer plus ONNX export. |
| **Piper `ar_JO-kareem-medium`** | ~`60 MB` ONNX | MIT/GPL | MSA (Jordanian accent), **not** Egyptian | Reliable MSA fallback. Note: Pi currently has Piper `1.2.0`; `OHF-Voice/piper1-gpl v1.9.2` (2026-12-15) fixes ARM64/Arabic long-text issues. |
| **Custom fine-tuned Piper VITS Egyptian** | ~`60 MB` ONNX | Open | Egyptian | Long-term option if 30-60+ min clean single-speaker Egyptian dataset is trained on GPU and exported to ONNX. |

### 3.2 How `tiny-voca` Was Built & Run Without PyTorch on Pi 5

1. Cloned `oddadmix/tiny-voca-neural-egyptian-code-switching` with `GIT_LFS_SKIP_SMUDGE=1` and fetched only `tiny-voca-neural-egyptian-fp32.onnx` (`26 MB`), `phonemizer/g2p.npz` (`1.8 MB`), and `espeak-ng-arz.tar.gz` (`52 MB`).
2. Compiled the custom `espeak-ng` Cairene fork natively on Pi 5 ARM64 in **`30 s`**:
   ```bash
   cmake -B build -DCMAKE_BUILD_TYPE=Release -DUSE_LIBPCAUDIO=OFF -DUSE_LIBSONIC=OFF -DUSE_MBROLA=OFF
   cmake --build build -j4
   ```
   Verified voice registration: `5  arz  --/M  Egyptian_Arabic  sem/arz  (ar-eg 5)(ar 8)`.
3. Stubbed `sys.modules["tiny_voca"]` with `__path__ = [".../code/tiny_voca"]` so `from tiny_voca import text` loads only the pure-Python `arz_frontend` + `dizione` frontend without triggering `import torch` inside `tiny_voca/__init__.py`.
4. Executed `tiny-voca-neural-egyptian-fp32.onnx` directly via the Pi's existing `onnxruntime 1.32.0` (`intra_op_num_threads=2`, `inter_op_num_threads=1`) with inputs `(tokens, stress, voice, speed)` -> `24 kHz` float32 audio.

### 3.3 Measured Pi 5 Results (16 Clips Total: 6 Initial + 10 Extended)

- **Cold-start & RAM discovery:**
  - First-ever run built the `arz_frontend` verb/adjective paradigm cache (`~/.cache/arz_frontend/tags-9-9e33178ba7db0eee.tsv.gz`) in **`98.4 s`** (one-time).
  - Subsequent startups with cached lexicon: first phrase **`1.75 s`** (`ort=130 ms`), **`239 MiB` RSS** (`244,912 kB`).
  - With `ARZ_LEXICON=off` (shape rules only): first phrase **`130 ms`** (`ort=132 ms`), **`121 MiB` RSS** (`124,064 kB`).
- **Warm synthesis performance across 16 clips (male + female, pure Masri + code-switching):**
  - Unknown phonemes: **`0`** on every clip.
  - Phonemizer: **`30-56 ms`** (`164-218 ms` on first English `dizione` load).
  - ONNX synthesis: **`125-215 ms`** for `4.0-6.1 s` of 24 kHz audio.
  - Total warm latency: **`165-256 ms`** (**`23-28x` real-time**, RTF `0.036-0.043`).
- **Loudness & USB audio dongle hardware finding:**
  - Raw `tiny-voca` output sits at only **`0.039-0.049` RMS** (~`-27 dBFS`), sounding noticeably quieter than English Piper at `65%` speaker volume (required `89%` speaker volume initially).
  - Normalizing to `0.23` RMS at `89%` speaker volume **and** `0.15` RMS on `01_stop_1.wav` both drew enough USB current to briefly reset the C-Media USB audio dongle (`aplay: pcm_write: write error: No such device`, `usb 3-1: New USB device found`).
  - Only **`0.09-0.11` RMS** at `65%` speaker volume was verified 100% stable with zero resets (though slightly quieter than English Piper); any higher RMS target (e.g. `0.14-0.15`) is **not verified** on the current dongle and must be re-tuned on the Poly Calisto 3200 once installed.
- **Human listening verdict:** Good/acceptable for a 26 MB on-device model (~80% accurate Egyptian pronunciation, clean code-switching, occasional letter/vowel misses on unvocalized words; fixed robot replies can be tuned close to 100%).

---

## 4. Gate 2: On-Device Masri LLM (`Jais-3-0.9B-Q4_K_M`) & English Comparison

### 4.1 Setup & `llama-server` Compatibility

- Model: `IFM/Jais-3-0.9B-GGUF` -> `Jais-3-0.9B-Q4_K_M.gguf` (`635.3 MB`, Apache-2.0, K2 Horizon architecture, text-only, 128K context).
- Compatibility: `/usr/local/bin/llama-server` on the Pi (`1.2.0-dev`, commit `9b63a3c`) **already has `k2-horizon` compiled in** -- no rebuild was needed.
- Launched temporarily on `127.0.0.1:18089` alongside the production `Qwen3.5-0.8B` (`:8080`) using identical production flags (`-c 2048 -np 1 -t 4 -tb 4 -b 512 -ub 512 -fa on -ctk q8_0 -ctv q8_0 --cache-ram 0 --jinja --no-webui`):
  - **Cold boot:** `4.28 - 5.54 s`
  - **RSS:** **`1.25 GiB`** (`1,311,824 kB`) vs `Qwen3.5-0.8B + mmproj` **`1.43 GiB`** (`1,466,096 kB`).
  - **Speed (`reasoning_effort=low`):** **`11.1 - 12.1 tok/s`**, prompt eval **`258 - 429 ms`**.

### 4.2 Reasoning Mode Finding (`low` vs `high`)

- **`reasoning_effort=high` (IFM default): UNUSABLE for a voice robot.** Spent **`39.4 - 50.9 s`** per request generating `405 - 512` English reasoning tokens; 2 of 3 prompts hit `max_tokens=512` with an empty final `content`, and the one completed reply drifted toward stiffer MSA.
- **`reasoning_effort=low` (no thinking): REQUIRED for voice.** Replied in **`1.2 - 4.9 s`** with zero reasoning overhead (`r_len=0`) and natural Egyptian phrasing.

### 4.3 Live Masri Benchmark (10 Prompts, `reasoning_effort=low`, `temp=0.4`)

| Prompt | Wall | Output Summary | Verdict |
|---|---:|---|---|
| P1 Intro (`عرفني بنفسك بالمصري`) | `4.93 s` | `أهلاً بيك! أنا شاتروكس، مساعدك الذكي على Raspberry Pi. بحاول أساعدك في كل حاجة من أول "إزيك" لحد حل المشاكل التقنية.` | Good (natural Masri + code-switch) |
| P2 Egyptian joke | `2.54 s` | `ليه الفزورة راحت للدكتور؟ عشان لقى "حبة غلطة" في كلامها!` | Weak (0.9B nonsense pun) |
| P3 RAM vs HDD | `3.78 s` | `الرام هو الذاكرة السريعة اللي بتشيل الملفات اللي بتستخدمها دلوقتي، أما الهارد ديسك فهو التخزين اللي بيشيل كل ملفاتك وصورك.` | Good (Qwen3.5 had hallucinated "sand/silicon nitrogen") |
| P4 Robot command intent (`تعالى هنا / لف`) | `5.58 s` | Answered generically in third person about gesturing to someone | Weak -- confirms deterministic Python routing is mandatory |
| P5 Pi battery drain (code-switch) | `14.42 s` | `بص يا باشا...` then 3 verbose markdown bullets (got thermal throttling backwards) | Mixed (great tone, 0.9B hallucination + ignored length cap) |
| P6 Cold weather drink | `2.98 s` | `خد معاك شوربة أو مية سخنة، أو كوباية شاي بالنعناع، لأن الحاجات دي بتسخن الجسم.` | Good |
| P7 Math (`150 - 65`) | `1.21 s` | `فاضل معاك 85 جنيه.` | Good (exact) |
| P8 Can't sleep / work stress | `10.27 s` | `يا عم، مفيش مشكلة خالص...` (drifted into wordy 30-min sleep/work cycle + emojis) | Mixed (great tone, needs `max_tokens ~80` + emoji strip) |
| P9 Pyramids | `1.56 s` | `الأهرامات موجودة في مصر، وبناها الفراعنة.` | Good |
| P10 Can you fly? | `4.29 s` | `لأ طبعاً، مش هقدر أطير... عشان الطيران محتاج أجنحة، وعشان مفيش أجنحة في جسمي، مش هقدر أتحرك في الهوا.` | Good |

### 4.4 Live End-to-End Pipeline (`Jais-3-0.9B` -> Text Clean -> `tiny-voca` -> Speaker)

Ran 5 Masri prompts end-to-end (`max_tokens=90`, markdown/emoji stripped, `0.11` RMS at `65%` speaker):
- `A1_intro`: LLM `4.50 s` (`10.7 t/s`), TTS `2.62 s` (cold lexicon load) -> natural Masri self-intro.
- `A2_ram`: LLM `3.76 s` (`11.1 t/s`), TTS `656 ms` -> clean RAM vs HDD explanation.
- `A3_drink`: LLM `2.36 s` (`10.9 t/s`), TTS `195 ms` -> note occasional 0.9B slip (`اشرب مية ساقعة` to warm up).
- `A4_math`: LLM `1.25 s` (`11.0 t/s`), TTS `107 ms` -> `فاضل معاك 85 جنيه.`
- `A5_fly`: LLM `3.46 s` (`10.1 t/s`), TTS `339 ms` -> stayed accurate on physics, slight drift ("طائر بيطير في الفضاء").
- Human verdict: Acceptable/good Egyptian dialect end-to-end; loudness slightly below Piper at `0.11` RMS.

### 4.5 English Head-to-Head: `Qwen3.5-0.8B` vs `Jais-3-0.9B-Q4_K_M`

Tested back-to-back on the live Pi (`temp=0.3`, `max_tokens=100`, identical system prompt):

| Test | `Qwen3.5-0.8B` (`:8080`, `1.43 GiB`) | `Jais-3-0.9B-Q4_K_M` (`:18089`, `1.25 GiB`, `low`) | Winner |
|---|---|---|---|
| E1 Bat & ball (`$1.10`) | Wrong (`0.55`, wrote `$b = b + 1$`) -- `9.6 t/s` | **Right** (`$0.05` / 5 cents) -- `11.2 t/s` | **Jais-3** |
| E2 5 machines / 5 min | Wrong (`100 minutes`) -- `10.0 t/s` | **Right** (`5 minutes`, `1.36 s`) -- `9.8 t/s` | **Jais-3** |
| E3 Linux RAM vs swap | Backwards ("swap uses faster storage") -- `9.7 t/s` | **Right** (volatile fast RAM vs slower buffer) -- `11.4 t/s` | **Jais-3** |
| E4 Most moons + Saturn's largest | Outdated (`Jupiter`, Titan) -- `9.3 t/s` | **Right** (`Saturn`, 146, Titan) -- `11.6 t/s` | **Jais-3** |
| E5 3 apples - 1 - 1 | **Right** (`1 apple left`) -- `9.6 t/s` | Wrong (`3 apples left`, trick reflex) -- `11.7 t/s` | **Qwen3.5** |
| E6 Pi 80 C fixes | Self-contradictory ("reducing or increasing fan speed") | Weak on cooling (memory leaks / smaller model) | **Tie (both weak)** |
| E7 Exact format (3 capitals, commas only) | Missed (`Berlin, Paris, and London.`) | **Exact** (`Paris, Berlin, Rome`) | **Jais-3** |
| E8 Metal vs wood spoon | **Cleaner** (conducts heat away from hand) | Slightly garbled ("away from the spoon") | **Qwen3.5** |

**Result:** `Jais-3-0.9B` won **5-2 (1 tie)** in English, ran **~15% faster** (`11.0-11.7` vs `9.2-10.2 tok/s`), and used **~180 MiB less RAM**. Its sole functional trade-off is **no vision (`mmproj`)**.

---

## 5. Gate 3: On-Device Egyptian Arabic ASR

### 5.1 Synthetic Baseline (Same 5 `tiny-voca` WAVs, 4 CPU Threads)

| Metric | `sherpa-onnx-moonshine-base-ar` (`119 MB`) | `moeshawky/faster-whisper-small-egyptian-arabic` (`483 MB`, `int8`, `beam=1`) |
|---|---:|---:|
| Runtime | Existing `sherpa_onnx 2.0.4` (`from_moonshine_v2`) | Isolated venv `faster-whisper 1.2.1` + `ctranslate2 4.9.5` |
| Load time | `1.39 s` | `1.64 s` |
| Peak HWM / RSS | **`455 MiB` / `365 MiB`** | `641 MiB` / `512 MiB` |
| `A4_math` (2.41 s) | **`397 ms`** (RTF `0.165`) | **`7,885 ms`** (RTF `3.27`, **20x slower**) |
| `A3_drink` (3.99 s) | **`766 ms`** (RTF `0.192`) | **`13,139 ms`** (RTF `3.29`, **17x slower**) |
| `A1_intro` (9.18 s) | **`2,428 ms`** (RTF `0.264`) | **`22,256 ms`** (RTF `2.42`, **9x slower**) |
| Transcript quality | Cleaner on 4/5 clips (`شاي كرك`, `الرام`, `عشان أسهل الأمور عليك`) | Better on `85` digits and `بتخزن`; worse on `A1/A2/A3` |

**Why Whisper Small is unworkable on Pi 5:** Whisper pads every utterance to a full 30 s mel spectrogram through its 244M encoder (`7.9 s` even for a `2.4 s` phrase), disproving desktop x86 real-time assumptions on ARM64 Pi 5.

### 5.2 Real-Human 20-Phrase Egyptian Corpus (`human_wavs/`)

Recorded 20 real native Egyptian phrases through the robot USB mic (`arecord -D plughw:0,0 -f S16_LE -r 16000 -c 1`, `Mic Capture 30 [86%]`, `ai-chatbot` stopped during capture):
- Commands (16): `اقف`, `وقف دلوقتي`, `امشي لقدام`, `ارجع لورا شوية`, `لف شمال`, `لف يمين`, `لف في الأوضة`, `تعالى هنا`, `دور على كوباية`, `شايف إيه قدامك`, `خد صورة`, `الساعة كام دلوقتي`, `علي الصوت شوية`, `خلي الصوت خمسين في المية`, `درجة حرارتك كام`, `قولي حالة النظام`.
- Chat / code-switch (4): `ازيك يا شاتروكس عامل إيه النهارده`, `اشرحلي الفرق بين الرام والهارد ديسك`, `الجو ساقعة النهارده أشرب إيه`, `الواي فاي والبطارية شغالين كويس على الـ Raspberry Pi`.

### 5.3 Real-Mic Results & Audio Forensics

| Model / Preprocessing (20 Real Human WAVs) | Latency (p50 / p95) | Normalized Arabic WER | Key Behavior |
|---|---:|---:|---|
| `sherpa-onnx-moonshine-base-ar` (raw) | `339 ms` / `754 ms` | **`141.2%`** (`96/68`) | Severe autoregressive loops (`أنا متطرف`, `مرحباً بكم`, `لا أستطيع أن أقول ذلك`) |
| `sherpa-onnx-moonshine-base-ar` (adaptive trim + RMS norm) | `233 ms` / `511 ms` | **`116.2%`** (`79/68`) | Matched `02_stop_2` (`وقف دلوقتي`) exact; still looped (`نعم. نعم.`, `أنا متطرف`) |
| `sherpa-onnx-moonshine-base-ar` (`webrtc_noise_gain`) | `401 ms` / `765 ms` | **`186.8%`** (`127/68`) | Residual static still triggered loops (`نحن نحن نحن...`) |
| `faster-whisper-small-egyptian-arabic` (`int8`, first 16/20 clips) | **`21.9 s` / `33+ s`** *(cancelled at 5 min)* | **~`100%+`** (`0/16` clean commands) | Both 10x+ too slow (`5.1-51.0 s`) AND hallucinated (`مرحباً`, `لا يجب أن يكون هناك`, `لقد فررت`) |

**Audio forensics root cause (verified by listening to `04_back.wav`, `08_come_here.wav`, `12_time.wav` and measuring RMS envelopes):**
- Human Egyptian speech was clearly audible, **but broadband static/wind bursts sat directly over the speech**.
- Measured 25th-percentile noise floor:
  - Earlier English human corpus (`/var/lib/ai-chatbot/voice-corpus/`): **`0.0005 - 0.0007`** (peak `0.021 - 0.046`, SNR ~30-35 dB).
  - Today's Egyptian human corpus (`/var/lib/ai-chatbot/arabic-spike/asr/human_wavs/`): **`0.0031 - 0.0170`** (peak `0.017 - 0.083`, SNR ~6-12 dB -- **10x-30x higher noise floor**, likely Active Cooler fan spin-up + cheap USB mic static on wall power).
- Autoregressive encoder-decoder ASR models (`Moonshine`, `Whisper`) collapse into hallucination loops under this noise, whereas **CTC FastConformer** models (like our English Parakeet CTC 110M, which achieved `6.5%` WER / `0` silence hallucinations on this Pi) cannot invent multi-word loops from static.

---

## 6. Wake Word, Stop Controls & Architecture Options

- **Wake word / stop controls (`not verified` / not implemented yet):** Pre-trained OpenWakeWord is English-only; `يا جارفيس` requires custom training or `sherpa-onnx` KWS. Keep **K1 push-to-talk / emergency stop** as Layer-1 safety and add Arabic stop phrases (`اقف`, `وقف`, `اسكت`, `بطل`, `خلاص`) when Arabic ASR is live.
- **On-device architecture choices on 4 GB Pi 5:**
  - **Option A (Keep Vision, Egyptian Commands + Fixed Replies):** Keep `Qwen3.5-0.8B` VLM, swap only ASR + `tiny-voca` TTS in `ar-EG` profile, handle robot commands via deterministic Arabic regex/lexicon router. Weak Masri free-chat.
  - **Option B (Dual-Profile `llama-server` Swap -> `Jais-3-0.9B`):** `ar-EG` profile swaps `llama-server` to `Jais-3-0.9B-Q4_K_M` (`~4.5 s` switch, `1.25 GiB` RSS, `11-12 tok/s`), plus Egyptian CTC ASR + `tiny-voca` (`~1.8 GiB` total active RAM). Natural Masri conversation + deterministic commands; VLM camera descriptions (`what do you see`) unavailable while in `ar-EG` profile (YOLO/Depth remain unaffected).
  - **Option C (8 GB Hardware / CM5):** Full simultaneous bilingual chat + VLM (`Jais-3-3.7B` or `Qwen3.5-4B` + VLM) without profile swapping.

---

## 7. Next Steps When Resuming

1. **Export `NAMAA-Space/EgypTalk-ASR-v2` to `sherpa-onnx` INT8 CTC ONNX (~`115 MB`):**
   - Source: `NAMAA-Space/EgypTalk-ASR-v2` (`asr-egyptian-nemo-v2.0.nemo`, `459 MB`, `CC-BY-4.0`, 200+ h native Egyptian, base `nvidia/stt_ar_fastconformer_hybrid_large_pcd_v1.0`).
   - Official exporter: `k2-fsa/sherpa-onnx` `scripts/nemo/fast-conformer-hybrid-transducer-ctc/export-onnx-ctc-non-streaming.py` (one-time offline export on a machine with `torch` + `nemo_toolkit[asr]`, then INT8 quantize).
   - Runtime on Pi: plugs directly into existing `sherpa_onnx.OfflineRecognizer.from_nemo_ctc` (`python/asr_engine.py`) with zero new Pi dependencies (~`125-200 ms` expected, zero autoregressive hallucination loops).
   - Benchmark first against the **existing 20 noisy WAVs** in `/var/lib/ai-chatbot/arabic-spike/asr/human_wavs/`.
2. **Re-record clean 20-phrase Egyptian corpus after Poly Calisto 3200 arrives** (verify noise floor drops back to `<0.001`) and re-benchmark both `EgypTalk-ASR-v2` INT8 CTC and `sherpa-onnx-moonshine-base-ar`.
3. **Optional untested candidates for later comparison:** `TelegramMessenger/TinyASR` `models/ar.tzf.gz` (`29.8 MB` INT4 Zipformer, Egyptian WER `not verified`) and `Rabe3/kemetone` (if exported to ONNX + paired with an Egyptian diacritizer).

---

## 8. Pi Clean-State Restoration Verification (2026-12-30)

After archiving all spike files to `/var/lib/ai-chatbot/arabic-spike/` and removing temporary `/var/tmp/*-spike` and `/tmp/jais3_server.log`:
- Zero temporary spike processes (`Jais-3`, `faster-whisper`) running.
- Mixer defaults restored: `Speaker` `65%`, `Mic Capture` `30` (`86%`).
- All 9 systemd services active (`llama-server`, `ai-chatbot`, `shatrox-buttons`, `shatrox-display`, `shatrox-touch-monitor`, `shatrox-volume-monitor`, `shatrox-motor-control`, `shatrox-camera`, `shatrox-api`); `ollama` inactive.
- `verify-robot.sh`: **`PASS=23 WARN=0 FAIL=0`** (`Available RAM: 2209 MiB`, zero err-level journal entries since boot, `chatbot=wake_listening`, `camera_hub` JPEG valid, live `llama-server` SLA `text=0.49s`, `tool=5.70s`, `vision=6.72s`).
