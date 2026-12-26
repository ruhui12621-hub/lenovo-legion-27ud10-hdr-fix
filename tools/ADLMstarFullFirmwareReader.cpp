#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <streambuf>
#include <string>
#include <vector>
using HCTX=void*;
using ALLOC=void*(__stdcall*)(int);
using CREATE=int(__stdcall*)(ALLOC,int,HCTX*);
using DESTROY=int(__stdcall*)(HCTX);
using DDC=int(__stdcall*)(HCTX,int,int,int,int,int,char*,int*,char*);
static void* __stdcall A(int n){return n>0?std::malloc((size_t)n):nullptr;}
struct Tee:std::streambuf{std::streambuf*a,*b;Tee(std::streambuf*x,std::streambuf*y):a(x),b(y){} int overflow(int c)override{if(c==traits_type::eof())return c;return a->sputc((char)c)==c&&b->sputc((char)c)==c?c:traits_type::eof();}std::streamsize xsputn(const char*p,std::streamsize n)override{auto x=a->sputn(p,n),y=b->sputn(p,n);return x<y?x:y;}int sync()override{return a->pubsync()==0&&b->pubsync()==0?0:-1;}};
static std::string hx(const uint8_t*p,size_t n){std::ostringstream s;for(size_t i=0;i<n;i++)s<<std::uppercase<<std::hex<<std::setw(2)<<std::setfill('0')<<(unsigned)p[i]<<(i+1==n?"":" ");return s.str();}
class Hash{BCRYPT_ALG_HANDLE a{};BCRYPT_HASH_HANDLE h{};std::vector<UCHAR> obj;public:bool init(){DWORD n=0,g=0;if(BCryptOpenAlgorithmProvider(&a,BCRYPT_SHA256_ALGORITHM,nullptr,0)<0)return false;if(BCryptGetProperty(a,BCRYPT_OBJECT_LENGTH,(PUCHAR)&n,sizeof(n),&g,0)<0)return false;obj.resize(n);return BCryptCreateHash(a,&h,obj.data(),n,nullptr,0,0)>=0;}bool add(const uint8_t*p,size_t n){return BCryptHashData(h,(PUCHAR)p,(ULONG)n,0)>=0;}std::string finish(){UCHAR d[32];if(BCryptFinishHash(h,d,32,0)<0)return {};std::ostringstream s;for(auto b:d)s<<std::uppercase<<std::hex<<std::setw(2)<<std::setfill('0')<<(unsigned)b;return s.str();}~Hash(){if(h)BCryptDestroyHash(h);if(a)BCryptCloseAlgorithmProvider(a,0);}};
class Link{DDC d;HCTX c;bool tx(const std::vector<uint8_t>&v){std::vector<char>b(v.begin(),v.end());int n=0;int r=d(c,0,4,0,0,(int)b.size(),b.data(),&n,nullptr);return r==0;}bool rx(uint8_t*out){uint8_t b[256]{};char cmd[2]={(char)0x92,(char)0x11};int n=256;int r=d(c,0,4,0x10,0,2,cmd,&n,(char*)b);if(r||n!=256)return false;memcpy(out,b,256);return true;}public:Link(DDC f,HCTX x):d(f),c(x){}bool handshake(){return tx({0x92,'M','S','T','A','R'});}bool jedec(uint8_t*out){if(!tx({0x92,0x10,0x9F}))return false;uint8_t b[256]{};char cmd[2]={(char)0x92,(char)0x11};int n=3;int r=d(c,0,4,0x10,0,2,cmd,&n,(char*)b);bool e=tx({0x92,0x12});if(r||n!=3||!e)return false;memcpy(out,b,3);return true;}bool read(uint32_t a,uint8_t*out){if(a>=0x800000||(a&255))return false;std::vector<uint8_t>v={0x92,0x10,0x03,(uint8_t)(a>>16),(uint8_t)(a>>8),(uint8_t)a};if(!tx(v))return false;bool r=rx(out);bool e=tx({0x92,0x12});return r&&e;}bool exit(){return tx({0x92,0x24});}};
static constexpr uint32_t FLASH_SIZE = 8 * 1024 * 1024;
static constexpr uint32_t PROGRESS_INTERVAL = 64 * 1024;

static void report_progress(int pass, uint32_t bytes_read, ULONGLONG start) {
    std::cout << "Pass " << pass << ": " << bytes_read / PROGRESS_INTERVAL << '/'
              << FLASH_SIZE / PROGRESS_INTERVAL << " blocks of 64KiB ("
              << bytes_read * 100 / FLASH_SIZE << "%), elapsed "
              << (GetTickCount64() - start) / 1000 << 's' << std::endl;
}

static bool target_edid(DDC ddc, HCTX ctx) {
    char request[] = {static_cast<char>(0xA0), 0};
    uint8_t edid[128]{};
    int size = sizeof(edid);
    const int rc = ddc(ctx, 0, 4, 0x10, 0, sizeof(request), request, &size,
                       reinterpret_cast<char*>(edid));
    constexpr uint8_t id[] = {0, 255, 255, 255, 255, 255, 255, 0, 0x30, 0xAE, 0xCE, 0x68};
    if (rc || size != sizeof(edid) || std::memcmp(id, edid, sizeof(id))) return false;
    unsigned sum = 0;
    for (auto b : edid) sum += b;
    return (sum & 255) == 0;
}

static bool read_backup(Link& link, const std::filesystem::path& part,
                        const std::filesystem::path& bin) {
    if (std::filesystem::exists(part) || std::filesystem::exists(bin)) {
        std::cout << "Output already exists. No file replaced.\n";
        return false;
    }
    std::ofstream out(part, std::ios::binary);
    Hash first;
    if (!out || !first.init()) return false;
    bool all_zero = true, all_ff = true;
    uint8_t block[256];
    auto start = GetTickCount64();
    for (uint32_t a = 0; a < FLASH_SIZE; a += sizeof(block)) {
        if (!link.read(a, block) || !first.add(block, sizeof(block))) return false;
        for (auto b : block) {
            all_zero &= b == 0;
            all_ff &= b == 255;
        }
        if (!out.write(reinterpret_cast<char*>(block), sizeof(block))) return false;
        if ((a + sizeof(block)) % PROGRESS_INTERVAL == 0)
            report_progress(1, a + sizeof(block), start);
    }
    out.close();
    const auto hash1 = first.finish();
    if (!out || hash1.empty() || all_zero || all_ff) {
        std::cout << "Invalid first pass (file, hash, all zero or all FF).\n";
        return false;
    }
    std::cout << "PASS 1 COMPLETE. Partial file only.\nSHA256=" << hash1 << '\n';

    std::ifstream in(part, std::ios::binary);
    Hash second;
    if (!in || !second.init()) return false;
    uint32_t diffs = 0;
    start = GetTickCount64();
    report_progress(2, 0, start);
    for (uint32_t a = 0; a < FLASH_SIZE; a += sizeof(block)) {
        uint8_t expected[sizeof(block)];
        if (!in.read(reinterpret_cast<char*>(expected), sizeof(expected)) ||
            !link.read(a, block) || !second.add(block, sizeof(block))) return false;
        for (size_t k = 0; k < sizeof(block); k++) {
            if (expected[k] != block[k]) {
                if (!diffs) std::cout << "First mismatch at " << a + k << '\n';
                ++diffs;
            }
        }
        if ((a + sizeof(block)) % PROGRESS_INTERVAL == 0)
            report_progress(2, a + sizeof(block), start);
    }
    in.close();
    const auto hash2 = second.finish();
    std::cout << "PASS 2 SHA256=" << hash2 << "\nByte differences=" << diffs << '\n';
    if (diffs || hash1 != hash2 || std::filesystem::file_size(part) != FLASH_SIZE) return false;
    // MoveFileW never overwrites an existing backup.
    if (!MoveFileW(part.c_str(), bin.c_str())) {
        std::cout << "Could not finalize backup. Win32 error " << GetLastError() << '\n';
        return false;
    }
    std::cout << "Verified BIN=" << bin.string() << '\n';
    return true;
}

static bool capture(DDC ddc, HCTX ctx, const std::filesystem::path& part,
                    const std::filesystem::path& bin) {
    if (!target_edid(ddc, ctx)) {
        std::cout << "Valid LEN68CE EDID missing on adapter 0/display 4. ISP not entered.\n";
        return false;
    }
    Link link(ddc, ctx);
    if (!link.handshake()) return false;
    Sleep(250);
    bool ok = false;
    try {
        uint8_t a[3]{}, b[3]{};
        constexpr uint8_t chip[] = {0xC2, 0x20, 0x17};
        if (link.jedec(a) && link.jedec(b) && !memcmp(a, b, 3) && !memcmp(a, chip, 3)) {
            std::cout << "JEDEC confirmed " << hx(a, 3) << '\n';
            ok = read_backup(link, part, bin);
        } else {
            std::cout << "JEDEC ID not stable or unsupported.\n";
        }
    } catch (const std::exception& error) {
        std::cout << "Read failed: " << error.what() << '\n';
    }
    if (!link.exit()) std::cout << "WARNING: ISP exit was not acknowledged.\n";
    return ok;
}

#ifndef READER_TEST
int main() {
    SetConsoleOutputCP(CP_UTF8);
    HANDLE lock = CreateMutexW(nullptr, FALSE, L"Local\\Codex_MST9U6_Legion_27UD10_HDMI_ISP");
    if (!lock || GetLastError() == ERROR_ALREADY_EXISTS) {
        std::cout << "Cannot acquire the ISP session lock. Close other monitor tools.\n";
        if (lock) CloseHandle(lock);
        return 1;
    }
    wchar_t ep[MAX_PATH]{};
    DWORD len = GetModuleFileNameW(nullptr, ep, MAX_PATH);
    if (!len || len >= MAX_PATH) return 2;
    SYSTEMTIME t{};
    GetLocalTime(&t);
    wchar_t stem[100]{};
    swprintf_s(stem, L"MstarFullRead_%04u%02u%02u_%02u%02u%02u",
               t.wYear, t.wMonth, t.wDay, t.wHour, t.wMinute, t.wSecond);
    const auto base = std::filesystem::path(ep).parent_path() / stem;
    auto logp = base, part = base, bin = base;
    logp += L".txt";
    part += L".bin.partial";
    bin += L".bin";
    if (std::filesystem::exists(logp)) return 3;
    std::ofstream log(logp, std::ios::binary);
    if (!log) {
        std::cout << "Cannot create log beside EXE. Press Enter.";
        std::cin.get();
        return 3;
    }
    Tee tee(std::cout.rdbuf(), log.rdbuf());
    auto old = std::cout.rdbuf(&tee);
    std::cout << "Read-only 8 MiB backup. AMD HDMI adapter 0/display 4.\n"
                 "ISP exit may briefly interrupt the display. Keep power and HDMI connected.\n"
                 "Close other monitor tools. Starting in 3 seconds.\n" << std::flush;
    Sleep(3000);
    bool ok = false;
    HMODULE dll = LoadLibraryW(L"atiadlxx.dll");
    if (dll) {
        auto create = reinterpret_cast<CREATE>(GetProcAddress(dll, "ADL2_Main_Control_Create"));
        auto destroy = reinterpret_cast<DESTROY>(GetProcAddress(dll, "ADL2_Main_Control_Destroy"));
        auto ddc = reinterpret_cast<DDC>(GetProcAddress(dll, "ADL2_Display_DDCBlockAccess_Get"));
        HCTX ctx = nullptr;
        if (create && destroy && ddc && create(A, 1, &ctx) == 0 && ctx) {
            ok = capture(ddc, ctx, part, bin);
            destroy(ctx);
        } else {
            std::cout << "ADL initialization failed.\n";
        }
        FreeLibrary(dll);
    } else {
        std::cout << "Cannot load AMD ADL.\n";
    }
    CloseHandle(lock);
    std::cout << "\nFINAL RESULT: " << (ok ? "PASS - two complete 8MiB reads match" :
                   "FAIL / INCOMPLETE - do not treat partial files as verified firmware")
              << "\nLog: " << logp.string() << "\nPress Enter to close..." << std::flush;
    std::cin.get();
    std::cout.rdbuf(old);
    return ok ? 0 : 1;
}
#endif
