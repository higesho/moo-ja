@echo off
call "C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars32.bat" >nul
cd /d "%~dp0"
set O=..\build\release
set OUT=..\build\winmm.dll
set DEF=
set EXTRA=
if "%1"=="test" (
  set O=..\build\test
  set OUT=..\build\test\winmm.dll
  set DEF=/DMO_TEST
  set EXTRA=testio.c
)
rem review = F12 JP/EN switch build (make_patch.py with MO_REVIEW=1 first); review test adds the test harness
if "%1"=="review" set O=..\build\review
if "%1"=="review" set OUT=..\build\review\winmm.dll
if "%1"=="review" set DEF=/DMO_REVIEW
if "%1%2"=="reviewtest" set DEF=/DMO_REVIEW /DMO_TEST
if "%1%2"=="reviewtest" set EXTRA=testio.c
if "%1%2"=="reviewtest" set OUT=..\build\review\test\winmm.dll
if "%1%2"=="reviewtest" set O=..\build\review\test
if not exist ..\build\review mkdir ..\build\review
if not exist ..\build mkdir ..\build
if not exist %O% mkdir %O%
if not exist ..\build\patch.bin echo.>..\build\patch.bin
rc /nologo /fo %O%\moo2_jp.res moo2_jp.rc || exit /b 1
cl /nologo /O2 /MT /W3 /utf-8 /LD /D_CRT_SECURE_NO_WARNINGS %DEF% /Fo%O%\ proxy.c moo2_jp.c %EXTRA% %O%\moo2_jp.res /Fe%OUT% /link /DEF:winmm.def kernel32.lib user32.lib || exit /b 1
