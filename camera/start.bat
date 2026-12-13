@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Dalewood Farm Cameras

if not exist "dist" mkdir "dist"
set "EXE=dist\dalewood-cameras.exe"

if exist "%EXE%" goto run

where go >nul 2>&1
if errorlevel 1 goto nogo

echo Building Dalewood Farm Cameras. The first time can take a minute.
go build -o "%EXE%" .\cmd\dalewood
if errorlevel 1 goto fail

:run
"%EXE%" %*
if errorlevel 1 goto fail
exit /b 0

:nogo
echo.
echo Dalewood Farm Cameras needs the program file dist\dalewood-cameras.exe
echo or a one-time install of Go from https://go.dev/dl/
echo Install Go, then double-click start.bat again.
echo.
pause
exit /b 1

:fail
echo.
echo Dalewood Farm Cameras stopped or could not start. Read the messages above.
pause
exit /b 1
