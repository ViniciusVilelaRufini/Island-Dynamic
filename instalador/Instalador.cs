// The one-file installer: a window with a button around instalar.ps1 and desinstalar.ps1, which come inside it.
// Built by instalador/criar.ps1 with the compiler that Windows already has (C# 5).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Text;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("Instalador da Ilha")]
[assembly: AssemblyProduct("Ilha")]
[assembly: AssemblyVersion("1.0.0.0")]

static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        // For tests: no window. The other words go to instalar.ps1, only if they are known switches.
        if (args.Contains("/silencioso"))
        {
            var job = new Job();
            job.Run(false, args.Where(a => Job.Known.Contains(a)).ToArray());
            string left;
            File.AppendAllText(Job.LogFile, string.Format("[{0} | {1} | {2:P0}]", job.Step, job.Problem, job.Progress(out left)), Encoding.UTF8);
            return job.Ok ? 0 : 1;
        }
        Application.EnableVisualStyles();
        Application.Run(new Window(args.Contains("/atualizar")));
        return 0;
    }
}

/// Runs one of the scripts in the background and tells how far it is.
class Job
{
    public static readonly string[] Known = { "-SemIcones", "-SemIniciar", "-NaoAbrir" };
    public static readonly string Home = Environment.GetEnvironmentVariable("USERPROFILE") ?? "";
    public static readonly string LogFile = Path.Combine(Path.GetTempPath(), "ilha-instalador.log");
    // What each ">> step" of instalar.ps1 is called here, and where the bar is when it starts.
    static readonly object[][] Steps = {
        new object[] { "Fechando", "Preparando", 0.01 }, new object[] { "Preparando o Python", "Baixando as peças da ilha", 0.03 },
        new object[] { "Copiando", "Montando a ilha", 0.34 }, new object[] { "Ouvido", "Baixando o ouvido", 0.36 },
        new object[] { "Voz", "Baixando a voz", 0.64 }, new object[] { "DeskDive", "Baixando o controle do computador", 0.88 },
        new object[] { "Conferindo", "Conferindo se está tudo certo", 0.92 }, new object[] { "Criando", "Criando os ícones", 0.98 },
        new object[] { "Abrindo", "Quase pronto", 0.99 } };
    // The big downloads: file being written, its size, and how much of the bar it is worth.
    static readonly object[][] Big = {
        new object[] { @"DeskDive\voz\small\model.bin.parcial", 483546902L, 0.27 },
        new object[] { @"DeskDive\voz\dora\kokoro-v1.0.onnx.parcial", 325532387L, 0.18 } };

    // Windows PowerShell writes to a pipe in the old console alphabet, which depends on the country.
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern uint GetOEMCP();
    static readonly Encoding Spoken = Encoding.GetEncoding((int)GetOEMCP());

    readonly StringBuilder _said = new StringBuilder();
    Process _process;
    double _start;
    public volatile string Step = "Preparando", Problem = "";
    public volatile bool Ok, Finished, Stopped;

    public static bool Installed { get { return File.Exists(Path.Combine(Home, @"Ilha\faceid\desktop.py")); } }

    public string Said { get { lock (_said) return _said.ToString(); } }

    public double Progress(out string detail)
    {
        detail = "";
        foreach (var big in Big)
        {
            var file = new FileInfo(Path.Combine(Home, (string)big[0]));
            if (!file.Exists) continue;
            double part = Math.Min(1.0, file.Length / (double)(long)big[1]);
            detail = string.Format("{0} de {1} MB", file.Length >> 20, (long)big[1] >> 20);
            return _start + part * (double)big[2];
        }
        return _start;
    }

    void Hear(string line)
    {
        if (line == null) return;
        lock (_said) _said.AppendLine(line);
        if (line.StartsWith(">> "))
        {
            foreach (var step in Steps)
                if (line.Substring(3).StartsWith((string)step[0])) { Step = (string)step[1]; _start = (double)step[2]; }
        }
        else if (line.StartsWith("Não deu certo: ")) Problem = line.Substring(15);
    }

    public void Run(bool remove, string[] switches)
    {
        string folder = Path.Combine(Path.GetTempPath(), "ilha-" + Guid.NewGuid().ToString("N"));
        try
        {
            if (!remove)
            {
                long free = new DriveInfo(Path.GetPathRoot(Home)).AvailableFreeSpace;
                if (free < (Installed ? 1L : 4L) << 30) throw new IOException("Falta espaço no disco. Libere pelo menos 4 GB e tente de novo.");
            }
            Directory.CreateDirectory(folder);
            string zip = Path.Combine(folder, "pacote.zip");
            using (var inside = Assembly.GetExecutingAssembly().GetManifestResourceStream("pacote.zip"))
            using (var file = File.Create(zip)) inside.CopyTo(file);
            ZipFile.ExtractToDirectory(zip, Path.Combine(folder, "p"));
            string script = Path.Combine(folder, "p", remove ? "desinstalar.ps1" : "instalar.ps1");
            string words = remove ? "-Sim" : string.Join(" ", switches);
            var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe"),
                "-NoProfile -ExecutionPolicy Bypass -Command \"& '"
                + script.Replace("'", "''") + "' " + words + "; exit $LASTEXITCODE\"")
            {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Spoken, StandardErrorEncoding = Spoken, WorkingDirectory = folder
            };
            using (var process = new Process { StartInfo = start })
            {
                process.OutputDataReceived += (s, e) => Hear(e.Data);
                process.ErrorDataReceived += (s, e) => Hear(e.Data);
                process.Start();
                _process = process;
                process.BeginOutputReadLine();
                process.BeginErrorReadLine();
                process.WaitForExit(int.MaxValue);  // not until the pipes close: the island stays open
                Thread.Sleep(400);
                Ok = process.ExitCode == 0 && !Stopped;
            }
        }
        catch (Exception e) { Problem = e.Message; Hear(e.ToString()); }
        finally
        {
            _process = null;
            try { File.WriteAllText(LogFile, Said, Encoding.UTF8); } catch (Exception) { }
            try { Directory.Delete(folder, true); } catch (Exception) { }
            if (!Ok && Problem == "") Problem = "Confira a internet e tente de novo.";
            Finished = true;
        }
    }

    public void Stop()
    {
        var process = _process;
        if (process == null) return;
        Stopped = true;
        try
        {
            Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "taskkill.exe"), "/PID " + process.Id + " /T /F")
            { UseShellExecute = false, CreateNoWindow = true }).WaitForExit(8000);
        }
        catch (Exception) { }
    }
}

class Window : Form
{
    class Spot { public string Text; public RectangleF Box; public Action Press; public bool Main; }

    static readonly Color White = Color.FromArgb(245, 245, 247), Grey = Color.FromArgb(160, 160, 165);
    readonly System.Windows.Forms.Timer _clock = new System.Windows.Forms.Timer { Interval = 16 };
    readonly DateTime _born = DateTime.Now;
    readonly List<Spot> _spots = new List<Spot>();
    float _scale = 1;
    double _bar;
    bool _with = true, _removing, _dragging, _alone;
    DateTime _ended;
    Spot _over;
    Point _grab;
    Job _job;
    string _page = "start";

    /// atOnce: opened by the island's own button, where the person already asked for the update.
    public Window(bool atOnce = false)
    {
        Text = "Instalar a Ilha";
        FormBorderStyle = FormBorderStyle.None;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.FromArgb(11, 11, 12);
        DoubleBuffered = true;
        KeyPreview = true;
        try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); } catch (Exception) { }
        using (var g = CreateGraphics()) _scale = g.DpiX / 96f;
        ClientSize = new Size((int)(520 * _scale), (int)(380 * _scale));
        using (var shape = Round(new RectangleF(0, 0, ClientSize.Width, ClientSize.Height), 30 * _scale)) Region = new Region(shape);
        _clock.Tick += (s, e) => Tick();
        _clock.Start();
        Arrange();
        _alone = atOnce && Job.Installed;
        if (_alone) Shown += (s, e) => Install();
    }

    static GraphicsPath Round(RectangleF b, float r)
    {
        var path = new GraphicsPath();
        float d = Math.Min(r * 2, Math.Min(b.Width, b.Height));
        path.AddArc(b.X, b.Y, d, d, 180, 90);
        path.AddArc(b.Right - d, b.Y, d, d, 270, 90);
        path.AddArc(b.Right - d, b.Bottom - d, d, d, 0, 90);
        path.AddArc(b.X, b.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    void Add(string text, float x, float y, float w, bool main, Action press)
    {
        _spots.Add(new Spot { Text = text, Box = new RectangleF(x, y, w, 44), Press = press, Main = main });
    }

    void Arrange()
    {
        _spots.Clear();
        _over = null;
        bool there = Job.Installed;
        if (_page == "start")
        {
            Add(there ? "Atualizar" : "Instalar", 160, 236, 200, true, Install);
            if (there) Add("Remover a ilha", 180, 292, 160, false, () => { _page = "sure"; Arrange(); });
            else _spots.Add(new Spot { Text = "check", Box = new RectangleF(140, 296, 240, 28), Press = () => _with = !_with });
        }
        else if (_page == "sure")
        {
            Add("Cancelar", 120, 260, 130, true, () => { _page = "start"; Arrange(); });
            Add("Remover", 270, 260, 130, false, () => Begin(true));
        }
        else if (_page == "failed")
        {
            Add("Tentar de novo", 90, 268, 160, true, () => Begin(_removing));
            Add("Ver detalhes", 270, 268, 160, false, () => { try { Process.Start("notepad.exe", "\"" + Job.LogFile + "\""); } catch (Exception) { } });
        }
        else if (_page == "done") Add("Fechar", 180, 268, 160, true, Close);
        _spots.Add(new Spot { Text = "x", Box = new RectangleF(466, 16, 36, 36), Press = Close });
        Invalidate();
    }

    void Install() { Begin(false); }

    void Begin(bool remove)
    {
        _removing = remove;
        _bar = 0;
        _page = "working";
        _job = new Job();
        // An update leaves the choice about opening with Windows as it is.
        var switches = !remove && (Job.Installed || !_with) ? new[] { "-SemIniciar" } : new string[0];
        var job = _job;
        new Thread(() => job.Run(remove, switches)) { IsBackground = true }.Start();
        Arrange();
    }

    void Tick()
    {
        if (_page == "working")
        {
            string detail;
            _bar += (Math.Max(_bar, _job.Progress(out detail)) - _bar) * 0.06;
            if (_job.Finished) { _page = _job.Ok ? "done" : "failed"; _ended = DateTime.Now; Arrange(); }
        }
        else if (_page == "done" && _alone && (DateTime.Now - _ended).TotalSeconds > 4) { Close(); return; }
        Invalidate();
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (_page == "working" && e.CloseReason == CloseReason.UserClosing)
        {
            var answer = MessageBox.Show(this, "Ainda não terminou. Quer parar?\n\nVocê pode abrir o instalador depois: ele continua de onde parou.",
                "Ilha", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes && _page == "working") { e.Cancel = true; return; }
        }
        if (_job != null && !_job.Finished) _job.Stop();
        base.OnFormClosing(e);
    }

    Spot At(Point where)
    {
        var point = new PointF(where.X / _scale, where.Y / _scale);
        return _spots.LastOrDefault(s => s.Box.Contains(point));
    }

    protected override void OnMouseDown(MouseEventArgs e) { _dragging = e.Button == MouseButtons.Left && At(e.Location) == null; _grab = e.Location; }

    protected override void OnMouseMove(MouseEventArgs e)
    {
        if (_dragging) { Location = new Point(Left + e.X - _grab.X, Top + e.Y - _grab.Y); return; }
        _over = At(e.Location);
        Cursor = _over != null ? Cursors.Hand : Cursors.Default;
    }

    protected override void OnMouseUp(MouseEventArgs e)
    {
        var spot = At(e.Location);
        if (!_dragging && e.Button == MouseButtons.Left && spot != null && spot == At(_grab)) spot.Press();
        _dragging = false;
    }

    protected override void OnKeyDown(KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Escape) Close();
        var main = _spots.FirstOrDefault(s => s.Main);
        if (e.KeyCode == Keys.Enter && main != null) main.Press();
    }

    void Write(Graphics g, string text, float size, Color color, float y, bool bold = false, float height = 24)
    {
        WriteIn(g, text, size, color, new RectangleF(40, y, 440, height), bold);
    }

    void WriteIn(Graphics g, string text, float size, Color color, RectangleF box, bool bold = false)
    {
        using (var font = new Font(bold ? "Segoe UI Semibold" : "Segoe UI", size, GraphicsUnit.Pixel))
        using (var brush = new SolidBrush(color))
        using (var middle = new StringFormat { Alignment = StringAlignment.Center, LineAlignment = StringAlignment.Center, Trimming = StringTrimming.EllipsisWord })
            g.DrawString(text, font, brush, box, middle);
    }

    protected override void OnPaint(PaintEventArgs e) { Draw(e.Graphics, _scale); }

    public void Draw(Graphics g, float scale)
    {
        g.SmoothingMode = SmoothingMode.AntiAlias;
        g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
        g.ScaleTransform(scale, scale);
        double t = (DateTime.Now - _born).TotalSeconds;
        using (var edge = new Pen(Color.FromArgb(48, 255, 255, 255), 1.4f)) using (var path = Round(new RectangleF(0.7f, 0.7f, 518.6f, 378.6f), 29.5f)) g.DrawPath(edge, path);
        DrawIsland(g, t);
        string title, text;
        if (_page == "start")
        {
            bool there = Job.Installed;
            title = there ? "A ilha já está neste PC" : "Instalar a Ilha";
            text = there ? "Você pode atualizar para esta versão.\nSuas contas e escolhas continuam."
                         : "Baixa cerca de 1,5 GB. O tempo depende da sua internet.\nNão mexe na senha nem no login do Windows.";
        }
        else if (_page == "sure") { title = "Remover a ilha?"; text = "Apaga as pastas Ilha e DeskDive do seu usuário,\ncom a voz, as contas conectadas e os seus plugins."; }
        else if (_page == "working")
        {
            string detail;
            _job.Progress(out detail);
            title = _removing ? "Removendo…" : _job.Step + "…";
            text = _removing ? "" : detail != "" ? detail : "Pode usar o PC normalmente enquanto isso.";
        }
        else if (_page == "done") { title = _removing ? "A ilha foi removida" : "Pronto!"; text = _removing ? "" : "A ilha está no topo da sua tela.\nAgora é só conectar as contas que quiser."; }
        else { title = "Não deu certo desta vez"; text = _job.Problem; }
        Write(g, title, 23, White, 142, true, 34);
        Write(g, text, 14, Grey, 180, false, _page == "failed" ? 56 : 44);
        if (_page == "working" && !_removing)
        {
            using (var back = new SolidBrush(Color.FromArgb(46, 255, 255, 255))) using (var path = Round(new RectangleF(80, 250, 360, 8), 4)) g.FillPath(back, path);
            using (var front = new SolidBrush(White)) using (var path = Round(new RectangleF(80, 250, Math.Max(8, (float)(360 * _bar)), 8), 4)) g.FillPath(front, path);
            Write(g, (int)(_bar * 100) + "%", 14, White, 268, true);
        }
        foreach (var spot in _spots) DrawSpot(g, spot);
    }

    void DrawSpot(Graphics g, Spot spot)
    {
        bool over = spot == _over;
        if (spot.Text == "x")
        {
            using (var pen = new Pen(over ? White : Grey, 1.6f)) { g.DrawLine(pen, 479, 29, 489, 39); g.DrawLine(pen, 489, 29, 479, 39); }
            return;
        }
        if (spot.Text == "check")
        {
            var box = new RectangleF(spot.Box.X + 4, spot.Box.Y + 5, 18, 18);
            using (var path = Round(box, 5)) using (var brush = new SolidBrush(_with ? Color.FromArgb(50, 215, 75) : Color.FromArgb(60, 60, 63))) g.FillPath(brush, path);
            if (_with) using (var pen = new Pen(Color.Black, 2.2f)) g.DrawLines(pen, new[] { new PointF(box.X + 4, box.Y + 9), new PointF(box.X + 8, box.Y + 13), new PointF(box.X + 14, box.Y + 5) });
            WriteIn(g, "Abrir junto com o Windows", 14, over ? White : Grey, new RectangleF(spot.Box.X + 26, spot.Box.Y, 200, 28));
            return;
        }
        Color fill = spot.Main ? (over ? Color.White : White) : Color.FromArgb(over ? 58 : 38, 255, 255, 255);
        using (var path = Round(spot.Box, 22)) using (var brush = new SolidBrush(fill)) g.FillPath(brush, path);
        WriteIn(g, spot.Text, 15, spot.Main ? Color.Black : White, spot.Box, true);
    }

    /// A small island that breathes; while it works, its sound bars dance.
    void DrawIsland(Graphics g, double t)
    {
        bool busy = _page == "working";
        float w = 168 + (float)Math.Sin(t * 2) * (busy ? 7 : 3), x = 260 - w / 2;
        var box = new RectangleF(x, 62, w, 50);
        using (var path = Round(box, 25)) using (var fill = new LinearGradientBrush(new RectangleF(x - 1, 61, w + 2, 52), Color.FromArgb(74, 122, 160), Color.FromArgb(192, 128, 98), 0f)) g.FillPath(fill, path);
        using (var path = Round(new RectangleF(x + 2, 64, w - 4, 46), 23)) g.FillPath(Brushes.Black, path);
        if (_page == "done")
        {
            using (var pen = new Pen(Color.FromArgb(50, 215, 75), 4) { StartCap = LineCap.Round, EndCap = LineCap.Round, LineJoin = LineJoin.Round })
                g.DrawLines(pen, new[] { new PointF(249, 87), new PointF(257, 95), new PointF(272, 79) });
            return;
        }
        using (var dot = new SolidBrush(White)) g.FillEllipse(dot, x + 18, 77, 20, 20);
        using (var pen = new Pen(Color.FromArgb(100, 196, 255), 5) { StartCap = LineCap.Round, EndCap = LineCap.Round })
            for (int n = 0; n < 3; n++)
            {
                float tall = (n == 1 ? 9 : 5) + (busy ? (float)Math.Abs(Math.Sin(t * 5 + n * 1.3)) * 6 : 0), at = x + w - 50 + n * 12;
                g.DrawLine(pen, at, 87 - tall, at, 87 + tall);
            }
    }

#if PICTURES
    /// Draws a page without showing the window, for the guide and to check it.
    public void Picture(string page, string file)
    {
        _page = page;
        if (page == "working") { _job = new Job { Step = "Baixando o ouvido" }; _bar = 0.47; }
        if (page == "failed") _job = new Job { Problem = "Confira a internet e tente de novo." };
        Arrange();
        using (var image = new Bitmap(1040, 760))
        {
            using (var g = Graphics.FromImage(image))
            {
                using (var path = Round(new RectangleF(0, 0, 1040, 760), 60)) using (var brush = new SolidBrush(BackColor)) { g.SmoothingMode = SmoothingMode.AntiAlias; g.FillPath(brush, path); }
                Draw(g, 2);
            }
            image.Save(file);
        }
    }
#endif
}

#if PICTURES
static class Pictures
{
    [STAThread]
    static void Main(string[] args)
    {
        foreach (var page in new[] { "start", "working", "done", "failed", "sure" })
            using (var window = new Window()) window.Picture(page, Path.Combine(args[0], "inst_" + page + ".png"));
    }
}
#endif
