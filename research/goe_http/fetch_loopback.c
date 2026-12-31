#define _POSIX_C_SOURCE 200809L
#include <curl/curl.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <limits.h>
/* Research-only fixed loopback; no configurable endpoint or credentials. */
#define URL "http://127.0.0.1:18766/api/status?filter=car,err,acu,alw,adi,amp,fwv"
typedef struct {uint8_t body[1024];size_t used,header_bytes;unsigned status_lines,ct,cl,te,ce,done;size_t length;uint64_t deadline;} Sink;
static uint64_t now_ms(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t)!=0)return UINT64_MAX;return (uint64_t)t.tv_sec*1000u+(uint64_t)t.tv_nsec/1000000u;}
static int eq(const char *p,size_t n,const char *s){return n==strlen(s)&&strncasecmp(p,s,n)==0;}
static size_t headers(char *p,size_t s,size_t n,void *v){
 Sink *x=v;if(s&&n>SIZE_MAX/s)return 0;size_t k=s*n;
 if(k>4096-x->header_bytes||now_ms()>=x->deadline||x->done)return 0;
 x->header_bytes+=k;
 if(k<2||p[k-2]!='\r'||p[k-1]!='\n')return 0;
 k-=2;
 if(!k){x->done=1;return 2;}
 if(k>=5&&!memcmp(p,"HTTP/",5)){if(++x->status_lines!=1||k<13||memcmp(p,"HTTP/1.1 200 ",13)!=0)return 0;return k+2;}
 const char *colon=memchr(p,':',k);if(!colon||colon==p)return 0;
 size_t name=(size_t)(colon-p);const char *a=colon+1,*z=p+k;
 while(a<z&&(*a==' '||*a=='\t'))++a;while(z>a&&(z[-1]==' '||z[-1]=='\t'))--z;
 size_t len=(size_t)(z-a);
 if(eq(p,name,"Content-Type")){if(++x->ct!=1||!eq(a,len,"application/json"))return 0;}
 else if(eq(p,name,"Content-Length")){
  if(++x->cl!=1||x->te||!len)return 0;
  size_t val=0;for(size_t i=0;i<len;++i){if(a[i]<'0'||a[i]>'9'||val>1024)return 0;val=val*10+(unsigned)(a[i]-'0');}
  if(val>1024)return 0;x->length=val;
 }else if(eq(p,name,"Transfer-Encoding")){if(++x->te!=1||x->cl||!eq(a,len,"chunked"))return 0;}
 else if(eq(p,name,"Content-Encoding")){if(++x->ce!=1||!eq(a,len,"identity"))return 0;}
 return k+2;
}
static size_t body(char *p,size_t s,size_t n,void *v){
 Sink *x=v;if(s&&n>SIZE_MAX/s)return 0;size_t k=s*n;
 if(!x->done||now_ms()>=x->deadline||k>sizeof x->body-x->used)return 0;
 memcpy(x->body+x->used,p,k);x->used+=k;return k;
}
uint8_t cave_goe_http_get_loopback(uint8_t (*out)[1024],uint64_t *len){
 if(!out||!len)return 0;memset(*out,0,1024);*len=0;
 uint64_t start=now_ms();if(start>UINT64_MAX-200)return 0;
 Sink x={0};x.deadline=start+200;
 if(curl_global_init(CURL_GLOBAL_DEFAULT)!=CURLE_OK)return 0;
 CURL *h=curl_easy_init();struct curl_slist *hs=NULL;int ok=0;
 if(!h)goto end;hs=curl_slist_append(NULL,"Connection: close");if(!hs)goto end;
 #define OPT(a,b) do {if(curl_easy_setopt(h,a,b)!=CURLE_OK)goto end;}while(0)
 OPT(CURLOPT_URL,URL);OPT(CURLOPT_HTTPGET,1L);OPT(CURLOPT_PROTOCOLS_STR,"http");
 OPT(CURLOPT_PROXY,"");OPT(CURLOPT_NOPROXY,"*");OPT(CURLOPT_NETRC,CURL_NETRC_IGNORED);
 OPT(CURLOPT_FOLLOWLOCATION,0L);OPT(CURLOPT_MAXREDIRS,0L);OPT(CURLOPT_IPRESOLVE,CURL_IPRESOLVE_V4);
 OPT(CURLOPT_HTTP_VERSION,CURL_HTTP_VERSION_1_1);OPT(CURLOPT_NOSIGNAL,1L);
 OPT(CURLOPT_FRESH_CONNECT,1L);OPT(CURLOPT_FORBID_REUSE,1L);
 OPT(CURLOPT_HTTPHEADER,hs);OPT(CURLOPT_HTTP_CONTENT_DECODING,0L);
 OPT(CURLOPT_HEADERFUNCTION,headers);OPT(CURLOPT_HEADERDATA,&x);
 OPT(CURLOPT_WRITEFUNCTION,body);OPT(CURLOPT_WRITEDATA,&x);
 uint64_t t=now_ms();if(t>=x.deadline)goto end;
 long left=(long)(x.deadline-t);OPT(CURLOPT_TIMEOUT_MS,left);OPT(CURLOPT_CONNECTTIMEOUT_MS,left<100?left:100L);
 if(curl_easy_perform(h)!=CURLE_OK)goto end;
 long status=0,port=0,connections=0,redirects=0;char *ip=NULL,*url=NULL;
 if(curl_easy_getinfo(h,CURLINFO_RESPONSE_CODE,&status)!=CURLE_OK||curl_easy_getinfo(h,CURLINFO_PRIMARY_IP,&ip)!=CURLE_OK||curl_easy_getinfo(h,CURLINFO_PRIMARY_PORT,&port)!=CURLE_OK||curl_easy_getinfo(h,CURLINFO_NUM_CONNECTS,&connections)!=CURLE_OK||curl_easy_getinfo(h,CURLINFO_REDIRECT_COUNT,&redirects)!=CURLE_OK||curl_easy_getinfo(h,CURLINFO_EFFECTIVE_URL,&url)!=CURLE_OK)goto end;
 if(status!=200||!ip||strcmp(ip,"127.0.0.1")||port!=18766||connections!=1||redirects||!url||strcmp(url,URL))goto end;
 if(x.status_lines!=1||!x.done||x.ct!=1||(!x.cl&&!x.te)||(x.cl&&x.used!=x.length)||!x.used)goto end;
 ok=1;
 end:if(h)curl_easy_cleanup(h);curl_slist_free_all(hs);curl_global_cleanup();
 if(!ok||now_ms()>=x.deadline)return 0;
 memcpy(*out,x.body,x.used);*len=x.used;return 1;
}
