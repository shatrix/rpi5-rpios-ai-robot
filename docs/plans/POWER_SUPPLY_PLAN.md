# Power Supply and Battery Telemetry Options (Decision Pending)

Status: **deep-verified against official schematics, live Pi 5 PMIC measurements, OpenSCAD chassis geometry, and EU pricing (2026-12-30); no hardware or runtime code changed yet**
Related docs: [Hardware Connections](../HARDWARE_CONNECTIONS.md), [Motion, Obstacle Avoidance, and World-Awareness Roadmap](MOTION_PERCEPTION_ROADMAP.md), [Voice Architecture](../VOICE_ARCHITECTURE.md)

## 1. Current Observed Setup & Schematic Proof

- Pi 5 is powered by a **20 W wall USB-C supply** on the desk (`EXT5V_V = 5.27-5.32 V`, `throttled = 0x0`; originally measured with `usb_max_current_enable = 0`, later updated to `usb_max_current_enable = 1` on 2026-12-31 for the 500 mA Poly Calisto 3200 speakerphone).
- For untethered floor use, an **Anker Nano power bank** (`37.5 x 80 x 25.5 mm` pocket) powers the Pi 5 and a separate **7.4 V battery pack** (`51 x 86 x 15 mm` pocket) powers the Waveshare Motor Driver HAT.
- Motors are **4x yellow 3-6 V TT DC gearmotors** (wired 2-parallel per `TB6612FNG` channel).

### Why motors still spin when the 7.4 V pack is disconnected (verified from `Motor_Driver_HAT_Schematic.pdf`)

On the official Waveshare Motor Driver HAT schematic:
- `VIN1` -> switch `S1` -> `VIN_USER` feeds **both** `TB6612FNG` (`VM1/VM2/VM3`) **and** `U1` (`MP1584` non-synchronous 5 V buck, `R2 = 210K / R4 = 40.2K` -> **`4.98 V`** output).
- `U1` pin 1 (`SW`) connects through inductor `AVcc.Ind1 (15 uH)` directly to the HAT `5V` net, which is hard-tied to **Raspberry Pi 40-pin GPIO Pins 2 and 4 (`5V`)** and to `U2` (`RT9193-33` 3.3 V LDO).
- **Important schematic fact:** Pi Pins 1 and 17 (`P_3V3`) are **unconnected** on the Motor HAT. Both `PCA9685` (`VDD`) and `TB6612FNG` (`VCC`/`STBY`) get their `3V3` logic rail **exclusively from `U2 (RT9193-33)`**, whose input is the HAT `5V` net.
- With no battery on `VIN_USER`, Pi's `5.29 V` rail back-feeds backward through `AVcc.Ind1` and `MP1584`'s high-side NMOS body diode (`SW` -> `VIN`) to put ~`4.4-4.5 V` on `VIN_USER`. That turns the TT motors slowly while pulling motor spikes straight through the Pi 5 USB-C / 5 V rail.

## 2. Measured Live Power Budget & Chassis Fit

### Live Pi 5 PMIC measurements (`vcgencmd pmic_read_adc`, 2026-12-30)

- **Pi 5 PMIC internal rails (idle `wake_listening`):** **`2.64 W`** (`VDD_CORE = 1.04 A`)
- **Pi 5 PMIC internal rails (`llama-server` generation):** **`5.08 W` avg / `6.96 W` peak** (`VDD_CORE = 5.54 A`)
- Adding PMIC loss + external peripherals (`3.5"` SPI display backlight ~0.7 W, IMX708 camera ~0.7 W active, Active Cooler ~0.5-1.0 W, upcoming USB conference speakerphone ~1.5-2.5 W peak audio):
  - **Robot idle / voice standby:** **`~4.5 - 5.5 W`**
  - **Active AI + camera + depth ONNX (no motors):** **`~8.5 - 11.0 W`**
- **4x yellow 3-6 V TT gearmotors:**
  - Rated `3-6 V` (`7.4 V` works with PWM but increases stall current and brush/gear wear): per motor ~`0.16-0.25 A` light load, `~1.2-1.5 A` stall at `6 V`, `~1.5-2.0 A` stall at `7.4 V`.
  - **Normal exploring (4 motors @ 50-60% PWM):** `~0.6 - 1.0 A` total (`~4.5 - 7.5 W`).
  - **Rug turn / hard accel:** `~1.5 - 2.2 A` (`~11 - 16 W`).
  - **All 4 wheels stalled (e.g., chair crossbar):** up to `4-6 A` (`~30-44 W` brief spike; `TB6612FNG` is rated `1.2 A` cont / `3.2 A` peak per channel, and Phase A3b visual stall escape backs out after 2.5 s).
- **Real total robot load:** **`~5 W` idle/chat**, **`~15 W` continuous autonomous exploring**, **`~25-35 W` normal peak**, **`~45 W` brief stall spike**.

### Physical fit check (`rpi5_robot_openscad/robot-body-mecha.scad`)

- Current dual rear slide-in pockets: **`37.5 x 80 x 25.5 mm`** (Anker power bank) + **`51 x 86 x 15 mm`** (7.4 V pack).
- **No 3S/4S multi-cell UPS board fits inside the existing dual pockets** without modifying the body shell.
- However, the torso interior cavity is **`~142 mm (W) x 145 mm (D) x 54 mm (H)`** (`torso_height = 60 mm`, `lid_thickness = 4 mm`). Reprinting the body without the old dual-pocket divider (`robot-body-v2.scad`) fits any candidate below (`60 x 93 x ~29 mm` UPS 3S, `56 x 88 x ~32 mm` UPS HAT E, or custom 3S 21700) with generous wiring room.

## 3. Single-Source Options Compared (Verified)

| Option | Battery / Topology | Pi 5 Power | Motor Power (6-7.5 V) | Percentage Telemetry | Charging UX | Real Runtime (Idle / Explore) | Approx. EU Cost | Verdict |
|---|---|---|---|---|---|---|---|---|
| **A. Waveshare UPS Module 3S + Hobbywing UBEC 5A** (best compact off-the-shelf) | 3S 18650 (`3500 mAh`, `38.9 Wh`, ~33 Wh usable) | `SY8286` **`5.21 V / 5 A`** USB-C (`usb_max_current_enable=1`, no PD handshake) | `P3 BAT` (9-12.6 V) -> inline 2.5-3 A fuse -> `Hobbywing UBEC 5A` (`6.0 V` or `7.4 V` selectable) -> HAT VIN | Onboard `INA219` fixed **`0x41`** across net battery path (`R2 = 0.1 ohm`); OCV LUT + coulomb counting in Python | Rear `DC5521` jack + included `12.6 V 2 A` CC/CV charger (~2.5-3 h off; pass-through slow charge while on) | **~5.5-6.5 h** idle / **~2.0-2.3 h** explore | **~EUR 60-65** (incl. 3 cells) | **Best ready-made single-pack option** if motor branch is fused at `2.5-3 A` and HAT 5 V is isolated |
| **B. Custom 3S 21700 + 15-20 A BMS + `YB-MPP01` + `Hobbywing UBEC 5A` + `INA226`** (best high-current / longest runtime) | 3S 21700 (`5000 mAh`, `55.5 Wh`, ~47 Wh usable) | `YB-MPP01` / `Pi5-5V5APD` -> **true `5 V / 5 A` USB-C PD handshake** (zero Pi warnings) | 3S BMS -> `Hobbywing UBEC 5A` (`6.0 V` or `7.4 V`) -> HAT VIN (no 2 A/3.2 A bottleneck) | External `INA226` (`0x44`, `0.01 ohm` shunt, zero `0x41` conflict) + OCV/coulomb counting (or `BQ34Z100-R2`) | Rear `DC5521` jack + `12.6 V 2-3 A` CC/CV charger (simultaneous charge/run with BMS power path) | **~8-9 h** idle / **~3.0-3.3 h** explore | **~EUR 80-95** (incl. 3 cells) | **Best engineering build** if you want zero `0.1 ohm` shunt bottleneck, true PD 5 V/5 A, and +43% runtime |
| **C. Custom 2S 21700 direct-drive** | 2S 21700 (`5000 mAh`, `37 Wh`, ~31 Wh usable) | Needs low-dropout 5 V/5 A buck (`Pololu D24V50F5`, works down to `6.0 V`; **do NOT use `YB-MPP01`** which drops to 3 A below `7.0 V`) | Direct 2S (`6.0-8.4 V`) -> HAT VIN (no motor buck) | External `INA226` (`0x44`) | `8.4 V 2 A` DC5521 charger | **~5-6 h** idle / **~1.9-2.1 h** explore | **~EUR 75-90** | Saves motor buck, but `Pololu D24V50F5` (~EUR 35-40) costs more than `YB-MPP01` + `Hobbywing UBEC` and loses PD handshake |
| **D. Waveshare UPS HAT (E) (`WS-27966`, EUR 39.90)** | **4S** 21700 (`72 Wh`), `IP2368` + smart fuel gauge (`0x2D`) | Pogo `5 V / 6 A` (no PD handshake on pogo) | **No fused raw 4S motor terminal** (only 5 V pogo, 5 V USB-A, and bidirectional USB-C shared with charging) | **Best built-in telemetry:** I2C `0x2D` gives true SoC %, remaining mAh/minutes, 4 individual cell voltages | **Best charging UX:** single **40 W USB-C PD 3.0** port | **~4-5 h** explore (if motors could tap 4S) | ~EUR 70-80 (excl. motor hack) | **Pi-only without hacking PCB** to tap internal 4S rails; do not run motors off 5 V pogo/USB-A |
| **E. Geekworm X1200 / X1202 / X1206** | **1S parallel** (`3.7 V` 1S2P / 1S4P boosted to `5.1 V`) | Pogo `5.1 V / 5-6 A` | **Not usable for 6-7.5 V motors** (pack is 3.7 V parallel only) | `MAX17040` `0x36` (voltage/%) | USB-C / DC barrel | Pi-only | ~EUR 45-70 | Ruled out as single robot source (1S pack only) |
| **F. USB-C PD power bank (`IP2368` / Anker Prime) + dual converters** | Sealed bank (e.g. 99.5 Wh) | Needs `Pi5-5V5APD`/`YB-MPP01` (Anker Prime USB-C is only `5 V / 3 A` on 5 V PDO) | Second PD trigger + buck | **No I2C battery % telemetry** | USB-C (cheap `IP2368` DIY modules glitch/reboot Pi on plug/unplug) | ~5-6 h | ~EUR 120-160 | Fails % telemetry goal (and cheap `IP2368` DIY boards lack glitch-free UPS switchover) |

## 4. Deep Schematic Audit of Candidate A (`Waveshare UPS Module 3S`, `Ups01.pdf`)

Verified directly from Waveshare's official `Ups01.pdf` schematic (300 DPI inspection):

1. **What is genuinely strong on `UPS Module 3S`:**
   - **Real 3S protection + balancing:** `S-8254AA` + quad `AO4407A` P-MOSFETs (`U1/U2/U5/U6`) with `R21 || R22 = 0.005 ohm` (~`20 A` BMS OCP), plus three real **`HY2213-BB3A`** cell-balancing ICs with `62 ohm` bleed resistors (`~68 mA` balancing per cell) and reverse-polarity warning LEDs.
   - **Strong 5 V Pi rail:** `SY8286` synchronous buck with `R24 = 76.8K 1% / R28 = 10K 1%` -> **`5.21 V` / `5 A`** output (good cable-drop headroom for Pi 5).
   - **True net battery current sensing:** `INA219` sits across `R2` directly between `EB+` and `BAT+` (`IN+` on `EB+`, `IN-` on `BAT+`), so it measures **net battery charge (`+I`) and discharge (`-I`)**, including both Pi and motor loads!
   - **Level-shifted I2C header:** Onboard `NDC7002N` level shifters with `J1` defaulted to `3.3 V`, plus `RT9193-33` LDO.
   - **EU price:** **EUR 22.90** in stock at BerryBase DE (plus ~EUR 18 for 3x Samsung 35E / Molicel M35A flat-top `< 67 mm` cells).

2. **Four critical schematic caveats NOT in earlier drafts (must be respected!):**
   - **Caveat 1 — `R2 = 0.1 ohm` (2512, 1 W) shunt bottleneck:** `R2` sits in series with the entire battery (`BAT+ <-> EB+`), feeding **both** `SY8286` (Pi 5) and `P3 OUTPUT` (motors).
     - `INA219` max shunt voltage is `320 mV`, so current readings **saturate at `3.20 A`**.
     - `R2` hits its `1.0 W` thermal rating at **`3.16 A`** (`P = I^2 * R`).
     - Under normal exploring (`~15 W` = `1.4-1.6 A` at `10.5-11.5 V`), `R2` dissipates only `0.25 W` (totally safe). Under a hard 4-wheel stall + LLM (`~45 W` = `4.5 A`), `R2` would see `2.0 W` and `P3` (JST XH2.54, Waveshare rated `2 A`, JST max `3 A`) would be overloaded.
     - **Mitigation:** Put an inline **`2.5 A` (or `3 A`) fuse** on `P3 -> UBEC`, and optionally set the UBEC to **`6.0 V`** (rated TT voltage, cuts stall current ~25%) or keep `7.4 V` with Phase A3b visual stall escape active.
   - **Caveat 2 — No onboard CC/CV charger IC:** `P1 INPUT` connects to `EB+` straight through a `16 V 3 A` PTC polyfuse (`R4`) and reverse-blocking P-MOSFET (`M1`). Charging current/voltage regulation lives **100% inside the external `12.6 V 2 A` charger brick**.
     - **Never plug a generic 12 V power supply** into the charge jack; use only a proper `12.6 V 2 A` CC/CV 3S lithium charger.
     - While the robot is **OFF**, all `2 A` charges 3500 mAh cells in ~`2.5-3 h`. While the robot is **ON** (`~10-15 W` load = `0.9-1.3 A`), remaining `0.7-1.1 A` trickle-charges smoothly with zero Pi reboot.
   - **Caveat 3 — `INA219` address is hardwired to `0x41`:** On `Ups01.pdf`, `A0 = 3V3` and `A1 = GND` with **no solder jumpers**. No conflict today (Motor HAT PCA9685 is `0x40`); set any future Arm PCA9685 to `0x42` (via its address pads).
   - **Caveat 4 — `INA219` is NOT a chemical fuel gauge:** Waveshare's linear `(V - 9.0) / 3.6` formula jumps wildly under motor load sag. Fix this cleanly in software (since `R2` gives both `V` and signed `I`): apply **IR-compensated OCV** (`V_ocv = V_bus + I_discharge * R_pack`) into a 3S piecewise Li-ion LUT + EMA smoothing + optional coulomb counting anchored at `12.6 V` full charge.

## 5. Exact Motor HAT 5 V Isolation Procedure (Verified from `Motor_Driver_HAT_Schematic.pdf`)

Do **NOT** leave the Motor HAT's `MP1584` (`4.98 V`) tied to Pi GPIO Pins 2 & 4 while powering the Pi from `UPS Module 3S` USB-C (`5.21 V`):
- When USB-C voltage droops under Pi peak load, `MP1584` wakes up and injects motor-rail noise into the Pi 5 V header.
- When `VIN_USER` droops during motor stall, Pi's `5.21 V` back-feeds into `VIN_USER` through `MP1584`'s body diode.
- When the Pi is shut down / USB-C unplugged with Motor HAT switch `S1` ON, `MP1584` powers the Pi back on via GPIO Pins 2 & 4.

Because `PCA9685` and `TB6612FNG` logic `3V3` come **only from `U2 (RT9193-33)` fed by the HAT's `5V` net** (Pi Pins 1/17 `P_3V3` are unconnected on the HAT), there are exactly two clean isolation methods:

1. **Method 1 — Best (1 SMD part removed, 100% reversible):**
   - Desolder inductor **`AVcc.Ind1` (`15 uH`)** on the Motor HAT (and optionally `R1 100K` so `MP1584` stays disabled).
   - Result: `MP1584` is completely severed from the `5V` net. Pi's clean `5 V` rail supplies `U2 (RT9193-33)` (~5 mA) so `PCA9685` (`0x40`) stays alive on I2C even when motor switch `S1` is OFF; `VIN_USER` powers **only** `TB6612FNG VM`; **zero back-feed AND zero dual-5V conflict**.
2. **Method 2 — Zero soldering:**
   - Isolate GPIO **Pins 2 and 4** between Pi and Motor HAT (remove/insulate Pins 2 & 4 on a stacking header).
   - Result: `MP1584` (`4.98 V`) powers only the HAT's own `RT9193-33` (`3V3`); Pi `5 V` is completely isolated.
   - Trade-off: whenever motor switch `S1` is OFF, `PCA9685` (`0x40`) loses logic power and `i2cdetect` / `motor_controller` cannot talk to it.

## 6. Corrected BOM & Direct EU Buy Links for Candidate A (~EUR 68 excl. shipping)

*(Replaces the earlier ~EUR 100-130 BOM that used the overpriced `Pololu D36V50F7` at EUR 59.85 / `D36V28F7` at EUR 44.21 in Germany. All links verified `200 OK` and `InStock` on 2026-12-30.)*

| Item | Qty | Verified Price | Direct DE/EU Buy Link | Notes |
|---|---:|---:|---|---|
| **Waveshare UPS Module 3S** (`WS-25603`) | 1 | **EUR 22.90** | [BerryBase DE](https://www.berrybase.de/waveshare-ups-module-3s-li-ion-3x18650-i2c-ueberwachung-usv-funktion-5v-5a) | `60 x 93 x 29 mm`. BerryBase kit already includes acrylic covers, screws, `XH2.54->USB-C` (20 cm), `XH2.54->Self-Lock Power Button` (15 cm), `XH2.54->DC5521` female cable (15 cm), and `XH2.54` double cable (15 cm). Does **not** list the wall charger in Lieferumfang. |
| **DC5521 Panel-Mount Female Jack** (`5.5x2.1 mm`) | 1 | **EUR 1.15** | [BerryBase DE](https://www.berrybase.de/dc-einbaubuchse-fuer-hohlstecker-5-5x2-1mm-loetanschluss) | Flush rear-panel charge port (`P1 INPUT`). Order in the same BerryBase cart. |
| **18650 Li-ion cells** (`3500 mAh`, flat-top, unprotected, `< 67 mm`, matched set) | 3 | **EUR 17.70** (3x 5.90) | [Samsung INR18650-35E (Akkuteile DE)](https://www.akkuteile.de/samsung-inr18650-35e-3-6v-3-7v-3500mah-pluspol-flach_100631) or [Molicel INR18650-M35A 10A (EUR 7.90 ea.)](https://www.akkuteile.de/molicel-inr18650-m35a-3500mah-10a-lithium-ionen-akku-3-6v-3-7v_100833) | `38.9 Wh` nominal (`~33 Wh` usable). Do **not** buy button-top or protected cells (`>= 68 mm` will not fit holder). |
| **12.6 V 2 A 3S Li-ion CC/CV Charger** (`DC5521`, EU plug) | 1 | **EUR 10.90** | [Fuyuang 12.6V 2A 3S Charger (Akkuteile DE)](https://www.akkuteile.de/en/fuyuang-10-8v-11-1v-12-6v-li-ion-charger-3s-dc-plug-5-5mm-2-1mm/a-400615) | Required because `UPS Module 3S` has no onboard CC/CV charger IC and BerryBase Lieferumfang omits the brick. Never use a generic 12 V PSU. Order with the cells at Akkuteile. |
| **Hobbywing UBEC 5A V2-Air** (`HW30607000`, 2S-8S -> `5.0 / 6.0 / 7.4 V`, `5 A` cont / `15 A` burst) | 1 | **EUR 12.89** | [MHM-Modellbau DE](https://www.mhm-modellbau.de/part-HW30607000.php) (alt: [Modellbau Berlinski](https://www.modellbau-berlinski.de/rc-elektronik-und-akkus/schalter-und-spannungsversorgung/bec-5a-v2-air-ubec-regler-fuer-2-8s), [Speedshop24](https://speedshop24.de/hobbywing-hw-30607000-bec-5a-v2-air-ubec-regler-fur-2-8s-en)) | `50 x 17 x 10 mm`, 21 g. Set jumper to `7.4 V` (matches current turn calibration) or `6.0 V` (gentler on 3-6 V TT motors and cuts stall current). |
| **Inline 5x20 mm Fuse Holder (`6.3 A`) + Slow-Blow (`traege`) Fuses (`2.5 A` & `3.15 A`)** | 1 + 2 | **~EUR 2.50** | [ESKA Inline Holder (Reichelt DE)](https://www.reichelt.de/de/de/shop/produkt/sicherungshalter_in-line_5x20_6_3x32mm-376905), [ESKA 2.5 A T](https://www.reichelt.de/de/de/shop/produkt/feinsicherung_5x20mm_traege_t_2_5a-278669), [Littelfuse 3.15 A T](https://www.reichelt.de/de/de/shop/produkt/feinsicherung_5x20mm_traege_3_15_a-241981) | Mandatory on `P3 BAT -> UBEC` input to protect `XH2.54` and `R2 (0.1 ohm, 1 W)`. Start with `2.5 A` slow-blow; step up to `3.15 A` only if rug turns trip `2.5 A`. |
| **3x female-female DuPont wires + 18 AWG wire + heat-shrink** | 1 set | on hand | Already on workbench | `EXT_SDA`, `EXT_SCL`, `GND` from UPS 4x2 header (`J1 = 3V3`) to Pi/HAT I2C1 (do **not** connect UPS `5V`/`3V3` header pins). |

### Mechanical Torso Layout (Candidate A, `robot-body-v2`)

Exact-scale 3-view layout derived from `robot-body-mecha.scad` (`150 x 151 mm` base -> `190 x 155 mm` top rim, `60 mm` torso height, `~142 x 143 x 54 mm` inner cavity):

![Candidate A Mechanical Torso Layout](images/power-option-a-layout.png)

- **Single-bay floor:** Removes the old Anker (`37.5 x 80 x 25.5 mm`) and `7.4 V` (`51 x 86 x 15 mm`) rear pockets. `Waveshare UPS Module 3S` (`93 x 60 x 29 mm`) bolts onto `4x M3` standoffs (3 mm tall) with **`+22 mm` overhead cable headroom** under the torso lid.
- **Left bay:** `Hobbywing UBEC 5A V2-Air` (`50 x 17 x 10 mm`) sits flat beside the UPS with the inline `5x20 mm` fuse holder directly between `P3` and the UBEC input.
- **Rear panel:** Flush `DC5521` charge jack (`Dia 8 mm`, left), kit self-lock power button (`Dia 12 mm`, right), optional `2.5 mm` `BOOT` pinhole (center), and upper rear convection vents.
- **Neck pass-through (`100 x 20 mm`):** Only 3 harnesses rise into Head V2 (`P2` USB-C `5.21 V / 5 A`, `UBEC` `6.0/7.4 V` 18 AWG, and 3-wire `I2C`).

### Electrical Wiring & Motor HAT Isolation (Candidate A)

![Candidate A Wiring and Motor HAT Isolation](images/power-option-a-wiring.png)

```text
3x 18650 (9.0-12.6 V, matched flat-top < 67 mm)
        |
   Waveshare UPS Module 3S (60 x 93 mm, I2C INA219 @ 0x41)
        |
        +-- P2 5V/5A (5.21 V SY8286 via XH2.54-to-USB-C) ----> Pi 5 USB-C port
        |                                                       (config.txt: usb_max_current_enable=1)
        +-- P3 BAT (9-12.6 V XH2.54) -> [2.5-3.15 A Fuse] -> Hobbywing UBEC 5A (6.0 or 7.4 V) -> Motor HAT VIN+/VIN-
        |                                                       (Motor HAT AVcc.Ind1 15uH removed -> zero 5V conflict)
        +-- 4x2 Header: EXT_SDA / EXT_SCL / GND (J1=3V3) ----> Pi GPIO2 / GPIO3 / GND (shared I2C1 bus)
        |
        +-- P1 INPUT (XH2.54 -> DC5521 rear panel jack)  <---- 12.6 V 2 A CC/CV 3S Li-ion charger
        +-- P4 SWITCH (XH2.54 -> rear self-lock power button)
```

### Step-by-Step Assembly & Bench Test Order (Candidate A)

1. **Modify Motor HAT (`AVcc.Ind1` removed):** Desolder inductor `AVcc.Ind1` (marked `150`, `15 uH`) + optionally `R1 (100K)`. Verify with a multimeter: `U1 MP1584` pin 1 to Pi Pin 2 (`5V`) is **open**, and Pi Pin 2 to `U2 RT9193-33` input is **shorted**.
2. **Build motor branch:** Cut one end of the spare `XH2.54` cable -> wire **positive (+)** through the inline **`2.5 A` slow-blow (`traege`) fuse** -> `Hobbywing UBEC 5A` input (`+`/`-`). Set UBEC output jumper to **`7.4 V`** (matches current turn calibration) or **`6.0 V`** (gentler on 3-6 V TT motors and cuts stall current ~25%).
3. **Bench-check UPS before connecting Pi:**
   - Confirm UPS jumper **`J1 = 3.3 V`** (default).
   - Insert 3 matched flat-top unprotected 18650 cells (`< 67 mm`); verify reverse-polarity LEDs stay **OFF**.
   - Press `BOOT` once (or briefly plug the `12.6 V 2 A` charger) to wake the `S-8254AA` protection MOSFETs.
   - Verify with a multimeter: `P2` USB-C = **`~5.21 V`**, UBEC output = **`6.0 V` or `7.4 V`**.
4. **Wire I2C (3 wires only):** Connect **`EXT_SDA`**, **`EXT_SCL`**, and **`GND`** from UPS 4x2 header to Pi GPIO2 / GPIO3 / GND (via Motor HAT 5-pin I2C header). Leave UPS `5V` and `3V3` header pins **disconnected**.
5. **Connect power & configure Pi 5:** Plug `P2` USB-C into Pi 5, wire UBEC output to Motor HAT `VIN+`/`VIN-`, add `usb_max_current_enable=1` to `/boot/firmware/config.txt`, and reboot.
6. **Verify (wheels lifted):**
   - `i2cdetect -y 1` shows both **`0x40`** (Motor HAT) and **`0x41`** (UPS `INA219`).
   - `vcgencmd get_throttled` stays `0x0` under `llama-server` load.
   - Plugging/unplugging the `12.6 V 2 A` charger causes zero Pi reboot and flips `INA219` current between positive (charging) and negative (discharging).
   - With USB-C unplugged and UBEC powered, toggling Motor HAT `S1` does **not** power on the Pi 5.

## 7. Future Software Integration Path (Not Implemented Yet)

- Add a lightweight `power_monitor.py` polling `INA219` (`0x41`) or `INA226` (`0x44`) at 1 Hz:
  - Computes **IR-compensated OCV + 3S Li-ion piecewise LUT** + EMA smoothing + charge/discharge state (`charging` when `I > +50 mA`) + optional coulomb counting anchored at full charge.
  - Writes atomic `/run/ai-robot/power.json` (`{version, voltage_v, current_a, power_w, percent, charging, low_battery, ts}`).
  - Feeds QML top-bar battery badge, Pulse `vitals` ("what is your battery level?"), and Android `/live` telemetry.
  - Triggers graceful spoken low-battery warning (~15% / `9.9 V` OCV) and safe `POWER_PREP` + `shutdown -h now` (~5% / `9.5 V` OCV) well before the BMS cuts off at `~9.0 V`.

## 8. Decision & Pre-Purchase Checklist

- [ ] **Pick Candidate A vs Option B:**
  - **Choose Candidate A (`UPS Module 3S` + `Hobbywing UBEC 5A`, ~EUR 60-65)** for fastest plug-and-play single-pack build (~2-2.3 h exploring, ~6 h idle, 1 board handles balancing/protection/5V-5A/INA219).
  - **Choose Option B (Custom 3S 21700 + 15 A BMS + `YB-MPP01` + `Hobbywing UBEC 5A` + `INA226`, ~EUR 80-95)** if you want **true 5 V/5 A USB-C PD negotiation**, **3+ h exploring (~8-9 h idle)**, zero `0.1 ohm` 3.2 A shunt cap, and zero `0x41` conflict.
- [ ] Measure actual 4-motor running & stall current on the floor at `6.0 V` and `7.4 V` with a multimeter before finalizing fuse size (`2.5 A` vs `3 A`) and UBEC voltage jumper (`6.0 V` vs `7.4 V`).
- [ ] Decide on Motor HAT isolation: **Method 1** (desolder `AVcc.Ind1` 15 uH + `R1` — recommended) vs **Method 2** (isolate Pins 2 & 4 on stacking header).
- [ ] Reprint `robot-body-v2.scad` (removing the old dual-pocket divider) with mounting bosses for the chosen UPS/pack + rear `DC5521` charge jack + master switch.
- [ ] Bench-test UBEC output (`6.0 V` or `7.4 V`), cell polarity LEDs, `BOOT` wake, `i2cdetect -y 1` (`0x40` + `0x41`/`0x44`), `usb_max_current_enable=1`, charger plug/unplug seamless switchover, and zero Pi power-on when `S1` is toggled with USB-C unplugged.

## 9. Primary Sources Verified

- Waveshare Motor Driver HAT schematic (`Motor_Driver_HAT_Schematic.pdf`, verified at 300 DPI): [schematic](https://files.waveshare.com/upload/a/ab/Motor_Driver_HAT_Schematic.pdf)
- Waveshare UPS Module 3S schematic (`Ups01.pdf`, verified at 300 DPI) & EU retail: [schematic](https://files.waveshare.com/wiki/UPS%20Module%203S/Ups01.pdf), [wiki](https://www.waveshare.com/wiki/UPS_Module_3S)
- Waveshare UPS HAT (E) (`WS-27966`, 4S 21700, `IP2368`, I2C `0x2D` registers): [wiki](https://www.waveshare.com/wiki/UPS_HAT_(E)), [register manual](https://docs.waveshare.com/UPS-HAT-E-Tutorials-Register)
- Geekworm X1200 / X1202 / X1206 (1S parallel confirmation): [X1200](https://wiki.geekworm.com/X1200), [X1206](https://wiki.geekworm.com/X1206/en)
- Yahboom `YB-MPP01` / Geekworm `Pi5-5V5APD` (7-24 V required for 5 V/5 A PD; drops to 3 A at 6 V): [YB-MPP01](https://wiki.geekworm.com/YB-MPP01), [Pi5-5V5APD](https://wiki.geekworm.com/Pi5-5V5APD)
- Raspberry Pi 5 USB PD white paper: [RP-009856-WP-1](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-009856-WP-1-USB%20Power%20delivery%20on%20Raspberry%20Pi%205.pdf)
- Pololu EU pricing (`D36V28F7`, `D36V50F7`, `D24V50F5`) & Hobbywing UBEC 5A V2-Air: [Pololu D36V28F7](https://www.pololu.com/product/3784), [Pololu D36V50F7](https://www.pololu.com/product/4093), [Pololu D24V50F5](https://www.pololu.com/product/2851)
