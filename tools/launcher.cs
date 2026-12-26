// "Stream Dock Soundboard.exe", the file people double-click. It only starts the Python in python\ and shows what that
// has to say; the program itself is in soundboard\. tools\make_zip.py builds it with the C# compiler of Windows itself
// (C# 5, .NET Framework 4: part of every Windows 10 and 11).
//
// Without a word after it: open the editor, and start the soundboard if it isn't running. "run": only start it.
using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

static class Launcher
{
    const string Title = "Stream Dock Soundboard";
    const int Told = 2;  // the exit code of soundboard\__main__.py for a problem it has put into words

    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(folder, "python", "pythonw.exe");
        if (!File.Exists(python) || !File.Exists(Path.Combine(folder, "soundboard", "__main__.py")))
            return Say("The files that belong to this program aren't next to it.\n\nIf you opened it inside the zip: close the zip, "
                + "right-click it, choose \"Extract All\", and start the program in the folder you get.");

        bool background = args.Length == 1 && args[0] == "run";
        ProcessStartInfo info = new ProcessStartInfo(python, "-m soundboard " + (background ? "run" : "open"));
        info.WorkingDirectory = folder;
        info.UseShellExecute = false;
        if (background) return Start(info) == null ? 1 : 0;

        bool first;
        using (Mutex starting = new Mutex(true, @"Local\streamdock-soundboard-starting", out first))
        {
            if (!first) return 0;  // double-clicked again while it is starting: the first one is on its way
            StringBuilder said = new StringBuilder();
            info.RedirectStandardError = true;
            info.StandardErrorEncoding = Encoding.UTF8;
            Process process = Start(info);
            if (process == null) return 1;
            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data != null) lock (said) said.AppendLine(e.Data);
            };
            process.BeginErrorReadLine();
            if (!process.WaitForExit(700)) Application.Run(new Waiting(process));
            process.WaitForExit();
            if (process.ExitCode == 0) return 0;
            string text;
            lock (said) text = said.ToString().Trim();
            if (process.ExitCode != Told || text == "")
                text = "The soundboard didn't start.\n\n" + (text.Length > 600 ? "..." + text.Substring(text.Length - 600) : text);
            return Say(text);
        }
    }

    static Process Start(ProcessStartInfo info)
    {
        try { return Process.Start(info); }
        catch (Exception e)
        {
            Say("Windows didn't start the Python in this folder:\n\n" + e.Message
                + "\n\nA virus scanner may have taken it away. Unzip the program again, or allow it in the virus scanner.");
            return null;
        }
    }

    static int Say(string text)
    {
        MessageBox.Show(text, Title, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        return 1;
    }

    // A small window for as long as the start takes, so that nobody wonders whether the double-click worked
    class Waiting : Form
    {
        public Waiting(Process process)
        {
            Text = Title;
            try { Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location); }
            catch (Exception) { }  // not for a folder on the network, for example
            Font = SystemFonts.MessageBoxFont;
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = ControlBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(360, 84);
            Label label = new Label();
            label.Text = "Starting... The first time takes a little longer.";
            label.SetBounds(18, 16, 324, 22);
            ProgressBar bar = new ProgressBar();
            bar.Style = ProgressBarStyle.Marquee;
            bar.SetBounds(18, 46, 324, 16);
            Controls.Add(label);
            Controls.Add(bar);
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
            timer.Interval = 100;
            timer.Tick += delegate { if (process.HasExited) { timer.Stop(); Close(); } };
            timer.Start();
        }
    }
}
