#include <hip/hip_runtime.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>
#include <chrono>

namespace {
void hip_check(hipError_t rc, const char *what) {
  if (rc != hipSuccess) throw std::runtime_error(std::string(what)+": "+hipGetErrorString(rc));
}
__global__ void i8_matmul(const int8_t *a, const int8_t *b, int32_t *c,
                          uint32_t m, uint32_t k, uint32_t n) {
  const uint32_t col=blockIdx.x*blockDim.x+threadIdx.x;
  const uint32_t row=blockIdx.y*blockDim.y+threadIdx.y;
  if(row>=m||col>=n)return;
  int64_t sum=0;
  for(uint32_t t=0;t<k;t++)
    sum+=int32_t(a[size_t(row)*k+t])*int32_t(b[size_t(t)*n+col]);
  c[size_t(row)*n+col]=static_cast<int32_t>(sum);
}
std::vector<int32_t> cpu_mm(const std::vector<int8_t>&a,const std::vector<int8_t>&b,
                            uint32_t m,uint32_t k,uint32_t n) {
  std::vector<int32_t> out(size_t(m)*n);
  for(uint32_t i=0;i<m;i++)for(uint32_t j=0;j<n;j++){
    int64_t sum=0;
    for(uint32_t t=0;t<k;t++)
      sum+=int32_t(a[size_t(i)*k+t])*int32_t(b[size_t(t)*n+j]);
    if(sum<INT32_MIN||sum>INT32_MAX)throw std::overflow_error("INT32 overflow");
    out[size_t(i)*n+j]=static_cast<int32_t>(sum);
  }
  return out;
}
std::vector<int32_t> gpu_mm(const std::vector<int8_t>&a,const std::vector<int8_t>&b,
                            uint32_t m,uint32_t k,uint32_t n,double *elapsed_ms=nullptr) {
  int8_t *da=nullptr,*db=nullptr; int32_t *dc=nullptr;
  const size_t as=a.size()*sizeof(int8_t), bs=b.size()*sizeof(int8_t);
  const size_t cs=size_t(m)*n*sizeof(int32_t);
  hip_check(hipMalloc(reinterpret_cast<void**>(&da),as),"hipMalloc(A)");
  try {
    hip_check(hipMalloc(reinterpret_cast<void**>(&db),bs),"hipMalloc(B)");
    hip_check(hipMalloc(reinterpret_cast<void**>(&dc),cs),"hipMalloc(C)");
    hip_check(hipMemcpy(da,a.data(),as,hipMemcpyHostToDevice),"copy A");
    hip_check(hipMemcpy(db,b.data(),bs,hipMemcpyHostToDevice),"copy B");
    hipEvent_t start{},stop{};
    hip_check(hipEventCreate(&start),"create start event");
    hip_check(hipEventCreate(&stop),"create stop event");
    dim3 block(16,16),grid((n+15)/16,(m+15)/16);
    hip_check(hipEventRecord(start),"record start");
    for(int repeat=0;repeat<5;repeat++){
      hip_check(hipLaunchKernelGGL(i8_matmul,grid,block,0,0,da,db,dc,m,k,n),"launch MatMul");
      hip_check(hipGetLastError(),"MatMul launch status");
    }
    hip_check(hipEventRecord(stop),"record stop");
    hip_check(hipEventSynchronize(stop),"synchronize MatMul");
    float total_ms=0;hip_check(hipEventElapsedTime(&total_ms,start,stop),"MatMul elapsed time");
    if(elapsed_ms)*elapsed_ms=double(total_ms)/5.0;
    hip_check(hipEventDestroy(start),"destroy start event");
    hip_check(hipEventDestroy(stop),"destroy stop event");
    std::vector<int32_t> out(size_t(m)*n);
    hip_check(hipMemcpy(out.data(),dc,cs,hipMemcpyDeviceToHost),"copy C");
    hipFree(dc);hipFree(db);hipFree(da);
    return out;
  } catch (...) {
    if(dc)hipFree(dc);if(db)hipFree(db);if(da)hipFree(da);throw;
  }
}
void exact(const std::vector<int32_t>&a,const std::vector<int32_t>&b,const char*label){
  if(a.size()!=b.size())throw std::runtime_error(std::string(label)+": size mismatch");
  for(size_t i=0;i<a.size();i++)if(a[i]!=b[i])
    throw std::runtime_error(std::string(label)+": mismatch at "+std::to_string(i)+
      " gpu="+std::to_string(a[i])+" cpu="+std::to_string(b[i]));
}
std::vector<int8_t> quantize(const std::vector<float>&x,float&scale){
  float peak=0;for(float v:x){if(!std::isfinite(v))throw std::runtime_error("non-finite activation");peak=std::max(peak,std::fabs(v));}
  scale=peak>0?peak/127.0F:1.0F;
  std::vector<int8_t> q(x.size());
  for(size_t i=0;i<x.size();i++){long v=std::lround(x[i]/scale);v=std::max(-127L,std::min(127L,v));q[i]=static_cast<int8_t>(v);}
  return q;
}
int select_mi50(){
  int count=0;hip_check(hipGetDeviceCount(&count),"hipGetDeviceCount");
  for(int i=0;i<count;i++){
    hipDeviceProp_t p{};hip_check(hipGetDeviceProperties(&p,i),"hipGetDeviceProperties");
    const std::string arch=p.gcnArchName;
    const std::string name=p.name;
    if(arch.rfind("gfx906",0)==0 && name.find("MI50")!=std::string::npos &&
       p.totalGlobalMem>=30ULL*1024ULL*1024ULL*1024ULL){
      hip_check(hipSetDevice(i),"hipSetDevice(MI50)");
      std::cout<<"MI50 device index: "<<i<<"\nName: "<<p.name<<"\nArchitecture: "
               <<p.gcnArchName<<"\nReported VRAM bytes: "<<p.totalGlobalMem<<"\n";
      return i;
    }
  }
  throw std::runtime_error("no AMD Instinct MI50 gfx906 device with at least 30 GiB visible VRAM");
}
void run_littlebit(){
  constexpr uint32_t M=4,I=128,R=64,O=128;
  std::vector<float>x(size_t(M)*I),v2(I),v1(R),u2(R),u1(O),bias(O);
  std::vector<int8_t>vt(size_t(I)*R),ut(size_t(R)*O);
  for(uint32_t m=0;m<M;m++)for(uint32_t k=0;k<I;k++)x[size_t(m)*I+k]=.2F*std::sin(float((m+1)*(k+3))*.013F);
  for(uint32_t k=0;k<I;k++)v2[k]=.8F+.4F*float((k*7)%31)/30.F;
  for(uint32_t r=0;r<R;r++){v1[r]=.75F+.5F*float((r*5)%29)/28.F;u2[r]=.7F+.6F*float((r*11)%37)/36.F;}
  for(uint32_t n=0;n<O;n++){u1[n]=.08F+.04F*float((n*13)%23)/22.F;bias[n]=(float(n%13)-6.F)*.001F;}
  for(uint32_t k=0;k<I;k++)for(uint32_t r=0;r<R;r++)vt[size_t(k)*R+r]=((k*17+r*31+7)%19)<9?-1:1;
  for(uint32_t r=0;r<R;r++)for(uint32_t n=0;n<O;n++)ut[size_t(r)*O+n]=((r*23+n*11+3)%17)<8?-1:1;

  std::vector<float>xv(x.size());
  for(uint32_t m=0;m<M;m++)for(uint32_t k=0;k<I;k++)xv[size_t(m)*I+k]=x[size_t(m)*I+k]*v2[k];
  float s1=0;auto a1=quantize(xv,s1);double t1=0;
  auto c1=gpu_mm(a1,vt,M,I,R,&t1);exact(c1,cpu_mm(a1,vt,M,I,R),"LittleBit stage 1");
  std::vector<float>h(c1.size());
  for(uint32_t m=0;m<M;m++)for(uint32_t r=0;r<R;r++)h[size_t(m)*R+r]=float(c1[size_t(m)*R+r])*s1*v1[r]*u2[r];
  float s2=0;auto a2=quantize(h,s2);double t2=0;
  auto c2=gpu_mm(a2,ut,M,R,O,&t2);exact(c2,cpu_mm(a2,ut,M,R,O),"LittleBit stage 2");

  double se=0,sr=0,maxerr=0;
  for(uint32_t m=0;m<M;m++)for(uint32_t n=0;n<O;n++){
    float ref=bias[n];
    for(uint32_t r=0;r<R;r++){
      float inner=0;for(uint32_t k=0;k<I;k++)inner+=x[size_t(m)*I+k]*v2[k]*float(vt[size_t(k)*R+r]);
      ref+=inner*v1[r]*u2[r]*float(ut[size_t(r)*O+n])*u1[n];
    }
    float got=float(c2[size_t(m)*O+n])*s2*u1[n]+bias[n];
    double d=double(got)-ref;se+=d*d;sr+=double(ref)*ref;maxerr=std::max(maxerr,std::fabs(d));
  }
  double rel=std::sqrt(se/std::max(sr,1e-24));
  if(!std::isfinite(rel)||rel>.035)throw std::runtime_error("LittleBit two-stage output exceeds 3.5% relative RMS");
  std::cout<<"LittleBit-shaped HIP path: exact stage-1/stage-2 INT32 parity; relative RMS "
           <<rel*100.0<<"% (limit 3.5%), max abs "<<maxerr
           <<", stage kernel ms "<<t1<<" + "<<t2<<"\n";
}
}
int main(){
  try{
    const int device=select_mi50();
    (void)device;
    constexpr uint32_t M=4,K=128,N=128;
    std::mt19937 rng(20261216U);std::uniform_int_distribution<int>d(-127,127);
    std::vector<int8_t>a(size_t(M)*K),b(size_t(K)*N);
    for(auto&v:a)v=static_cast<int8_t>(d(rng));
    for(auto&v:b)v=static_cast<int8_t>(d(rng));
    double ms=0;auto gpu=gpu_mm(a,b,M,K,N,&ms);auto cpu=cpu_mm(a,b,M,K,N);
    exact(gpu,cpu,"standalone MI50 MatMul");
    std::cout<<"Standalone INT8xINT8->INT32 M=4 K=128 N=128: exact CPU parity; "
             <<"mean kernel time over 5 launches "<<ms<<" ms\n";
    run_littlebit();
    hip_check(hipDeviceReset(),"hipDeviceReset");
    std::cout<<"PASS: physical MI50 gfx906 HIP qualification microtest\n";
    return 0;
  }catch(const std::exception&e){std::cerr<<"FAIL: "<<e.what()<<"\n";return 1;}
}
