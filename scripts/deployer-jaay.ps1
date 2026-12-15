# Prepare le User Data P2 de Jaay. Ce script ne lance aucune instance EC2.
# Compatible Windows PowerShell 5.1. Fichier volontairement en ASCII seul :
# PowerShell 5.1 lit les fichiers sans BOM avec l'encodage ANSI par defaut.

param(
    [string]$RepoRoot = '',
    [string]$OutputPath = ''
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
    $RepoRoot = Split-Path -Parent $PSScriptRoot
}
if ([string]::IsNullOrWhiteSpace($OutputPath)) {
    $OutputPath = Join-Path $RepoRoot 'build\jaay-user-data.sh'
}

$templatePath = Join-Path $PSScriptRoot 'jaay-user-data.sh'
$webDirectory = Join-Path $RepoRoot 'web'
$placeholder = '__JAAY_WEB_TAR_GZ_BASE64__'
$maxUserDataBytes = 16384

$fileNames = @('index.html', 'style.css', 'app.js', 'catalogue.json')
$expectedHashes = @{
    'index.html' = 'd27ac82f1b1849b8688e2c00e7e10a22ba8ac6bc0007ef23d454978111e47e14'
    'style.css' = '18362af519e1e81ecece955fe24de59820a0c0d759f8571eb76e389a73b5a099'
    'app.js' = '269fd10602a15b3c038c8e1212c9d80abce41f129786c25c09bd620cb5ec0c29'
    'catalogue.json' = '35613d8c77a18065ded3850a8ac20b98d0a60e0d14d530f44ab9796bdb3aad83'
}

function Write-AsciiField {
    param(
        [byte[]]$Buffer,
        [int]$Offset,
        [string]$Value
    )
    $bytes = [System.Text.Encoding]::ASCII.GetBytes($Value)
    [System.Array]::Copy($bytes, 0, $Buffer, $Offset, $bytes.Length)
}

function New-TarBytes {
    param(
        [string]$Directory,
        [string[]]$Names
    )

    $stream = New-Object System.IO.MemoryStream
    try {
        foreach ($name in $Names) {
            $data = [System.IO.File]::ReadAllBytes((Join-Path $Directory $name))
            if ($data.Length -ge 8589934592) {
                throw "Fichier trop volumineux pour le format tar ustar: $name"
            }

            $header = [byte[]]::new(512)
            Write-AsciiField -Buffer $header -Offset 0 -Value $name
            Write-AsciiField -Buffer $header -Offset 100 -Value ('0000644' + [char]0)
            Write-AsciiField -Buffer $header -Offset 108 -Value ('0000000' + [char]0)
            Write-AsciiField -Buffer $header -Offset 116 -Value ('0000000' + [char]0)
            $sizeOctal = [System.Convert]::ToString($data.Length, 8).PadLeft(11, '0') + [char]0
            Write-AsciiField -Buffer $header -Offset 124 -Value $sizeOctal
            Write-AsciiField -Buffer $header -Offset 136 -Value ('00000000000' + [char]0)
            for ($i = 148; $i -le 155; $i++) {
                $header[$i] = 32
            }
            $header[156] = 48
            Write-AsciiField -Buffer $header -Offset 257 -Value ('ustar' + [char]0)
            Write-AsciiField -Buffer $header -Offset 263 -Value '00'
            Write-AsciiField -Buffer $header -Offset 265 -Value 'root'
            Write-AsciiField -Buffer $header -Offset 297 -Value 'root'
            Write-AsciiField -Buffer $header -Offset 329 -Value ('0000000' + [char]0)
            Write-AsciiField -Buffer $header -Offset 337 -Value ('0000000' + [char]0)

            $checksum = 0
            foreach ($headerByte in $header) {
                $checksum += [int]$headerByte
            }
            $checksumText = [System.Convert]::ToString($checksum, 8).PadLeft(6, '0') + [char]0 + ' '
            Write-AsciiField -Buffer $header -Offset 148 -Value $checksumText

            $stream.Write($header, 0, 512)
            if ($data.Length -gt 0) {
                $stream.Write($data, 0, $data.Length)
            }
            $padding = (512 - ($data.Length % 512)) % 512
            if ($padding -gt 0) {
                $zeros = [byte[]]::new($padding)
                $stream.Write($zeros, 0, $padding)
            }
        }

        $endZeros = [byte[]]::new(1024)
        $stream.Write($endZeros, 0, 1024)
        return ,$stream.ToArray()
    }
    finally {
        $stream.Dispose()
    }
}

if (!(Test-Path -LiteralPath $templatePath -PathType Leaf)) {
    throw "Modele User Data introuvable: $templatePath"
}
if (!(Test-Path -LiteralPath $webDirectory -PathType Container)) {
    throw "Dossier web introuvable: $webDirectory"
}

foreach ($name in $fileNames) {
    $path = Join-Path $webDirectory $name
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Fichier requis absent: $path"
    }
    $actualHash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $expectedHashes[$name]) {
        throw "Empreinte SHA-256 non conforme pour $name : $actualHash"
    }
    Write-Output ("VERIFIED {0} sha256={1}" -f $name, $actualHash)
}

$tarBytes = New-TarBytes -Directory $webDirectory -Names $fileNames

$compressedStream = New-Object System.IO.MemoryStream
$gzipStream = New-Object System.IO.Compression.GZipStream(
    $compressedStream,
    [System.IO.Compression.CompressionLevel]::Optimal,
    $true
)
try {
    $gzipStream.Write($tarBytes, 0, $tarBytes.Length)
}
finally {
    $gzipStream.Dispose()
}
$compressedBytes = $compressedStream.ToArray()
$compressedStream.Dispose()

$base64Text = [System.Convert]::ToBase64String($compressedBytes)
Write-Output ("ARCHIVE files={0} tarBytes={1} gzipBytes={2} base64Bytes={3}" -f $fileNames.Count, $tarBytes.Length, $compressedBytes.Length, $base64Text.Length)

$templateText = [System.IO.File]::ReadAllText($templatePath, [System.Text.Encoding]::ASCII)
$templateText = $templateText.Replace("`r`n", "`n").Replace("`r", "`n")

$firstIndex = $templateText.IndexOf($placeholder)
$lastIndex = $templateText.LastIndexOf($placeholder)
if ($firstIndex -lt 0 -or $firstIndex -ne $lastIndex) {
    throw "Le modele User Data doit contenir exactement une fois le placeholder $placeholder"
}

$generatedText = $templateText.Replace($placeholder, $base64Text)
$generatedBytes = [System.Text.Encoding]::ASCII.GetBytes($generatedText)
if ($generatedBytes.Length -gt $maxUserDataBytes) {
    throw "User Data trop volumineux: $($generatedBytes.Length) octets (maximum $maxUserDataBytes)"
}

$outputFullPath = [System.IO.Path]::GetFullPath($OutputPath)
$templateFullPath = [System.IO.Path]::GetFullPath($templatePath)
if ([string]::Equals($outputFullPath, $templateFullPath, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Le fichier genere ne doit pas ecraser le modele User Data"
}

$outputDirectory = Split-Path -Parent $outputFullPath
if (!(Test-Path -LiteralPath $outputDirectory -PathType Container)) {
    New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
}
[System.IO.File]::WriteAllBytes($outputFullPath, $generatedBytes)

$sha256 = [System.Security.Cryptography.SHA256]::Create()
try {
    $generatedHashBytes = $sha256.ComputeHash($generatedBytes)
}
finally {
    $sha256.Dispose()
}
$generatedHash = ([System.BitConverter]::ToString($generatedHashBytes)).Replace('-', '').ToLowerInvariant()

Write-Output ("GENERATED_USERDATA path={0}" -f $outputFullPath)
Write-Output ("GENERATED_USERDATA_BYTES={0}" -f $generatedBytes.Length)
Write-Output ("GENERATED_USERDATA_SHA256={0}" -f $generatedHash)
Write-Output 'Aucune instance EC2 n a ete lancee. Seul le User Data a ete prepare.'
