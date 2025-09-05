@echo off
CALL C:\Users\dibareno\AppData\Local\anaconda3\Scripts\activate.bat Hornos
python main.py GASP --tipo=medicion_insuficiente
python main.py NEGATIVOS
