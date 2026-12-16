#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyocd>=0.36"]
# ///
"""Hand-held programming station for the snowflake ornament.

    make program            (or: ./program.py build/snowflake.bin)

Press the spring-pin probe onto J1 and hold it. The script notices the board,
checks the contact, programs it, reads the flash back, checks that the new
firmware starts, and then tells you to let go (with a sound, so you can keep
your eyes on the board). Lift the probe and it waits for the next board.
Ctrl-C to finish.

To find out why a board is not working:

    make ledtest            (or: ./program.py --test build/test.bin)

programs a test firmware instead, which holds all 18 LEDs on at full
brightness. It checks from the
probe that every LED pin is really high, then tells you what to look for.
Program the real firmware again afterwards.

If it never finds the board:

    make diagnose           (or: ./program.py --diagnose)

prints the idle levels of the SWD wires and whether the MCU answers at
several clock speeds, once a second.

Needs a CMSIS-DAP probe and the Puya pack: pyocd pack install PY32F002Bx5
"""
import argparse
import logging
import subprocess
import sys
import time

from pyocd.core.helpers import ConnectHelper
from pyocd.flash.file_programmer import FileProgrammer
from pyocd.probe.debug_probe import DebugProbe

TARGET = 'py32f002bx5'
FLASH_BASE = 0x08000000
SWD_HZ = 200_000  # faster clocks gave SWD errors through the spring pins

DPIDR_PY32F002B = 0x0BC11477  # Cortex-M0+ debug port
CPUID = 0xE000ED00
CPUID_CORTEX_M0PLUS = 0x410CC600  # implementer and part number, revision masked
NVIC_ICER = 0xE000E180
SCB_SCR = 0xE000ED10
RCC_CR = 0x40021000
RCC_CR_HSION, RCC_CR_HSIRDY = 1 << 8, 1 << 10
RCC_CFGR = 0x40021008
RCC_APBENR1 = 0x4002103C
RCC_APBENR1_DBGEN = 1 << 27
DBGMCU_CR = 0x40015804
ADC_CR = 0x40012408
ADC_CR_ADEN = 1 << 0
ADC_DR = 0x40012440
GPIOA_IDR = 0x50000010
GPIOB_IDR = 0x50000410
# An arm's three LEDs (two prong ends and the tip, each with its own
# resistor) are on one pin: LEDs, arm, port IDR, pin number, MCU package pin
LEDS = (
    ('D1-D3', 'lower left', GPIOA_IDR, 5, 18),
    ('D4-D6', 'lower right', GPIOA_IDR, 0, 13),
    ('D7-D9', 'bottom', GPIOA_IDR, 1, 14),
    ('D10-D12', 'upper right', GPIOB_IDR, 1, 11),
    ('D13-D15', 'upper left', GPIOA_IDR, 7, 20),
    ('D16-D18', 'top', GPIOB_IDR, 2, 10),
)

SPINNER = '|/-\\'
GREEN, RED, YELLOW, BOLD, RESET = '\033[32m', '\033[31m', '\033[33m', '\033[1m', '\033[0m'


class CheckFailed(Exception):
    pass


def say(text, colour=''):
    print(f'{colour}{text}{RESET}', flush=True)


def play(sound, enabled):
    if enabled and sys.platform == 'darwin':
        subprocess.Popen(['afplay', f'/System/Library/Sounds/{sound}.aiff'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif enabled:
        print('\a', end='', flush=True)


def status(text):
    """Overwrite the current terminal line; an empty text clears it."""
    print(f'\r\033[K{text}', end='', flush=True)


class AttemptLog(logging.Handler):
    """Collects everything pyocd logs during one connection attempt."""

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []
        self.setFormatter(logging.Formatter('%(levelname)-7s %(name)s: %(message)s'))

    def emit(self, record):
        if 'uninit session' not in record.getMessage():
            self.lines.append(self.format(record))


ATTEMPT_LOG = AttemptLog()


def root_cause(error):
    """The innermost exception in a chain, as 'Type: message'."""
    while error.__cause__ is not None or error.__context__ is not None:
        error = error.__cause__ or error.__context__
    return f'{type(error).__name__}: {error}'


def open_session(probe, connect_mode):
    """Return (session, None), or (None, reason) if no board answered."""
    session = ConnectHelper.session_with_chosen_probe(
        blocking=False, return_first=True, unique_id=probe,
        target_override=TARGET, connect_mode=connect_mode, frequency=SWD_HZ,
        # The pack's debug sequences must stay enabled: with them disabled,
        # pyocd 0.46 skips the SWD line reset and the debug power-up, and a
        # freshly contacted board never answers. Their side effect, the
        # DBG_STOP flag, is cleared again in clear_debug_stop().
        options={'resume_on_disconnect': True})
    if session is None:
        return None, 'NO DEBUG PROBE ON USB'
    ATTEMPT_LOG.lines.clear()
    try:
        session.open()
    except Exception as error:
        ATTEMPT_LOG.lines.append('RESULT  ' + root_cause(error))
        try:
            session.close()
        except Exception:
            pass
        return None, root_cause(error)
    return session, None


def raw_idcode(probe, hz):
    """One bare SWD exchange: line reset, switch to SWD, read the debug
    port's ID register. Returns (id, None) or (None, error text)."""
    try:
        probe.set_clock(hz)
        probe.swj_sequence(51, (1 << 51) - 1)  # line reset
        probe.swj_sequence(16, 0xE79E)         # JTAG-to-SWD
        probe.swj_sequence(51, (1 << 51) - 1)
        probe.swj_sequence(8, 0)
        return probe.read_dp(0x0), None
    except Exception as error:
        text = str(error).split(';')[0]
        # "SWD/JTAG communication failure (No ACK)" -> "No ACK"
        return None, text[text.find('(') + 1:].rstrip(')') if '(' in text else text


def board_present(probe_id):
    """One bare ID read, without a pyocd target session, so it is quick and
    leaves nothing set in the MCU."""
    session = ConnectHelper.session_with_chosen_probe(
        blocking=False, return_first=True, unique_id=probe_id, target_override=TARGET)
    if session is None:
        return False
    probe = session.probe
    try:
        probe.open()
        probe.connect(DebugProbe.Protocol.SWD)
        value, _ = raw_idcode(probe, SWD_HZ)
        probe.disconnect()
        return value == DPIDR_PY32F002B
    except Exception:
        return False
    finally:
        try:
            probe.close()
        except Exception:
            pass


def check_contact(target):
    """Read a known register repeatedly: a marginal contact shows up as an
    error or a wrong value before anything is erased."""
    for _ in range(50):
        value = target.read32(CPUID)
        if value & 0xFF0FFFF0 != CPUID_CORTEX_M0PLUS:
            raise CheckFailed(f'unexpected CPU ID {value:#010x}')


def verify_flash(target, image):
    data = bytes(target.read_memory_block8(FLASH_BASE, len(image)))
    if data != image:
        first = next(i for i, (a, b) in enumerate(zip(data, image)) if a != b)
        raise CheckFailed(f'flash differs from the image at offset {first:#x}')


def clear_debug_stop(target):
    """pyocd's connect sequence sets DBGMCU_CR.DBG_STOP, which survives resets
    and raises the badge's off-state current. Clear it as the last step."""
    enables = target.read32(RCC_APBENR1)
    target.write32(RCC_APBENR1, enables | RCC_APBENR1_DBGEN)
    target.write32(DBGMCU_CR, 0)
    if target.read32(DBGMCU_CR) != 0:
        raise CheckFailed('could not clear the debug-in-Stop flag')
    target.write32(RCC_APBENR1, enables)


def check_firmware_starts(target):
    """The firmware enables the ADC as soon as it starts; a blank or crashed
    MCU never does. Then look at what the ADC reads from the microphone
    amplifier: stuck at either end of its range means that stage is not
    working (the firmware keeps converting, so the register is fresh)."""
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if target.read32(ADC_CR) & ADC_CR_ADEN:
            break
        time.sleep(0.05)
    else:
        raise CheckFailed('firmware did not start')
    time.sleep(1.0)                     # let the amplifier settle after power-up
    readings = [target.read32(ADC_DR) & 0xFFF for _ in range(20)]
    if max(readings) < 40:
        raise CheckFailed('microphone amplifier reads 0 V: check MK1, U2 and their joints')
    if min(readings) > 4055:
        raise CheckFailed('microphone amplifier reads the supply voltage: check U2, R7, R8, C6')


def check_led_pins_high(target):
    """The test firmware drives every LED pin high. A pin that still reads
    low is held down by something stronger than the MCU: a short to ground."""
    stuck = [f'{led} ({"PA" if port == GPIOA_IDR else "PB"}{pin}, MCU pin {package_pin})'
             for led, _, port, pin, package_pin in LEDS
             if not (target.read32(port) >> pin) & 1]
    if stuck:
        raise CheckFailed('LED pin driven high but reads low, shorted to ground? ' + ', '.join(stuck))


def prepare_for_flash(target):
    """pyocd runs its flash routine in whatever state the MCU is in. Running
    firmware has the clock at 32 kHz and interrupts on, which makes the
    routine time out, so reset first and make sure the fast clock is in use."""
    target.reset_and_halt()
    cfgr, cr = target.read32(RCC_CFGR), target.read32(RCC_CR)
    ATTEMPT_LOG.lines.append(
        f'PREPARE after reset: pc={target.read_core_register("pc"):#010x} '
        f'RCC_CFGR={cfgr:#x} RCC_CR={cr:#x}')
    target.write32(NVIC_ICER, 0xFFFFFFFF)
    target.write32(SCB_SCR, 0)
    if (cfgr >> 3) & 7 != 0:
        # The reset did not take: switch to HSI by hand.
        target.write32(RCC_CR, cr | RCC_CR_HSION)
        deadline = time.monotonic() + 2.0
        while not target.read32(RCC_CR) & RCC_CR_HSIRDY:
            if time.monotonic() > deadline:
                raise CheckFailed('fast clock did not start')
        target.write32(RCC_CFGR, cfgr & ~7)
        while (target.read32(RCC_CFGR) >> 3) & 7 != 0:
            if time.monotonic() > deadline:
                raise CheckFailed('could not switch to the fast clock')
        ATTEMPT_LOG.lines.append('PREPARE switched to HSI by hand')


def program_board(session, image_path, image, test=False):
    target = session.target
    say('  contact check ...')
    check_contact(target)
    say('  programming ...')
    prepare_for_flash(target)
    FileProgrammer(session, progress=lambda fraction: None).program(
        image_path, base_address=FLASH_BASE)
    say('  verifying ...')
    target.reset_and_halt()
    verify_flash(target, image)
    say('  starting firmware ...')
    target.reset()
    if test:
        # The test firmware does nothing but drive the LED pins, so those
        # reading high is also the sign that it started.
        time.sleep(0.2)
        say('  checking LED pins ...')
        check_led_pins_high(target)
    else:
        check_firmware_starts(target)
    clear_debug_stop(target)


def diagnose(probe_id):
    """Print what the probe sees on the wires, once a second, below pyocd's
    target handling. Needs no firmware image and never writes to the MCU."""
    pins_t = DebugProbe.ProtocolPin
    speeds = (1_000_000, 200_000, 50_000, 10_000)

    # The session is only a holder for the probe; it is never opened, so
    # pyocd does not try to talk to a target.
    session = ConnectHelper.session_with_chosen_probe(
        blocking=False, return_first=True, unique_id=probe_id, target_override=TARGET)
    if session is None:
        raise CheckFailed('no debug probe found on USB')
    probe = session.probe
    probe.open()
    say(f'{BOLD}Probe: {probe.description}, serial {probe.unique_id}')
    say('Each line: idle wire levels with the probe not driving, then one ID read per SWD clock.')
    say('A PY32F002B answers with ID 0x0bc11477. Ctrl-C to stop.\n')
    try:
        while True:
            try:
                pins = probe.read_pins(DebugProbe.PinGroup.PROTOCOL_PINS, pins_t.ALL_PINS)
                levels = 'SWDIO=%d SWCLK=%d' % (bool(pins & pins_t.SWDIO_TMS), bool(pins & pins_t.SWCLK_TCK))
                swdio_high = bool(pins & pins_t.SWDIO_TMS)
            except Exception as error:
                levels, swdio_high = f'pins unreadable ({error})', None

            probe.connect(DebugProbe.Protocol.SWD)
            results = [raw_idcode(probe, hz) for hz in speeds]
            probe.disconnect()

            cells = []
            for hz, (value, error) in zip(speeds, results):
                label = f'{hz // 1000}k'
                if value is None:
                    cells.append(f'{label}: {RED}{error}{RESET}')
                elif value == DPIDR_PY32F002B:
                    cells.append(f'{label}: {GREEN}ok{RESET}')
                else:
                    cells.append(f'{label}: {YELLOW}wrong id {value:#010x}{RESET}')

            good = [value == DPIDR_PY32F002B for value, _ in results]
            if all(good):
                verdict = f'{GREEN}MCU answers at every speed: wiring and power are fine'
            elif any(good):
                verdict = f'{YELLOW}answers only at some speeds: marginal contact or long wires'
            elif any(value is not None for value, _ in results) or \
                    any(error and 'No ACK' not in error for _, error in results):
                verdict = f'{YELLOW}something answers, but garbled: poor contact on SWDIO, SWCLK or GND'
            elif swdio_high:
                verdict = (f'{RED}no answer, but SWDIO is pulled high, so the board looks powered: '
                           'suspect SWCLK or GND contact')
            else:
                verdict = (f'{RED}no answer and SWDIO is low or floating: board not powered, '
                           'or SWDIO/GND not touching')
            say(f'{time.strftime("%H:%M:%S")}  {levels}  |  {"  ".join(cells)}')
            say(f'          {verdict}')
            time.sleep(1.0)
    finally:
        try:
            probe.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('image', nargs='?', help='firmware .bin, for example build/snowflake.bin')
    parser.add_argument('--test', action='store_true',
                        help='the image is the LED test firmware (build/test.bin): also check '
                             'the LED pins and say what to look for')
    parser.add_argument('--diagnose', action='store_true',
                        help='show what the probe sees on the SWD wires; writes nothing')
    parser.add_argument('--probe', help='probe serial number, if several are attached')
    parser.add_argument('--no-sound', action='store_true')
    parser.add_argument('--debug-log', metavar='FILE',
                        help="write pyocd's full log of each distinct failed connection attempt")
    parser.add_argument('--once', action='store_true', help='stop after one good board')
    args = parser.parse_args()

    logging.getLogger('pyocd').setLevel(logging.CRITICAL)
    if args.diagnose:
        return diagnose(args.probe)
    if not args.image or not args.image.endswith('.bin'):
        parser.error('the image must be a raw .bin file')
    with open(args.image, 'rb') as f:
        image = f.read()
    sound = not args.no_sound
    debug_log = open(args.debug_log, 'w') if args.debug_log else None
    if debug_log:
        pyocd_log = logging.getLogger('pyocd')
        pyocd_log.setLevel(logging.DEBUG)
        pyocd_log.propagate = False
        pyocd_log.addHandler(ATTEMPT_LOG)
    done = 0

    say(f'{BOLD}{args.image}: {len(image)} bytes')
    if args.test:
        say('TEST FIRMWARE: all 18 LEDs on at full brightness.', YELLOW)
        say('It draws about 10 mA all the time. Program the real firmware afterwards.', YELLOW)
    while True:
        say(f'\n{BOLD}Press the probe onto the board and hold it.')
        waiting_since = time.monotonic()
        tries = 0
        last_logged = None
        while True:
            # Normally connect with reset held, which works whatever the
            # firmware is doing. If that fails, try a plain connect-and-halt.
            attempt_log = []
            for mode in ('under-reset', 'halt'):
                session, reason = open_session(args.probe, mode)
                attempt_log += [f'MODE    {mode}'] + ATTEMPT_LOG.lines
                if session is not None:
                    break
            if session is not None:
                break
            tries += 1
            if debug_log and attempt_log != last_logged:
                # Only log an attempt when it went differently from the last.
                last_logged = attempt_log
                debug_log.write(f'--- {time.strftime("%H:%M:%S")} try {tries}\n')
                debug_log.write('\n'.join(last_logged) + '\n')
                debug_log.flush()
            if 'WAIT ACK' in reason:
                reason = ('MCU found but not answering: power it up with the probe '
                          'already on')
            elif 'Access denied' in reason:
                reason = 'another program is using the debug probe'
            status(f'  {SPINNER[tries % len(SPINNER)]} looking for a board: try {tries}, '
                   f'{time.monotonic() - waiting_since:.0f} s, probe says: {reason.split(";")[0]}')
            time.sleep(0.2)
        status('')

        say(f'Board found (connected with {mode}). KEEP HOLDING.', YELLOW)
        started = time.monotonic()
        try:
            program_board(session, args.image, image, args.test)
        except Exception as error:
            reason = str(error) if isinstance(error, CheckFailed) else \
                f'lost contact or SWD error ({type(error).__name__}: {error})'
            if debug_log:
                debug_log.write(f'--- {time.strftime("%H:%M:%S")} FAILED after connect: {reason}\n')
                debug_log.write('\n'.join(ATTEMPT_LOG.lines) + '\n')
                debug_log.flush()
            say(f'{BOLD}FAILED: {reason}', RED)
            say('Lift the probe, then press it on again to retry.', RED)
            play('Basso', sound)
            ok = False
        else:
            done += 1
            say(f'{BOLD}DONE in {time.monotonic() - started:.1f} s. LET GO.   '
                f'(boards programmed: {done})', GREEN)
            play('Glass', sound)
            ok = True
            if args.test:
                say('All 18 LEDs should now be lit, three on each arm.')
                say('The MCU drives every LED pin high, so for an LED that stays dark check '
                    'the LED (fitted the right way round?), its resistor and the joints:')
                for led, position, port, pin, package_pin in LEDS:
                    say(f'  {led:<8} {position:<12} {"PA" if port == GPIOA_IDR else "PB"}{pin}, '
                        f'MCU pin {package_pin}')
        finally:
            try:
                session.close()
            except Exception:
                pass

        if ok and args.once:
            return

        # Wait until the probe has left the board, so the same board is not
        # programmed twice.
        missing = 0
        tries = 0
        while missing < 2:
            tries += 1
            status(f'  {SPINNER[tries % len(SPINNER)]} waiting for the probe to be lifted')
            time.sleep(0.3)
            missing = 0 if board_present(args.probe) else missing + 1
        status('')


if __name__ == '__main__':
    try:
        main()
    except CheckFailed as error:
        sys.exit(f'{RED}{error}{RESET}')
    except KeyboardInterrupt:
        print()
