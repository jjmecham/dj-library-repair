@echo off
pushd "%~dp0app" || exit /b 1
python -u -m shamusicclean %*
set "exit_code=%errorlevel%"
popd
if not "%exit_code%"=="0" pause
exit /b %exit_code%
