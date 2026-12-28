using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using System.Threading.Tasks;

sealed class Welcome : Form {
    readonly string folder, script;
    readonly Label heading, detail, caption;
    readonly TextBox key;
    readonly ProgressBar progress;
    readonly Button next;
    bool busy, ready;
    public bool Launch;
    public bool Shortcut;
    readonly CheckBox shortcut;
    Label AddText(int y, int height, int size, string text) {
        var label = new Label { Location=new Point(32,y), Size=new Size(440,height), Text=text,
            ForeColor=size>12 ? Color.White : Color.FromArgb(178,191,214),
            Font=new Font("Microsoft YaHei UI",size, size>12 ? FontStyle.Bold : FontStyle.Regular) };
        Controls.Add(label);
        return label;
    }
    public Welcome(string path, string file, bool extra) {
        folder=path; script=file;
        Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Text="Jarvis  ·  0.9.0";
        StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedDialog;
        MaximizeBox=false; MinimizeBox=true;
        ClientSize=new Size(510,372);
        BackColor=Color.FromArgb(17,21,30);
        Font=new Font("Microsoft YaHei UI",10);
        AddText(24,24,10,"J A R V I S     /     0.9").ForeColor=Color.FromArgb(137,180,255);
        heading=AddText(61,48,20,"在这台电脑上安装 Jarvis");
        detail=AddText(119,82,10,extra ? "将额外安装高级语音包，需要 Git 和 uv。" :
            "自动安装语音、记忆和后台手机网关。请预留 6 GB 空间并保持联网。升级前请退出旧版，原目录保留。");
        caption=AddText(206,48,10,"");
        key=new TextBox{Location=new Point(34,205),Width=438,MaxLength=512,UseSystemPasswordChar=true,Visible=false};
        progress=new ProgressBar{Location=new Point(34,213),Size=new Size(438,6),Visible=false};
        shortcut=new CheckBox{Location=new Point(32,258),Size=new Size(320,26),Text="创建桌面快捷方式",Checked=true,ForeColor=Color.White};
        next=new Button{Text="开始安装",Location=new Point(32,301),Size=new Size(442,44),FlatStyle=FlatStyle.Flat,
            BackColor=Color.FromArgb(170,201,255),ForeColor=BackColor};
        next.FlatAppearance.BorderSize=0;
        Controls.AddRange(new Control[]{key,progress,shortcut,next});
        AcceptButton=next;
        FormClosing+=(s,e)=>{ if(busy && e.CloseReason==CloseReason.UserClosing) e.Cancel=true; };
        next.Click+=async (s,e)=>{
            if(busy)return;
            try {
                if(!ready){
                    busy=true;next.Enabled=false;shortcut.Enabled=false;progress.Visible=true;
                    next.Text="正在准备…";heading.Text="正在安装";caption.Text="";
                    detail.Text="连接下载源并校验文件。首次安装会下载多个模型。";
                    int code=await Task.Run(()=>Setup(extra));
                    busy=false;progress.Visible=false;next.Enabled=true;shortcut.Enabled=true;
                    if(code!=0){
                        heading.Text="安装未完成";next.Text="重试";
                        caption.Text="请检查网络、可用空间和旧版进程，已完成的下载可复用。";
                        return;
                    }
                    ready=true;
                    if(!File.Exists(Path.Combine(folder,@"jarvis\.env")) &&
                       !File.Exists(Path.Combine(folder,@"jarvis\runtime\desktop.key")) &&
                       String.IsNullOrEmpty(Environment.GetEnvironmentVariable("DEEPSEEK_API_KEY"))){
                        heading.Text="连接 DeepSeek";
                        detail.Text="请输入自己的 API 密钥。密钥由 Windows 为当前用户加密保存。对话、相关记忆与工具结果会发给模型，可能计费。只在可信电脑上使用。";
                        key.Visible=true; key.Focus(); next.Text="保存并打开 Jarvis";return;
                    }
                }
                if(key.Visible){
                    var secret=key.Text.Trim();
                    if(!System.Text.RegularExpressions.Regex.IsMatch(secret,@"^[!-~]{8,512}$")){
                        detail.Text="请填写完整密钥，密钥中不能包含空格。"; return;
                    }
                    byte[] enc=ProtectedData.Protect(Encoding.Unicode.GetBytes(secret),null,DataProtectionScope.CurrentUser);
                    var filename=Path.Combine(folder,@"jarvis\runtime\desktop.key");
                    using(var output=new StreamWriter(new FileStream(filename,FileMode.CreateNew),Encoding.ASCII))
                        output.Write(BitConverter.ToString(enc).Replace("-","").ToLowerInvariant());
                    key.Clear();
                }
                Shortcut=shortcut.Checked;Launch=true;Close();
            }catch(Exception ex){busy=false;MessageBox.Show(ex.Message,"Jarvis");Close();}
        };
    }
    void Stage(string line){
        if(line==null || !line.StartsWith("J9:"))return;
        string[] steps={"tools","desktop","mobile","packages","voice","memory","check","upgrade","optional"};
        string[] names={"下载并校验独立运行环境","安装智能体和桌面组件","准备手机扫码连接","安装本地语音依赖","下载并校验语音模型","准备文字识别和记忆索引","检查语音引擎并构建界面","复制并核验旧版数据","安装可选的高级语音"};
        int i=Array.IndexOf(steps,line.Substring(3));
        if(i>=0)BeginInvoke((Action)(()=>{progress.Value=5+i*11;detail.Text=names[i]+"…";}));
    }
    int Setup(bool extra){
        var config=Jarvis.Command(folder,script," -SetupOnly"+(extra?" -LocalVoice":""));
        config.RedirectStandardOutput=true; config.RedirectStandardError=true;
        using(var process=new Process()){
            process.StartInfo=config;
            process.OutputDataReceived+=(s,e)=>Stage(e.Data);
            process.ErrorDataReceived+=(s,e)=>{if(e.Data!=null && e.Data.Contains("J9:space"))
                BeginInvoke((Action)(()=>detail.Text="安装盘至少需要 6 GB 可用空间。"));};
            process.Start();process.BeginOutputReadLine();process.BeginErrorReadLine();
            process.WaitForExit();return process.ExitCode;
        }
    }
}
