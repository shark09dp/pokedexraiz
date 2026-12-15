<#
  Atualiza o ambiente develop deste PC com as imagens mais recentes publicadas pelo GitHub Actions
  (tag "develop" no GitHub Container Registry). Roda a cada 5 minutos pelo Agendador de Tarefas
  (veja scripts/register-auto-update.ps1). Só recria os containers quando há imagem nova.

  Pausar: crie o arquivo data/.no-auto-update   (útil enquanto testa uma build local)
#>
$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$logDir = Join-Path $root 'data/logs'
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir 'auto-update.log'
function Write-Log($msg) { "$(Get-Date -Format 's') $msg" | Out-File -Append -Encoding utf8 $log }

if (Test-Path (Join-Path $root 'data/.no-auto-update')) { exit 0 }
docker info *> $null
if ($LASTEXITCODE -ne 0) { Write-Log 'Docker indisponível; pulando.'; exit 0 }

$env:IMAGE_TAG = 'develop'
$before = (docker compose images -q backend frontend) -join ','
$pull = docker compose pull --quiet backend frontend 2>&1
if ($LASTEXITCODE -ne 0) { Write-Log "pull falhou: $pull"; exit 1 }
$ids = @('backend', 'frontend') | ForEach-Object { docker image inspect --format '{{.Id}}' "ghcr.io/shark09dp/pokedexraiz/${_}:develop" 2>$null }
$running = @('backend', 'frontend') | ForEach-Object { docker inspect --format '{{.Image}}' "pokedex-tcg-$_-1" 2>$null }
if (($ids -join ',') -ne ($running -join ',')) {
    $out = docker compose up -d --no-build 2>&1
    Write-Log "atualizado para develop ($($ids -join ', ')): $out"
}
