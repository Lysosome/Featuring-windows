// Featuring.exe. Starts the bundled Python host without a console window.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("Featuring")]
[assembly: AssemblyProduct("Featuring")]
[assembly: AssemblyVersion("1.2.0.0")]

static class Launcher {
    [STAThread]
    static void Main(string[] args) {
        string resources = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "resources");
        // Windows file names cannot contain quotes, so quoting each path is enough.
        string files = string.Concat(args.Select(a => " \"" + a + "\""));
        try {
            Process.Start(new ProcessStartInfo {
                FileName = Path.Combine(resources, "runtime", "pythonw.exe"),
                Arguments = "-I \"" + Path.Combine(resources, "app.py") + "\"" + files,
                UseShellExecute = false
            });
        } catch (Exception error) {
            MessageBox.Show("Featuring could not start. Keep Featuring.exe beside its resources folder.\n\n"
                            + error.Message, "Featuring");
        }
    }
}
