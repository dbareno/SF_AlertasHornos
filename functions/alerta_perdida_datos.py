from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime, timedelta
import pandas as pd
import warnings


# Se suprime cualquier advertencia en la ejecución del código
warnings.filterwarnings("ignore")
log_manager = LogManager()  # Instancia de LogManager para registrar errores

"""
AuditorPerdidaDatos

Clase encargada de detectar pérdidas de datos en registros de temperatura de hornos.
Evalúa la continuidad horaria de las señales provenientes de distintas zonas y etapas del horno,
identificando ausencias de datos al inicio, al final o durante la hora más reciente.

Soporta análisis para diferentes hornos como H1, H2, H10, S1, S2 y S3. Emite alertas cuando se detectan
anomalías en la frecuencia esperada de los registros.

Alertas generadas:
- Correo electrónico con detalles tabulados.
- Registro de la alerta en MongoDB y en SQL para gestión posterior desde Power BI / PowerApps.
- Mensaje de WhatsApp con resumen ejecutivo.

Uso simple:
    auditor = AuditorPerdidaDatos(horno="H1")
    auditor.ejecutar()
"""


class AuditorPerdidaDatos:

    def __init__(self, horno):

        """
        Inicializa el auditor para un horno específico.

        Parámetros:
        - horno (str): Identificador del horno ('H1', 'H2', 'H10', 'S1', 'S2', 'S3').

        Comportamiento:
        - Establece el intervalo de análisis como la última hora cerrada.
        - Define un query que une todas las tablas de temperatura relevantes para el horno.
        - Prepara un contenedor para almacenar los resultados de auditoría.
        """
        # calcula el tiempo de inicio como la hora cerrada anterior
        now = datetime.now().replace(minute=0, second=0, microsecond=0)
        self.start_time = now - timedelta(hours=1)
        self.end_time = now  # calcula el tiempo de fin como la hora cerrada actual

        self.horno = horno

        if horno == "H1":

            self.query = f""" WITH A AS(
            
            SELECT 'Curvado_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_Curvado
            UNION ALL
            SELECT 'Curvado_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_Curvado
            UNION ALL
            SELECT 'E1_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_E1
            UNION ALL
            SELECT 'E1_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_E1
            UNION ALL
            SELECT 'E2_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_E2
            UNION ALL
            SELECT 'E2_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_E2
            UNION ALL
            SELECT 'E3_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_E3
            UNION ALL
            SELECT 'E3_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_E3
            UNION ALL
            SELECT 'E4_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_E4
            UNION ALL
            SELECT 'E4_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_E4
            UNION ALL
            SELECT 'PC1_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_PC1
            UNION ALL
            SELECT 'PC1_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_PC1
            UNION ALL
            SELECT 'PC2_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_PC2
            UNION ALL
            SELECT 'PC2_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_PC2
            UNION ALL
            SELECT 'PC3_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_PC3
            UNION ALL
            SELECT 'PC3_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_PC3
            UNION ALL
            SELECT 'PC4_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_PC4
            UNION ALL
            SELECT 'PC4_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_PC4
            UNION ALL
            SELECT 'PC5_TemperaturaControl' AS tabla, *
            FROM   H1_Temp_control_PC5
            UNION ALL
            SELECT 'PC5_TemperaturaSetpoint' AS tabla, *
            FROM   H1_Temp_setpoint_PC5
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        elif horno == "H10":

            self.query = f""" WITH A AS(
            
            SELECT   'Zona1_TemperaturaControl' AS tabla, *
            FROM         Hornos_10_Zona1_TemperaturaControl
            UNION ALL
            SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_10_Zona1_TemperaturaSetpoint
            UNION ALL
            SELECT   'Zona2_TemperaturaControl' AS tabla, *
            FROM         Hornos_10_Zona2_TemperaturaControl
            UNION ALL
            SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_10_Zona2_TemperaturaSetpoint
            UNION ALL
            SELECT   'Zona3_TemperaturaControl' AS tabla, *
            FROM         Hornos_10_Zona3_TemperaturaControl
            UNION ALL
            SELECT   'Zona3_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_10_Zona3_TemperaturaSetpoint
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        elif horno == "H2":

            self.query = f""" WITH A AS(
            SELECT   'Curvado_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_Curvado_TemperaturaControl
            UNION ALL
            SELECT   'Curvado_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_Curvado_TemperaturaSetpoint
            UNION ALL
            SELECT   'E1_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_E1_TemperaturaControl
            UNION ALL
            SELECT   'E1_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_E1_TemperaturaSetpoint
            UNION ALL
            SELECT   'E2_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_E2_TemperaturaControl
            UNION ALL
            SELECT   'E2_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_E2_TemperaturaSetpoint
            UNION ALL
            SELECT   'E3_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_E3_TemperaturaControl
            UNION ALL
            SELECT   'E3_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_E3_TemperaturaSetpoint
            UNION ALL
            SELECT   'E4_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_E4_TemperaturaControl
            UNION ALL
            SELECT   'PC1_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_PC1_TemperaturaControl
            UNION ALL
            SELECT   'PC1_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_PC1_TemperaturaSetpoint
            UNION ALL
            SELECT   'PC2_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_PC2_TemperaturaControl
            UNION ALL
            SELECT   'PC2_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_PC2_TemperaturaSetpoint
            UNION ALL
            SELECT   'PC3_TemperaturaControl' AS tabla, *
            FROM         Hornos_2_PC3_TemperaturaControl
            UNION ALL
            SELECT   'PC3_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_2_PC3_TemperaturaSetpoint
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        elif horno == "S1":
            self.query = f""" WITH A AS(
            
            SELECT   'FondoDerecho_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_FondoDerecho_TemperaturaControl
            UNION ALL
            SELECT   'FondoIzquierdo_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_FondoIzquierdo_TemperaturaControl
            UNION ALL
            SELECT   'FrenteDerecho_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_FrenteDerecho_TemperaturaControl
            UNION ALL
            SELECT   'FrenteIzquierdo_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_FrenteIzquierdo_TemperaturaControl
            UNION ALL
            SELECT   'TechoCentro_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_TechoCentro_TemperaturaControl
            UNION ALL
            SELECT   'TechoCentro_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S1_TechoCentro_TemperaturaSetpoint
            UNION ALL
            SELECT   'TechoFondo_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_TechoFondo_TemperaturaControl
            UNION ALL
            SELECT   'TechoFondo_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S1_TechoFondo_TemperaturaSetpoint
            UNION ALL
            SELECT   'TechoFrente_TemperaturaControl' AS tabla, *
            FROM         Hornos_S1_TechoFrente_TemperaturaControl
            UNION ALL
            SELECT   'TechoFrente_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S1_TechoFrente_TemperaturaSetpoint
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        elif horno == "S2":
            self.query = f""" WITH A AS(
            
            SELECT   'Zona1_TemperaturaControl' AS tabla, *
            FROM         Hornos_S2_Zona1_TemperaturaControl
            UNION ALL
            SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S2_Zona1_TemperaturaSetpoint
            UNION ALL
            SELECT   'Zona2_TemperaturaControl' AS tabla, *
            FROM         Hornos_S2_Zona2_TemperaturaControl
            UNION ALL
            SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S2_Zona2_TemperaturaSetpoint
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        elif horno == "S3":
            self.query = f""" WITH A AS(
            
            SELECT   'Zona1_TemperaturaControl' AS tabla, *
            FROM         Hornos_S3_Zona1_TemperaturaControl
            UNION ALL
            SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S3_Zona1_TemperaturaSetpoint
            UNION ALL
            SELECT   'Zona2_TemperaturaControl' AS tabla, *
            FROM         Hornos_S3_Zona2_TemperaturaControl
            UNION ALL
            SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
            FROM         Hornos_S3_Zona2_TemperaturaSetpoint
            
            ) SELECT * FROM A WHERE (TIEMPO >= '{self.start_time}' AND TIEMPO <= '{self.end_time}')
            """

        else:
            print(f"Horno: ({horno}) no encontrado")

        self.resultados = (
            []
        )  # inicializar la lista para registrar los resultados de auditoría
        

    def alerta_individual(self):

        """
        Ejecuta el análisis de continuidad horaria para cada tabla de temperatura del horno.

        Casos detectados:
        - Inicio incompleto: si no hay datos al comienzo del intervalo.
        - Final incompleto: si no hay datos cerca del fin del intervalo.
        - Saltos intermedios: si hay huecos entre registros mayores a 5 minutos.

        Resultado:
        - Se almacena un DataFrame `self.df_resultados` con las pérdidas detectadas.
        """

        # consultar los datos desde la base de datos usando el query definido
        df_tiempos = SqlUtilities.get_database_mtto(self.query)

        # verificar si no se obtuvieron datos en todas las tablas para el intérvalo definido
        if df_tiempos.empty:
            self.resultados.append(
                {
                    "tabla": "TODAS",
                    "inicio_falta_datos": self.start_time,
                    "fin_falta_datos": self.end_time,
                    "duracion": self.end_time - self.start_time,
                    "tipo": f"Sin datos Horno {self.horno}",
                }
            )

        # agrupar los registros por tabla
        for tabla, grupo in df_tiempos.groupby("tabla"):
            grupo_ordenado = grupo.sort_values(
                "TIEMPO"
            )  # ordenar los registros por la columna de tiempo
            grupo_ordenado["diff"] = grupo_ordenado[
                "TIEMPO"
            ].diff()  # calcular la diferencia de tiempo entre registros consecutivos

            # Caso 1: Pérdidas al inicio del intérvalo
            primer_timestamp = grupo_ordenado["TIEMPO"].iloc[0]
            if primer_timestamp > self.start_time + pd.Timedelta(minutes=2):
                self.resultados.append(
                    {
                        "tabla": tabla,
                        "inicio_falta_datos": self.start_time,
                        "fin_falta_datos": primer_timestamp,
                        "duracion": primer_timestamp - self.start_time,
                        "tipo": "Caída de datos al inicio de la hora",
                    }
                )

            # Caso 2: Pérdidas al final del intérvalo
            ultimo_timestamp = grupo_ordenado["TIEMPO"].iloc[-1]
            if ultimo_timestamp < self.end_time - pd.Timedelta(minutes=2):
                self.resultados.append(
                    {
                        "tabla": tabla,
                        "inicio_falta_datos": ultimo_timestamp,
                        "fin_falta_datos": self.end_time,
                        "duracion": self.end_time - ultimo_timestamp,
                        "tipo": "Caída de datos al final de la hora",
                    }
                )

            # Caso 3: Saltos entre registros (mayores a 5 minutos)
            perdidas = grupo_ordenado[grupo_ordenado["diff"] > pd.Timedelta(minutes=5)]
            for i, row in perdidas.iterrows():
                self.resultados.append(
                    {
                        "tabla": tabla,
                        "inicio_falta_datos": grupo_ordenado.loc[i - 1, "TIEMPO"],
                        "fin_falta_datos": row["TIEMPO"],
                        "duracion": row["diff"],
                        "tipo": "intermedio",
                    }
                )

        self.df_resultados = pd.DataFrame(self.resultados)

    def generar_alerta_agrupada_mongo(self):
        """
        Se encarga de unificar la alerta para crear solo un id en mongo
        """
        if not self.df_resultados.empty:
            self_mongo = MongoConnector()
            coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

            if self.df_resultados.empty:
                return None

            # identifica zonas únicas con pérdidas
            zonas_afectadas = self.df_resultados["tabla"].dropna().unique().tolist()
            zonas_string = ", ".join(sorted(zonas_afectadas))

            # suma la duración total de pérdida en minutos
            duracion_total = (
                self.df_resultados["duracion"].dt.total_seconds().sum() / 60
            )
            duracion_total_min = round(duracion_total, 1)

            # construye el documento de alerta
            dict_alerta_perdida_datos = {
                "Sector": f"{self.horno}",
                "Variable": "Temperatura",
                "Anomalia": "Pérdida de datos",
                "Descripcion": f"Zonas: {zonas_string} con pérdida de datos por un total de {duracion_total_min} minutos",
                "Estado": "Activa",
                "Atendida": False,
                "FechaCreacion": datetime.now(),
                "FechaCierre": None
            }

            self_mongo.insert_single_document(
                dict_alerta_perdida_datos, coleccion_alerta
            )

            last_mongo_id = self.obtener_id_mongo_alerta()

            fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            query_insert_alerta = f"""INSERT INTO SF_AlertasProceso_Activas
                                            (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                                        VALUES
                                            ('{self.horno}',
                                            'Temperatura',
                                            'Pérdida de datos',
                                            'Zonas: {zonas_string} con pérdida de datos por un total de {duracion_total_min} minutos',
                                            'Activa',
                                            0,
                                            '{fecha_str}',
                                            NULL,
                                            '{last_mongo_id}')
                                    """
            SqlUtilities.insert_database_sf(query_insert_alerta)
        else:
            print(f"Sin perdida de datos en {self.horno}")

    def obtener_id_mongo_alerta(self):
        """
        Obtiene el último ID de alerta insertado en MongoDB para enlazarlo con la entrada SQL.

        Retorna:
        - str: `_id` del último documento que coincide con el sector de alerta.
        """

        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
        ultimo_id = self_mongo.get_last_document(
            {"Sector": "Salida Hornos"}, coleccion_alerta
        )
        if ultimo_id:
            id_alerta = ultimo_id["_id"]

        return id_alerta

    def enviar_email(self):
        """
        Envía un correo electrónico a los responsables si se detectan pérdidas de datos.

        Incluye:
        - Lista tabulada de pérdidas por zona.
        - Título y asunto informativo con nombre del horno.
        """
        if not self.df_resultados.empty:
            head = f"Alerta Pérdida datos HORNO {self.horno} - AGP sGlass"
            subject = f"SmartFactory HORNO {self.horno} - Pérdida datos"
            description = f"Se encontraron las siguientes pérdidas de datos en el horno {self.horno} durante la ultima hora:"
            emails = [
                    "dbareno@agpglass.com",
                    "jcmartinez@agpglass.com",
                    "sbarreto@agpglass.com",
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com"
                ]
            SendEmail.mail_supervisor(
                self.df_resultados, head, subject, description, emails
            )
    
    def enviar_whatsapp(self):
        """
        Envía una notificación por WhatsApp a un grupo definido si existen pérdidas de datos.

        Mensaje:
        - Encabezado con alerta de pérdida.
        - Listado por zona/tabla con duración de pérdida.
        """
        if self.df_resultados.empty:
            return

        header = (
            f"⚠️ ALERTA PERDIDA DE DATOS: Se encontraron las siguientes tablas con pérdidas en el horno {self.horno} "
            f"durante la última hora:\n\n"
        )
        lines = []
        for i, row in enumerate(self.df_resultados.itertuples(), start=1):
            tabla = row.tabla
            dur_min = round(row.duracion.total_seconds() / 60, 1)
            lines.append(f"{i}) Tabla/s: {tabla} -  Tiempo de datos perdido: {dur_min} min")

        mensaje = header + "\n".join(lines)

        bot = BotWhatsapp(grupo="Alertas Hornos")
        bot.enviar_mensaje(mensaje)

    def ejecutar(self):
        """
        Ejecuta el flujo completo del auditor:

        1. Evalúa pérdidas de datos en el intervalo reciente.
        2. Envía correo a supervisores.
        3. Registra la alerta en MongoDB y SQL.
        4. Envía resumen por WhatsApp.

        Este método debe llamarse una vez por hora para mantener la vigilancia activa.
        """
        self.alerta_individual()
        self.enviar_email()
        self.generar_alerta_agrupada_mongo()
        self.enviar_whatsapp()
