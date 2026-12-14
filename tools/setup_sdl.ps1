param([Parameter(Mandatory=$true)][string]$GameDirectory)

$ErrorActionPreference = 'Stop'
$game = (Resolve-Path -LiteralPath $GameDirectory).Path

if (!(1..3 | Where-Object {
    Test-Path -LiteralPath (Join-Path $game ("DisneyInfinity$_.exe")) -PathType Leaf
})) {
    throw 'Expected Disney Infinity 1/2/3 executable not found.'
}

$target = Join-Path $game 'SDL2.dll'

if (Test-Path -LiteralPath $target) {
    Write-Host 'SDL2.dll already present; not overwriting. Verify it is x86 SDL2 >= 2.0.18.'
    exit 0
}

$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('InfinityFix-SDL-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $tmp | Out-Null

try {
    $zip = Join-Path $tmp 'sdl.zip'
    Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/SDL2-2.32.10-win32-x86.zip' -OutFile $zip
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp
    $dll = Get-ChildItem -LiteralPath $tmp -Recurse -Filter SDL2.dll | Select-Object -First 1

    if (!$dll) {
        throw 'SDL2.dll missing in official archive'
    }

    $bytes = [IO.File]::ReadAllBytes($dll.FullName)
    $pe = [BitConverter]::ToInt32($bytes,60)

    if ([BitConverter]::ToUInt16($bytes,$pe+4) -ne 0x14c) {
        throw 'SDL DLL is not x86'
    }

    Copy-Item -LiteralPath $dll.FullName -Destination $target
    Get-ChildItem -LiteralPath $tmp -Recurse -File |
        Where-Object { $_.Name -match '^(LICENSE|COPYING)' } |
        Select-Object -First 1 |
        ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $game 'InfinityFix-SDL-LICENSE.txt')
        }
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force
}
