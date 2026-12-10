using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

[assembly: AssemblyTitle("L99 Studio")]
[assembly: AssemblyProduct("L99 Studio")]
[assembly: AssemblyDescription("Desktop widget editor for the AULA L99")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class StudioLauncher
{
    [STAThread]
    private static void Main()
    {
        string folder = AppDomain.CurrentDomain.BaseDirectory;
        try
        {
            string python = Path.Combine(folder, "runtime", "pythonw.exe");
            string app = Path.Combine(folder, "app", "l99_studio.py");
            if (!File.Exists(python) || !File.Exists(app))
                throw new FileNotFoundException("Extract the entire ZIP before opening L99 Studio.");

            using (Process instance = Process.Start(new ProcessStartInfo {
                FileName = python,
                Arguments = "-B \"" + app + "\"",
                WorkingDirectory = folder,
                UseShellExecute = false,
                CreateNoWindow = true
            }))
            {
                if (instance.WaitForExit(2500) && instance.ExitCode != 0)
                    throw new InvalidOperationException("The editor could not start. Extract a fresh copy of the ZIP and try again.");
            }
        }
        catch (Exception error)
        {
            MessageBox.Show(error.Message, "L99 Studio", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
