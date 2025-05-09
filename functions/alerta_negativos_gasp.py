import warnings
from datetime import datetime
from functions.sql_utilities import SqlUtilities
from functions.alerta_whatsapp import BotWhatsapp

warnings.filterwarnings("ignore")

"""
    Esta clase se encarga de auditar los valores registrados para la medición de esfuerzos superficiales:

        Se inicializa el auditor con:
        - Query para traer los datos desde sql.
        - self.numeros_destino: los numeros destinatarios para los mensajes automatizados.
"""

class AuditorValoresEsfuerzos:
    def __init__(self):
        #Query para obtener los últimos 10 registros
        self.query_negativos = """
        SELECT TOP 10 
            Date, 
            Orden, 
            Zona_A, 
            Zona_B, 
            Zona_C, 
            Zona_D, 
            Zona_E, 
            Zona_F, 
            Zona_G, 
            Zona_H, 
            Zona_Extra
        FROM 
            SF_Esfuerzos_GASP
        ORDER BY 
            Date DESC
        """
        # Lista de destinatarios
        self.numeros_destino = ["+573214471040"]

    def comparar_valores(self):
        print("Iniciando comparación de tensiones…")
        df = SqlUtilities.get_database_sf(self.query_negativos)
        if df is None:
            print("No se pudieron obtener datos de la base de datos.")
            return
        zonas = [
            'Zona_A','Zona_B','Zona_C','Zona_D',
            'Zona_E','Zona_F','Zona_G','Zona_H','Zona_Extra'
        ]

        # Filtrar filas con algún valor ≤ 0
        alertas = df[df[zonas].le(0).any(axis=1)]
        if alertas.empty:
            print("No hay tensiones fuera de rango.")
            return

        print("Se encontraron tensiones fuera de rango:")
        print(alertas.to_string(index=False))

        # Construir mensaje
        mensaje = "⚠️ ALERTA: Tensiones fuera de rango detectadas\n\n"
        mensaje += alertas.to_string(index=False)

        # Enviar por WhatsApp PASANDO la lista de números
        bot = BotWhatsapp()
        bot.enviar_mensaje(self.numeros_destino, mensaje)

    def ejecutar(self):
        self.comparar_valores()
