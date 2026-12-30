"""AEON fixtures distilled from the OLED panel and HDR experiments."""

import struct

import aeondis
from aeonemu import CPU, RET_MAGIC


FLASH_BASE = 0x200000
IMAGE = None


def decode(address):
    return aeondis.decode(IMAGE, address - FLASH_BASE, address)


def install_bus_trace(cpu, panel_bus_enabled):
    cpu.call(0x380DA3, sp=0x57FE00, limit=200)
    assert cpu.lw(0x55018C) == 0x38142E

    panel_state = 0x571000
    cpu.sw(0x48423C, panel_state)
    cpu.sb(panel_state + 0x8A8, 0x40 if panel_bus_enabled else 0)
    bytes_on_bus = []
    starts_and_stops = []

    def hook(address, action):
        def dispatch(c):
            action(c)
            c.r[3] = 1
            c.pc = c.r[9]

        cpu.stubs[address] = dispatch

    hook(0x3DB36C, lambda c: None)
    hook(0x3E2A8A, lambda c: None)
    hook(0x3501CF, lambda c: starts_and_stops.append('start'))
    hook(0x34FFF8, lambda c: bytes_on_bus.append(c.r[3] & 255))
    hook(0x350120, lambda c: starts_and_stops.append('stop'))
    return hook, bytes_on_bus, starts_and_stops


def return_value(value):
    def invoke(c):
        c.r[3] = value
        c.pc = c.r[9]

    return invoke


SETTINGS = 0x570000
STACK = 0x57FE00


def fixture(picture_mode, hdr_input):
    cpu = CPU(IMAGE, base=FLASH_BASE, size=0x380000)
    cpu.stubs.clear()
    _, wire_bytes, edges = install_bus_trace(cpu, True)
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, picture_mode)
    cpu.sh(0x48ADC0, hdr_input)
    cpu.stubs[0x34F340] = return_value(0)
    cpu.stubs[0x294A65] = return_value(0)
    cpu.stubs[0x3805AF] = return_value(128)
    return cpu, wire_bytes, edges


def test_panel_profiles():
    # Exercise the firmware's luminance-profile setter, then its brightness
    # setter. The order of these independent calls is chosen by the harness.
    for name, preset, hdr, profile, gain in (
        ('HDR Photo', 1, 1, 0, 1023),
        ('TB400', 4, 1, 1, 1023),
        ('SDR', 5, 0, 2, 514),
        ('HDR Photo with HDR input flag cleared', 1, 0, 2, 514),
    ):
        cpu, wire_bytes, edges = fixture(preset, hdr)
        cpu.call(0x380CF6, 0, sp=STACK, limit=350)
        cpu.call(0x341E71, 50, sp=STACK, limit=500)
        expected = [0x60, 0, 0x1E, 0, profile, 0x60, 0, 0x5E, gain >> 8, gain & 255]
        assert wire_bytes == expected, (name, wire_bytes)
        assert edges == ['start', 'stop', 'start', 'stop']
        print(f'{name}: luminance profile {profile}, gain {gain} | {bytes(wire_bytes).hex(" ")}')


def test_independent_power_preference():
    cpu, wire_bytes, _ = fixture(1, 1)
    cpu.sb(SETTINGS + 0x127, 1)
    cpu.sb(0x48D98B, 1)
    cpu.call(0x38AA6A, sp=STACK, limit=280)
    assert cpu.lb(SETTINGS + 0x9D) == 1
    assert cpu.lh(0x48ADC0) & 1 == 1
    assert cpu.lb(SETTINGS + 0x127) == 2
    assert wire_bytes == [0x60, 0, 0xA0, 0, 2]
    print(f'Low-power preference transition, same HDR preset and input flag | {bytes(wire_bytes).hex(" ")}')


def test_same_preset_reset_to_panel():
    cpu, wire_bytes, edges = fixture(1, 1)
    cpu.mem.extend(bytes(0x300000))
    for address, result in ((0x384775, 1), (0x296074, 1), (0x359559, 0), (0x36A03A, 0)):
        cpu.stubs[address] = return_value(result)
    cpu.sb(0x484230, 9)
    cpu.r[1] = STACK
    cpu.r[6] = 0xEF
    cpu.pc = 0x393869
    targets = {0x38E8E2, 0x38DD99, 0x341E71, 0x38142E}
    visited = []
    for _ in range(30000):
        if cpu.pc in targets:
            visited.append(cpu.pc)
        cpu.step()
        if edges == ['start', 'stop']:
            break
    assert visited == [0x38E8E2, 0x38DD99, 0x341E71, 0x38142E]
    assert cpu.lb(SETTINGS + 0x9D) == 1
    assert cpu.lh(0x48ADC0) & 1
    assert wire_bytes == [0x60, 0, 0x5E, 3, 255]
    print('Same-preset VCP 0xEF/0x09 with 0x36A03A forced to 0 | ' + ' -> '.join(hex(address) for address in visited)
          + ' | first complete panel transaction ' + bytes(wire_bytes).hex(' '))


TICK = 0x397165
TICK_COUNTDOWN = 0x2270FC
SECOND_PENDING = 0x48AD6F
DISPLAY_UPDATE = 0x3814E7
HDR_INPUT = 0x48ADC0
GAIN = 0x48418A
SECONDS = 0x48418E
RAMP_ACTIVE = 0x484195


def start_from_hdr_input_branch(cpu):
    # Enter the original HDR input configuration branch with the condition
    # for initializing the gain fulfilled. Stop before unrelated video setup.
    cpu.sb(0x485FF2, 0)
    cpu.r[1] = STACK
    cpu.r[14] = 0
    cpu.r[15] = 1
    cpu.pc = 0x37D2BA
    for _ in range(100):
        if cpu.pc == 0x37D2F2:
            break
        cpu.step()
    assert cpu.pc == 0x37D2F2
    assert cpu.lh(GAIN) == 255
    assert cpu.lh(SECONDS) == 0 and cpu.lb(RAMP_ACTIVE) == 0


def display_fixture(preset=1):
    cpu, wire, edges = fixture(preset, 1)
    # Hold unrelated input periodic updates and hardware status steady.
    cpu.stubs[0x2F6496] = return_value(0)
    cpu.sb(0x571934, 1)
    cpu.sb(0x48DADE, 1)
    start_from_hdr_input_branch(cpu)
    return cpu, wire, edges


def run_millisecond_tick(cpu):
    cpu.call(TICK, sp=STACK, limit=1300)


def run_sampled_second(cpu):
    # Move to the last millisecond of the next interval, then let the
    # real interrupt and display handler raise and consume the second flag.
    cpu.sh(TICK_COUNTDOWN, 1)
    run_millisecond_tick(cpu)
    assert cpu.lb(SECOND_PENDING) == 1 and cpu.lh(TICK_COUNTDOWN) == 1000
    for event in range(0x48AD68, SECOND_PENDING):
        cpu.sb(event, 0)
    cpu.call(DISPLAY_UPDATE, sp=STACK, limit=1600)
    assert cpu.lb(SECOND_PENDING) == 0


def test_tick_period():
    cpu, _, _ = display_fixture()
    cpu.call(0x3A1BEE, sp=STACK, limit=100)
    assert cpu.lw(0x26D1F4) == 60_000_000
    assert cpu.spr[0x5000] == 0x6000EA60
    cpu.sb(SECOND_PENDING, 0)
    cpu.sh(TICK_COUNTDOWN, 1000)
    for _ in range(999):
        run_millisecond_tick(cpu)
        assert cpu.lb(SECOND_PENDING) == 0
    run_millisecond_tick(cpu)
    assert cpu.lb(SECOND_PENDING) == 1
    assert cpu.lh(TICK_COUNTDOWN) == 1000
    print('The real tick callback requests a brightness update after 1,000 ms ticks')


def gain_word(wire):
    if not wire:
        return None
    assert wire[:3] == [0x60, 0, 0x5E] and len(wire) == 5
    return (wire[3] << 8) | wire[4]


def test_guards():
    for preset, hdr_flag in ((1, 0), (5, 1)):
        cpu, wire, _ = display_fixture(preset)
        cpu.sh(HDR_INPUT, hdr_flag)
        cpu.sh(SECONDS, 2400)
        run_sampled_second(cpu)
        assert not wire
        assert cpu.lh(GAIN) == 255 and cpu.lh(SECONDS) == 2400
    print('The task requires HDR input and a non-SDR preset. '
          'The counter keeps its existing value when the gate is closed.')


MILLISECOND_TICK = 0x397165
LOAD_PARAMETERS = 0x3813A9
DISPATCHER = 0x3DD3C4
EL_SENSING = 0x3DCBB2
OFF_SENSING = 0x3DD06F
MODE = 0x55014D
EL_STAGE = 0x550165
OFF_STAGE = 0x550164
EL_PREVIOUS = 0x55016C
OFF_PREVIOUS = 0x55016D
EL_TIMESTAMPS = 0x28E138
OFF_TIMESTAMPS = 0x28E090
MAINTENANCE_TICKS = 0x550150
ELAPSED_MS = 0x48424C
ELAPSED_SECONDS = 0x484248
ELAPSED_TENTHS = 0x484260
TENTH_REMAINDER = 0x484264
PARAMETERS = 0x578D70


def setup():
    cpu, wire, edges = fixture(1, 1)
    cpu.call(LOAD_PARAMETERS, sp=STACK, limit=300)
    expect = {0x34: 370_000, 0x58: 380_050, 0x6C: 450,
              0x70: 100, 0x74: 1000, 0x78: 1_200_000}
    assert {offset: cpu.lw(PARAMETERS + offset) for offset in expect} == expect
    return cpu, wire, edges


def test_idle_hdr():
    # Each sample is an independent snapshot of continuous HDR with no
    # maintenance event. Run the firmware tick crossing the sample boundary.
    for minutes in (25, 30, 35, 40, 45):
        cpu, wire, edges = setup()
        elapsed = minutes * 60_000
        before = elapsed - 1
        cpu.sw(ELAPSED_MS, before)
        cpu.sw(ELAPSED_SECONDS, before // 1000)
        cpu.sw(ELAPSED_TENTHS, before // 100)
        cpu.sb(TENTH_REMAINDER, before % 100)
        cpu.sb(MODE, 0)
        cpu.sb(0x55016A, 0)
        for counter in range(MAINTENANCE_TICKS, MAINTENANCE_TICKS + 20, 4):
            cpu.sw(counter, before)
        cpu.call(MILLISECOND_TICK, sp=STACK, limit=500)
        assert cpu.lw(ELAPSED_MS) == elapsed
        assert cpu.lw(ELAPSED_SECONDS) == minutes * 60
        assert cpu.lw(ELAPSED_TENTHS) == elapsed // 100
        assert cpu.lw(MAINTENANCE_TICKS) == elapsed
        cpu.call(DISPATCHER, sp=STACK, limit=350)
        assert cpu.lb(MODE) == cpu.lb(EL_STAGE) == cpu.lb(OFF_STAGE) == 0
        assert cpu.lh(0x48ADC0) & 1
        assert not wire and not edges
        print(f'Idle HDR at {minutes}m: maintenance idle, no panel transactions')


def test_temperature_waits():
    states = (
        ('EL pre-OFF', EL_SENSING, EL_STAGE, EL_PREVIOUS, EL_TIMESTAMPS, 7),
        ('EL pre-sensing', EL_SENSING, EL_STAGE, EL_PREVIOUS, EL_TIMESTAMPS, 18),
        ('OFF pre-sensing', OFF_SENSING, OFF_STAGE, OFF_PREVIOUS, OFF_TIMESTAMPS, 3),
    )
    for label, handler, current, previous, starts, stage in states:
        for elapsed, temp_raw, samples, advance in (
            (450, 480, 1, True),
            (450, 2000, 1, False),
            (1_199_700, 2000, 1, False),
            (1_200_000, 2000, 0, False),
            (1_200_150, 2000, 1, True),
        ):
            cpu, wire, edges = setup()
            reads = []
            started = 321
            cpu.sb(current, stage)
            cpu.sb(previous, stage)
            cpu.sw(starts + stage * 12 + 4, started)
            cpu.sw(MAINTENANCE_TICKS, started + elapsed)
            cpu.sb(0x55019B, 0)

            def read_register(c):
                reads.append(c.r[3])
                c.sh(c.r[4], temp_raw)
                c.r[3] = 1
                c.pc = c.r[9]

            cpu.stubs[cpu.lw(0x550188)] = read_register
            cpu.call(handler, sp=STACK, limit=500)
            actual_stage = cpu.lb(current)
            assert reads == [8] * samples, (label, reads)
            assert actual_stage == stage + advance, (label, actual_stage)
            assert not wire and not edges
            print(f'{label} at {elapsed:>7} ms, temp raw={temp_raw:>4}: '
                  f'reads={len(reads)}, stage {stage}->{actual_stage}')


def apply_same_profile_reset(cpu, wire, edges):
    cpu.mem.extend(bytes(0x300000))
    # Force availability at 0x36A03A and model input status and hardware operations.
    # This isolates reapply and panel writes. See verify_vcp_gates.py for admission.
    for address, result in (
        (0x384775, 1), (0x296074, 1), (0x359559, 0), (0x36A03A, 0),
        (0x347AFF, 0), (0x347AF3, 0), (0x29D246, 0),
    ):
        cpu.stubs[address] = return_value(result)
    cpu.sb(0x484230, 9)
    cpu.r[1] = STACK
    cpu.r[6] = 0xEF
    cpu.pc = 0x393869
    for _ in range(150_000):
        if cpu.pc == 0x39401A:
            break
        cpu.step()
    assert cpu.pc == 0x39401A
    assert edges == ['start', 'stop'] and gain_word(wire) == 1023
    assert cpu.lb(SETTINGS + 0x9D) == 1 and cpu.lh(HDR_INPUT) & 1
    assert cpu.lb(0x48ADDF) & 1

    # Replay the deferred settings save with an in-memory EEPROM.
    eeprom = bytearray(65536)

    def write_settings(c):
        device, start, source, count = c.r[3:7]
        assert device == 0xA0
        eeprom[start:start + count] = bytes(c.lb(source + i) for i in range(count))
        c.r[3] = 1
        c.pc = c.r[9]

    def read_settings(c):
        device, start, dest, count = c.r[3:7]
        assert device == 0xA0
        for index, value in enumerate(eeprom[start:start + count]):
            c.sb(dest + index, value)
        c.r[3] = 1
        c.pc = c.r[9]

    cpu.stubs[0x3488A1] = return_value(0)
    cpu.stubs[0x350582] = write_settings
    cpu.stubs[0x3506EA] = read_settings
    cpu.call(0x368B60, 0, sp=STACK, limit=25_000)
    assert (cpu.lb(0x48ADDF) & 1) == 0
    assert edges == ['start', 'stop'] and gain_word(wire) == 1023


def test_after_completed_ramp():
    cpu, wire, edges = display_fixture()
    # Resume one step before the previously reproduced end of the ramp.
    cpu.sh(GAIN, 145)
    cpu.sh(SECONDS, 110)
    cpu.sb(RAMP_ACTIVE, 1)
    run_sampled_second(cpu)
    assert gain_word(wire) == 578
    wire.clear()
    edges.clear()
    run_sampled_second(cpu)
    assert not wire
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (144, 0, 0)
    apply_same_profile_reset(cpu, wire, edges)
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (144, 0, 0)
    wire.clear()
    edges.clear()
    for _ in range(2700):
        run_sampled_second(cpu)
        assert not wire and not edges
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (144, 0, 0)
    print('After the ramp ends, one reset writes 1023. No dimming writes for the next 45 simulated minutes.')


def test_during_ramp():
    cpu, wire, edges = display_fixture()
    cpu.sh(SECONDS, 2400)
    run_sampled_second(cpu)
    assert gain_word(wire) == 1019
    wire.clear()
    edges.clear()
    apply_same_profile_reset(cpu, wire, edges)
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (254, 1, 1)
    wire.clear()
    edges.clear()
    run_sampled_second(cpu)
    assert gain_word(wire) == 1015
    print('During the ramp, reset writes 1023, then the next scheduled second writes 1015.')


def test_before_ramp():
    cpu, wire, edges = display_fixture()
    cpu.sh(SECONDS, 2399)
    apply_same_profile_reset(cpu, wire, edges)
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (255, 2399, 0)
    wire.clear()
    edges.clear()
    run_sampled_second(cpu)
    assert not wire and not edges
    run_sampled_second(cpu)
    assert gain_word(wire) == 1019
    print('Immediately before the threshold, reset writes 1023. Dimming starts on the original schedule.')


def test_thirty_minute_refresh_schedule():
    cpu, wire, edges = display_fixture()
    apply_same_profile_reset(cpu, wire, edges)
    print('00:00 app refresh writes 1023')
    last_gain = 1023
    dimming_writes = 0
    for second in range(1, 3601):
        wire.clear()
        edges.clear()
        run_sampled_second(cpu)
        written_gain = gain_word(wire)
        if written_gain is not None:
            assert 2401 <= second <= 2511, (second, written_gain)
            assert written_gain < last_gain
            dimming_writes += 1
            last_gain = written_gain
        if second in (1800, 2400, 2401, 2511, 2700, 3599, 3600):
            print(f'{second // 60:02}:{second % 60:02} panel write={written_gain}, '
                  f'latched panel gain={last_gain}, scaler counter={cpu.lh(SECONDS)}')
        if second in (1800, 3600):
            assert not wire and not edges
            before = (cpu.lh(SECONDS), cpu.lh(GAIN), cpu.lb(RAMP_ACTIVE))
            apply_same_profile_reset(cpu, wire, edges)
            after = (cpu.lh(SECONDS), cpu.lh(GAIN), cpu.lb(RAMP_ACTIVE))
            assert before == after
            last_gain = gain_word(wire)
            print(f'{second // 60:02}:{second % 60:02} app refresh writes {last_gain}, '
                  f'scaler counter before/after={before[0]}/{after[0]}')
    assert dimming_writes == 111 and last_gain == 1023


def return_double(cpu, value):
    cpu.r[3], cpu.r[4] = struct.unpack('<II', struct.pack('<d', value))
    cpu.pc = cpu.r[9]


def replay_hdr_configuration(cpu, enabled):
    # Supply an HDMI receiver result and panel luminance without simulating
    # the PHY, unrelated color-matrix programming, or floating-point runtime.
    def reported_panel_luminance(c):
        return_double(c, 1000.0)

    def signed_int_to_double(c):
        integer = struct.unpack('<i', struct.pack('<I', c.r[3]))[0]
        return_double(c, float(integer))

    def double_to_int(c):
        value = struct.unpack('<d', struct.pack('<II', c.r[3], c.r[4]))[0]
        c.r[3] = int(value) & 0xFFFFFFFF
        c.pc = c.r[9]

    cpu.stubs.update({
        0x296074: return_value(int(enabled)),
        0x3A8514: return_value(int(not enabled)),
        0x347C74: return_value(0),
        0x350ECA: return_value(0),
        0x29532C: reported_panel_luminance,
        0x3E7C53: double_to_int,
        0x3E9EE8: signed_int_to_double,
        0x3AAECA: return_value(0),
    })
    cpu.r[1] = STACK
    cpu.r[3] = 0
    cpu.r[4] = int(enabled)
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x295284
    calls = []
    for _ in range(12000):
        if cpu.pc in (0x37D2F2, RET_MAGIC):
            break
        caller = cpu.pc
        instruction = decode(caller)
        if instruction and instruction['mnem'] in ('b.jal', 'b.jalr'):
            calls.append((hex(caller), instruction['ops']))
        cpu.step()
    assert cpu.pc == 0x37D2F2, (hex(cpu.pc), calls[-12:])


def test_hdr_configuration():
    cpu, wire, edges = display_fixture()
    cpu.sh(SECONDS, 1800)
    apply_same_profile_reset(cpu, wire, edges)
    assert cpu.lh(SECONDS) == 1800
    wire.clear()
    edges.clear()
    replay_hdr_configuration(cpu, True)
    assert (cpu.lh(GAIN), cpu.lh(SECONDS), cpu.lb(RAMP_ACTIVE)) == (255, 0, 0)
    for _ in range(601):
        run_sampled_second(cpu)
        assert not wire and not edges
    assert cpu.lh(SECONDS) == 601
    print('The HDR input configuration routine clears 1800 counted seconds. '
          'The original 40:01 point passes without a dimming write.')


def test_brightness_command():
    # Force acceptance to isolate the write. verify_vcp_gates.py checks the real HDR rejection.
    cpu, wire, edges = display_fixture()
    cpu.sh(SECONDS, 2400)
    cpu.r[15] = 0x480000
    cpu.sb(0x484225, 0)
    cpu.sb(0x484230, 50)
    cpu.stubs[0x36A03A] = return_value(0)
    cpu.r[1] = STACK
    cpu.pc = 0x3947D6
    for _ in range(1800):
        if cpu.pc == 0x39395B:
            break
        cpu.step()
    assert cpu.pc == 0x39395B and gain_word(wire) == 1023
    assert cpu.lh(SECONDS) == 2400
    wire.clear()
    edges.clear()
    run_sampled_second(cpu)
    assert gain_word(wire) == 1019
    print('Forced 0x36A03A=0 for VCP 10. Full panel gain restored. Timer unchanged.')
