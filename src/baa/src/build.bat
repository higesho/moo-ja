@echo off
rem build.bat [test]: makes build\baa\version.dll (x64). test = crash logger and feature switches (never release it)
cd /d "%~dp0"
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat" >nul 2>nul
set OUT=..\..\build\baa
if not exist %OUT% mkdir %OUT%
set DEF=
if "%1"=="test" set DEF=/DBAAJP_TEST
rem review = F12 JP/EN switch build for translation review (patch.bin from make_patch.py with MO_REVIEW=1)
if "%1"=="review" set DEF=/DBAAJP_REVIEW
if "%1%2"=="reviewtest" set DEF=/DBAAJP_REVIEW /DBAAJP_TEST
if "%1"=="review" set OUT=..\..\build\baa\review
if not exist %OUT% mkdir %OUT%
set MH=minhook\src\hook.c minhook\src\buffer.c minhook\src\trampoline.c minhook\src\hde\hde64.c
rc /nologo /fo %OUT%\baa_jp.res baa_jp.rc || exit /b 1
cl /nologo /O2 /MT /W3 /utf-8 /LD /D_CRT_SECURE_NO_WARNINGS %DEF% /Iminhook\include /Fo%OUT%\ proxy.c baa_jp.c %MH% %OUT%\baa_jp.res /Fe%OUT%\version.dll /link /DEF:version.def kernel32.lib user32.lib || exit /b 1
