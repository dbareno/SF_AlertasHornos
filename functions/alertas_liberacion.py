from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from datetime import datetime
import pandas as pd
import warnings

# Se suprimen las advertencias para evitar mensajes innecesarios en la consola
warnings.filterwarnings("ignore")

# Instancia del gestor de logs para registrar errores u eventos relevantes
log_manager = LogManager()


"""
Esta clase encargada de auditar la temperatura en la cabina de curvado de un horno (H1 o H2).
Compara el valor de setpoint vs el valor real (controlado) y emite una alerta si hay una desviación significativa.
"""


class AuditorCurvatura:

    def __init__():
        print("a")

    




"""
Esta clase encargada de auditar la temperatura en la cabina de curvado de un horno (H1 o H2).
Compara el valor de setpoint vs el valor real (controlado) y emite una alerta si hay una desviación significativa.
"""


class AuditorBombas:

    def __init__():
        print("a")