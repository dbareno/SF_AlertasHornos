from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import pandas as pd
import warnings

# Se suprimen las advertencias para evitar mensajes innecesarios en la consola
warnings.filterwarnings("ignore")

# Instancia del gestor de logs para registrar errores u eventos relevantes
log_manager = LogManager()


"""
Clase encargada de auditar la temperatura en la cabina de curvado de un horno (H1 o H2).
Compara el valor de setpoint vs el valor real (controlado) y emite una alerta si hay una desviación significativa.
"""


class AuditorTemperaturaCurvado:

    def __init__(self, horno):
        """
        Inicializa las consultas según el horno seleccionado.
        """
        if horno == "H1":
            horno_set = "H1_Temp_setpoint_Curvado"
            horno_control = "H1_Temp_control_Curvado"
            self.horno = "H1"
            divisor = 10

        elif horno == "H2":
            horno_set = "Hornos_2_Curvado_TemperaturaSetpoint"
            horno_control = "Hornos_2_Curvado_TemperaturaControl"
            self.horno = "H2"
            divisor = 1

        # Consulta SQL para obtener el último setpoint
        self.query_set = f"""
                                SELECT TOP (1) 
                                    TIEMPO,
                                    CAST (DATO/{divisor} AS float) AS DATO
                                FROM 
                                    {horno_set}
                                ORDER BY 
                                    TIEMPO DESC
                            """

        # Consulta SQL para obtener el último valor real (control)
        self.query_control = f"""
                                SELECT TOP (1) 
                                    TIEMPO,
                                    CAST (DATO/{divisor} AS float) AS DATO
                                FROM 
                                    {horno_control}
                                ORDER BY 
                                    TIEMPO DESC
                            """
        
    def comparar_temperaturas(self):
        """
        Compara el último valor de setpoint con el valor real.
        Si la diferencia excede ±10°C, se genera una alerta.
        También construye un DataFrame con los datos para uso en email.
        """

        # Obtener datos desde la base de datos
        df_setpoint = SqlUtilities.get_database_mtto(self.query_set)
        df_control = SqlUtilities.get_database_mtto(self.query_control)

        # Extraer valores escalares de temperatura
        self.temp_setpoint = df_setpoint["DATO"].iloc[0]
        self.temp_control = df_control["DATO"].iloc[0]

        # Calcular diferencia de temperatura
        diferencia = self.temp_setpoint - self.temp_control

        # Determinar si hay una alerta
        if diferencia < -15:
            self.alerta = True
            self.anomalia = "Exceso de temperatura"
        elif diferencia > 15:
            self.alerta = True
            self.anomalia = "Temperatura insuficiente"
        else:
            self.alerta = False
            print(f"Sin alertas en {self.horno}")

        #Prepara el DataFrame para enviar por correo
        df_setpoint_renamed = df_setpoint[["TIEMPO", "DATO"]].rename(
            columns={"DATO": "SETPOINT"}
        )
        df_control_renamed = df_control[["DATO"]].rename(columns={"DATO": "REAL"})

        #Concatena ambos valores en un solo DataFrame
        self.df_email = pd.concat([df_setpoint_renamed, df_control_renamed], axis=1)

    def cargar_bd(self):
        """
        Si hay una alerta, se registra en MongoDB y se prepara una inserción para la base de datos SQL (comentada).
        """
        if self.alerta == True:
            #Conecta a MongoDB y seleccionar colección
            self_mongo = MongoConnector()
            coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

            #Construye documento de alerta
            dict_alerta_esfuerzos = {
                "Sector": "Salida Hornos",
                "Variable": "Temperatura",
                "Anomalia": f"{self.anomalia}",
                "Descripcion": f"La temperatura superó los {self.temp_setpoint}, debería estar entre {self.temp_setpoint - 10}°C y los {self.temp_setpoint + 10}°C ",
                "Estado": "Activa",
                "Atendida": False,
                "FechaCreacion": datetime.now(),
                "FechaCierre": None,
            }

            #Inserta en MongoDB
            self_mongo.insert_single_document(dict_alerta_esfuerzos, coleccion_alerta)

            #Obtiene el ID del documento recién insertado
            last_mongo_id = self.obtener_id_mongo_alerta()

            #Query para insertar en base de datos SQL
            fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            query_insert_alerta = f"""INSERT INTO SF_AlertasProceso_Activas
                                            (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                                        VALUES
                                            ('{self.horno}',
                                            'Temperatura',
                                            '{self.anomalia}',
                                            'La temperatura superó los {self.temp_setpoint}, debería estar entre {self.temp_setpoint - 10}°C y los {self.temp_setpoint + 10}°C',
                                            'Activa',
                                            0,
                                            '{fecha_str}',
                                            NULL,
                                            '{last_mongo_id}')
                                    """

            SqlUtilities.insert_database_sf(query_insert_alerta)

    def obtener_id_mongo_alerta(self):
        """
        Recupera el ID del último documento insertado en la colección Mongo.
        """
        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
        ultimo_id = self_mongo.get_last_document(
            {"Sector": "Salida Hornos"}, coleccion_alerta
        )

        #Retorna el _id del último documento
        if ultimo_id:
            id_alerta = ultimo_id["_id"]
            return id_alerta

    def enviar_email(self):
        """
        Envía un correo al supervisor si hay una alerta activa.
        """
        if self.alerta == True:
            head = f"Alerta Temperatura Curvado {self.horno}"
            subject = f"SmartFactory Alerta Temperatura Curvado {self.horno}"
            description = f"Se encontró un/una {self.anomalia} en el {self.horno}:"
            emails = ["dbareno@agpglass.com",
                      "jcmartinez@agpglass.com"]  # Lista de destinatarios

            #Envia correo con tabla de datos
            SendEmail.mail_supervisor(self.df_email, head, subject, description, emails)
        
    def enviar_whatsapp(self):
        if not self.alerta:
            return

        # Cabecera y detalle
        header = (
            f"⚠️ ALERTA Temperatura Curvado {self.horno} - {self.anomalia}\n\n"
            f"Setpoint: {self.temp_setpoint}°C  Real: {self.temp_control}°C"
        )
        mensaje = header

        bot = BotWhatsapp(grupo="Alertas Hornos")
        bot.enviar_mensaje(mensaje)

    def ejecutar(self):
        """
        Método principal para ejecutar toda la auditoría:
        compara temperaturas, registra en BD y envía notificación si es necesario.
        """
        self.comparar_temperaturas()
        #self.cargar_bd()
        self.enviar_email()
        self.enviar_whatsapp()
