from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import warnings

# Se suprime cualquier advertencia en la ejecución del código
warnings.filterwarnings("ignore")
log_manager = LogManager()  # Instancia de LogManager para registrar errores


class AuditorPruebasAgua:

    def __init__(self):

        self.query_cal = """
                    SELECT
                        ZFER,
                        Orden,
                        Puestodetrabajo,
                        KeyModel,
                        Vehiculo
                    FROM 
                        TCAL_CALENDARIO_COLOMBIA_DIRECT
                    WHERE 
                        KeyModel IN ('SALH', 'RECORTE', 'PULMAN', 'PREENSA')
                        AND AbrvPieza in ('PBS','WS')
                        AND Vehiculo LIKE '%LAND CRUISER%'
                """

        self.query_h2o_medidos = """
                                SELECT 
                                    Orden 
                                FROM 
                                    SF_Pruebas_Agua
                                WHERE 
                                    [Date] >= DATEADD(DAY, -2, CAST(GETDATE() AS DATE))
                                """

    def comparar_zfer_medidos(self):
        self.df_requeridos_h2o = SqlUtilities.get_database_cal(self.query_cal)
        df_medidos_h2o = SqlUtilities.get_database_sf(self.query_h2o_medidos)
        df_medidos_h2o["Orden"] = df_medidos_h2o["Orden"].astype(str)
        self.df_requeridos_h2o["Orden"] = self.df_requeridos_h2o["Orden"].astype(str)

        # Lista de órdenes ya medidas
        ordenes_medidas = df_medidos_h2o["Orden"].dropna().tolist()

        # Filtra: conserva solo órdenes que NO estén medidas
        self.df_requeridos_h2o = self.df_requeridos_h2o[
            ~self.df_requeridos_h2o["Orden"].isin(ordenes_medidas)
        ]

        return self.df_requeridos_h2o

    def cargar_bd(self):
        if not self.df_requeridos_h2o.empty:
            self_mongo = MongoConnector()
            coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

            for _, row in self.df_requeridos_h2o.iterrows():
                orden_idx = row["Orden"]
                dict_alerta_esfuerzos = {
                    "Sector": "Salida Hornos",
                    "Variable": "Gap entre vidrios",
                    "Anomalia": "Sin medición",
                    "Descripcion": f"Orden {orden_idx} sin registro de prueba de agua",
                    "Estado": "Activa",
                    "Atendida": False,
                    "FechaCreacion": datetime.now(),
                    "FechaCierre": None,
                }
                self_mongo.insert_single_document(
                    dict_alerta_esfuerzos, coleccion_alerta
                )

                last_mongo_id = self.obtener_id_mongo_alerta()

                fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                query_insert_alerta = f"""INSERT INTO SF_AlertasProceso_Activas
                                                (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                                            VALUES
                                                ('Salida Hornos',
                                                'Gap entre vidrios',
                                                'Sin medición',
                                                'Orden {orden_idx} sin registro de GASP',
                                                'Activa',
                                                0,
                                                '{fecha_str}',
                                                NULL,
                                                '{last_mongo_id}')
                                        """
                SqlUtilities.insert_database_sf(query_insert_alerta)

    def obtener_id_mongo_alerta(self):

        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
        ultimo_id = self_mongo.get_last_document(
            {"Sector": "Salida Hornos"}, coleccion_alerta
        )
        if ultimo_id:
            id_alerta = ultimo_id["_id"]

        return id_alerta

    def enviar_email(self):
        if not self.df_requeridos_h2o.empty:
            head = "Alerta H2O - AGP sGlass"
            subject = "SmartFactory H2O ALERTA"
            description = "Se encontraron los siguientes parabrisas de Toyota Land Cruiser que no tienen medición reportada en la powerapp de pruebas de agua - H2O:"
            emails = [
                "dbareno@agpglass.com",
                "jcmartinez@agpglass.com",
                "lcantillo@agpglass.com"
            ]
            SendEmail.mail_supervisor(
                self.df_requeridos_h2o, head, subject, description, emails
            )
    
    def enviar_whatsapp(self):
        # Solo si hay filas pendientes
        if self.df_requeridos_h2o.empty:
            return

        header = "⚠️ ALERTA H2O: Parabrisas sin registro de agua\n\n"
        lines = []
        # Asume que df_requeridos_h2o ya tiene columnas Orden, KeyModel y Vehiculo
        for _, row in self.df_requeridos_h2o.iterrows():
            lines.append(
                f"Orden: {row['Orden']} - KeyModel: {row['KeyModel']} - Veh: {row['Vehiculo']}"
            )

        mensaje = header + "\n".join(lines)

        bot = BotWhatsapp()
        bot.enviar_mensaje(mensaje)


    def ejecutar(self):
        self.comparar_zfer_medidos()
        #self.enviar_email()
        self.enviar_whatsapp()
        #self.cargar_bd()
