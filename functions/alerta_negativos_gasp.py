from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import pandas as pd
import warnings

"""
AuditorValoresEsfuerzos

Audita registros de esfuerzos superficiales (GASP) que contienen valores negativos o cero.
Genera alerta si alguna pieza muestra tensiones fuera de rango.

Incluye funciones para análisis, notificación por WhatsApp, y registro en MongoDB y SQL.
"""

warnings.filterwarnings("ignore")
log_manager = LogManager()


class AuditorValoresEsfuerzos:

    @log_manager.log_errors(sector='Auditor Tensiones Negativas')
    def __init__(self, modo_test=False):
        """
        Inicializador del auditor de tensiones fuera de rango.
        - modo_test: Si está activo, no se enviarán alertas ni se cargarán datos.
        """
        self.modo_test = modo_test
        self.query_tensiones = """
            SELECT TOP 10 
                Date, 
                Orden, 
                Zona_A, Zona_B, Zona_C, Zona_D,
                Zona_E, Zona_F, Zona_G, Zona_H,
                Zona_Extra
            FROM SF_Esfuerzos_GASP
            ORDER BY Date DESC
        """
        self.zonas = ['Zona_A', 'Zona_B', 'Zona_C', 'Zona_D',
                      'Zona_E', 'Zona_F', 'Zona_G', 'Zona_H', 'Zona_Extra']
        self.df_alertas = pd.DataFrame()

    @log_manager.log_errors(sector='Auditor Tensiones Negativas')
    def detectar_tensiones_fuera_rango(self):
        """
        Consulta los últimos registros y detecta si hay tensiones ≤ 0.
        Guarda el resultado en self.df_alertas.
        """
        df = SqlUtilities.get_database_sf(self.query_tensiones)
        if df is None or df.empty:
            print("No se encontraron datos recientes de esfuerzos GASP.")
            return

        self.df_alertas = df[df[self.zonas].le(0).any(axis=1)]
        if self.df_alertas.empty:
            print("No se detectaron tensiones fuera de rango.")
        else:
            print("Tensiones fuera de rango encontradas:")
            print(self.df_alertas.to_string(index=False))

    @log_manager.log_errors(sector='Auditor Tensiones Negativas')
    def enviar_whatsapp_alerta(self):
        """
        Envía alerta por WhatsApp si se detectan tensiones fuera de rango.
        """
        if self.modo_test or self.df_alertas.empty:
            return

        mensaje = "⚠️ *ALERTA: Tensiones fuera de rango detectadas*\n\n"
        for _, row in self.df_alertas.iterrows():
            mensaje += f"Orden: {row['Orden']} | Fecha: {row['Date']}\n"

        bot = BotWhatsapp(grupo="Alertas Hornos")
        bot.enviar_mensaje(mensaje)

    @log_manager.log_errors(sector='Auditor Tensiones Negativas')
    def registrar_alerta_bd(self):
        """
        Inserta en MongoDB y SQL una alerta por tensiones fuera de rango.
        """
        if self.modo_test or self.df_alertas.empty:
            return

        mongo = MongoConnector()
        coleccion = mongo.db["AlertasSalidaHornos"]
        fecha_actual = datetime.now()

        for _, row in self.df_alertas.iterrows():
            orden = row['Orden']
            dict_alerta = {
                "Sector": "Salida Hornos",
                "Variable": "Tensión Superficial",
                "Anomalia": "Tensión ≤ 0",
                "Descripcion": f"Orden {orden} con tensiones ≤ 0 en alguna zona",
                "Estado": "Activa",
                "Atendida": False,
                "FechaCreacion": fecha_actual,
                "FechaCierre": None,
            }
            mongo.insert_single_document(dict_alerta, coleccion)

            last_id = mongo.get_last_document(
                {"Sector": "Salida Hornos"}, coleccion)["_id"]

            insert_sql = f"""
                INSERT INTO SF_AlertasProceso_Activas
                (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                VALUES
                ('Salida Hornos', 'Tensión Superficial', 'Tensión ≤ 0',
                'Orden {orden} con tensiones ≤ 0 en alguna zona', 
                'Activa', 0, '{fecha_actual.strftime("%Y-%m-%d %H:%M:%S")}', NULL, '{last_id}')
            """
            SqlUtilities.insert_database_sf(insert_sql)

    def ejecutar(self):
        """
        Ejecuta todo el flujo:
        - Detecta tensiones fuera de rango.
        - Envía alerta por WhatsApp.
        - Registra en MongoDB y SQL.
        """
        self.detectar_tensiones_fuera_rango()
        if not self.df_alertas.empty:
            self.enviar_whatsapp_alerta()
            self.registrar_alerta_bd()
