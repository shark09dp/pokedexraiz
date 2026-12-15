# Registra (ou atualiza) a tarefa que mantém o develop deste PC em dia com o GitHub.
# Remover: Unregister-ScheduledTask -TaskName 'PokedexRaiz-AutoUpdate' -Confirm:$false
$script = Join-Path $PSScriptRoot 'update-develop.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -StartWhenAvailable
Register-ScheduledTask -TaskName 'PokedexRaiz-AutoUpdate' -Action $action -Trigger $trigger -Settings $settings -Description 'Atualiza o Pokédex TCG (develop) com as imagens do GitHub' -Force | Out-Null
Write-Output 'Tarefa PokedexRaiz-AutoUpdate registrada (a cada 5 minutos).'
