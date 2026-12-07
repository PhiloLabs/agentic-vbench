# 60_firstrun.ps1 -- first start of DaVinci Resolve in the desktop session, so the image never shows its first-start screens
# to an agent. Screenshots in C:\avbp\runs\verify\firstrun\.
. "$PSScriptRoot\lib.ps1"
Native "$AV\venv\Scripts\python.exe" -W ignore "$AV\runtime\apphost\verify.py" "$AV\runs\verify\firstrun" --firstrun
"FIRSTRUN-DONE"
