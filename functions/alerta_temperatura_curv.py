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
        Inicializa la clase seleccionando el horno (H1 o H2), define las consultas SQL de ventana de tiempo.
        """
        ventana_min = 20 #para traer esa cantidad de datos (minutos desde la bd)

        if horno == "H1":
            tabla_setpoint = "H1_Temp_setpoint_Curvado"
            tabla_control = "H1_Temp_control_Curvado"
            divisor = 10
            self.horno = "H1"

        elif horno == "H2":
            tabla_setpoint = "Hornos_2_Curvado_TemperaturaSetpoint"
            tabla_control = "Hornos_2_Curvado_TemperaturaControl"
            divisor = 1
            self.horno = "H2"

        # Consulta SQL para obtener los últimos datos del setpoint
        self.query_set = f"""
            SELECT 
                TIEMPO,
                CAST(DATO/{divisor} AS float) AS DATO
            FROM {tabla_setpoint}
            WHERE TIEMPO >= DATEADD(minute, -{ventana_min}, GETDATE())
            ORDER BY TIEMPO DESC
        """

        # Consulta SQL para obtener los últimos datos del valor real
        self.query_control = f"""
            SELECT 
                TIEMPO,
                CAST(DATO/{divisor} AS float) AS DATO
            FROM {tabla_control}
            WHERE TIEMPO >= DATEADD(minute, -{ventana_min}, GETDATE())
            ORDER BY TIEMPO DESC
        """


    @log_manager.log_errors(sector='Auditor Temperaturas Curvado')
    def comparar_temperaturas(self):
        """
        Detecta tramos donde el valor REAL supera al SETPOINT en al menos 10 grados
        durante 15 datos consecutivos. Devuelve un DataFrame con los tiempos de inicio y fin
        de esas secuencias.
        """
        datos_minimos_alerta = 15

        df_setpoint = SqlUtilities.get_database_mtto(self.query_set)
        df_control = SqlUtilities.get_database_mtto(self.query_control)

        if df_setpoint.empty or df_control.empty:
            print("No hay suficientes datos para evaluar.")
            self.alerta = False
            return pd.DataFrame()

        # Asegurarse de que las columnas numéricas sean numéricas
        df_setpoint["DATO"] = pd.to_numeric(df_setpoint["DATO"], errors="coerce")
        df_control["DATO"] = pd.to_numeric(df_control["DATO"], errors="coerce")

        df_setpoint = df_setpoint.rename(columns={"DATO": "SETPOINT"})
        df_control = df_control.rename(columns={"DATO": "REAL"})

        # Unir setpoint y control
        df_comb = pd.merge_asof(
            df_control.sort_values("TIEMPO"),
            df_setpoint.sort_values("TIEMPO"),
            on="TIEMPO",
            direction="nearest",
            tolerance=pd.Timedelta("1min")
        )

        # Comparar si REAL supera al SETPOINT en 10 o más grados
        df_comb["EXCESO"] = df_comb["REAL"] > (df_comb["SETPOINT"] + 10)

        # Identificar secuencias consecutivas de EXCESO = True
        df_comb = df_comb.sort_values("TIEMPO").reset_index(drop=True)
        df_comb["grupo"] = (df_comb["EXCESO"] != df_comb["EXCESO"].shift()).cumsum()

        grupos_exceso = df_comb[df_comb["EXCESO"]].groupby("grupo")

        intervalos = []
        for _, grupo in grupos_exceso:
            if len(grupo) >= datos_minimos_alerta:
                inicio = grupo["TIEMPO"].iloc[0]
                fin = grupo["TIEMPO"].iloc[-1]
                intervalos.append({"Inicio": inicio, "Fin": fin})

        df_intervalos = pd.DataFrame(intervalos)

        # Guardar para posibles usos adicionales
        self.df_email = df_intervalos
        self.alerta = not df_intervalos.empty

        if self.alerta:
            self.temp_control = df_comb["REAL"].mean()
            self.temp_setpoint = df_comb["SETPOINT"].mean()
            self.anomalia = "Exceso de temperatura persistente (≥15 lecturas consecutivas con +10°C)"

        print(f"Intervalos detectados:\n{df_intervalos}")
        return df_intervalos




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
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com",
                    "cmartinezg@agpglass.com"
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
            "La diferencia excede en 15°C de temperatura."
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
        #self.cargar_bd()
        self.enviar_email()
        #self.enviar_whatsapp()
