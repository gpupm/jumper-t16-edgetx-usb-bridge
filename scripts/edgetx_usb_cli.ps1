param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]] $Command
)

$ErrorActionPreference = 'Stop'

$repoRoot = Split-Path -Parent $PSScriptRoot
$python = 'C:\msys64\ucrt64\bin\python.exe'
$pyusbSitePackages = 'C:\msys64\ucrt64\lib\python3.14\site-packages'
$ucrtBin = 'C:\msys64\ucrt64\bin'

if (-not (Test-Path -LiteralPath $python)) {
  throw "MSYS UCRT Python was not found at $python"
}

if (-not (Test-Path -LiteralPath $pyusbSitePackages)) {
  throw "PyUSB site-packages path was not found at $pyusbSitePackages. Install: C:\msys64\usr\bin\pacman.exe -Sy --noconfirm mingw-w64-ucrt-x86_64-python-pyusb mingw-w64-ucrt-x86_64-libusb"
}

$env:PYTHONPATH = $pyusbSitePackages
$env:PATH = "$ucrtBin;$env:PATH"

$script = Join-Path $repoRoot 'scripts\edgetx_usb_cli.py'
if (-not (Test-Path -LiteralPath $script)) {
  throw "Bridge script not found: $script"
}

& $python $script @Command
exit $LASTEXITCODE
