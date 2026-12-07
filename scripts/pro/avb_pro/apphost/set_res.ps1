# set_res.ps1 [W] [H] -- set the desktop to W x H (default 1920x1200) in the CALLING session (run it in the desktop session).
# The agent's screenshots are scaled from this; 1920x1200 is the mode the calibration runs used.
param([int]$W = 1920, [int]$H = 1200)
$ErrorActionPreference = 'Stop'

$code = @'
using System;
using System.Runtime.InteropServices;

public class Display {
    [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Ansi)]
    public struct DEVMODE {
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string dmDeviceName;
        public short dmSpecVersion, dmDriverVersion, dmSize, dmDriverExtra;
        public int dmFields;
        public int dmPositionX, dmPositionY;
        public int dmDisplayOrientation, dmDisplayFixedOutput;
        public short dmColor, dmDuplex, dmYResolution, dmTTOption, dmCollate;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string dmFormName;
        public short dmLogPixels;
        public int dmBitsPerPel, dmPelsWidth, dmPelsHeight, dmDisplayFlags, dmDisplayFrequency;
        public int dmICMMethod, dmICMIntent, dmMediaType, dmDitherType, dmReserved1, dmReserved2, dmPanningWidth, dmPanningHeight;
    }

    [DllImport("user32.dll")]
    public static extern int EnumDisplaySettings(string devName, int modeNum, ref DEVMODE devMode);
    [DllImport("user32.dll")]
    public static extern int ChangeDisplaySettings(ref DEVMODE devMode, int flags);

    public static string Modes() {
        DEVMODE d = new DEVMODE(); d.dmSize = (short)Marshal.SizeOf(typeof(DEVMODE));
        string s = ""; int i = 0;
        while (EnumDisplaySettings(null, i, ref d) != 0) { s += d.dmPelsWidth + "x" + d.dmPelsHeight + " "; i++; }
        return s;
    }

    public static int Set(int w, int h) {
        DEVMODE d = new DEVMODE(); d.dmSize = (short)Marshal.SizeOf(typeof(DEVMODE));
        if (EnumDisplaySettings(null, -1, ref d) == 0) return -99;
        d.dmPelsWidth = w; d.dmPelsHeight = h;
        d.dmFields = 0x80000 | 0x100000;   // DM_PELSWIDTH | DM_PELSHEIGHT
        return ChangeDisplaySettings(ref d, 0);
    }
}
'@

Add-Type -TypeDefinition $code -ErrorAction SilentlyContinue

$want = @($W, $H)
$modes = [Display]::Modes()
Write-Output "supported modes: $modes"

if ($modes -notmatch "$($want[0])x$($want[1])") {
    Write-Output "WARNING: $($want[0])x$($want[1]) not in the supported list - attempting anyway"
}

# ChangeDisplaySettings returns 0 (DISP_CHANGE_SUCCESSFUL) on success.
$rc = [Display]::Set($want[0], $want[1])
Write-Output "ChangeDisplaySettings rc=$rc  (0 = success)"

Add-Type -AssemblyName System.Windows.Forms
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
Write-Output "now: $($b.Width)x$($b.Height)"
