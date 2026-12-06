# Handoff: single-mode Galaxy80 QMK

Status: **2026-12-06 — image built and statically verified; stock ROM flashing verified by the user;
the QMK image hardware test is not done.**

Read these first:

- [`docs/single-mode.md`](docs/single-mode.md) — what the variant is, build, flashing, checklist.
- [`docs/single-mode-verification.md`](docs/single-mode-verification.md) — function/table comparison
  against the stock single-mode and tri-mode images.

## TL;DR

- Built image: `out/galaxy80_single.bin` (65536 bytes, SHA256
  `864016c714804ce989ff53c03eeaabd4361e2ec2af1b86e1329271e879665635`), USB `4758:0080`,
  product `Galaxy80 QMK (single mode)`.
- Source commit: `c5b1735` (“Add experimental single-mode Galaxy80 support”), plus the commit that
  adds this file.
- Private repo: <https://github.com/Xanglu/galaxy80-qmk> (remote `personal`; `origin` is still
  `gitgiovik/galaxy80-qmk`).
- The QMK image has **not been flashed or typed on**. The next required step is a hardware run.
- Stock ROM flashing from the ISP has been **user-verified on 2026-12-06**; recovery is the
  SN32F248 mask-ROM ISP (`0C45:7040`). The image does not touch code options.

## Current state

The goal is QMK support for the **wired-only VTER/Feker Galaxy80 Pro**, sold as **Galaxy80 RGB** in
the vendor driver (stock V1.03). The existing QMK port documented one tri-mode board only.

Implemented an experimental `single` keymap that keeps the matrix, per-key RGB, side bar, Win/Mac
switch, Fn layer, gaming functions, VIA and persistent EEPROM, but removes the radio/battery/
charger/slider paths:

- `keymaps/single/` — VIA keymap plus `-DG80_SINGLE_MODE`; product string override.
- `galaxy80.h` — `g80_slider_wireless()` and `g80_charge_state()` return false/0.
- `g80_settings.h/.c` — raw slider/charger reads return false.
- `galaxy80.c` — `g80_radio_init()` is called but no-ops in single mode; `g80_radio_task()` and
  `g80_lpm_task()` are skipped.
- `g80_radio.c` — single-mode early returns: no UART init, no TX queue, `g80_radio_idle()` returns
  true (so the flash save gate stays open), no wireless keys/indicators.
- `tools/build.sh` — `single` is part of the default build; `.github/workflows/build.yml` builds and
  static-checks it.
- `README.md`, `docs/building.md`, `docs/single-mode.md`, `docs/single-mode-verification.md`.

The tri-mode images are unchanged: the rebuilt `via` image has the same SHA256 as the v1.0.0
release asset (`e62b75a35caa5fc1b8e1f1c773a12c443183ee1bef056f01860648b45a133f09`).

## Build verification

```
text 53894 + data 1624 = 55518 B  (limit 63168, free 7650)
heap 904 B (minimum 512)
image 65536 B, flag at 0xFFFC = 0xAAAA5555
```

`tools/check_size.py out/emu` and `tests/emulator/static_check.py out/emu single` pass. The single
image's `end` is `0xD8D8`, EEPROM band blank, no bad option-area literals.

The **emulator suite was not run**: Unicorn 2.1.4/2.0.1 segfaults on this Fedora host even with the
existing `via` image (`run()`/mem_map crash). It is a host/toolchain issue, not a firmware failure.
Run the suite on another host or container before treating the image as regression-tested.

## Stock evidence

The vendor single-mode updater embeds the 64 KiB application image in PE resource `RT_RCDATA/4000`.
Local copies (outside this repository; do not redistribute):

| File | SHA256 |
|---|---|
| `~/Projects/galaxy80-stock/galaxy80-single-V1.03-0x1019-app.bin` | `592ab8681c9f02bf2f66e5ef79c217fb24e5864be4a79205da92a8254cc3e7d6` |
| `~/Projects/galaxy80-stock/galaxy80-triple-V1.20-0x80D3-app.bin` | `04b667c624c1eb6ee219770f6f7be613ac7ad428f44ef28a7368187c51c6b359` |

The single-mode image has USB `05AC:024F`, bcdDevice `0x0103`, product `Galaxy80 RGB`, and the
standard 64 KiB SN32F24xB vector table. The tri-mode image is `05AC:024F`, bcdDevice `0x0120`,
product `Galaxy80`.

## Function/table verification

Stock single V1.03 vs stock tri-mode V1.20:

| Item | Result |
|---|---|
| GPIO init `0x6174` / `0x618C`, 50 bytes | identical, SHA256 `f046b068e04dfa47…` |
| Key table `0x6B85` / `0x6B95`, 136 bytes | identical, SHA256 `a56d1786a1a605fe…` |
| HID keyboard report, 75 bytes | identical, SHA256 `3675babbeb2d6d2f…` |
| USB config | both 3 interfaces, HID reports 75 / 158 / 30 |
| 93-byte LED table `0x6DDB` / `0x6DF7` | identical, SHA256 `dbb1f51bb9630a80…` |

Against QMK:

- The stock GPIO init writes `MODE` values `0xFF00 / 0xFFDF / 0x9FFF / 0x0008`, exactly the QMK
  `board_init()` masks.
- The QMK `G80_LAYER_BASE` matches the stock key table at **102/102 matrix positions** (91 populated
  + 11 empty). Vendor codes: `0xA0..0xA7` = left/right modifiers, `0xB5` = F13, `0xAF` = Fn.
- Stock key-table column 10 is exactly **F10, 0, P, ;, ., Right Alt** — the documented BOOT column.
  Esc is column 0 row 0. QMK's early ISP check uses the same positions.
- The stock LED table is identical between single and triple; the first 63 decoded positions match
  QMK's LED row/column table. The full 93-entry mapping was not completed.

One static difference: the stock GPIO init writes CFG `0x8000 / 0 / 0 / 0x00AAA200`; QMK writes
`0xAAAA8000 / 0xAAAAA2AA / 0x82AAAAAA / 0x00AAA280`. The direction/MODE values match exactly. The
only relevant bit is P3.3 pull-up vs no-pull; P3.3 is an LED select output. The tri-mode QMK image is
hardware-tested with the current QMK values. If the hardware run shows an LED issue, add a
single-mode `G80_CFG_P3 = 0x00AAA200` override and rebuild.

## Hardware test — next step

No keyboard is connected. Flash and test:

1. Unplug, wait 30 s. The single-mode board has no slider.
2. Hold the stock BOOT column — **F10, 0, P, ;, . and Right Alt** — while plugging in.
3. `lsusb` must show `0C45:7040`.
4. `sonixflasher -v 0c45/7040 -i` must show an SN32F240B-family chip with 64 KB.
5. `sonixflasher -v 0c45/7040 -f ~/Projects/galaxy80-qmk/out/galaxy80_single.bin`
6. Replug. Expect `4758:0080`, product `Galaxy80 QMK (single mode)`.

After QMK is installed, **P** or **Esc** enters the ISP; **Fn + Right Shift + Esc** from the running
firmware also works.

Test at minimum:

- Every key in the 88/91-key matrix (including F13); Shift+Backspace = Delete.
- Fn layer: F10–F12 media, Fn+Esc+RShift bootloader, Fn+Space (battery gauge should show unknown),
  Fn+Q/W/E/R (should do nothing).
- Per-key RGB, all effects, side bar modes, brightness/speed.
- Win/Mac switch; VIA connects and persists keymap/colours after a replug.
- Lights-off timeout (default 5 min).
- Bootloader entry with P and with Fn+RShift+Esc; recovery from the ISP.

## If the hardware test fails

- **Wrong/missing keys**: compare the physical matrix against the stock key table at `0x6B85`
  (single) and the QMK `keyboard.json` positions. The key table itself is identical to tri-mode, so
  a mismatch points to the PCB revision or the scan timing, not the keymap data.
- **LEDs wrong/off**: finish decoding the stock 93-byte table at `0x6DDB` and compare with
  `g80_led_pos[]` in `g80_rgb.c`; the stock table is identical single/triple.
- **VIA saves don't persist**: check `g80_radio_idle()` is returning true in single mode (it should)
  and the EEPROM band 0xF7C0..0xFFBF. The image is built with the VIA keymap and the custom
  wear-leveling driver.
- **Radio/battery UI odd**: expected; wireless is disabled, the battery gauge stays unknown, and
  Fn+Q/W/E/R do nothing.

## Rebuild

The pinned QMK tree is already in `third_party/qmk_firmware` (gitignored). The ARM toolchain and qmk
CLI used in this session were in `/tmp` and are not persistent. Install per `docs/building.md`:

- `arm-none-eabi-gcc` **10.3-2021.10**
- `qmk` CLI **1.2.0** (Python 3.10/3.11 preferred; QMK 1.2.0 is old)
- `pip install -r tests/requirements.txt` for the emulator

Then:

```sh
cd ~/Projects/galaxy80-qmk
export PATH=/path/to/gcc-arm-none-eabi-10.3-2021.10/bin:/path/to/qmk-venv/bin:$PATH
tools/build.sh single
# or: tools/build.sh   # via, default, minimal, debug, single
python tools/check_size.py out/emu
python tests/emulator/static_check.py out/emu single
```

`tools/fetch_qmk.sh` re-fetches the pinned tree and copies the keyboard directory if needed. The
current SonixQMK upstream is one commit newer (`c9f3803`, 2026-11-04) but only changes
`sonixflasher` short options in docs/`qmk flash`; the firmware code is unchanged.

## Recovery / going back to stock

The mask-ROM ISP is independent of the application. To restore stock:

```sh
sonixflasher -v 0c45/7040 -f ~/Projects/galaxy80-stock/galaxy80-single-V1.03-0x1019-app.bin
```

That is the stock single-mode application image (SHA256 `592ab868…`, USB `05AC:024F`, product
`Galaxy80 RGB`). **User-reported verified on 2026-12-06: flashing the stock ROM from the ISP works.**
The vendor updater cannot be used from QMK. The extracted vendor ISP image is in
`~/Projects/galaxy80-stock/updater/` if ever needed. The project-wide checklist item H-R1 is still
open for the tri-mode board; this note covers the single-mode board.

## Repo state

- Private repo: <https://github.com/Xanglu/galaxy80-qmk> (private, default branch `main`).
- `origin` = `https://github.com/gitgiovik/galaxy80-qmk.git` (upstream).
- `personal` = `https://github.com/Xanglu/galaxy80-qmk.git` (private).
- Local `main` tracks `personal/main`. Push future commits with `git push personal main`.
- Build artifacts (`out/`) and the QMK tree (`third_party/`) are gitignored. Vendor stock firmware
  is not in the repository and should not be redistributed.

## Do not

- Do not run the vendor updater against QMK; it cannot enter the bootloader.
- Do not use SonixFlasherC `-o`, `-j`, `-k`, `-r` or “Set Code Option”; the QMK image deliberately
  never touches code options.
- Do not flash the tri-mode V1.20 vendor package onto the single-mode board.
- Do not claim wireless/battery support on this variant; those paths are intentionally disabled.
