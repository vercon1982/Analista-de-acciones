# Crea las tres tareas de Windows de la búsqueda diaria del Radar de Acciones.
# Se ejecutan con tu usuario, sin permisos de administrador y solo con la sesión iniciada.
# Para quitarlas:
#   'Espana','EEUU','Chicharros' | ForEach-Object { Unregister-ScheduledTask -TaskName "RadarDeAcciones-$_" -Confirm:$false }

$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $raiz '.venv\Scripts\pythonw.exe'
$backend = Join-Path $raiz 'backend'
if (-not (Test-Path $python)) { throw "No encuentro $python. Abre la app una vez con Iniciar.bat." }

# nombre, argumento, hora (la del reloj de este PC, que debe estar en hora de Madrid)
$tareas = @(
  @('Espana', 'es', '18:30'),
  @('EEUU', 'us', '22:30'),
  @('Chicharros', 'chicharros', '22:45')
)
$dias = 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'

foreach ($t in $tareas) {
  $nombre = "RadarDeAcciones-$($t[0])"
  if (Get-ScheduledTask -TaskName $nombre -ErrorAction SilentlyContinue) {
    Write-Host "Ya existe ${nombre}, no la toco."
    continue
  }
  $accion = New-ScheduledTaskAction -Execute $python -Argument "-m app.diario $($t[1])" -WorkingDirectory $backend
  $cuando = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $dias -At $t[2]
  $ajustes = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  $quien = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
  Register-ScheduledTask -TaskName $nombre -Action $accion -Trigger $cuando -Settings $ajustes -Principal $quien `
    -Description "Radar de Acciones: búsqueda diaria ($($t[1])). Para quitarla: Unregister-ScheduledTask -TaskName $nombre" | Out-Null
  Write-Host "Creada $nombre a las $($t[2]), de lunes a viernes."
}

Get-ScheduledTask -TaskName 'RadarDeAcciones-*' | ForEach-Object {
  $info = $_ | Get-ScheduledTaskInfo
  '{0}: estado {1}, próxima ejecución {2}' -f $_.TaskName, $_.State, $info.NextRunTime
}
