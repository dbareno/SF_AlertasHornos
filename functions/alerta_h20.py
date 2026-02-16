from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.send_email import SendEmail
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from datetime import datetime
import pandas as pd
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
                        Vehiculo,
                        CodTipoPieza
                    FROM 
                        TCAL_CALENDARIO_COLOMBIA_DIRECT
                    WHERE 
                        KeyModel IN ('PULMAN', 'PULOFF', 'PREENSA')
                        AND NivelAGP <> 'NO AP'
                        AND NivelAGP > '06'
                        AND Vehiculo <> '* PROBETAS ESTANDAR * 0'
                        AND CodTipoPieza IN (1,2,3,4)
                """
        
        self.query_l42_5 = """
                    SELECT
                        ZFER,
                        Orden,
                        Puestodetrabajo,
                        KeyModel,
                        Vehiculo,
                        CodTipoPieza
                    FROM
                        TCAL_CALENDARIO_COLOMBIA_DIRECT
                    WHERE 
                        Formula = 'L42-5'
                        AND KeyModel IN ('PULMAN', 'PULOFF', 'PREENSA')
						AND CodTipoPieza IN (1,2,3,4)
                        --AND CodTipoPieza = 0
						AND Vehiculo like 'CHEVROLET%'
                    """

        self.query_srpinter = """
                    SELECT
                        ZFER,
                        Orden,
                        Puestodetrabajo,
                        KeyModel,
                        Vehiculo,
                        CodTipoPieza
                    FROM
                        TCAL_CALENDARIO_COLOMBIA_DIRECT
                    WHERE 
                        Vehiculo = 'MERCEDES BENZ SPRINTER 144 4D VAN'
                        AND KeyModel IN ('PULMAN', 'PULOFF', 'PREENSA')
                        --AND CodTipoPieza = 0
                        AND CodTipoPieza IN (1,2,3,4)
                    """

        self.query_boro = """
                            SELECT 
                                Orden
                            FROM 
                                SF_TiemposMecanizado
                            WHERE 
                                Material LIKE 'Z_VDAL%'
                            """
        self.query_h2o_medidos = """
                                SELECT 
                                    Orden 
                                FROM 
                                    SF_Pruebas_Agua
                                WHERE 
                                    [Date] >= DATEADD(DAY, -5, CAST(GETDATE() AS DATE))
                                """

    def comparar_zfer_medidos(self):

        print("[INFO] Obteniendo datos SQL")
        #Extraer piezas que requieren medición h20
        self.df_requeridos_h2o = SqlUtilities.get_database_cal(self.query_cal)
        #Extraer las órdenes ya medidas
        df_medidos_h2o = SqlUtilities.get_database_sf(self.query_h2o_medidos)
        #Extraer ordenes con boro en su fórmula
        df_pieza_con_boro = SqlUtilities.get_database_sf(self.query_boro)
        #Extraer Ordenes para suburban L42-5
        df_l42_5 = SqlUtilities.get_database_col(self.query_l42_5)
        #Extraer ordenes para Sprinter
        df_sprinter = SqlUtilities.get_database_col(self.query_srpinter)
        print("[INFO] Data de calendario obtenida")
        #Asegurarse de que las columnas 'Orden' sean del mismo tipo
        self.df_requeridos_h2o["Orden"] = self.df_requeridos_h2o["Orden"].astype(str)
        df_medidos_h2o["Orden"] = df_medidos_h2o["Orden"].astype(str)
        df_pieza_con_boro["Orden"] = df_pieza_con_boro["Orden"].astype(str)

        #Limpiar y crear lista de órdenes ya medidas
        ordenes_medidas = df_medidos_h2o["Orden"].dropna().tolist()

        #Filtra: conserva solo órdenes que NO estén medidas
        self.df_requeridos_h2o = self.df_requeridos_h2o[
            ~self.df_requeridos_h2o["Orden"].isin(ordenes_medidas)
        ]

        #Filtra para solo evaluar piezas con boro
        self.df_requeridos_h2o = self.df_requeridos_h2o[
            self.df_requeridos_h2o["Orden"].isin(df_pieza_con_boro["Orden"])
        ]        
        #Agregar piezas L42-5 y sprinter a requeridos h2o
        self.df_requeridos_h2o = pd.concat([self.df_requeridos_h2o, df_l42_5, df_sprinter], ignore_index=True)
        print("[INFO] Piezas L42-5 y Sprinter agregadas a la lista de boro nivel alto")
        print(f"[DEBUG] Piezas sin medición de agua encontradas: {len(self.df_requeridos_h2o)}")
        return self.df_requeridos_h2o

    def cargar_bd(self):

        print("[INFO] Cargando alertas H2O en BD")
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
        print("[INFO] Carga de alertas H2O en BD completada")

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
            description = "Se encontraron las siguientes piezas que no tienen medición reportada en la powerapp de pruebas de agua - H2O:"
            emails = [
                    "dbareno@agpglass.com",
                    "jcmartinez@agpglass.com",
                    "iguerra@agpglass.com",
                    "lcantillo@agpglass.com",
                    "cmartinezg@agpglass.com"
                ]
            SendEmail.mail_supervisor(
                self.df_requeridos_h2o, head, subject, description, emails
            )
        
    
    def enviar_whatsapp(self):
        # Solo si hay filas pendientes
        if self.df_requeridos_h2o.empty:
            return

        header = "⚠️ ALERTA H2O: Piezas sin registro de agua\n\n"
        lines = []
        # Asume que df_requeridos_h2o ya tiene columnas Orden, KeyModel y Vehiculo
        for _, row in self.df_requeridos_h2o.iterrows():
            lines.append(
                f"Orden: {row['Orden']} - KeyModel: {row['KeyModel']} - Veh: {row['Vehiculo']} - Cod: {row['CodTipoPieza']}"
            )

        mensaje = header + "\n".join(lines)


        bot = BotWhatsapp(grupo="Alertas Hornos") 
        bot.enviar_mensaje(mensaje)
        bot = BotWhatsapp(grupo="SWAT Rechazos y reproceso") 
        bot.enviar_mensaje(mensaje)
        
        print("[INFO] Mensaje de alerta H2O enviado por WhatsApp")


    def ejecutar(self):
        print("[INFO] Iniciando auditoría H2O para bloque curvo")
        self.comparar_zfer_medidos()
        self.enviar_email()
        self.enviar_whatsapp()
        self.cargar_bd()



class AuditorPruebasAguaBlindado():

    def __init__(self):

        self.query_boro = """
                            SELECT MATERIAL
                            FROM ODATA_ZFER_BOM WITH (NOLOCK)
                            WHERE TIPO = 'BORO'
                        """
        
        self.query_cal_preensa= """
                            SELECT ZFER
                            FROM TCAL_CALENDARIO_COLOMBIA_DIRECT WITH (NOLOCK)
                            WHERE KeyModel = 'PREENSA'
                        """

        self.query_tcal_blindado= """
                                SELECT Orden, ZFER, KeyModel, Vehiculo, CodTipoPieza
                                FROM TCAL_CALENDARIO_COLOMBIA_DIRECT
                                WHERE 
                                    ((CodTipoPieza = 9 AND Vehiculo IN (
                                        'ACURA',
                                        'AUDI Q5 4D UTILITY',
                                        'AUDI Q5 4D UTILITY 2016',
                                        'BMW X7 UTILITY 2015',
                                        'BMW X5 UTILITY',
                                        'BMW X5 UTILITY 2014',
                                        'BMW X5 4D UTILITY 2000',
                                        'BUICK 4D U 18',
                                        'CADILLAC DEVILLE 4D S 2000',
                                        'CHEVROLET TRAIL BLAZER 4D UTILITY 2013',
                                        'DODGE RAM 2500 2016',
                                        'DODGE RAM 1500 4D PICK UP 2011',
                                        'FORD EDGE 4D UTILITY 2017',
                                        'FORD F-250 4D UTILITY 2016',
                                        'FORD F-250 4D UTILITY 2013',
                                        'FORD RANGER 4D PICK UP 2019',
                                        'HYUNDAI CRETA 4D UTILITY',
                                        'HONDA ODYSSEY MINIVAN 2018',
                                        'HONDA PILOT 4D UTILITY 2016',
                                        'INFINITI JX-35 4D 2013',
                                        'INFINITI QX-80 2010',
                                        'INFINITI QX-56 2012',
                                        'INFINITI QX56 2011',
                                        'KIA SPORTAGE 4D 2017',
                                        'LEXUS LX 570 4D UTILITY 2016',
                                        'MAN LIONS COACH APPRICH ARMOURED',
                                        'MAZDA CX-5 4D 2018',
                                        'MERCEDES BENZ ACTROS 2D TRUCK 2007',
                                        'MERCEDES BENZ ATEGO HEAVY T 2017',
                                        'MERCEDES BENZ GL (GLK)',
                                        'MERCEDES BENZ GLS X 167 4D UTILITY 2020',
                                        'MERCEDES BENZ GLA 4D UTILITY 2016',
                                        'MERCEDES BENZ MBEZ GLE 450 4D UTILITY 2017',
                                        'MERCEDES BENZ GLA HATCHBACK 2014',
                                        'NISSAN PATHFINDER ARMADA 4D 2019',
                                        'NISSAN PATROL 4D UTILITY 2018',
                                        'PORSCHE CAYENNE 4D COUPE 2020',
                                        'TESLA MODEL 4D SEDAN 2020',
                                        'TESLA MODEL X 4D UTILITY',
                                        'TESLA MODEL X 4D SEDAN 2017',
                                        'TESLA MODEL 3 4D SEDAN 2019',
                                        'TOYOTA CAMRY XV70 4D SEDAN',
                                        'TOYOTA CAMRY 4D SEDAN 2017',
                                        'TOYOTA C-HR 4D HATCHBACK 2020',
                                        'TOYOTA COROLLA 4D SEDAN 2020',
                                        'TOYOTA FORTUNER 4D UTILITY 2007',
                                        'TOYOTA HIGHLANDER 4D UTILITY',
                                        'TOYOTA RAV4 4D UTILITY 2019'
                                    ))
                                    OR
                                    (CodTipoPieza = 0 AND Vehiculo = 'TOYOTA LAND CRUISER 4D UTILITY 2022 (PIEZA CON DETAJE)')
                                    OR
                                    (CodTipoPieza = 3 AND Vehiculo IN (
                                        'TOYOTA CAMRY XV70 4D SEDAN',
                                        'TOYOTA CAMRY 4D SEDAN 2017',
                                        'TOYOTA C-HR 4D HATCHBACK 2020',
                                        'TOYOTA COROLLA 4D SEDAN 2020',
                                        'TOYOTA FORTUNER 4D UTILITY 2007',
                                        'TOYOTA HIGHLANDER 4D UTILITY',
                                        'TOYOTA RAV4 4D UTILITY 2019'
                                    )))
                                    AND KeyModel IN ('PULMAN','PULOFF','RECORTE','PREENSA', 'CORTEPC', '09IOX_S')
                                """
        
        self.query_h2o_medidos = """
                                SELECT 
                                    Orden 
                                FROM 
                                    SF_Pruebas_Agua
                                WHERE 
                                    [Date] >= DATEADD(DAY, -2, CAST(GETDATE() AS DATE))
                                """

    def comparar_zfer_boro_calendario(self):
        self.piezas_con_boro = SqlUtilities.get_database_sap(self.query_boro)
        self.piezas_en_preensa = SqlUtilities.get_database_cal(self.query_cal_preensa)
        self.df_medidos_h2o = SqlUtilities.get_database_sf(self.query_h2o_medidos)



    def comparar_zfer_medidos(self):
        self.df_requeridos_h2o = SqlUtilities.get_database_cal(self.query_tcal_blindado)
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
            description = "Se encontraron los siguientes parabrisas en bloque blindado (previo a ensamble) que no tienen medición reportada en la powerapp de pruebas de agua - H2O:"
            emails = [
                "dbareno@agpglass.com",
            ]
            SendEmail.mail_supervisor(
                self.df_requeridos_h2o, head, subject, description, emails
            )
        else:
            print("no hacen falta h2o en blindado")
    
    def enviar_whatsapp(self):
        #Solo si hay filas pendientes
        if self.df_requeridos_h2o.empty:
            return

        header = "⚠️ ALERTA H2O: Parabrisas sin registro de agua\n\n"
        lines = []
        #Asume que df_requeridos_h2o ya tiene columnas Orden, KeyModel y Vehiculo
        for _, row in self.df_requeridos_h2o.iterrows(): #Transorma un DF en lineas
            lines.append(
                f"Orden: {row['Orden']} - KeyModel: {row['KeyModel']} - Veh: {row['Vehiculo']}"
            )

        mensaje = header + "\n".join(lines) #Adjunta todas las líneas al encabezado del mensaje

        bot = BotWhatsapp(grupo="Pruebas Whats auto")
        bot.enviar_mensaje(mensaje)


    def ejecutar_blindado(self):
        self.comparar_zfer_medidos()
        #self.enviar_email()
        #self.enviar_whatsapp()
        #self.cargar_bd()
        

