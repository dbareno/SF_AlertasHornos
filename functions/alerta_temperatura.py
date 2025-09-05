from functions.sql_utilities import SqlUtilities
from functions.mongo_connector import MongoConnector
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
        self.carpeta_diagramas = r'C:\Users\dibareno\AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - Documentos\General\Reporte actividades\HORNOS'
    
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
    
    def obtener_timestamp_turno_actual(self):
        ahora = datetime.now()  # Asume tz local (Colombia)
        dia_semana = ahora.weekday()  # 0=Lunes ... 6=Domingo

        if dia_semana == 0 and ahora.hour >= 21:
            inicio_turno = ahora.replace(hour=21, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=8)
        elif dia_semana in [1, 2, 3, 4, 5] and ahora.hour >= 20:
            inicio_turno = ahora.replace(hour=20, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=9)
        elif dia_semana == 0 and ahora >= ahora.replace(hour=5) and ahora < ahora.replace(hour=13):
            inicio_turno = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=8)
        elif dia_semana in [1, 2, 3, 4] and ahora >= ahora.replace(hour=5) and ahora < ahora.replace(hour=12, minute=30):
            inicio_turno = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=7.5)
        elif dia_semana == 5 and ahora >= ahora.replace(hour=5) and ahora < ahora.replace(hour=11):
            inicio_turno = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=6)
        elif dia_semana == 0 and ahora >= ahora.replace(hour=13) and ahora < ahora.replace(hour=21):
            inicio_turno = ahora.replace(hour=13, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=8)
        elif dia_semana in [1, 2, 3, 4] and ahora >= ahora.replace(hour=12, minute=30) and ahora < ahora.replace(hour=20):
            inicio_turno = ahora.replace(hour=12, minute=30, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=7.5)
        elif dia_semana == 5 and ahora >= ahora.replace(hour=11) and ahora < ahora.replace(hour=17):
            inicio_turno = ahora.replace(hour=11, minute=0, second=0, microsecond=0)
            fin_turno = inicio_turno + timedelta(hours=6)
        elif ahora.hour < 5:
            ayer = ahora - timedelta(days=1)
            if ayer.weekday() in [1, 2, 3, 4, 5]:
                inicio_turno = ayer.replace(hour=20, minute=0, second=0, microsecond=0)
                fin_turno = inicio_turno + timedelta(hours=9)
            elif ayer.weekday() == 0:
                inicio_turno = ayer.replace(hour=21, minute=0, second=0, microsecond=0)
                fin_turno = inicio_turno + timedelta(hours=8)
            else:
                return None, None, ahora
        else:
            return None, None, ahora

        print(f"[INFO] Turno actual: {inicio_turno} a {fin_turno}")
        return inicio_turno, fin_turno, ahora


    def resolver_ventana_tiempo(self, modo: str = "delta", delta_minutos: int = 420):
        """
        Devuelve (start_time_str, end_time_str) según el modo:
        - 'delta': usa ahora y ahora-delta_minutos
        - 'turno': usa inicio y fin del turno actual (end_time = ahora)
        """
        fmt = "%Y-%m-%d %H:%M:%S"
        ahora = datetime.now()

        if modo.lower() == "turno":
            ini, fin, ahora_ref = self.obtener_timestamp_turno_actual()
            if ini is None or fin is None:
                # Fallback seguro: usa delta si no pudo resolver el turno
                print("[WARN] No se pudo resolver turno actual. Usando modo 'delta' como respaldo.")
                start_time = ahora - timedelta(minutes=delta_minutos)
                end_time = ahora
            else:
                # Para análisis online: inicio = inicio de turno, fin = ahora (ventana parcial del turno)
                start_time = ini
                end_time = ahora_ref
        else:
            # Modo 'delta' por defecto
            start_time = ahora - timedelta(minutes=delta_minutos)
            end_time = ahora

        return start_time.strftime(fmt), end_time.strftime(fmt)

    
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
    
    def detectar_desviaciones_setpoint(self, df, 
                                    tolerancia=15,
                                    step_jump_min=3,     # salto para considerar "abrupto" (°C)
                                    stab_min=10,          # ventana de estabilización (min)
                                    min_out_minutes=5):   # minutos consecutivos fuera de rango para alertar (si no hay salto)
        """
        Reglas:
        - Tras un salto de SP (|ΔSP| >= step_jump_min): ventana de estabilización 'stab_min'.
            Luego, cada punto fuera de ±tolerancia es alerta (sin exigir permanencia).
        - Si no hay salto reciente: se exige estar >= min_out_minutes fuera de ±tolerancia; a partir de ahí,
            cada punto consecutivo fuera de rango es alerta.
        """
        desviaciones = []

        # 1) Normalizar nombres: <prefijo>_Temperatura<Control|Setpoint>
        extra = df['tabla'].str.extract(r'^(?P<prefijo>.+)_Temperatura(?P<tipo>Control|Setpoint)$', expand=True)
        df_ext = df.copy()
        df_ext[['prefijo','tipo']] = extra[['prefijo','tipo']]
        df_ext = df_ext.dropna(subset=['prefijo','tipo'])

        # 2) Prefijos con ambas señales
        tabla_presencia = df_ext.groupby(['prefijo','tipo']).size().unstack(fill_value=0)
        prefijos_validos = tabla_presencia[
            (tabla_presencia.get('Control',0) > 0) & (tabla_presencia.get('Setpoint',0) > 0)
        ].index

        for prefijo in prefijos_validos:
            datos_control = df_ext[(df_ext['prefijo']==prefijo) & (df_ext['tipo']=='Control')].copy()
            datos_setpoint = df_ext[(df_ext['prefijo']==prefijo) & (df_ext['tipo']=='Setpoint')].copy()
            if datos_control.empty or datos_setpoint.empty:
                continue

            # Tiempos y filtro de arranque
            datos_control['TIEMPO']  = pd.to_datetime(datos_control['TIEMPO'])
            datos_setpoint['TIEMPO'] = pd.to_datetime(datos_setpoint['TIEMPO'])
            datos_control = datos_control[datos_control['DATO'] > 150]
            #datos_setpoint = datos_setpoint[datos_setpoint['DATO'] > 150]
            if datos_control.empty or datos_setpoint.empty:
                continue

            # 3) Alinear SP a tiempos de Control
            merged = pd.merge_asof(
                datos_control.sort_values('TIEMPO'),
                datos_setpoint[['TIEMPO','DATO']].sort_values('TIEMPO'),
                on='TIEMPO',
                suffixes=('_control','_setpoint'),
                direction='nearest'
            ).rename(columns={'DATO_control':'DATO_control', 'DATO_setpoint':'DATO_setpoint'})

            merged = merged.sort_values('TIEMPO').reset_index(drop=True)

            # 4) Límites / fuera de rango
            merged['limite_superior'] = merged['DATO_setpoint'] + tolerancia
            merged['limite_inferior'] = merged['DATO_setpoint'] - tolerancia
            merged['desviacion'] = merged['DATO_control'] - merged['DATO_setpoint']
            outside = (merged['DATO_control'] > merged['limite_superior']) | (merged['DATO_control'] < merged['limite_inferior'])

            # 5) Detectar saltos de SP y construir ventana de estabilización
            dSP = merged['DATO_setpoint'].diff().fillna(0)
            is_step = dSP.abs() >= step_jump_min
            last_step_time = merged['TIEMPO'].where(is_step).ffill()                 # NaT si nunca ha habido salto
            stab_until = last_step_time + pd.Timedelta(minutes=stab_min)             # NaT si no hay salto
            in_stab = merged['TIEMPO'] <= stab_until                                 # False si stab_until es NaT

            # Regímenes:
            # A) Post-estabilización tras salto: alerta inmediata por cada punto fuera de rango
            post_stab_after_step = (~in_stab) & last_step_time.notna()

            # B) Sin salto reciente (ni en estabilización): aplicar "≥ min_out_minutes consecutivos"
            no_recent_step = (~post_stab_after_step) & (~in_stab)

            # 6A) Alertas inmediatas post-estabilización (por cada punto fuera de rango)
            alert_A = outside & post_stab_after_step

            # 6B) Alertas con permanencia (≥ min_out_minutes) cuando no hay salto reciente
            merged['cand_B'] = outside & no_recent_step
            merged['dt_min'] = merged['TIEMPO'].diff().dt.total_seconds().div(60).fillna(0)

            run_start = merged['cand_B'] & ~merged['cand_B'].shift(fill_value=False)
            merged['run_id'] = np.nan
            merged.loc[run_start, 'run_id'] = np.arange(run_start.sum())
            merged['run_id'] = merged['run_id'].ffill()
            merged.loc[~merged['cand_B'], 'run_id'] = np.nan

            merged['run_dur'] = np.where(merged['cand_B'], merged['dt_min'], 0.0)
            merged['run_dur_cum'] = merged.groupby('run_id')['run_dur'].cumsum()

            alert_B = merged['cand_B'] & (merged['run_dur_cum'] >= min_out_minutes)

            # 7) Combinar alertas
            alert_mask = alert_A | alert_B
            fuera = merged.loc[alert_mask].copy()
            if fuera.empty:
                continue

            fuera['señal_control']  = f"{prefijo}_TemperaturaControl"
            fuera['señal_setpoint'] = f"{prefijo}_TemperaturaSetpoint"
            fuera['tipo_alerta'] = np.where(
                fuera['DATO_control'] > fuera['limite_superior'], 'SUPERIOR', 'INFERIOR'
            )

            desviaciones.append(fuera[['TIEMPO','DATO_control','DATO_setpoint','limite_superior',
                                    'limite_inferior','desviacion','señal_control','señal_setpoint','tipo_alerta']])

        return pd.concat(desviaciones, ignore_index=True) if desviaciones else pd.DataFrame(
            columns=['TIEMPO','DATO_control','DATO_setpoint','limite_superior','limite_inferior',
                    'desviacion','señal_control','señal_setpoint','tipo_alerta']
        )

    
    def plotear_alertas_desviaciones(self, ax, desviaciones_df, tiempo_control, datos_control, señal_control):
        """
        Añade las alertas de desviación al gráfico existente
        
        :param ax: Eje del matplotlib
        :param desviaciones_df: DataFrame con las desviaciones
        :param tiempo_control: Serie de tiempo de la señal de control
        :param datos_control: Valores de la señal de control
        :param señal_control: Nombre de la señal de control
        """
        self.archivo_imagen = os.path.join(self.carpeta_diagramas, f"H2.png")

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
        desviaciones = self.detectar_desviaciones_setpoint(
            df,
            tolerancia=15,
            step_jump_min=10,
            stab_min=10,
            min_out_minutes=5
        )

        # Agrupar episodios (gap ≤ 5 min)
        alertas_agrupadas = self.agrupar_alertas_desviacion(desviaciones, max_gap_min=5)
        self.df_alertas_agrupadas = alertas_agrupadas  # disponible para ejecutar()
        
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
        plt.savefig(self.archivo_imagen)
        plt.close()
        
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

    def agrupar_alertas_desviacion(self, desviaciones_df: pd.DataFrame, max_gap_min: int = 5) -> pd.DataFrame:
        """
        Agrupa puntos de alerta consecutivos por cabina y tipo (SUPERIOR/INFERIOR) en episodios
        si la separación entre tiempos consecutivos no supera `max_gap_min`.

        Retorna un DataFrame con columnas:
        ['señal_control','tipo_alerta','ZONA','t_inicio','t_fin','duracion_min',
        'n_puntos','desviacion_max','desviacion_prom','setpoint_prom',
        'control_max','control_min']
        """
        if desviaciones_df is None or desviaciones_df.empty:
            cols = ['señal_control','tipo_alerta','ZONA','t_inicio','t_fin','duracion_min',
                    'n_puntos','desviacion_max','desviacion_prom','setpoint_prom','control_max','control_min']
            return pd.DataFrame(columns=cols)

        df = desviaciones_df.copy()
        df['TIEMPO'] = pd.to_datetime(df['TIEMPO'])
        df = df.sort_values(['señal_control', 'tipo_alerta', 'TIEMPO']).reset_index(drop=True)

        episodios = []
        for (senial, tipo), g in df.groupby(['señal_control', 'tipo_alerta'], sort=False):
            g = g.sort_values('TIEMPO').reset_index(drop=True)

            # Corte de episodios: gap > max_gap_min inicia episodio nuevo
            gap = g['TIEMPO'].diff().gt(pd.Timedelta(minutes=max_gap_min)).fillna(True)
            g['episodio_id'] = gap.cumsum()

            for eid, h in g.groupby('episodio_id', sort=False):
                if h.empty:
                    continue

                t0 = h['TIEMPO'].iloc[0]
                t1 = h['TIEMPO'].iloc[-1]
                # Estimar cadencia (para sumar "ancho" del último punto)
                diffs = h['TIEMPO'].diff().dropna()
                cad_min = (diffs.dt.total_seconds().median() / 60.0) if not diffs.empty else 0.0

                dur_min = max((t1 - t0).total_seconds() / 60.0 + cad_min, cad_min)
                zona_match = re.search(r'(Zona\d+|Techo)', senial)
                zona = zona_match.group(1) if zona_match else 'ZonaDesconocida'

                episodio = {
                    'señal_control': senial,
                    'tipo_alerta': tipo,
                    'ZONA': zona,
                    't_inicio': t0,
                    't_fin': t1,
                    'duracion_min': round(dur_min, 1),
                    'n_puntos': int(len(h)),
                    'desviacion_max': float(h['desviacion'].abs().max()),
                    'desviacion_prom': float(h['desviacion'].mean()),
                    'setpoint_prom': float(h['DATO_setpoint'].mean()),
                    'control_max': float(h['DATO_control'].max()),
                    'control_min': float(h['DATO_control'].min()),
                }
                episodios.append(episodio)

        res = pd.DataFrame(episodios)
        return res.sort_values(['señal_control', 't_inicio']).reset_index(drop=True)

    def _sql_escape(self, s):
        return str(s).replace("'", "''") if s is not None else ""

    def generar_alertas_desviacion_mongo_sql(
        self,
        df_agrupada: pd.DataFrame,
        horno: str,
    ):
        """
        Inserta UNA alerta por episodio agrupado en:
        - MongoDB (colección mongo_collection_name)
        - SQL (tabla SF_AlertasProceso_Activas), enlazando con el MongoID.
        """
        if df_agrupada is None or df_agrupada.empty:
            print("[INFO] No hay episodios de desviación para reportar")
            return

        self_mongo = MongoConnector()
        coleccion_alerta = self_mongo.db["AlertasSalidaHornos"]

        for _, r in df_agrupada.iterrows():
            t0 = r['t_inicio']
            t1 = r['t_fin']
            zona = r['ZONA']
            senial = r['señal_control']
            tipo = r['tipo_alerta']  # 'SUPERIOR' | 'INFERIOR'
            desv_prom = round(r['desviacion_prom'], 1)
            desc = (
                f"({senial})"
                f" - Desde {t0:%Y-%m-%d %H:%M:%S} hasta {t1:%Y-%m-%d %H:%M:%S} - "
                f"({r['duracion_min']:.1f} min) - Promedio: {desv_prom} de tipo {tipo}"
            )

            # Documento para Mongo
            doc = {
                "Sector": "H2", #f"{horno}"
                "Variable": "Temperatura",
                "Anomalia": f"Desviacion de temperatura",
                "Descripcion": f"{desc}",
                "Estado": "Activa",
                "Atendida": False,
                "FechaCreacion": datetime.now(),
                "FechaCierre": None
            }
            
            # Insert Mongo
            self_mongo.insert_single_document(doc, coleccion_alerta)


            # Insert SQL 
            #para cualquier horno {self._sql_escape(horno)} 
            #[tener cuidado con el flujo de excepciones de la alertas powerautomate de smartfactory]
            last_mongo_id = self.obtener_id_mongo_alerta()
            fecha_str = t1.strftime("%Y-%m-%d %H:%M:%S")
            q = f"""
                INSERT INTO SF_AlertasProceso_Activas
                    (Sector, Variable, Anomalia, Descripcion, Estado, Atendida, FechaCreacion, FechaCierre, MongoID)
                VALUES
                    ('H2',
                    'Temperatura',
                    '{self._sql_escape(f"Desviación de temperatura")}',
                    '{self._sql_escape(desc)}',
                    'Activa',
                    0,
                    '{fecha_str}',
                    NULL,
                    '{last_mongo_id}')
            """
            SqlUtilities.insert_database_sf(q)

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
    
    def ejecutar(self, modo_tiempo: str = 'delta', delta_minutos: int = 420):
        """
        Ejecuta el análisis:
        - modo_tiempo = 'delta' (por defecto): usa 'delta_minutos' hacia atrás desde ahora
        - modo_tiempo = 'turno': usa el inicio del turno actual y fin = ahora
        """
        # 1) Resolver ventana
        fecha_inicio, fecha_actual = self.resolver_ventana_tiempo(modo=modo_tiempo, delta_minutos=delta_minutos)
        print(f"[INFO] Ventana seleccionada → {modo_tiempo.upper()}: {fecha_inicio} → {fecha_actual}")

        # 2) Opción A: correr un horno directo y (opcional) guardar anomalías
        horno_unico = '01-HCV002'
        ciclos, fig, horno_ret, desviaciones, reporte = self.analizar_ciclos(fecha_inicio, fecha_actual, horno_unico)
        # self.guardar_anomalias(desviaciones, horno_unico)

        # 3) Opción B (comentada): ejemplo batch con procesar_hornos
        """
        input_df = pd.DataFrame([{
            'HORNO': '01-HCS03',
            'DateFormat': fecha_inicio,   # Debe tener el formato '%Y-%m-%d %H:%M:%S'
            'TXT_MATERIAL': 'N/A',
            'ORDEN': 'N/A'
        }])

        results_df, figura = self.procesar_hornos(
            input_df=input_df,
            hours_plus_start_time=1,
            output_dir="resultados_matrizCurvado",
            save_results=True,
            save_anomalies=True
        )
        """
        if hasattr(self, 'df_alertas_agrupadas') and self.df_alertas_agrupadas is not None and not self.df_alertas_agrupadas.empty:
            print(f"[INFO] Subiendo {len(self.df_alertas_agrupadas)} episodios agrupados (Mongo + SQL)...")
            self.generar_alertas_desviacion_mongo_sql(self.df_alertas_agrupadas, horno_ret)
        else:
            print("[INFO] No hay alertas agrupadas para reportar (Mongo/SQL)")

        print("[INFO] Ejecución finalizada")


