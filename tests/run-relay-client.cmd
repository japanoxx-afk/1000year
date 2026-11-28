@echo off
setlocal
call "%~dp0..\native\vcvars.cmd"
if errorlevel 1 exit /b 1
cd /d "%~dp0.."
cl /nologo /utf-8 /std:c++17 /EHsc /W4 /O2 /MT tests\relay_client_test.cpp /Fo:.tools\relay_client_test.obj /Fe:.tools\relay_client_test.exe /link ws2_32.lib iphlpapi.lib
if errorlevel 1 exit /b 1
python tests\test_relay.py
if errorlevel 1 exit /b 1
python tests\test_relay_client.py .tools\relay_client_test.exe
exit /b %errorlevel%
