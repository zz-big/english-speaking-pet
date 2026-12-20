@echo off
rem UTF-8 mode: Windows would otherwise read and write text in the system code page.
"%~dp0.venv\Scripts\python.exe" -X utf8 -m pet %*
