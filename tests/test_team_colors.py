"""Player colours chosen in the game room (native/team_colors.h).

On every executable given: the call sites the engine wraps, the colour tables it rewrites (three
palette indices a slot, eight slots), the minimap immediates, the room layout constants, and that
an unknown message type really ends in the game's message box while a ping is ignored by the host
and answered by a player - the reason the colours travel inside pings. With --room
yfnt\\titlelobby.spr the dot ellipse is checked against the real picture. The colour rules are
compiled on the host and run.
Usage: python tests/test_team_colors.py [--room titlelobby.spr] EXE [EXE...]
"""
import sys,re,struct,subprocess,tempfile,pathlib,shutil
import pefile,capstone
md=capstone.Cs(3,4)
source=pathlib.Path('native/team_colors.h').read_text(encoding='utf-8')
engine=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
assert '#include "team_colors.h"' in engine and ' if(!playback)installTeamColors();' in engine and ' teamcolor::tick();' in engine
args=sys.argv[1:];room=None
if args and args[0]=='--room':room=args[1];args=args[2:]
RAMP=[237,234,219,222,225,228,231,216];DOT=[0xef,0xeb,0x87,0xe0,0xe3,0xe6,0xe9,0xfb]
assert 'kRamp[8]={237,234,219,222,225,228,231,216}' in source and 'kMapDot[8]={0xef,0xeb,0x87,0xe0,0xe3,0xe6,0xe9,0xfb}' in source
for exe in args:
 pe=pefile.PE(exe);data=lambda a,n:pe.get_data(a-0x400000,n)
 def call(site):
  i=next(md.disasm(data(site,5),site));assert i.mnemonic=='call',(exe,hex(site));return int(i.op_str,16)
 # wrapped calls
 for site,target in((0x43b8ee,0x4b0d30),(0x472430,0x43b280),(0x472440,0x43b6a0),(0x4b5109,0x487cd0),(0x48695e,0x487cd0)):assert call(site)==target,(exe,hex(site))
 # 4B0D30 is thiscall with five stack arguments; the receiver's callers clean four.
 assert [i.op_str for i in md.disasm(data(0x4b0d30,0x300),0x4b0d30) if i.mnemonic=='ret'][0]=='0x14'
 assert data(0x4b510e,3)==bytes.fromhex('83c410') and data(0x486963,3)==bytes.fromhex('83c410')
 # room entry sets state 5; the step's result is used as a 16-bit value
 assert data(0x472435,9)==bytes.fromhex('66c70590ec4d000500') and data(0x472445,3)==bytes.fromhex('0fbfc0')
 # the step ends with its result in si: -1 while the room stays, 1 start, 2 back (cleanup 43C4A0 gets it)
 assert data(0x43b6a6,8)==bytes.fromhex('c7442410ffffffff') and data(0x43bb4d,4)==bytes.fromhex('6683feff') and call(0x43bb5a)==0x43c4a0
 # colour tables: identity except 237..239
 for s in range(8):
  table=data(0x4d893c+s*256,256)
  assert [k for k in range(256) if table[k]!=k]==([] if s==0 else [237,238,239]),(exe,s)
  assert list(table[237:240])==[RAMP[s]+k for k in range(3)]
 # derived tables are built from it by three loops over 8 slots x 256 entries
 assert data(0x41bd72,6)==bytes.fromhex('8d983c894d00') and data(0x41be42,6)==bytes.fromhex('8a863c894d00') and data(0x41bed2,6)==bytes.fromhex('8a863c894d00')
 assert data(0x41bead,6)==bytes.fromhex('8886009b4e00') and data(0x41bf3d,6)==bytes.fromhex('888600a34e00') and data(0x41bd4f,5)==bytes.fromhex('bf00cd6400')
 assert [call(a) for a in (0x41c12d,0x41c132,0x41c137)]==[0x41be30,0x41bec0,0x41bd40]
 # unit draw: (owner*9 + level)*256 + 64CD00
 assert data(0x406aa0,3)==bytes.fromhex('8d3cff') and data(0x406ab3,9)==bytes.fromhex('c1e70881c700cd6400')
 # minimap immediates
 body=list(md.disasm(data(0x4172e0,0x37),0x4172e0))
 moves=[i for i in body if i.mnemonic=='mov' and i.op_str.startswith('byte ptr [esp')]
 assert [int(i.op_str.split(',')[1],16) for i in moves]==DOT and [i.address for i in moves]==[0x4172e7+5*s for s in range(8)] and all(i.size==5 for i in moves)
 assert body[1].op_str=='eax, byte ptr [ecx + 0x76]' and body[-1].mnemonic=='ret'
 # room rows: name labels at (26, 32+24*row); slot records are 6 bytes; own slot and the id table
 labels=data(0x43bd4a,0x110);ys=[labels[i+1] if labels[i]==0x6a else struct.unpack_from('<I',labels,i+1)[0] for i in range(len(labels)-12) if labels[i+2 if labels[i]==0x6a else i+5:][:2]==bytes.fromhex('6a1a') and labels[i] in(0x6a,0x68)]
 assert ys==[32+24*r for r in range(8)],ys
 assert data(0x43d017,5)==bytes.fromhex('b8d0c57900') and data(0x43d028,3)==bytes.fromhex('83c006')
 assert data(0x43d01e,9)==bytes.fromhex('84c9740680f9067401') # nation 0 and 6 are not players
 # mouse: button D375B8 becomes the room's "was down" flag
 assert data(0x43bb39,6)==bytes.fromhex('8b15b875d300')
 # messages: unknown type -> message box; ping: host ignores, player answers; pong: only the host listens
 assert data(0x487ce2,4)==bytes.fromhex('85c0741c') and call(0x487d14)==0x4afd00
 assert data(0x485a00,14)==bytes.fromhex('b918c57900e84610000085c07510') and call(0x485a19)==0x486e30
 assert data(0x485971,13)==bytes.fromhex('b918c57900e8d510000083f801')
 assert data(0x485799,5)==bytes.fromhex('6808010000') and data(0x485794,5)==bytes.fromhex('68005a4800')
 # the room's own ping: once a second, type 0x108
 assert data(0x43c8d4,5)==bytes.fromhex('3de8030000') and data(0x43c8fe,8)==bytes.fromhex('c744243808010000')
 # sending: 486C80(this, to, flags, data, size) below 0xA0 bytes, through 4B5120
 assert data(0x486c98,6)==bytes.fromhex('81fea0000000') and call(0x486d31)==0x4b5120 and data(0x486d37,9)==bytes.fromhex('81c480000000c21000')
 # host test and DirectPlay object
 assert data(0x486a5c,10)==bytes.fromhex('b9007dd300e93ae40200')
 print(pathlib.Path(exe).name,'sites OK')
# colour rules
a=source.index('// ---- rules');b=source.index('// ---- end of rules ----')
harness='#include <cstdint>\n#include <cstdio>\n#include <cassert>\n#include <cstring>\n'+source[a:b]+'''
int main(){
 uint8_t c[8]={0,1,2,3,4,5,6,7};assert(validColors(c));
 uint8_t bad[8]={0,1,2,3,4,5,6,6};assert(!validColors(bad));bad[7]=8;assert(!validColors(bad));
 // two players (slots 0 and 1): slot 0 skips the colour slot 1 holds
 unsigned two=3;assert(nextColor(c,two,0)==2);assert(assign(c,two,0,2));assert(c[0]==2&&c[2]==0&&validColors(c));
 assert(!assign(c,two,0,1));assert(c[0]==2);            // held by a player
 assert(assign(c,two,1,0)&&c[1]==0&&c[2]==1);           // the colour slot 0 gave up, from the empty slot
 assert(assign(c,two,1,0));                             // already there
 assert(!assign(c,two,8,0)&&!assign(c,two,0,9)&&!assign(c,two,-1,0));
 // a click walks through every free colour and comes back
 uint8_t d[8]={0,1,2,3,4,5,6,7};int seen=0;for(int k=0;k<7;++k){int n=nextColor(d,two,0);assert(n!=d[1]);assert(assign(d,two,0,n));assert(validColors(d));seen|=1<<n;}
 assert(seen==0xfd&&d[0]==0);
 // eight players: nothing is free
 uint8_t e[8]={3,1,2,0,4,5,6,7};assert(nextColor(e,0xff,0)==3);
 // the dot: inside the ring, centred on (176.5, row centre)
 assert(inDot(176,0)&&inDot(177,0)&&inDot(166,0)&&inDot(187,0)&&!inDot(165,0)&&!inDot(188,0)&&inDot(176,8)&&!inDot(176,9)&&!inDot(169,8));
 for(int x=0;x<640;++x)for(int dy=-12;dy<=12;++dy)if(inDot(x,dy))assert(x>=kDotLeft&&x<=kDotRight&&dy>=-8&&dy<=8);
 assert(hitDot(176,41,0)&&hitDot(176,41+24*7,7)&&!hitDot(176,41,1)&&!hitDot(190,41,0)&&!hitDot(163,41,0));
 for(int y=0;y<480;++y){int n=0;for(int r=0;r<8;++r)n+=hitDot(176,y,r);assert(n<=1);}
 puts("rules OK");
}'''
compiler=shutil.which('g++') or shutil.which('clang++')
if compiler:
 with tempfile.TemporaryDirectory() as d:
  (pathlib.Path(d)/'t.cpp').write_text(harness);subprocess.check_call([compiler,'-std=c++17','-o',d+'/t',d+'/t.cpp']);print(subprocess.check_output([d+'/t']).decode().strip())
else:print('rules not run (no host C++ compiler)')
if room:
 raw=pathlib.Path(room).read_bytes();ver,w,h,n=struct.unpack_from('<4I',raw,0);assert (w,h,n)==(640,480,1)
 px=bytearray(w*h);p=0xbf4
 for y in range(h):
  x=0
  while x<w:
   v=raw[p];p+=1
   if v==0xfe:x+=raw[p];p+=1
   else:px[y*w+x]=v;x+=1
 inside=lambda x,dy:(2*x-353)**2*324+(2*dy)**2*441<=441*324
 assert 'dx2*dx2*324+dy2*dy2*441<=441*324' in source
 at=lambda row,x,dy:px[(41+24*row+dy)*w+x]
 distinct=lambda x,dy:len({at(r,x,dy) for r in range(8)})
 # A pixel that has (nearly) its own value in every row is the colour: the connected patch around the
 # centre. All of it is inside the ellipse, so no old colour is left around a copied dot, and the
 # ellipse stays inside the wooden ring (the ring is not part of the patch).
 patch,todo=set(),[(176,0)]
 while todo:
  q=todo.pop()
  if q in patch or not(160<=q[0]<=195 and abs(q[1])<=11) or distinct(*q)<6:continue
  patch.add(q);todo+=[(q[0]+1,q[1]),(q[0]-1,q[1]),(q[0],q[1]+1),(q[0],q[1]-1)]
 assert len(patch)>=150 and all(inside(*q) for q in patch),(len(patch),[q for q in patch if not inside(*q)][:5])
 print('room picture OK: the %d colour pixels of a dot are inside the ellipse'%len(patch))
