#include "carbide_rknpu_matmul_adapter.h"
#include <cmath>
#include <cstdio>
#include <cstring>
#include <limits>
namespace { char message[128]="no error";
int32_t fail(const char*m,int32_t rc){std::snprintf(message,sizeof(message),"%s",m);return rc;} }
extern "C" int32_t carbide_rknpu_adapter_query_v1(carbide_rknpu_adapter_info_v1*i){
  if(!i||i->struct_size<sizeof(*i))return fail("invalid metadata",-1);
  uint32_t size=i->struct_size;std::memset(i,0,sizeof(*i));i->struct_size=size;
  i->abi_version=CARBIDE_RKNPU_ADAPTER_ABI_VERSION;i->flags=CARBIDE_RKNPU_ADAPTER_FLAG_HOST_MOCK;
  std::snprintf(i->adapter_name,sizeof(i->adapter_name),"carbide-host-mock-adapter");
  std::snprintf(i->runtime_version,sizeof(i->runtime_version),"not-installed");
  std::snprintf(i->target_platform,sizeof(i->target_platform),"host CPU test double");
  std::snprintf(i->device_identity,sizeof(i->device_identity),"software-matmul-only");return 0;
}
extern "C" int32_t carbide_rknpu_adapter_matmul_i8_i8_i32_v1(
 const carbide_rknpu_matmul_i8_i8_i32_v1*c,const int8_t*a,const int8_t*b,int32_t*out){
  if(!c||!a||!b||!out)return fail("null MatMul argument",-2);
  if(c->struct_size<sizeof(*c)||c->abi_version!=CARBIDE_RKNPU_ADAPTER_ABI_VERSION||
     c->layout!=CARBIDE_RKNPU_LAYOUT_NORMAL_ROW_MAJOR||
     c->quantization!=CARBIDE_RKNPU_QUANT_PER_LAYER_SYMMETRIC||
     c->output_type!=CARBIDE_RKNPU_OUTPUT_INT32_ACCUMULATOR||
     c->a_zero_point||c->b_zero_point||c->c_zero_point)return fail("unsupported MatMul config",-3);
  if(!c->m||!c->k||!c->n||!std::isfinite(c->a_scale)||c->a_scale<=0||
     !std::isfinite(c->b_scale)||c->b_scale<=0||!std::isfinite(c->c_scale)||
     std::fabs(c->c_scale-c->a_scale*c->b_scale)>1e-7F)return fail("invalid dims/scales",-4);
  for(uint32_t m=0;m<c->m;m++)for(uint32_t n=0;n<c->n;n++){
    int64_t sum=0;for(uint32_t k=0;k<c->k;k++)
      sum+=int32_t(a[size_t(m)*c->k+k])*int32_t(b[size_t(k)*c->n+n]);
    if(sum<INT32_MIN||sum>INT32_MAX)return fail("INT32 overflow",-5);
    out[size_t(m)*c->n+n]=static_cast<int32_t>(sum);
  }
  std::snprintf(message,sizeof(message),"success");return 0;
}
extern "C" const char*carbide_rknpu_adapter_last_error_v1(void){return message;}
