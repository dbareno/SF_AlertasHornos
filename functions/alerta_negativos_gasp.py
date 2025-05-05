from functions.sql_utilities import SqlUtilities
import numpy as np  
import pandas as pd
import warnings
from datetime import datetime
#import pywhatkit
 
# Desactivar advertencias
warnings.filterwarnings("ignore")
 

class AuditorValoresEsfuerzos():

    def __init__(self):
        # Query para obtener los últimos 10 registros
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

        self.numeros_destino = [
            "+573138978929",  # SARA B
            "+573208374804"  # LEONEL C
        ]


        # Modifica la función de enviar mensaje para aceptar múltiples números
    def enviar_mensaje(self, numeros: list, mensaje: str):
        for numero in numeros:
            try:
                print(f"Enviando mensaje a {numero}...")
                ahora = datetime.now()
                pywhatkit.sendwhatmsg(
                    numero,
                    mensaje,
                    ahora.hour,
                    (ahora.minute + 1) % 60,
                    wait_time=20,
                    tab_close=True,
                )
                print(f"Mensaje enviado correctamente a {numero}.")
            except Exception as e:
                print(f"Error al enviar mensaje a {numero}: {e}")
 

    def comparar_valores(self):

        # Obtener datos de SQL
        df = SqlUtilities.get_database_sf(self.query_negativos)
        
        if df is not None:
            zonas = ['Zona_A', 'Zona_B', 'Zona_C', 'Zona_D', 'Zona_E',
                    'Zona_F', 'Zona_G', 'Zona_H', 'Zona_Extra']
        
        
            alertas = df[df[zonas].le(0).any(axis=1)]
        
            if not alertas.empty:
                print("⚠️ Se encontraron las siguientes tensiones:")
                print(alertas.to_string(index=False))
            
                # Construir mensaje de alerta
                mensaje = "⚠️ ALERTA: Tensiones fuera de rango detectadas\n"
                mensaje += "Registros afectados:\n"
                mensaje += alertas.to_string(index=False)
            
                # Enviar notificación por WhatsApp
                self.enviar_mensaje(self.numeros_destino, mensaje)  # Número corregido (sin espacio final)
            else:
                print("✅ No hay tensiones fuera de rango en las zonas monitoreadas.")
        else:
            print("❌ No se pudieron obtener datos de la base de datos.")
        
    def ejecutar(self):

        self.comparar_valores()
        self.enviar_mensaje()




