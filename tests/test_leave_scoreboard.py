"""Leaving an online match shows the score board.

The engine (native/online.h onlineScoreboard) rewrites the online branch of
00472F20 (quit from the in-game menu) to go to state 0x1C with A6EF5C = 0,
the route defeat takes to the score board (0x1C -> 0x1D 4727D0). Check the
original bytes and the reached code: the board's online result (A6EF5C != 1)
uses the same thresholds and fields as the branch that is replaced.
Usage: python tests/test_leave_scoreboard.py EXE
"""
import sys,re,pathlib
import pefile,capstone
pe=pefile.PE(sys.argv[1]);md=capstone.Cs(3,4)
data=lambda a,n:pe.get_data(a-0x400000,n)
text=pathlib.Path('native/online.h').read_text(encoding='utf-8')
m=re.search(r'memcmp\(\(void\*\)0x472f20,"([^"]+)",(\d+)\)',text)
orig=bytes(int(x,16) for x in re.findall(r'\\x([0-9a-f]{2})',m.group(1)));assert len(orig)==int(m.group(2))
assert data(0x472f20,len(orig))==orig
assert 'onlineScoreboard();}' in text
block=re.search(r'uint8_t code\[36\]=\{(.*?)\};',text,re.S).group(1)
code=bytearray(int(x,0) for x in re.findall(r'0x[0-9a-f]+|\b\d+\b',re.sub(r'//[^\n]*','',block)))
assert len(code)==36
code[28:32]=(0x46c8b0-(0x472f33+32)).to_bytes(4,'little',signed=True)
ops=[(i.mnemonic,i.op_str) for i in md.disasm(bytes(code),0x472f33)]
assert ops==[('mov','word ptr [0xa6ef5c], 0'),('mov','word ptr [0xcecc38], 0x1c'),('mov','word ptr [0x4dec90], 0x8c'),
 ('call','0x46c8b0'),('mov','eax, esi'),('pop','esi'),('ret','')],ops
# The replaced bytes stay inside the online branch (it ends at 473092).
assert 0x472f33+36<=0x473092
# State dispatcher: 0x1C -> 472770 -> 0x1D, 0x1D -> 4727D0 (board 439CC0).
table=0x47103c
stub=lambda st:int.from_bytes(data(table+(st-1)*4,4),'little')
handler=lambda st:int(next(md.disasm(data(stub(st),5),stub(st))).op_str,16)
assert handler(0x1c)==0x472770 and handler(0x1d)==0x4727d0,(hex(handler(0x1c)),hex(handler(0x1d)))
assert any(i.op_str=='word ptr [0x4dec90], 0x1d' for i in md.disasm(data(0x472770,0x60),0x472770))
board=list(md.disasm(data(0x4727d0,0x180),0x4727d0))
calls=[i.op_str for i in board if i.mnemonic=='call']
assert calls[:2]==['0x42c630','0x439cc0'],calls
asm=' | '.join(f'{i.mnemonic} {i.op_str}' for i in board)
for needle in ('cmp eax, 0x5dc','cmp dword ptr [0xced8e8], edx','mov dword ptr [0xb8dd2c], 2','mov dword ptr [0xb8dd2c], 3','mov word ptr [0xcecc38], 0x140'):
 assert needle in asm,needle
# Offline quit already takes this route (00472E90).
quit=' | '.join(f'{i.mnemonic} {i.op_str}' for i in md.disasm(data(0x472eea,0x1e),0x472eea))
assert 'mov word ptr [0xa6ef5c], 0' in quit and 'mov word ptr [0xcecc38], 0x1c' in quit
print('leave scoreboard OK')
