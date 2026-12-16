@echo off
setlocal
set "app=%~dp0dist\SmartManager-1.0.0-beta.1-Portable.exe"
if not exist "%app%" set "app=%~dp0SmartManager-1.0.0-beta.1-Portable.exe"
if not exist "%app%" set "app=%~dp0SmartManager-Portable.exe"
if not exist "%app%" (
    echo Smart Manager could not be found. Keep this launcher in the project
    echo folder or beside SmartManager-Portable.exe.
    pause
    exit /b 1
)
if /i "%~1"=="--self-check" goto check
start "" "%app%"
exit /b %errorlevel%

:check
if "%~2"=="" exit /b 2
"%app%" --self-check --sandbox "%~f2"
exit /b %errorlevel%
