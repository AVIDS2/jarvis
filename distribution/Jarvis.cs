using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyVersion("0.9.2.0")]
[assembly: AssemblyFileVersion("0.9.2.0")]
[assembly: AssemblyProduct("Qilo")]
[assembly: AssemblyTitle("栖络 Qilo Windows x64")]
class Jarvis {
    public static ProcessStartInfo Command(string directory, string script, string args) {
        return new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
            "-NoProfile -ExecutionPolicy RemoteSigned -File \"" + script + "\"" + args) {
            WorkingDirectory=directory, UseShellExecute=false, CreateNoWindow=true
        };
    }
    public static string Script(string dest){ return Path.Combine(dest, @"jarvis\distribution\Install.ps1"); }
    public static string Validate(string raw){
        var value=raw.Trim().Trim('"');
        if(!System.Text.RegularExpressions.Regex.IsMatch(value,@"^[A-Za-z]:[\\/]") ||
           value.IndexOfAny(new char[]{'&','|','%','!','^','[',']',';','"','<','>','*','?'})>=0 ||
           value.Substring(2).Contains(":"))throw new IOException("请选择本地磁盘的文件夹，避免特殊符号。");
        var dest=Path.GetFullPath(value).TrimEnd('\\');
        if(dest.Length<4 || dest.Length>114 || dest.EndsWith(".") || dest.EndsWith(" "))
            throw new IOException("请选择较短的子目录，不能直接装在盘符根目录。");
        var drive=new DriveInfo(Path.GetPathRoot(dest));
        if(!drive.IsReady || drive.DriveType!=DriveType.Fixed)throw new IOException("请选择可用的本地固定磁盘。");
        for(var part=new DirectoryInfo(dest);part!=null;part=part.Parent)
            if(part.Exists && (part.Attributes & FileAttributes.ReparsePoint)!=0)throw new IOException("安装路径不能经过链接目录。");
        return dest;
    }
    public static void Extract(string dest, Action<int> report=null) {
        if(Directory.Exists(dest)){
            if(Directory.GetFileSystemEntries(dest).Length!=0)
                throw new IOException("这个目录已有文件，请选择一个新的空目录。旧版文件会保留。");
        }
        Directory.CreateDirectory(Path.GetDirectoryName(dest));
        var stage=dest+"-"+Guid.NewGuid().ToString("N").Substring(0,8);
        {
            using(var input=Assembly.GetExecutingAssembly().GetManifestResourceStream("desktop.zip"))
            using(var zip=new ZipArchive(input,ZipArchiveMode.Read)){
                long size=0;
                foreach(var f in zip.Entries){
                    size+=f.Length;
                    if(Path.Combine(stage,f.FullName).Length>=259)throw new IOException("安装路径太长，请选择较短的路径，例如 D:\\Qilo。");
                }
                if(new DriveInfo(Path.GetPathRoot(dest)).AvailableFreeSpace<size)
                    throw new IOException("安装盘空间不足，请更换目录。");
                int count=0;
                var full=Path.GetFullPath(stage)+"\\";
                foreach(var file in zip.Entries){
                    var path=Path.GetFullPath(Path.Combine(stage,file.FullName));
                    if(!path.StartsWith(full,StringComparison.OrdinalIgnoreCase))throw new IOException("安装包目录无效。");
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    if(file.Name.Length>0)file.ExtractToFile(path);
                    if(report!=null && ++count%100==0)report(count*100/zip.Entries.Count);
                }
            }
            if(!File.Exists(Script(stage)) || !File.Exists(Path.Combine(stage,@"whispera\electron-app\main.js")))
                throw new InvalidDataException("安装包缺少程序文件。");
            if(Directory.Exists(dest))Directory.Delete(dest,false);
            Directory.Move(stage,dest);
        }
    }
    [STAThread]
    static int Main(string[] args) {
        bool check=args.Length>0 && args[0]=="--check";
        bool extra=args.Length==1 && args[0]=="--local-voice";
        if(args.Length>0 && !extra && !check)return 2;
        try{
            if(check){
                var target=args.Length==2?Validate(args[1]):Path.Combine(Path.GetTempPath(),"QiloTest-"+Guid.NewGuid());
                Extract(target);Console.WriteLine(target);return 0;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            var here=Path.GetDirectoryName(Application.ExecutablePath);
            var installed=String.Equals(Path.GetFileName(Application.ExecutablePath),"Qilo.exe",StringComparison.OrdinalIgnoreCase)
                 && File.Exists(Script(here)) && File.Exists(Path.Combine(here,@"whispera\electron-app\main.js"));
            var dest=installed?here:Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Qilo","0.9.2");
            if(!installed || extra || !File.Exists(Path.Combine(here,@"jarvis\runtime\desktop-installed")) || (!File.Exists(Path.Combine(here,@"jarvis\.env")) && !File.Exists(Path.Combine(here,@"jarvis\runtime\desktop.key")))){
                using(var window=new Welcome(dest,installed,extra)){
                    Application.Run(window);
                    if(!window.Launch&&!window.Deferred)return 1;
                    dest=window.Folder;
                    if(window.Shortcut){
                        using(var shortcut=Process.Start(Command(dest,Path.Combine(dest,@"jarvis\distribution\Shortcut.ps1"),"")))shortcut.WaitForExit();
                    }
                    if(window.Deferred)return 0;
                }
            }
            using(var process=Process.Start(Command(dest,Script(dest),""))){
                process.WaitForExit();
                if(process.ExitCode!=0)throw new Exception("打开失败，请检查安装目录、数据磁盘与运行环境。");
            }
            return 0;
        }catch(Exception e){
            if(check)Console.Error.WriteLine(e.Message);
            else MessageBox.Show(e.Message,"栖络 Qilo",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
