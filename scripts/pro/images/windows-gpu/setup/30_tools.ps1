# 30_tools.ps1 -- Python 3.12 (C:\avbp\py312, self-contained) + runtime venv, Node.js + Claude Code CLI (pinned), Git for Windows
# (Claude Code's shell on Windows), ffmpeg/ffprobe (inspection only; never used to make deliverables).
. "$PSScriptRoot\lib.ps1"
$T = "$AV\tools"
New-Item -ItemType Directory -Force $T | Out-Null
# python
if (-not (Test-Path "$AV\py312\python.exe")) {
  $z = Get-Pinned $PINS.python.url $PINS.python.sha 'python-3.12.10.nupkg.zip'
  Expand-Archive $z "$DL\pyx" -Force
  Move-Item "$DL\pyx\tools" "$AV\py312"
  Remove-Item "$DL\pyx" -Recurse -Force
}
if (-not (Test-Path "$AV\venv\Scripts\python.exe")) { Native "$AV\py312\python.exe" -m venv "$AV\venv" }
Native "$AV\venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r "$PSScriptRoot\requirements-win.txt" | Select-Object -Last 3
Native "$AV\venv\Scripts\python.exe" -m pip freeze | Set-Content "$AV\venv\freeze.txt" -Encoding ascii
Native "$AV\venv\Scripts\python.exe" -W ignore -c "import computer_server, mcp, PIL, zstandard, sys; print('venv', sys.version.split()[0], 'ok')"
# node + claude code
if (-not (Test-Path "$T\node\node.exe")) {
  $z = Get-Pinned $PINS.node.url $PINS.node.sha
  Expand-Archive $z $DL -Force
  Move-Item "$DL\$([IO.Path]::GetFileNameWithoutExtension($z))" "$T\node"
}
$env:PATH = "$T\node;$T\npm;$env:PATH"
$pj = "$T\npm\node_modules\@anthropic-ai\claude-code\package.json"
$have = if (Test-Path $pj) { (Get-Content $pj -Raw | ConvertFrom-Json).version } else { '' }
if ($have -ne $PINS.claude) {
  Native "$T\node\npm.cmd" install -g --prefix "$T\npm" "@anthropic-ai/claude-code@$($PINS.claude)" --no-fund --no-audit | Select-Object -Last 2
}
"claude " + (Native "$T\npm\node_modules\@anthropic-ai\claude-code\bin\claude.exe" --version)
# git for windows
if (-not (Test-Path 'C:\Program Files\Git\bin\bash.exe')) {
  $g = Get-Pinned $PINS.git.url $PINS.git.sha
  $p = Start-Process $g -ArgumentList '/VERYSILENT', '/NORESTART', '/NOCANCEL', '/SP-', '/SUPPRESSMSGBOXES', '/COMPONENTS=gitlfs' -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "git installer rc=$($p.ExitCode)" }
}
# ffmpeg
if (-not (Test-Path "$T\ffmpeg\bin\ffprobe.exe")) {
  $z = Get-Pinned $PINS.ffmpeg.url $PINS.ffmpeg.sha
  Expand-Archive $z "$DL\ffx" -Force
  $d = Get-ChildItem "$DL\ffx" -Directory | Select-Object -First 1
  Move-Item $d.FullName "$T\ffmpeg"
  Remove-Item "$DL\ffx" -Recurse -Force
}
"ffprobe " + (((Native "$T\ffmpeg\bin\ffprobe.exe" -version) | Select-Object -First 1) -split ' ')[2]
"TOOLS-OK"
