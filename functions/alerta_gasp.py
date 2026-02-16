from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import warnings
import sys


"""
AuditorEsfuerzos

Clase responsable de generar alertas para monitoreo de esfuerzos GASP en el área de 'Salida Hornos'.
Soporta dos tipos de alerta:
    1. sin_medicion: piezas actuales sin medición
    2. medicion_insuficiente: porcentaje bajo de medición en el día anterior

Incluye funciones para cálculo, consulta de datos, y notificación por correo, base de datos y WhatsApp.
"""


# Se suprime cualquier advertencia en la ejecución del código
warnings.filterwarnings("ignore")
log_manager = LogManager()  # Instancia de LogManager para registrar errores


class AuditorEsfuerzos:
    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def __init__(self, modo_test, tipo_alerta):
        """
        Inicializador de la clase.
        - modo_test: si True, no se envían correos ni se cargan datos.
        - tipo_alerta: 'sin_medicion' o 'medicion_insuficiente'
        """
        
        self.modo_test = modo_test
        self.tipo_alerta = tipo_alerta  #'sin_medicion' o 'medicion_insuficiente'
        #Query base para extraer la información posterior a SALH desde calendario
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
                        KeyModel IN ('SALH', 'RECORTE', 'PULOFF', 'PULMAN', 'MODULAC', '09IOX_S', 'CORTEPC', 'PREENSA')
                        AND AbrvPieza in ('PBS','WS')
                        AND Vehiculo <> 'BMW X5 4D UTILITY'
                        AND TIPO_NOTIFI <> 'RECHAZO'
                """
        #Query que extrae todos los zfer que poseen caja
        self.query_caja = """
                          SELECT DISTINCT 
                            ZFER 
                          FROM 
                            SF_TiemposMecanizado
                          WHERE 
                            C_Caja = 1
                        """
        #Query para extraer todas las piezas medidas durante los últimos 2 días
        self.query_gasp_medidos = """
                                SELECT 
                                    Orden 
                                FROM 
                                    SF_Esfuerzos_GASP
                                WHERE 
                                    [Date] >= DATEADD(DAY, -2, CAST(GETDATE() AS DATE))
                                """
        #Query para extraer todos los parabrisas que pasaron por el bloque (excepto x5)
        self.query_fin_turno = """
                                SELECT 
                                    DATE_NOTIF, 
                                    ORDEN, 
                                    ZFER, 
                                    CLV_MODEL, 
                                    TIPO_NOTIF
                                FROM 
                                    BI_TAB_FIN_TURNO_SAP
                                WHERE 
                                    TIPO_NOTIF = 'APROBADO'
                                    AND CLV_MODEL = 'SALH'
                                    AND TXT_MATERIAL LIKE '000%'
									AND TXT_MATERIAL <> '000 BMW G05 X5 4D U 2022'
                                    AND CAST(DATE_NOTIF AS DATE) = CAST(DATEADD(DAY, -1, GETDATE()) AS DATE)

                                """
        
    @log_manager.log_errors(sector = 'Auditor Esfuerzos')    
    def historico_sin_base(self):
        """
        Evalúa qué piezas del día anterior no tienen base registrada y tienen caja.
        Guarda el resultado en self.df_sin_base_con_caja_historico
        """
        # 1.Consultar con FIN_TURNO piezas que pasaron el día anterior
        df_historico = SqlUtilities.get_database_com(self.query_fin_turno)
        lista_zfer_historico = df_historico["ZFER"].dropna().tolist()
        lista_zfer_historico_formateada = tuple(f"'{z}'" for z in lista_zfer_historico)

        #2.Consulta ZFER con base (Posición 99)
        query_zferbom = f"""
                            SELECT DISTINCT 
                                MATERIAL
                            FROM 
                                ODATA_ZFER_BOM
                            WHERE 
                                POSICION = 99
                                AND MATERIAL IN ({', '.join(lista_zfer_historico_formateada)})
                        """
        df_con_base = SqlUtilities.get_database_sap(query_zferbom)

        df_historico["ZFER"] = df_historico["ZFER"].astype(str).str.strip()
        df_con_base["MATERIAL"] = df_con_base["MATERIAL"].astype(str).str.strip()
        zfer_con_base = df_con_base["MATERIAL"].tolist()

        # 3.Filtrar SALH sin base
        df_sin_base = df_historico[~df_historico["ZFER"].isin(zfer_con_base)]
        #Si quieremos todas las piezas independientemente si tienen base o no, descomentar la siguiente línea
        df_sin_base = df_historico.copy()

        # 4.Traer solo los que tienen caja
        df_caja = SqlUtilities.get_database_sf(self.query_caja)
        zfer_con_caja = df_caja["ZFER"].dropna().tolist()

        # 5.Filtrar df_sin_base por los que sí están en la lista con caja
        df_sin_base["ZFER"] = df_sin_base["ZFER"].astype(str)
        zfer_con_caja_str = list(map(str, zfer_con_caja))
        self.df_sin_base_con_caja_historico = df_sin_base[
            df_sin_base["ZFER"].isin(zfer_con_caja_str)
        ]

        return self.df_sin_base_con_caja_historico
    
    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def comparar_ZFER_sin_base(self):
        """
        Evalúa qué piezas actuales (en calendario) no tienen base y sí tienen caja.
        Guarda el resultado en self.df_sin_base_con_caja
        """
        # 1.Consulta de calendario SALH
        df_salh = SqlUtilities.get_database_cal(self.query_cal)
        lista_zfer_salh = df_salh["ZFER"].dropna().tolist()
        lista_zfer_formateada = tuple(f"'{z}'" for z in lista_zfer_salh)

        # 2.Consulta ZFER con base (posición 99)
        query_zferbom = f"""
                            SELECT DISTINCT 
                                MATERIAL
                            FROM 
                                ODATA_ZFER_BOM
                            WHERE 
                                POSICION = 99
                                AND MATERIAL IN ({', '.join(lista_zfer_formateada)})
                        """
        df_con_base = SqlUtilities.get_database_sap(query_zferbom)
        df_salh["ZFER"] = df_salh["ZFER"].astype(str).str.strip()
        df_con_base["MATERIAL"] = df_con_base["MATERIAL"].astype(str).str.strip()
        zfer_con_base = df_con_base["MATERIAL"].tolist()

        # 3.Filtrar SALH sin base
        df_sin_base = df_salh[~df_salh["ZFER"].isin(zfer_con_base)]
        #Si quieremos todas las piezas independientemente si tienen base o no, descomentar la siguiente línea
        df_sin_base = df_salh.copy()

        # 4.Traer solo los que tienen caja
        df_caja = SqlUtilities.get_database_sf(self.query_caja)
        zfer_con_caja = df_caja["ZFER"].dropna().tolist()

        # 5.Filtrar df_sin_base por los que sí están en la lista con caja
        df_sin_base["ZFER"] = df_sin_base["ZFER"].astype(str)
        zfer_con_caja_str = list(map(str, zfer_con_caja))
        self.df_sin_base_con_caja = df_sin_base[
            df_sin_base["ZFER"].isin(zfer_con_caja_str)
        ]

        return self.df_sin_base_con_caja
                
    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def comparar_zfer_medidos(self):
        """
        Evalúa qué piezas con caja no han sido medidas (últimos 2 días).
        Guarda medidas en self.df_medidas y las no medidas en self.df_sin_base_con_caja
        """
        df_medidos_gasp = SqlUtilities.get_database_sf(self.query_gasp_medidos)
        df_medidos_gasp["Orden"] = df_medidos_gasp["Orden"].astype(str)
        self.df_sin_base_con_caja["Orden"] = self.df_sin_base_con_caja["Orden"].astype(str)

        ordenes_medidas = df_medidos_gasp["Orden"].dropna().tolist()

        #Guardar las piezas que sí están medidas
        self.df_medidas = self.df_sin_base_con_caja[
            self.df_sin_base_con_caja["Orden"].isin(ordenes_medidas)
        ]

        #Filtrar las piezas que no están medidas
        self.df_sin_base_con_caja = self.df_sin_base_con_caja[
            ~self.df_sin_base_con_caja["Orden"].isin(ordenes_medidas)
        ]

        return self.df_sin_base_con_caja

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def calcular_porcentaje_medicion(self):
        """
        Calcula el porcentaje de piezas medidas respecto a las requeridas el día anterior.
        Retorna 1.0 si no hay requeridas.
        """
        total_requeridas = len(self.df_sin_base_con_caja_historico) 
        query_medidas_hist = """
                                SELECT 
                                    Orden 
                                FROM 
                                    SF_Esfuerzos_GASP
                                WHERE 
                                    CAST([Date] AS DATE) = DATEADD(DAY, -1, CAST(GETDATE() AS DATE))
                                """
        df_medidas_hist = SqlUtilities.get_database_sf(query_medidas_hist)
        total_medidas_dia_anterior = len(df_medidas_hist)

        if total_requeridas == 0:
            return 1.0  # Si no hay piezas requeridas,se asume cumplimiento completo
        
        return total_medidas_dia_anterior / total_requeridas

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def cargar_bd_sin_medicion(self):
        """
        Inserta en MongoDB y SQL una alerta por piezas sin medición.
        Se ejecuta solo si no está en modo test y hay piezas sin medir.
        """
        if not self.modo_test:
            if not self.df_sin_base_con_caja.empty:
                self_mongo = MongoConnector()
                coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

                for _, row in self.df_sin_base_con_caja.iterrows():
                    orden_idx = row["Orden"]
                    dict_alerta_esfuerzos = {
                        "Sector": "Salida Hornos",
                        "Variable": "Tensión Superficial",
                        "Anomalia": "Sin medición",
                        "Descripcion": f"Orden {orden_idx} sin registro de GASP",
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
                                                    'Tensión Superficial',
                                                    'Sin medición',
                                                    'Orden {orden_idx} sin registro de GASP',
                                                    'Activa',
                                                    0,
                                                    '{fecha_str}',
                                                    NULL,
                                                    '{last_mongo_id}')
                                            """
                    SqlUtilities.insert_database_sf(query_insert_alerta)
            else:
                print("No hay parabrisas con caja sin base sin medición")

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def cargar_bd_medicion_insuficiente(self):
        """
        Inserta en MongoDB y SQL una alerta por medición insuficiente.
        Usa el porcentaje de cumplimiento calculado.
        """
        if not self.modo_test:
            porcentaje = self.calcular_porcentaje_medicion()
            if not self.df_sin_base_con_caja_historico.empty:
                self_mongo = MongoConnector()
                coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
                dict_alerta_esfuerzos = {
                "Sector": "Salida Hornos",
                "Variable": "Tensión Superficial",
                "Anomalia": "Medición insuficiente",
                "Descripcion": f"Se midió un {porcentaje: .1%} de piezas el dia anterior, debería ser al menos 20%",
                "Estado": "Activa",
                "Atendida": False,
                "FechaCreacion": datetime.now(),
                "FechaCierre": None,
                }
                self_mongo.insert_single_document(dict_alerta_esfuerzos, coleccion_alerta)

                last_mongo_id = self.obtener_id_mongo_alerta()
                fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                query_insert_alerta = f"""INSERT INTO SF_AlertasProceso_Activas
                    (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                    VALUES
                    ('Salida Hornos',
                    'Tensión Superficial',
                    'Medición insuficiente',
                    'Se midió un {porcentaje:.1%} de piezas el día anterior, se esperaba un 20%',
                    'Activa',
                    0,
                    '{fecha_str}',
                    NULL,
                    '{last_mongo_id}')
                """
                SqlUtilities.insert_database_sf(query_insert_alerta)
            else:
                print("No hay datos para cargar en base de datos por medición insuficiente.")


    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def obtener_id_mongo_alerta(self):
        """
        Obtiene el último _id insertado en la colección de MongoDB.
        """
        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]
        ultimo_id = self_mongo.get_last_document(
            {"Sector": "Salida Hornos"}, coleccion_alerta
        )
        if ultimo_id:
            id_alerta = ultimo_id["_id"]

        return id_alerta

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def enviar_email_sin_medicion(self):
        """
        Envia un correo con listado de piezas sin medición actual.
        """
        if not self.modo_test:
            if not self.df_sin_base_con_caja.empty:
                head = "Alerta ESFUERZOS GASP - AGP sGlass"
                subject = "SmartFactory GASP ALERTA"
                description = "Se encontraron los siguientes parabrisas con caja y sin base que no tienen medición reportada en la powerapp de Esfuerzos - GASP:"
                emails = [
                    "dbareno@agpglass.com",
                    "jcmartinez@agpglass.com",
                    "krobles@agpglass.com",
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com",
                    "cmartinezg@agpglass.com"
                    
                ]
                SendEmail.mail_supervisor(
                    self.df_sin_base_con_caja, head, subject, description, emails
                )
            else: print("No hay piezas para medir")

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def enviar_email_medicion_insuficiente(self):
        """
        Envia un correo con piezas que no fueron medidas ayer.
        """
        if not self.modo_test:
            if not self.df_sin_base_con_caja_historico.empty:
                head = "Alerta por Medición GASP Insuficiente - AGP sGlass"
                subject = "SmartFactory GASP ALERTA - Medición insuficiente"
                description = (
                    "Durante el día anterior, la cantidad de piezas medidas fue inferior al umbral esperado según la carta de control.\n"
                    "A continuación se listan las piezas que pasaron por el bloque pero no tienen medición registrada en la powerapp de Esfuerzos - GASP:"
                )
                emails = [
                    "dbareno@agpglass.com",
                    "jcmartinez@agpglass.com",
                    "sbarreto@agpglass.com",
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com"
                ]
                SendEmail.mail_supervisor(
                    self.df_sin_base_con_caja_historico, head, subject, description, emails
                )
            else:
                print("No hay piezas sin medir para enviar correo por medición insuficiente.")

        
    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def enviar_whatsapp_sin_medicion(self):
        """
        Envia un mensaje por WhatsApp con las órdenes actuales sin medición.
        """
        if not self.modo_test:
            if self.df_sin_base_con_caja.empty:
                return

            header = "⚠️ ALERTA GASP: Parabrisas sin medicion\n\n"
            lines = []
            for _, row in self.df_sin_base_con_caja.iterrows():
                lines.append(
                    f"Orden: {row['Orden']} - KeyModel: {row['KeyModel']} - Veh: {row['Vehiculo']}"
                )

            mensaje = header + "\n".join(lines)

            bot = BotWhatsapp(grupo="Alertas Hornos")
            bot.enviar_mensaje(mensaje)

    @log_manager.log_errors(sector = 'Auditor Esfuerzos')
    def enviar_whatsapp_medicion_insuficiente(self):
        """
        Envia un mensaje de WhatsApp indicando el porcentaje insuficiente de medición.
        """
        if not self.modo_test:
            if self.df_sin_base_con_caja_historico.empty:
                return
            porcentaje= self.calcular_porcentaje_medicion()
            mensaje = f"""⚠️ ALERTA GASP: Medición insuficiente (día anterior)\n\n
            Se esperaba una medición del 50%, se midió un {porcentaje:.2%}""" #20%

            bot = BotWhatsapp(grupo="Alertas Hornos") 
            bot.enviar_mensaje(mensaje)

    def ejecutar(self):
        """
        Ejecuta el flujo completo de validación, según tipo de alerta:
        - 'sin_medicion': evalúa día actual
        - 'medicion_insuficiente': evalúa día anterior
        """
        self.comparar_ZFER_sin_base()
        print(self.comparar_zfer_medidos())
        self.historico_sin_base()

        if self.tipo_alerta == "sin_medicion":
            if self.df_sin_base_con_caja.empty:
                print("Todas las piezas han sido medidas.")
                return  #No envía alerta
            else:
                print(f"Se envia alerta")
                self.enviar_email_sin_medicion()
                self.cargar_bd_sin_medicion()
                self.enviar_whatsapp_sin_medicion()
            
        elif self.tipo_alerta == "medicion_insuficiente":
            porcentaje = self.calcular_porcentaje_medicion()
            if porcentaje >= 0.5: #0.2
                print(f"Porcentaje de medición suficiente ({porcentaje:.2%}).")
                return  #No envía alerta
            else:
                print(f"Medición insuficiente ({porcentaje:.2%}). Se generará alerta.")
                self.enviar_email_medicion_insuficiente()
                self.cargar_bd_medicion_insuficiente()
                self.enviar_whatsapp_medicion_insuficiente()