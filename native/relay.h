// ---- DirectPlay connection relay (players behind routers) -----------------
// DirectPlay 4's TCP/IP service provider (dpwsockx.dll) connects in both
// directions, so a player behind a router without port forwarding can neither
// host nor join. This client keeps one control connection to the relay
// (server/relay.py) and virtualises only DirectPlay's own sockets:
//   * outbound TCP: connect() goes to a local bridge; the bridge opens a relay
//     stream to the addressed player (or connects directly if that address is
//     not a relay player);
//   * inbound TCP: the relay announces a stream; we connect it to our own
//     DirectPlay listener on 127.0.0.1 and report the remote player's address
//     from accept()/getpeername();
//   * UDP: sendto() travels inside the control connection; received datagrams
//     are delivered to the bound DirectPlay port from a per-sender 127.0.0.1
//     helper socket, and recvfrom() reports the remote player's address.
// Only the import tables of the DirectPlay modules are patched; the game's own
// HQ net sockets and every other module use Winsock unchanged. Without a relay
// connection every hook passes straight through.
// Winsock headers are included at the top of replay.cpp (outside the anonymous namespace).
#pragma comment(lib,"ws2_32.lib")
#pragma comment(lib,"iphlpapi.lib")

namespace relay {
enum : uint8_t {HELLO=1,WELCOME,PORTS,DGRAM,NOPEER,INCOMING,OPEN,ACCEPT,RESULT,PING,PONG};
constexpr uint16_t protocol=1;
constexpr int maxDatagram=8192;
bool enabled=false;
volatile bool online=false;
std::string serverHost;uint16_t serverPort=0;in_addr serverAddress{};
CRITICAL_SECTION lock,sendLock,logLock;
SOCKET control=INVALID_SOCKET;
uint32_t clientId=0;uint8_t secret[16]{};in_addr seenAddress{};
uint16_t bridgePort=0;
std::set<uint16_t> tcpPorts,udpPorts;
std::map<uint16_t,sockaddr_in> outbound;          // local port of a bridged DirectPlay socket -> real destination
std::map<SOCKET,sockaddr_in> peerOf;              // DirectPlay sockets whose peer address is virtual
std::map<uint16_t,sockaddr_in> inboundByPort;     // our 127.0.0.1 source port -> remote player
std::map<uint64_t,SOCKET> helpers;                // remote player ip:port -> 127.0.0.1 helper socket
std::map<uint16_t,sockaddr_in> helperPeer;        // helper port -> remote player
std::map<uint64_t,DWORD> noPeer;                  // (ip<<8|kind) -> retry tick
std::set<HMODULE> patchedModules;

void log(const char* format,...){
 if(root.empty())return;
 EnterCriticalSection(&logLock);
 static long written=0;
 if(written<(1<<20))if(FILE* f=_wfopen((root+L"\\relay-log.txt").c_str(),L"ab")){
  SYSTEMTIME t;GetLocalTime(&t);written+=fprintf(f,"%02d:%02d:%02d.%03d ",t.wHour,t.wMinute,t.wSecond,t.wMilliseconds);
  va_list args;va_start(args,format);written+=vfprintf(f,format,args);va_end(args);fputs("\r\n",f);fclose(f);
 }
 LeaveCriticalSection(&logLock);
}
const char* text(const sockaddr_in& a){static thread_local char b[32];snprintf(b,sizeof b,"%u.%u.%u.%u:%u",a.sin_addr.S_un.S_un_b.s_b1,a.sin_addr.S_un.S_un_b.s_b2,a.sin_addr.S_un.S_un_b.s_b3,a.sin_addr.S_un.S_un_b.s_b4,ntohs(a.sin_port));return b;}
sockaddr_in loopback(uint16_t port){sockaddr_in a{};a.sin_family=AF_INET;a.sin_port=htons(port);a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);return a;}
bool isLoopback(const sockaddr_in& a){return (ntohl(a.sin_addr.s_addr)>>24)==127;}
uint16_t localPort(SOCKET s){sockaddr_in a{};int n=sizeof a;return getsockname(s,(sockaddr*)&a,&n)==0?ntohs(a.sin_port):0;}
// Addresses DirectPlay may reach without the relay: loopback, broadcast, the relay itself.
bool direct(const sockaddr_in& a,int kind){
 uint32_t ip=ntohl(a.sin_addr.s_addr);
 if(!online||isLoopback(a)||ip==0||ip==0xffffffff||(ip&0xff)==0xff||a.sin_addr.s_addr==serverAddress.s_addr)return true;
 EnterCriticalSection(&lock);auto it=noPeer.find(((uint64_t)a.sin_addr.s_addr<<8)|kind);bool skip=it!=noPeer.end()&&(int)(GetTickCount()-it->second)<0;LeaveCriticalSection(&lock);
 return skip;
}

// ---- framing on blocking sockets ----------------------------------------
bool sendAll(SOCKET s,const void* data,int size){const char* p=(const char*)data;while(size>0){int n=send(s,p,size,0);if(n<=0)return false;p+=n;size-=n;}return true;}
bool recvAll(SOCKET s,void* data,int size){char* p=(char*)data;while(size>0){int n=recv(s,p,size,0);if(n<=0)return false;p+=n;size-=n;}return true;}
std::vector<uint8_t> frameOf(uint8_t kind,const void* payload,size_t size){
 std::vector<uint8_t> f(5+size);uint32_t length=(uint32_t)size+1;memcpy(f.data(),&length,4);f[4]=kind;if(size)memcpy(f.data()+5,payload,size);return f;
}
bool sendFrame(SOCKET s,uint8_t kind,const void* payload,size_t size){auto f=frameOf(kind,payload,size);return sendAll(s,f.data(),(int)f.size());}
bool sendControl(uint8_t kind,const void* payload,size_t size){
 EnterCriticalSection(&sendLock);bool ok=control!=INVALID_SOCKET&&sendFrame(control,kind,payload,size);LeaveCriticalSection(&sendLock);return ok;
}
bool readFrame(SOCKET s,uint8_t& kind,std::vector<uint8_t>& payload){
 uint32_t length=0;if(!recvAll(s,&length,4)||length<1||length>16384)return false;
 std::vector<uint8_t> body(length);if(!recvAll(s,body.data(),(int)length))return false;
 kind=body[0];payload.assign(body.begin()+1,body.end());return true;
}
void sendPorts(){
 std::vector<uint8_t> p;
 EnterCriticalSection(&lock);
 auto put=[&](const std::set<uint16_t>& ports){uint16_t n=(uint16_t)std::min<size_t>(ports.size(),64);p.push_back((uint8_t)n);p.push_back((uint8_t)(n>>8));size_t i=0;for(uint16_t port:ports){if(i++==n)break;p.push_back((uint8_t)port);p.push_back((uint8_t)(port>>8));}};
 put(tcpPorts);put(udpPorts);
 LeaveCriticalSection(&lock);
 if(online)sendControl(PORTS,p.data(),p.size());
}
// DirectPlay may have opened its ports before its import table was patched (or
// through calls not hooked here). The process's own listening TCP ports and UDP
// ports bound to all interfaces are DirectPlay's: the bridge and the 127.0.0.1
// helper sockets are bound to loopback, and the game's lobby sockets do not listen.
void scanPorts(){
 std::set<uint16_t> tcp,udp;DWORD pid=GetCurrentProcessId();
 std::vector<uint8_t> buffer(1<<16);DWORD size=(DWORD)buffer.size();
 if(GetExtendedTcpTable(buffer.data(),&size,FALSE,AF_INET,TCP_TABLE_OWNER_PID_LISTENER,0)==NO_ERROR){
  auto table=(MIB_TCPTABLE_OWNER_PID*)buffer.data();
  for(DWORD i=0;i<table->dwNumEntries;++i){auto& row=table->table[i];if(row.dwOwningPid==pid&&row.dwLocalAddr==INADDR_ANY)tcp.insert(ntohs((uint16_t)row.dwLocalPort));}
 }
 size=(DWORD)buffer.size();
 if(GetExtendedUdpTable(buffer.data(),&size,FALSE,AF_INET,UDP_TABLE_OWNER_PID,0)==NO_ERROR){
  auto table=(MIB_UDPTABLE_OWNER_PID*)buffer.data();
  for(DWORD i=0;i<table->dwNumEntries;++i){auto& row=table->table[i];if(row.dwOwningPid==pid&&row.dwLocalAddr==INADDR_ANY)udp.insert(ntohs((uint16_t)row.dwLocalPort));}
 }
 bool changed=false;
 EnterCriticalSection(&lock);
 for(uint16_t p:tcp)if(tcpPorts.insert(p).second){changed=true;log("listening tcp port %u found",p);}
 for(uint16_t p:udp)if(udpPorts.insert(p).second){changed=true;log("udp port %u found",p);}
 LeaveCriticalSection(&lock);
 if(changed)sendPorts();
}
SOCKET connectRelay(){
 SOCKET s=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);if(s==INVALID_SOCKET)return s;
 sockaddr_in a{};a.sin_family=AF_INET;a.sin_port=htons(serverPort);a.sin_addr=serverAddress;
 BOOL on=TRUE;setsockopt(s,IPPROTO_TCP,TCP_NODELAY,(const char*)&on,sizeof on);
 if(connect(s,(sockaddr*)&a,sizeof a)!=0){closesocket(s);return INVALID_SOCKET;}
 return s;
}
// Copy bytes both ways until both directions have ended.
void splice(SOCKET a,SOCKET b){
 BOOL on=TRUE;setsockopt(a,IPPROTO_TCP,TCP_NODELAY,(const char*)&on,sizeof on);setsockopt(b,IPPROTO_TCP,TCP_NODELAY,(const char*)&on,sizeof on);
 bool openA=true,openB=true;char buffer[16384];
 while(openA||openB){
  fd_set set;FD_ZERO(&set);if(openA)FD_SET(a,&set);if(openB)FD_SET(b,&set);
  if(select(0,&set,nullptr,nullptr,nullptr)<=0)break;
  for(int side=0;side<2;++side){
   SOCKET from=side?b:a,to=side?a:b;bool& open=side?openB:openA;
   if(!open||!FD_ISSET(from,&set))continue;
   int n=recv(from,buffer,sizeof buffer,0);
   if(n<=0){open=false;shutdown(to,SD_SEND);continue;}
   if(!sendAll(to,buffer,n)){openA=openB=false;}
  }
 }
 closesocket(a);closesocket(b);
}

// ---- outbound TCP: local bridge ------------------------------------------
struct Bridged{SOCKET local;sockaddr_in destination;uint16_t sourcePort;};
DWORD WINAPI openStream(void* p){
 Bridged job=*(Bridged*)p;delete (Bridged*)p;
 SOCKET r=connectRelay();
 if(r!=INVALID_SOCKET){
  uint8_t open[28];memcpy(open,&clientId,4);memcpy(open+4,secret,16);memcpy(open+20,&job.destination.sin_addr,4);
  uint16_t ports[2]={ntohs(job.destination.sin_port),job.sourcePort};memcpy(open+24,ports,4);
  uint8_t kind=0;std::vector<uint8_t> result;
  if(sendFrame(r,OPEN,open,sizeof open)&&readFrame(r,kind,result)&&kind==RESULT&&result.size()==1&&result[0]==1){
   log("tcp %u -> %s via relay",job.sourcePort,text(job.destination));splice(job.local,r);return 0;
  }
  closesocket(r);
 }
 // Not a relay player (or the relay is unreachable): connect directly.
 SOCKET d=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);u_long nonblocking=1;ioctlsocket(d,FIONBIO,&nonblocking);
 connect(d,(sockaddr*)&job.destination,sizeof job.destination);
 fd_set w,e;FD_ZERO(&w);FD_ZERO(&e);FD_SET(d,&w);FD_SET(d,&e);timeval timeout{5,0};
 if(select(0,nullptr,&w,&e,&timeout)==1&&FD_ISSET(d,&w)){nonblocking=0;ioctlsocket(d,FIONBIO,&nonblocking);log("tcp %u -> %s direct",job.sourcePort,text(job.destination));splice(job.local,d);return 0;}
 log("tcp %u -> %s failed",job.sourcePort,text(job.destination));closesocket(d);closesocket(job.local);return 0;
}
DWORD WINAPI bridgeThread(void* p){
 SOCKET listener=(SOCKET)(uintptr_t)p;
 for(;;){
  sockaddr_in peer{};int n=sizeof peer;SOCKET c=accept(listener,(sockaddr*)&peer,&n);
  if(c==INVALID_SOCKET){Sleep(100);continue;}
  uint16_t port=ntohs(peer.sin_port);sockaddr_in destination{};bool found=false;
  for(int wait=0;wait<200&&!found;++wait){EnterCriticalSection(&lock);auto it=outbound.find(port);if(it!=outbound.end()){destination=it->second;outbound.erase(it);found=true;}LeaveCriticalSection(&lock);if(!found)Sleep(10);}
  if(!found){closesocket(c);continue;}
  HANDLE t=CreateThread(nullptr,0,openStream,new Bridged{c,destination,port},0,nullptr);if(t)CloseHandle(t);else closesocket(c);
 }
}

// ---- inbound TCP ------------------------------------------------------------
struct Incoming{uint32_t id;sockaddr_in remote;uint16_t port;};
DWORD WINAPI acceptStream(void* p){
 Incoming job=*(Incoming*)p;delete (Incoming*)p;
 SOCKET r=connectRelay();if(r==INVALID_SOCKET)return 0;
 uint8_t accept[24];memcpy(accept,&clientId,4);memcpy(accept+4,secret,16);memcpy(accept+20,&job.id,4);
 uint8_t kind=0;std::vector<uint8_t> result;
 if(!sendFrame(r,ACCEPT,accept,sizeof accept)||!readFrame(r,kind,result)||kind!=RESULT||result.size()!=1||result[0]!=1){closesocket(r);return 0;}
 SOCKET local=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);sockaddr_in any=loopback(0);
 if(bind(local,(sockaddr*)&any,sizeof any)!=0){closesocket(local);closesocket(r);return 0;}
 uint16_t source=localPort(local);
 EnterCriticalSection(&lock);inboundByPort[source]=job.remote;LeaveCriticalSection(&lock);
 sockaddr_in target=loopback(job.port);
 if(connect(local,(sockaddr*)&target,sizeof target)!=0){log("tcp from %s: local port %u refused",text(job.remote),job.port);closesocket(local);closesocket(r);return 0;}
 log("tcp from %s -> local %u via relay",text(job.remote),job.port);
 splice(local,r);
 EnterCriticalSection(&lock);inboundByPort.erase(source);LeaveCriticalSection(&lock);
 return 0;
}

// ---- inbound UDP --------------------------------------------------------------
void deliver(const sockaddr_in& remote,uint16_t port,const uint8_t* data,int size){
 EnterCriticalSection(&lock);
 bool bound=udpPorts.count(port)>0;
 uint64_t key=((uint64_t)remote.sin_addr.s_addr<<16)|remote.sin_port;SOCKET helper=INVALID_SOCKET;
 auto it=helpers.find(key);
 if(bound&&it==helpers.end()&&helpers.size()<256){
  helper=socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);sockaddr_in any=loopback(0);
  if(helper!=INVALID_SOCKET&&bind(helper,(sockaddr*)&any,sizeof any)==0){helpers[key]=helper;helperPeer[localPort(helper)]=remote;}
  else if(helper!=INVALID_SOCKET){closesocket(helper);helper=INVALID_SOCKET;}
 }else if(it!=helpers.end())helper=it->second;
 LeaveCriticalSection(&lock);
 if(!bound||helper==INVALID_SOCKET)return;
 sockaddr_in target=loopback(port);sendto(helper,(const char*)data,size,0,(sockaddr*)&target,sizeof target);
}

// ---- control connection -------------------------------------------------------
void handle(uint8_t kind,const std::vector<uint8_t>& p){
 if(kind==DGRAM&&p.size()>=8){
  sockaddr_in remote{};remote.sin_family=AF_INET;memcpy(&remote.sin_addr,p.data(),4);uint16_t ports[2];memcpy(ports,p.data()+4,4);remote.sin_port=htons(ports[0]);
  deliver(remote,ports[1],p.data()+8,(int)p.size()-8);
 }else if(kind==NOPEER&&p.size()>=5){
  uint32_t ip;memcpy(&ip,p.data(),4);
  EnterCriticalSection(&lock);noPeer[((uint64_t)ip<<8)|p[4]]=GetTickCount()+30000;LeaveCriticalSection(&lock);
  sockaddr_in a{};a.sin_addr.s_addr=ip;log("%s is not a relay player (%s): direct",text(a),p[4]?"tcp":"udp");
 }else if(kind==INCOMING&&p.size()>=12){
  Incoming* job=new Incoming{};memcpy(&job->id,p.data(),4);job->remote.sin_family=AF_INET;memcpy(&job->remote.sin_addr,p.data()+4,4);
  uint16_t ports[2];memcpy(ports,p.data()+8,4);job->remote.sin_port=htons(ports[0]);job->port=ports[1];
  EnterCriticalSection(&lock);bool listening=tcpPorts.count(job->port)>0;LeaveCriticalSection(&lock);
  if(!listening){scanPorts();EnterCriticalSection(&lock);listening=tcpPorts.count(job->port)>0;LeaveCriticalSection(&lock);}
  if(!listening){log("tcp from %s to unknown port %u ignored",text(job->remote),job->port);delete job;return;}
  HANDLE t=CreateThread(nullptr,0,acceptStream,job,0,nullptr);if(t)CloseHandle(t);else delete job;
 }
}
bool resolve(){
 addrinfo hints{},*result=nullptr;hints.ai_family=AF_INET;hints.ai_socktype=SOCK_STREAM;
 if(getaddrinfo(serverHost.c_str(),nullptr,&hints,&result)!=0||!result)return false;
 serverAddress=((sockaddr_in*)result->ai_addr)->sin_addr;freeaddrinfo(result);return true;
}
void patchAll();
DWORD WINAPI controlThread(void*){
 WSADATA wsa;WSAStartup(MAKEWORD(2,2),&wsa);
 SOCKET listener=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);sockaddr_in any=loopback(0);
 if(listener==INVALID_SOCKET||bind(listener,(sockaddr*)&any,sizeof any)!=0||listen(listener,SOMAXCONN)!=0){log("bridge unavailable");return 0;}
 bridgePort=localPort(listener);
 HANDLE t=CreateThread(nullptr,0,bridgeThread,(void*)(uintptr_t)listener,0,nullptr);if(t)CloseHandle(t);
 DWORD backoff=2000;
 for(;;){
  patchAll();
  if(!resolve()){log("relay %s: name not resolved",serverHost.c_str());Sleep(backoff);backoff=std::min<DWORD>(backoff*2,60000);continue;}
  SOCKET s=connectRelay();
  uint8_t hello[6]={'M','Y','R','L',(uint8_t)protocol,(uint8_t)(protocol>>8)};uint8_t kind=0;std::vector<uint8_t> p;
  if(s==INVALID_SOCKET||!sendFrame(s,HELLO,hello,6)||!readFrame(s,kind,p)||kind!=WELCOME||p.size()<24){
   if(s!=INVALID_SOCKET){closesocket(s);}log("relay %s:%u unreachable",serverHost.c_str(),serverPort);Sleep(backoff);backoff=std::min<DWORD>(backoff*2,60000);continue;
  }
  memcpy(&clientId,p.data(),4);memcpy(secret,p.data()+4,16);memcpy(&seenAddress,p.data()+20,4);
  control=s;online=true;backoff=2000;
  sockaddr_in me{};me.sin_addr=seenAddress;log("relay connected as %u.%u.%u.%u (player %u)",me.sin_addr.S_un.S_un_b.s_b1,me.sin_addr.S_un.S_un_b.s_b2,me.sin_addr.S_un.S_un_b.s_b3,me.sin_addr.S_un.S_un_b.s_b4,clientId);
  sendPorts();
  DWORD lastPing=GetTickCount(),lastScan=0;
  for(;;){
   fd_set set;FD_ZERO(&set);FD_SET(s,&set);timeval wait{0,250000};
   int ready=select(0,&set,nullptr,nullptr,&wait);
   if(ready<0)break;
   if(ready>0){if(!readFrame(s,kind,p))break;handle(kind,p);}
   patchAll();
   if(GetTickCount()-lastScan>2000){lastScan=GetTickCount();scanPorts();}
   if(GetTickCount()-lastPing>30000){lastPing=GetTickCount();if(!sendControl(PING,"ping",4))break;}
  }
  online=false;EnterCriticalSection(&sendLock);closesocket(control);control=INVALID_SOCKET;LeaveCriticalSection(&sendLock);
  log("relay connection lost");Sleep(backoff);
 }
}

// ---- hooks (installed only in DirectPlay modules' import tables) ---------------
int WSAAPI hookConnect(SOCKET s,const sockaddr* name,int length){
 if(!name||length<(int)sizeof(sockaddr_in)||name->sa_family!=AF_INET||direct(*(const sockaddr_in*)name,1))return connect(s,name,length);
 sockaddr_in destination=*(const sockaddr_in*)name,bridge=loopback(bridgePort);
 int result=connect(s,(sockaddr*)&bridge,sizeof bridge);int error=WSAGetLastError();
 uint16_t port=localPort(s);
 EnterCriticalSection(&lock);if(port)outbound[port]=destination;peerOf[s]=destination;LeaveCriticalSection(&lock);
 WSASetLastError(error);return result;
}
bool virtualPeer(SOCKET s,sockaddr* name,int* length){
 if(!name||!length||*length<(int)sizeof(sockaddr_in))return false;
 EnterCriticalSection(&lock);auto it=peerOf.find(s);bool found=it!=peerOf.end();if(found){memcpy(name,&it->second,sizeof(sockaddr_in));*length=sizeof(sockaddr_in);}LeaveCriticalSection(&lock);
 return found;
}
int WSAAPI hookGetPeerName(SOCKET s,sockaddr* name,int* length){return virtualPeer(s,name,length)?0:getpeername(s,name,length);}
int WSAAPI hookGetSockName(SOCKET s,sockaddr* name,int* length){
 int result=getsockname(s,name,length);
 if(result==0&&online&&name&&name->sa_family==AF_INET){EnterCriticalSection(&lock);bool virtualised=peerOf.count(s)>0;LeaveCriticalSection(&lock);if(virtualised)((sockaddr_in*)name)->sin_addr=seenAddress;}
 return result;
}
SOCKET WSAAPI hookAccept(SOCKET s,sockaddr* address,int* length){
 SOCKET c=accept(s,address,length);
 if(c==INVALID_SOCKET)return c;
 sockaddr_in peer{};int n=sizeof peer;
 if(getpeername(c,(sockaddr*)&peer,&n)==0&&isLoopback(peer)){
  EnterCriticalSection(&lock);auto it=inboundByPort.find(ntohs(peer.sin_port));bool found=it!=inboundByPort.end();if(found){peer=it->second;peerOf[c]=peer;}LeaveCriticalSection(&lock);
  if(found&&address&&length&&*length>=(int)sizeof(sockaddr_in)){memcpy(address,&peer,sizeof peer);*length=sizeof peer;}
 }
 return c;
}
int WSAAPI hookCloseSocket(SOCKET s){EnterCriticalSection(&lock);peerOf.erase(s);LeaveCriticalSection(&lock);return closesocket(s);}
int socketType(SOCKET s){int type=0,n=sizeof type;getsockopt(s,SOL_SOCKET,SO_TYPE,(char*)&type,&n);return type;}
int WSAAPI hookBind(SOCKET s,const sockaddr* name,int length){
 int result=bind(s,name,length);
 if(result==0&&socketType(s)==SOCK_DGRAM){uint16_t port=localPort(s);if(port){EnterCriticalSection(&lock);bool added=udpPorts.insert(port).second;LeaveCriticalSection(&lock);if(added){log("directplay udp port %u",port);sendPorts();}}}
 return result;
}
int WSAAPI hookListen(SOCKET s,int backlog){
 int result=listen(s,backlog);
 if(result==0){uint16_t port=localPort(s);if(port){EnterCriticalSection(&lock);bool added=tcpPorts.insert(port).second;LeaveCriticalSection(&lock);if(added){log("directplay tcp port %u",port);sendPorts();}}}
 return result;
}
int WSAAPI hookSendTo(SOCKET s,const char* buffer,int length,int flags,const sockaddr* to,int toLength){
 if(!to||toLength<(int)sizeof(sockaddr_in)||to->sa_family!=AF_INET||length<0||length>maxDatagram||direct(*(const sockaddr_in*)to,0))return sendto(s,buffer,length,flags,to,toLength);
 uint16_t port=localPort(s);
 if(!port){sockaddr_in any{};any.sin_family=AF_INET;if(hookBind(s,(sockaddr*)&any,sizeof any)!=0)return sendto(s,buffer,length,flags,to,toLength);port=localPort(s);}
 else{EnterCriticalSection(&lock);bool added=udpPorts.insert(port).second;LeaveCriticalSection(&lock);if(added)sendPorts();}
 const sockaddr_in& destination=*(const sockaddr_in*)to;
 std::vector<uint8_t> p(8+length);memcpy(p.data(),&destination.sin_addr,4);uint16_t ports[2]={ntohs(destination.sin_port),port};memcpy(p.data()+4,ports,4);if(length)memcpy(p.data()+8,buffer,length);
 if(!sendControl(DGRAM,p.data(),p.size()))return sendto(s,buffer,length,flags,to,toLength);
 return length;
}
void rewriteFrom(sockaddr* from,int* fromLength){
 if(!from||!fromLength||*fromLength<(int)sizeof(sockaddr_in)||from->sa_family!=AF_INET||!isLoopback(*(sockaddr_in*)from))return;
 EnterCriticalSection(&lock);auto it=helperPeer.find(ntohs(((sockaddr_in*)from)->sin_port));if(it!=helperPeer.end())memcpy(from,&it->second,sizeof(sockaddr_in));LeaveCriticalSection(&lock);
}
int WSAAPI hookRecvFrom(SOCKET s,char* buffer,int length,int flags,sockaddr* from,int* fromLength){
 int result=recvfrom(s,buffer,length,flags,from,fromLength);
 if(result>=0)rewriteFrom(from,fromLength);
 return result;
}
int WSAAPI hookWSARecvFrom(SOCKET s,LPWSABUF buffers,DWORD count,LPDWORD received,LPDWORD flags,sockaddr* from,LPINT fromLength,LPWSAOVERLAPPED overlapped,LPWSAOVERLAPPED_COMPLETION_ROUTINE routine){
 int result=WSARecvFrom(s,buffers,count,received,flags,from,fromLength,overlapped,routine);
 if(result==0)rewriteFrom(from,fromLength);
 else if(overlapped){static bool noted=false;if(!noted){noted=true;log("overlapped WSARecvFrom in use: sender addresses of relayed datagrams are not rewritten");}}
 return result;
}

// ---- import table patching ----------------------------------------------------
HMODULE WINAPI hookLoadLibraryA(LPCSTR name);HMODULE WINAPI hookLoadLibraryW(LPCWSTR name);
HMODULE WINAPI hookLoadLibraryExA(LPCSTR name,HANDLE file,DWORD flags);HMODULE WINAPI hookLoadLibraryExW(LPCWSTR name,HANDLE file,DWORD flags);
struct Replacement{const char* module;const char* name;void* hook;void* original[2];};
Replacement replacements[]={
 {"ws2_32.dll","connect",(void*)hookConnect,{}},{"ws2_32.dll","sendto",(void*)hookSendTo,{}},{"ws2_32.dll","recvfrom",(void*)hookRecvFrom,{}},
 {"ws2_32.dll","WSARecvFrom",(void*)hookWSARecvFrom,{}},{"ws2_32.dll","accept",(void*)hookAccept,{}},{"ws2_32.dll","getpeername",(void*)hookGetPeerName,{}},
 {"ws2_32.dll","getsockname",(void*)hookGetSockName,{}},{"ws2_32.dll","bind",(void*)hookBind,{}},{"ws2_32.dll","listen",(void*)hookListen,{}},
 {"ws2_32.dll","closesocket",(void*)hookCloseSocket,{}},
 {"kernel32.dll","LoadLibraryA",(void*)hookLoadLibraryA,{}},{"kernel32.dll","LoadLibraryW",(void*)hookLoadLibraryW,{}},
 {"kernel32.dll","LoadLibraryExA",(void*)hookLoadLibraryExA,{}},{"kernel32.dll","LoadLibraryExW",(void*)hookLoadLibraryExW,{}},
};
void resolveOriginals(){
 const char* aliases[][2]={{"ws2_32.dll","wsock32.dll"},{"kernel32.dll","kernelbase.dll"}};
 for(auto& r:replacements){
  const char* other=!strcmp(r.module,aliases[0][0])?aliases[0][1]:aliases[1][1];
  HMODULE a=GetModuleHandleA(r.module),b=GetModuleHandleA(other);
  r.original[0]=a?(void*)GetProcAddress(a,r.name):nullptr;r.original[1]=b?(void*)GetProcAddress(b,r.name):nullptr;
 }
}
void patchModule(HMODULE module,const char* label){
 auto base=(uint8_t*)module;auto dos=(IMAGE_DOS_HEADER*)base;if(dos->e_magic!=IMAGE_DOS_SIGNATURE)return;
 auto nt=(IMAGE_NT_HEADERS*)(base+dos->e_lfanew);auto& dir=nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
 if(!dir.VirtualAddress)return;
 std::string found;
 for(auto d=(IMAGE_IMPORT_DESCRIPTOR*)(base+dir.VirtualAddress);d->Name;++d){
  for(auto slot=(void**)(base+d->FirstThunk);*slot;++slot)for(auto& r:replacements)if(*slot&&(*slot==r.original[0]||*slot==r.original[1])){
   DWORD old;if(VirtualProtect(slot,sizeof(void*),PAGE_READWRITE,&old)){*slot=r.hook;VirtualProtect(slot,sizeof(void*),old,&old);found+=r.name;found+=' ';}
  }
 }
 log("%s patched: %s",label,found.empty()?"(nothing)":found.c_str());
}
void patchAll(){
 static const char* names[]={"dpwsockx.dll","dplayx.dll","dpmodemx.dll"};
 EnterCriticalSection(&lock);
 for(const char* name:names){HMODULE m=GetModuleHandleA(name);if(m&&!patchedModules.count(m)){patchedModules.insert(m);LeaveCriticalSection(&lock);patchModule(m,name);EnterCriticalSection(&lock);}}
 // A module that was unloaded and loaded again at another base is patched again.
 for(auto it=patchedModules.begin();it!=patchedModules.end();){bool alive=false;for(const char* name:names)alive|=GetModuleHandleA(name)==*it;it=alive?std::next(it):patchedModules.erase(it);}
 LeaveCriticalSection(&lock);
}
HMODULE WINAPI hookLoadLibraryA(LPCSTR name){HMODULE m=LoadLibraryA(name);patchAll();return m;}
HMODULE WINAPI hookLoadLibraryW(LPCWSTR name){HMODULE m=LoadLibraryW(name);patchAll();return m;}
HMODULE WINAPI hookLoadLibraryExA(LPCSTR name,HANDLE file,DWORD flags){HMODULE m=LoadLibraryExA(name,file,flags);if(!(flags&(LOAD_LIBRARY_AS_DATAFILE|LOAD_LIBRARY_AS_IMAGE_RESOURCE)))patchAll();return m;}
HMODULE WINAPI hookLoadLibraryExW(LPCWSTR name,HANDLE file,DWORD flags){HMODULE m=LoadLibraryExW(name,file,flags);if(!(flags&(LOAD_LIBRARY_AS_DATAFILE|LOAD_LIBRARY_AS_IMAGE_RESOURCE)))patchAll();return m;}

// MYTH_RELAY=host:port (set by the launcher). Live games only.
void start(){
 wchar_t value[256];DWORD n=GetEnvironmentVariableW(L"MYTH_RELAY",value,256);
 if(!n||n>=256)return;
 char narrow[256];if(!WideCharToMultiByte(CP_UTF8,0,value,-1,narrow,sizeof narrow,nullptr,nullptr))return;
 std::string spec=narrow;size_t colon=spec.rfind(':');if(colon==std::string::npos||colon==0)return;
 int port=atoi(spec.c_str()+colon+1);if(port<=0||port>65535)return;
 serverHost=spec.substr(0,colon);serverPort=(uint16_t)port;
 InitializeCriticalSection(&lock);InitializeCriticalSection(&sendLock);InitializeCriticalSection(&logLock);
 resolveOriginals();enabled=true;
 log("relay client for %s:%u",serverHost.c_str(),serverPort);
 HANDLE t=CreateThread(nullptr,0,controlThread,nullptr,0,nullptr);if(t)CloseHandle(t);
}
}
