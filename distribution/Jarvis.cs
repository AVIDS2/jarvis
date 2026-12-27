using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Reflection;

[assembly: AssemblyVersion("0.3.0.0")]
[assembly: AssemblyFileVersion("0.3.0.0")]
[assembly: AssemblyProduct("Jarvis")]
[assembly: AssemblyTitle("Jarvis Windows x64")]
class Jarvis {
    static int Main(string[] args) {
        bool check = args.Length == 1 && args[0] == "--check";
        bool localVoice = args.Length == 1 && args[0] == "--local-voice";
        if (args.Length != 0 && !check && !localVoice) {
            Console.Error.WriteLine("Usage: Jarvis-0.3.0-Windows-x64.exe [--check | --local-voice]");
            return 2;
        }
        try {
            var parent = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            var dest = Path.Combine(parent, "JarvisVoice", "0.3.0");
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
            var config = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
                "-NoProfile -ExecutionPolicy RemoteSigned -File \"" + script + "\"" + (localVoice ? " -LocalVoice" : ""));
            config.WorkingDirectory = dest;
            config.UseShellExecute = false;
            using (var process = Process.Start(config)) {
                process.WaitForExit();
                if (process.ExitCode != 0) throw new Exception("Setup or launch failed. Check the messages above.");
            }
            return 0;
        } catch (Exception e) {
            Console.Error.WriteLine(e.Message);
            if (!check && !Console.IsInputRedirected) Console.ReadLine();
            return 1;
        }
    }
}
