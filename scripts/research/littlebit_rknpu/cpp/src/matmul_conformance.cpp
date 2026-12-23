#include "carbide_rknpu_matmul_adapter.h"
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using query_fn = int32_t (*)(carbide_rknpu_adapter_info_v1 *);
using mm_fn = int32_t (*)(const carbide_rknpu_matmul_i8_i8_i32_v1 *,
                          const int8_t *, const int8_t *, int32_t *);
using error_fn = const char *(*)();
constexpr uint32_t required_flags = CARBIDE_RKNPU_ADAPTER_FLAG_RKNN_RUNTIME |
    CARBIDE_RKNPU_ADAPTER_FLAG_MATMUL_API | CARBIDE_RKNPU_ADAPTER_FLAG_RK3588 |
    CARBIDE_RKNPU_ADAPTER_FLAG_NPU_BACKEND;

template<class F> F symbol(void *lib, const char *name) {
  dlerror(); void *raw = dlsym(lib, name); const char *err = dlerror();
  if (err || !raw) throw std::runtime_error(std::string("missing adapter symbol ")+name);
  static_assert(sizeof(F)==sizeof(raw), "unexpected POSIX pointer sizes");
  F fn=nullptr; std::memcpy(&fn,&raw,sizeof(fn)); return fn;
}
class Adapter {
 public:
  explicit Adapter(const std::string &path) {
    lib_=dlopen(path.c_str(),RTLD_NOW|RTLD_LOCAL);
    if (!lib_) throw std::runtime_error(std::string("cannot load adapter: ")+dlerror());
    try {
      query_=symbol<query_fn>(lib_,"carbide_rknpu_adapter_query_v1");
      mm_=symbol<mm_fn>(lib_,"carbide_rknpu_adapter_matmul_i8_i8_i32_v1");
      error_=symbol<error_fn>(lib_,"carbide_rknpu_adapter_last_error_v1");
      info_={}; info_.struct_size=sizeof(info_);
      int32_t rc=query_(&info_);
      if (rc) throw std::runtime_error(failure("adapter query",rc));
      if(info_.struct_size<sizeof(info_) || info_.abi_version!=CARBIDE_RKNPU_ADAPTER_ABI_VERSION)
        throw std::runtime_error("adapter ABI mismatch");
      checkstr(info_.adapter_name,sizeof(info_.adapter_name),"adapter_name");
      checkstr(info_.runtime_version,sizeof(info_.runtime_version),"runtime_version");
      checkstr(info_.target_platform,sizeof(info_.target_platform),"target_platform");
      checkstr(info_.device_identity,sizeof(info_.device_identity),"device_identity");
      if(!info_.adapter_name[0] || !info_.target_platform[0])
        throw std::runtime_error("adapter name/platform metadata missing");
    } catch (...) { dlclose(lib_); lib_=nullptr; throw; }
  }
  Adapter(const Adapter&)=delete;
  Adapter& operator=(const Adapter&)=delete;
  ~Adapter(){ if(lib_) dlclose(lib_); }
  const carbide_rknpu_adapter_info_v1& info() const { return info_; }
  void require_rknn() const {
    if((info_.flags&CARBIDE_RKNPU_ADAPTER_FLAG_HOST_MOCK) ||
       (info_.flags&required_flags)!=required_flags)
      throw std::runtime_error("--require-rknn rejects this adapter: RKNN runtime, MatMul API, RK3588 and RKNPU flags required");
  }
  void run(const std::vector<int8_t>&a,const std::vector<int8_t>&b,
           std::vector<int32_t>&c,uint32_t m,uint32_t k,uint32_t n,
           float as,float bs) const {
    if(a.size()!=size_t(m)*k || b.size()!=size_t(k)*n || c.size()!=size_t(m)*n)
      throw std::invalid_argument("A/B/C buffer size does not match M/K/N");
    if(!(std::isfinite(as)&&as>0 && std::isfinite(bs)&&bs>0))
      throw std::invalid_argument("MatMul scales must be finite and positive");
    carbide_rknpu_matmul_i8_i8_i32_v1 cfg{};
    cfg.struct_size=sizeof(cfg); cfg.abi_version=CARBIDE_RKNPU_ADAPTER_ABI_VERSION;
    cfg.m=m; cfg.k=k; cfg.n=n; cfg.layout=CARBIDE_RKNPU_LAYOUT_NORMAL_ROW_MAJOR;
    cfg.quantization=CARBIDE_RKNPU_QUANT_PER_LAYER_SYMMETRIC;
    cfg.output_type=CARBIDE_RKNPU_OUTPUT_INT32_ACCUMULATOR;
    cfg.a_scale=as; cfg.b_scale=bs; cfg.c_scale=as*bs;
    cfg.a_zero_point=cfg.b_zero_point=cfg.c_zero_point=0;
    int32_t rc=mm_(&cfg,a.data(),b.data(),c.data());
    if(rc) throw std::runtime_error(failure("MatMul",rc));
  }
 private:
  static void checkstr(const char *p,size_t n,const char *name){
    if(!std::memchr(p,'\0',n)) throw std::runtime_error(std::string("unterminated metadata: ")+name);
  }
  std::string failure(const char *what,int32_t rc) const {
    const char *detail=error_?error_():nullptr;
    return std::string(what)+" status="+std::to_string(rc)+": "+(detail?detail:"no diagnostic");
  }
  void *lib_=nullptr; query_fn query_=nullptr; mm_fn mm_=nullptr; error_fn error_=nullptr;
  carbide_rknpu_adapter_info_v1 info_{};
};
std::vector<int32_t> cpu_mm(const std::vector<int8_t>&a,const std::vector<int8_t>&b,
                            uint32_t m,uint32_t k,uint32_t n) {
  std::vector<int32_t> out(size_t(m)*n);
  for(uint32_t i=0;i<m;i++) for(uint32_t j=0;j<n;j++){
    int64_t sum=0;
    for(uint32_t t=0;t<k;t++)
      sum+=int32_t(a[size_t(i)*k+t])*int32_t(b[size_t(t)*n+j]);
    if(sum<INT32_MIN || sum>INT32_MAX) throw std::overflow_error("INT32 accumulator overflow");
    out[size_t(i)*n+j]=static_cast<int32_t>(sum);
  }
  return out;
}
void exact(const std::vector<int32_t>&a,const std::vector<int32_t>&b,const char *label){
  if(a.size()!=b.size()) throw std::runtime_error(std::string(label)+": output size mismatch");
  for(size_t i=0;i<a.size();i++) if(a[i]!=b[i])
    throw std::runtime_error(std::string(label)+": accumulator mismatch at index "+std::to_string(i));
}
std::vector<int8_t> quantize(const std::vector<float>&x,float&scale){
  float peak=0;
  for(float v:x){if(!std::isfinite(v))throw std::runtime_error("non-finite activation");peak=std::max(peak,std::fabs(v));}
  scale=peak>0?peak/127.0F:1.0F;
  std::vector<int8_t> q(x.size());
  for(size_t i=0;i<x.size();i++){
    long v=std::lround(x[i]/scale);v=std::max(-127L,std::min(127L,v));q[i]=static_cast<int8_t>(v);
  }
  return q;
}
void littlebit_path(const Adapter&adapter){
  constexpr uint32_t M=4,I=128,R=64,O=128;
  std::vector<float>x(size_t(M)*I),v2(I),v1(R),u2(R),u1(O),bias(O);
  std::vector<int8_t>vt(size_t(I)*R),ut(size_t(R)*O);
  for(uint32_t m=0;m<M;m++)for(uint32_t k=0;k<I;k++)
    x[size_t(m)*I+k]=.2F*std::sin(float((m+1)*(k+3))*.013F);
  for(uint32_t k=0;k<I;k++)v2[k]=.8F+.4F*float((k*7)%31)/30.F;
  for(uint32_t r=0;r<R;r++){v1[r]=.75F+.5F*float((r*5)%29)/28.F;u2[r]=.7F+.6F*float((r*11)%37)/36.F;}
  for(uint32_t n=0;n<O;n++){u1[n]=.08F+.04F*float((n*13)%23)/22.F;bias[n]=(float(n%13)-6.F)*.001F;}
  for(uint32_t k=0;k<I;k++)for(uint32_t r=0;r<R;r++)vt[size_t(k)*R+r]=((k*17+r*31+7)%19)<9?-1:1;
  for(uint32_t r=0;r<R;r++)for(uint32_t n=0;n<O;n++)ut[size_t(r)*O+n]=((r*23+n*11+3)%17)<8?-1:1;

  std::vector<float>xv(x.size());
  for(uint32_t m=0;m<M;m++)for(uint32_t k=0;k<I;k++)xv[size_t(m)*I+k]=x[size_t(m)*I+k]*v2[k];
  float s1=0;auto a1=quantize(xv,s1);std::vector<int32_t>c1(size_t(M)*R);
  adapter.run(a1,vt,c1,M,I,R,s1,1.F);exact(c1,cpu_mm(a1,vt,M,I,R),"LittleBit first MatMul");
  std::vector<float>h(c1.size());
  for(uint32_t m=0;m<M;m++)for(uint32_t r=0;r<R;r++)h[size_t(m)*R+r]=float(c1[size_t(m)*R+r])*s1*v1[r]*u2[r];
  float s2=0;auto a2=quantize(h,s2);std::vector<int32_t>c2(size_t(M)*O);
  adapter.run(a2,ut,c2,M,R,O,s2,1.F);exact(c2,cpu_mm(a2,ut,M,R,O),"LittleBit second MatMul");

  double se=0,sr=0,maxerr=0;
  for(uint32_t m=0;m<M;m++)for(uint32_t n=0;n<O;n++){
    float ref=bias[n];
    for(uint32_t r=0;r<R;r++){
      float inner=0;
      for(uint32_t k=0;k<I;k++)inner+=x[size_t(m)*I+k]*v2[k]*float(vt[size_t(k)*R+r]);
      ref+=inner*v1[r]*u2[r]*float(ut[size_t(r)*O+n])*u1[n];
    }
    float got=float(c2[size_t(m)*O+n])*s2*u1[n]+bias[n];
    double d=double(got)-ref;se+=d*d;sr+=double(ref)*ref;maxerr=std::max(maxerr,std::fabs(d));
  }
  double rel=std::sqrt(se/std::max(sr,1e-24));
  if(!std::isfinite(rel)||rel>.035)throw std::runtime_error("LittleBit quantized output exceeds 3.5% relative RMS");
  std::cout<<"LittleBit path M=4 input=128 rank=64 output=128: both INT32 accumulators exact\n"
           <<"  quantized-vs-FP32 relative RMS="<<rel*100.0<<"% (limit 3.5%); max abs error="<<maxerr<<"\n";
}
void standalone(const Adapter&adapter){
  constexpr uint32_t M=4,K=128,N=128;
  std::mt19937 rng(20261216U);std::uniform_int_distribution<int>d(-127,127);
  std::vector<int8_t>a(size_t(M)*K),b(size_t(K)*N);
  for (auto &value : a) {
    value = static_cast<int8_t>(d(rng));
  }
  for (auto &value : b) {
    value = static_cast<int8_t>(d(rng));
  }
  std::vector<int32_t>c(size_t(M)*N);adapter.run(a,b,c,M,K,N,.03125F,.015625F);
  exact(c,cpu_mm(a,b,M,K,N),"standalone MatMul");
  std::cout<<"Standalone INT8xINT8->INT32 M=4,K=128,N=128: exact CPU parity\n";
}
void usage(const char*p){std::cout<<"Usage: "<<p<<" --adapter PATH [--require-rknn]\n";}
}
int main(int argc,char**argv){
  try{
    std::string path;bool require=false;
    for(int i=1;i<argc;i++){std::string a=argv[i];if(a=="--help"||a=="-h"){usage(argv[0]);return 0;}
      if(a=="--require-rknn")require=true;else if(a=="--adapter"&&i+1<argc)path=argv[++i];
      else{usage(argv[0]);throw std::invalid_argument("unknown/incomplete argument: "+a);}}
    if(path.empty()){const char*e=std::getenv("CARBIDE_RKNN_ADAPTER");if(e)path=e;}
    if(path.empty()){usage(argv[0]);throw std::invalid_argument("adapter path required");}
    Adapter adapter(path);const auto&i=adapter.info();if(require)adapter.require_rknn();
    std::cout<<"Adapter: "<<i.adapter_name<<"\nRuntime: "<<i.runtime_version
             <<"\nTarget: "<<i.target_platform<<"\nDevice: "<<i.device_identity<<"\n";
    if(i.flags&CARBIDE_RKNPU_ADAPTER_FLAG_HOST_MOCK)
      std::cout<<"HOST MOCK ONLY; not NPU evidence\n";
    else std::cout<<"Adapter reports RKNN/RKNPU; independent process-specific NPU evidence still required\n";
    standalone(adapter);littlebit_path(adapter);
    std::cout<<"PASS: adapter MatMul conformance and LittleBit-shaped path\n";return 0;
  }catch(const std::exception&e){std::cerr<<"FAIL: "<<e.what()<<"\n";return 1;}
}
