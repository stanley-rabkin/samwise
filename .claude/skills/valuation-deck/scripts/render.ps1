param([string]$src, [string]$outdir)
$ErrorActionPreference = 'Stop'
$was = @(Get-Process POWERPNT -ErrorAction SilentlyContinue).Count
$pp = New-Object -ComObject PowerPoint.Application
$pres = $pp.Presentations.Open($src, -1, 0, 0)
Get-ChildItem $outdir -Filter 's*.png' | Remove-Item -Force
$i = 0
foreach ($sl in $pres.Slides) { $i++; $sl.Export((Join-Path $outdir ("s{0:D2}.png" -f $i)), 'PNG', 1600, 900) }
$pres.SaveAs((Join-Path $outdir 'render.pdf'), 32)
$pres.Close()
if ($was -eq 0) { $pp.Quit() }
"exported $i"
