// End-to-end test of native/relay.h: one process plays the DirectPlay host,
// another the joiner. Each calls the hooked Winsock functions exactly as the
// DirectPlay TCP/IP service provider would (listen, connect, accept, reverse
// connect, UDP sendto/recvfrom). tests/test_relay_client.py runs both processes
// against server/relay.py.
//   relay_client_test.exe host   <relay host:port>
//   relay_client_test.exe joiner <relay host:port> <host address>
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _CRT_SECURE_NO_WARNINGS
#include <winsock2.h>
#include <ws2tcpip.h>
#include <iphlpapi.h>
#include <windows.h>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <map>
#include <set>
#include <string>
#include <vector>
std::wstring root=L".";
#include "../native/relay.h"

static int failures=0;
#define CHECK(c,what) do{if(c)printf("PASS %s\n",what);else{printf("FAIL %s (error %d)\n",what,WSAGetLastError());failures++;}fflush(stdout);}while(0)
sockaddr_in at(const char* ip,uint16_t port){sockaddr_in a{};a.sin_family=AF_INET;a.sin_port=htons(port);a.sin_addr.s_addr=inet_addr(ip);return a;}
sockaddr_in any(uint16_t port){sockaddr_in a{};a.sin_family=AF_INET;a.sin_port=htons(port);return a;}
std::string ipOf(const sockaddr_in& a){return inet_ntoa(a.sin_addr);}
bool exact(SOCKET s,const char* text){size_t n=strlen(text);std::string got(n,'\0');return relay::recvAll(s,&got[0],(int)n)&&got==text;}
SOCKET listenOn(uint16_t port){SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);sockaddr_in a=any(port);relay::hookBind(s,(sockaddr*)&a,sizeof a);relay::hookListen(s,8);return s;}
SOCKET udpOn(uint16_t port){SOCKET s=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);sockaddr_in a=any(port);relay::hookBind(s,(sockaddr*)&a,sizeof a);return s;}
void timeout(SOCKET s){DWORD ms=8000;setsockopt(s,SOL_SOCKET,SO_RCVTIMEO,(const char*)&ms,sizeof ms);}

int main(int argc,char** argv){
 if(argc<3)return 2;
 std::string role=argv[1];
 std::wstring spec(argv[2],argv[2]+strlen(argv[2]));SetEnvironmentVariableW(L"MYTH_RELAY",spec.c_str());
 root=role=="host"?L"host-log":L"joiner-log";CreateDirectoryW(root.c_str(),nullptr);
 WSADATA wsa;WSAStartup(MAKEWORD(2,2),&wsa);
 relay::start();
 for(int i=0;i<200&&!relay::online;++i)Sleep(50);
 CHECK(relay::online,"relay control connection");
 std::string me=inet_ntoa(relay::seenAddress);
 if(role=="host"){
  SOCKET listener=listenOn(2300),udp=udpOn(2301);timeout(udp);
  Sleep(300);printf("READY %s\n",me.c_str());fflush(stdout);
  sockaddr_in peer{};int n=sizeof peer;SOCKET c=relay::hookAccept(listener,(sockaddr*)&peer,&n);timeout(c);
  CHECK(c!=INVALID_SOCKET&&ntohl(peer.sin_addr.s_addr)>>24!=127,"host accepts the joiner with the joiner's relay address");
  printf("peer %s\n",ipOf(peer).c_str());
  sockaddr_in named{};n=sizeof named;CHECK(relay::hookGetPeerName(c,(sockaddr*)&named,&n)==0&&named.sin_addr.s_addr==peer.sin_addr.s_addr,"getpeername matches accept");
  CHECK(exact(c,"hello host"),"host receives joiner data");
  CHECK(relay::sendAll(c,"welcome",7),"host replies");
  // DirectPlay connects back to the joiner's listening port.
  SOCKET back=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);timeout(back);sockaddr_in to=peer;to.sin_port=htons(2350);
  CHECK(relay::hookConnect(back,(sockaddr*)&to,sizeof to)==0,"host connects back to the joiner");
  CHECK(relay::sendAll(back,"reverse",7),"host sends on the reverse connection");
  char buffer[64];sockaddr_in from{};int fromLength=sizeof from;
  int got=relay::hookRecvFrom(udp,buffer,sizeof buffer,0,(sockaddr*)&from,&fromLength);
  CHECK(got==4&&!memcmp(buffer,"ping",4)&&from.sin_addr.s_addr==peer.sin_addr.s_addr&&ntohs(from.sin_port)==2351,"host receives the joiner's datagram from the joiner's address");
  CHECK(relay::hookSendTo(udp,"pong",4,0,(sockaddr*)&from,sizeof from)==4,"host answers the datagram");
  CHECK(exact(c,"bye"),"joiner finishes");
  Sleep(500);
 }else{
  if(argc<4)return 2;
  SOCKET listener=listenOn(2350),udp=udpOn(2351);timeout(udp);Sleep(300);
  SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);timeout(s);sockaddr_in host=at(argv[3],2300);
  CHECK(relay::hookConnect(s,(sockaddr*)&host,sizeof host)==0,"joiner connects to the host address");
  sockaddr_in named{};int n=sizeof named;
  CHECK(relay::hookGetPeerName(s,(sockaddr*)&named,&n)==0&&named.sin_addr.s_addr==host.sin_addr.s_addr&&named.sin_port==host.sin_port,"joiner's getpeername reports the host");
  CHECK(relay::sendAll(s,"hello host",10),"joiner sends");
  CHECK(exact(s,"welcome"),"joiner receives the host reply");
  sockaddr_in peer{};n=sizeof peer;SOCKET back=relay::hookAccept(listener,(sockaddr*)&peer,&n);timeout(back);
  CHECK(back!=INVALID_SOCKET&&peer.sin_addr.s_addr==host.sin_addr.s_addr,"joiner accepts the host's reverse connection from the host address");
  CHECK(exact(back,"reverse"),"joiner receives on the reverse connection");
  sockaddr_in udpHost=at(argv[3],2301);
  CHECK(relay::hookSendTo(udp,"ping",4,0,(sockaddr*)&udpHost,sizeof udpHost)==4,"joiner sends a datagram");
  char buffer[64];sockaddr_in from{};int fromLength=sizeof from;
  int got=relay::hookRecvFrom(udp,buffer,sizeof buffer,0,(sockaddr*)&from,&fromLength);
  CHECK(got==4&&!memcmp(buffer,"pong",4)&&from.sin_addr.s_addr==host.sin_addr.s_addr&&ntohs(from.sin_port)==2301,"joiner receives the reply from the host address");
  // A destination that is not a relay player is reached directly through the bridge.
  SOCKET local=listenOn(2390);sockaddr_in nonPlayer=at("127.0.0.1",2390);
  SOCKET d=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
  CHECK(relay::hookConnect(d,(sockaddr*)&nonPlayer,sizeof nonPlayer)==0,"loopback destinations bypass the relay");
  closesocket(d);closesocket(local);
  CHECK(relay::sendAll(s,"bye",3),"joiner finishes");
  Sleep(500);
 }
 printf("DONE %d\n",failures);fflush(stdout);
 return failures?1:0;
}
