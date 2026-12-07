# 90_verify.ps1 -- final self-check of the image (GPU, desktop 1920x1200, guarded screen server, Resolve up non-elevated,
# sandbox prerun asserts). Fails the build on any miss.
. "$PSScriptRoot\lib.ps1"
Native "$AV\venv\Scripts\python.exe" -W ignore "$AV\runtime\apphost\verify.py" "$AV\runs\verify"
"VERIFY-DONE"
