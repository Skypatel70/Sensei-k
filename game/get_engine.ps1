# Downloads Godot from its official GitHub releases and checks it is the right file.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$name = "Godot_v4.7.2-stable_win64.exe"
$sha = "83decd58fdf67b9d657958a1ae6bf1929c20785315a81effe245874cdc57acb709bf868e00778a96984338c1b29dafdb453c6847747694621c6ecf5da2259993"
$dir = Join-Path $PSScriptRoot "engine"
New-Item -ItemType Directory -Force $dir | Out-Null
$zip = Join-Path $dir "godot.zip"
Invoke-WebRequest -UseBasicParsing "https://github.com/godotengine/godot/releases/download/4.7.2-stable/$name.zip" -OutFile $zip
if ((Get-FileHash $zip -Algorithm SHA512).Hash.ToLower() -ne $sha) { Remove-Item $zip; throw "The download is damaged. Try again." }
Expand-Archive -Force $zip $dir
Move-Item -Force (Join-Path $dir $name) (Join-Path $dir "godot.exe")
Remove-Item $zip
