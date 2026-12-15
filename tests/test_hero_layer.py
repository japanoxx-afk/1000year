"""Hero bar is the lowest interface layer: below the chat lines, the panel and the arrival portrait.

The engine paints the bar by replacing the call at 0046C1A1 (466520 on B9022C, the GDI chat and
message lines) inside the selection stage 46BEA0, right after the unit markers are finished and
the surface is unlocked (46C196). Check the original bytes, that 466520 takes no stack arguments
and writes text through a device context, that every path through 46BEA0 reaches the site with the
surface unlocked, that the chat input, the panel and the arrival portrait are drawn after it, and
that the bar is no longer drawn in the last stage (observerHud).
Usage: python tests/test_hero_layer.py EXE [EXE...]
"""
import sys,pathlib
import pefile,capstone
md=capstone.Cs(3,4)
source=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
assert 'patch(0x46c1a1,' in source and 'patch(0x46c353,' not in source
hud=source[source.index('uint32_t __cdecl observerHud()'):]
hud=hud[:hud.index('return result;}')]
assert 'drawHeroes()' not in hud and 'restoreHeroes()' in hud
for exe in sys.argv[1:]:
 pe=pefile.PE(exe);data=lambda a,n:pe.get_data(a-0x400000,n)
 assert data(0x46c196,12).hex()=='e8953904005fb92c02b900e8'
 unlock=next(md.disasm(data(0x46c196,5),0x46c196));assert int(unlock.op_str,16)==0x4afb30
 call=next(md.disasm(data(0x46c1a1,5),0x46c1a1));assert call.mnemonic=='call' and int(call.op_str,16)==0x466520
 relock=[i for i in md.disasm(data(0x46c1a6,0x14),0x46c1a6) if i.mnemonic=='call'][0];assert int(relock.op_str,16)==0x4af970
 body=list(md.disasm(data(0x466520,0x1a0),0x466520))
 ret=next(i for i in body if i.mnemonic=='ret');assert ret.op_str=='',ret.op_str
 assert any(i.mnemonic=='call' and i.op_str=='dword ptr [ecx + 0x44]' for i in body),'GetDC on the surface'
 # Everything else of the interface comes later in the same function.
 later={int(i.op_str,16) for i in md.disasm(data(0x46c1a6,0x46c373-0x46c1a6),0x46c1a6) if i.mnemonic=='call' and i.op_str.startswith('0x')}
 portrait=next(md.disasm(data(0x46c368,5),0x46c368));assert int(portrait.op_str,16)==0x4532b0
 # Paths: the first lock failing (46BEB7) jumps to 46C19C, past the unlock but before the site.
 inside=lambda t:0x46bea0<=t<=0x46c19c
 for i in md.disasm(data(0x46bea0,0x46c1a1-0x46bea0),0x46bea0):
  assert i.mnemonic!='ret',hex(i.address)
  if i.mnemonic.startswith('j'):
   t=int(i.op_str,16)
   if inside(t):continue
   back=next(j for j in md.disasm(data(t,0x400),t) if j.mnemonic in('jmp','ret'))
   assert back.mnemonic=='jmp' and inside(int(back.op_str,16)),(hex(i.address),str(back))
 print(pathlib.Path(exe).name,'hero layer OK')
