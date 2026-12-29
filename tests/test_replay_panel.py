"""Replay shows the work in progress of every player's building.

With one unit selected, 00424760 (called once, from the selection stage at
0046C303) draws its panel with 00407A70. Three parts of the panel are drawn for
the local player's units only: 00407D30 (the unit, research or upgrade a
building is making and its gauge), 00408340 (the units it carries) and 00407AF0
(the animated building part). The playback engine removes the three owner
branches. Check the bytes the engine expects, that the three routines are
reached from the panel only, and that nothing they reach writes the game RNG
(A6EA5C) or the network frame RNG (A6EA60).
Usage: python tests/test_replay_panel.py ORIGINAL_EXE [MODULE_DIR]
"""
import sys,re,struct,pathlib
if len(sys.argv)>2:sys.path.insert(0,sys.argv[2])
import pefile,capstone
pe=pefile.PE(sys.argv[1]);md=capstone.Cs(3,4)
data=lambda a,n:pe.get_data(a-0x400000,n)
ins=lambda a:next(md.disasm(data(a,16),a))
source=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
text=next(s for s in pe.sections if s.Name.startswith(b'.text'));code=text.get_data();base=0x400000+text.VirtualAddress
def callers(target):
 return [base+m.start() for m in re.finditer(b'\xe8',code) if m.start()+5<=len(code) and base+m.start()+5+struct.unpack('<i',code[m.start()+1:m.start()+5])[0]==target]
SITES=((0x407d30,0x407d66,'0fbe53763bd10f85c7020000',0x407d6c,0x408039),
       (0x408340,0x408366,'0fbe57763bd10f8533010000',0x40836c,0x4084a5),
       (0x407af0,0x407aff,'3bd00f85f0000000',0x407b01,0x407bf7))
for function,start,raw,site,skip in SITES:
 assert data(start,len(raw)//2).hex()==raw,hex(start)
 branch=ins(site);assert branch.mnemonic=='jne' and branch.size==6 and int(branch.op_str,16)==skip,hex(site)
 assert 'patch(0x%x,nop6,6)'%site in source,hex(site)
 found=callers(function);assert len(found)==1 and 0x407a70<=found[0]<0x407aec,(hex(function),[hex(c) for c in found])
 assert code.count(struct.pack('<I',function))==0,hex(function)          # no pointer to it either
assert data(0x407af0,9).hex()=='0fbe5176a13cdccb00'
assert callers(0x407a70)==[0x424799] and callers(0x424760)==[0x46c303]
# 00407AF0 keeps the owner in EDX after the branch (it picks that player's art); 00407D30 and
# 00408340 load their registers again before using them.
assert ins(0x407b07).op_str.startswith('cx, word ptr [ecx + 0x290]') and ins(0x407b5b).op_str=='eax, [edx + edx*2]'
assert ins(0x407d72).op_str=='al, byte ptr [ebx + 0x74]' and ins(0x408372).op_str=='ecx, edi'
funcs=set();todo=[f for f,*_ in SITES]
while todo:
 f=todo.pop()
 if f in funcs:continue
 funcs.add(f);seen=set();blocks=[f]
 while blocks:
  a=blocks.pop()
  while a not in seen:
   seen.add(a);i=ins(a);op,arg=i.mnemonic,i.op_str
   dest=arg.split(',')[0]
   assert not ('0xa6ea5c' in dest or '0xa6ea60' in dest) or op in ('cmp','test','push'),(hex(f),hex(a),str(i))
   if op=='call' and arg.startswith('0x'):todo.append(int(arg,16))
   if op.startswith('ret'):break
   if op=='jmp':
    if not arg.startswith('0x'):break
    a=int(arg,16);continue
   if op.startswith('j') and arg.startswith('0x'):blocks.append(int(arg,16))
   a+=i.size
print('PASS: panel owner branches at 407D6C/40836C/407B01; they reach',len(funcs),'functions, none writes the RNG')
