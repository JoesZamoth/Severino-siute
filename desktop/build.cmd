@echo off
setlocal
set "ROOT=%~dp0"
set "CSC=C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\Roslyn\csc.exe"
set "REF=C:\Program Files (x86)\Reference Assemblies\Microsoft\Framework\.NETFramework\v4.7.1"

if not exist "%CSC%" (
  echo ERRO: compilador C# nao encontrado: %CSC%
  exit /b 1
)
if not exist "%REF%\mscorlib.dll" (
  echo ERRO: reference assemblies do .NET Framework 4.7.1 nao encontradas.
  exit /b 1
)

"%CSC%" /nologo /target:winexe /platform:anycpu /optimize+ /nostdlib+ ^
  /win32icon:"%ROOT%severino.ico" /out:"%ROOT%SeverinoTray.exe" ^
  /r:"%REF%\mscorlib.dll" ^
  /r:"%REF%\System.dll" ^
  /r:"%REF%\System.Core.dll" ^
  /r:"%REF%\System.Drawing.dll" ^
  /r:"%REF%\System.Windows.Forms.dll" ^
  /r:"%REF%\System.Net.Http.dll" ^
  /r:"%REF%\System.Web.Extensions.dll" ^
  /r:"%REF%\System.Runtime.Serialization.dll" ^
  /main:SeverinoDesktop.HudProgram ^
  "%ROOT%SeverinoTray.cs" ^
  "%ROOT%SeverinoHud.cs" ^
  "%ROOT%SeverinoCommand.cs"

if errorlevel 1 (
  echo FALHA NA COMPILACAO.
  exit /b 1
)

echo OK: %ROOT%SeverinoTray.exe
