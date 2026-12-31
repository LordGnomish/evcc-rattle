#define CAVE_GO_E_FIXTURE_TEST 1
#include "fetch_direct.c"

#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

#define FIXTURE_PORT 18766

static const char expected_request[] =
 "GET /api/status?filter=car,err,acu,alw,adi,amp,fwv HTTP/1.1";

static const char ok_response[] =
 "HTTP/1.1 200 OK\r\n"
 "Content-Type: application/json\r\n"
 "Content-Length: 9\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

static const char malformed_status_response[] =
 "HTTP/1.1 2000 OK\r\n"
 "Content-Type: application/json\r\n"
 "Content-Length: 9\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

static const char duplicate_response[] =
 "HTTP/1.1 200 OK\r\n"
 "Content-Type: application/json\r\n"
 "X-Test: one\r\n"
 "X-Test: two\r\n"
 "Content-Length: 9\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

static const char framing_response[] =
 "HTTP/1.1 200 OK\r\n"
 "Content-Type: application/json\r\n"
 "Content-Length: 9\r\n"
 "Transfer-Encoding: chunked\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

static const char mime_response[] =
 "HTTP/1.1 200 OK\r\n"
 "Content-Type: application/json; charset=utf-8\r\n"
 "Content-Length: 9\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

static const char large_response[] =
 "HTTP/1.1 200 OK\r\n"
 "Content-Type: application/json\r\n"
 "Content-Length: 1025\r\n"
 "Connection: close\r\n"
 "\r\n";

static const char redirect_response[] =
 "HTTP/1.1 302 Found\r\n"
 "Location: http://127.0.0.1:18766/not-followed\r\n"
 "Content-Type: application/json\r\n"
 "Content-Length: 9\r\n"
 "Connection: close\r\n"
 "\r\n"
 "{\"car\":1}";

typedef struct {
 int listener;
 const char *response;
 int watch_second;
 int connections;
 char first[1024];
 char second[1024];
} Server;

static int make_listener(void){
 int fd=socket(AF_INET,SOCK_STREAM,0);
 int one=1;
 struct sockaddr_in a;
 if(fd<0)return -1;
 memset(&a,0,sizeof a);
 a.sin_family=AF_INET;
 a.sin_port=htons(FIXTURE_PORT);
 a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
 if(setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&one,sizeof one)!=0||
    bind(fd,(struct sockaddr *)&a,sizeof a)!=0||listen(fd,2)!=0){
  close(fd);
  return -1;
 }
 return fd;
}

static int read_request(int fd,char *buf,size_t cap){
 size_t used=0;
 while(used+1<cap){
  ssize_t n=recv(fd,buf+used,cap-1-used,0);
  if(n<=0)return -1;
  used+=(size_t)n;
  buf[used]='\0';
  if(strstr(buf,"\r\n\r\n"))return 0;
 }
 return -1;
}

static int send_all(int fd,const char *p,size_t n){
 while(n){
  ssize_t k=send(fd,p,n,0);
  if(k<=0)return -1;
  p+=k;
  n-=(size_t)k;
 }
 return 0;
}

static int accept_one(Server *s,int timeout_ms){
 struct pollfd p;
 struct timeval tv;
 int fd;
 p.fd=s->listener;
 p.events=POLLIN;
 p.revents=0;
 if(poll(&p,1,timeout_ms)<=0)return -1;
 fd=accept(s->listener,NULL,NULL);
 if(fd<0)return -1;
 tv.tv_sec=1;
 tv.tv_usec=0;
 (void)setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof tv);
 return fd;
}

static void save_request_line(char *dst,size_t cap,char *req){
 char *e=strstr(req,"\r\n");
 if(e)*e='\0';
 size_t n=strlen(req);
 if(n>=cap){dst[0]=0;return;}
 memcpy(dst,req,n+1);
}

static void *server_main(void *arg){
 Server *s=arg;
 int c=accept_one(s,1000);
 if(c>=0){
  char req[2048];
  s->connections=1;
  if(read_request(c,req,sizeof req)==0)
   save_request_line(s->first,sizeof s->first,req);
  (void)send_all(c,s->response,strlen(s->response));
  (void)close(c);
 }
 if(s->watch_second){
  c=accept_one(s,400);
  if(c>=0){
   char req[2048];
   s->connections++;
   if(read_request(c,req,sizeof req)==0)
    save_request_line(s->second,sizeof s->second,req);
   (void)send_all(c,ok_response,strlen(ok_response));
   (void)close(c);
  }
 }
 (void)close(s->listener);
 s->listener=-1;
 return NULL;
}

static int zeroed_failure(
 uint8_t rc,const uint8_t out[1024],uint64_t len
){
 size_t i;
 if(rc!=0||len!=0)return 0;
 for(i=0;i<1024;++i)if(out[i]!=0)return 0;
 return 1;
}

static int run_case(
 const char *name,const char *response,int watch_second,int expect_ok
){
 Server s;
 pthread_t th;
 uint8_t out[1024];
 uint64_t len=77;
 uint8_t rc;
 int pass,join_rc;
 memset(&s,0,sizeof s);
 s.response=response;
 s.watch_second=watch_second;
 s.listener=make_listener();
 if(s.listener<0){
  printf("%-24s FAIL (listener)\n",name);
  return 0;
 }
 if(pthread_create(&th,NULL,server_main,&s)!=0){
  close(s.listener);
  printf("%-24s FAIL (thread)\n",name);
  return 0;
 }
 memset(out,0xA5,sizeof out);
 rc=cave_goe_http_get_loopback(&out,&len);
 join_rc=pthread_join(th,NULL);
 if(expect_ok){
  static const char expected_body[]="{\"car\":1}";
  pass=rc==1&&len==strlen(expected_body)&&
       memcmp(out,expected_body,strlen(expected_body))==0;
 }else{
  pass=zeroed_failure(rc,out,len);
 }
 /* Every case must receipt the exact fixed status request line. */
 if(join_rc!=0||s.connections!=1||
    strcmp(s.first,expected_request)!=0)
  pass=0;
 if(watch_second&&s.second[0]!='\0')pass=0;
 printf("%-24s %s\n",name,pass?"ok":"FAIL");
 return pass;
}

static int test_address_filter(void){
 static const struct {
  uint8_t ip[4];
  int allowed;
 } cases[]={
  {{10,0,0,1},1},
  {{172,16,0,1},1},
  {{172,31,255,254},1},
  {{192,168,1,1},1},
  {{0,0,0,0},0},
  {{127,0,0,1},0},
  {{169,254,1,1},0},
  {{172,15,255,255},0},
  {{172,32,0,1},0},
  {{192,0,2,1},0},
  {{224,0,0,1},0},
  {{255,255,255,255},0}
 };
 size_t i;
 int pass=1;
 for(i=0;i<sizeof cases/sizeof cases[0];++i){
  if(rfc1918_allowed(cases[i].ip,24)!=cases[i].allowed)pass=0;
 }
 {
  uint8_t out[1024];
  uint64_t len=99;
  uint8_t rc;
  memset(out,0xA5,sizeof out);
  rc=cave_goe_http_get_status(NULL,24,&out,&len);
  if(!zeroed_failure(rc,out,len))pass=0;
 }
 printf("%-24s %s\n","address filter",pass?"ok":"FAIL");
 return pass;
}

int main(void){
 int pass=1;
 (void)signal(SIGPIPE,SIG_IGN);
 if(cave_goe_direct_init()!=1)return 1;
 pass&=test_address_filter();
 if(rfc1918_allowed((const uint8_t[]){192,168,1,0},24)||rfc1918_allowed((const uint8_t[]){192,168,1,255},24)||rfc1918_allowed((const uint8_t[]){192,168,1,1},8)||rfc1918_allowed((const uint8_t[]){10,0,0,1},32))return 1;
 pass&=run_case("exact status receipt",ok_response,0,1);
 pass&=run_case("malformed 2000 status",malformed_status_response,0,0);
 pass&=run_case("duplicate header",duplicate_response,0,0);
 pass&=run_case("conflicting framing",framing_response,0,0);
 pass&=run_case("UTF-8 JSON MIME",mime_response,0,1);
 pass&=run_case("oversize body",large_response,0,0);
 pass&=run_case("redirect not followed",redirect_response,1,0);
 return pass?0:1;
}
