# Copyright 2026 gitgiovik
# SPDX-License-Identifier: GPL-2.0-or-later
"""Galaxy80 single-mode image: EEPROM persistence under the SN32F24xB flash polarity.

The wired-only board's SN32F24xB reads erased cells as 0x00000000 and programming sets
bits (skipped with PGERR on any non-blank word), the opposite of the tri-mode board's
SN32F248B. The g80 wear-leveling store therefore uses raw values in the single image
(G80_WL_BLANK / G80_WL_X in g80_wear_leveling.c): an erased word already reads as the
logical 0 the QMK wear-leveling core expects. g80emu.py models the chip with
flash_blank00=True for this image.

Boots the single image from its pristine (zero) band like a first flash, then:
  SGL-1  first boot reaches the main loop; every flash op stays in the EEPROM band
  SGL-2  a lighting change + save persists across a power cycle (brightness served back)
  SGL-3  a keymap change persists across a power cycle (no reset loop)
  SGL-4  the second power cycle keeps both values: no wipe loop, log grows sanely
  SGL-5  the Shift+Backspace = Delete override in this image: on by default, VIA id 35
         off restores plain Backspace, back on restores Delete

Run:  python test_single_eeprom.py <fw_dir> [out_dir]      (after tools/build.sh single)
"""
import os, sys, struct, tempfile, gc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from g80emu import G80
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def check(tid, what, ok, detail=''):
    print('%-8s %s' % (tid, 'PASS' if ok else 'FAIL'), ('- ' + what) if what else '', detail or '')
    if not ok:
        FAILS.append(tid)


def run(fw, out_dir):
    img = os.path.join(fw, 'epomaker_galaxy80_single.bin')
    nm = os.path.join(fw, 'nm_single.txt')
    os.makedirs(out_dir, exist_ok=True)

    def mk(flash=None):
        src = img if flash is None else None
        if flash is not None:
            fd, src = tempfile.mkstemp(suffix='.bin', dir=out_dir)
            os.write(fd, bytes(flash))
            os.close(fd)
        m = G80(src, nm, flash_blank00=True)
        if flash is not None:
            os.unlink(src)
        m.keep_reg_writes = m.keep_col_reads = m.keep_ct1_events = False
        m.schedule = []
        return m

    def raw(m, pkt):
        buf = m.sym['__heap_base__']
        p = bytes(pkt) + b'\x00' * (32 - len(pkt))
        m.uc.mem_write(buf, p)
        m.call('raw_hid_receive', buf, 32, max_insn=60000000)
        return bytes(m.uc.mem_read(buf, 32))

    def do(m, t, fn):
        out = {}
        m.inject = [(t, lambda mm: out.__setitem__('r', fn(mm)))]
        m.run(t + 6)
        return out.get('r')

    def power_cycle(m):
        fd, p = tempfile.mkstemp(suffix='.bin', dir=out_dir)
        os.write(fd, bytes(m.flash))
        os.close(fd)
        gc.collect()
        m2 = G80(p, nm, flash_blank00=True)
        os.unlink(p)
        m2.keep_reg_writes = m2.keep_col_reads = m2.keep_ct1_events = False
        m2.schedule = []
        return m2

    def report(m):
        """(mods, set of HID codes) from the 6KRO and NKRO report structures (as in suite_gaming)"""
        def ram32(a):
            return struct.unpack('<I', m.uc.mem_read(a, 4))[0]
        keys, mods = set(), 0
        kp = m.sym.get('keyboard_report')
        if kp is not None:
            b = m.ram_read(ram32(kp), 8)
            mods |= b[0]
            keys |= {k for k in b[2:8] if k}
        np_ = m.sym.get('nkro_report')
        if np_ is not None:
            b = m.ram_read(ram32(np_), 32)
            mods |= b[1]
            for i, byte in enumerate(b[2:32]):
                for bit in range(8):
                    if byte >> bit & 1:
                        keys.add(i * 8 + bit)
        return mods, keys

    def press(m, t, keys, dur=20):
        m.schedule += [(t, t + dur, k) for k in keys]

    # SGL-1: pristine band, like the first power-on after flashing
    m = mk()
    r = m.run(400)
    ops = m.flash_ops
    bad = [o for o in ops if not (0xF6C0 <= (o[1] & ~63) < 0xFFC0)]
    check('SGL-1', 'first boot from the zero band reaches the main loop, flash ops only inside the EEPROM band',
          r == 'TIME' and m.first_main_loop_t is not None and not m.faults and ops and not bad,
          'result=%s main_loop=%s faults=%s ops=%d bad=%d' % (r, m.first_main_loop_t, m.faults[:2], len(ops), len(bad)))
    m = None
    gc.collect()

    # fresh instance for the session (SGL-1 may already have run its one-time init)
    m = mk()
    m.run(400)
    base_ops = len(m.flash_ops)

    # SGL-2: lighting change + save persists
    do(m, 450, lambda mm: raw(mm, [0x07, 3, 1, 64]))
    do(m, 460, lambda mm: raw(mm, [0x09, 3]))
    m.run(3600)
    ops = m.flash_ops[base_ops:]
    bad = [o for o in ops if not (0xF6C0 <= (o[1] & ~63) < 0xFFC0)]
    served = do(m, 3650, lambda mm: raw(mm, [0x08, 3, 1]))[3]
    check('SGL-2', 'brightness 64 + save -> served 64, deferred save wrote the band only',
          served == 64 and ops and not bad, 'served=%d ops=%d bad=%d' % (served, len(ops), len(bad)))

    # SGL-3: keymap change (F1 = KC_A) persists
    resp = do(m, 3700, lambda mm: raw(mm, [0x05, 0, 0, 1, 0x00, 0x04]))
    m.run(3900)
    m2 = power_cycle(m)
    r2 = m2.run(400)
    served_b = do(m2, 450, lambda mm: raw(mm, [0x08, 3, 1]))[3]
    served_f1 = do(m2, 460, lambda mm: raw(mm, [0x04, 0, 0, 1]))[5]
    check('SGL-3', 'after one power cycle: brightness 64 and F1 = A are served back',
          r2 == 'TIME' and m2.first_main_loop_t is not None and served_b == 64 and served_f1 == 0x04,
          'result=%s brightness=%d f1=%#x' % (r2, served_b, served_f1))
    boot2_ops = len(m2.flash_ops)

    # SGL-4: one more power cycle keeps everything (no wipe loop)
    m3 = power_cycle(m2)
    r3 = m3.run(400)
    served_b = do(m3, 450, lambda mm: raw(mm, [0x08, 3, 1]))[3]
    served_f1 = do(m3, 460, lambda mm: raw(mm, [0x04, 0, 0, 1]))[5]
    check('SGL-4', 'second power cycle: values still served, boot writes nothing (healthy state)',
          r3 == 'TIME' and served_b == 64 and served_f1 == 0x04 and len(m3.flash_ops) == 0,
          'result=%s brightness=%d f1=%#x boot ops=%d (previous boot %d)' % (r3, served_b, served_f1, len(m3.flash_ops), boot2_ops))

    # SGL-5: the key override in this image, gated by the VIA toggle (custom value id 35)
    LSFT, BSPC = (4, 0), (1, 13)
    HID_BSPC, HID_DEL = 0x2A, 0x4C
    t = int(m3.t_ms()) + 100
    g0 = do(m3, t, lambda mm: raw(mm, [0x08, 0, 35]))[3]
    t += 100
    press(m3, t, [LSFT], 300)
    press(m3, t + 50, [BSPC], 70)
    m3.run(t + 90)
    k1 = report(m3)
    t += 400
    do(m3, t, lambda mm: raw(mm, [0x07, 0, 35, 0]))
    t += 50
    g1 = do(m3, t, lambda mm: raw(mm, [0x08, 0, 35]))[3]
    t += 100
    press(m3, t, [LSFT], 300)
    press(m3, t + 50, [BSPC], 70)
    m3.run(t + 90)
    k2 = report(m3)
    t += 400
    do(m3, t, lambda mm: raw(mm, [0x07, 0, 35, 1]))
    t += 50
    press(m3, t, [LSFT], 300)
    press(m3, t + 50, [BSPC], 70)
    m3.run(t + 90)
    k3 = report(m3)
    m3.run(t + 400)
    check('SGL-5', 'single image override: get 1 by default and Shift+Backspace deletes; VIA id 35 = 0 -> plain shifted Backspace; = 1 -> Delete again',
          g0 == 1 and HID_DEL in k1[1] and HID_BSPC not in k1[1] and not k1[0] & 0x02
          and g1 == 0 and HID_BSPC in k2[1] and HID_DEL not in k2[1] and k2[0] & 0x02
          and HID_DEL in k3[1] and HID_BSPC not in k3[1] and not k3[0] & 0x02 and not m3.resets and not m3.faults,
          'get on/off=%d/%d; on: mods %#x keys %s; off: mods %#x keys %s; on again: mods %#x keys %s' % (
              g0, g1, k1[0], sorted(k1[1]), k2[0], sorted(k2[1]), k3[0], sorted(k3[1])))

    m = m2 = m3 = None
    gc.collect()
    return 1 if FAILS else 0


if __name__ == '__main__':
    fw = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', 'out', 'emu')
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', '..', 'out', 't')
    fw = os.path.abspath(fw)
    out = os.path.abspath(out)
    code = run(fw, out)
    print('single EEPROM persistence: %s' % ('PASS' if not FAILS else 'FAIL %s' % ' '.join(FAILS)))
    sys.exit(code)
