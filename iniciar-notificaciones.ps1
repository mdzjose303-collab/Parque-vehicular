# Proceso independiente de Django y del navegador. No ejecutar varias copias.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
& (Join-Path $PSScriptRoot 'venv\Scripts\python.exe') manage.py enviar_notificaciones --watch --interval 60
