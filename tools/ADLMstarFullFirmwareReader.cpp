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

int main(){SetConsoleOutputCP(CP_UTF8);wchar_t ep[MAX_PATH]{};DWORD el=GetModuleFileNameW(nullptr,ep,MAX_PATH);if(!el||el>=MAX_PATH)return 2;auto dir=std::filesystem::path(ep).parent_path();SYSTEMTIME t{};GetLocalTime(&t);wchar_t stem[100]{};swprintf_s(stem,L"MstarFullRead_%04u%02u%02u_%02u%02u%02u",t.wYear,t.wMonth,t.wDay,t.wHour,t.wMinute,t.wSecond);auto base=dir/stem;auto logp=base;logp+=L".txt";auto part=base;part+=L".bin.partial";auto bin=base;bin+=L".bin";std::ofstream log(logp,std::ios::binary);if(!log){std::cout<<"Cannot create log beside EXE. Press Enter.";std::cin.get();return 3;}Tee tee(std::cout.rdbuf(),log.rdbuf());auto old=std::cout.rdbuf(&tee);
std::cout<<"MStar 8MiB FULL FIRMWARE READER - STRICT READ ONLY\nWindows 11 / AMD ADL / HDMI; adapter=0 display=4; I2C 7-bit=0x49\nJEDEC whitelist: 0x9F; Flash read whitelist: 0x03 only; 256-byte aligned blocks.\nNo WREN, program, erase, status/config writes, standby, or monitor power commands.\nISP exit 0x24 may reinitialize scaler and briefly show Lenovo logo. Monitor remains ON.\nOutput files: "<<logp.string()<<"\nWARNING: full read is 8MiB twice and may take a long time. Do not disconnect HDMI or run other monitor tools.\nStarting in 3 seconds...\n";for(int i=3;i>0;i--){std::cout<<i<<"...\n";std::cout.flush();Sleep(1000);}
bool isp=false,ok=false;HMODULE dll=LoadLibraryW(L"atiadlxx.dll");if(!dll){std::cout<<"ERROR: LoadLibrary atiadlxx.dll "<<GetLastError()<<"\n";goto done;}{
auto create=(CREATE)GetProcAddress(dll,"ADL2_Main_Control_Create");auto destroy=(DESTROY)GetProcAddress(dll,"ADL2_Main_Control_Destroy");auto ddc=(DDC)GetProcAddress(dll,"ADL2_Display_DDCBlockAccess_Get");if(!create||!destroy||!ddc){std::cout<<"ERROR: required ADL exports missing\n";FreeLibrary(dll);goto done;}HCTX ctx=nullptr;int cr=create(A,1,&ctx);std::cout<<"ADL create rc="<<cr<<"\n";if(cr||!ctx){FreeLibrary(dll);goto done;}Link link(ddc,ctx);isp=link.handshake();std::cout<<"MSTAR handshake: "<<(isp?"OK":"FAILED")<<"\n";if(isp){Sleep(250);uint8_t id1[3]{},id2[3]{};bool j1=link.jedec(id1),j2=j1&&link.jedec(id2);std::cout<<"JEDEC 1: "<<(j1?hx(id1,3):"FAILED")<<"\nJEDEC 2: "<<(j2?hx(id2,3):"FAILED")<<"\n";if(j1&&j2&&!memcmp(id1,id2,3)&&id1[0]==0xC2&&id1[1]==0x20&&id1[2]==0x17){std::cout<<"JEDEC confirmed C2 20 17; capacity target 8MiB (0x000000-0x7FFFFF).\n";std::ofstream f(part,std::ios::binary|std::ios::trunc);if(!f){std::cout<<"ERROR: cannot create partial BIN\n";}else{Hash h;bool good=h.init();uint64_t zeros=0,ffs=0;uint8_t b[256];auto start=GetTickCount64();for(uint32_t a=0;good&&a<0x800000;a+=256){if(!link.read(a,b)){std::cout<<"READ FAILURE at 0x"<<std::hex<<a<<std::dec<<"; stop, partial retained.\n";good=false;break;}f.write((char*)b,256);if(!f){std::cout<<"DISK WRITE FAILURE at 0x"<<std::hex<<a<<std::dec<<"\n";good=false;break;}if(!h.add(b,256)){std::cout<<"HASH FAILURE\n";good=false;break;}for(uint8_t x:b){if(!x)zeros++;if(x==255)ffs++;}if ((a + 256) % PROGRESS_INTERVAL == 0) { f.flush(); report_progress(1, a + 256, start); }}
f.flush();if(!f)good=false;f.close();std::string hash1; if(good){hash1=h.finish();std::error_code ec;std::filesystem::rename(part,bin,ec);if(ec){std::cout<<"Cannot finalize first-pass BIN: "<<ec.message()<<"\n";good=false;}else{std::cout<<"PASS 1 COMPLETE. BIN="<<bin.string()<<"\nSHA256="<<hash1<<"\n00 bytes="<<zeros<<" FF bytes="<<ffs<<"\n";if(zeros==0x800000||ffs==0x800000)std::cout<<"WARNING: entire image is uniform; suspicious read result.\n";}}
if (good) {
    std::ifstream in(bin, std::ios::binary);
    Hash h2;
    good = in.good() && h2.init();
    uint64_t diffs = 0;
    uint32_t firstDiff = 0;
    const auto pass2_start = GetTickCount64();
    if (good) {
        report_progress(2, 0, pass2_start);
    }
    for (uint32_t a = 0; good && a < FLASH_SIZE; a += 256) {
        uint8_t expected[256], actual[256];
        in.read(reinterpret_cast<char*>(expected), sizeof(expected));
        if (in.gcount() != sizeof(expected) || !link.read(a, actual)) {
            std::cout << "PASS 2 read/file failure at 0x" << std::hex << a << std::dec << '\n';
            good = false;
            break;
        }
        if (!h2.add(actual, sizeof(actual))) {
            good = false;
            break;
        }
        for (uint32_t k = 0; k < sizeof(expected); k++) {
            if (expected[k] != actual[k]) {
                if (!diffs) {
                    firstDiff = a + k;
                }
                diffs++;
            }
        }
        const uint32_t bytes_read = a + sizeof(actual);
        if (bytes_read % PROGRESS_INTERVAL == 0) {
            report_progress(2, bytes_read, pass2_start);
        }
    }
    if (good) {
        const auto hash2 = h2.finish();
        std::cout << "PASS 2 SHA256=" << hash2 << '\n';
        std::cout << "Byte differences=" << diffs;
        if (diffs) {
            std::cout << " first mismatch=0x" << std::hex << firstDiff << std::dec;
        }
        std::cout << '\n';
        good = diffs == 0 && hash2 == hash1;
    }
}
ok=good;}}
else std::cout<<"STOP: JEDEC ID not exactly C2 20 17 and stable; full read blocked.\n";if(isp){std::cout<<"Sending one ISP exit/reset 0x24 (may briefly reinitialize display)...\n";std::cout<<"Exit command accepted="<<(link.exit()?"YES":"NO")<<"\n";}std::cout<<"ADL destroy rc="<<destroy(ctx)<<"\n";}}FreeLibrary(dll);
done:std::cout<<"\nFINAL RESULT: "<<(ok?"PASS - two complete 8MiB reads match":"FAIL / INCOMPLETE - do not treat as verified firmware")<<"\n";std::cout<<"No Flash write/program/erase command was issued.\nLog: "<<logp.string()<<"\nPress Enter to close...";std::cout.flush();std::string wait;std::getline(std::cin,wait);std::cout.rdbuf(old);log.close();return ok?0:1;}
