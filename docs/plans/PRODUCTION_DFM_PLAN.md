# Production Engineering & Mass-Manufacturing Study (DFM / NPI)

Status: **design study and pre-RFQ planning baseline (2026-12-30); no hardware or firmware changes implemented**
Related docs: [Bill of Materials (BOM)](../BOM.md), [Hardware Connections](../HARDWARE_CONNECTIONS.md), [Power Supply Plan](POWER_SUPPLY_PLAN.md), [Motion, Obstacle Avoidance, and World-Awareness Roadmap](MOTION_PERCEPTION_ROADMAP.md), [Documentation Index](../README.md)

Engineering analysis of how to achieve equal or better runtime capability than the current Shatrox RPi 5 prototype (local multimodal LLM/VLM, ~12 Hz object tracking, ~10 Hz visual depth clearance, always-on voice/barge-in, face display, autonomous floor navigation, and companion app) using production-grade, reproducible, volume-priced components.

> [!IMPORTANT]
> **Evidence disclosure:** Unless explicitly marked as an official published MSRP or distributor catalog tier, all BOM, PCBA, molding, assembly, and NRE figures below are **pre-RFQ planning estimates**, not binding factory quotes. Do not freeze tooling or BOM commitments without formal EMS/distributor RFQs and an EVT hardware benchmark.

---

## 1. Executive Summary: Prototype vs. Production Tracks

| Metric | Current Prototype (Mid-2025 DE) | Current Prototype (Dec 2026 DE) | Pilot Baseline: `CM5` 2WD (`1,000` u, Pre-RFQ) | Cost-Down Target: `RK3576` 2WD (`1,000` u, EVT-Gated) | Mass Target: `RK3576` 2WD (`10,000` u, EVT-Gated) |
|---|---:|---:|---:|---:|---:|
| **Lean Ex-Works Direct COGS** | ~EUR 348 | ~EUR 454 | **EUR 275 - 330** | **EUR 195 - 262** | **EUR 130 - 160** |
| **Safer Landed COGS (incl. freight/duty/RMA)** | ~EUR 348 | ~EUR 454 | **EUR 320 - 400** | **EUR 240 - 320** | **EUR 155 - 195** |
| **Realistic Upfront NRE** | EUR 0 | EUR 0 | **EUR 150k - 250k+** | **EUR 175k - 275k+** *(incl. BSP/model port)* | **EUR 200k - 320k+** *(steel multi-cavity molds)* |
| **Amortized NRE / Unit** | EUR 0 | EUR 0 | EUR 150 - 250 | EUR 175 - 275 | EUR 20 - 32 |
| **AI Compute** | CPU only | CPU only | CPU only (zero SW rewrite; CM5 to **Jan 2036**) | **6 TOPS NPU** *(unproven until EVT bench)* | **6 TOPS NPU** |
| **Safety & Stall Cutoff** | Linux Python + 2.5 s visual MAD | Same | **`STM32G431` + HW E-stop (`<20 ms`) + `TPS3850` (`>=63 ms`) + `<50 ms` `IPROPI` stall** | Same | Same |
| **Audio / Barge-In** | Single USB mic (no AEC) | Same | **`XMOS XVF3800` + 4x PDM mics + sealed speaker** | Same | Same |
| **Drivetrain** | 4x plastic TT + Mecanum | Same | **2x metal-gear Hall-encoded + caster** *(4WD optional SKU)* | Same | Same |
| **Power & Battery** | 2 separate packs | Same | **USB-C PD / dock (`TPS25751`+`BQ25798`+`MAX17261`) + user-removable `UN38.3` pack** | Same | Same |

---

## 2. Production System Architecture (Deterministic vs. Probabilistic Split)

Linux and AI models never own hard motor cutouts or real-time wheel commutation. A dedicated safety/motion MCU (`STM32G431`) and external windowed watchdog (`TI TPS3850`) enforce deterministic fail-safe motor shutdown independently of Linux, Python, or NPU freezes.

```mermaid
flowchart TD
    subgraph Power["Power & BMS Island (On Main 6L Carrier)"]
        USBC["USB-C PD / Rear Pogo Dock"] --> PD["TI TPS25751 PD Controller"]
        PD --> CHG["TI BQ25798 1-4S 5A Buck-Boost Charger"]
        BAT["User-Removable UN38.3 2S2P Pack (37-50 Wh + NTC)"] <--> CHG
        BAT --> FG["ADI MAX17261 Fuel Gauge (I2C)"]
        CHG --> RAILS["Sync Bucks: 5V SoM + 3.3V Logic + VBAT Motors"]
    end

    subgraph Safety["Real-Time Motion & Fail-Safe Island"]
        MCU["STM32G431 Safety/Motion MCU (Cortex-M4F, FPU, FDCAN)"]
        WDT["TI TPS3850 Windowed Watchdog (tWDU >= 62.74 ms)"]
        ESTOP["Direct Hardware E-Stop Cutout (< 20 ms)"]
        DRV["2x TI DRV8874 H-Bridges (IPROPI Current Sense, 6A Peak)"]
        MOT["2x Metal-Gear Encoded Motors (Hall Quad) + Caster"]
        TOF["2x ST VL53L8CX 8x8 ToF + Validated ToF Cliff"]
        IMU["ST ISM330DHCX (10-yr) or TDK ICM-42688-P IMU"]

        MCU <-->|"Combined Heartbeat"| WDT
        WDT -->|"Hardware /WDO -> nSLEEP"| DRV
        ESTOP -->|"Hardware Cutout -> nSLEEP"| DRV
        MCU -->|"PWM + Dir"| DRV
        DRV -->|"IPROPI Stall ADC (< 50 ms)"| MCU
        DRV --> MOT
        MOT -->|"Quad Encoders"| MCU
        TOF -->|"SPI / I2C"| MCU
        IMU --> MCU
    end

    subgraph Compute["AI & HMI Domain (Production SoM + Head PCB)"]
        SOM["Pilot: RPi CM5 (4/8GB, 32GB eMMC, Wi-Fi) / Cost-Down: RK3576 (EVT-gated)"]
        DSI["3.5-in MIPI-DSI IPS Capacitive Display (60 fps)"]
        CSI["MIPI-CSI-2 Camera (Validated w/ Target ISP)"]
        AFE["XMOS XVF3800 DSP (HW AEC + 360-deg DoA)"]
        MICS["4x Digital PDM MEMS Mics (SPH0641LU4H-1)"]
        AMP["I2S Class-D Amp (MAX98357A / TAS5805M) + Sealed Speaker"]

        SOM -->|"MIPI-DSI + I2C Touch"| DSI
        CSI -->|"MIPI-CSI-2"| SOM
        MICS -->|"PDM"| AFE
        AFE <-->|"I2S / USB + Ref Loopback"| SOM
        SOM -->|"I2S Audio"| AMP
        AMP -.->|"Echo Ref"| AFE
    end

    SOM <-->|"UART COBS+CRC16 or FDCAN (Twist / Odom / Status)"| MCU
    FG --> MCU
    RAILS --> SOM
    RAILS --> MCU
    RAILS --> DRV
```

---

## 3. Subsystem-by-Subsystem Redesign (Verified Datasheet Decisions)

### 3.1 Compute & Storage: `CM5` Baseline vs. EVT-Gated `RK3576` Cost-Down
- **Why `Pi 5 + 512 GB NVMe` does not scale:** Retail Pi 5 + NVMe suffered a +EUR 109 combined memory/NAND price hike in 2026, `512 GB` is 40x oversized (Shatrox OS + models fit in `< 12 GB`), and PCIe FFC + loose boards fail vibration/drop testing. Onboard **32-64 GB eMMC** on a SoM fixes cost, reliability, and A/B OTA.
- **Official Dec 2026 `Raspberry Pi CM5` pricing:**
  - `2 GB Lite` (no wireless): `$67.50` (~EUR 62) — insufficient RAM for local LLM + vision.
  - **`4 GB / 32 GB eMMC / Wireless`: `$140` (~EUR 129)** (`$135` without wireless).
  - **`8 GB / 32 GB eMMC / Wireless`: `$205` (~EUR 189)** (`$200` without wireless).
  - Production guaranteed through **January 2036**; preserves `picamera2`, `llama.cpp`, ONNX Runtime, VOSK/Piper, and QML application code. A new carrier/display/camera still requires BSP/device-tree and display/camera integration work, but not an AI-stack port.
- **Why `RK3576` is an EVT-gated cost-down candidate (10k+), not an automatic 1k swap:**
  - Public SoM references sit around `$56.90` at 1k (Alibaba Geniatech SOM-3576) to `~$70` sample (Radxa CM4 4/32); sub-EUR 50 requires an aggressive Shenzhen RFQ and still leaves vendor lifecycle/BSP commitment unverified.
  - Saving EUR 60-85/unit at 1k can be consumed by porting and revalidation NRE (`RKLLM` support for `Qwen3.5-0.8B` VLM + `mmproj`, `RKNN` conversion of `Depth Anything V2` + `YOLO11n`, replacing `picamera2` with V4L2/Rockchip ISP tuning, and proving 4 GB shared LPDDR concurrency).
  - **Rule:** Stay on **SoM + 6-layer Carrier PCB** from 50 to ~15,000+ units (chip-down only amortizes above ~20k-25k units). Keep **CM5** for pilot/bridge, and gate `RK3576` (or `AX630C` at ultra-budget 10k+) on a measured full-stack EVT benchmark.

### 3.2 Real-Time Safety MCU, Watchdog & Motor Drivers
- **Safety/Motion MCU (`STM32G431` / `STM32G474`, ~EUR 2-3 @ 1k):** Cortex-M4F with FPU, hardware FDCAN + USART, and fast 12-bit ADCs for motor current sensing (replaces `STM32G070`, which lacks FDCAN and FPU and has only 36 KB RAM).
- **Windowed Watchdog (`TI TPS3850`, verified datasheet Table 8-4):** Minimum recommended capacitor (`100 pF`) yields typical upper window timeout **`tWDU = 62.74 ms`** (`tWDU = 77.4 * C_CWD + 0.055`), not `< 20 ms`. Keep the two fault paths distinct:
  - **Direct hardware E-stop / tilt / cliff interlock:** `< 20 ms` hardware cutout pulling `DRV8874 nSLEEP` low.
  - **Windowed watchdog (`TPS3850`):** `>= 63 ms` fault trip via a combined STM32+SoM heartbeat (or dual supervisors).
  - *Safety qualification note:* `DRV8874 nSLEEP` shutdown is a strong fail-safe cutout, not a certified SIL/PL functional safety chain; any PL/SIL claim requires a formal risk assessment and likely dual-channel hardware cutoff.
- **Motor Drivers (`2x TI DRV8874`, EUR 1.90 ea. DigiKey EU @ 1k-3k tier):** Integrated `IPROPI` proportional current sense wired to `STM32G431` ADC detects jammed wheels or chair-crossbar stalls electrically in **`< 50 ms`** (vs 2.5 s visual MAD), with 6 A peak, OCP, UVLO, and thermal shutdown.

### 3.3 Drivetrain: 2WD Metal-Gear Encoded Differential + Caster (Default SKU)
- Replace 4x unencoded plastic TT motors + plastic Mecanum rollers (high backlash, short gearbox life, ~35-45% roller drag, rug slip, zero holonomic benefit when wired parallel) with **2x qualified metal-gear DC motors with Hall quadrature encoders** (`JGA25-370` class with verified winding voltage, gear ratio, encoder CPR, and life-test qualification) + **2x TPE tires** + **1x rear ball/omni caster**.
- Offer a 4WD/Mecanum SKU only if true holonomic strafing becomes a product requirement.

### 3.4 Sensing: `VL53L8CX` + Industrial IMU + Validated Cliff Detection
- **Use `ST VL53L8CX` (not `VL53L5CX`):** `VL53L5CX` launched July 2021 (7-year ST longevity ends ~July 2028, too short for a 2027+ product) and caps 8x8 mode at 15 Hz. **`VL53L8CX`** adds silicon meta-optics (`285 cm` vs `170 cm` ambient daylight range), SPI + I2C, `1.6 mW` autonomous mode, and newer lifecycle.
- **Cliff sensing:** Avoid raw EUR 0.30 IR reflectance sensors (fooled by dark matte rugs and glossy tile); use small downward ToF sensors (e.g. `VL53L4CD`) or bench-characterized optical cliff modules.
- **IMU:** Prefer **`ST ISM330DHCX`** (~EUR 5-6 @ 1k, documented 10-year industrial longevity, `-40..+105 C`) when lifecycle matters, or `TDK ICM-42688-P` (~EUR 3.00 DigiKey @ 1k) for cost-sensitive consumer runs.

### 3.5 Far-Field Audio Front-End
- **`XMOS XVF3800`** + **`4x` true PDM digital MEMS microphones** — use an active PDM part such as **`Syntiant/Knowles SPH0641LU4H-1`** (not `ICS-43434` / `SPH0645`, which are I2S; note `TDK ICS-41350` is EOL and must not be designed in). Qualify a second-source PDM microphone during EVT.
- Mount mics in silicone acoustic boots decoupled from motor/chassis vibration, paired with an I2S Class-D amp (`MAX98357A` / `TAS5805M`) + 40 mm speaker in a sealed molded acoustic chamber, with I2S echo-reference loopback into `XVF3800` for hardware AEC and 360-deg DoA beamforming.

### 3.6 Display, Camera & Enclosure
- **Display:** `3.5"` MIPI-DSI IPS panel + capacitive touch behind a flush cover lens (60 fps QML, frees 11 GPIO pins, removes ADS7846 GPIO-4 touch conflict).
- **Camera:** Retain Pi-supported CSI sensors (`IMX708` class) on the CM5 track so `picamera2`/libcamera ISP tuning carries over directly; validate any alternative bare FPC sensor (`IMX219`/`IMX415`/`GC4653`) against low-light VLM/depth parity before switching.
- **Enclosure by volume:** HP MJF PA12 Nylon for 50-300 unit pilot (zero mold NRE, >100 C heat resistance vs FDM PLA); 4-piece Al 7075 bridge molds for 1k units; P20 hardened steel 2-cavity molds for 10k+ units.

### 3.7 Power, Charging & EU Battery Regulation (Feb 2027)
- **On-carrier USB-C PD + Dock:** `TI TPS25751` PD controller + `TI BQ25798` 1-4S 5 A NVDC buck-boost charger + `ADI MAX17261` ModelGauge m5 fuel gauge.
- **Pack sizing & runtime:** `2S2P` (`7.4 V` nom) drives `6-7.4 V` motors directly via `DRV8874` with no dedicated motor UBEC. At ~15 W active explore load, a `37 Wh` nominal pack (~30-31 Wh usable) yields **~2.0 hours** active exploring (move to `2S2P` `21700` ~`50-70 Wh` if 3-4 h continuous explore is required).
- **EU Battery Regulation (`(EU) 2023/1542`, Article 11, effective 18 Feb 2027):** Portable batteries in EU products must be **end-user removable and replaceable with standard tools** (no permanent glue/soldered leads, no software parts-pairing locks; spare packs supplied for 5 years). Use a screwed battery hatch with a keyed connectorized `UN38.3` / `IEC 62133` pack.

---

## 4. Pre-RFQ Planning Cost Model (`1,000` Units)

| Cost Bucket | `CM5` Pilot Baseline (`1k`, EUR) | `RK3576` EVT-Gated (`1k`, EUR) | Evidence Status |
|---|---:|---:|---|
| **Compute SoM** (`CM5 4/32/Wi-Fi` vs `RK3576 4/32/Wi-Fi`) | **129.00** (`$140` official brief) | **52.00 - 65.00** | CM5 official; RK3576 pre-RFQ |
| **6L Carrier + 2L Head PCBA** (fab + SMT + passives) | 18.00 - 24.00 | 18.00 - 24.00 | Planning estimate |
| **Safety MCU + WDT + Drivers** (`STM32G431` + `TPS3850` + `2x DRV8874`) | 7.50 - 9.00 | 7.50 - 9.00 | Catalog 1k (`DRV8874` EUR 1.90 ea.) |
| **2WD Encoded Drivetrain** (`2x` qualified gearmotors + hubs + tires + caster + mounts) | 12.00 - 16.00 | 12.00 - 16.00 | Pre-RFQ estimate |
| **Sensing** (`2x VL53L8CX` + `ISM330DHCX` + ToF cliff) | 16.00 - 21.00 | 16.00 - 21.00 | Catalog/distributor 1k estimate |
| **Audio AFE + Chamber** (`XVF3800` + `4x` PDM mics + amp + 40 mm speaker + boots) | 16.00 - 22.00 | 16.00 - 22.00 | Pre-RFQ estimate (tight) |
| **Display + Camera** (MIPI-DSI IPS+CTP + cover lens + CSI camera) | 18.00 - 26.00 | 15.00 - 22.00 | Pre-RFQ |
| **Power & Removable Battery** (`TPS25751`+`BQ25798`+`MAX17261` + `UN38.3` 2S2P pack + hatch) | 22.00 - 30.00 | 22.00 - 30.00 | IC catalog + pack pre-RFQ |
| **Molded ABS/PC Housing + Thermal + Fasteners/Harness** | 15.00 - 21.00 | 15.00 - 21.00 | Piece price (excl. mold NRE) |
| **Assembly, EOL Test, Packaging, Freight/Duty, Yield & RMA Reserve** | 22.00 - 32.00 | 22.00 - 32.00 | Lean planning estimate |
| **EST. DIRECT UNIT COGS (`1,000` units, lean ex-works target)** | **EUR 275 - 330** | **EUR 195 - 262** | Pre-RFQ target floor |
| **SAFER LANDED COGS (`1,000` units, incl. freight/duty/RMA reserve)** | **EUR 320 - 400** | **EUR 240 - 320** | Safer pre-RFQ planning band |

*(Variant deltas: `CM5 8 GB / 32 GB / Wi-Fi` adds `+EUR 60` (`$205` / ~EUR 189); `4WD` adds `+EUR 25-40`; building a 4WD CM5 SKU with Western-distributed off-the-shelf audio/power modules lands closer to `EUR 400 - 650` direct COGS at 1k.)*

### Realistic Pre-Quote NRE Budget (`EUR 150k - 250k+`)
- **EE + 6L/2L PCB + Mechanical + Acoustic/Thermal DFM (2-3 spins):** EUR 45,000 - 75,000
- **Enclosure Tooling:** EUR 22,000 - 35,000 (Al bridge molds @ 1k) / EUR 55,000 - 80,000 (P20 steel 2-cavity @ 10k)
- **Compliance & Lab Testing (full host EMC + CE-RED + EN 18031/CRA readiness + EN 62368-1 + UN 38.3 / IEC 62133 + 10-20 destructive pack samples):** EUR 35,000 - 60,000
- **Firmware, Yocto A/B OTA, Security Provisioning & Acoustic/ISP Tuning:** EUR 30,000 - 60,000 *(higher end if porting to `RK3576`)*
- **Factory EOL / ICT / Acoustic / Motion Test Fixtures (`ST-01`..`ST-06`):** EUR 15,000 - 25,000

---

## 5. Mandatory Pre-Freeze Gates (Before Tooling or BOM Lock)

1. **`RK3576` full-stack EVT benchmark:** Measure `Qwen3.5-0.8B` VLM + `mmproj` (`RKLLM`), `Depth Anything V2` (`RKNN`), `YOLO11n`, VOSK/Piper, V4L2/Rockchip ISP tuning, 4 GB concurrent memory pressure, and thermals; do not treat `6 TOPS` as equivalent until measured.
2. **Formal SoM RFQ:** Lock exact vendor/MPN, industrial temp grade, Wi-Fi/BT certification, BSP maintenance, and lifecycle commitment.
3. **Audio RFQ & acoustics:** Confirm active `SPH0641LU4H-1` PDM stock and second-source availability, `XVF3800` 1k price/firmware licensing, and acoustic chamber/porting NRE.
4. **Drivetrain qualification:** Lock exact `JGA25-370` winding voltage, gear ratio, encoder CPR, mounting bracket tolerances, and life-test data.
5. **Battery pack RFQ:** Verify pack quote includes certified cells, BMS/NTC, welding, `UN38.3`/`IEC 62133` qualification, and EU Art. 11 removable-hatch retention.
6. **ToF lifecycle & cliff validation:** Confirm ST's current `VL53L8CX` longevity commitment and bench-validate downward cliff-ToF behavior on dark rugs and glossy tile.
7. **Landed overhead validation:** Replace the lean overhead estimate with real EMS, freight forwarder, customs duty, yield, and RMA reserve quotes.

---

## 6. Software, EU Compliance Timelines & 6-Station Factory EOL

1. **OS & Atomic OTA:** Yocto/Buildroot immutable A/B read-only SquashFS/EROFS + RAUC/Mender atomic OTA + SHA-256 pinned model manifests + `tmpfs` hot logs.
2. **EU Compliance Timelines:**
   - **RED Delegated Act cybersecurity (`EN 18031`, with restrictions):** in force since **August 2025**.
   - **EU Cyber Resilience Act (CRA):** vulnerability/incident reporting active since **September 2026**; main conformity obligations apply **December 2027**.
   - **EU Battery Regulation (`(EU) 2023/1542` Art. 11):** user-removable/replaceable portable batteries mandatory from **18 February 2027**.
   - **Host EMC:** Pre-certified SoM radio reduces radio spectrum scope, but **full host radiated/conducted EMC testing of the integrated robot (motors, bucks, display, enclosure) is still mandatory**.
3. **6-Station Factory EOL & Provisioning (`ST-01` .. `ST-06`):**
   - `ST-01` SMT SPI + 3D AOI + X-ray on QFN/LGA (`XVF3800`, `BQ25798`, `ISM330DHCX`, `DRV8874`).
   - `ST-02` Unpowered pogo-pin ICT rail short check.
   - `ST-03` Current-limited bring-up + signed A/B OS/model SHA-256 flash + `STM32G431` flash.
   - `ST-04` Automated functional jig (wheel encoder + `IPROPI` current draw, IMU 1g, `VL53L8CX` target distance, camera checkerboard, 4-mic acoustic/AEC sweep, direct E-stop `<20 ms` + `TPS3850` watchdog cutout).
   - `ST-05` Unique per-unit TLS key/cert provisioning, secure boot/OTP lock, debug port disable.
   - `ST-06` DataMatrix serial label (for Android onboarding) + archived test log & SPDX/CycloneDX SBOM.
