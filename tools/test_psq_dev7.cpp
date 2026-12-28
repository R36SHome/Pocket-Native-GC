#include "dev7_psq_fast.hpp"
#include <array>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <limits>
#include <vector>

struct Io { uint32_t ea, value, size; bool write; bool operator==(const Io& b) const {
    return ea==b.ea && value==b.value && size==b.size && write==b.write;
} };
static std::vector<Io> events;
extern "C" {
gc_hot_state gc_hot{};
void gc_gather_burst() { std::abort(); } // tests stay below gather capacity
uint8_t gc_io_read8(uint32_t a) { events.push_back({a,0x91,1,false}); return 0x91; }
uint16_t gc_io_read16(uint32_t a) { events.push_back({a,0x8123,2,false}); return 0x8123; }
uint32_t gc_io_read32(uint32_t a) { events.push_back({a,0x3f800000,4,false}); return 0x3f800000; }
void gc_io_write8(uint32_t a,uint8_t v) { events.push_back({a,v,1,true}); }
void gc_io_write16(uint32_t a,uint16_t v) { events.push_back({a,v,2,true}); }
void gc_io_write32(uint32_t a,uint32_t v) { events.push_back({a,v,4,true}); }
void gc_io_write64(uint32_t a,uint64_t v) { gc_io_write32(a,v>>32); gc_io_write32(a+4,v); }
}
static uint64_t bits(double d) { uint64_t u; std::memcpy(&u,&d,8); return u; }
static bool same(double a,double b) { return bits(a)==bits(b) || (std::isnan(a)&&std::isnan(b)); }
int main() {
    gc_ctx c{};
    constexpr unsigned q=3;
    const double vals[] = {0.0,-0.0,0.99,-0.99,1.0,-1.0,1.5,-2.5,-128.9,127.9,255.9,256.0,
        -32769.0,-32768.0,32767.9,65535.9,65536.0,1e-40,-1e-40,1e30,-1e30,
        std::numeric_limits<double>::infinity(),-std::numeric_limits<double>::infinity(),
        std::numeric_limits<double>::quiet_NaN()};
    unsigned long checks=0;
    for(unsigned type=0;type<8;++type) for(unsigned scale=0;scale<64;++scale)
    for(unsigned w=0;w<2;++w) for(unsigned j=0;j<sizeof(vals)/sizeof(*vals);++j) {
        c.gqr[q]=type|(scale<<8)|(type<<16)|(scale<<24);
        std::array<uint8_t,32> ref{},fast{};
        ref.fill(0xa5);fast=ref;
        unsigned ea=7+(j&1);
        double x=vals[j],y=vals[(j+7)%(sizeof(vals)/sizeof(*vals))];
        gc_psq_st(&c,ref.data(),ea,w,q,x,y);
        pngc_psq::store(&c,fast.data(),ea,w,q,x,y);
        if(ref!=fast){std::printf("store mismatch type=%u scale=%u w=%u value=%u\n",type,scale,w,j);return 1;}
        for(unsigned k=0;k<2;++k) {
            if(k) for(unsigned i=0;i<ref.size();++i) ref[i]=uint8_t(i*73+j*19+scale*11);
            double a,b,d,e;
            gc_psq_l(&c,ref.data(),ea,w,q,&a,&b);
            pngc_psq::load(&c,ref.data(),ea,w,q,&d,&e);
            if(!same(a,d)||!same(b,e)){std::printf("load mismatch type=%u scale=%u w=%u value=%u\n",type,scale,w,j);return 1;}
            ++checks;
        }
        ++checks;
    }
    // Both MMIO lanes, all legal types, including the gather FIFO's first lane.
    for(unsigned type: {0u,4u,5u,6u,7u}) for(unsigned w=0;w<2;++w)
    for(uint32_t ea: {0xCC000100u,0xCC008000u}) {
        c.gqr[q]=type|(5u<<8)|(type<<16)|(5u<<24);
        gc_hot={};events.clear(); gc_psq_st(&c,nullptr,ea,w,q,-47.5,123.4);
        const auto expected=events;const auto gather=gc_hot.gp;
        gc_hot={};events.clear();pngc_psq::store(&c,nullptr,ea,w,q,-47.5,123.4);
        if(events!=expected || gc_hot.gp.fill!=gather.fill || std::memcmp(gc_hot.gp.bytes,gather.bytes,gather.fill)) return 2;
        events.clear();double a,b,d,e;gc_psq_l(&c,nullptr,ea,w,q,&a,&b);const auto read=events;
        events.clear();pngc_psq::load(&c,nullptr,ea,w,q,&d,&e);
        if(events!=read || !same(a,d)||!same(b,e))return 3;
        ++checks;
    }
    std::printf("PSQ dev7 parity: PASS (%lu checks; all GQR types/scales, MMIO and gather order)\n",checks);
}
