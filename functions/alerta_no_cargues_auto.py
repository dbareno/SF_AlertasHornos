from functions.sql_utilities import SqlUtilities
from functions.alerta_whatsapp import BotWhatsapp
from functions.log_manager import LogManager
from datetime import datetime, timedelta
import pandas as pd
import warnings

# Se suprimen las advertencias para evitar mensajes innecesarios en la consola
warnings.filterwarnings("ignore")

# Instancia del gestor de logs para registrar errores u eventos relevantes
log_manager = LogManager()

class AuditorCarguesSAP:
    """
    Clase para auditar que se estén realizando los cargues a SAP de manera oportuna.
    Si ha pasado más de una hora desde el último registro marcado como no cargado a SAP,
    se dispara una alerta vía WhatsApp.
    """

    def __init__(self):
        self.query_sql = """
        SELECT TOP 1 
            Orden, Fecha_cargue_PowerAPP
        FROM
            SF_Cargue_SAP_Hornos
        WHERE
            Cargado_SAP = 0
        ORDER BY Fecha_cargue_PowerAPP DESC
        """
        self.database = pd.DataFrame()
        self.debe_alertar = False

    @log_manager.log_errors(sector='Auditor Cargues SAP')
    def consultar_datos_sap(self):
        """
        Consulta el último registro en la tabla SF_Cargue_SAP_Hornos que no ha sido cargado a SAP.
        """
        try:
            self.database = SqlUtilities.get_database_sf(self.query_sql)
            if self.database.empty:
                print("No hay datos pendientes por cargar a SAP para evaluar.")
                return False
            return True
        except Exception as e:
            print(f"Error al consultar datos SAP: {e}")
            return False

    @log_manager.log_errors(sector='Auditor Cargues SAP')
    def encontrar_delta_time(self):
        """
        Calcula la diferencia de tiempo entre el momento actual y el último cargue detectado.
        Si la diferencia es mayor a 1 hora, activa la bandera de alerta.
        """
        if self.database.empty:
            self.debe_alertar = False
            return

        try:
            fecha_actual = datetime.now()
            # Asegurarse de que la columna es de tipo datetime
            fecha_cargue = pd.to_datetime(self.database["Fecha_cargue_PowerAPP"].iloc[0])
            
            delta_time = fecha_actual - fecha_cargue
            horas_transcurridas = delta_time.total_seconds() / 3600
            
            print(f"Último cargue: {fecha_cargue} | Horas transcurridas: {horas_transcurridas:.2f}")

            if horas_transcurridas > 1:
                print("Alerta: Ha pasado más de 1 hora desde el último cargue.")
                self.debe_alertar = True
            else:
                self.debe_alertar = False
        except Exception as e:
            print(f"Error al calcular delta de tiempo: {e}")
            self.debe_alertar = False

    @log_manager.log_errors(sector='Auditor Cargues SAP')
    def enviar_whatsapp(self):
        """
        Envía un mensaje de alerta a través de WhatsApp si la bandera de alerta está activa.
        """
        if self.debe_alertar:
            try:
                bot = BotWhatsapp(grupo="Alertas Hornos")
                mensaje = "*Alerta de cargue SAP*\n\nHan pasado por lo menos 1 hora desde el último registro pendiente por cargar a SAP en Hornos.\nPor favor verificar el proceso."
                bot.enviar_mensaje(mensaje)
                print("WhatsApp de alerta enviado.")
            except Exception as e:
                print(f"Error al enviar mensaje de WhatsApp: {e}")

    def ejecutar(self):
        """
        Método principal para orquestar la ejecución de la auditoría.
        """
        print("\n" + "="*50)
        print("Iniciando auditoría de cargues SAP...")
        
        if self.consultar_datos_sap():
            self.encontrar_delta_time()
            self.enviar_whatsapp()
        
        print("Auditoría de cargues SAP finalizada.")
        print("="*50 + "\n")
