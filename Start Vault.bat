@echo off
setlocal EnableExtensions
title THE VAULT
cd /d "%~dp0"

echo.
echo   THE VAULT - starting up
echo   =======================
echo.

rem --- 1. The zip must be extracted first. Windows lets you run a .bat from
rem        inside a zip, but then the rest of the project isn't there.
if not exist "%~dp0vault_server\__main__.py" goto :not_extracted

rem --- 2. Find a real Python 3.11 or newer (the Microsoft Store placeholder doesn't count)
set "PY="
call :try_python py -3
if not defined PY call :try_python python
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not defined PY call :try_python "%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
if not defined PY goto :no_python

:have_python
echo   Found Python:
%PY% --version
echo.

rem --- 3. First run only: private Python environment + 4 small packages (needs internet once)
if exist ".venv\installed.ok" goto :launch
echo   First run: installing what the Vault needs. This takes about a minute...
echo.
if exist ".venv" rmdir /s /q ".venv"
%PY% -m venv .venv
if errorlevel 1 goto :venv_fail
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :pip_fail
echo ok> ".venv\installed.ok"
echo.
echo   Setup complete.
echo.

rem --- 4. Start the backend (once) and the game (once)
:launch
if not exist "config\vault.toml" copy "config\vault.example.toml" "config\vault.toml" >nul
".venv\Scripts\python.exe" launcher.py
if errorlevel 1 goto :fail
echo.
echo   Done. The backend runs in the "THE VAULT - backend" window; the game is opening.
echo   This window closes by itself.
timeout /t 5 >nul
exit /b 0

rem ======================================================================
:try_python
%* -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 set "PY=%*"
exit /b 0

:no_python
echo   Python 3.11 or newer is not installed on this PC. The Vault needs it.
echo.
where winget >nul 2>&1
if errorlevel 1 goto :manual_python
choice /c YN /m "  Install Python 3.12 now with Windows Package Manager"
if errorlevel 2 goto :manual_python
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :try_python "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if defined PY goto :have_python
echo.
echo   Python was installed. Close this window and double-click "Start Vault.bat" again.
goto :fail

:manual_python
echo   Opening the Python download page. Install it and TICK "Add python.exe to PATH"
echo   on the first screen of the installer. Then double-click "Start Vault.bat" again.
start "" https://www.python.org/downloads/
goto :fail

:not_extracted
echo   It looks like this was opened from INSIDE the zip file.
echo   Right-click the zip, choose "Extract All...", open the extracted "vault"
echo   folder, and double-click "Start Vault.bat" there.
goto :fail

:venv_fail
echo   Could not create the Python environment (.venv). See the message above.
goto :fail

:pip_fail
echo   Could not download the Vault's packages. Check the internet connection,
echo   then run this file again (it will retry the setup).
if exist ".venv" rmdir /s /q ".venv"
goto :fail

:fail
echo.
echo   Something went wrong (see above). Copy the message and send it to Claude.
pause
exit /b 1
