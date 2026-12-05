"""Optional original-game x86 tests. python test_hd.py GAME_EXE [MODULE_DIR]."""
import sys,json,pathlib,struct,hashlib
if len(sys.argv)>2:sys.path.insert(0,sys.argv[2])
import pefile
from unicorn import Uc,UC_ARCH_X86,UC_MODE_32
from unicorn.x86_const import *
name=sys.argv[3] if len(sys.argv)>3 else 'hd'
W,H=(1280,720) if name=='wide' else (800,600) if name=='svga' else (640,480) if name=='portable' else (1024,768)
VW=W;DX=W-640;DY=(H-480)//2;UP=H-480-DY
r=json.loads(pathlib.Path('compat/'+name+'.json').read_text())
s=pathlib.Path(sys.argv[1]).read_bytes();assert hashlib.sha256(s).hexdigest()==r['SourceSHA256']
b=bytearray(s)
for e in r['Edits']:
 o=e['Offset'];old=bytes.fromhex(e['Before']);new=bytes.fromhex(e['After']);assert b[o:o+len(old)]==old;b[o:o+len(old)]=new
b.extend(bytes.fromhex(r['AppendHex']));assert hashlib.sha256(b).hexdigest()==r['OutputSHA256']
p=pefile.PE(data=bytes(b));sec=p.sections[-1];base=p.OPTIONAL_HEADER.ImageBase
assert sec.Name.rstrip(b'\0')==(b'.rules' if name=='portable' else b'.hd')
assert sec.VirtualAddress+sec.Misc_VirtualSize<=p.OPTIONAL_HEADER.SizeOfImage
assert 0x10000+VW*H<sec.Misc_VirtualSize
u=Uc(UC_ARCH_X86,UC_MODE_32);u.mem_map(base,p.OPTIONAL_HEADER.SizeOfImage);u.mem_write(base,p.get_memory_mapped_image())
u.mem_map(0x200000,0x10000);u.mem_map(0x2000000,0x100000)
def put(a,*v):u.mem_write(a,struct.pack('<'+'I'*len(v),*v))
def run(a,args=(),ecx=0,stop=0x209ff0):
 sp=0x208000;put(sp,stop,*args);u.reg_write(UC_X86_REG_ESP,sp);u.reg_write(UC_X86_REG_ECX,ecx);u.emu_start(a,stop,count=4000000)
 assert u.reg_read(UC_X86_REG_EIP)==stop
 return u.reg_read(UC_X86_REG_ESP)-sp
# Execute the real terrain blitter with a expanded source stride and full-screen destination pitch.
buf=base+sec.VirtualAddress+0x10000;dest=0x2001000
u.mem_write(buf,b'\x35'*(VW*H));u.mem_write(dest-16,b'\xa7'*(W*H+32))
put(0x115e2f8+12,8,W,H);put(0x115e2f8+0x1514,dest)
assert run(0x4b0d30,(0,0,VW,H,buf),0x115e2f8)==24
out=bytes(u.mem_read(dest,W*H))
assert out==b'\x35'*(W*H)
assert bytes(u.mem_read(dest-16,16))==bytes(u.mem_read(dest+W*H,16))==b'\xa7'*16
print('PASS full-width terrain beneath HUD, matching stride and memory sentinels')
# Real HUD layout with deterministic sprite dimensions, then real button hit test.
for address in [0x469c10,0x469c30]:u.mem_write(address,bytes.fromhex('b820000000c3'))
assert run(0x43ab60,ecx=0xb8d6b0)==4
x,y=struct.unpack('<hh',u.mem_read(0xb8d6b4,4));assert (x,y)==(543+DX,278+DY)
assert struct.unpack('<hh',u.mem_read(0xb8d6e4,4))==(507+DX,3+DY)
print('PASS HUD layout anchors share the translated command/list positions')
assert run(0x49de70,ecx=0x7a2ce8)==4
assert run(0x49de70,ecx=0x7a2ce8)==4
assert struct.unpack('<II',u.mem_read(0x7a2ce8,8))==(467+DX,385+DY)
print('PASS mini-map shared position reset is idempotent')
# The camera footprint must include the former reserved right-hand columns.
u.reg_write(UC_X86_REG_ESI,0x7a2ce8);u.reg_write(UC_X86_REG_EAX,512)
assert run(0x49d702,stop=0x49d709)==0
assert struct.unpack('<H',u.mem_read(0x7a2ce8+0x2284c,2))[0]==W
u.reg_write(UC_X86_REG_EAX,480)
assert run(0x49d72c,stop=0x49d733)==0
assert struct.unpack('<H',u.mem_read(0x7a2ce8+0x2284e,2))[0]==H
print('PASS minimap camera footprint includes full-width terrain')
# Test the background translation trampoline restores the original return path.
put(0xcecc60,480);assert run(0x468140,(900,700),stop=0x468146)==0
assert struct.unpack('<I',u.mem_read(0x208004,4))[0]==900-DX
assert struct.unpack('<I',u.mem_read(0x208008,4))[0]==700+UP
FX,FY=(W-520)//2,H-19
if name!='portable':
 # The undrawn strip of the centred HUD (source x<520, rows 460..479) is not HUD.
 u.reg_write(UC_X86_REG_EAX,7);assert run(0x468140,(DX+100,DY+470),stop=0x468146)==4 and u.reg_read(UC_X86_REG_EAX)==0
 assert run(0x468140,(DX+530,DY+470),stop=0x468146)==0          # its right block is
 # The bar frame at the bottom centre maps to source rows 461..479 (native subtracts H-480 from y).
 assert run(0x468140,(FX+6,H-12),stop=0x468146)==0
 assert struct.unpack('<II',u.mem_read(0x208004,8))==(6,H-12)
 assert run(0x468140,(FX-1,H-12),stop=0x468146)==0
 assert struct.unpack('<i',u.mem_read(0x208004,4))[0]==FX-1-DX
print('PASS HUD transparency hit test maps display coordinates to source coordinates')

# Resources right-align using the complete numeric width, including changing digits.
u.mem_write(0x469c10,bytes.fromhex('8b44240483f8217506b808000000c3b814000000c3'))
u.ctl_remove_cache(0x469c10,0x469c30)
player=0x600000
for rice,wood,pop,limit in [(600,500,20,1600),(0,0,0,0),(123456,98765,1500,1600)]:
 put(player+0x14,rice,wood,pop)
 u.mem_write(player+0x1b5c,struct.pack('<h',0));u.mem_write(player+0x1b62,struct.pack('<h',limit))
 u.reg_write(UC_X86_REG_EBP,player)
 assert run(0x48b87c,stop=0x48b882)==-4
 origin=struct.unpack('<I',u.mem_read(r['Features']['origin'],4))[0]
 width=3*20+20+8*(sum(len(str(v)) for v in [rice,wood,pop,limit])+1)
 assert origin+width==W-4
print('PASS resource icon and numeric strip right-align with varying digit counts')

# Exercise the real minimap projection using its new shared screen origin.
mx,my=467+DX,385+DY
u.mem_write(0x7a2ce8+0xfc3c+2*(40*160+80),bytes([37,61]))
assert run(0x49d900,(mx+80,my+40,0x601000,0x601004),0x7a2ce8)==20
assert u.reg_read(UC_X86_REG_EAX)==1
assert struct.unpack('<H',u.mem_read(0x601000,2))[0]==37
assert struct.unpack('<H',u.mem_read(0x601004,2))[0]==61
if UP:
 assert run(0x49d900,(mx+80,my+40+UP,0x601000,0x601004),0x7a2ce8)==20
 assert u.reg_read(UC_X86_REG_EAX)==0
print('PASS centred minimap click projects correctly; previous lower-right location is rejected')

# Stub GDI measurement and capture TextOut arguments while executing the hint hook.
from unicorn import UC_HOOK_CODE
measure=0x209000;textout=0x209100
put(0x4d0040,measure);put(0x4d0028,textout)
u.mem_write(measure,bytes.fromhex('b801000000c21000'))
u.mem_write(textout,bytes.fromhex('b801000000c21400'))
seen=[]
def gdi(uc,address,size,data):
 sp=uc.reg_read(UC_X86_REG_ESP)
 if address==measure:
  hdc,text,length,extent=struct.unpack('<IIII',uc.mem_read(sp+4,16))
  assert (hdc,text,length)==(123,0x601000,4)
  put(extent,42,16)
 elif address==textout:
  seen.append(struct.unpack('<IIIII',uc.mem_read(sp+4,20)))
hook=u.hook_add(UC_HOOK_CODE,gdi)
u.reg_write(UC_X86_REG_ESI,0x601000);u.reg_write(UC_X86_REG_EAX,4)
assert run(0x431687,(0,0,123),stop=0x43169b)==0
assert seen==[(123,50,H-35,0x601000,4)],seen
u.hook_del(hook)
print('PASS original left-aligned hint and GDI call stack:',name)

# Execute the full bottom-bar renderer and capture its DirectDraw destination.
blit=0x209200;surface=0x602000;vtable=0x602100;player=0x602200
put(0x65181c,surface);put(surface,vtable);put(vtable+0x1c,blit)
put(player+8,10000);put(0x651510,0x603000)
u.mem_write(blit,bytes.fromhex('31c0c21800'))
bar=[]
def capture_bar(uc,address,size,data):
 if address==blit:
  sp=uc.reg_read(UC_X86_REG_ESP)
  bar.append(struct.unpack('<IIIIII',uc.mem_read(sp+4,24)))
hook=u.hook_add(UC_HOOK_CODE,capture_bar)
assert run(0x48b810,ecx=player)==4
u.hook_del(hook)
assert len(bar)==1 and bar[0][:4]==(surface,FX+6,H-12,0x603000),bar
assert bar[0][5]==0x11
print('PASS bottom red bar sits in its frame at the bottom centre:',name)
# The HUD background: HUD centred vertically at the right edge, the bar frame at the bottom centre.
put(0xcecc60,480);put(0x115e300,H);put(0x115e2fc,W);put(0x651504,0x604000);put(0x65181c,surface)
bar=[]
hook=u.hook_add(UC_HOOK_CODE,capture_bar)
u.emu_start(0x46c500,0x46c54c,count=100000)
u.hook_del(hook)
parts=[(x,y,src,struct.unpack('<4I',u.mem_read(rect,16)),flags) for _,x,y,src,rect,flags in bar]
assert parts==[(DX,DY,0x604000,(0,0,640,460),0x11),(DX+520,DY+460,0x604000,(520,460,640,480),0x11),(FX,FY,0x604000,(0,461,520,480),0x11)],parts
assert u.reg_read(UC_X86_REG_EAX)==0
print('PASS HUD centred vertically at the right edge, bar frame at the bottom centre:',name)
assert bytes(u.mem_read(0x46c22e,5))==b'\x90'*5
print('PASS bottom-right game logo is not drawn:',name)
# Resource layout must not cover the freshly rendered terrain with a black bar.
put(vtable+0x14,blit);clears=[]
def capture_clear(uc,address,size,data):
 if address==blit:
  sp=uc.reg_read(UC_X86_REG_ESP)
  target,rect,src,srcrect,flags,fx=struct.unpack('<6I',uc.mem_read(sp+4,24))
  clears.append((target,struct.unpack('<4I',uc.mem_read(rect,16)),src,srcrect,flags,struct.unpack('<I',uc.mem_read(fx,4))[0]))
h=u.hook_add(UC_HOOK_CODE,capture_clear)
u.reg_write(UC_X86_REG_EBP,player)
assert run(r['Features']['layout'])==4
assert clears==[],clears
u.hook_del(h)
print('PASS resource layout preserves underlying terrain without black color fill:',name)
