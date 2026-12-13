@echo off
rem Started by Windows Task Scheduler every morning.
rem Goes to this folder, then runs the pipeline with the project's virtual environment.
cd /d "%~dp0"
".venv\Scripts\python.exe" run_daily.py
