@echo off
title BOSS YUMEX
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% yumex_mirror.py
pause
