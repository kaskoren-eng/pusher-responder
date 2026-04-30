@echo off
timeout /t 10 /nobreak
C:\ngrok\ngrok.exe http 5000 --domain=kitty-appetite-map.ngrok-free.dev
