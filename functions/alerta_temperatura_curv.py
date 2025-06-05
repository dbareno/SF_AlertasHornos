from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import pandas as pd
import warnings

#Se suprimen las advertencias para evitar mensajes innecesarios en la consola
warnings.filterwarnings("ignore")

#Instancia del gestor de logs para registrar errores u eventos relevantes
log_manager = LogManager()


"""
Auditoría automática para controlar la temperatura en la etapa de curvado.

Esta clase compara la temperatura real (control) contra el setpoint configurado para el horno H1 o H2.
Si se detecta una diferencia superior a 15 °C por exceso (real > setpoint + 15), se dispara una alerta
que se registra en MongoDB y en SQL Server, y se notifica por correo y WhatsApp.

Métodos:
    - comparar_temperaturas(): Realiza la auditoría y define si hay alerta.
    - cargar_bd(): Registra la alerta en bases de datos.
    - enviar_email(): Envía notificación por correo.
    - enviar_whatsapp(): Envía notificación por WhatsApp.
    - ejecutar(): Método principal para correr todo el flujo.
"""


class AuditorTemperaturaCurvado:

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def __init__(self, horno):
        """
        Inicializa la clase seleccionando el horno (H1 o H2) y definiendo consultas SQL
        para obtener las últimas mediciones de temperatura.

        Args:
            horno (str): Identificador del horno. Debe ser "H1" o "H2".
        """
        if horno == "H1":
            horno_set = "H1_Temp_setpoint_Curvado"
            horno_control = "H1_Temp_control_Curvado"
            self.horno = "H1"
            divisor = 10 #Datos vienen en decenas de grados

        elif horno == "H2":
            horno_set = "Hornos_2_Curvado_TemperaturaSetpoint"
            horno_control = "Hornos_2_Curvado_TemperaturaControl"
            self.horno = "H2"
            divisor = 1 #Datos ya vienen normalizados

        #Consulta SQL para obtener el último setpoint
        self.query_set = f"""
            SELECT TOP (1)
                TIEMPO,
                CAST(DATO/{divisor} AS float) AS DATO
            FROM 
                {horno_set}
            ORDER BY 
                TIEMPO DESC
        """

        #Consulta SQL para obtener el último valor real (control)
        self.query_control = f"""
            SELECT TOP (1)
                TIEMPO,
                CAST(DATO/{divisor} AS float) AS DATO
            FROM 
                {horno_control}
            ORDER BY 
                TIEMPO DESC
        """

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def comparar_temperaturas(self):
        """
        Compara el último valor de setpoint con el valor real.
        Si la diferencia es menor que -15°C (real > setpoint + 15), se genera una alerta de exceso de temperatura.
        En ningún otro caso se genera alerta.
        También construye un DataFrame con los datos para uso en email.
        """

        #Obtener datos desde la base de datos
        df_setpoint = SqlUtilities.get_database_mtto(self.query_set)
        df_control = SqlUtilities.get_database_mtto(self.query_control)

        #Extraer valores escalares de temperatura
        self.temp_setpoint = df_setpoint["DATO"].iloc[0]
        self.temp_control = df_control["DATO"].iloc[0]

        #Calcular diferencia: setpoint - real
        diferencia = self.temp_setpoint - self.temp_control

        #Determinar si hay alerta de exceso de temperatura
        if diferencia < -15:
            self.alerta = True
            self.anomalia = "Exceso de temperatura"
        else:
            self.alerta = False
            print(f"Sin alertas en {self.horno}")

        #Preparar el DataFrame para enviar por correo
        df_setpoint_renamed = df_setpoint[["TIEMPO", "DATO"]].rename(
            columns={"DATO": "SETPOINT"}
        )
        df_control_renamed = df_control[["DATO"]].rename(columns={"DATO": "REAL"})

        #Concatena ambos valores en un solo DataFrame
        self.df_email = pd.concat([df_setpoint_renamed, df_control_renamed], axis=1)

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def cargar_bd(self):
        """
        Si hay una alerta, se registra en MongoDB y se prepara una inserción para la base de datos SQL.
        """
        if not getattr(self, "alerta", False):
            return

        #Conecta a MongoDB y selecciona colección
        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

        #Construye documento de alerta
        dict_alerta = {
            "Sector": "Salida Hornos",
            "Variable": "Temperatura",
            "Anomalia": f"{self.anomalia}",
            "Descripcion": (
                f"La temperatura real ({self.temp_control}°C) excedió el setpoint "
                f"({self.temp_setpoint}°C) en más de 15°C."
            ),
            "Estado": "Activa",
            "Atendida": False,
            "FechaCreacion": datetime.now(),
            "FechaCierre": None,
        }

        #Inserta en MongoDB
        self_mongo.insert_single_document(dict_alerta, coleccion_alerta)

        #Obtiene el ID del documento recién insertado
        last_mongo_id = self.obtener_id_mongo_alerta()

        #Query para insertar en base de datos SQL
        fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        query_insert_alerta = f"""
            INSERT INTO SF_AlertasProceso_Activas
                (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
            VALUES
                (
                    '{self.horno}',
                    'Temperatura',
                    '{self.anomalia}',
                    'La temperatura real ({self.temp_control}°C) excedió el setpoint ({self.temp_setpoint}°C) en más de 15°C.',
                    'Activa',
                    0,
                    '{fecha_str}',
                    NULL,
                    '{last_mongo_id}'
                )
        """

        SqlUtilities.insert_database_sf(query_insert_alerta)

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def obtener_id_mongo_alerta(self):
        """
        Recupera el ID del último documento insertado en la colección Mongo.
        Elaza la alerta de mongo con sql
        """
        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
        ultimo_doc = self_mongo.get_last_document(
            {"Sector": "Salida Hornos"}, coleccion_alerta
        )
        if ultimo_doc:
            return ultimo_doc["_id"]

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def enviar_email(self):
        """
        Envía un correo al supervisor si hay una alerta activa.
        """
        if not getattr(self, "alerta", False):
            return

        head = f"Alerta Temperatura Curvado {self.horno}"
        subject = f"SmartFactory Alerta Temperatura Curvado {self.horno}"
        description = f"Se detectó un exceso de temperatura en el {self.horno}:"
        emails = [
                    "dbareno@agpglass.com",
                    "jcmartinez@agpglass.com",
                    "sbarreto@agpglass.com",
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com"
                ]

        # Envía correo con tabla de datos
        SendEmail.mail_supervisor(self.df_email, head, subject, description, emails)

    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def enviar_whatsapp(self):
        """
        Envía un mensaje de WhatsApp si hay una alerta activa.
        """
        if not getattr(self, "alerta", False):
            return

        # Cabecera y detalle de la alerta
        header = (
            f"⚠️ ALERTA Temperatura Curvado {self.horno} - {self.anomalia}\n\n"
            f"Setpoint: {self.temp_setpoint}°C  Real: {self.temp_control}°C\n"
            "La diferencia excede 15°C en exceso de temperatura."
        )
        bot = BotWhatsapp(grupo="Alertas Hornos")
        bot.enviar_mensaje(header)

    def ejecutar(self):
        """
        Ejecuta el flujo completo de auditoría:
        1. Compara temperaturas.
        2. Registra la alerta (si existe).
        3. Notifica por correo y por WhatsApp.
        """
        self.comparar_temperaturas()
        self.cargar_bd()
        self.enviar_email()
        self.enviar_whatsapp()
