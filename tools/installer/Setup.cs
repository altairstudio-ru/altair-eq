using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Windows.Forms;

internal static class Setup
{
    private const string Bundle = "AltaiR EQ LF.vst3";
    private const string Title = "AltaiR EQ LF Setup";
    private static readonly string[] Payload = {
        "Contents/x86_64-win/" + Bundle,
        "Contents/Resources/moduleinfo.json",
        "Contents/Resources/Presets/Neutral.RfxChain",
        "Contents/Resources/Presets/Soft Bass 60 Hz.RfxChain",
        "Contents/Resources/Presets/Boost and Attenuation 60 Hz.RfxChain"
    };

    [STAThread]
    private static int Main(string[] args)
    {
        try
        {
            if (args.Length == 1 && args[0] == "--verify")
            {
                foreach (string relative in Payload)
                    using (var stream = OpenPayload(relative))
                    using (var hash = SHA256.Create())
                        Console.WriteLine(BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "") + " " + relative);
                return 0;
            }

            if (!Environment.Is64BitOperatingSystem)
                throw new InvalidOperationException("Windows x64 is required.");
            using (var identity = WindowsIdentity.GetCurrent())
                if (!new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator))
                {
                    using (var child = Process.Start(new ProcessStartInfo(
                        Assembly.GetExecutingAssembly().Location) { UseShellExecute = true, Verb = "runas" }))
                    {
                        child.WaitForExit();
                        return child.ExitCode;
                    }
                }

            string common = Environment.GetFolderPath(Environment.SpecialFolder.CommonProgramFiles);
            string target = Path.Combine(common, "VST3", Bundle);
            if (MessageBox.Show("Install " + Bundle + " to:\n" + target,
                Title, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
                return 1;

            string backup = Install(target, Path.Combine(common, "AltaiR EQ Backups"));
            MessageBox.Show("Installed successfully. Open REAPER to load the plugin."
                + (backup == null ? "" : "\nPrevious version: " + backup), Title);
            return 0;
        }
        catch (Exception error)
        {
            if (args.Length == 1 && args[0] == "--verify")
                Console.Error.WriteLine(error.Message);
            else
                MessageBox.Show(error.Message, Title, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    private static Stream OpenPayload(string relative)
    {
        var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(relative);
        if (stream == null)
            throw new InvalidOperationException("Missing installer resource: " + relative);
        return stream;
    }

    private static string Install(string target, string backupRoot)
    {
        foreach (var process in Process.GetProcessesByName("reaper"))
        {
            process.Dispose();
            throw new InvalidOperationException("Save your project, close REAPER and run Setup again.");
        }

        Directory.CreateDirectory(backupRoot);
        string transaction = Path.Combine(backupRoot, Guid.NewGuid().ToString("N"));
        string staging = Path.Combine(transaction, "new");
        string backup = Path.Combine(transaction, Bundle);
        foreach (string relative in Payload)
        {
            string path = Path.Combine(staging, relative);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            using (var input = OpenPayload(relative))
            using (var output = File.Create(path))
                input.CopyTo(output);
        }

        Directory.CreateDirectory(Path.GetDirectoryName(target));
        bool hadPrevious = Directory.Exists(target);
        if (hadPrevious)
            Directory.Move(target, backup);
        try
        {
            Directory.Move(staging, target);
        }
        catch
        {
            if (hadPrevious)
                Directory.Move(backup, target);
            throw;
        }
        if (!hadPrevious)
            Directory.Delete(transaction);
        return hadPrevious ? backup : null;
    }
}
