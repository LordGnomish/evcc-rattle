
#include <jansson.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
/* Synthetic bounded read-only HTTP response parser. No actual network, current or power inference. */
typedef struct {uint8_t shape,version_match,car_known,error_known,allowed_known,car,error,allowed,alw,adi,requested;} GoeHttpFields;
static int version_ok(const uint8_t *s,size_t n){
    if(n==0||n>32)return 0;
    for(size_t i=0;i<n;++i){uint8_t c=s[i];if(!((c>='0'&&c<='9')||(c>='A'&&c<='Z')||(c>='a'&&c<='z')||c=='.'||c=='-'||c=='_'))return 0;}
    return 1;
}
static int bounded_integer(const json_t *v,unsigned max,uint8_t *out){
    if(!json_is_integer(v))return 0;
    json_int_t x=json_integer_value(v);if(x<0||(uint64_t)x>max)return 0;
    *out=(uint8_t)x;return 1;
}
static int optional(const json_t *v,unsigned max,uint8_t *known,uint8_t *out){
    if(json_is_null(v)){*known=0;*out=0;return 1;}
    if(!bounded_integer(v,max,out))return 0;
    *known=1;return 1;
}
uint8_t cave_goe_http_parse(const uint8_t (*raw)[1024],uint64_t len,const uint8_t (*expected)[32],uint64_t expected_len,GoeHttpFields *out){
    if(!out)return 0;
    memset(out,0,sizeof *out);
    if(!raw||!expected||len==0||len>1024||expected_len>32||!version_ok(*expected,(size_t)expected_len))return 0;
    json_error_t err;json_t *root=json_loadb((const char*)*raw,(size_t)len,JSON_REJECT_DUPLICATES,&err);
    if(!root)return 0;
    GoeHttpFields x={0};int ok=0;
    if(!json_is_object(root)||json_object_size(root)!=7)goto end;
    const json_t *car=json_object_get(root,"car"),*e=json_object_get(root,"err"),*acu=json_object_get(root,"acu"),*alw=json_object_get(root,"alw"),*adi=json_object_get(root,"adi"),*amp=json_object_get(root,"amp"),*fw=json_object_get(root,"fwv");
    if(!optional(car,6,&x.car_known,&x.car)||!optional(e,255,&x.error_known,&x.error)||!optional(acu,32,&x.allowed_known,&x.allowed)||!json_is_boolean(alw)||!json_is_boolean(adi)||!bounded_integer(amp,255,&x.requested)||!json_is_string(fw))goto end;
    const char *v=json_string_value(fw);size_t n=json_string_length(fw);
    if(!version_ok((const uint8_t*)v,n))goto end;
    x.alw=(uint8_t)json_is_true(alw);x.adi=(uint8_t)json_is_true(adi);x.shape=1;
    x.version_match=(uint8_t)(n==expected_len&&memcmp(v,*expected,n)==0);
    *out=x;ok=1;
end:
    json_decref(root);return (uint8_t)ok;
}
