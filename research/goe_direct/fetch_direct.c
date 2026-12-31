#define _POSIX_C_SOURCE 200809L
#include <curl/curl.h>
#include <arpa/inet.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <limits.h>

/* The only path/query constructed by this file. Never accept one from a caller. */
#define GOE_PATH "/api/status?filter=car,err,acu,alw,adi,amp,fwv"

#ifdef CAVE_GO_E_FIXTURE_TEST
/* Separate synthetic-fixture builds only; absent from production builds. */
#define URL "http://127.0.0.1:18766" GOE_PATH
#endif

static int initialized=0;

typedef struct {
 uint8_t body[1024];
 size_t used,header_bytes;
 unsigned status_lines,ct,cl,te,ce,done;
 size_t length;
 uint64_t deadline;
 /* Exact case-insensitive response-header names, NUL separated. */
 char seen[4096];
 size_t seen_used;
} Sink;

static uint64_t now_ms(void){
 struct timespec t;
 if(clock_gettime(CLOCK_MONOTONIC,&t)!=0)return UINT64_MAX;
 return (uint64_t)t.tv_sec*1000u+(uint64_t)t.tv_nsec/1000000u;
}

static int eq(const char *p,size_t n,const char *s){
 return n==strlen(s)&&strncasecmp(p,s,n)==0;
}

static int header_token(const char *p,size_t n){
 size_t i;
 if(!n)return 0;
 for(i=0;i<n;++i){
  unsigned char c=(unsigned char)p[i];
  if(c<=32||c>=127||strchr("()<>@,;:\\\"/[]?={}",c))return 0;
 }
 return 1;
}

/* Returns zero for a duplicate or exhausted storage; both fail closed. */
static int remember_header(Sink *x,const char *p,size_t n){
 char *s=x->seen,*end=x->seen+x->seen_used;
 if(n+1>sizeof x->seen-x->seen_used)return 0;
 while(s<end){
  size_t l=strlen(s);
  if(l==n&&strncasecmp(s,p,n)==0)return 0;
  s+=l+1;
 }
 memcpy(x->seen+x->seen_used,p,n);
 x->seen[x->seen_used+n]='\0';
 x->seen_used+=n+1;
 return 1;
}

static size_t headers(char *p,size_t s,size_t n,void *v){
 Sink *x=v;
 if(s&&n>SIZE_MAX/s)return 0;
 size_t k=s*n;
 if(k>4096-x->header_bytes||now_ms()>=x->deadline||x->done)return 0;
 x->header_bytes+=k;
 if(k<2||p[k-2]!='\r'||p[k-1]!='\n')return 0;
 k-=2;
 if(!k){x->done=1;return 2;}
 if(k>=5&&!memcmp(p,"HTTP/",5)){
  if(++x->status_lines!=1||k<13||memcmp(p,"HTTP/1.1 200 ",13)!=0)return 0;
  return k+2;
 }
 const char *colon=memchr(p,':',k);
 if(!colon||colon==p)return 0;
 size_t name=(size_t)(colon-p);
 const char *a=colon+1,*z=p+k;
 if(!header_token(p,name)||!remember_header(x,p,name))return 0;
 while(a<z&&(*a==' '||*a=='\t'))++a;
 while(z>a&&(z[-1]==' '||z[-1]=='\t'))--z;
 size_t len=(size_t)(z-a);

 /* Trailers would arrive after done and are never accepted. */
 if(eq(p,name,"Trailer"))return 0;
 if(eq(p,name,"Content-Type")){
  if(++x->ct!=1||(!eq(a,len,"application/json")&&!eq(a,len,"application/json; charset=utf-8")))return 0;
 }else if(eq(p,name,"Content-Length")){
  if(++x->cl!=1||x->te||!len)return 0;
  size_t val=0;
  for(size_t i=0;i<len;++i){
   if(a[i]<'0'||a[i]>'9'||val>1024)return 0;
   val=val*10+(unsigned)(a[i]-'0');
  }
  if(val>1024)return 0;
  x->length=val;
 }else if(eq(p,name,"Transfer-Encoding")){
  if(++x->te!=1||x->cl||!eq(a,len,"chunked"))return 0;
 }else if(eq(p,name,"Content-Encoding")){
  if(++x->ce!=1||!eq(a,len,"identity"))return 0;
 }
 return k+2;
}

static size_t body(char *p,size_t s,size_t n,void *v){
 Sink *x=v;
 if(s&&n>SIZE_MAX/s)return 0;
 size_t k=s*n;
 if(!x->done||now_ms()>=x->deadline||k>sizeof x->body-x->used)return 0;
 memcpy(x->body+x->used,p,k);
 x->used+=k;
 return k;
}

/* Internal fixed-target core. It is not a public generic-URL interface. */
static uint8_t goe_get_fixed(
 const char *url,const uint8_t expected_ip[4],long expected_port,
 uint8_t (*out)[1024],uint64_t *len
){
 if(!out||!len)return 0;
 memset(*out,0,1024);
 *len=0;
 if(!initialized)return 0;
 uint64_t start=now_ms();
 if(start>UINT64_MAX-200)return 0;
 Sink x={0};
 x.deadline=start+200;
 
 CURL *h=curl_easy_init();
 struct curl_slist *hs=NULL;
 int ok=0;
 if(!h)goto end;
 hs=curl_slist_append(NULL,"Connection: close");
 if(!hs)goto end;
 {
  struct curl_slist *next=
   curl_slist_append(hs,"Accept-Encoding: identity");
  if(!next)goto end;
  hs=next;
 }
 #define OPT(a,b) do {if(curl_easy_setopt(h,a,b)!=CURLE_OK)goto end;}while(0)
 OPT(CURLOPT_URL,url);
 OPT(CURLOPT_HTTPGET,1L);
 OPT(CURLOPT_PROTOCOLS_STR,"http");
 OPT(CURLOPT_PROXY,"");
 OPT(CURLOPT_NOPROXY,"*");
 OPT(CURLOPT_NETRC,(long)CURL_NETRC_IGNORED);
 OPT(CURLOPT_FOLLOWLOCATION,0L);
 OPT(CURLOPT_MAXREDIRS,0L);
 OPT(CURLOPT_IPRESOLVE,(long)CURL_IPRESOLVE_V4);
 OPT(CURLOPT_HTTP_VERSION,(long)CURL_HTTP_VERSION_1_1);
 OPT(CURLOPT_NOSIGNAL,1L);
 OPT(CURLOPT_FRESH_CONNECT,1L);
 OPT(CURLOPT_FORBID_REUSE,1L);
 OPT(CURLOPT_HTTPHEADER,hs);
 OPT(CURLOPT_HTTP_CONTENT_DECODING,0L);
 OPT(CURLOPT_HEADERFUNCTION,headers);
 OPT(CURLOPT_HEADERDATA,&x);
 OPT(CURLOPT_WRITEFUNCTION,body);
 OPT(CURLOPT_WRITEDATA,&x);
 uint64_t t=now_ms();
 if(t>=x.deadline)goto end;
 long left=(long)(x.deadline-t);
 OPT(CURLOPT_TIMEOUT_MS,left);
 OPT(CURLOPT_CONNECTTIMEOUT_MS,left<100?left:100L);
 if(curl_easy_perform(h)!=CURLE_OK)goto end;
 long status=0,port=0,connections=0,redirects=0;
 char *ip=NULL,*effective=NULL;
 uint8_t peer[4];
 if(curl_easy_getinfo(h,CURLINFO_RESPONSE_CODE,&status)!=CURLE_OK||
    curl_easy_getinfo(h,CURLINFO_PRIMARY_IP,&ip)!=CURLE_OK||
    curl_easy_getinfo(h,CURLINFO_PRIMARY_PORT,&port)!=CURLE_OK||
    curl_easy_getinfo(h,CURLINFO_NUM_CONNECTS,&connections)!=CURLE_OK||
    curl_easy_getinfo(h,CURLINFO_REDIRECT_COUNT,&redirects)!=CURLE_OK||
    curl_easy_getinfo(h,CURLINFO_EFFECTIVE_URL,&effective)!=CURLE_OK)
  goto end;
 if(status!=200||!ip||inet_pton(AF_INET,ip,peer)!=1||
    memcmp(peer,expected_ip,4)!=0||port!=expected_port||
    connections!=1||redirects||!effective||strcmp(effective,url))
  goto end;
 if(x.status_lines!=1||!x.done||x.ct!=1||(!x.cl&&!x.te)||
    (x.cl&&x.used!=x.length)||!x.used)
  goto end;
 ok=1;
 end:
 if(h)curl_easy_cleanup(h);
 curl_slist_free_all(hs);

 if(!ok||now_ms()>=x.deadline)return 0;
 memcpy(*out,x.body,x.used);
 *len=x.used;
 return 1;
}
#undef OPT

/* Rejects loopback, link-local, public, multicast and 255.255.255.255. */
static int rfc1918_allowed(const uint8_t ip[4],uint8_t prefix){
 if(!ip||prefix>30)return 0;
 int private_prefix=ip[0]==10?8:(ip[0]==172&&ip[1]>=16&&ip[1]<=31?12:(ip[0]==192&&ip[1]==168?16:0));
 if(!private_prefix||prefix<private_prefix)return 0;
 uint32_t addr=((uint32_t)ip[0]<<24)|((uint32_t)ip[1]<<16)|((uint32_t)ip[2]<<8)|ip[3];
 uint32_t hostmask=UINT32_MAX>>prefix;
 uint32_t host=addr&hostmask;
 return host!=0&&host!=hostmask;
}

/* Once during single-threaded initialization; global cleanup is owned by process. */
uint8_t cave_goe_direct_init(void){ if(initialized)return 1; if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK)return 0; initialized=1; return 1; }

/*
 * ipv4 must come from owner-approved native provisioning, never MCP/caller
 * strings. Port 80 and GOE_PATH are fixed here. The returned bytes are raw,
 * unauthenticated HTTP data, not measured power or proof of peer identity.
 */
uint8_t cave_goe_http_get_status(
 const uint8_t ipv4[4],uint8_t prefix,uint8_t (*out)[1024],uint64_t *len
){
 char url[160];
 int n;
 if(!out||!len)return 0;
 memset(*out,0,1024);
 *len=0;
 if(!rfc1918_allowed(ipv4,prefix))return 0;
 n=snprintf(url,sizeof url,"http://%u.%u.%u.%u%s",
            (unsigned)ipv4[0],(unsigned)ipv4[1],
            (unsigned)ipv4[2],(unsigned)ipv4[3],GOE_PATH);
 if(n<0||(size_t)n>=sizeof url)return 0;
 return goe_get_fixed(url,ipv4,80,out,len);
}

#ifdef CAVE_GO_E_FIXTURE_TEST
/* Original fixture symbol and endpoint, retained only for separate test builds. */
uint8_t cave_goe_http_get_loopback(uint8_t (*out)[1024],uint64_t *len){
 static const uint8_t loopback[4]={127,0,0,1};
 return goe_get_fixed(URL,loopback,18766,out,len);
}
#endif
