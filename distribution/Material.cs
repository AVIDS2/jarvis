using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

static class M3 {
    public static Color C(int hex) {return Color.FromArgb(255,(hex>>16)&255,(hex>>8)&255,hex&255);}
    public static readonly Color Paper=C(0xf4f7fe),Blue=C(0x165dcc),Ink=C(0x182335),Mute=C(0x536177),Field=C(0xeff3fa);
    public static Font Font(int px,bool bold=false){
        return new Font("Microsoft YaHei UI",px,bold?FontStyle.Bold:FontStyle.Regular,GraphicsUnit.Pixel);
    }
    public static GraphicsPath Round(float x,float y,float w,float h,float r){
        var a=new GraphicsPath();float d=r*2;
        a.AddArc(x,y,d,d,180,90);a.AddArc(x+w-d,y,d,d,270,90);
        a.AddArc(x+w-d,y+h-d,d,d,0,90);a.AddArc(x,y+h-d,d,d,90,90);a.CloseFigure();
        return a;
    }
    public static void Fill(Graphics g,Color c,float x,float y,float w,float h,float r){
        using(var p=Round(x,y,w,h,r))using(var b=new SolidBrush(c))g.FillPath(b,p);
    }
    public static void Wave(Graphics g,Color c,float x,float y,float scale){
        var heights=new int[]{16,38,56,29,19};
        for(int i=0;i<5;i++){
            float h=heights[i]*scale;
            Fill(g,c,x+(i-2)*12*scale-3.5f*scale,y-h/2,7*scale,h,3.5f*scale);
        }
    }
    static void Spark(Graphics g,int x,int y,int r,int color){
        using(var p=new GraphicsPath()){
            for(int i=0;i<4;i++){
                double angle=i*Math.PI/2;
                float a=(float)Math.Cos(angle),b=(float)Math.Sin(angle);
                p.AddBezier(x+a*r,y+b*r,x+a*r*.31f,y+b*r*.31f,x-b*r*.31f,y+a*r*.31f,x-b*r,y+a*r);
            }
            using(var brush=new SolidBrush(C(color)))g.FillPath(brush,p);
        }
    }
    public static void Art(Graphics g,int x,int y){
        var state=g.Save();g.TranslateTransform(x,y);
        using(var sky=new SolidBrush(C(0xdde9ff)))g.FillEllipse(sky,-76,-63,148,133);
        using(var orbit=new Pen(C(0xa6c6fd),1.5f)){
            g.RotateTransform(-26);g.DrawEllipse(orbit,-104,-34,208,68);g.RotateTransform(26);
        }
        var edge=new PointF[360];
        for(int i=0;i<edge.Length;i++){
            double a=i*Math.PI/180, radius=55+3.3*Math.Cos(12*a+.5);
            edge[i]=new PointF((float)(radius*Math.Cos(a)),(float)(radius*Math.Sin(a)));
        }
        using(var paint=new LinearGradientBrush(new Point(-25,-56),new Point(36,56),C(0x689cff),C(0x214fce)))g.FillPolygon(paint,edge);
        Wave(g,Color.White,0,0,1);
        Spark(g,70,-45,23,0x8762dc);Spark(g,-66,33,18,0x16a58b);Spark(g,66,42,10,0x669bff);
        using(var b=new SolidBrush(C(0xffb630)))g.FillEllipse(b,-80,-44,13,13);
        g.Restore(state);
    }
}

sealed class Pill:Button{
    readonly int style;
    bool hover,down;
    readonly Timer motion=new Timer{Interval=16};
    float amount;
    void MoveTo(bool over){hover=over;motion.Start();}
    protected override void Dispose(bool disposing){if(disposing)motion.Dispose();base.Dispose(disposing);}
    public Pill(int type){
        style=type;Cursor=Cursors.Hand;FlatStyle=FlatStyle.Flat;FlatAppearance.BorderSize=0;
        SetStyle(ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.AllPaintingInWmPaint,true);
        Font=M3.Font(14,true);
        motion.Tick+=(s,e)=>{
            float target=hover?1:0;
            amount+=(target-amount)*.32f;
            if(Math.Abs(target-amount)<.02){amount=target;motion.Stop();}
            Invalidate();
        };
    }
    protected override void OnMouseEnter(EventArgs e){base.OnMouseEnter(e);MoveTo(true);}
    protected override void OnMouseLeave(EventArgs e){base.OnMouseLeave(e);down=false;MoveTo(false);}
    protected override void OnMouseDown(MouseEventArgs e){base.OnMouseDown(e);down=true;Invalidate();}
    protected override void OnMouseUp(MouseEventArgs e){base.OnMouseUp(e);down=false;Invalidate();}
    protected override void OnPaint(PaintEventArgs e){
        var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;g.Clear(BackColor);
        Color c=style==2?M3.Blue:style==1?M3.C(0xdde9ff):BackColor;
        Color over=style==2?M3.C(0x104ead):M3.C(0xd3e4ff);
        float a=Focused&&ShowFocusCues?1:amount;
        c=Color.FromArgb((int)(c.R+(over.R-c.R)*a),(int)(c.G+(over.G-c.G)*a),(int)(c.B+(over.B-c.B)*a));
        if(down)c=style==2?M3.C(0x0d398b):M3.C(0xc4d9ff);
        if(!Enabled)c=M3.C(0xe1e6f0);
        M3.Fill(g,c,1,1,Width-2,Height-2,(Height-2)/2f);
        var text=Enabled?(style==2?Color.White:M3.Blue):M3.Mute;
        TextRenderer.DrawText(g,Text,Font,ClientRectangle,text,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter|TextFormatFlags.NoPrefix);
    }
}

sealed class Choice:CheckBox{
    public Choice(){
        SetStyle(ControlStyles.UserPaint|ControlStyles.OptimizedDoubleBuffer,true);
        Font=M3.Font(14);Cursor=Cursors.Hand;
    }
    protected override void OnPaint(PaintEventArgs e){
        var g=e.Graphics;g.SmoothingMode=SmoothingMode.AntiAlias;g.Clear(BackColor);
        M3.Fill(g,Enabled&&Checked?M3.Blue:M3.Mute,3,7,18,18,5);
        if(Checked){
            using(var pen=new Pen(Color.White,2)){pen.LineJoin=LineJoin.Round;g.DrawLines(pen,new[]{new Point(7,16),new Point(11,20),new Point(17,12)});}
        }else M3.Fill(g,BackColor,5,9,14,14,3);
        TextRenderer.DrawText(g,Text,Font,new Rectangle(32,0,Width-34,32),Enabled?M3.Ink:M3.Mute,TextFormatFlags.VerticalCenter);
        if(Focused&&ShowFocusCues)ControlPaint.DrawFocusRectangle(g,ClientRectangle);
    }
}
sealed class Track:Control{
    int amount;
    public int Value{get{return amount;}set{amount=value;Invalidate();}}
    public Track(){DoubleBuffered=true;}
    protected override void OnPaint(PaintEventArgs e){
        var g=e.Graphics;g.Clear(Color.White);g.SmoothingMode=SmoothingMode.AntiAlias;
        M3.Fill(g,M3.C(0xdce7ff),0,2,Width,8,4);
        M3.Fill(g,M3.Blue,0,2,Math.Max(8,Width*Value/100),8,4);
    }
}
