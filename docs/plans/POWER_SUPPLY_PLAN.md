# Power Supply and Battery Telemetry Options (Decision Pending)

Status: **research and wiring plan captured for later decision (2026-12-29); no hardware or runtime code changed yet**
Related docs: [Hardware Connections](../HARDWARE_CONNECTIONS.md), [Motion, Obstacle Avoidance, and World-Awareness Roadmap](MOTION_PERCEPTION_ROADMAP.md), [Voice Architecture](../VOICE_ARCHITECTURE.md)

## 1. Current Observed Setup

- Pi 5 is powered by a **20 W wall USB-C supply** into the Pi 5 USB-C port.
- The original **7.4 V motor battery pack is disconnected** from the Waveshare Motor Driver HAT.
- All functions (Pi, LLM inference, camera/image processing) work, and the motors also still turn under wall power alone.
- For untethered use, an **Anker Nano power bank** currently powers only the Pi 5, while a separate 7.2-7.4 V pack (7.2 V NiMH or 2S LiPo per `HARDWARE_CONNECTIONS.md`) powered the Motor HAT separately because the power bank was not enough.

### Why motors still work with the 7.4 V pack disconnected

The Waveshare Motor Driver HAT schematic has `VIN_USER` feeding the onboard MP1584 buck regulator, whose 5 V output connects to the Pi 5 V header rail. With the Pi powered from USB-C and no battery on `VIN_USER`, the Pi's 5 V rail can back-feed through the HAT's regulator path and put roughly 4.5 V on `VIN_USER`. The TB6612FNG can operate down to ~2.5-4.5 V (with lower current capability below 4.5 V), so the motors turn, but this is **not** the intended motor supply path:

- Motor current is drawn through the Pi's 5 V rail and USB-C path.
- Motor voltage/torque is lower than with the original 7.4 V pack.
- Motor startup/stall current can disturb the Pi 5 V rail.

For a proper single-battery build, keep the Pi 5 USB-C rail and the Motor HAT VIN rail separate, fed from the same battery pack.

## 2. Requirements and Load Assumptions

- Target: Raspberry Pi 5 (4 GB) + Camera Module 3 + 3.5" display + USB audio + Active Cooler + Waveshare Motor Driver HAT with four DC motors.
- Pi 5 needs a stable **5 V** supply; the recommended **5 V / 5 A** USB-C PD profile (5 V 5 A optional PDO) unlocks the full 1.6 A USB peripheral budget. Without 5 V 5 A PD negotiation, Pi 5 limits USB peripherals to 600 mA and may show a low-power warning.
- Motor HAT `VIN` is specified for **6-12 V** (original pack ~7.2-7.4 V). A **7.5 V / 5 A** buck from a 3S pack preserves original motor behavior and calibration.
- Observed wall supply is 20 W and works; design the battery converters with **~30 W continuous and 45-60 W peak headroom** for simultaneous LLM/vision load and motor starts.
- Preferred portable behavior: one battery source, **USB-C connection to the Pi 5** like wall power, easy in-place charging, and real-time battery data for a screen indicator.

## 3. Single-Source Options Considered

| Option | How it works | Pi power | Motor power | Battery telemetry | Runtime estimate | Notes |
|---|---|---|---|---|---|---|
| **A. Waveshare UPS Module 3S + 3S 18650 pack + 7.5 V/5 A buck** (current preferred candidate) | 3x 18650 in series, charger, protection/balancing, 5 V/5 A USB-C output, raw battery output, INA219 I2C | USB-C 5 V/5 A cable to Pi 5 | 3S pack `BAT` output -> 7.5 V/5 A buck -> HAT VIN | INA219 gives V/I/W; Waveshare demo gives approximate percent | ~39 Wh pack: ~2-3 h at 12-15 W | Best compact onboard single-pack candidate; check motor current vs documented 2 A BAT lead; no PD handshake on 5 V output (use config override or PD-capable converter) |
| **B. High-capacity USB-C PD power bank + 5 V/5 A converter + motor converter** | E.g. Anker Prime 27,650 mAh 250 W (99.5 Wh) + Geekworm `Pi5-5V5APD`/Yahboom `YB-MPP01` for Pi; second PD/DC branch -> 7.5 V buck for motors | Converter produces true 5 V/5 A PD USB-C | Same bank via second converter | No standard USB-C SoC telemetry; app/display only unless external INA226 added | ~5-7 h at 12-15 W | Sealed bank is convenient but needs two converters/wiring; high-wattage banks often only 5 V/3 A on USB-C (e.g. Anker Prime lists 5 V/3 A) |
| **C. Waveshare UPS HAT (E) / Geekworm X1200/X1206** | Under-Pi UPS HAT with pogo power, 4x 21700 or 2x 18650, I2C fuel gauge, leaves 40-pin header free | Pogo pins, not USB-C (PD warning unless dongle/EEPROM override) | Still needs separate motor rail/battery | Best built-in telemetry: UPS HAT E I2C `0x2D` (V/I/W/%, remaining mAh/minutes, cell voltages); X1206 MAX17040 `0x36` (V/%) | UPS HAT E ~72 Wh: ~3-5 h Pi-only; X1206 ~74 Wh; X1200 ~22-26 Wh shorter | Best Pi-only UPS/telemetry, but not a true single source for a 6-12 V Motor HAT VIN |
| **D. LFP portable power station** | Anker SOLIX C300 DC (288 Wh) or EcoFlow River 3 (245 Wh), 12 V car socket + USB-C | 12 V socket -> `Pi5-5V5APD`/`YB-MPP01` -> 5 V/5 A USB-C | 12 V socket -> 7.5 V/5 A buck -> HAT VIN | Station display/app; optional INA226 | 15-20+ h at 12-15 W | Long runtime, LFP safety, UPS on some models; heavy (2.8-3.5 kg) and bulky; not onboard |
| **E. Custom 3S or 2S pack + BMS + INA226 + buck(s)** | Production-style robot power tree: 3S (11.1 V, two bucks) or **2S 21700** (7.4 V, 5000 mAh ~37 Wh, feeds Motor HAT VIN **directly** with no motor buck + single 5 V/5 A buck for Pi USB-C), 15-20 A BMS, fuse | USB-C 5 V/5 A | Direct 2S (6.0-8.4 V) or 7.5 V/5 A buck from 3S | INA226 on pack (`0x44`, no `0x41` arm conflict) | ~2-3 h on 2S 21700 5000 mAh (~37 Wh) | Eliminates the 2 A `BAT` bottleneck and motor buck on 2S; needs separate charger and more assembly work |

### Key power-bank lesson

Do not assume a high-wattage USB-C PD bank supplies 5 V at 5 A. USB-C PD power is selected by profile; Raspberry Pi 5 only requests 5 V PDOs and ignores higher-voltage PDOs. For example, the official Anker Prime 27,650 mAh 250 W table lists USB-C output as `5V/3A`, `9V/3A`, `12V/3A`, `15V/3A`, `20V/5A`, `28V/5A` - the 5 V rail is 3 A, not 5 A. Converters such as Pichondria 5 V/5 A, Geekworm `Pi5-5V5APD`, or Yahboom `YB-MPP01` negotiate 9-20 V from a bank/DC source and produce a true 5 V/5 A USB-C output with Pi 5 PD handshake.

## 4. Candidate A: Waveshare UPS Module 3S BOM

Exact shopping list for the preferred compact candidate (not purchased/implemented yet):

| Item | Qty | Why / notes |
|---|---:|---|
| **Waveshare UPS Module 3S** with included **12.6 V 2 A DC5521 charger** | 1 | Select the kit with charger and the correct wall plug (EU/US/UK). Product includes module, charger, XH2.54-to-USB-C cable (~20 cm), XH2.54 switch cable (~15 cm), XH2.54-to-DC5521 female cable (~15 cm), XH2.54 dual connector cable (~15 cm), acrylic protection panels, screws. Board: 60 x 93 mm, four M3 mounting holes. |
| **18650 Li-ion cells**, 3000-3500 mAh, flat-top, unprotected, length **< 67 mm**, matched same model/age/capacity | 3 | Example reputable cells: Samsung 35E, LG MJ1, Panasonic NCR18650B, Molicel M35A. Do not use protected/button-top cells (too long) and do not mix brands/ages. ~3500 mAh -> ~39 Wh nominal. |
| **Pololu D36V50F7** (7.5 V, 5 A, input 8.3-50 V), or **Pololu D36V28F7** (7.5 V, 3.7 A, ~$18-22) / verified 5 A synchronous BEC | 1 | Feeds Motor HAT VIN at 7.5 V, close to original 7.4 V pack. D36V28F7 (~3.7 A) or a verified quality 5 A synchronous buck halves BOM cost vs D36V50F7 (~$45) while matching the UPS `BAT` current limit. Avoid low-quality LM2596 "5 A" modules that cannot sustain 5 A/heat. |
| **XH2.54 2-pin pigtails**, 18-20 AWG | few | UPS `BAT` output -> buck input; buck output -> Motor HAT VIN connector/terminal. Reuse old battery plug if it matches. |
| **Inline fuse holder + fuse** | 1 | Fuse near battery/motor branch; size to measured current and wire/connector rating. Start with 2-3 A if using UPS `BAT` lead; higher only with a separate high-current BMS path. |
| **DC5521 panel-mount female socket** (5.5 x 2.1 mm) + XH2.54 pigtail or panel extension | 1 | Mount at rear of robot; wire to UPS charge input so included 12.6 V 2 A charger plugs in externally. No cell removal. |
| **3 female-female DuPont jumper wires** | 3 | I2C SDA, SCL, GND from UPS module to Pi/HAT I2C header. Inbuilt INA219; no extra fuel-gauge board needed. |
| **18 AWG red/black wire, heat-shrink, 2-pin connector** | as needed | 7.5 V motor rail wiring. Optional 470 uF 16 V low-ESR capacitor across 7.5 V rail near HAT VIN if wires are long. |
| **Multimeter** | 1 | Verify 7.5 V buck output, cell polarity, continuity/fuse before connecting HAT. |

Approximate total: ~EUR/USD 100-130 with the Pololu regulator; less with a verified quality alternative buck.

### Wiring

```text
3x 18650 in series (9.0-12.6 V)
        |
   Waveshare UPS Module 3S
        |
        +-- 5V/5A USB-C output (included XH2.54-to-USB-C cable) ----> Pi 5 USB-C power port
        |
        +-- BAT 12.6V XH2.54 output ----> Pololu D36V50F7 (7.5V 5A) ----> Motor HAT VIN+ / VIN-
        |
        +-- I2C header: SDA / SCL / GND ----> Pi GPIO2 (pin 3) / GPIO3 (pin 5) / GND (pin 6 or 9)
        |
        +-- Charge input (XH2.54 -> DC5521 female) ----> DC5521 panel jack <---- 12.6V 2A charger
```

1. Insert 3 matched cells; check reverse-polarity warning LEDs; press the module's **BOOT** button if there is initially no output.
2. Set buck to 7.5 V and verify with a multimeter **before** connecting the Motor HAT.
3. Connect buck output to Motor HAT VIN+ / VIN- (same terminals the old 7.4 V pack used). Keep HAT power switch ON; leave old 7.4 V pack disconnected/removed.
4. Connect UPS 5 V USB-C output to Pi 5 USB-C power port. Use USB-C only for Pi power; do **not** connect UPS 5 V header pin to Pi GPIO 5 V.
5. Connect UPS `SDA`/`SCL`/`GND` to Pi GPIO2/GPIO3/GND (or the Motor HAT's reserved 5-pin I2C header, SDA/SCL/GND only). Do not connect UPS 5V/3V3 header pins to Pi. Leave I2C level jumper at 3.3 V default.
6. Connect charge input to rear DC5521 panel socket; plug in included 12.6 V 2 A charger to recharge in place.
7. After wiring, measure with wheels raised before floor use.

### Pi 5 USB current / PD handshake

The UPS Module 3S 5 V USB-C output is fixed 5 V/5 A but does not provide the Pi 5 5 V/5 A PD handshake. The Pi will work (likely showing a low-power warning/USB 600 mA limit, similar to a non-PD wall supply). To use the full 5 A output and remove the limit, add to `/boot/firmware/config.txt`:

```ini
usb_max_current_enable=1
```

or set `PSU_MAX_CURRENT=5000` via `sudo rpi-eeprom-config --edit`. Only do this because the UPS is genuinely rated 5 V / 5 A. Verify with `vcgencmd get_config usb_max_current_enable` (expect 1) and `vcgencmd get_throttled` (expect `0x0`). Positive note: the current 20 W wall supply works with the robot's low-power USB audio/GPIO display load, so this override is a headroom/warning improvement rather than a hard requirement for basic operation.

### Motor current caveat

Waveshare documents the `BAT` XH2.54 output as **12.6 V / 2 A** (some retailer listings claim up to 5 A; verify your board/connector). Measure actual motor current at 7.5 V with wheels raised/in motion before relying on this lead. If motor peak exceeds ~2 A, do not feed motors through the thin BAT lead: use a separate 3S pack with a higher-current BMS and split the motor branch, or choose a different power distribution design (Option E).

Also note (**dual-5V regulator hazard**): when `VIN_USER` is powered at 7.5 V, the Motor HAT's onboard MP1584 outputs 5 V directly onto the Pi 40-pin header (Pins 2 and 4) with no anti-backfeed ideal diode. Powering the Pi simultaneously from UPS USB-C (SY8286 buck) ties two switching 5 V bucks in parallel: slight output-voltage differences cause cross-conduction/back-feeding and couple motor spikes into the Pi 5 V rail. Before permanent single-pack deployment, check the Waveshare Motor Driver HAT schematic and isolate the HAT's MP1584 5 V output from Pi GPIO Pins 2/4 (confirming first that PCA9685/TB6612FNG logic stays powered from 3.3 V), or do not dual-feed 5 V unintentionally.

### Battery percentage I2C readout

- The UPS Module 3S has an onboard **INA219** at I2C bus 1; typical address is **`0x41`** (verify; Motor HAT PCA9685 is `0x40`). There is no address conflict today, but note `0x41` is reserved for the future arm PCA9685 in `docs/plans/MOTION_PERCEPTION_ROADMAP.md`.
- Enable I2C (already enabled for the Motor HAT), install `i2c-tools`/`python3-smbus`, and verify with `sudo i2cdetect -y 1` (expect `40` and `41`).
- Waveshare's `INA219.py` demo reads voltage, current, power, and outputs an approximate battery percentage. The percentage is a linear estimate from pack voltage (~9.0 V = 0%, 12.6 V = 100%), not a true chemical BMS fuel gauge. Good enough for a screen indicator initially; later can improve with smoothing, load compensation, coulomb counting, and low-voltage safe shutdown.
- Keep I2C wires short and reference-grounded, away from motor power leads; set module I2C level jumper to 3.3 V.

### Easy in-place recharging

- Leave the three cells installed permanently.
- The board supports **simultaneous charging and output** and automatically switches to battery when external power is removed.
- Use the included **12.6 V 2 A DC5521 charger** into the module charge input via the included XH2.54-to-DC5521 female cable. Route this to a **DC5521 panel-mount socket** at the rear of the robot for tool-free charging.
- Charging a 3500 mAh pack at 2 A takes roughly **2.5-3 hours** including CV taper.
- Use the supplied charger/polarity; do not feed a random 12 V or USB-C charger directly into the charge port. Keep the acrylic covers installed and ventilate the battery bay.

### Capacity and runtime expectations

- 3 x 3500 mAh 18650 = **38.9 Wh nominal**; usable after DC-DC conversion roughly 30-33 Wh.
- At 12-15 W total robot load: roughly **2-3 hours**; at 18-20 W: roughly **1.5-2 hours**.
- 3 x 3000 mAh is ~33 Wh, shorter (~1.8-2.5 h at 12-15 W).
- The stock module fits only 3x 18650; if longer runtime is needed, consider a custom 3S2P pack with a separate high-current BMS/charger, or fall back to Option B/D if a larger sealed battery is acceptable.

## 5. Battery Telemetry / BMS Options (Future Extension)

- **Waveshare UPS Module 3S (onboard INA219, `0x41`):** real-time pack voltage, current, power; approximate percentage via Waveshare demo/voltage curve. Board has overcharge/overdischarge/overcurrent/short/reverse protection and cell balancing, but INA219 is not a full fuel gauge.
- **Waveshare UPS HAT (E) (I2C `0x2D`):** full register map with battery voltage/current/power, percentage, remaining capacity/time, cell voltages, charging status - best ready-made "BMS-like" display data, but pogo-powers the Pi only and does not replace a 6-12 V motor battery.
- **Geekworm X1200/X1206 (MAX17040, `0x36`):** voltage + percentage; X1206 4x21700 5 V/6 A pogo output, 9-18 V DC or 5 V/5 A USB-C input; leaves 40-pin header free; Pi-only motor caveat remains.
- **SunFounder PiPower 5 (I2C `0x5C`):** input/output/battery V/I/%/charge status; 7.4 V 2000 mAh (14.8 Wh) pack, short runtime.
- **Custom 3S/4S pack + INA226/INA219 (`0x44`/`0x45`, avoid `0x40`):** real-time V/I/W; add coulomb counting/capacity calibration for better SoC. Use **BQ34Z100-R2** (multi-chemistry Li-ion/LiFePO4/NiMH, 2-4+ cells, I2C, config required) or a smart BMS with UART/RS485/I2C (cell voltages, temperatures, SoC/protection) if true BMS data is desired.
- **Sealed USB-C power bank:** no standard SoC telemetry over USB-C; only its own display/app. External INA226/USB meter can estimate consumed Wh but not true internal SoC.
- **Repo integration path (not implemented yet):** Roadmap Tier B1 already anticipates INA219/INA226 at I2C `0x44`/`0x45`; `system_diagnostics.py` currently reports motor battery voltage unavailable. A future `battery_monitor.py`/`power_monitor.py` can poll I2C at 1 Hz and write atomic `/run/ai-robot/power.json`, feed a QML battery badge, add Pulse `vitals` fields, and expose battery data in Android `/live`; add low-battery warning and graceful shutdown before the BMS cuts power. Address `0x41` from UPS Module 3S should be accounted for versus the planned future arm PCA9685 `0x41`.

## 6. Open Decision Checklist (Before Buying)

- [ ] Confirm actual four-motor peak/continuous current on a 7.5 V rail versus UPS `BAT` connector/board rating (~2 A documented; some listings say 5 A).
- [ ] Decide whether approximate INA219 percentage is enough initially or whether true SoC/BMS (BQ34Z100-R2/smart BMS) is required.
- [ ] Confirm enclosure space for 60 x 93 mm UPS module + 3 cells + acrylic + ~25.4 x 25.4 mm buck + DC5521 panel jack.
- [ ] Decide whether Pi `usb_max_current_enable=1` config override is acceptable with UPS Module 3S, or prefer a PD-handshake converter (`Pi5-5V5APD`/`YB-MPP01`) for full 5 V/5 A negotiation.
- [ ] Choose 3000-3500 mAh cells (matched) and verify runtime target (~2-3 h expected with 3500 mAh).
- [ ] Bench-test buck output (7.5 V), charger polarity, I2C detection (`0x41`), charge/unplug switchover, and motor operation with wheels raised before floor use.

## 7. Sources

- Raspberry Pi 5 USB PD white paper: [RP-009856-WP-1](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-009856-WP-1-USB%20Power%20delivery%20on%20Raspberry%20Pi%205.pdf)
- Waveshare Motor Driver HAT wiki and schematic: [wiki](https://www.waveshare.com/wiki/Motor_Driver_HAT), [schematic](https://files.waveshare.com/upload/a/ab/Motor_Driver_HAT_Schematic.pdf)
- Waveshare UPS Module 3S: [product](https://www.waveshare.com/ups-module-3s.htm), [wiki](https://www.waveshare.com/wiki/UPS_Module_3S), [schematic](https://files.waveshare.com/wiki/UPS%20Module%203S/Ups01.pdf)
- Pololu D36V50F7: [product](https://www.pololu.com/product/4093)
- Waveshare UPS HAT (E): [product](https://www.waveshare.com/ups-hat-e.htm), [register manual](https://docs.waveshare.com/UPS-HAT-E-Tutorials-Register)
- Geekworm X1200 / X1206: [X1200](https://wiki.geekworm.com/X1200), [X1206](https://wiki.geekworm.com/X1206/en)
- Geekworm `Pi5-5V5APD`: [wiki](https://wiki.geekworm.com/Pi5-5V5APD); Yahboom `YB-MPP01`: [wiki](https://wiki.geekworm.com/YB-MPP01)
- Pichondria USB-PD to 5 V/5 A converter: [product/docs](https://pichondria.com/usb-pd-2-0-3-0-to-5v-5a-converter-for-raspberrypi-5)
- Anker Prime 27,650 mAh 250 W official output table: [Anker service spec](https://service.anker.com/uk/product-description/a085g00000Gj24LAAR?recordId=a085g00000Gj24LAAR)
- SunFounder PiPower 5 I2C docs: [docs](https://docs.sunfounder.com/projects/pipower5/en/latest/pipower_hat.html)
- TI BQ34Z100-R2: [product](https://www.ti.com/product/BQ34Z100-R2)
- Robot dual-rail references: [Pip robot power design](https://github.com/cperos-xr/pip-robot/blob/main/docs/POWER.md), [seba-robot hardware](https://github.com/shahinfi/seba-robot/blob/main/hardware/README.md), [ROSbot power](https://husarion.com/manuals/rosbot)
- Portable power stations: [Anker SOLIX C300 DC](https://www.ankersolix.com/products/c300-dc), [EcoFlow RIVER 3](https://ecoflow.com/products/river-3-portable-power-station)
