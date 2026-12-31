@echo off
cd /d "%~dp0"
if not exist "..\.venv\Scripts\pythonw.exe" goto :falta
start "" "..\.venv\Scripts\pythonw.exe" "guardiao.pyw"
exit /b 0
:falta
echo Nao achei o ambiente Python da pasta Sexta-Feira (.venv).
echo A pasta EDITH precisa ficar dentro da pasta Sexta-Feira.
pause
exit /b 1
