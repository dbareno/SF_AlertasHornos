from functions.sql_utilities import SqlUtilities
from queries_VW_Sensores import queries_tab
from sqlalchemy import create_engine, URL
from datetime import datetime, timedelta
from scipy.signal import find_peaks
from dotenv import dotenv_values
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
import os
import re


class CicloTermicoAlertas:
    CMAP = 'tab10'  # Colormap para gráficos
    
    def __init__(self, filtro_cabinas = None):
        """
        Inicializa el analizador con las credenciales de la base de datos.
        
        :param cred_path: Ruta al archivo .env con las credenciales
        """
        self.cred = r'data_loader\mantenimiento.env'
        self.cred = dotenv_values(self.cred)
        self.filtro_cabinas = filtro_cabinas
        if not self.cred:
            raise ValueError("No se pudo cargar el archivo de credenciales")
    
    def conexion_sql(self, query):
        """Conexión segura a SQL Server usando SQLAlchemy"""
        connection_url = URL.create(
            "mssql+pyodbc",
            username=self.cred['MTTO_USER'],
            password=self.cred['MTTO_PASSWORD'],
            host=self.cred['MTTO_SERVER'],
            database=self.cred['MTTO_DB'],
            query={"driver": self.cred['MTTO_DRIVER'], "TrustServerCertificate": "yes"}
        )
        return pd.read_sql(query, create_engine(connection_url))
    
    def obtener_datos_sensores(self, start_time, end_time, horno):
        """Obtiene y preprocesa datos de sensores"""
        print("[INFO] Obteniendo datos de sensores...")
        query = queries_tab(start_time, end_time, horno)
        df = self.conexion_sql(query)
        df = df.replace(0, np.nan)
        # Interpolar solo columnas numericas
        df = df.infer_objects(copy=False)
        numeric_cols = df.select_dtypes(include=['number']).columns
        df[numeric_cols] = df[numeric_cols].interpolate(method='linear')
        print("[DEBUG]", len(df), "registros obtenidos")
        return df
    
    @staticmethod
    def detectar_picos(signal):
        """Detecta picos mínimos y máximos en una señal"""
        print("[INFO] Detectando picos en la señal")
        min_peaks, _ = find_peaks(-signal, distance=70, prominence=10)
        max_peaks, _ = find_peaks(signal, distance=70, prominence=10)
        print(f"[DEBUG] Picos mínimos detectados: {len(min_peaks)}, Picos máximos detectados: {len(max_peaks)}")
        return min_peaks, max_peaks
    
    @staticmethod
    def procesar_picos(df, min_peaks, max_peaks):
        """Procesa y combina los picos detectados con cálculos de tiempo y gradiente"""
        # Crear DataFrame combinado de picos
        print("[INFO] Procesando picos detectados")
        picos = pd.DataFrame({
            'Time': np.concatenate([df.iloc[min_peaks]['TIEMPO'].values,
                                   df.iloc[max_peaks]['TIEMPO'].values]),
            'Valor_Pico': np.concatenate([df.iloc[min_peaks]['DATO'].values,
                                        df.iloc[max_peaks]['DATO'].values]),
            'Tipo': ['Min']*len(min_peaks) + ['Max']*len(max_peaks)
        }).sort_values('Time').reset_index(drop=True)
        
        # Eliminar picos consecutivos del mismo tipo
        picos = picos[picos['Tipo'] != picos['Tipo'].shift()]
        
        # Calcular métricas temporales
        picos['Time'] = pd.to_datetime(picos['Time'])
        picos['Delta_Tiempo'] = picos['Time'].diff().dt.total_seconds()/60  # en minutos
        picos['Delta_Temperatura'] = picos['Valor_Pico'].diff()
        picos['Gradiente'] = (picos['Delta_Temperatura'] / picos['Delta_Tiempo']).round(2)
        picos['Hora'] = picos['Time'].dt.strftime('%H:%M')
        print(f"[DEBUG] Total picos procesados: {len(picos)}")
        return picos
    
    @staticmethod
    def configurar_grafico(horno):
        """Configura el gráfico base"""
        print("[INFO] Configurando gráfico")
        fig, ax = plt.subplots(figsize=(12, 8))
        ax.set_title(f'Análisis de Ciclos Térmicos - {horno}', fontsize=14)
        ax.set_xlabel('Tiempo', fontsize=12)
        ax.set_ylabel('Temperatura (°C)', fontsize=12)
        ax.grid(True, linestyle='--', alpha=0.7)
        return fig, ax
    
    def detectar_desviaciones_setpoint(self, df, tolerancia=15):
        """
        Detecta cuando las señales de Control se salen del rango de tolerancia respecto al Setpoint.
        Empareja EXACTAMENTE <prefijo>_TemperaturaControl con <prefijo>_TemperaturaSetpoint.
        """
        desviaciones = []

        # Extraer prefijo y tipo a partir de 'tabla'
        extra = df['tabla'].str.extract(r'^(?P<prefijo>.+)_Temperatura(?P<tipo>Control|Setpoint)$', expand=True)
        df_ext = df.copy()
        df_ext[['prefijo','tipo']] = extra[['prefijo','tipo']]

        # Quedarnos solo con filas que cumplen el patrón esperado
        df_ext = df_ext.dropna(subset=['prefijo','tipo'])

        # Prefijos que tienen ambas series (Control y Setpoint)
        prefijos_validos = (
            df_ext.groupby(['prefijo','tipo']).size()
                .unstack(fill_value=0)
        )
        prefijos_validos = prefijos_validos[(prefijos_validos.get('Control',0)>0) & (prefijos_validos.get('Setpoint',0)>0)].index

        for prefijo in prefijos_validos:
            datos_control = df_ext[(df_ext['prefijo']==prefijo) & (df_ext['tipo']=='Control')].copy()
            datos_setpoint = df_ext[(df_ext['prefijo']==prefijo) & (df_ext['tipo']=='Setpoint')].copy()

            if datos_control.empty or datos_setpoint.empty:
                continue

            # Tiempos a datetime
            datos_control['TIEMPO'] = pd.to_datetime(datos_control['TIEMPO'])
            datos_setpoint['TIEMPO'] = pd.to_datetime(datos_setpoint['TIEMPO'])

            # Filtro de arranque / baja T (opcional, ya lo usabas)
            datos_control = datos_control[datos_control['DATO'] > 150]
            datos_setpoint = datos_setpoint[datos_setpoint['DATO'] > 150]
            if datos_control.empty or datos_setpoint.empty:
                continue

            # Merge asof 1:1 en tiempos de control
            merged = pd.merge_asof(
                datos_control.sort_values('TIEMPO'),
                datos_setpoint[['TIEMPO','DATO']].sort_values('TIEMPO'),
                on='TIEMPO',
                suffixes=('_control','_setpoint'),
                direction='nearest'
            )

            # Cálculo de límites y desviaciones
            merged['limite_superior'] = merged['DATO_setpoint'] + tolerancia
            merged['limite_inferior'] = merged['DATO_setpoint'] - tolerancia
            merged['desviacion'] = merged['DATO_control'] - merged['DATO_setpoint']

            fuera = merged[
                (merged['DATO_control'] > merged['limite_superior']) |
                (merged['DATO_control'] < merged['limite_inferior'])
            ].copy()

            if not fuera.empty:
                fuera['señal_control']  = f"{prefijo}_TemperaturaControl"
                fuera['señal_setpoint'] = f"{prefijo}_TemperaturaSetpoint"
                fuera['tipo_alerta'] = np.where(
                    fuera['DATO_control'] > fuera['limite_superior'], 'SUPERIOR', 'INFERIOR'
                )
                desviaciones.append(fuera)

        return pd.concat(desviaciones, ignore_index=True) if desviaciones else pd.DataFrame()
    
    def plotear_alertas_desviaciones(self, ax, desviaciones_df, tiempo_control, datos_control, señal_control):
        """
        Añade las alertas de desviación al gráfico existente
        
        :param ax: Eje del matplotlib
        :param desviaciones_df: DataFrame con las desviaciones
        :param tiempo_control: Serie de tiempo de la señal de control
        :param datos_control: Valores de la señal de control
        :param señal_control: Nombre de la señal de control
        """
        if desviaciones_df.empty:
            return
        
        # Filtrar desviaciones para esta señal específica
        alertas_señal = desviaciones_df[desviaciones_df['señal_control'] == señal_control]
        
        if alertas_señal.empty:
            return
        
        # Plotear puntos de alerta
        alertas_superiores = alertas_señal[alertas_señal['tipo_alerta'] == 'SUPERIOR']
        alertas_inferiores = alertas_señal[alertas_señal['tipo_alerta'] == 'INFERIOR']

        # if not desviaciones_df.empty:
        #     ax.plot(desviaciones_df['TIEMPO'], desviaciones_df['limite_superior'],
        #             color='red', linestyle='--', linewidth=1, alpha=0.5, label='Límite Superior (+15°C)')
        #     ax.plot(desviaciones_df['TIEMPO'], desviaciones_df['limite_inferior'],
        #             color='orange', linestyle='--', linewidth=1, alpha=0.5, label='Límite Inferior (-15°C)')
        
        if not alertas_superiores.empty:
            ax.scatter(alertas_superiores['TIEMPO'], alertas_superiores['DATO_control'], 
                      color='red', marker='^', s=100, alpha=0.8, 
                      label='Alerta Superior (+15°C)', zorder=5)
        
        if not alertas_inferiores.empty:
            ax.scatter(alertas_inferiores['TIEMPO'], alertas_inferiores['DATO_control'], 
                      color='orange', marker='v', s=100, alpha=0.8, 
                      label='Alerta Inferior (-15°C)', zorder=5)
    
    def generar_reporte_desviaciones(self, desviaciones_df):
        """
        Genera un reporte estadístico de las desviaciones encontradas
        :param desviaciones_df: DataFrame con las desviaciones
        :return: (reporte: dict, desviaciones_df: DataFrame)
        """
        # Si no hay desviaciones, devuelve dict vacío y DF vacío
        if desviaciones_df is None or desviaciones_df.empty:
            cols = ['TIEMPO','DATO_control','DATO_setpoint','limite_superior','limite_inferior',
                    'desviacion','señal_control','señal_setpoint','tipo_alerta']
            return {}, pd.DataFrame(columns=cols)

        reporte = {}
        for señal in desviaciones_df['señal_control'].unique():
            datos_señal = desviaciones_df[desviaciones_df['señal_control'] == señal]
            reporte[señal] = {
                'total_desviaciones': len(datos_señal),
                'desviaciones_superiores': len(datos_señal[datos_señal['tipo_alerta'] == 'SUPERIOR']),
                'desviaciones_inferiores': len(datos_señal[datos_señal['tipo_alerta'] == 'INFERIOR']),
                'max_desviacion': datos_señal['desviacion'].abs().max(),
                'duracion_total_desviacion_min': len(datos_señal) * 2,
                'primera_desviacion': datos_señal['TIEMPO'].min(),
                'ultima_desviacion': datos_señal['TIEMPO'].max()
            }

        return reporte, desviaciones_df

    
    def analizar_ciclos(self, start_time, end_time, horno):
        """Función principal de análisis con cálculos completos de ciclos y detección de desviaciones"""
        # Obtener y preparar datos
        df = self.obtener_datos_sensores(start_time, end_time, horno)
        # filtrado para zonas y techo por errores de alertas
        #df = df[df['tabla'].str.contains('Zona|Techo', case=False, na=False)]
        
        # Detectar desviaciones antes de filtrar solo Control
        print("[INFO] Detectando desviaciones de Setpoint")
        desviaciones = self.detectar_desviaciones_setpoint(df)
        
        # print(desviaciones.head(5))
        # Generar reporte de desviaciones
        reporte_desviaciones, desviaciones_df = self.generar_reporte_desviaciones(desviaciones)
        
        # Filtrar solo señales de Control para el análisis de ciclos
        # df_control = df[df['tabla'].str.contains('Control', case=False)]
        # df_sets_limites = df[df['tabla'].str.contains('Setpoint', case=False)]
        df_control = df
        
        df_curv = df_control.copy()
        tiempo_curv = len(df_curv['TIEMPO'].values)
        
        señales = df_control['tabla'].unique()
        señales = pd.Series(señales)
        print("[DEBUG] Señales de Control encontradas:", señales.tolist())
        
        if self.filtro_cabinas is not None:
            # Filtrar señales según las cabinas especificadas
            señales = señales[señales.str.contains(self.filtro_cabinas, case=False)].to_list()
        
        # Configurar gráfico
        fig, ax = self.configurar_grafico(horno)
        colores = plt.colormaps[self.CMAP](range(len(señales)))
        ciclos = {}
        setpoints = []
        
        for idx, señal in enumerate(señales):
            # Procesar señal individual
            grupo = df_control[df_control['tabla'] == señal]
            signal = grupo['DATO'].values
            tiempo = pd.to_datetime(grupo['TIEMPO'])
            
            # Detección y procesamiento de picos
            min_peaks, max_peaks = self.detectar_picos(signal)
            picos = self.procesar_picos(grupo, min_peaks, max_peaks)
            
            # Calcular estadísticas de ciclos
            ciclos_completos = picos[picos['Delta_Tiempo'] > 50]
            ciclos[señal] = {
                'duraciones': ciclos_completos['Delta_Tiempo'].tolist(),
                'gradientes': ciclos_completos['Gradiente'].tolist(),
                'tiempo_curvado': tiempo_curv,
                'max_temp': max(signal),
            }
            # Guardar setpoints para graficar límites después
            if 'setpoint' in señal.lower():
                setpoints.append((tiempo, signal, señal, colores[idx]))

            # Añadir alertas de desviación para esta señal
            self.plotear_alertas_desviaciones(ax, desviaciones, tiempo, signal, señal)

        # Graficar solo señales de control
        for idx, señal in enumerate(señales):
            if 'control' in señal.lower():# or 'setpoint' in señal.lower():
                grupo = df_control[df_control['tabla'] == señal]
                signal = grupo['DATO'].values
                tiempo = pd.to_datetime(grupo['TIEMPO'])
                ax.plot(tiempo, signal, label=f'{señal}', color=colores[idx], linewidth=1.5)

        # Graficar límites de setpoints
        for tiempo, signal, señal, color in setpoints:
            ax.plot(tiempo, signal + 15, label=f'{señal} +15', linestyle='--', color='C6')
            ax.plot(tiempo, signal - 15, label=f'{señal} -15', linestyle='--', color='C4')

                
        # Mostrar reporte de desviaciones en consola
        if reporte_desviaciones and "mensaje" not in reporte_desviaciones:
            print("\n" + "="*50)
            print("REPORTE DE DESVIACIONES DE SETPOINT")
            print("="*50)
            for señal, stats in reporte_desviaciones.items():
                print(f"\n📊 {señal}:")
                print(f"   • Total desviaciones: {stats['total_desviaciones']}")
                print(f"   • Desviaciones superiores: {stats['desviaciones_superiores']}")
                print(f"   • Desviaciones inferiores: {stats['desviaciones_inferiores']}")
                print(f"   • Máxima desviación: {stats['max_desviacion']:.1f}°C")
                print(f"   • Duración aprox: {stats['duracion_total_desviacion_min']:.0f} min")
        else:
            print("\n✅ No se encontraron desviaciones significativas del Setpoint")
        
        # Configuración final del gráfico
        ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.15), ncol=3, fontsize='small')
        
        # Añadir texto informativo en el gráfico
        if not desviaciones.empty:
            total_alertas = len(desviaciones)
            ax.text(0.02, 0.98, f'⚠️ {total_alertas} alertas de desviación detectadas', 
                   transform=ax.transAxes, fontsize=10, verticalalignment='top',
                   bbox=dict(boxstyle='round', facecolor='yellow', alpha=0.8))
        
        plt.tight_layout()
        plt.show()
        
        return ciclos, fig, horno, desviaciones, reporte_desviaciones
    
    @staticmethod
    def format_hours_minutes(minutes):
        """Formatea minutos a horas y minutos"""
        decimal_hours = minutes / 60
        hours = int(decimal_hours)
        remaining_minutes = int((decimal_hours - hours) * 60)
        return f"{hours}h {remaining_minutes}min"
    
    def procesar_hornos(self, input_df, hours_plus_start_time, output_dir="resultados_matrizCurvado",
                    save_results=True, save_anomalies=True):
        """
        Procesa un DataFrame de entrada con hornos y devuelve resultados
        """
        figuras = {}
        figura = None

        os.makedirs(output_dir, exist_ok=True)
        os.makedirs(os.path.join(output_dir, "ciclos_png"), exist_ok=True)
        os.makedirs(os.path.join(output_dir, "reportes_desviaciones"), exist_ok=True)
        
        output_columns = [
            'horno', 'start_time', 'end_time', 
            'señal', 'ciclos_detectados', 'duracion_promedio', 
            'gradiente_promedio', 'max_temperatura', 'tiempo_curvado_min', 'tiempo_curvado_h',
            'TXT_MATERIAL', 'ORDEN', 'total_desviaciones', 'desviaciones_superiores', 'desviaciones_inferiores'
        ]
        results_df = pd.DataFrame(columns=output_columns)
        
        lista_hornos = ['01-HCV002', '01-HCV001', '01-HCV10', '01-HCS01', '01-HCS02', '01-HCS03']
        
        for index, row in input_df.iterrows():
            horno = row['HORNO']
            if horno not in lista_hornos:
                print(f"Saltando horno {horno} - no está en la lista permitida")
                continue

            start_time = row['DateFormat']
            end_time = (datetime.strptime(start_time, '%Y-%m-%d %H:%M:%S') + timedelta(hours=hours_plus_start_time)).strftime('%Y-%m-%d %H:%M:%S')
            vehiculo = row['TXT_MATERIAL']
            orden = row['ORDEN']
            
            print(f"[INFO] Procesando {horno} desde {start_time} hasta {end_time}...")
            
            try:
                # 1) Ejecutar análisis
                ciclos, figura, horno, desviaciones, reporte_desviaciones = self.analizar_ciclos(start_time, end_time, horno)

                # 2) Guardar anomalías detectadas para este horno/ventana
                if save_anomalies:
                    self.guardar_anomalias(desviaciones, horno)

                # 3) Completar matriz de resultados
                for señal, datos in ciclos.items():
                    duracion_prom = np.mean(datos['duraciones']) if datos['duraciones'] else 0
                    gradiente_prom = np.mean(datos['gradientes']) if datos['gradientes'] else 0
                    
                    stats_desviacion = reporte_desviaciones.get(señal, {})
                    total_desv = stats_desviacion.get('total_desviaciones', 0)
                    desv_sup = stats_desviacion.get('desviaciones_superiores', 0)
                    desv_inf = stats_desviacion.get('desviaciones_inferiores', 0)
                    
                    new_row = {
                        'horno': horno,
                        'start_time': start_time,
                        'end_time': end_time,
                        'señal': señal,
                        'ORDEN': orden,
                        'TXT_MATERIAL': vehiculo,
                        'ciclos_detectados': len(datos['duraciones']),
                        'duracion_promedio': round(duracion_prom, 1),
                        'gradiente_promedio': round(gradiente_prom, 2),
                        'tiempo_curvado_min': datos['tiempo_curvado'],
                        'tiempo_curvado_h': self.format_hours_minutes(datos['tiempo_curvado']),
                        'max_temperatura': round(datos['max_temp'], 1),
                        'total_desviaciones': total_desv,
                        'desviaciones_superiores': desv_sup,
                        'desviaciones_inferiores': desv_inf
                    }
                    results_df = pd.concat([results_df, pd.DataFrame([new_row])], ignore_index=True)
                    
            except Exception as e:
                print(f"Error procesando {horno}: {str(e)}")
                continue

        if save_results and not results_df.empty:
            output_path = os.path.join(output_dir, "resultados_ciclos.xlsx")
            results_df.to_excel(output_path, index=False)
            print(f"[INFO] Resultados guardados en: {output_path}")
        
        return results_df, figura

    
    def guardar_anomalias(self, desviaciones_df, horno):
        """
        Guarda las anomalías detectadas en la tabla SQL SF_AnomaliasTemperaturaHornos_Activas
        con HORNO y ZONA
        """
        if desviaciones_df is None or desviaciones_df.empty:
            print("[INFO] No hay anomalías para guardar en la base de datos ✅")
            return
        print("[INFO] Guardando anomalías en la base de datos")   
        # Seleccionamos columnas
        registros = desviaciones_df[['TIEMPO', 'DATO_control', 'señal_control']].copy()
        registros['HORNO'] = horno
        registros['ZONA'] = registros['señal_control'].str.extract(r'(Zona\d+|Techo)', expand=False)
        registros['ZONA'] = registros['ZONA'].fillna('ZonaDesconocida')
        registros['TIEMPO'] = pd.to_datetime(registros['TIEMPO'])

        for _, row in registros.iterrows():
            # tomar valores de la fila
            horno = row['HORNO']
            zona = row['ZONA']
            fecha = row['TIEMPO'].strftime("%Y-%m-%d %H:%M:%S")  # formato SQL válido
            dato = row['DATO_control']

            query = f"""
                INSERT INTO SF_AnomaliasTemperaturaHornos_Activas (HORNO, ZONA, FECHA, DATO, ATENDIDA)
                VALUES ('{horno}', '{zona}', '{fecha}', {dato}, 0);
            """
            SqlUtilities.insert_database_sf(query)

        print(f"[INFO] {len(registros)} anomalías guardadas en la base de datos ✅")

    
    def ejecutar(self):
        """
        Ejecuta el análisis: primero un horno directo,
        luego el batch con procesar_hornos (que además guarda anomalías).
        """
        fmt = "%Y-%m-%d %H:%M:%S"
        fecha_actual = datetime.now().strftime(fmt)
        fecha_inicio = (datetime.now() - timedelta(minutes=420)).strftime(fmt)

        # --- Opción A: correr un horno directo y guardar sus anomalías ---
        horno_unico = '01-HCV002'
        ciclos, fig, horno_ret, desviaciones, reporte = self.analizar_ciclos(fecha_inicio, fecha_actual, horno_unico)
        # guardar anomalías del llamado directo (analizar_ciclos NO las guarda por sí solo)
        #self.guardar_anomalias(desviaciones, horno_unico)

        """#Opción B: correr varios hornos con procesar_hornos ---
        #Construye el input_df con el/los hornos y la hora de inicio exacta en 'DateFormat'
        input_df = pd.DataFrame([
            {
                'HORNO': '01-HCS03',
                'DateFormat': fecha_inicio,        # debe ser '%Y-%m-%d %H:%M:%S'
                'TXT_MATERIAL': 'N/A',
                'ORDEN': 'N/A'
            },
            # Agrega más hornos si quieres procesar varios
            # {'HORNO': '01-HCS02', 'DateFormat': fecha_inicio, 'TXT_MATERIAL': 'N/A', 'ORDEN': 'N/A'},
        ])

        #hours_plus_start_time = horas que sumará a DateFormat para definir end_time
        results_df, figura = self.procesar_hornos(
            input_df=input_df,
            hours_plus_start_time=1,
            output_dir="resultados_matrizCurvado",
            save_results=True,
            save_anomalies=True 
        )
        """
        print("[INFO] Ejecución finalizada")

