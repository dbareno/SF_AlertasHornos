# -*- coding: utf-8 -*-
import os
import sys
import subprocess
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from functions.sql_utilities import SqlUtilities
from functions.alerta_whatsapp import BotWhatsapp
from queries_VW_Sensores import queries_tab

"""
OBJETIVO DEL SCRIPT:
Este módulo realiza una auditoría de los estándares de temperatura en la etapa de enfriamiento de los hornos.
Analiza las señales 'Control' de las zonas entre Curvado y Enfriamiento 1 (ENF1/E1) para detectar desviaciones
sostenidas respecto a los límites operativos definidos.

FUNCIONAMIENTO DE LAS FUNCIONES (Clase AuditorEnfriamiento):

1. `__init__`:
   - Configura los parámetros iniciales: hornos, ventana de tiempo (6h), duración mínima de alerta (8 min).
   - Define los límites de temperatura:
     * Curvado: Mínimo 518°C (Objetivo 520±2).
     * ENF1: Máximo 480°C (Objetivo 475±5).
   - Establece la carpeta de salida para gráficos (`plt_output`).

2. `get_thermal_cycles(horno, start_time, end_time)`:
   - Obtiene los datos de sensores desde la base de datos usando `SqlUtilities` y las consultas de `queries_VW_Sensores`.
   - Convierte los datos de temperatura a numéricos y las fechas a objetos datetime.

3. `validar_estandares(df, tabla)`:
   - Recorre los datos de una señal específica (`tabla`) y verifica si cumple con los estándares:
     * Para 'Curvado': Detecta si la temperatura cae por debajo de 518°C.
     * Para 'ENF1'/'E1': Detecta si la temperatura supera los 480°C.
   - Retorna una lista de puntos que incumplen la norma.

4. `filtrar_alertas_por_duracion(alertas)`:
   - Agrupa los puntos de alerta consecutivos en "bloques".
   - Filtra y mantiene solo aquellos bloques cuya duración estimada es mayor o igual a 8 minutos (para evitar falsos positivos por picos transitorios).
   - Retorna las alertas filtradas y el conteo de bloques encontrados.

5. `analizar_enfriamiento(start_time, end_time, horno)`:
   - Función principal del análisis.
   - Orquesta la obtención de datos, filtrado de señales relevantes (Curvado y E1), validación de estándares y filtrado por duración.
   - Genera un gráfico que muestra las curvas de temperatura, líneas de límite y marcadores para las alertas detectadas.
   - Guarda la imagen generada en `plt_output`.

6. `copy_to_container(local_path)`:
   - Copia la imagen generada desde el sistema local al contenedor Docker del bot de WhatsApp.
   - Usa `docker exec` (intentando con usuario root) para crear directorios y `docker cp` para transferir el archivo.

7. `ejecutar(horno_key)`:
   - Método de entrada para iniciar el proceso.
   - Define el periodo de análisis (última hora).
   - Llama a `analizar_enfriamiento`.
   - Si se encuentran alertas sostenidas, envía un reporte detallado incluyendo la gráfica vía WhatsApp al grupo configurado.
"""

class AuditorEnfriamiento:
    def __init__(self):
        self.hornos_dict = {
            'h1':  '01-HCV001',
            'h2':  '01-HCV002',
            'h10': '01-HCV10',
            'hs1': '01-HCS01',
            'hs2': '01-HCS02',
            'hs3': '01-HCS03',
        }
        self.intervalo_horas = 1
        self.alerta_min_duracion_min = 8
        self.cmap = 'tab10'
        
        # Límites
        self.curvado_temp_min = 518
        self.enf1_temp_max = 480
        
        # Output dir relative to project root (../plt_output)
        self.output_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plt_output"))
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)

    def get_thermal_cycles(self, horno: str, start_time: str, end_time: str) -> pd.DataFrame:
        query = queries_tab(start_time, end_time, horno)
        # Using get_database_mtto as per previous context
        df = SqlUtilities.get_database_mtto(query)
        
        if df is None or df.empty:
            print(f"⚠️ No se obtuvieron datos para {horno}")
            return pd.DataFrame()
            
        df['DATO'] = pd.to_numeric(df['DATO'], errors='coerce')
        df['TIEMPO'] = pd.to_datetime(df['TIEMPO'])
        return df

    def validar_estandares(self, df: pd.DataFrame, tabla: str) -> List[Dict]:
        alertas = []
        tabla_lower = tabla.lower()

        # Señal de Curvado: temperatura debe ser >= 520±2 (alertar si baja de 518)
        if 'curvado' in tabla_lower and 'control' in tabla_lower:
            for _, row in df[df['DATO'] < self.curvado_temp_min].iterrows():
                alertas.append({
                    'tipo':           'CURVADO',
                    'tiempo':         row['TIEMPO'],
                    'temp_ejecutada': round(float(row['DATO']), 1),
                    'delta':          round(float(row['DATO']) - 520, 1),
                })

        # Señal ENF1 / E1: temperatura no debe superar 475±5 (alertar si sube de 480)
        elif ('e1_temperatura' in tabla_lower or 'enf1' in tabla_lower) and 'control' in tabla_lower:
            for _, row in df[df['DATO'] > self.enf1_temp_max].iterrows():
                alertas.append({
                    'tipo':           'ENF1',
                    'tiempo':         row['TIEMPO'],
                    'temp_ejecutada': round(float(row['DATO']), 1),
                    'delta':          round(float(row['DATO']) - 475, 1),
                })

        return alertas

    def _inferir_frecuencia_muestreo(self, alertas: List[Dict]) -> float:
        if len(alertas) < 2:
            return 2.0
        diffs = [
            (alertas[i]['tiempo'] - alertas[i-1]['tiempo']).total_seconds() / 60
            for i in range(1, min(len(alertas), 10))
        ]
        return float(np.median(diffs))

    def filtrar_alertas_por_duracion(self, alertas: List[Dict]) -> Tuple[List[Dict], int]:
        if not alertas:
            return [], 0

        alertas_sorted = sorted(alertas, key=lambda x: x['tiempo'])
        freq_min = self._inferir_frecuencia_muestreo(alertas_sorted)
        GAP_MAX  = timedelta(minutes=freq_min * 1.5)

        bloques, bloque_actual = [], [alertas_sorted[0]]
        for a in alertas_sorted[1:]:
            if a['tiempo'] - bloque_actual[-1]['tiempo'] <= GAP_MAX:
                bloque_actual.append(a)
            else:
                bloques.append(bloque_actual)
                bloque_actual = [a]
        bloques.append(bloque_actual)

        validas, conteo = [], 0
        for bloque in bloques:
            dur_estimada = len(bloque) * freq_min
            if dur_estimada >= self.alerta_min_duracion_min:
                validas.extend(bloque)
                conteo += 1

        return validas, conteo

    def copy_to_container(self, local_path: str, container: str = "ms_botwhatsapp-ms-bot-whatsapp-1", container_base: str = "/usr/src/app/imagenes") -> str:
        if not os.path.isfile(local_path):
            raise FileNotFoundError(f"No existe en host: {local_path}")

        subdir = os.path.basename(os.path.dirname(local_path))
        target_dir = os.path.join(container_base, subdir).replace("\\", "/")

        try:
            subprocess.run(["docker", "exec", "-u", "root", container, "mkdir", "-p", target_dir], check=True)
        except subprocess.CalledProcessError:
            subprocess.run(["docker", "exec", container, "mkdir", "-p", target_dir], check=True)
            
        dest_spec = f"{container}:{target_dir.rstrip('/')}/{os.path.basename(local_path)}"
        subprocess.run(["docker", "cp", local_path, dest_spec], check=True)

        return f"{target_dir.rstrip('/')}/{os.path.basename(local_path)}"

    def analizar_enfriamiento(self, start_time: str, end_time: str, horno: str) -> Dict:
        df = self.get_thermal_cycles(horno, start_time, end_time)
        if df.empty:
            print("Datos vacíos.")
            return {}

        # Solo señales Control (sin Setpoint), solo Curvado o E1
        df = df[
            df['tabla'].str.contains('Control', case=False) &
            ~df['tabla'].str.contains('Setpoint', case=False)
        ]
        df = df[
            df['tabla'].str.contains('Curvado', case=False) |
            df['tabla'].str.contains('E1', case=False)
        ]

        if df.empty:
            print("No hay datos de Curvado o ENF1 Control.")
            return {}

        tablas_unicas = df['tabla'].unique()
        colores = plt.colormaps[self.cmap](range(len(tablas_unicas)))
        alertas_totales_raw = []

        for tabla in tablas_unicas:
            grupo = df[df['tabla'] == tabla].copy()
            grupo_enf = grupo[grupo['DATO'] > 450].copy()
            if grupo_enf.empty:
                continue
            grupo_enf['TIEMPO'] = pd.to_datetime(grupo_enf['TIEMPO'])
            grupo_enf = grupo_enf.sort_values('TIEMPO').reset_index(drop=True)
            alertas_totales_raw.extend(self.validar_estandares(grupo_enf, tabla))

        raw_cv = [a for a in alertas_totales_raw if a['tipo'] == 'CURVADO']
        raw_e1 = [a for a in alertas_totales_raw if a['tipo'] == 'ENF1']
        
        validas_cv, n_cv = self.filtrar_alertas_por_duracion(raw_cv)
        validas_e1, n_e1 = self.filtrar_alertas_por_duracion(raw_e1)

        contador_alertas = {
            'curvado':        n_cv,
            'enf1':           n_e1,
            'total_bloques':  n_cv + n_e1,
            'puntos_curvado': len(validas_cv),
            'puntos_enf1':    len(validas_e1),
        }

        # Gráfico
        fig, ax = plt.subplots(figsize=(16, 8))
        titulo = (
            f'Incumplimientos de Estándares — {horno}\n'
            f'{start_time}  →  {end_time}\n'
            f'Bloques CURVADO (<520±2°C): {n_cv}  |  '
            f'Bloques ENF1 (>475±5°C): {n_e1}  |  '
            f'TOTAL bloques ≥{self.alerta_min_duracion_min} min: {n_cv + n_e1}'
        )
        fig.suptitle(titulo, fontsize=12, fontweight='bold', color='darkred')

        for idx, tabla in enumerate(tablas_unicas):
            grupo = df[df['tabla'] == tabla].copy()
            grupo_enf = grupo[grupo['DATO'] > 450].copy()
            if grupo_enf.empty:
                continue
            
            grupo_enf = grupo_enf.sort_values('TIEMPO')
            ax.plot(
                grupo_enf['TIEMPO'], grupo_enf['DATO'],
                label=tabla[:35],
                color=mcolors.to_hex(colores[idx]),
                linewidth=2, alpha=0.75
            )

        ax.axhline(y=520, color='coral',  linestyle='--', linewidth=1.8, alpha=0.8,
                   label='520°C — Límite Curvado (±2°C)')
        ax.axhline(y=475, color='orange', linestyle='--', linewidth=1.8, alpha=0.8,
                   label='475°C — Límite ENF1 (±5°C)')
        ax.axhline(y=450, color='gray',   linestyle=':',  linewidth=1.2, alpha=0.6,
                   label='450°C')

        if validas_cv:
            ax.scatter(
                [a['tiempo'] for a in validas_cv],
                [a['temp_ejecutada'] for a in validas_cv],
                color='red', s=70, marker='o',
                edgecolors='darkred', linewidths=1.2, zorder=5,
                label=f'⚠ CURVADO <518°C  [{n_cv} bloque(s)]'
            )

        if validas_e1:
            ax.scatter(
                [a['tiempo'] for a in validas_e1],
                [a['temp_ejecutada'] for a in validas_e1],
                color='darkorange', s=70, marker='D',
                edgecolors='saddlebrown', linewidths=1.2, zorder=5,
                label=f'⚠ ENF1 >480°C  [{n_e1} bloque(s)]'
            )

        ax.set_xlabel('Tiempo')
        ax.set_ylabel('Temperatura (°C)')
        ax.autoscale(axis='both')
        ax.margins(x=0.01, y=0.05)
        ax.grid(True, linestyle='--', alpha=0.35)
        ax.legend(loc='upper right', fontsize=8)
        plt.tight_layout(rect=[0, 0, 1, 0.88])

        nombre_horno_limpio = horno.replace('/', '-').replace('\\', '-')
        # Static file name in self.output_dir without timestamp to overwrite
        ruta_img = os.path.join(self.output_dir, f'alertas_estandar_{nombre_horno_limpio}.png')
        fig.savefig(ruta_img, dpi=150, bbox_inches='tight')
        plt.close(fig)

        return {
            'contador_alertas': contador_alertas,
            'ruta_imagen': ruta_img
        }

    def ejecutar(self, horno_key: str = 'h2'):
        print(f"[{datetime.now():%H:%M:%S}] Iniciando Auditoría Estándar Enfriamiento - {horno_key}")
        horno = self.hornos_dict.get(horno_key, horno_key)
        end_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        start_str = (datetime.now() - timedelta(hours=self.intervalo_horas)).strftime('%Y-%m-%d %H:%M:%S')
        
        print(f"  Ventana: {start_str} -> {end_str}")
        
        try:
            print(f"[{datetime.now():%H:%M:%S}] Obteniendo y analizando datos...")
            res = self.analizar_enfriamiento(start_str, end_str, horno)
        except Exception as e:
            print(f"❌ Error durante el análisis: {e}")
            import traceback
            traceback.print_exc()
            return
        
        if not res:
            print("  [INFO] No se generaron resultados para reportar.")
            return

        print(f"[{datetime.now():%H:%M:%S}] Gráfico generado: {res['ruta_imagen']}")
        cnt = res['contador_alertas']
        print(f"  [RESUMEN] Curvado: {cnt['curvado']} alertas | ENF1: {cnt['enf1']} alertas")
        
        if cnt['total_bloques'] > 0:
            print(f"[{datetime.now():%H:%M:%S}] Enviando alerta por WhatsApp...")
            
            try:
                bot = BotWhatsapp(grupo="Gestión Hornos")
                print(f"[{datetime.now():%H:%M:%S}] Copiando imagen al contenedor...")
                remote_path = self.copy_to_container(res['ruta_imagen'])
                
                msg = (f"🚨 *ALERTA ESTÁNDAR ENFRIAMIENTO* 🚨\n"
                       f"Horno: {horno}\n"
                       f"Ventana: {start_str} -> {end_str}\n"
                       f"Bloques CURVADO (<518°C): {cnt['curvado']}\n"
                       f"Bloques ENF1 (>480°C): {cnt['enf1']}\n"
                       f"Total Bloques: {cnt['total_bloques']}")
                       
                print(f"[{datetime.now():%H:%M:%S}] Enviando mensaje...")
                bot.enviar_mensaje(msg, ruta_archivo_local=remote_path)
                print(f"[{datetime.now():%H:%M:%S}] ✅ WhatsApp enviado.")
            except Exception as e:
                print(f"[{datetime.now():%H:%M:%S}] ❌ Error enviando WhatsApp: {e}")
        else:
            print(f"[{datetime.now():%H:%M:%S}] Sin alertas para enviar.")

if __name__ == "__main__":
    auditor = AuditorEnfriamiento()
    auditor.ejecutar('h2')