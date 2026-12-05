using System;using System.IO;using System.Linq;using System.Windows.Forms;using Myth;
class ReplayLibraryTests {
 [STAThread]static int Main(string[] args){string temp=Path.Combine(Path.GetTempPath(),"MythLibrary-"+Guid.NewGuid().ToString("N"));try{
  if(args.Length>0){var info=ReplayArchive.Read(args[0],null);Console.WriteLine("Verified existing archive: "+info.Frames+" frames, ticks "+info.FirstTick+".."+info.LastTick);}
  Core.UserHome=Path.Combine(temp,"user");Replays.Library=Path.Combine(Core.UserHome,"Replays");string game=Path.Combine(temp,"game");Directory.CreateDirectory(Replays.Library);Directory.CreateDirectory(Path.Combine(game,"Replays"));
  File.WriteAllText(Path.Combine(Replays.Library,"old.mythreplay"),"same existing archive");File.WriteAllText(Path.Combine(game,"Replays","old-copy.mythreplay"),"same existing archive");File.WriteAllText(Path.Combine(game,"Replays","new.MYTHREPLAY"),"another archive");
  if(Replays.LibraryFiles(game).Length!=2)throw new Exception("Shared/portable discovery or duplicate handling failed");
  using(var form=new ReplayLibrary(game,false)){var list=form.Controls.OfType<ListBox>().Single();if(list.Items.Count!=2)throw new Exception("Existing archives missing from form");string selection=(string)list.SelectedItem;File.WriteAllText(Path.Combine(Replays.Library,"latest.mythreplay"),"newly saved while open");form.RefreshLibrary(false);if(list.Items.Count!=3||(string)list.SelectedItem!=selection)throw new Exception("Refresh lost new record or selection");File.Delete(Path.Combine(Replays.Library,"latest.mythreplay"));form.RefreshLibrary(false);if(list.Items.Count!=2)throw new Exception("Removal refresh failed");}
  var shown=new ReplayInfo{RecordedAt=new DateTime(2026,12,5,0,4,57,DateTimeKind.Local).ToString("o"),FirstTick=0,LastTick=41245,TickMilliseconds=50,Players=new[]{0,1}};
  var match=new ReplayDetails{Map="[HQ]태극무궁",Width=160,Height=160,Players=new[]{new ReplayPlayer{Slot=0,Human=true,Nation="백제",Name="방장"},new ReplayPlayer{Slot=1,Human=true,Nation="고구려",Name=""},new ReplayPlayer{Slot=2,Human=false,Nation="신라",Name="컴퓨터"}}};
  string text=ReplayLibrary.Describe(shown,match);
  foreach(string part in new[]{"2026-12-05 00:04:57","34분 22초","[HQ]태극무궁","160×160","참가   3명 (사람 2명)","P1  방장  ·  백제","P2  사람  ·  고구려","P3  컴퓨터  ·  신라"})if(!text.Contains(part))throw new Exception("Replay details missing: "+part+"\n"+text);
  if(ReplayLibrary.Duration(59)!="59초"||ReplayLibrary.Duration(3723)!="1시간 2분 3초")throw new Exception("Duration text");
  if(!ReplayLibrary.Describe(shown,null).Contains("명령을 내린 플레이어 2명"))throw new Exception("Details fallback");
  Console.WriteLine("PASS: existing records, two storage locations, mixed-case extension, duplicate archives, live list refresh and selection preservation");return 0;
 }catch(Exception ex){Console.Error.WriteLine(ex);return 1;}finally{if(Directory.Exists(temp))Directory.Delete(temp,true);}}
}
