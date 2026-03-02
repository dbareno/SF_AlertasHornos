import matplotlib.pyplot as plt
from dotenv import dotenv_values
from functions.sql_utilities import SqlUtilities
import pandas as pd
from sqlalchemy import create_engine, URL
import seaborn as sns
import pandas as pd
import smtplib
from email.message import EmailMessage
from functions.alerta_whatsapp import BotWhatsapp
import base64
from io import BytesIO
from datetime import datetime
import numpy as np
from functions.mongo_connector import MongoConnector
from functions.log_manager import LogManager

log_manager = LogManager()


class AlertaCurvaturas:
    def __init__(self):
        self.bot_whatsapp = BotWhatsapp()
        sns.set_theme(style="whitegrid")
        pd.set_option('display.float_format', '{:.2f}'.format)

    def enviar_reporte(self, df, alerta_encontrada):

        ahora = datetime.now()
        ahora = ahora.strftime("%Y:%m:%d %H:%M:%S")
        print("Enviando Reporte...")
        tabla_html = df.to_html(border=1, classes='dataframe', justify='center', index=False)
        if alerta_encontrada:
            mensaje = f"""
            <html>
            <head>
            <style>
            /* Estilos personalizados para el correo */
            body {{
                font-family: Arial, sans-serif;
                background-color: #f2f2f2;
                padding: 20px;
            }}
            .container {{
                background-color: #fff;
                border-radius: 10px;
                padding: 20px;
            }}
            h1 {{
                color: #333;
            }}
            .alert {{
                color: #ff0000;
                font-weight: bold;
            }}
            </style>
            </head>
            <body>
            <div class="container">
                <h1>Alertas de Curvatura SALH de Curvado APP Liberación Hornos - AGP sglass</h1>
                <p class="alert"> Alertas registradas por fuera del estandar. </p>
                <p> Hora:{ahora} </p>
                {tabla_html}
                <p>Esto es un correo enviado automáticamente, atentamente equipo de Curvado AGPsglass Colombia.</p>
                <p>developed by: ING. Juan Martinez</p>
            </div>
            </body>
            </html>
            """
        if not alerta_encontrada:
            mensaje = f"""
            <html><head><style>
            body {{
                font-family: Arial, sans-serif;
                background-color: #f2f2f2;
                padding: 20px;
            }}
            .container {{
                background-color: #fff;
                border-radius: 10px;
                padding: 20px;
            }}
            h1 {{
                color: #333;
            }}
            .alert {{
                color: #ff0000;
                font-weight: bold;
            }}
            </style></head>
            <body>
            <div class="container">
                <h1>Alertas de Curvatura SALH de Curvado APP Liberación Hornos - AGP sglass</h1>
                <p class="alert"> Alertas registradas por fuera del estandar. </p>
                <p> Hora:{ahora} </p>
                <p>✅ No se encontraron alertas de curvatura del dia anterior.</p>
                <p>Esto es un correo enviado automáticamente, atentamente equipo de Curvado AGPsglass Colombia.</p>
                <p>developed by: Juan Martinez</p>
            </div></body></html>
            """
        
        remitente = "pcplanta@agpglass.com"
        password = "AGPglass2021"
        destinatario = ['dbareno@agpglass.com',
                        'jcmartinez@agpglass.com', 'lcantillo@agpglass.com',
                         'iguerra@agpglass.com', 'jubojaca@agpglass.com', 
                         'ltovar@agpglass.com', 'mcastiblanco@agpglass.com',
                           'ebejarano@agpglass.com', 'eriano@agpglass.com',
                           'wrubio@agpglass.com', "jtellez@agpglass.com", "bcastro@agpglass.com"]
        email = EmailMessage()
        email["From"] = remitente
        email["To"] = ", ".join(destinatario)
        email["Subject"] = f"Alertas Curvatura SALH - BCurvado"
        email.add_alternative(mensaje, subtype='html')
        
        try:
            smtp = smtplib.SMTP("smtp-mail.outlook.com", port=587)
            smtp.starttls()
            smtp.login(remitente, password)
            smtp.sendmail(remitente, destinatario, email.as_string())
            smtp.quit()
            print("Reporte Enviado con éxito..")
        except Exception as e:
            print(f"Error enviando correo: {e}")

    def df_a_texto_personalizado(self, df, lbl_msj, etiqueta='Pieza'):
        
        cantidad = len(df)
        texto = f"Piezas con curvaturaFT de estandar {lbl_msj} Total ({cantidad}): \n\n\n"
        for i, row in df.iterrows():
            etiqueta_actual = etiqueta  # por defecto "Pieza"
            texto += f"{etiqueta_actual} {i+1}:\n"
            for col in df.columns:
                texto += f"{col}: {row[col]}\n"
            texto += "\n"+('-'*10)+'\n'  # salto entre piezas

        return texto

    def obtener_df(self):
        query = """SELECT * 
                    FROM 
                        AppLiberacionSalidaHornos_Registro
                    WHERE 
                        FechaRegistro >= DATEADD(HOUR, -24, GETDATE()) 
                    ORDER BY 
                        FechaRegistro DESC
                """
        df = SqlUtilities.get_database_col(query)
        return df

    def validar_registros(self, df):        
        df = self.obtener_df()
        df = df[df['Estado']=='Aprobado']
        curv_columns = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T']
        minmaxdata = 'max'
        curv_columns_pbs_pos = ['A', 'E', 'F', 'G', 'H', 'I', 'Q', 'R', 'S', 'T']

        piezas_alerta = []
        alerta_encontrada = False

        for idx, row in df.iterrows():
            try:
                if row['Pieza'] in ['0', '9']:
                    if (row[curv_columns_pbs_pos] > 2.5).any():
                        print(f"\nFila {idx}: fuera de estándar PBS/POS")
                        # print(row.to_frame())  # muestra toda la fila como DataFrame
                        piezas_alerta.append(row)
                        alerta_encontrada = True
                else:
                    if (row[curv_columns] > 2).any():
                        print(f"\nFila {idx}: fuera de estándar")
                        # print(row.to_frame().T)  # muestra toda la fila como DataFrame
                        piezas_alerta.append(row)
                        alerta_encontrada = True

            except Exception as e:
                print(f"\n⚠️ Error evaluando fila {idx}: {e}")
                print(row.to_frame().T)  # muestra también en caso de error
    
        return piezas_alerta, alerta_encontrada
    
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
    

    def generar_alerta_agrupada_mongo(self, alerta):
            """
            Se encarga de unificar la alerta para crear solo un id en mongo
            """
            if not alerta.empty:
                self_mongo = MongoConnector()
                coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

                if alerta.empty:
                    return None

                #Formatea ordenes para envio de alerta
                ordenes_list = alerta["OP"].dropna().unique().astype(str).tolist()
                ordenes_string = ", ".join(sorted(ordenes_list))

                # construye el documento de alerta
                dict_alerta_perdida_datos = {
                    "Sector": "Salida Hornos",
                    "Variable": "GAP",
                    "Anomalia": "Curvatura fuera de tolerancia",
                    "Descripcion": f"Orden/es {ordenes_string} con curvatura fuera de tolerancia",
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
                                                ('Salida Hornos',
                                                'GAP',
                                                'Curvatura fuera de tolerancia',
                                                'Descripcion: Orden/es {ordenes_string} con curvatura fuera de tolerancia',
                                                'Activa',
                                                0,
                                                '{fecha_str}',
                                                NULL,
                                                '{last_mongo_id}')
                                        """
                SqlUtilities.insert_database_sf(query_insert_alerta)
            else:
                pass


    @log_manager.log_errors(sector='Alerta Curvaturas')
    def ejecutar(self):
        print("[INFO] Ejecutando Alerta de Curvaturas SALH")
        print("[INFO] Obteniendo datos")
        df = self.obtener_df()
        print("[INFO] Detectando alertas")
        piezas_alerta, alerta_encontrada = self.validar_registros(df)

        if alerta_encontrada:
            print("[INFO] Alerta detectada")
            df_fuera_estandar = pd.DataFrame(piezas_alerta)
            df_fuera_estandar.drop(columns=['Estado', 'ID', 'BombaArriba', 
                                            'BombaAbajo', 'BombaA', 'BombaBCentral', 
                                            'BombaC', 'BombaDCentral', 'NumHerramental'], 
                                            inplace=True, errors='ignore')
            df_fuera_estandar = df_fuera_estandar.sort_values(
                by=['FechaRegistro', 'Pieza'], 
                ascending=[False, False],
            )
            df_fuera_estandar = df_fuera_estandar.fillna('')  #reemplaza NaN por string vacío
            print("[INFO] Generando alerta en MongoDB y SQL")
            #self.generar_alerta_agrupada_mongo(df_fuera_estandar)
            print("[INFO] Enviando reporte por correo y whatsapp")
            self.enviar_reporte(df_fuera_estandar, alerta_encontrada)

            df_str = self.df_a_texto_personalizado(df_fuera_estandar, lbl_msj='SALH')
            bot = BotWhatsapp(grupo="Gestión Hornos")
            bot.enviar_mensaje(df_str)

        """if not alerta_encontrada:
            print("[INFO] No se encontraron alertas")
            df = pd.DataFrame()
            self.enviar_reporte(df, alerta_encontrada)"""

        # # Reemplazar valores > 10 con NaN
        # df[curv_columns] = df[curv_columns].where(df[curv_columns] <= 8, np.nan)
        # df[f'{minmaxdata}_curvs'] = df[curv_columns].max(axis=1)

        # datos_psi_MC = df[[f'{minmaxdata}_curvs', 'FechaRegistro']].copy().dropna()
