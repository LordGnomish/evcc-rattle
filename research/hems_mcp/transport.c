
/* Research-only bounded MCP stdio transport using Jansson, no handwritten JSON.
 * Native Rattle owns HEMS scoped budget decisions; C only parses,
 * frames and serializes. No file paths, network or device access. */
#include <jansson.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {uint8_t scenario;} HemsMcpRequest;
static json_t *pending_id=NULL;
static int legacy_initialized=0, legacy_negotiated=0;

static int output(json_t *id,json_t *value,int error) {
    json_t *envelope=json_object();
    if(!envelope||!value){json_decref(envelope);json_decref(value);return 0;}
    int ok=json_object_set_new(envelope,"jsonrpc",json_string("2.0"))==0 &&
           json_object_set(envelope,"id",id?id:json_null())==0 &&
           json_object_set(envelope,error?"error":"result",value)==0;
    json_decref(value);
    char *text=ok?json_dumps(envelope,JSON_COMPACT|JSON_ENCODE_ANY):NULL;
    json_decref(envelope);
    if(!text)return 0;
    ok=fputs(text,stdout)>=0 && fputc('\n',stdout)!=EOF && fflush(stdout)==0;
    free(text);return ok;
}
static int rpc_error(json_t *id,int code,const char *msg){
    return output(id,json_pack("{s:i,s:s}","code",code,"message",msg),1);
}
static int tool_error(json_t *id){
    return output(id,json_pack("{s:b,s:[{s:s,s:s}]}","isError",1,"content","type","text","text","invalid synthetic HEMS scenario or tool"),0);
}
static int exact_string(json_t *v,const char *wanted){
    return json_is_string(v)&&json_string_length(v)==strlen(wanted)&&memcmp(json_string_value(v),wanted,strlen(wanted))==0;
}
static int valid_id(json_t *id){
    return json_is_integer(id)||(json_is_string(id)&&json_string_length(id)>0&&json_string_length(id)<=128);
}
static const char *tools_json="{\"tools\":[{\"name\":\"hems_slot_preview\",\"description\":\"Read-only preview of synthetic whole-slot energy policy; no device commands\",\"inputSchema\":{\"type\":\"object\",\"properties\":{\"scenario\":{\"type\":\"string\",\"enum\":[\"nominal\",\"island\",\"stale\",\"over_budget\",\"wrong_lease\",\"cutover\",\"ev_nominal\",\"ev_wrong_pair\",\"ev_no_meter\",\"ev_stale\",\"ev_limit\",\"ev_island\",\"ev_unsafe_phase\",\"ev_over_budget\",\"ev_receipt_mismatch\",\"ev_pair_epoch\"]}},\"required\":[\"scenario\"],\"additionalProperties\":false},\"annotations\":{\"readOnlyHint\":true,\"destructiveHint\":false,\"idempotentHint\":true,\"openWorldHint\":false}}]}";
static int modern(json_t *params){
    json_t *m=json_object_get(params,"_meta");
    return json_is_object(m)&&exact_string(json_object_get(m,"io.modelcontextprotocol/protocolVersion"),"2026-07-28")&&json_is_object(json_object_get(m,"io.modelcontextprotocol/clientCapabilities"));
}
static int decode_args(json_t *params,HemsMcpRequest *r){
    json_t *args=json_object_get(params,"arguments");
    if(!json_is_object(args)||json_object_size(args)!=1)return 0;
    json_t *v=json_object_get(args,"scenario");
    if(exact_string(v,"nominal"))r->scenario=1;
    else if(exact_string(v,"island"))r->scenario=2;
    else if(exact_string(v,"stale"))r->scenario=3;
    else if(exact_string(v,"over_budget"))r->scenario=4;
    else if(exact_string(v,"wrong_lease"))r->scenario=5;
    else if(exact_string(v,"cutover"))r->scenario=6;
    else if(exact_string(v,"ev_nominal"))r->scenario=10;
    else if(exact_string(v,"ev_wrong_pair"))r->scenario=11;
    else if(exact_string(v,"ev_no_meter"))r->scenario=12;
    else if(exact_string(v,"ev_stale"))r->scenario=13;
    else if(exact_string(v,"ev_limit"))r->scenario=14;
    else if(exact_string(v,"ev_island"))r->scenario=15;
    else if(exact_string(v,"ev_unsafe_phase"))r->scenario=16;
    else if(exact_string(v,"ev_over_budget"))r->scenario=17;
    else if(exact_string(v,"ev_receipt_mismatch"))r->scenario=18;
    else if(exact_string(v,"ev_pair_epoch"))r->scenario=19;
    else return 0;
    return 1;
}
/* returns 0 EOF, 1 valid typed request, 2 handled protocol message,
 * 3 unrecoverable input/output. Never retains the borrowed output pointer. */
uint8_t cave_mcp_next(HemsMcpRequest *req) {
    if(!req||pending_id)return 3;
    char line[4096];size_t n=0;int ch;
    while((ch=fgetc(stdin))!=EOF && ch!='\n') {
        if(n==sizeof line)return 3; /* close overlong session without allocating */
        line[n++]=(char)ch;
    }
    if(ch==EOF&&ferror(stdin))return 3;
    if(!n&&ch==EOF)return 0;
    if(!n)return 2;
    json_error_t err;json_t *root=json_loadb(line,n,JSON_REJECT_DUPLICATES,&err);
    if(!root)return rpc_error(NULL,-32700,"Invalid JSON")?2:3;
    json_t *id=json_object_get(root,"id"),*method=json_object_get(root,"method"),*params=json_object_get(root,"params");
    uint8_t result=2;
    if(!json_is_object(root)||!exact_string(json_object_get(root,"jsonrpc"),"2.0")||!json_is_string(method)||(id&&!valid_id(id))) {
        result=rpc_error(NULL,-32600,"Invalid request")?2:3;goto finish;
    }
    if(!id) {
        if(exact_string(method,"notifications/initialized")&&legacy_negotiated)legacy_initialized=1;
        goto finish; /* notifications never receive replies */
    }
    if(exact_string(method,"initialize")) {
        if(legacy_negotiated||!json_is_object(params)||!json_is_object(json_object_get(params,"clientInfo"))||!json_is_object(json_object_get(params,"capabilities"))||!json_is_string(json_object_get(params,"protocolVersion"))) {
            result=rpc_error(id,-32602,"Invalid initialize")?2:3;goto finish;
        }
        legacy_negotiated=1;
        result=output(id,json_loads("{\"protocolVersion\":\"2025-11-25\",\"capabilities\":{\"tools\":{\"listChanged\":false}},\"serverInfo\":{\"name\":\"evcc-hems-research\",\"version\":\"0.1.0\"}}",0,NULL),0)?2:3;
        goto finish;
    }
    if(exact_string(method,"ping")){result=output(id,json_object(),0)?2:3;goto finish;}
    if(!legacy_initialized&&!modern(params)){result=rpc_error(id,-32600,"Initialize or modern protocol metadata required")?2:3;goto finish;}
    if(exact_string(method,"tools/list")) {
        result=output(id,json_loads(tools_json,JSON_REJECT_DUPLICATES,NULL),0)?2:3;goto finish;
    }
    if(exact_string(method,"tools/call")) {
        if(!json_is_object(params)||!exact_string(json_object_get(params,"name"),"hems_slot_preview")||!decode_args(params,req)){
            result=tool_error(id)?2:3;goto finish;
        }
        pending_id=json_incref(id);result=1;goto finish;
    }
    result=rpc_error(id,-32601,"Method not found")?2:3;
finish:
    json_decref(root);return result;
}
uint8_t cave_mcp_reply(uint8_t status,uint64_t total_w,uint64_t total_wh,uint64_t p0,uint64_t p1,uint64_t p2,uint64_t dc,uint64_t generation,uint64_t expires){
    if(!pending_id)return 0;
    char body[512];
    int n=snprintf(body,sizeof body,"{\"status\":%u,\"total_w\":%llu,\"total_wh\":%llu,\"phase_ma\":[%llu,%llu,%llu],\"discretionary_dc_wh\":%llu,\"generation\":%llu,\"expires\":%llu,\"trusted\":false,\"mode\":\"synthetic_hems_preview\"}",(unsigned)status,(unsigned long long)total_w,(unsigned long long)total_wh,(unsigned long long)p0,(unsigned long long)p1,(unsigned long long)p2,(unsigned long long)dc,(unsigned long long)generation,(unsigned long long)expires);
    json_t *id=pending_id;pending_id=NULL;
    int ok=n>0&&(size_t)n<sizeof body&&output(id,json_pack("{s:[{s:s,s:s}]}","content","type","text","text",body),0);
    json_decref(id);return (uint8_t)ok;
}
