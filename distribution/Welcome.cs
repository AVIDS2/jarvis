using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using System.Threading.Tasks;

sealed class Welcome : Form {
    public string Folder;
    public bool Launch, Shortcut;
    readonly Label heading, detail, caption;
    readonly TextBox key, location;
    readonly ProgressBar progress;
    readonly Button next, browse;
    readonly CheckBox shortcut;
    readonly Timer timer=new Timer{Interval=1000};
    readonly Stopwatch clock=new Stopwatch();
    bool busy, ready, unpacked;
    string prepared;
    Label Line(int y,int h,int size,string value){
        var label=new Label{Location=new Point(32,y),Size=new Size(488,h),Text=value,
            ForeColor=size>12?Color.White:Color.FromArgb(182,197,219),
            Font=new Font("Microsoft YaHei UI",size,size>12?FontStyle.Bold:FontStyle.Regular)};
        Controls.Add(label);return label;
    }
    Button ActionButton(int x,int y,int w,int h,string text){
        var b=new Button{Text=text,Location=new Point(x,y),Size=new Size(w,h),FlatStyle=FlatStyle.Flat,
            BackColor=Color.FromArgb(174,204,255),ForeColor=BackColor,Cursor=Cursors.Hand};
        b.FlatAppearance.BorderSize=0;Controls.Add(b);return b;
    }
    public Welcome(string path,bool installed,bool extra){
        Folder=path;unpacked=installed;prepared=installed?path:null;
        Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Text="栖络 Qilo   ·   0.9.0";StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        Font=new Font("Microsoft YaHei UI",10);AutoScaleMode=AutoScaleMode.Dpi;
        ClientSize=new Size(552,408);BackColor=Color.FromArgb(17,21,30);
        Line(22,25,10,"Q I L O     /     Windows").ForeColor=Color.FromArgb(160,195,255);
        heading=Line(57,49,19,"安装栖络");
        detail=Line(115,64,10,extra?"将同时安装高级语音组件，需要 Git 和 uv。":"先安装文字对话。手机连接、本地语音和记忆组件可稍后在「设置 → 存储」按需下载。");
        var label=Line(184,26,10,"安装位置    ·    基础版约 510 MB");
        location=new TextBox{Location=new Point(34,217),Width=382,BackColor=Color.FromArgb(38,46,62),ForeColor=Color.White,BorderStyle=BorderStyle.FixedSingle,Text=path,ReadOnly=installed};
        browse=ActionButton(427,211,90,37,"更改");browse.Enabled=!installed;
        browse.BackColor=Color.FromArgb(47,60,83);browse.ForeColor=Color.White;
        browse.Click+=(s,e)=>{
            using(var dlg=new FolderBrowserDialog{Description="选择安装位置，将在所选目录下创建 Qilo 文件夹",ShowNewFolderButton=true}){
                if(dlg.ShowDialog(this)==DialogResult.OK){
                    string p=dlg.SelectedPath;
                    location.Text=String.Equals(Path.GetFileName(p),"Qilo",StringComparison.OrdinalIgnoreCase)?p:Path.Combine(p,"Qilo");
                }
            }
        };
        caption=Line(258,46,9,"");
        Action refresh=()=>{
            try{
                string dest=Jarvis.Validate(location.Text);
                var d=new DriveInfo(Path.GetPathRoot(dest));
                caption.Text=String.Format("可用空间 {0:N1} GB    ·    也可直接输入路径",d.AvailableFreeSpace/1073741824.0);
            }catch{caption.Text="请输入完整路径，例如 D:\\Apps\\Qilo";}
        };
        refresh();location.TextChanged+=(s,e)=>refresh();
        key=new TextBox{BackColor=Color.FromArgb(38,46,62),ForeColor=Color.White,Location=new Point(34,214),Width=482,MaxLength=512,UseSystemPasswordChar=true,Visible=false};
        progress=new ProgressBar{Location=new Point(34,219),Size=new Size(482,8),Visible=false};
        shortcut=new CheckBox{Location=new Point(32,302),Size=new Size(406,25),Text="创建桌面快捷方式",Checked=true,ForeColor=Color.White};
        next=ActionButton(32,342,486,43,"开始安装");
        Controls.AddRange(new Control[]{location,key,progress,shortcut});AcceptButton=next;
        timer.Tick+=(s,e)=>{
            caption.Text="已用 "+clock.Elapsed.ToString(@"mm\:ss")+"   ·   "+Folder;
        };
        FormClosing+=(s,e)=>{if(busy && e.CloseReason==CloseReason.UserClosing)e.Cancel=true;};
        next.Click+=async(s,e)=>{
            if(busy)return;
            try{
                if(!ready){
                    Folder=Jarvis.Validate(location.Text);
                    busy=true;next.Enabled=false;shortcut.Enabled=false;
                    label.Visible=location.Visible=browse.Visible=false;progress.Visible=true;
                    caption.Text=Folder;clock.Restart();timer.Start();
                    next.Text="正在安装…";heading.Text="正在准备栖络";detail.Text="解压程序文件";
                    int code=await Task.Run(()=>{
                        if(!unpacked || prepared!=Folder){
                            Jarvis.Extract(Folder,value=>BeginInvoke((Action)(()=>{progress.Value=value*7/10;detail.Text="解压程序文件  "+value+"%";})));
                            if(!File.Exists(Path.Combine(Folder,"Qilo.exe")))File.Copy(Application.ExecutablePath,Path.Combine(Folder,"Qilo.exe"));
                            prepared=Folder;unpacked=true;
                        }
                        return Setup(extra);
                    });
                    if(code!=0)throw new IOException("请检查网络和磁盘空间后重试。已下载的文件可以复用。");
                    ready=true;
                    if(!File.Exists(Path.Combine(Folder,@"jarvis\.env")) &&
                       !File.Exists(Path.Combine(Folder,@"jarvis\runtime\desktop.key")) &&
                       String.IsNullOrEmpty(Environment.GetEnvironmentVariable("DEEPSEEK_API_KEY"))){
                        heading.Text="连接 DeepSeek";detail.Text="输入自己的 API 密钥，Windows 会为当前用户加密保存。对话和相关资料会发送给模型，可能计费。";
                        caption.Text="已安装到 "+Folder;key.Visible=true;key.Focus();next.Text="保存并打开栖络";return;
                    }
                }
                if(key.Visible){
                    var secret=key.Text.Trim();
                    if(!System.Text.RegularExpressions.Regex.IsMatch(secret,@"^[!-~]{8,512}$")){
                        caption.Text="请填写完整密钥，不能包含空格。";return;
                    }
                    byte[] enc=ProtectedData.Protect(Encoding.Unicode.GetBytes(secret),null,DataProtectionScope.CurrentUser);
                    File.WriteAllText(Path.Combine(Folder,@"jarvis\runtime\desktop.key"),BitConverter.ToString(enc).Replace("-","").ToLowerInvariant(),Encoding.ASCII);
                    key.Clear();
                }
                Shortcut=shortcut.Checked;Launch=true;busy=false;Close();
            }catch(Exception ex){
                if(!ready){heading.Text="暂时无法安装";label.Visible=location.Visible=browse.Visible=true;next.Text="重试";}
                caption.Text=ex.Message;
            }finally{
                busy=false;timer.Stop();progress.Visible=false;next.Enabled=true;shortcut.Enabled=true;
            }
        };
    }
    void Stage(string line){
        if(line==null || !line.StartsWith("J9:"))return;
        string[] steps={"tools","desktop","mobile","upgrade","packages","voice","memory","check","optional"};
        string[] names={"下载并校验运行环境","安装智能体与桌面组件","准备手机连接","检查已有配置","安装语音依赖","下载语音模型","准备记忆索引","检查组件","安装高级语音"};
        int i=Array.IndexOf(steps,line.Substring(3));
        BeginInvoke((Action)(()=>{
            if(!busy)return;
            if(i>=0){progress.Value=i<=3?71+i*6:89+i;detail.Text=names[i]+"…";}
            if(line.StartsWith("J9:bytes:"))detail.Text="正在下载  "+line.Substring(9);
        }));
    }
    int Setup(bool extra){
        var config=Jarvis.Command(Folder,Jarvis.Script(Folder)," -SetupOnly"+(extra?" -LocalVoice":""));
        config.RedirectStandardOutput=true;config.RedirectStandardError=true;
        using(var process=new Process()){
            process.StartInfo=config;process.OutputDataReceived+=(s,e)=>Stage(e.Data);
            process.ErrorDataReceived+=(s,e)=>{};
            process.Start();process.BeginOutputReadLine();process.BeginErrorReadLine();
            process.WaitForExit();return process.ExitCode;
        }
    }
}
