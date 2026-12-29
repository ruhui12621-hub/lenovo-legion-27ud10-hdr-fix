"""v5: make the HDR configuration routine take the white-point-table path for HDR Auto.

At runtime address 0x2956CE the routine calls the picture-mode predicate 0x389D58
(returns 0 for picture_mode 0 because `mode - 1` underflows, 1 for modes 1-3).
When factory calibration data is present, 0 selects the panel calibration path
(native white point) and 1 selects the white point table path used by Game/Movie.
The call is retargeted to the return-one sequence at 0x29D4BC. Auto and Game
share static panel initialization. The later mode check at 0x37EA60 still
allows Game to reload its own preset while Auto keeps the panel LUT.

Returns a new runtime image (bytes starting at runtime address 0x200000)."""
CALL_SITE = 0x2956CE
RETURN_ONE = 0x29D4BC          # function entry: bytes 98 61 85 29 = movi r3,1 ; jr r9


def jal_word(addr, target):
    delta = target - addr            # signed 25-bit, stored << 1 in bits [25:1]; opcode 0xE4000000
    assert delta % 2 == 0 and -(1 << 24) <= delta < (1 << 24), hex(delta)
    return 0xE4000000 | ((delta << 1) & 0x3FFFFFF)


def apply(runtime):
    img = bytearray(runtime)
    off = CALL_SITE - 0x200000
    assert bytes(img[RETURN_ONE - 0x200000:RETURN_ONE - 0x200000 + 4]) == bytes.fromhex('98 61 85 29')
    img[off:off + 4] = jal_word(CALL_SITE, RETURN_ONE).to_bytes(4, 'big')
    return bytes(img)
