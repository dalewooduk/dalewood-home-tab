@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Install Dalewood Farm Cameras on the Fire TV

set "ADB=%~dp0android-tv\tools\platform-tools\adb.exe"
set "APK=%~dp0dist\Dalewood-Farm-Cameras.apk"
if not exist "%ADB%" set "ADB=%~dp0platform-tools\adb.exe"
if not exist "%APK%" set "APK=%~dp0Dalewood-Farm-Cameras.apk"

if not exist "%ADB%" (
  echo The adb program was not found next to this script.
  echo Unzip the Fire TV package so install-to-firestick.bat, platform-tools and the apk are together.
  pause
  exit /b 1
)
if not exist "%APK%" (
  echo Dalewood-Farm-Cameras.apk was not found.
  pause
  exit /b 1
)

echo.
echo On the Firestick: Settings, My Fire TV, About.
echo Click the stick's name 7 times, then turn on ADB debugging.
echo.
set /p IP=Type the Fire TV IP address and press Enter: 
if "%IP%"=="" (
  echo No address was typed.
  pause
  exit /b 1
)

echo Connecting to %IP% ...
"%ADB%" connect %IP%:5555
echo.
echo If the TV asks, choose Always allow, then Allow.
echo.
"%ADB%" -s %IP%:5555 install -r "%APK%"
if errorlevel 1 (
  echo.
  echo Install did not finish. Check the IP address, that ADB debugging is on,
  echo and that the laptop and the Firestick are on the same Wi-Fi.
  echo If Windows calls the network Public, set it to Private or allow adb through the firewall.
  pause
  exit /b 1
)
echo.
echo Installed. On the Fire TV home screen, open Dalewood Farm Cameras.
pause
exit /b 0
