import queries_VW_Sensores
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from scipy.signal import find_peaks
from sqlalchemy import create_engine, URL
from dotenv import dotenv_values
import os

# Configuración inicial
cred = dotenv_values(r'DataLoader/datosplanta.env')
CMAP = 'tab10'  # Colormap para gráficos

def conexion_sql(cred, query):
    """Conexión segura a SQL Server usando SQLAlchemy"""
    connection_url = URL.create(
        "mssql+pyodbc",
        username=cred['USER'],
        password=cred['PASSWORD'],
        host=cred['SERVER'],
        database=cred['DB'],
        query={"driver": cred['DRIVER'], "TrustServerCertificate": "yes"}
    )
    return pd.read_sql(query, create_engine(connection_url))

def obtener_datos_sensores(start_time, end_time, horno):
    """Obtiene y preprocesa datos de sensores"""
    query = queries_VW_Sensores.queries_tab(start_time, end_time, horno)
    df = conexion_sql(cred, query)
    df = df.replace(0, np.nan)
    # Interpolar solo columnas numericas evitando warning feo
    df = df.infer_objects(copy=False)
    numeric_cols = df.select_dtypes(include=['number']).columns
    df[numeric_cols] = df[numeric_cols].interpolate(method='linear')
    return df

def detectar_picos(signal):
    """Detecta picos mínimos y máximos en una señal"""
    min_peaks, _ = find_peaks(-signal, distance=70, prominence=10)
    max_peaks, _ = find_peaks(signal, distance=70, prominence=10)
    
    return min_peaks, max_peaks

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

def configurar_grafico(horno):
    """Configura el gráfico base"""
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.set_title(f'Análisis de Ciclos Térmicos - {horno}', fontsize=14)
    ax.set_xlabel('Tiempo', fontsize=12)
    ax.set_ylabel('Temperatura (°C)', fontsize=12)
    ax.grid(True, linestyle='--', alpha=0.7)
    return fig, ax

def analizar_ciclos(start_time, end_time, horno):
    """Función principal de análisis con cálculos completos de ciclos"""
    # Obtener y preparar datos
    df = obtener_datos_sensores(start_time, end_time, horno)
    df = df[df['tabla'].str.contains('Control', case=False)]
    # df = df[df['tabla'].str.contains('curv', case=False)] # hornos continuos
    # df = df[df['tabla'].str.contains('1', case=False)] # hornos batch
    # df = df[df['DATO'] >= 500]

    df_curv = df.copy()
    # df_curv = df_curv[df_curv['DATO'] >= 590]
    tiempo_curv = len(df_curv['TIEMPO'].values)

    señales = df['tabla'].unique()
    señales = pd.Series(señales)
    

    #Filtrar solo la ruta térmica real de la pieza
    df = recortar_ruta_pieza(df)

    # Configurar gráfico
    fig, ax = configurar_grafico(horno)
    colores = plt.colormaps[CMAP](range(len(señales)))
    ciclos = {}
    estadisticas = {}

    
    for idx, señal in enumerate(señales):
        # Procesar señal individual
        grupo = df[df['tabla'] == señal]
        signal = grupo['DATO'].values
        tiempo = pd.to_datetime(grupo['TIEMPO'])
        
        # Detección y procesamiento de picos
        min_peaks, max_peaks = detectar_picos(signal)
        picos = procesar_picos(grupo, min_peaks, max_peaks)
        
        """
        Aquí modificar para hacer el tratamiento de la info
        """

        # Calcular estadísticas de ciclos
        ciclos_completos = picos[picos['Delta_Tiempo'] > 50]
        ciclos[señal] = {
            'duraciones': ciclos_completos['Delta_Tiempo'].tolist(),
            'gradientes': ciclos_completos['Gradiente'].tolist(),
            'tiempo_curvado': tiempo_curv,
            'max_temp': max(signal) if len(signal) > 0 else np.nan,
        }
        print(f'señal: {señal}, ciclos: {len(ciclos_completos)}, max_temp: {ciclos[señal]["max_temp"]:.1f}°C')
        
        # Plotting
        ax.plot(tiempo, signal, label=señal, color=colores[idx], linewidth=1.5)
        
        # # Anotaciones para cada pico
        # for _, pico in picos.iterrows():
        #     color = 'red' if pico['Tipo'] == 'Min' else 'blue'
        #     marker = 'x' if color == 'red' else 'o'
        #     ax.scatter(pico['Time'], pico['Valor_Pico'], color=color, marker=marker, s=80)
            
        #     # Texto con métricas
        #     texto = (f"{pico['Valor_Pico']:.1f}°C\n"
        #             f"Hora: {pico['Hora']}\n"
        #             f"ΔT: {pico['Delta_Temperatura']:.1f}°C\n"
        #             f"Δt: {pico['Delta_Tiempo']:.1f} min\n"
        #             f"∇T: {pico['Gradiente']:.2f}°C/min")
            
        #     ax.annotate(texto, 
        #                (pico['Time'], pico['Valor_Pico']),
        #                textcoords="offset points",
        #                xytext=(10, -10 if pico['Tipo'] == 'Min' else 10),
        #                ha='left',
        #                va='bottom' if pico['Tipo'] == 'Min' else 'top',
        #                fontsize=5.5,
        #                color=color,
        #                arrowprops=dict(arrowstyle="->", color=color, lw=0.5))

    # Configuración final del gráfico
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.15), ncol=3, fontsize='small')
    plt.tight_layout()
    
    return ciclos, fig, horno

def format_hours_minutes(minutes):
    decimal_hours = minutes / 60
    hours = int(decimal_hours)
    remaining_minutes = int((decimal_hours - hours) * 60)
    
    return f"{hours}h {remaining_minutes}min"

def process_data_and_save_results(path_inputFile, path_outputFile):
    # Check if input file exists
    input_file = path_inputFile
    if not os.path.exists(input_file):
        print(f"Input file '{input_file}' not found.")
    
    # Read the input Excel file
    input_df = pd.read_excel(input_file)
    
    # Prepare output dataframe
    output_columns = [
        'horno', 'start_time', 'end_time', 
        'señal', 'ciclos_detectados', 'duracion_promedio', 
        'gradiente_promedio', 'max_temperatura', 'tiempo_curvado_min', 'tiempo_curvado_h',
        'TXT_MATERIAL', 'ORDEN'
    ]
    results_df = pd.DataFrame(columns=output_columns)
    
    # Process each row
    for index, row in input_df.iterrows():
        horno = row['HORNO']
        lista_hornos = ['01-HCV002', '01-HCV001']
        if horno not in lista_hornos:
            print(f"Skipping horno {horno} as it is not in the list.")
            horno = ''
        else:

            start_time = row['DateFormat']
            # start_time = row['start_time']
            # end_time = row['end_time']
            end_time = (datetime.strptime(start_time, '%Y-%m-%d %H:%M:%S') + timedelta(hours=14)).strftime('%Y-%m-%d %H:%M:%S')
            vehiculo = row['TXT_MATERIAL']
            orden = row['ORDEN']
            
            print(f"Processing {horno} from {start_time} to {end_time}...")
            
            # Run the analysis
            ciclos, figura, horno = analizar_ciclos(start_time, end_time, horno)
            
            # Save the figure for this analysis
            figura_path = f"resultados_matrizCurvado/ciclos_png/ciclos_{horno}_{start_time.replace(':', '-').replace(' ', '_')}.png"
            figura.savefig(figura_path)
            plt.close(figura)
            
            print(type(ciclos))

            # df = pd.DataFrame(ciclos)
            # df.to_excel('output.xlsx', index=False)  # Set index=False to avoid writing row numbers
            print("\nResumen de ciclos térmicos:")
            for señal, datos in ciclos.items():
                print(f"\n{señal} - {horno}:\n")
                print(f"\tCiclos completos detectados: {len(datos['duraciones'])} (peaks)")
                print(f"\tDuración promedio: {np.mean(datos['duraciones']):.1f} min (peaks)")
                print(f"\tGradiente promedio: {np.mean(datos['gradientes']):.2f}°C/min (peaks)")
                print(f"\tTiempo en curvado: {datos['tiempo_curvado']} min\n\n")
                
                # Add to results dataframe
                new_row = {
                    'horno': horno,
                    'start_time': start_time,
                    'end_time': end_time,
                    'señal': señal,
                    'ORDEN': orden,
                    'TXT_MATERIAL': vehiculo,
                    'ciclos_detectados': len(datos['duraciones']),
                    'duracion_promedio': round(np.mean(datos['duraciones']), 1),
                    'gradiente_promedio': round(np.mean(datos['gradientes']), 2),
                    'tiempo_curvado_min': datos['tiempo_curvado'],
                    'tiempo_curvado_h': format_hours_minutes(datos['tiempo_curvado']),
                    'max_temperatura': round(datos['max_temp'], 1)
                }
                results_df = pd.concat([results_df, pd.DataFrame([new_row])], ignore_index=True)
    
    # Save results to Excel
    output_file = path_outputFile
    results_df.to_excel(output_file, index=False)
    print(f"\nResultados guardados en '{output_file}'")

def recortar_ruta_pieza(df, t_buffer=pd.Timedelta(minutes=20)):
    """
    Filtra el DataFrame para conservar la ruta térmica de la pieza pasando por:
    PC1 → PC2 → PC3 → Curvado → E1 → E2 → E3.
    Usa continuidad temporal flexible con un buffer entre zonas.
    """
    zonas = ["PC1", "PC2", "PC3", "Curvado", "E1", "E2", "E3"]
    df_filtrado = pd.DataFrame()
    t_prev_fin = None

    for zona in zonas:
        grupo = df[df['tabla'].str.contains(zona, case=False)].copy()
        if grupo.empty:
            print(f"[⚠️] Zona {zona} no encontrada.")
            continue

        grupo['TIEMPO'] = pd.to_datetime(grupo['TIEMPO'])
        grupo = grupo.sort_values('TIEMPO').reset_index(drop=True)

        # Aplicar buffer si ya pasamos por una zona anterior
        if t_prev_fin is not None:
            grupo = grupo[grupo['TIEMPO'] > (t_prev_fin - t_buffer)]
            if grupo.empty:
                print(f"[⚠️] Zona {zona} sin datos después de {t_prev_fin - t_buffer}.")
                continue

        signal = grupo['DATO'].values
        tiempo = grupo['TIEMPO'].values

        min_idx, _ = find_peaks(-signal, prominence=5, distance=50)
        max_idx, _ = find_peaks(signal, prominence=5, distance=50)

        if zona in ["PC1", "PC2", "PC3"]:
            for min_i in min_idx:
                max_later = max_idx[max_idx > min_i]
                if len(max_later) > 0:
                    max_i = max_later[0]
                    df_zona = grupo.iloc[min_i:max_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    break
            else:
                print(f"[⚠️] No se encontró mínimo → máximo en {zona}.")

        elif zona == "Curvado":
            grad = np.gradient(signal)
            
            # Parámetros de sensibilidad
            umbral_subida = 0.1
            umbral_bajada = -0.1
            min_segmento_sostenido = 8  # número mínimo de puntos consecutivos

            # Detectar tramos sostenidos de subida
            subida_mask = grad > umbral_subida
            subida_segmentos = np.flatnonzero(np.convolve(subida_mask.astype(int), np.ones(min_segmento_sostenido, dtype=int), mode='valid') == min_segmento_sostenido)
            
            # Detectar tramos sostenidos de bajada
            bajada_mask = grad < umbral_bajada
            bajada_segmentos = np.flatnonzero(np.convolve(bajada_mask.astype(int), np.ones(min_segmento_sostenido, dtype=int), mode='valid') == min_segmento_sostenido)

            if len(subida_segmentos) > 0 and len(bajada_segmentos) > 0:
                start_i = subida_segmentos[0]
                end_candidates = bajada_segmentos[bajada_segmentos > start_i]

                if len(end_candidates) > 0:
                    end_i = end_candidates[0] + min_segmento_sostenido  # +N para cubrir toda la bajada

                    df_zona = grupo.iloc[start_i:end_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                else:
                    print(f"[⚠️] Bajada sostenida no detectada después de subida en {zona}.")
            else:
                print(f"[⚠️] Subida o bajada sostenida no encontrada en {zona}.")


        elif zona in ["E1", "E2", "E3"]:
            for max_i in max_idx:
                min_later = min_idx[min_idx > max_i]
                if len(min_later) > 0:
                    min_i = min_later[0]
                    df_zona = grupo.iloc[max_i:min_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    break
            else:
                print(f"[⚠️] No se encontró máximo → mínimo en {zona}.")

    return df_filtrado.reset_index(drop=True)

data_df = pd.DataFrame({
    'HORNO': ['01-HCV002', '01-HCV002', '01-HCV002'],
    'DateFormat': ['2025-05-06 20:00:00', '2025-05-12 03:00:00','2025-05-08 18:00:00'],
    'TXT_MATERIAL': ['Vehiculo1', 'Vehiculo2', 'Vehiculo3'],
    'ORDEN': [11114786, 11114826, 111111]
})

data_df.to_excel('resultados_matrizCurvado/input_hornos_Prueba.xlsx', index=False)

if __name__ == "__main__":
    # path_input = "resultados_matrizCurvado/input_hornos_SUBTLC.xlsx"
    # path_output = "resultados_matrizCurvado/resultados_ciclos_SUBTLC.xlsx"
    path_input = "resultados_matrizCurvado/input_hornos_Prueba.xlsx"
    path_output = "resultados_matrizCurvado/resultados_ciclos_Prueba.xlsx"
    process_data_and_save_results(path_inputFile= path_input,
                                  path_outputFile= path_output)