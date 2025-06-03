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
    df_recortado  = recortar_ruta_pieza(df)
    df = eliminar_solapamiento(df_recortado)
    #df = rellenar_huecos_con_izquierda(df_sin_solapamiento, df)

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
    Añade fallbacks cuando no se detectan los tramos mínimos/máximos o de gradiente.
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

        # Aplicar buffer: solo conservar filas posteriores al fin de la zona anterior (+ un margen negativo si deseas)
        if t_prev_fin is not None:
            grupo = grupo[grupo['TIEMPO'] > (t_prev_fin - t_buffer)]
            if grupo.empty:
                print(f"[⚠️] Zona {zona} sin datos después de {t_prev_fin - t_buffer}.")
                continue

        signal = grupo['DATO'].values
        tiempo = grupo['TIEMPO'].values

        # Detectar picos mínimos y máximos
        min_idx, _ = find_peaks(-signal, prominence=5, distance=50)
        max_idx, _ = find_peaks(signal, prominence=5, distance=50)

        if zona in ["PC1", "PC2", "PC3"]:
            # -----------------------
            # Lógica original: mínimo → máximo
            # -----------------------
            encontrado = False
            for min_i in min_idx:
                max_later = max_idx[max_idx > min_i]
                if len(max_later) > 0:
                    max_i = max_later[0]
                    df_zona = grupo.iloc[min_i : max_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    encontrado = True
                    break

            # -------------- Fallback --------------
            if not encontrado:
                # Si no hay min->max, tomamos todo el rango de la zona (o desde el primer índice hasta el último)
                print(f"[Fallback PC] No se encontró mínimo→máximo en {zona}. Tomando toda la zona.")
                df_zona = grupo.copy()
                df_filtrado = pd.concat([df_filtrado, df_zona])
                t_prev_fin = df_zona['TIEMPO'].iloc[-1]

        elif zona == "Curvado":
            # -----------------------
            # Lógica original: detectar tramo sostenido de gradiente
            # -----------------------
            grad = np.gradient(signal)
            
            umbral_subida = 0.1
            umbral_bajada = -0.1
            min_segmento_sostenido = 8  # puntos consecutivos

            subida_mask = grad > umbral_subida
            bajada_mask = grad < umbral_bajada

            # Convolución para detectar segmentos sostenidos
            subida_segmentos = np.flatnonzero(
                np.convolve(subida_mask.astype(int), np.ones(min_segmento_sostenido, dtype=int), mode='valid') == min_segmento_sostenido
            )
            bajada_segmentos = np.flatnonzero(
                np.convolve(bajada_mask.astype(int), np.ones(min_segmento_sostenido, dtype=int), mode='valid') == min_segmento_sostenido
            )

            if len(subida_segmentos) > 0 and len(bajada_segmentos) > 0:
                start_i = subida_segmentos[0]
                end_candidates = bajada_segmentos[bajada_segmentos > start_i]
                if len(end_candidates) > 0:
                    end_i = end_candidates[0] + min_segmento_sostenido
                    df_zona = grupo.iloc[start_i : end_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                else:
                    print(f"[⚠️] Bajada sostenida no detectada después de subida en {zona}.")
                    # Vamos al fallback
                    encontrado_curv = False
            else:
                print(f"[⚠️] Subida o bajada sostenida no encontrada en {zona}.")
                encontrado_curv = False

            # -------------- Fallback Curvado --------------
            if 't_prev_fin' not in locals() or (len(subida_segmentos) == 0 or len(bajada_segmentos) == 0 or not(end_candidates.size > 0)):
                # Opción A: buscar simplemente un primer máximo absoluto tras un mínimo alto
                # 1) Tomamos el índice del valor mínimo global en Curvado
                min_global_i = np.argmin(signal)
                # 2) A partir de ahí, buscar el primer máximo que exceda cierto umbral relativo
                #    por ejemplo, un 20% por encima del valor mínimo
                umbral_temp = signal[min_global_i] + 0.2 * (np.max(signal) - signal[min_global_i])
                posibles_max = np.where(signal > umbral_temp)[0]
                if len(posibles_max) > 0 and posibles_max[0] > min_global_i:
                    start_i = min_global_i
                    end_i = posibles_max[0]
                    df_zona = grupo.iloc[start_i : end_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    print(f"[Fallback Curvado A] Usado mínimo global→primer máximo por umbral en {zona}.")
                else:
                    # Opción B: si ni siquiera se cumple A, entonces tomar simplemente el tercio medio de la zona
                    n = len(grupo)
                    tercio_ini = n // 3
                    tercio_fin = 2 * n // 3
                    df_zona = grupo.iloc[tercio_ini : tercio_fin + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    print(f"[Fallback Curvado B] Tomando tercio medio de la zona {zona} por falta de detección.")
            
            # Limpiar variable local de fallback para la siguiente iteración
            if 'encontrado_curv' in locals():
                del encontrado_curv

        elif zona in ["E1", "E2", "E3"]:
            # -----------------------
            # Lógica original: máximo → mínimo
            # -----------------------
            encontrado_e = False
            for max_i in max_idx:
                min_later = min_idx[min_idx > max_i]
                if len(min_later) > 0:
                    min_i = min_later[0]
                    df_zona = grupo.iloc[max_i : min_i + 1]
                    df_filtrado = pd.concat([df_filtrado, df_zona])
                    t_prev_fin = df_zona['TIEMPO'].iloc[-1]
                    encontrado_e = True
                    break

            # -------------- Fallback E1/E2/E3 --------------
            if not encontrado_e:
                print(f"[Fallback E] No se encontró máximo→mínimo en {zona}. Tomando toda la zona.")
                df_zona = grupo.copy()
                df_filtrado = pd.concat([df_filtrado, df_zona])
                t_prev_fin = df_zona['TIEMPO'].iloc[-1]

        # Asegurarse de que 't_prev_fin' existe para la siguiente iteración
        if t_prev_fin is None:
            # Si en algún caso no se asignó t_prev_fin (por lógica imprevista), lo tomamos como el último timestamp de 'grupo'
            t_prev_fin = grupo['TIEMPO'].iloc[-1]

    return df_filtrado.reset_index(drop=True)


def eliminar_solapamiento(df_recortado: pd.DataFrame) -> pd.DataFrame:
    """
    Aplica lógica “adelante→atrás” para todas las zonas:
      - PC1 → PC2 → PC3 → Curvado → E1 → E2 → E3
    Cada zona Z solo conserva filas con TIEMPO > último TIEMPO de la zona anterior.

    Parámetros:
      - df_recortado: DataFrame que ya contiene las filas segmentadas en zonas (por ejemplo, salida
                      de recortar_ruta_pieza). Debe tener columnas 'tabla' (string) y 'TIEMPO' (datetime).

    Retorna:
      Un DataFrame con los mismos datos, pero garantizando que:
        • PC2 arranque después (>) del último TIEMPO de PC1,
        • PC3 arranque después (>) del último TIEMPO de PC2,
        • Curvado arranque después (>) del último TIEMPO de PC3,
        • E1 arranque después (>) del último TIEMPO de Curvado,
        • E2 arranque después (>) del último TIEMPO de E1,
        • E3 arranque después (>) del último TIEMPO de E2.
    """

    # Asegurarnos de que TIEMPO sea datetime
    df = df_recortado.copy()
    df['TIEMPO'] = pd.to_datetime(df['TIEMPO'])

    # Definir el orden completo de zonas:
    zona_order = ['PC1', 'PC2', 'PC3', 'Curvado', 'E1', 'E2', 'E3']

    # Preparar un diccionario vacío donde guardaremos el DataFrame “limpio” de cada zona
    bloques_limpios = {}

    # Variable que lleva el último TIEMPO de la zona procesada
    prev_max = None

    # Recorrer todas las zonas en orden normal:
    for zona in zona_order:
        # Extraer todas las filas que pertenezcan a esta zona
        mask = df['tabla'].str.contains(zona, case=False, na=False)
        df_z = df[mask].sort_values('TIEMPO').copy()

        if df_z.empty:
            # Si no hay datos de esta zona, dejamos un DataFrame vacío
            bloques_limpios[zona] = df_z
            continue

        if prev_max is not None:
            # Solo mantenemos filas cuyo TIEMPO sea estrictamente mayor que prev_max
            df_z = df_z[df_z['TIEMPO'] > prev_max].copy()

        # Guardamos el bloque "limpio"
        bloques_limpios[zona] = df_z

        if not df_z.empty:
            # Actualizamos prev_max al timestamp máximo de este bloque
            prev_max = df_z['TIEMPO'].max()

    # Finalmente, concatenamos todos los bloques en su orden original y los ordenamos por TIEMPO
    lista_final = [bloques_limpios[z] for z in zona_order]
    df_final = pd.concat(lista_final, ignore_index=True)
    df_final = df_final.sort_values('TIEMPO').reset_index(drop=True)

    return df_final

def rellenar_huecos_con_izquierda(df_no_overlap: pd.DataFrame,
                                  df_original: pd.DataFrame) -> pd.DataFrame:
    """
    Toma dos DataFrames:
      - df_no_overlap: resultado de tu recorte sin solapamientos (zonas PC1→PC2→PC3→Curvado→E1→E2→E3).
      - df_original:   el DataFrame crudo con TODAS las lecturas originales (antes del recorte).

    Para cada par de zonas consecutivas (izquierda, derecha) en:
        zones = ['PC1','PC2','PC3','Curvado','E1','E2','E3']
    calcula el intervalo (t_end_izq, t_start_der) y extrae las filas de df_original donde:
      • tabla contiene “zona_izq” (case-insensitive)
      • TIEMPO está estrictamente entre t_end_izq y t_start_der

    Esas filas se concatenan a df_no_overlap para “llenar” el hueco con la info de la zona izquierda.
    Finalmente, se ordena todo por TIEMPO y se eliminan duplicados exactos en TIEMPO.
    """

    # 1) Asegurarnos de que TIEMPO sea datetime en ambos DataFrames
    df_no = df_no_overlap.copy()
    df_orig = df_original.copy()

    df_no['TIEMPO'] = pd.to_datetime(df_no['TIEMPO'])
    df_orig['TIEMPO'] = pd.to_datetime(df_orig['TIEMPO'])

    # 2) Definir el orden de zonas
    zones = ['PC1','PC2','PC3','Curvado','E1','E2','E3']

    # 3) Empezaremos con una lista que contenga ya todas las filas "sin solapamiento"
    lista_final = [df_no]

    # 4) Para cada par consecutivo (izq→der) vamos a:
    #    a) calcular t_end_izq = max TIEMPO de la zona izquierda en df_no
    #    b) calcular t_start_der = min TIEMPO de la zona derecha en df_no
    #    c) extraer de df_orig todas las filas de "zona izquierda" con TIEMPO en (t_end_izq, t_start_der)
    #    d) añadirlas a lista_final
    for i in range(len(zones) - 1):
        zona_izq = zones[i]
        zona_der = zones[i+1]

        # 4a) t_end_izq
        mask_izq = df_no['tabla'].str.contains(zona_izq, case=False, na=False)
        if not mask_izq.any():
            # Si la zona izquierda no aparece en df_no, no hay hueco que llenar a partir de ella
            continue

        t_end_izq = df_no.loc[mask_izq, 'TIEMPO'].max()

        # 4b) t_start_der
        mask_der = df_no['tabla'].str.contains(zona_der, case=False, na=False)
        if not mask_der.any():
            # Si la zona derecha no aparece en df_no, no hay nada con qué comparar,
            # asumimos que no podemos llenar ningún hueco aquí.
            continue

        t_start_der = df_no.loc[mask_der, 'TIEMPO'].min()

        # 4c) Extraer filas de df_orig que:
        #       • pertenecen a zona_izq (tabla contenga zona_izq)
        #       • TIEMPO esté en (t_end_izq, t_start_der)
        mask_gap = (
            (df_orig['tabla'].str.contains(zona_izq, case=False, na=False)) &
            (df_orig['TIEMPO'] > t_end_izq) &
            (df_orig['TIEMPO'] < t_start_der)
        )
        df_gap = df_orig[mask_gap].copy()

        # 4d) Si es no vacío, lo agregamos a la lista de reconstrucción
        if not df_gap.empty:
            lista_final.append(df_gap)

        # 4e) Si queda vacío (no hay registros en df_orig para “llenar”),
        #     opcionalmente podemos “clonar” el último punto de (zona_izq, t_end_izq)
        #     y repetirlo justo antes de t_start_der, si queremos garantizar al menos un valor.
        #     Aquí dejamos el comentario para que decidas si lo necesitas:
        #
        # if df_gap.empty:
        #     ultimo_reg = df_no[mask_izq].loc[df_no[mask_izq, 'TIEMPO'].idxmax()]
        #     # Creamos una copia y la timestampeamos en t_end_izq + epsilon si queremos
        #     clone = ultimo_reg.copy()
        #     clone['TIEMPO'] = t_end_izq  # o t_end_izq + pd.Timedelta(seconds=1)
        #     lista_final.append(pd.DataFrame([clone]))

    # 5) Concatenar todos los pedazos y ordenar por TIEMPO
    df_total = pd.concat(lista_final, ignore_index=True)
    df_total = df_total.sort_values('TIEMPO').reset_index(drop=True)

    # 6) Quitar duplicados exactos en TIEMPO, quedándonos con la primer aparición
    df_total = df_total.drop_duplicates(subset='TIEMPO', keep='first')
    return df_total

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