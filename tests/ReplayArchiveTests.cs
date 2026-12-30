using System;
using System.IO;
using System.Linq;
using Myth;
class ReplayArchiveTests {
 static int passed;
 static void Check(bool result,string text){if(!result)throw new Exception(text);passed++;}
 static void Reject(Action action,string text){try{action();}catch(InvalidDataException){passed++;return;}catch(EndOfStreamException){passed++;return;}throw new Exception(text);}
 static int Main(string[] args){string root=Path.Combine(Path.GetTempPath(),"MythReplayTest-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(root);
  try{
   byte[] commands;using(var m=new MemoryStream())using(var w=new BinaryWriter(m)){w.Write(System.Text.Encoding.ASCII.GetBytes("MYTHRP01"));w.Write(1u);foreach(uint v in new uint[]{0,123,8,456,1,789,8,654,1,8})w.Write(v);
    for(int player=0;player<8;player++){w.Write(player);byte[] p=new byte[104];Buffer.BlockCopy(BitConverter.GetBytes((ushort)3),0,p,0,2);Buffer.BlockCopy(BitConverter.GetBytes((ushort)player),0,p,12,2);Buffer.BlockCopy(BitConverter.GetBytes((ushort)1),0,p,20,2);Buffer.BlockCopy(BitConverter.GetBytes(0x12340001),0,p,22,4);w.Write(p);}w.Write(UInt32.MaxValue);commands=m.ToArray();}
   var stats=ReplayArchive.InspectCommands(commands);Check(stats.Frames==1&&stats.Players.SequenceEqual(Enumerable.Range(0,8)),"eight players");
   foreach(ushort command in new ushort[]{179,180,244,352,353,363}){byte[] higher=(byte[])commands.Clone();Buffer.BlockCopy(BitConverter.GetBytes(command),0,higher,56,2);Check(ReplayArchive.InspectCommands(higher).Frames==1,"native high command "+command);}
   byte[] outside=(byte[])commands.Clone();Buffer.BlockCopy(BitConverter.GetBytes((ushort)364),0,outside,56,2);Reject(()=>ReplayArchive.InspectCommands(outside),"native command table end");
   Reject(()=>ReplayArchive.InspectCommands(commands.Take(commands.Length-1).ToArray()),"truncated seal");
   byte[] bad=(byte[])commands.Clone();bad[52]=8;Reject(()=>ReplayArchive.InspectCommands(bad),"player bounds");
   bad=(byte[])commands.Clone();bad[76]=21;Reject(()=>ReplayArchive.InspectCommands(bad),"selection bounds");
   File.WriteAllBytes(Path.Combine(root,"initial.dat"),new byte[]{1,2,3,4});File.WriteAllBytes(Path.Combine(root,"commands.partial"),commands);
   string digest=new string('a',64),file=Path.Combine(root,"test.mythreplay");
   ReplayArchive.Create(file,root,new ReplayInfo{Mode=3,RecordedAt=DateTime.UtcNow.ToString("o"),GameSHA256=digest,PatchSHA256=digest,EngineSHA256=digest});
   var info=ReplayArchive.Read(file,Path.Combine(root,"stage"));Check(info.Frames==1&&info.Mode==3,"archive round trip");Check(File.ReadAllBytes(Path.Combine(root,"stage","commands.bin")).SequenceEqual(commands),"exact command extraction");
   byte[] archive=File.ReadAllBytes(file);bad=(byte[])archive.Clone();bad[bad.Length-8]^=1;string corrupt=Path.Combine(root,"bad.mythreplay");File.WriteAllBytes(corrupt,bad);Reject(()=>ReplayArchive.Read(corrupt,null),"hash mismatch");
   File.WriteAllBytes(corrupt,archive.Concat(new byte[]{0}).ToArray());Reject(()=>ReplayArchive.Read(corrupt,null),"trailing bytes");
   bad=(byte[])archive.Clone();Buffer.BlockCopy(BitConverter.GetBytes(Int32.MaxValue),0,bad,8,4);File.WriteAllBytes(corrupt,bad);Reject(()=>ReplayArchive.Read(corrupt,null),"oversized metadata");
   // Player names travel in the archive and come back as the game's 8 x 15-byte table.
   byte[] table=new byte[120];byte[] host=System.Text.Encoding.GetEncoding(949).GetBytes("방장"),guest=System.Text.Encoding.ASCII.GetBytes("guest");Buffer.BlockCopy(host,0,table,0,host.Length);Buffer.BlockCopy(guest,0,table,15,guest.Length);
   File.WriteAllBytes(Path.Combine(root,"names.bin"),table);string named=Path.Combine(root,"named.mythreplay");
   ReplayArchive.Create(named,root,new ReplayInfo{Mode=3,RecordedAt=DateTime.UtcNow.ToString("o"),GameSHA256=digest,PatchSHA256=digest,EngineSHA256=digest});
   info=ReplayArchive.Read(named,Path.Combine(root,"stage2"));Check(info.PlayerNames!=null&&info.PlayerNames[0]=="방장"&&info.PlayerNames[1]=="guest"&&info.PlayerNames[2]=="","names round trip");
   Check(File.ReadAllBytes(Path.Combine(root,"stage2","names.bin")).SequenceEqual(table),"exact name table extraction");
   Check(!File.Exists(Path.Combine(root,"stage","names.bin")),"no name table for an archive without names");
   Check(ReplayArchive.EncodeNames(new string[7])==null&&ReplayArchive.EncodeNames(new[]{"123456789012345","","","","","","",""})==null,"name table bounds");
   // Map, players and factions come from the initial save; anything else is described as unknown.
   Check(ReplayArchive.Describe(new byte[]{1,2,3,4},null)==null,"short save has no details");
   const int state=0xc034c,after=0x13c+0x168,unit=0x904,slot=0x33d4,players=0xb137bc-0xa6e9a8;int stateAt=0x46+0xb0+5000;
   byte[] save=new byte[stateAt+state+after+3*unit];byte[] map=System.Text.Encoding.GetEncoding(949).GetBytes("[N4] 요새");Buffer.BlockCopy(map,0,save,0x46+8,map.Length);save[0x46+0x8c]=120;save[0x46+0x8e]=160;
   for(int i=0;i<8;i++){int at=stateAt+players+i*slot;save[at+1]=(byte)i;save[at+2]=1;save[at+3]=(byte)(1<<i);}
   save[stateAt+players]=4;save[stateAt+players+2]=0;save[stateAt+players+slot]=2;save[stateAt+players+2*slot]=6;
   int units=stateAt+state+after;save[units+0x75]=49;save[units+0x76]=0;save[units+unit+0x75]=23;save[units+unit+0x76]=0;save[units+2*unit+0x75]=31;save[units+2*unit+0x76]=1;
   var details=ReplayArchive.Describe(save,info.PlayerNames);
   Check(details!=null&&details.Map=="[N4] 요새"&&details.Width==120&&details.Height==160,"map name and size");
   Check(details.Players.Length==2&&details.Players[0].Slot==0&&details.Players[0].Human&&details.Players[0].Nation=="고려"&&details.Players[0].Name=="방장","faction 4 is 고려 although it starts with the 고구려 worker");
   Check(details.Players[1].Slot==1&&!details.Players[1].Human&&details.Players[1].Nation=="백제","computer player and faction");
   save[stateAt+players+3]=0;details=ReplayArchive.Describe(save,null);Check(details!=null&&details.Players.Length==0&&details.Map=="[N4] 요새","unknown layout keeps the map and lists no players");
   if(args.Length>0){var actual=ReplayArchive.InspectCommands(File.ReadAllBytes(args[0]));Check(actual.Frames>0,"actual game trace");Console.WriteLine("Actual game: "+actual.Frames+" frames, tick "+actual.LastTick);}
   Console.WriteLine("PASS: "+passed+" replay archive checks");return 0;
  }catch(Exception ex){Console.Error.WriteLine(ex);return 1;}finally{Directory.Delete(root,true);}
 }
}
