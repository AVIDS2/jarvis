using System;
using System.IO;
using System.Drawing;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Drawing.Drawing2D;

sealed class Welcome : Form {
    public string Folder;
    public bool Launch, Shortcut, Deferred;
    readonly Label heading, detail, caption, label;
    readonly TextBox key, location;
    readonly Track progress;
    readonly Pill next, browse, cancel;
    readonly Choice shortcut;
    readonly Timer timer=new Timer{Interval=1000};
    readonly Stopwatch clock=new Stopwatch();
    bool busy, ready, unpacked;
    string prepared;
    Label Line(int x,int y,int width,int height,int size,string value,bool bold=false,bool card=false){
        var text=new Label{Bounds=new Rectangle(x,y,width,height),Text=value,UseMnemonic=false,
            AutoEllipsis=true,BackColor=card?Color.White:M3.Paper,
            ForeColor=bold?M3.Ink:M3.Mute,Font=M3.Font(size,bold)};
        Controls.Add(text);return text;
    }
    Pill ActionButton(int x,int y,int w,int h,string value,int kind){
        var b=new Pill(kind){Text=value,Bounds=new Rectangle(x,y,w,h),BackColor=kind==1?Color.White:M3.Paper};
        Controls.Add(b);return b;
    }
    protected override void OnPaint(PaintEventArgs e){
        base.OnPaint(e);
        var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;
        M3.Wave(g,M3.Blue,55,42,.48f);
        M3.Art(g,530,103);
        M3.Fill(g,Color.White,30,196,602,166,26);
        if(!busy){
            int width=ready?554:448;
            M3.Fill(g,M3.Field,54,247,width,48,14);
            if((ready?key:location).Focused){
                using(var shape=M3.Round(54,247,width,48,14))
                using(var pen=new Pen(M3.Blue,1.8f))g.DrawPath(pen,shape);
            }
            if(!ready){
                using(var pen=new Pen(M3.Mute,1.6f)){
                    pen.LineJoin=LineJoin.Round;
                    g.DrawPolygon(pen,new[]{new Point(71,264),new Point(78,264),new Point(81,267),new Point(89,267),new Point(89,279),new Point(71,279)});
                    g.DrawLine(pen,71,269,89,269);
                }
            }
        }
    }
    public Welcome(string path,bool installed,bool extra){
        Folder=path;unpacked=installed;prepared=installed?path:null;
        Icon=System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        Text="栖络 Qilo 安装程序";StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedDialog;MaximizeBox=false;
        Font=M3.Font(14);AutoScaleMode=AutoScaleMode.None;DoubleBuffered=true;
        ClientSize=new Size(662,478);BackColor=M3.Paper;
        Line(78,29,104,30,17,"栖络 Qilo",true);
        Line(166,34,120,24,12,"0.9.2   ·   Windows");
        heading=Line(37,77,365,48,31,"安装栖络",true);
        detail=Line(40,135,383,53,15,extra?"同时安装高级语音组件，需要 Git 和 uv。":"自带文字对话和手机配对。安装后填写模型密钥，\n需要语音和记忆时再到「设置 → 存储」添加。");
        label=Line(53,215,544,27,15,"安装位置",true,true);
        location=new TextBox{Location=new Point(102,260),Width=382,Font=M3.Font(15),BackColor=M3.Field,ForeColor=M3.Ink,
            BorderStyle=BorderStyle.None,Text=path,ReadOnly=installed,AccessibleName="安装位置"};
        browse=ActionButton(514,248,94,46,"更改",1);browse.Enabled=!installed;
        browse.Click+=(s,e)=>{
            using(var dlg=new FolderBrowserDialog{Description="选择安装位置，将在所选目录下创建 Qilo 文件夹",ShowNewFolderButton=true}){
                if(dlg.ShowDialog(this)==DialogResult.OK){
                    string p=dlg.SelectedPath;
                    location.Text=String.Equals(Path.GetFileName(p),"Qilo",StringComparison.OrdinalIgnoreCase)?p:Path.Combine(p,"Qilo");
                    location.SelectionStart=location.Text.Length;location.ScrollToCaret();
                }
            }
        };
        caption=Line(54,309,551,43,13,"",false,true);
        Action refresh=()=>{
            caption.ForeColor=M3.Mute;
            try{
                string dest=Jarvis.Validate(location.Text);
                var d=new DriveInfo(Path.GetPathRoot(dest));
                caption.Text=String.Format("建议预留 700 MB      ·      {0} 盘可用 {1:N1} GB",d.Name[0],d.AvailableFreeSpace/1073741824.0);
            }catch{caption.Text="请输入完整路径，例如 D:\\Apps\\Qilo";}
        };
        refresh();location.TextChanged+=(s,e)=>refresh();
        key=new TextBox{BackColor=M3.Field,ForeColor=M3.Ink,BorderStyle=BorderStyle.None,
             Location=new Point(72,260),Width=510,MaxLength=512,UseSystemPasswordChar=true,Visible=false,Font=M3.Font(15),AccessibleName="API 密钥"};
        foreach(var field in new[]{key,location}){
            field.GotFocus+=(s,e)=>Invalidate();field.LostFocus+=(s,e)=>Invalidate();
        }
        progress=new Track{Location=new Point(55,260),Size=new Size(550,12),Visible=false};
        shortcut=new Choice{Location=new Point(39,403),Size=new Size(230,32),Text="创建桌面快捷方式",Checked=true,BackColor=M3.Paper};
        cancel=ActionButton(385,395,88,48,"取消",0);
        cancel.Click+=(s,e)=>{
            if(ready){Deferred=true;Shortcut=shortcut.Checked;}
            Close();
        };CancelButton=cancel;
        next=ActionButton(480,393,148,52,"开始安装",2);
        Controls.AddRange(new Control[]{location,key,progress,shortcut});AcceptButton=next;
        location.TabIndex=0;browse.TabIndex=1;shortcut.TabIndex=2;next.TabIndex=3;cancel.TabIndex=4;
        Shown+=(s,e)=>{
            if(installed&&!extra&&File.Exists(Path.Combine(Folder,@"jarvis\runtime\desktop-installed"))){
                ready=true;
                PromptKey();
            }else{
                next.Focus();
                location.Select(location.TextLength,0);
                location.ScrollToCaret();
            }
        };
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
                    location.Visible=browse.Visible=cancel.Visible=false;progress.Visible=true;
                    label.Text="准备安装文件";caption.ForeColor=M3.Mute;Invalidate();
                    caption.Text=Folder;clock.Restart();timer.Start();
                    next.Text="正在安装…";heading.Text="正在准备栖络";detail.Text="正在将栖络安装到你选择的文件夹。";
                    int code=await Task.Run(()=>{
                        if(!unpacked || prepared!=Folder){
                            Jarvis.Extract(Folder,value=>BeginInvoke((Action)(()=>{progress.Value=value*7/10;label.Text="正在解压程序文件    "+value+"%";})));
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
                        PromptKey();return;
                    }
                }
                if(key.Visible){
                    var secret=key.Text.Trim();
                    if(!System.Text.RegularExpressions.Regex.IsMatch(secret,@"^[!-~]{8,512}$")){
                        caption.ForeColor=M3.C(0xb3261e);caption.Text="请填写完整密钥，不能包含空格。";return;
                    }
                    byte[] enc=ProtectedData.Protect(Encoding.Unicode.GetBytes(secret),null,DataProtectionScope.CurrentUser);
                    File.WriteAllText(Path.Combine(Folder,@"jarvis\runtime\desktop.key"),BitConverter.ToString(enc).Replace("-","").ToLowerInvariant(),Encoding.ASCII);
                    key.Clear();
                }
                Shortcut=shortcut.Checked;Launch=true;busy=false;Close();
            }catch(Exception ex){
                if(!ready){heading.Text="暂时无法安装";location.Visible=browse.Visible=true;label.Text="安装位置";detail.Text="请检查安装位置和可用空间，调整后可重新尝试。";next.Text="重试";}
                caption.ForeColor=M3.C(0xb3261e);caption.Text=ex.Message;
            }finally{
                busy=false;timer.Stop();progress.Visible=false;next.Enabled=true;cancel.Visible=true;shortcut.Enabled=true;Invalidate();
            }
        };
    }
    void PromptKey(){
        heading.Text="连接 DeepSeek";
        detail.Text="填写自己的 API 密钥。对话和相关资料会发送给模型，使用时可能产生费用。";
        label.Text="API 密钥";
        caption.Text="密钥由 Windows 加密保存，仅当前账户可用。";
        location.Visible=browse.Visible=false;
        key.Visible=true;key.Focus();
        next.Text="保存并打开";cancel.Text="稍后设置";Invalidate();
    }
    void Stage(string line){
        if(line==null || !line.StartsWith("J9:"))return;
        string[] steps={"tools","desktop","mobile","upgrade","packages","voice","memory","check","optional"};
        string[] names={"下载并校验运行环境","安装智能体与桌面组件","准备手机连接","检查已有配置","安装语音依赖","下载语音模型","准备记忆索引","检查组件","安装高级语音"};
        int i=Array.IndexOf(steps,line.Substring(3));
        BeginInvoke((Action)(()=>{
            if(!busy)return;
            if(i>=0){progress.Value=i<=3?71+i*6:89+i;label.Text=names[i]+"…";}
            if(line.StartsWith("J9:bytes:"))label.Text="正在下载  "+line.Substring(9);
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
