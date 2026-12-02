using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// Borderless WebView2 pet. C# 5, so the .NET Framework csc.exe can build it.
// Transparent pixels use the form color key. That color key makes the whole
// layered window miss hit testing, so clicks land on the window behind the
// pet. A low-level mouse hook catches clicks on the character instead.
sealed class PetForm : Form
{
    const int WH_MOUSE_LL = 14;
    const int WM_MOUSEMOVE = 0x0200;
    const int WM_LBUTTONDOWN = 0x0201;
    const int WM_LBUTTONUP = 0x0202;
    const int WM_RBUTTONDOWN = 0x0204;
    const int WM_RBUTTONUP = 0x0205;
    const int WS_EX_TOOLWINDOW = 0x80;
    const string ServiceOrigin = "http://127.0.0.1:18765/";

    readonly string projectDir;
    WebView2 webView;
    CoreWebView2Controller webController;
    CoreWebView2Environment browserEnvironment;
    ResultsPanel resultsPanel;
    float dpiScale = 1f;
    ContextMenuStrip menu;
    Process serviceProcess;
    bool startedService;
    bool pageReady;
    volatile bool closing;
    readonly object stateGate = new object();
    bool captureGesture;
    bool dragMoved;
    bool movePending;
    bool wantHop;
    bool wantMenu;
    bool wantCloseMenu;
    bool wantResults;
    bool wantHideResults;
    bool menuOpen;
    int cursorX;
    int cursorY;
    int originX;
    int originY;
    int formX;
    int formY;
    int pendingX;
    int pendingY;
    int menuLeft;
    int menuTop;
    int menuRight;
    int menuBottom;
    System.Windows.Forms.Timer dragTimer;
    int hitLeft;
    int hitTop;
    int hitRight;
    int hitBottom;
    int menuStamp;
    int escapeStamp;
    LowLevelMouseProc mouseProc;
    IntPtr mouseHook;
    Thread hookThread;
    uint hookThreadId;
    bool resultsShown;
    int resultsLeft;
    int resultsTop;
    int resultsRight;
    int resultsBottom;

    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindow(string className, string windowName);

    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hWnd, int command);

    delegate IntPtr LowLevelMouseProc(int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll", SetLastError = true)]
    static extern IntPtr SetWindowsHookEx(int idHook, LowLevelMouseProc lpfn, IntPtr hMod, uint dwThreadId);

    [DllImport("user32.dll")]
    static extern bool UnhookWindowsHookEx(IntPtr hhk);

    [DllImport("user32.dll")]
    static extern IntPtr CallNextHookEx(IntPtr hhk, int nCode, IntPtr wParam, IntPtr lParam);

    [DllImport("kernel32.dll")]
    static extern uint GetCurrentThreadId();

    [DllImport("user32.dll")]
    static extern bool PostThreadMessage(uint idThread, uint msg, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")]
    static extern bool PeekMessage(out NativeMessage msg, IntPtr hwnd, uint min, uint max, uint remove);

    [DllImport("user32.dll")]
    static extern int GetMessage(out NativeMessage msg, IntPtr hwnd, uint min, uint max);

    [DllImport("user32.dll")]
    static extern bool TranslateMessage(ref NativeMessage msg);

    [DllImport("user32.dll")]
    static extern IntPtr DispatchMessage(ref NativeMessage msg);

    [StructLayout(LayoutKind.Sequential)]
    struct NativeMessage
    {
        public IntPtr Hwnd;
        public uint Message;
        public IntPtr WParam;
        public IntPtr LParam;
        public uint Time;
        public int X;
        public int Y;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct MouseHookInfo
    {
        public int X;
        public int Y;
        public uint MouseData;
        public uint Flags;
        public uint Time;
        public IntPtr Extra;
    }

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
        using (Graphics graphics = Graphics.FromHwnd(IntPtr.Zero))
        {
            if (graphics.DpiX > 96f) dpiScale = graphics.DpiX / 96f;
        }
        ClientSize = new Size((int)(220 * dpiScale), (int)(280 * dpiScale));
        KeyPreview = true;
        webView = new WebView2();
        webView.Dock = DockStyle.Fill;
        webView.DefaultBackgroundColor = Color.Transparent;
        Controls.Add(webView);
        menu = new ContextMenuStrip();
        ToolStripMenuItem closeItem = new ToolStripMenuItem("\u5173\u95ed");
        closeItem.Click += delegate { Close(); };
        menu.Items.Add(closeItem);
        menu.Closed += delegate
        {
            lock (stateGate) { menuOpen = false; }
        };
        PlaceWindow();
        KeyDown += OnKeyDown;
        LocationChanged += delegate
        {
            UpdateHitRect();
            SavePosition();
            StickResults();
        };
        SizeChanged += delegate { UpdateHitRect(); };
        Load += delegate
        {
            UpdateHitRect();
            InstallMouseHook();
            InitBrowser();
        };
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
        if (e.KeyCode != Keys.Escape) return;
        e.Handled = true;
        e.SuppressKeyPress = true;
        HandleEscape();
    }

    // The form and the page can both see one Escape. Closing the results
    // panel must not then take the duplicate and close the pet.
    void HandleEscape()
    {
        int now = Environment.TickCount;
        if (HideResults())
        {
            escapeStamp = now;
            return;
        }
        int elapsed = unchecked(now - escapeStamp);
        if (elapsed >= 0 && elapsed < 200) return;
        Close();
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
            browserEnvironment = await CoreWebView2Environment.CreateAsync(null, userData);
            await webView.EnsureCoreWebView2Async(browserEnvironment);
            if (IsDisposed || closing) return;
            AttachController();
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
        if (message == "drag") ArmDrag();
        else if (message == "menu") ShowMenu();
        else if (message == "close") HandleEscape();
    }

    void InstallMouseHook()
    {
        // The hook must not live on the UI thread. WebView2 stalls that thread,
        // and Windows then removes a low-level mouse hook permanently.
        mouseProc = OnMouseHook;
        hookThread = new Thread(HookLoop);
        hookThread.IsBackground = true;
        hookThread.Name = "GrokbotRedNotePetHook";
        hookThread.Start();
        dragTimer = new System.Windows.Forms.Timer();
        dragTimer.Interval = 16;
        dragTimer.Tick += OnDragTick;
        dragTimer.Start();
    }

    void HookLoop()
    {
        NativeMessage primed;
        PeekMessage(out primed, IntPtr.Zero, 0, 0, 0);
        hookThreadId = GetCurrentThreadId();
        mouseHook = SetWindowsHookEx(WH_MOUSE_LL, mouseProc, IntPtr.Zero, 0);
        if (mouseHook == IntPtr.Zero)
        {
            Log("mouse hook failed: " + Marshal.GetLastWin32Error());
            return;
        }
        Log("mouse hook ready");
        NativeMessage msg;
        while (GetMessage(out msg, IntPtr.Zero, 0, 0) > 0)
        {
            TranslateMessage(ref msg);
            DispatchMessage(ref msg);
        }
        if (mouseHook != IntPtr.Zero)
        {
            UnhookWindowsHookEx(mouseHook);
            mouseHook = IntPtr.Zero;
        }
    }

    void RemoveMouseHook()
    {
        uint threadId = hookThreadId;
        if (threadId == 0) return;
        PostThreadMessage(threadId, 0x0012, IntPtr.Zero, IntPtr.Zero);
    }

    IntPtr OnMouseHook(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode < 0 || closing) return CallNextHookEx(mouseHook, nCode, wParam, lParam);
        int msg = wParam.ToInt32();
        MouseHookInfo info = (MouseHookInfo)Marshal.PtrToStructure(lParam, typeof(MouseHookInfo));
        bool open;
        bool gesture;
        int left;
        int top;
        int right;
        int bottom;
        int ml;
        int mt;
        int mr;
        int mb;
        bool shown;
        int rl;
        int rt;
        int rr;
        int rb;
        lock (stateGate)
        {
            open = menuOpen;
            gesture = captureGesture;
            left = hitLeft;
            top = hitTop;
            right = hitRight;
            bottom = hitBottom;
            ml = menuLeft;
            mt = menuTop;
            mr = menuRight;
            mb = menuBottom;
            shown = resultsShown;
            rl = resultsLeft;
            rt = resultsTop;
            rr = resultsRight;
            rb = resultsBottom;
        }
        if (open)
        {
            bool insideMenu = info.X >= ml && info.X < mr && info.Y >= mt && info.Y < mb;
            if (!insideMenu && (msg == WM_LBUTTONDOWN || msg == WM_RBUTTONDOWN))
            {
                lock (stateGate) { wantCloseMenu = true; }
            }
            return CallNextHookEx(mouseHook, nCode, wParam, lParam);
        }
        bool inside = info.X >= left && info.X < right && info.Y >= top && info.Y < bottom;
        bool insideResults = shown && info.X >= rl && info.X < rr && info.Y >= rt && info.Y < rb;
        if (shown && msg == WM_LBUTTONDOWN && !inside && !insideResults)
        {
            lock (stateGate) { wantHideResults = true; }
        }
        if (msg == WM_LBUTTONDOWN && inside)
        {
            lock (stateGate)
            {
                captureGesture = true;
                dragMoved = false;
                movePending = false;
                cursorX = info.X;
                cursorY = info.Y;
                originX = formX;
                originY = formY;
                wantHop = true;
            }
            return (IntPtr)1;
        }
        if (gesture && (msg == WM_MOUSEMOVE || msg == WM_LBUTTONUP))
        {
            lock (stateGate)
            {
                if (captureGesture)
                {
                    if (msg == WM_LBUTTONUP)
                    {
                        if (!dragMoved) wantResults = true;
                        captureGesture = false;
                    }
                    else
                    {
                        int dx = info.X - cursorX;
                        int dy = info.Y - cursorY;
                        int adx = dx < 0 ? -dx : dx;
                        int ady = dy < 0 ? -dy : dy;
                        if (dragMoved || movePending || adx >= 4 || ady >= 4)
                        {
                            dragMoved = true;
                            pendingX = originX + dx;
                            pendingY = originY + dy;
                            movePending = true;
                        }
                    }
                }
            }
            return (IntPtr)1;
        }
        if (msg == WM_RBUTTONDOWN && inside)
        {
            lock (stateGate) { wantMenu = true; }
            return (IntPtr)1;
        }
        if (msg == WM_RBUTTONUP && inside) return (IntPtr)1;
        return CallNextHookEx(mouseHook, nCode, wParam, lParam);
    }

    void UpdateHitRect()
    {
        if (!IsHandleCreated) return;
        Rectangle bounds = Bounds;
        lock (stateGate)
        {
            formX = bounds.Left;
            formY = bounds.Top;
            hitLeft = bounds.Left;
            hitTop = bounds.Top;
            hitRight = bounds.Right;
            hitBottom = bounds.Bottom;
        }
    }

    void OnDragTick(object sender, EventArgs e)
    {
        bool hop;
        bool show;
        bool close;
        bool moved;
        bool toggle;
        bool hideResults;
        bool stillDown;
        int x;
        int y;
        lock (stateGate)
        {
            hop = wantHop;
            wantHop = false;
            show = wantMenu;
            wantMenu = false;
            close = wantCloseMenu;
            wantCloseMenu = false;
            toggle = wantResults;
            wantResults = false;
            hideResults = wantHideResults;
            wantHideResults = false;
            moved = movePending;
            movePending = false;
            x = pendingX;
            y = pendingY;
            stillDown = captureGesture;
        }
        if (close) CloseMenu();
        if (hop) PlayHop();
        if (show) ShowMenu();
        if (toggle) ToggleResults();
        else if (hideResults) HideResults();
        if (!moved) return;
        MoveTo(x, y);
        if (!stillDown) SavePosition();
    }

    // WinForms raises LocationChanged before SetWindowPos. WebView2's own
    // handler therefore tells the browser the old position, and a color-key
    // window never gets a second notice, so the red character stays put.
    void MoveTo(int x, int y)
    {
        Location = new Point(x, y);
        if (webController != null) webController.NotifyParentWindowPositionChanged();
    }

    void AttachController()
    {
        FieldInfo field = typeof(WebView2).GetField(
            "_coreWebView2Controller",
            BindingFlags.Instance | BindingFlags.NonPublic);
        if (field == null)
        {
            Log("WebView2 controller field is missing; drags may not follow the cursor.");
            return;
        }
        webController = field.GetValue(webView) as CoreWebView2Controller;
        if (webController == null)
            Log("WebView2 controller was not created; drags may not follow the cursor.");
    }

    // A click that does not drag opens the results list. The pet window is
    // color-keyed, so that list is a separate window that can take clicks.
    void ToggleResults()
    {
        if (closing || browserEnvironment == null) return;
        if (resultsPanel != null && !resultsPanel.IsDisposed && resultsPanel.Visible)
        {
            HideResults();
            return;
        }
        if (resultsPanel == null || resultsPanel.IsDisposed)
            resultsPanel = new ResultsPanel(browserEnvironment, dpiScale, SyncResultsRect);
        if (!resultsPanel.IsHandleCreated)
        {
            IntPtr handle = resultsPanel.Handle;
            if (handle == IntPtr.Zero) return;
        }
        resultsPanel.StickTo(this);
        if (!resultsPanel.Visible) resultsPanel.Show();
        SyncResultsRect();
    }

    bool HideResults()
    {
        if (resultsPanel == null || resultsPanel.IsDisposed || !resultsPanel.Visible) return false;
        resultsPanel.Hide();
        SyncResultsRect();
        return true;
    }

    void StickResults()
    {
        if (resultsPanel == null || resultsPanel.IsDisposed || !resultsPanel.Visible) return;
        resultsPanel.StickTo(this);
        SyncResultsRect();
    }

    void SyncResultsRect()
    {
        lock (stateGate)
        {
            if (resultsPanel == null || resultsPanel.IsDisposed || !resultsPanel.Visible)
            {
                resultsShown = false;
                return;
            }
            Rectangle bounds = resultsPanel.Bounds;
            resultsShown = true;
            resultsLeft = bounds.Left;
            resultsTop = bounds.Top;
            resultsRight = bounds.Right;
            resultsBottom = bounds.Bottom;
        }
    }

    sealed class ResultsPanel : Form
    {
        const int PanelWidth = 300;
        const int PanelHeight = 420;
        const int WS_EX_NOACTIVATE = 0x08000000;
        const int CS_DROPSHADOW = 0x00020000;

        readonly CoreWebView2Environment environment;
        readonly float scale;
        readonly Action visibilityChanged;
        WebView2 view;

        public ResultsPanel(CoreWebView2Environment environment, float scale, Action visibilityChanged)
        {
            this.environment = environment;
            this.scale = scale < 1f ? 1f : scale;
            this.visibilityChanged = visibilityChanged;
            Text = "Grokbot-RedNote";
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            StartPosition = FormStartPosition.Manual;
            BackColor = Color.FromArgb(48, 49, 51);
            AutoScaleMode = AutoScaleMode.None;
            ClientSize = new Size((int)(PanelWidth * this.scale), (int)(PanelHeight * this.scale));
            KeyPreview = true;
            KeyDown += OnPanelKeyDown;
            view = new WebView2();
            view.Dock = DockStyle.Fill;
            view.DefaultBackgroundColor = Color.FromArgb(48, 49, 51);
            Controls.Add(view);
            Load += delegate { InitBrowser(); };
        }

        protected override bool ShowWithoutActivation
        {
            get { return true; }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ExStyle |= WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
                cp.ClassStyle |= CS_DROPSHADOW;
                return cp;
            }
        }

        public void StickTo(Form pet)
        {
            int gap = Math.Max(8, (int)(10 * scale));
            int x = pet.Left - Width - gap;
            int y = pet.Bottom - Height;
            Screen screen = Screen.FromRectangle(pet.Bounds);
            Rectangle area = screen != null ? screen.WorkingArea : new Rectangle(0, 0, 1280, 800);
            if (x < area.Left) x = pet.Right + gap;
            if (x + Width > area.Right) x = Math.Max(area.Left, area.Right - Width);
            if (y < area.Top) y = area.Top;
            if (y + Height > area.Bottom) y = Math.Max(area.Top, area.Bottom - Height);
            Location = new Point(x, y);
        }

        void OnPanelKeyDown(object sender, KeyEventArgs e)
        {
            if (e.KeyCode != Keys.Escape) return;
            Hide();
            e.Handled = true;
        }

        protected override void OnVisibleChanged(EventArgs e)
        {
            base.OnVisibleChanged(e);
            if (visibilityChanged != null) visibilityChanged();
        }

        async void InitBrowser()
        {
            try
            {
                await view.EnsureCoreWebView2Async(environment);
                if (IsDisposed || view.CoreWebView2 == null) return;
                CoreWebView2Settings settings = view.CoreWebView2.Settings;
                settings.AreDefaultContextMenusEnabled = false;
                settings.AreDevToolsEnabled = false;
                settings.IsStatusBarEnabled = false;
                settings.IsZoomControlEnabled = false;
                settings.AreBrowserAcceleratorKeysEnabled = false;
                view.CoreWebView2.NavigationStarting += OnNavigationStarting;
                view.CoreWebView2.NewWindowRequested += OnNewWindow;
                view.CoreWebView2.Navigate(ServiceOrigin + "avatar/results.html");
            }
            catch (Exception ex)
            {
                AppendLog(PetLogPath(), "results: " + ex.Message);
                Hide();
            }
        }

        void OnNavigationStarting(object sender, CoreWebView2NavigationStartingEventArgs e)
        {
            if (e.Uri != null && e.Uri.StartsWith(ServiceOrigin, StringComparison.Ordinal)) return;
            e.Cancel = true;
            OpenExternal(e.Uri);
        }

        void OnNewWindow(object sender, CoreWebView2NewWindowRequestedEventArgs e)
        {
            e.Handled = true;
            OpenExternal(e.Uri);
        }

        static void OpenExternal(string url)
        {
            if (string.IsNullOrEmpty(url)) return;
            if (!url.StartsWith("https://", StringComparison.OrdinalIgnoreCase)
                && !url.StartsWith("http://", StringComparison.OrdinalIgnoreCase)) return;
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo();
                psi.FileName = url;
                psi.UseShellExecute = true;
                Process.Start(psi);
            }
            catch (Exception)
            {
            }
        }
    }

    void PlayHop()
    {
        try
        {
            if (pageReady && webView != null && webView.CoreWebView2 != null)
                webView.CoreWebView2.ExecuteScriptAsync("window.petHop&&window.petHop()");
        }
        catch (Exception)
        {
        }
    }

    void ArmDrag()
    {
        PlayHop();
    }

    void CloseMenu()
    {
        if (menu != null && menu.Visible) menu.Close();
    }

    void ShowMenu()
    {
        if (closing || IsDisposed) return;
        int now = Environment.TickCount;
        int elapsed = unchecked(now - menuStamp);
        if (elapsed >= 0 && elapsed < 400) return;
        menuStamp = now;
        menu.Show(this, PointToClient(Cursor.Position));
        Rectangle bounds = menu.Bounds;
        lock (stateGate)
        {
            menuOpen = menu.Visible;
            menuLeft = bounds.Left;
            menuTop = bounds.Top;
            menuRight = bounds.Right;
            menuBottom = bounds.Bottom;
        }
    }

    void OnNavigationCompleted(object sender, CoreWebView2NavigationCompletedEventArgs e)
    {
        if (e.IsSuccess)
        {
            pageReady = true;
            UpdateHitRect();
            return;
        }
        Log("navigation failed: " + e.WebErrorStatus);
        MessageBox.Show(this, "The pet page did not load.\nSee " + PetLogPath(), "Grokbot-RedNote");
        Close();
    }

    void OnContextMenu(object sender, CoreWebView2ContextMenuRequestedEventArgs e)
    {
        e.Handled = true;
        ShowMenu();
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
        captureGesture = false;
        if (resultsPanel != null) resultsPanel.Close();
        if (dragTimer != null) dragTimer.Stop();
        RemoveMouseHook();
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
