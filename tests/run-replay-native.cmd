@echo off
setlocal
call "%~dp0..\native\vcvars.cmd"
if errorlevel 1 exit /b 1
cd /d "%~dp0.."
cl /nologo /utf-8 /std:c++17 /EHsc /W4 /O2 /MT /DMMP2P_EMBEDDED tests\replay_native_tests.cpp native\mmp2p.c /Fo:.tools\ /Fe:.tools\replay_native_tests.exe /link user32.lib gdi32.lib ole32.lib strmiids.lib ws2_32.lib /DYNAMICBASE:NO /FIXED
if errorlevel 1 exit /b 1
.tools\replay_native_tests.exe
exit /b %errorlevel%
