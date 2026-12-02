using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// Borderless WebView2 pet. C# 5, so the .NET Framework csc.exe can build it.
// Transparent pixels use the form color key. The page posts "drag" on pointerdown.
sealed class PetForm : Form
{
    const int WM_NCLBUTTONDOWN = 0xA1;
    const int HTCAPTION = 2;
    const int WS_EX_TOOLWINDOW = 0x80;
    const string ServiceOrigin = "http://127.0.0.1:18765/";

    readonly string projectDir;
    WebView2 webView;
    ContextMenuStrip menu;
    Process serviceProcess;
    bool startedService;
    bool pageReady;
    bool closing;

    [DllImport("user32.dll")]
    static extern bool ReleaseCapture();

    [DllImport("user32.dll")]
    static extern IntPtr SendMessage(IntPtr hWnd, int msg, int wParam, int lParam);

    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindow(string className, string windowName);

    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int command);

    static Mutex instanceMutex;

    [STAThread]
    static void Main(string[] args)
    {
        if (!TakeInstance())
        {
            FocusExisting();
            return;
        }
        string projectDir = args.Length > 0 ? args[0] : Directory.GetCurrentDirectory();
        string script = Path.Combine(projectDir, "src", "grokbot_rednote.py");
        if (!File.Exists(script))
        {
            MessageBox.Show(
                "src\\grokbot_rednote.py was not found in\n" + projectDir,
                "Grokbot-RedNote");
            return;
        }
        SetProcessDPIAware();
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        try
        {
            Application.Run(new PetForm(projectDir));
        }
        catch (Exception ex)
        {
            AppendLog(PetLogPath(), ex.ToString());
            MessageBox.Show(ex.Message, "Grokbot-RedNote");
        }
    }

    static bool TakeInstance()
    {
        bool createdNew = false;
        try
        {
            instanceMutex = new Mutex(true, "Local\\GrokbotRedNotePet", out createdNew);
        }
        catch (AbandonedMutexException)
        {
            createdNew = true;
        }
        return createdNew;
    }

    static void FocusExisting()
    {
        IntPtr hwnd = FindWindow(null, "Grokbot-RedNote");
        if (hwnd == IntPtr.Zero) return;
        ShowWindow(hwnd, 9);
        SetForegroundWindow(hwnd);
    }

    PetForm(string projectDir)
    {
        this.projectDir = projectDir;
        Text = "Grokbot-RedNote";
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        TopMost = true;
        StartPosition = FormStartPosition.Manual;
        BackColor = Color.Magenta;
        TransparencyKey = Color.Magenta;
        float scale = 1f;
        using (Graphics graphics = Graphics.FromHwnd(IntPtr.Zero))
        {
            if (graphics.DpiX > 96f) scale = graphics.DpiX / 96f;
        }
        ClientSize = new Size((int)(220 * scale), (int)(280 * scale));
        KeyPreview = true;
        webView = new WebView2();
        webView.Dock = DockStyle.Fill;
        webView.DefaultBackgroundColor = Color.Transparent;
        Controls.Add(webView);
        menu = new ContextMenuStrip();
        ToolStripMenuItem closeItem = new ToolStripMenuItem("\u5173\u95ed");
        closeItem.Click += delegate { Close(); };
        menu.Items.Add(closeItem);
        PlaceWindow();
        KeyDown += OnKeyDown;
        LocationChanged += delegate { SavePosition(); };
        Load += delegate { InitBrowser(); };
    }

    protected override CreateParams CreateParams
    {
        get
        {
            CreateParams cp = base.CreateParams;
            cp.ExStyle |= WS_EX_TOOLWINDOW;
            return cp;
        }
    }

    void OnKeyDown(object sender, KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Escape) Close();
    }

    async void InitBrowser()
    {
        try
        {
            bool healthy = await Task.Run(new Func<bool>(EnsureService));
            if (IsDisposed || closing) return;
            if (!healthy)
            {
                MessageBox.Show(
                    this,
                    "The local service did not start.\nSee " + ServiceLogPath(),
                    "Grokbot-RedNote");
                Close();
                return;
            }
            string userData = Path.Combine(StateDir(), "WebView2");
            Directory.CreateDirectory(userData);
            CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, userData);
            await webView.EnsureCoreWebView2Async(env);
            if (IsDisposed || closing) return;
            CoreWebView2Settings settings = webView.CoreWebView2.Settings;
            settings.AreDefaultContextMenusEnabled = false;
            settings.AreDevToolsEnabled = false;
            settings.IsStatusBarEnabled = false;
            settings.IsZoomControlEnabled = false;
            settings.AreBrowserAcceleratorKeysEnabled = false;
            webView.CoreWebView2.NavigationStarting += OnNavigationStarting;
            webView.CoreWebView2.NavigationCompleted += OnNavigationCompleted;
            webView.CoreWebView2.WebMessageReceived += OnWebMessage;
            webView.CoreWebView2.ContextMenuRequested += OnContextMenu;
            webView.CoreWebView2.Navigate(ServiceOrigin + "avatar/pet.html");
        }
        catch (WebView2RuntimeNotFoundException)
        {
            MessageBox.Show(
                this,
                "WebView2 Runtime is missing.\nInstall it from\nhttps://go.microsoft.com/fwlink/p/?LinkId=2124703",
                "Grokbot-RedNote");
            Close();
        }
        catch (Exception ex)
        {
            Log(ex.ToString());
            MessageBox.Show(this, ex.Message, "Grokbot-RedNote");
            Close();
        }
    }

    void OnNavigationStarting(object sender, CoreWebView2NavigationStartingEventArgs e)
    {
        if (e.Uri != null && e.Uri.StartsWith(ServiceOrigin, StringComparison.Ordinal)) return;
        e.Cancel = true;
    }

    void OnWebMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e)
    {
        string message;
        try
        {
            message = e.TryGetWebMessageAsString();
        }
        catch (ArgumentException)
        {
            return;
        }
        if (message == "drag") BeginDrag();
        else if (message == "close") Close();
    }

    void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        if (e.IsSuccess)
        {
            pageReady = true;
            return;
        }
        Log("navigation failed: " + e.WebErrorStatus);
        MessageBox.Show(this, "The pet page did not load.\nSee " + PetLogPath(), "Grokbot-RedNote");
        Close();
    }

    void OnContextMenu(object sender, CoreWebView2ContextMenuRequestedEventArgs e)
    {
        e.Handled = true;
        menu.Show(Cursor.Position);
    }

    void BeginDrag()
    {
        if (!IsHandleCreated) return;
        ReleaseCapture();
        SendMessage(Handle, WM_NCLBUTTONDOWN, HTCAPTION, 0);
    }

    bool EnsureService()
    {
        if (HealthOk()) return true;
        if (!StartService()) return false;
        for (int i = 0; i < 40; i++)
        {
            if (HealthOk()) return true;
            Thread.Sleep(250);
        }
        return HealthOk();
    }

    bool StartService()
    {
        string script = Path.Combine(projectDir, "src", "grokbot_rednote.py");
        string pyArgs = "-3 \"" + script + "\" --service";
        string pythonArgs = "\"" + script + "\" --service";
        if (TryStartPython("py", pyArgs)) return true;
        return TryStartPython("python", pythonArgs);
    }

    bool TryStartPython(string fileName, string arguments)
    {
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = fileName;
            psi.Arguments = arguments;
            psi.WorkingDirectory = projectDir;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true;
            psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8;
            psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            Process process = new Process();
            process.StartInfo = psi;
            process.EnableRaisingEvents = true;
            process.OutputDataReceived += OnServiceOutput;
            process.ErrorDataReceived += OnServiceOutput;
            if (!process.Start()) return false;
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            serviceProcess = process;
            startedService = true;
            return true;
        }
        catch (Exception ex)
        {
            Log("start " + fileName + " failed: " + ex.Message);
            return false;
        }
    }

    void OnServiceOutput(object sender, DataReceivedEventArgs e)
    {
        if (e.Data == null) return;
        AppendLog(ServiceLogPath(), e.Data);
    }

    static bool HealthOk()
    {
        try
        {
            HttpWebRequest request = (HttpWebRequest)WebRequest.Create(ServiceOrigin + "health");
            request.Method = "GET";
            request.Timeout = 800;
            request.ReadWriteTimeout = 800;
            using (HttpWebResponse response = (HttpWebResponse)request.GetResponse())
            {
                return response.StatusCode == HttpStatusCode.OK;
            }
        }
        catch (Exception)
        {
            return false;
        }
    }

    void StopService()
    {
        try
        {
            HttpWebRequest request = (HttpWebRequest)WebRequest.Create(ServiceOrigin + "shutdown");
            request.Method = "POST";
            request.ContentLength = 0;
            request.Timeout = 1500;
            request.ReadWriteTimeout = 1500;
            using (request.GetResponse())
            {
            }
        }
        catch (Exception ex)
        {
            Log("shutdown: " + ex.Message);
        }
        if (!startedService || serviceProcess == null) return;
        try
        {
            if (!serviceProcess.WaitForExit(2000)) serviceProcess.Kill();
        }
        catch (Exception)
        {
        }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        closing = true;
        SavePosition();
        base.OnFormClosing(e);
    }

    bool OwnsLiveProcess()
    {
        try
        {
            return startedService && serviceProcess != null && !serviceProcess.HasExited;
        }
        catch (Exception)
        {
            return false;
        }
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        // A visible pet keeps the service up by polling. A failed launch must
        // not shut down a search that this process did not start.
        if (pageReady || OwnsLiveProcess()) StopService();
        base.OnFormClosed(e);
    }

    void PlaceWindow()
    {
        int x;
        int y;
        if (TryReadPosition(out x, out y) && OnSomeScreen(x, y))
        {
            Location = new Point(x, y);
            return;
        }
        Screen screen = Screen.PrimaryScreen;
        Rectangle area = screen != null ? screen.WorkingArea : new Rectangle(0, 0, 1280, 800);
        Location = new Point(area.Right - Width - 28, area.Bottom - Height - 28);
    }

    bool OnSomeScreen(int x, int y)
    {
        Rectangle box = new Rectangle(x, y, Math.Max(Width, 40), Math.Max(Height, 40));
        foreach (Screen screen in Screen.AllScreens)
        {
            if (screen.WorkingArea.IntersectsWith(box)) return true;
        }
        return false;
    }

    bool TryReadPosition(out int x, out int y)
    {
        x = 0;
        y = 0;
        try
        {
            string path = Path.Combine(StateDir(), "pet-window.txt");
            if (!File.Exists(path)) return false;
            string[] parts = File.ReadAllText(path).Split(',');
            if (parts.Length != 2) return false;
            return int.TryParse(parts[0].Trim(), out x) && int.TryParse(parts[1].Trim(), out y);
        }
        catch (Exception)
        {
            return false;
        }
    }

    void SavePosition()
    {
        if (!IsHandleCreated || WindowState != FormWindowState.Normal) return;
        if (Location.X < -10000 || Location.Y < -10000) return;
        try
        {
            Directory.CreateDirectory(StateDir());
            File.WriteAllText(
                Path.Combine(StateDir(), "pet-window.txt"),
                Location.X.ToString() + "," + Location.Y.ToString());
        }
        catch (Exception)
        {
        }
    }

    static string StateDir()
    {
        return Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "Grokbot-RedNote");
    }

    void Log(string line)
    {
        AppendLog(PetLogPath(), line);
    }

    static string PetLogPath()
    {
        return Path.Combine(Path.GetTempPath(), "grokbot-rednote-pet.log");
    }

    static string ServiceLogPath()
    {
        return Path.Combine(Path.GetTempPath(), "grokbot-rednote-service.log");
    }

    static void AppendLog(string path, string line)
    {
        try
        {
            File.AppendAllText(path, DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + line + "\r\n");
        }
        catch (Exception)
        {
        }
    }
}
