# Ejecutar desde la cuenta de Windows que mantiene encendido el servidor.
$ErrorActionPreference = 'Stop'
$taskName = 'ParqueVehicular-Notificaciones'
$pythonPath = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
$managePath = Join-Path $PSScriptRoot 'manage.py'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'No se encontró el entorno Python del proyecto.' }
$action = New-ScheduledTaskAction -Execute $pythonPath -Argument ('"{0}" enviar_notificaciones' -f $managePath) -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Settings $settings -Description 'Envía advertencias del sistema vehicular cada minuto.' -Force | Out-Null
Start-ScheduledTask -TaskName $taskName
Write-Output 'Tarea de notificaciones instalada: revisión cada minuto mientras la cuenta del servidor esté activa.'
