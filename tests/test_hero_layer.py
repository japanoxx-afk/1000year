"""Hero bar is drawn below the hero arrival portrait.

The engine paints the bar by replacing the call at 0046C353 (452AB0, 'is an
announcement active') inside the selection stage 46BEA0, just before 46C368
draws the announcement. Check the original bytes, that 452AB0 takes no stack
arguments, that every path through 46BEA0 reaches the site, and that the bar
is no longer drawn in the last stage (observerHud).
Usage: python tests/test_hero_layer.py ORIGINAL_EXE
"""
import sys,re,pathlib
import pefile,capstone
pe=pefile.PE(sys.argv[1]);md=capstone.Cs(3,4)
data=lambda a,n:pe.get_data(a-0x400000,n)
source=pathlib.Path('native/replay.cpp').read_text(encoding='utf-8')
assert 'patch(0x46c353,' in source
hud=source[source.index('uint32_t __cdecl observerHud()'):]
hud=hud[:hud.index('return result;}')]
assert 'drawHeroes()' not in hud and 'restoreHeroes()' in hud
assert data(0x46c34e,6).hex()=='b928d07800e8'
call=next(md.disasm(data(0x46c353,5),0x46c353));assert call.mnemonic=='call' and int(call.op_str,16)==0x452ab0
shown=next(md.disasm(data(0x46c368,5),0x46c368));assert int(shown.op_str,16)==0x4532b0
body=list(md.disasm(data(0x452ab0,0x50),0x452ab0))
ret=next(i for i in body if i.mnemonic=='ret');assert ret.op_str=='',ret.op_str
# Recipe executables jump out to their own section; those stubs must come back.
inside=lambda t:0x46bea0<=t<=0x46c34e
for i in md.disasm(data(0x46bea0,0x46c373-0x46bea0),0x46bea0):
 if i.mnemonic=='ret':assert i.address==0x46c372,hex(i.address)
 if i.mnemonic.startswith('j'):
  t=int(i.op_str,16)
  if i.address>=0x46c34e or inside(t):continue
  back=next(j for j in md.disasm(data(t,0x400),t) if j.mnemonic in('jmp','ret'))
  assert back.mnemonic=='jmp' and inside(int(back.op_str,16)),(hex(i.address),str(back))
print('hero layer OK')
