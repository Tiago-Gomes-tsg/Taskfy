"""The text in a photo or print, read by the recognizer that comes with Windows. Nothing leaves the computer."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError

EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff"}
SECONDS = 60
# The path comes by the input, so nothing in a file name is taken as a command.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$path = [Console]::In.ReadLine()
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait($operation, $type) { $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation)); $task.Wait(); $task.Result }
$file = Wait ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
$stream = Wait ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Wait ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$most = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$scale = [Math]::Min(1, $most / [Math]::Max($decoder.PixelWidth, $decoder.PixelHeight))
$size = New-Object Windows.Graphics.Imaging.BitmapTransform
$size.ScaledWidth = [uint32]($decoder.PixelWidth * $scale); $size.ScaledHeight = [uint32]($decoder.PixelHeight * $scale)
$bitmap = Wait ($decoder.GetSoftwareBitmapAsync('Bgra8', 'Premultiplied', $size, 'RespectExifOrientation', 'DoNotColorManage')) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) { exit 3 }
$result = Wait ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$result.Lines | ForEach-Object { $_.Text }
"""


def read(path: Path) -> str:
    if sys.platform != "win32":
        raise IntegrationUnavailableError("O texto de imagens só é lido no Windows.")
    command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT]
    try:
        result = subprocess.run(
            command, input=f"{path}\n".encode(), capture_output=True, timeout=SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValidationError(f"Não foi possível ler a imagem {path.name}.") from exc
    if result.returncode:
        raise ValidationError(f"Não foi possível ler a imagem {path.name}.")
    return result.stdout.decode("utf-8", errors="replace").strip()
