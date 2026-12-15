"""Victory/defeat banner centring and the campaign stage map scroll (native/menu_fixes.h).

Checks, on every executable given (the original and the recipe builds), the bytes the engine
compares before patching, that the two banner draws take (x, y, w, h, frame) and clean 0x14 bytes,
that 41BA80 is a cdecl function of one argument whose only caller is the replaced site, and that
the stage map really enters at multiples of 640. Then runs the scroll logic itself, compiled
natively with a stand-in for 41BA80, at several frame rates.
Usage: python tests/test_menu_fixes.py EXE [EXE...]
"""
import sys,re,struct,subprocess,tempfile,pathlib,shutil
import pefile,capstone
md=capstone.Cs(3,4)
source=pathlib.Path('native/menu_fixes.h').read_text(encoding='utf-8')
engine=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
assert '#include "menu_fixes.h"' in engine and ' installMenuFixes();' in engine
def literal(name):
 m=re.search(r'memcmp\(\(void\*\)0x'+name+r',"((?:\\x[0-9a-f]{2})+)"',source);return bytes.fromhex(m.group(1).replace('\\x',''))
for exe in sys.argv[1:]:
 pe=pefile.PE(exe);data=lambda a,n:pe.get_data(a-0x400000,n)
 for site in('4487e3','448816','41b6e1'):assert data(int(site,16),len(literal(site)))==literal(site),(exe,site)
 # Banner: push frame, h, w, 0, 0 / mov ecx,115E2F8 / call.
 for site,target in((0x4487ec,0x4b2430),(0x44881f,0x4b0f50)):
  call=next(md.disasm(data(site,5),site));assert call.mnemonic=='call' and int(call.op_str,16)==target
  assert data(site-9,9)==bytes.fromhex('6a006a00b9f8e21501')
  ret=next(i for i in md.disasm(data(target,0x400),target) if i.mnemonic=='ret');assert ret.op_str=='0x14',(hex(target),ret.op_str)
 # 4B0F50 takes x at [esp+4] (added last) and y at [esp+8] (times the pitch).
 head=[str(i.mnemonic+' '+i.op_str) for i in md.disasm(data(0x4b0f50,0x20),0x4b0f50)]
 assert 'mov esi, dword ptr [esp + 0x10]' in head and 'imul esi, dword ptr [ebp + 0x10]' in head and 'mov edx, dword ptr [esp + 0xc]' in head
 # Stage map: entry offsets are 0 and multiples of -640; 41BA80 has one caller.
 entry=data(0x41b33f,0x60);offsets={struct.unpack_from('<h',entry,i+7)[0] for i in range(len(entry)-9) if entry[i:i+7]==bytes.fromhex('66c70508664e00')}
 assert offsets=={0,-640,-1280,-1920},offsets
 text=pe.sections[0];base=0x400000+text.VirtualAddress;blob=text.get_data()
 callers=[base+i for i in range(len(blob)-5) if blob[i]==0xe8 and base+i+5+struct.unpack_from('<i',blob,i+1)[0]==0x41ba80]
 assert callers==[0x41b6e9],callers
 body=list(md.disasm(data(0x41ba80,0xa8),0x41ba80));assert [i.op_str for i in body if i.mnemonic=='ret']==['',''],'cdecl'
 # The caller clears its own speed when the function returns non-zero (the wrapper always does).
 assert data(0x41b6f1,13)==bytes.fromhex('85c0740966c705f89a4e000000')
 print(pathlib.Path(exe).name,'sites OK')
# Scroll logic at different frame rates.
a=source.index('const int kPage');b=source.index('bool installStageScroll')
body=source[a:b].replace('auto move=(int(__cdecl*)(int))0x41ba80;','auto move=gameMove;').replace('__cdecl','')
harness='''#include <initializer_list>
#include <cstdint>
#include <cstdio>
#include <cassert>
typedef unsigned DWORD;
static int16_t pos=0;static DWORD clockMs=0;static int W=640,IMG=2560;
template<class T> T& mem(unsigned a){assert(a==0x4e6608);return *(T*)&pos;}
DWORD GetTickCount(){return clockMs;}
int gameMove(int d){int n=pos+d;if(n>0)n=0;if(n<W-IMG)n=W-IMG;pos=(int16_t)n;return 0;}
'''+body+'''
int run(int fps,int holdMs,int dir,int totalMs){for(DWORD t=0;t<(DWORD)totalMs;t+=1000/fps){clockMs+=1000/fps;assert(stageScroll(t<(DWORD)holdMs?dir:0)==1);}return pos;}
int main(){
 for(int fps:{20,60,144,500,1000})for(int width:{640,800,1024,1280}){
  W=width;pos=0;scrollMoving=false;scrollHeld=false;clockMs+=5000;int last=W-IMG;
  auto page=[&](int n){int p=-640*n;return p<last?last:p;};
  assert(run(fps,60,-1,1500)==page(1));    // a click: the second chapter, not the third
  assert(run(fps,500,-1,1500)==page(2));   // a long press is still one chapter
  assert(run(fps,60,1,1500)==page(1));
  assert(run(fps,60,1,1500)==0);assert(run(fps,60,1,1500)==0);
  assert(run(fps,3000,-1,5000)==last);     // holding walks to the end and stops there
  clockMs+=5000;pos=-1000;assert(run(fps,60,1,1500)==-640);
 }
 puts("scroll OK");
}'''
compiler=shutil.which('g++') or shutil.which('clang++')
if compiler:
 with tempfile.TemporaryDirectory() as d:
  (pathlib.Path(d)/'t.cpp').write_text(harness);subprocess.check_call([compiler,'-std=c++17','-o',d+'/t',d+'/t.cpp']);print(subprocess.check_output([d+'/t']).decode().strip())
else:print('scroll logic not run (no host C++ compiler)')
