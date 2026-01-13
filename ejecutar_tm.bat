@echo off
CALL C:\Users\smartapps\AppData\Local\anaconda3\Scripts\activate.bat SF_AlertasHornos
python main.py TM_BATCH
python main.py TM_CONT
