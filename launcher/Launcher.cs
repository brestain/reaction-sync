using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

// Keep the executable next to desktop.pyw so the GUI and batch scripts always
// use the same installed Python, FFmpeg and synchronization engine.
internal static class Launcher
{
    [STAThread]
    private static int Main()
    {
        var root = AppDomain.CurrentDomain.BaseDirectory;
        var python = Path.Combine(root, @".venv\Scripts\pythonw.exe");
        try
        {
            if (!File.Exists(Path.Combine(root, "desktop.pyw")))
                throw new FileNotFoundException("请将启动程序放在包含 desktop.pyw 的项目目录中。");
            var info = new ProcessStartInfo
            {
                FileName = File.Exists(python) ? python : "pythonw.exe",
                Arguments = "-X utf8 desktop.pyw",
                WorkingDirectory = root,
                UseShellExecute = false,
                CreateNoWindow = true
            };
            using (var child = Process.Start(info))
            {
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message + "\n请参考 README.md 检查运行环境。", "Reaction 合成",
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
