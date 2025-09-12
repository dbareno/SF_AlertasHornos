import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from scipy.signal import find_peaks
from sqlalchemy import create_engine, URL
from dotenv import dotenv_values
import os
from numpy.polynomial import Polynomial


class CicloTermicoAnalyzer:
    CMAP = 'tab10'  # Colormap para gráficos
    
    def __init__(self, cred_path, filtro_cabinas = None):
        """
        Inicializa el analizador con las credenciales de la base de datos.
        
        :param cred_path: Ruta al archivo .env con las credenciales
        """
        self.cred = dotenv_values(cred_path)
        self.filtro_cabinas = filtro_cabinas
        if not self.cred:
            raise ValueError("No se pudo cargar el archivo de credenciales")
    
    def conexion_sql(self, query):
        """Conexión segura a SQL Server usando SQLAlchemy"""
        connection_url = URL.create(
            "mssql+pyodbc",
            username=self.cred['USER'],
            password=self.cred['PASSWORD'],
            host=self.cred['SERVER'],
            database=self.cred['DB'],
            query={"driver": self.cred['DRIVER'], "TrustServerCertificate": "yes"}
        )
        return pd.read_sql(query, create_engine(connection_url))
    
    def obtener_datos_sensores(self, start_time, end_time, horno):
        """Obtiene y preprocesa datos de sensores"""
        from .queries_VW_Sensores import queries_tab  # evitar problemas de importación circular
        query = queries_tab(start_time, end_time, horno)
        df = self.conexion_sql(query)
        # df = pd.read_excel('datos_sensores.xlsx')
        df = df.replace(0, np.nan)
        # Interpolar solo columnas numericas
        df = df.infer_objects(copy=False)
        numeric_cols = df.select_dtypes(include=['number']).columns
        df[numeric_cols] = df[numeric_cols].interpolate(method='linear')
        # df.to_excel('datos_sensores.xlsx', index=False)  # Guardar datos para depuración
        
        # df = df[df['DATO'] < 20]

        return df
    
    @staticmethod
    def detectar_picos(signal):
        """Detecta picos mínimos y máximos en una señal"""
        min_peaks, _ = find_peaks(-signal, distance=70, prominence=10)
        max_peaks, _ = find_peaks(signal, distance=70, prominence=10)
        return min_peaks, max_peaks
    
    @staticmethod
    def procesar_picos(df, min_peaks, max_peaks):
        """Procesa y combina los picos detectados con cálculos de tiempo y gradiente"""
        # Crear DataFrame combinado de picos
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
        
        return picos
    
    @staticmethod
    def configurar_grafico(horno):
        """Configura el gráfico base"""
        fig, ax = plt.subplots(figsize=(9, 6))
        ax.set_title(f'Análisis de Ciclos Térmicos - {horno}', fontsize=14)
        ax.set_xlabel('Tiempo', fontsize=12)
        ax.set_ylabel('Temperatura (°C)', fontsize=12)
        ax.grid(True, linestyle='--', alpha=0.7)
        return fig, ax
    # 2. AGREGAR método estático después del método procesar_picos (línea ~85)
    @staticmethod
    def calcular_tendencia(tiempo, signal):
        """Calcula la tendencia lineal de una señal"""
        # Convertir tiempo a números para el ajuste
        tiempo_numerico = np.arange(len(signal))
        
        # Filtrar valores válidos (no NaN)
        mask = ~np.isnan(signal)
        if np.sum(mask) < 2:  # Necesitamos al menos 2 puntos
            return 0, 0, 0
        
        tiempo_valido = tiempo_numerico[mask]
        signal_valido = signal[mask]
        
        # Ajuste lineal
        poly = Polynomial.fit(tiempo_valido, signal_valido, 1)
        pendiente = poly.convert().coef[1]  # Coeficiente lineal
        
        # Calcular R²
        y_pred = poly(tiempo_valido)
        ss_res = np.sum((signal_valido - y_pred) ** 2)
        ss_tot = np.sum((signal_valido - np.mean(signal_valido)) ** 2)
        r_squared = 1 - (ss_res / ss_tot) if ss_tot != 0 else 0
        
        # Pendiente por minuto (asumiendo 1 punto por minuto)
        pendiente_por_minuto = pendiente
        
        return pendiente_por_minuto, r_squared, poly

    
    def analizar_ciclos(self, start_time, end_time, horno):
        """Función principal de análisis con cálculos completos de ciclos"""
        # Obtener y preparar datos
        df = self.obtener_datos_sensores(start_time, end_time, horno)
        # df = df[df['tabla'].str.contains('Control', case=False)]
        # df = df[df['tabla'].str.contains('TechoCentro', case=False)]
        
        df_curv = df.copy()
        tiempo_curv = len(df_curv['TIEMPO'].values)
        
        señales = df['tabla'].unique()
        señales = pd.Series(señales)
        print(señales)
        if self.filtro_cabinas is not None:
            # Filtrar señales según las cabinas especificadas
            señales = señales[señales.str.contains(self.filtro_cabinas, case=False)].to_list()
        # print(df_curv)
        # señales = señales[señales.str.contains('PC1|PC2|PC3|PC4|PC5|Curv|zona1|techocentro', case=False)].tolist()  # Filtrar señales relevantes
        # señales = señales[señales.str.contains('E1|E2|E3|E4|Curv|zona1|techocentro', case=False)].tolist()  # Filtrar señales relevantes
        
        # Configurar gráfico
        fig, ax = self.configurar_grafico(horno)
        colores = plt.colormaps[self.CMAP](range(len(señales)))
        ciclos = {}
        
        # for idx, señal in enumerate(señales):
        #     # Procesar señal individual
        #     grupo = df[df['tabla'] == señal]
        #     signal = grupo['DATO'].values
        #     tiempo = pd.to_datetime(grupo['TIEMPO'])
            
        #     # Detección y procesamiento de picos
        #     min_peaks, max_peaks = self.detectar_picos(signal)
        #     picos = self.procesar_picos(grupo, min_peaks, max_peaks)
            
        #     # Calcular estadísticas de ciclos
        #     ciclos_completos = picos[picos['Delta_Tiempo'] > 50]
        #     ciclos[señal] = {
        #         'duraciones': ciclos_completos['Delta_Tiempo'].tolist(),
        #         'gradientes': ciclos_completos['Gradiente'].tolist(),
        #         'tiempo_curvado': tiempo_curv,
        #         'max_temp': max(signal),
        #     }
            
        #     # Plotting
        #     ax.plot(tiempo, signal, label=señal, color=colores[idx], linewidth=1.5)
        # Reemplazar esta sección:
        for idx, señal in enumerate(señales):
            # Procesar señal individual
            grupo = df[df['tabla'] == señal]
            signal = grupo['DATO'].values
            tiempo = pd.to_datetime(grupo['TIEMPO'])
            
            # Detección y procesamiento de picos
            min_peaks, max_peaks = self.detectar_picos(signal)
            picos = self.procesar_picos(grupo, min_peaks, max_peaks)
            
            # Calcular tendencia
            pendiente, r_squared, poly_fit = self.calcular_tendencia(tiempo, signal)
            
            # Calcular estadísticas de ciclos
            ciclos_completos = picos[picos['Delta_Tiempo'] > 50]
            ciclos[señal] = {
                'duraciones': ciclos_completos['Delta_Tiempo'].tolist(),
                'gradientes': ciclos_completos['Gradiente'].tolist(),
                'tiempo_curvado': tiempo_curv,
                'max_temp': max(signal),
                'tendencia_pendiente': round(pendiente, 4),
                'tendencia_r2': round(r_squared, 3),
                'polinomio_tendencia': poly_fit
            }
            
            # Plotting
            ax.plot(tiempo, signal, label=señal, color=colores[idx], linewidth=1.5)
            
            # OPCIONAL: Agregar línea de tendencia al gráfico
            if r_squared > 0.5:  # Solo si la tendencia es significativa
            # if r_squared > 0.7:  # Solo si la tendencia es significativa
                tiempo_numerico = np.arange(len(signal))
                tendencia_y = poly_fit(tiempo_numerico)
                ax.plot(tiempo, tendencia_y, '--', color=colores[idx], alpha=0.7, linewidth=1)

            # # Plotting - línea de tendencia (SIEMPRE se muestra)
            # tiempo_numerico = np.arange(len(signal))
            # tendencia_y = poly_fit(tiempo_numerico)
            # ax.plot(tiempo, tendencia_y, '--', color=colores[idx], alpha=0.8, 
            #         linewidth=2, label=f'{señal} (trend: {pendiente:.3f}°C/min, R²={r_squared:.2f})')







        # Configuración final del gráfico
        ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.15), ncol=3, fontsize='small')
        plt.tight_layout()
        plt.show()
        
        return ciclos, fig, horno
    
    @staticmethod
    def format_hours_minutes(minutes):
        """Formatea minutos a horas y minutos"""
        decimal_hours = minutes / 60
        hours = int(decimal_hours)
        remaining_minutes = int((decimal_hours - hours) * 60)
        return f"{hours}h {remaining_minutes}min"
    
    def procesar_hornos(self, input_df, hours_plus_start_time, output_dir="resultados_matrizCurvado", save_results=True):
        """
        Procesa un DataFrame de entrada con hornos y devuelve resultados
        
        :param input_df: DataFrame con columnas: 'HORNO', 'DateFormat', 'TXT_MATERIAL', 'ORDEN'
        :param output_dir: Directorio para guardar resultados
        :param save_results: Si True, guarda los resultados en Excel
        :return: DataFrame con resultados
        """
        # Crear directorios si no existen
        os.makedirs(output_dir, exist_ok=True)
        os.makedirs(os.path.join(output_dir, "ciclos_png"), exist_ok=True)
        
        # Prepare output dataframe
        # output_columns = [
        #     'horno', 'start_time', 'end_time', 
        #     'señal', 'ciclos_detectados', 'duracion_promedio', 
        #     'gradiente_promedio', 'max_temperatura', 'tiempo_curvado_min', 'tiempo_curvado_h',
        #     'TXT_MATERIAL', 'ORDEN'
        # ]
        output_columns = [
            'horno', 'start_time', 'end_time', 
            'señal', 'ciclos_detectados', 'duracion_promedio', 
            'gradiente_promedio', 'max_temperatura', 'tiempo_curvado_min', 'tiempo_curvado_h',
            'tendencia_pendiente', 'tendencia_r2',  # NUEVAS COLUMNAS
            'TXT_MATERIAL', 'ORDEN'
        ]
        results_df = pd.DataFrame(columns=output_columns)
        
        # Lista de hornos permitidos
        lista_hornos = ['01-HCV002', '01-HCV001', '01-HCV10', '01-HCS01', '01-HCS02', '01-HCS03']
        
        # Process each row
        for index, row in input_df.iterrows():
            horno = row['HORNO']
            if horno not in lista_hornos:
                print(f"Saltando horno {horno} - no está en la lista permitida")
                continue

            start_time = row['DateFormat']
            end_time = (datetime.strptime(start_time, '%Y-%m-%d %H:%M:%S') + timedelta(hours=hours_plus_start_time)).strftime('%Y-%m-%d %H:%M:%S')
            vehiculo = row['TXT_MATERIAL']
            orden = row['ORDEN']
            
            print(f"Procesando {horno} desde {start_time} hasta {end_time}...")
            
            try:
                # Ejecutar análisis
                ciclos, figura, horno = self.analizar_ciclos(start_time, end_time, horno)
                
                # Guardar figura
                #figura_path = os.path.join(output_dir, "ciclos_png", f"ciclos_{horno}_{start_time.replace(':', '-').replace(' ', '_')}.png")
                timestamp_str = datetime.strptime(start_time, '%Y-%m-%d %H:%M:%S').strftime('%Y%m%d_%H%M')
                figura_path = os.path.join(output_dir, "ciclos_png", f"ciclos_{horno}_{timestamp_str}.png")

                figura.savefig(figura_path)
                plt.close(figura)
                
                # Procesar cada señal en el análisis
                for señal, datos in ciclos.items():
                    # Calcular promedios, manejar casos sin datos
                    duracion_prom = np.mean(datos['duraciones']) if datos['duraciones'] else 0
                    gradiente_prom = np.mean(datos['gradientes']) if datos['gradientes'] else 0
                    
                    # Añadir fila a resultados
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
                        'max_temperatura': round(datos['max_temp'], 1), 'tendencia_pendiente': datos['tendencia_pendiente'],  # NUEVO
                        'tendencia_r2': datos['tendencia_r2']                 # NUEVO
                    }
                    results_df = pd.concat([results_df, pd.DataFrame([new_row])], ignore_index=True)
                    
            except Exception as e:
                print(f"Error procesando {horno}: {str(e)}")
                continue
        
        # Guardar resultados si se solicita
        if save_results and not results_df.empty:
            output_path = os.path.join(output_dir, "resultados_ciclos.xlsx")
            results_df.to_excel(output_path, index=False)
            print(f"Resultados guardados en: {output_path}")
        
        return results_df

if __name__ == "__main__":
    # Crear DataFrame de entrada directamente
    data_df = pd.DataFrame({
        'HORNO': ['01-HCV002', '01-HCV002'],
        'DateFormat': ['2025-05-06 20:00:00', '2025-05-12 03:00:00'],
        'TXT_MATERIAL': ['Vehiculo1', 'Vehiculo2'],
        'ORDEN': [11114786, 11114826]
    })
    
    project_root = dotenv_values(os.path.join(os.path.dirname(__file__), '..', '..', '.env')).get("PROJECT_ROOT")
    cred_path = os.path.join(project_root, "DataLoader", "datosplanta.env")
    
    analyzer = CicloTermicoAnalyzer(cred_path=cred_path)

    # Procesar hornos directamente con el DataFrame
    resultados = analyzer.procesar_hornos(
        input_df=data_df,
        hours_plus_start_time=14,
        output_dir="resultados_matrizCurvado",
        save_results=True
    )
    
    # Mostrar resultados
    print("\nResultados del análisis:")
    print(resultados)