// In-memory ADL responses. Never load a display driver.
#define READER_TEST
#include "ADLMstarFullFirmwareReader.cpp"
#include <cassert>

enum class Scenario { OK, BadEdid, WrongChip, Zeros, Ones, Mismatch, Interrupted };
struct Mock {
    Scenario scenario;
    uint32_t offset = 0;
    unsigned pages = 0;
    unsigned exits = 0;
    uint8_t opcode = 0;
};

static int __stdcall fake_ddc(HCTX ctx, int adapter, int display, int, int, int n,
                              char* tx, int* length, char* rx) {
    auto& m = *static_cast<Mock*>(ctx);
    auto data = reinterpret_cast<uint8_t*>(tx);
    assert(adapter == 0 && display == 4);
    if (data[0] == 0xA0) {
        assert(*length == 128);
        uint8_t id[] = {0, 255, 255, 255, 255, 255, 255, 0, 0x30, 0xAE, 0xCE, 0x68};
        memcpy(rx, id, sizeof(id));
        int sum = 0;
        for (auto b : id) sum += b;
        rx[127] = static_cast<char>(-sum + (m.scenario == Scenario::BadEdid));
        return 0;
    }
    assert(data[0] == 0x92 && m.scenario != Scenario::BadEdid);
    switch (data[1]) {
    case 'M': return 0;
    case 0x24: ++m.exits; return 0;
    case 0x12: return 0;
    case 0x10:
        m.opcode = data[2];
        assert(m.opcode == 3 || m.opcode == 0x9F);
        if (m.opcode == 3) {
            assert(n == 6);
            m.offset = (data[3] << 16) | (data[4] << 8) | data[5];
        }
        return 0;
    case 0x11:
        if (m.opcode == 0x9F) {
            assert(*length == 3);
            memcpy(rx, "\xC2\x20\x17", 3);
            if (m.scenario == Scenario::WrongChip) rx[0] = 0;
            return 0;
        }
        assert(*length == 256 && m.offset == (m.pages * 256) % FLASH_SIZE);
        ++m.pages;
        memset(rx, m.scenario == Scenario::Zeros ? 0 : m.scenario == Scenario::Ones ?
                   255 : (m.offset >> 8) & 255, 256);
        if (m.pages > FLASH_SIZE / 256) {
            if (m.scenario == Scenario::Interrupted) return 1;
            if (m.scenario == Scenario::Mismatch) rx[0] ^= 1;
        }
        return 0;
    default: assert(false); return 1;
    }
}

int main(int argc, char** argv) {
    if (argc != 2) return 1;
    for (auto scenario : {Scenario::OK, Scenario::BadEdid, Scenario::WrongChip,
                          Scenario::Zeros, Scenario::Ones, Scenario::Mismatch, Scenario::Interrupted}) {
        Mock m{scenario};
        auto bin = std::filesystem::path(argv[1]) / (std::to_string(int(scenario)) + ".bin");
        auto part = bin;
        part += L".partial";
        const bool ok = capture(fake_ddc, &m, part, bin);
        assert(ok == (scenario == Scenario::OK));
        assert(m.exits == (scenario != Scenario::BadEdid));
        assert(std::filesystem::exists(bin) == ok);
        assert(std::filesystem::exists(part) == (!ok && m.pages > 0));
        if (ok) assert(std::filesystem::file_size(bin) == FLASH_SIZE);
    }
    std::cout << "Reader mock tests passed.\n";
}
