using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyVersion("0.9.0.0")]
[assembly: AssemblyFileVersion("0.9.0.0")]
[assembly: AssemblyProduct("Jarvis")]
[assembly: AssemblyTitle("Jarvis Windows x64")]
class Jarvis {
    public static ProcessStartInfo Command(string directory, string script, string args) {
        var si=new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
            "-NoProfile -ExecutionPolicy RemoteSigned -File \"" + script + "\"" + args);
        si.WorkingDirectory=directory;
        si.UseShellExecute=false;
        si.CreateNoWindow=true;
        return si;
    }

    [STAThread]
    static int Main(string[] args) {
        bool check = args.Length == 1 && args[0] == "--check";
        bool localVoice = args.Length == 1 && args[0] == "--local-voice";
        if (args.Length != 0 && !check && !localVoice) {
            Console.Error.WriteLine("Usage: Jarvis-0.9.0-Windows-x64.exe [--check | --local-voice]");
            return 2;
        }
        try {
            var parent = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var dest = Path.Combine(parent, "JarvisVoice", "0.9.0");
            if (check) dest = Path.Combine(Path.GetTempPath(), "JarvisTest-" + Guid.NewGuid());
            if (!Directory.Exists(dest)) {
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                string stage = dest + "-" + Guid.NewGuid();
                string zip = stage + ".zip";
                using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream("desktop.zip"))
                using (var output = new FileStream(zip, FileMode.CreateNew)) input.CopyTo(output);
                try {
                    ZipFile.ExtractToDirectory(zip, stage);
                    Directory.Move(stage, dest);
                } finally { File.Delete(zip); }
            }
            var script = Path.Combine(dest, @"jarvis\distribution\Install.ps1");
            if (!File.Exists(script) || !File.Exists(Path.Combine(dest, @"whispera\electron-app\main.js")))
                throw new InvalidDataException("Incomplete Jarvis files at " + dest);
            if (check) { Console.WriteLine(dest); return 0; }
            Application.EnableVisualStyles();
            var home=Path.Combine(dest, "jarvis");
            bool installed=File.Exists(Path.Combine(home,@"runtime\desktop-installed"));
            if(localVoice || !installed || !File.Exists(Path.Combine(home,".env"))){
                using(var window=new Welcome(dest,script,localVoice)) {
                    Application.Run(window);
                    if(!window.Launch) return 1;
                    if(window.Shortcut){
                        var launcher=Path.Combine(dest,"Jarvis.exe");
                        try {
                            if(!File.Exists(launcher))File.Copy(Application.ExecutablePath,launcher);
                            var shortcut=Command(dest,Path.Combine(home,@"distribution\Shortcut.ps1"),"");
                            using(var p=Process.Start(shortcut)){p.WaitForExit();}
                        } catch(IOException) { /* The downloaded launcher remains usable. */ }
                    }
                }
            }
            using(var process=Process.Start(Command(dest, script, ""))){
                process.WaitForExit();
                if(process.ExitCode!=0)throw new Exception("打开失败，请检查安装目录、密钥和依赖。");
            }
            return 0;
        } catch (Exception e) {
            if(check) Console.Error.WriteLine(e.Message);
            else MessageBox.Show(e.Message,"Jarvis",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
