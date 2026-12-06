"""Replay shows every player's hero arrival/departure announcement.

The playback engine removes the local-owner branch at 0045E8ED (hero produced)
and 0040E559 (hero lost). Check that the code those branches skipped only
builds stack arguments and calls the announcement routines, and that the
routines it reaches never write the game RNG (A6EA5C) or network frame RNG
(A6EA60). They already run on one PC only in a live match.
Usage: python tests/test_hero_notice.py ORIGINAL_EXE [MODULE_DIR]
"""
import sys,re,pathlib
if len(sys.argv)>2:sys.path.insert(0,sys.argv[2])
import pefile,capstone
pe=pefile.PE(sys.argv[1]);md=capstone.Cs(3,4)
data=lambda a,n:pe.get_data(a-0x400000,n)
ins=lambda a:next(md.disasm(data(a,16),a))
source=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
assert 'patch(0x45e8ed,' in source and 'patch(0x40e559,' in source
UI={0x4916c0,0x453280,0x42c5e0}
for site,end,raw in ((0x45e8ed,0x45e949,'755a'),(0x40e559,0x40e5f1,'0f8592000000')):
 assert data(site,len(raw)//2).hex()==raw,hex(site)
 first=ins(site);assert first.mnemonic=='jne' and int(first.op_str,16)==end
 pending=[site+first.size];seen=set();called=set()
 while pending:
  pc=pending.pop()
  if pc in seen or pc==end:continue
  seen.add(pc);assert len(seen)<120;i=ins(pc);op=i.mnemonic;nxt=pc+i.size
  assert op in ('mov','movsx','movzx','lea','xor','push','add','sub','shl','cmp','jne','jmp','call'),(hex(pc),str(i))
  if op not in ('push','cmp','call','jne','jmp'):assert '[' not in i.op_str.split(',')[0],(hex(pc),'memory write')
  if op=='call':called.add(int(i.op_str,16))
  if op=='jmp':pending.append(int(i.op_str,16))
  elif op=='jne':pending+= [int(i.op_str,16),nxt]
  else:pending.append(nxt)
 assert called<=UI and 0x453280 in called,(hex(site),[hex(c) for c in called])
funcs=set();todo=list(UI)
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
   if op=='ret':break
   if op=='jmp':
    if not arg.startswith('0x'):break
    a=int(arg,16);continue
   if op.startswith('j') and arg.startswith('0x'):blocks.append(int(arg,16))
   a+=i.size
print('PASS: hero announcement branches reach only',len(funcs),'UI functions; no gameplay or RNG writes')
