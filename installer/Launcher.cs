using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

static class Launcher
{
    [STAThread]
    static void Main()
    {
        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string target = Path.Combine(baseDir, "dist", "MultiSyncAudio", "MultiSyncAudio.exe");
        if (!File.Exists(target))
        {
            string localProg = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Programs", "MultiSyncAudio", "MultiSyncAudio.exe");
            if (File.Exists(localProg))
                target = localProg;
        }
        if (!File.Exists(target))
        {
            MessageBox.Show("MultiSyncAudio.exe was not found.", "MultiSync Audio", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        ProcessStartInfo psi = new ProcessStartInfo(target);
        psi.WorkingDirectory = Path.GetDirectoryName(target);
        psi.UseShellExecute = true;
        Process.Start(psi);
    }
}
