# Pipeline diario en local: python -m pipeline_dsia todo -> commit y push.
#
# Se ejecuta con el Programador de tareas de Windows (ver README, sección Automatización).
# Corre en local porque en GitHub Actions fallaba la descarga de los datos de mercado (Brent, EUR/USD).
#
# Prueba manual:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\pipeline_local.ps1
#
# Termina con el código del pipeline (0 = todo bien), que el Programador de tareas muestra
# en la columna "Último resultado".

$ErrorActionPreference = "Continue"
Set-Location (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force -Path logs | Out-Null
Start-Transcript -Path "logs\pipeline_local.log" -Append | Out-Null

# Git no debe abrir nunca un editor: en una tarea programada nadie lo cierra y el merge se queda a medias
$env:GIT_MERGE_AUTOEDIT = "no"

# uv: el del PATH o, si la tarea no lo encuentra, el de la instalación por defecto
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }

Write-Output "=== Pipeline local $(Get-Date -Format 'yyyy-MM-dd HH:mm') ==="

# 0. Esperar a tener red: al encender o despertar el portátil, la conexión tarda en llegar
$conectado = $false
for ($intento = 1; $intento -le 20; $intento++) {
    if (Resolve-DnsName github.com -ErrorAction SilentlyContinue) { $conectado = $true; break }
    Write-Output "Todavía sin conexión (intento $intento/20): espero 30 s"
    Start-Sleep -Seconds 30
}
if (-not $conectado) { Write-Warning "Sin conexión tras 10 minutos: se sigue con lo que hay en local" }

# 1. Traer lo último de GitHub (por si se ha subido algo desde otro sitio)
$mergeAMedias = Test-Path ".git\MERGE_HEAD"
$sincronizado = $false
if ($mergeAMedias) {
    Write-Warning "Hay un merge a medias (git status): no se toca el repositorio hasta terminarlo a mano"
} elseif ($conectado) {
    git pull --no-rebase --no-edit --autostash
    if ($LASTEXITCODE -eq 0) {
        $sincronizado = $true
    } elseif (Test-Path ".git\MERGE_HEAD") {
        git merge --abort
        Write-Warning "Conflicto al traer los cambios de GitHub: merge deshecho; hay que resolverlo a mano. Hoy no se hace push"
    } else {
        Write-Warning "git pull ha fallado (código $LASTEXITCODE): hoy no se hace push"
    }
}

# 2. Todo el flujo: ingesta (+ recuperar huecos) -> entrenar (los lunes) -> predecir -> métricas.
#    Si un paso falla, el programa sigue con el siguiente y al final muestra un resumen.
& $uv run python -m pipeline_dsia todo
$codigo = $LASTEXITCODE
if ($codigo -ne 0) { Write-Warning "Algún paso ha fallado (código $codigo): revisa el resumen" }

# 3. Guardar el histórico y el modelo en el repositorio (nunca en mitad de un merge)
if (-not $mergeAMedias) {
    git add historico/ models/
    git diff --cached --quiet
    if ($LASTEXITCODE -ne 0) {
        git commit -m "datos: pipeline diario $(Get-Date -Format 'yyyy-MM-dd')"
    } else {
        Write-Output "Sin datos nuevos que commitear"
    }
    if ($sincronizado) {
        git push
    } else {
        Write-Warning "Sin sincronizar con GitHub: lo pendiente se subirá en la próxima ejecución"
    }
}

Stop-Transcript | Out-Null
exit $codigo
