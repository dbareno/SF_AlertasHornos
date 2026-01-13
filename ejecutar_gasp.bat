@echo off
CALL C:\Users\smartapps\AppData\Local\anaconda3\Scripts\activate.bat SF_AlertasHornos
python main.py GASP --tipo=medicion_insuficiente
python main.py NEGATIVOS
