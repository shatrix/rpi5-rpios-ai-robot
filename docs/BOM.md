# Bill of Materials (BOM) & Cost Breakdown

Complete hardware BOM for the current Shatrox RPi 5 AI Robot build, verified against live hardware probes (`lsblk`, `lspci`, `lsusb`, `hwmon`, `rpicam-hello`), wiring specs, and exact STL mesh volumes from `shatrix/rpi5_robot_openscad`.

Related docs: [Hardware Connections](HARDWARE_CONNECTIONS.md), [Power Supply Plan](plans/POWER_SUPPLY_PLAN.md), [Production DFM / Mass-Manufacturing Study](plans/PRODUCTION_DFM_PLAN.md), [Documentation Index](README.md)

> [!NOTE]
> Prices are DE/EU retail snapshots comparing **Mid-2025** (pre-memory-hike baseline, ~1 to 1.5 years prior) against **Dec 2026** (current replacement cost). Two silicon parts drove almost the entire 2025 -> 2026 increase:
> - **Raspberry Pi 5 (4 GB):** Pre-hike MSRP `$60` (~EUR 62-68 in DE) jumped to `$110` (**EUR 127.90-136.40** at BerryBase/Reichelt DE) after late-2025/2026 LPDDR4X hikes.
> - **512 GB M.2 NVMe SSD:** Entry PCIe 3.0 drives rose from ~EUR 25-35 in mid-2025 to **EUR 55-75+** in late 2026 after the 2026 NAND surge.

---

## 1. Standard DE/EU Retail BOM (Mid-2025 vs Dec 2026)

| Component (Verified Spec) | Qty | Est. Mid-2025 (DE/EU) | Est. Dec 2026 (DE/EU) | Notes |
|---|---:|---:|---:|---|
| Raspberry Pi 5 Model B Rev 1.1 (`4 GB` RAM) | 1 | **EUR 62 - 68** | **EUR 128 - 136** | LPDDR4X price hike (`$60 -> $110` MSRP) |
| `512 GB` M.2 NVMe SSD (`NEO-J51-SSD-512GB`, SM2263EN/XT) | 1 | **EUR 25 - 35** | **EUR 55 - 75** | OEM pull from MINIX NEO J51 (EUR 0 if salvaged/reused) |
| Official RPi 5 Active Cooler (`pwmfan`) | 1 | EUR 6 - 8 | EUR 6 - 8 | EUR 5.90 at BerryBase DE |
| Bottom PCIe M.2 NVMe Base HAT + PCIe FFC | 1 | EUR 15 - 20 | EUR 15 - 20 | Generic/Pimoroni/Geekworm M.2 base |
| RPi Camera Module 3 (`IMX708` std, `4608x2592`) + Pi 5 CSI cable | 1 | EUR 30 - 33 | EUR 30 - 33 | EUR 28.90 + EUR 1.20 (200 mm cable) at BerryBase DE |
| 3.5" SPI Resistive Touch Display (`480x320`, `piscreen`/`ads7846`) | 1 | EUR 15 - 22 | EUR 15 - 22 | `85.5 x 55.6 mm` PCB |
| Rigid 90-deg / Dual 40-pin GPIO Expander | 1 | EUR 5 - 8 | EUR 5 - 8 | Splits Motor HAT, SPI display, and GPIO sensors |
| Waveshare Motor Driver HAT (`PCA9685 @ 0x40` + dual `TB6612FNG`) | 1 | EUR 22 - 28 | EUR 22 - 28 | DE specialty retail (Rasppishop/Eckstein) |
| Yellow `3-6 V` TT DC Gearmotors + `48 mm` Mecanum Wheels | 4+4 | EUR 18 - 26 | EUR 18 - 26 | 2-parallel left (`MA`), 2-parallel right (`MB`) |
| `HC-SR04-P` Ultrasonic Sensors (`3.3 V` compatible) | 2 | EUR 4 - 6 | EUR 4 - 6 | Must be `3.3 V` `-P` version |
| `8 Push Buttons V1.1` Tactile Key PCB (`37 x 32 mm`) | 1 | EUR 2 - 4 | EUR 2 - 4 | 5 keys wired (`K1-K4`, `K8`) |
| Installed Audio Stack (Poly / Plantronics Calisto 3200 USB Conference Speakerphone) | 1 | EUR 20 - 50 | EUR 20 - 50 | USB `047f:014c`, built-in hardware AEC/AGC; replaces legacy C-Media USB + 3.5 mm mic + 2x mini speakers (EUR 20-30 retail, still supported as budget option in Sec. 2) |
| Anker Nano Power Bank (`10,000 mAh / 30 W`, built-in USB-C) | 1 | EUR 30 - 40 | EUR 35 - 42 | Fits `37.5 x 80 x 25.5 mm` rear torso pocket |
| `7.2 V / 7.4 V` Motor Battery Pack + Charger | 1 | EUR 15 - 25 | EUR 15 - 25 | Fits `51 x 86 x 15 mm` rear torso pocket |
| 3D-Printed PLA Enclosure (~`0.9 - 1.1 kg`, see Section 3) | 7 pcs | EUR 18 - 25 | EUR 18 - 25 | ~1 kg PLA spool |
| Fasteners, `8x` `6x2 mm` neodymium magnets, inserts, wires | 1 lot | EUR 11 - 20 | EUR 11 - 20 | `8x M3`, `4x M4`, brass inserts, DuPont & 18 AWG wire |

### Standard Retail Totals

| Scope | Mid-2025 (DE/EU) | Dec 2026 (DE/EU) |
|---|---:|---:|
| **Full build (all parts bought new)** | **EUR 298 - 398** *(mid ~EUR 348)* | **EUR 399 - 508** *(mid ~EUR 454)* |
| **If `NEO-J51-SSD-512GB` is salvaged/reused** | **EUR 273 - 363** *(mid ~EUR 318)* | **EUR 344 - 433** *(mid ~EUR 389)* |

---

## 2. Cheapest Budget Single-Number BOM (Mid-2025 vs Dec 2026)

Rock-bottom single-number build cost using the cheapest viable source per component (BerryBase/Geizhals DE for official Pi and NVMe silicon, AliExpress floor prices for generic maker parts; excludes multi-shop shipping).

| Component | Cheapest Viable Source | Qty | Mid-2025 (EUR) | Dec 2026 (EUR) |
|---|---|---:|---:|---:|
| Raspberry Pi 5 Model B (`4 GB`) | BerryBase DE (lowest official EU) | 1 | 62.90 | 127.90 |
| Official RPi 5 Active Cooler | BerryBase DE | 1 | 5.90 | 5.90 |
| Bottom PCIe M.2 NVMe Base HAT + FFC | AliExpress generic M.2 HAT | 1 | 8.40 | 8.40 |
| `512 GB` M.2 NVMe SSD | Cheapest PCIe 3.0 (Geizhals DE: Intenso/Patriot) | 1 | 26.00 | 70.00 |
| RPi Camera Module 3 (`IMX708` std) | BerryBase DE | 1 | 28.90 | 28.90 |
| RPi 5 CSI Cable (`200 mm`) | BerryBase DE | 1 | 1.20 | 1.20 |
| 3.5" SPI Touch Display (`480x320`) | AliExpress (`XPT2046` / `piscreen`) | 1 | 8.00 | 8.00 |
| 90-deg / Dual 40-pin GPIO Expander | AliExpress | 1 | 2.50 | 2.50 |
| Waveshare Motor Driver HAT | AliExpress (`PCA9685` + `TB6612FNG`) | 1 | 10.00 | 10.00 |
| Yellow `3-6 V` TT Gearmotors | AliExpress (`1.25` ea.) | 4 | 5.00 | 5.00 |
| `48 mm` Mecanum Wheels (TT hub) | AliExpress 4-pack | 4 | 7.50 | 7.50 |
| `HC-SR04-P` Ultrasonic (`3.3 V`) | AliExpress (`0.80` ea.) | 2 | 1.60 | 1.60 |
| `8 Push Buttons V1.1` PCB | AliExpress | 1 | 1.20 | 1.20 |
| USB Audio Adapter (C-Media) | AliExpress | 1 | 2.50 | 2.50 |
| 3.5 mm Mini Electret Microphone | AliExpress | 1 | 1.50 | 1.50 |
| Stereo Mini Speakers (USB/3.5 mm) | AliExpress pair | 1 | 5.00 | 5.00 |
| `10,000 mAh / 30 W` USB-C Power Bank | Budget 30 W bank (INIU/Baseus; Anker Nano = `34.99`) | 1 | 19.99 | 19.99 |
| `7.4 V` 2S Battery Pack + USB Charger | AliExpress 2S 18650 pack | 1 | 10.00 | 10.00 |
| `1 kg` PLA Filament | Budget PLA spool (Jayo/Sunlu) | 1 | 12.00 | 12.00 |
| Fasteners, `8x` `6x2 mm` magnets, inserts, wires | AliExpress hardware lot | 1 | 6.00 | 6.00 |
| **TOTAL (cheapest exact-spec build)** | | | **226.09** | **335.09** |

### Alternate Cheapest Totals
- **Keeping exact Anker Nano 10k 30 W (`EUR 34.99` instead of `EUR 19.99`):** **`EUR 241.09`** (Mid-2025) / **`EUR 350.09`** (Dec 2026)
- **Replacing NVMe + HAT with a `64 GB` microSD (`EUR 6.00`):** **`EUR 197.69`** (Mid-2025) / **`EUR 262.69`** (Dec 2026)

---

## 3. 3D-Printed Enclosure Filament Breakdown

Computed directly from the binary `.stl` mesh volumes in `shatrix/rpi5_robot_openscad/stl/` (PLA density `1.24 g/cm3`; thin `1.6-2.0 mm` shells print near-solid, thicker chassis base uses ~15-25% infill):

| STL Part | Qty | Solid Volume | Solid Mass (100%) | Est. Printed Mass |
|---|---:|---:|---:|---:|
| `chassismodule_big.stl` | 1 | `446.1 cm3` | `553 g` | ~`240 - 330 g` |
| `rpi_robot_body.stl` | 1 | `217.7 cm3` | `270 g` | ~`230 - 260 g` |
| `rpi_robot_body_top.stl` | 1 | `146.7 cm3` | `182 g` | ~`150 - 175 g` |
| `rpi_robot_head_base.stl` | 1 | `204.8 cm3` | `254 g` | ~`215 - 245 g` |
| `rpi_robot_head_lid.stl` | 1 | `58.3 cm3` | `72 g` | ~`60 - 70 g` |
| `sensor_SR04P.stl` | 2 | `9.6 cm3` (`4.8` ea.) | `12 g` | ~`10 - 12 g` |
| **Total 3D-Printed PLA** | **7 pcs** | **`1,083.2 cm3`** | **`1,343 g`** | **~`905 - 1,090 g` (~1 spool)** |

---

## 4. Planned Upgrade Cost Deltas

- **Single-battery power upgrade (Option A):** ~**EUR 68** parts (Waveshare UPS Module 3S + 3x 18650 + 12.6 V 2 A CC/CV charger + Hobbywing UBEC 5A V2-Air + inline fuse + DC5521 panel jack) replacing the Anker power bank + 7.4 V motor pack (~EUR 45-65). See [Power Supply Plan](plans/POWER_SUPPLY_PLAN.md) for verified DE/EU links, mechanical layout, and wiring.
- **Conference speakerphone audio upgrade (INSTALLED 2026-12-31):** Wired USB conference speakerphone (**Poly / Plantronics Calisto 3200**, `047f:014c`, EUR 20-50 used/new) installed in the head enclosure, replacing the legacy C-Media USB audio dongle, mini mic, and dual side speakers (~EUR 20-30 retail / EUR 9.00 budget). Both hardware options remain supported automatically in software.
