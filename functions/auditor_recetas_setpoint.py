import os
import re
import subprocess
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from scipy.signal import find_peaks
from typing import Dict, List, Tuple, Optional
from functions.sql_utilities import SqlUtilities
from functions.alerta_whatsapp import BotWhatsapp
from queries_VW_Sensores import queries_tab

"""
OBJETIVO GENERAL:
Este módulo realiza una auditoría automática de las recetas térmicas de los hornos de curvado (Precalentamiento y Enfriamiento).
Analiza las señales de temperatura de las últimas horas (por defecto 1) para verificar si los picos de las rampas de calentamiento/enfriamiento
alcanzan los objetivos de temperatura definidos (Setpoints) dentro de una tolerancia aceptable.
Genera alertas si los objetivos no se cumplen y exporta gráficos de las señales y las desviaciones detectadas.

CONEXIÓN DE FUNCIONES:
1. `RecetasSetpoint` (Clase Principal):
   - `__init__`: Configura los parámetros de hornos, límites de temperatura y rutas de salida.
   - `ejecutar`: Método principal que orquesta el análisis para un horno específico. Define el periodo de tiempo y llama a `analizar_periodo`.
   - `analizar_periodo`: Obtiene los datos de la BD usando `SqlUtilities` y `queries_VW_Sensores`. Separa las señales en grupos (PC y ENF) y llama al procesamiento.
   - `_procesar_señales`: Itera sobre cada señal, detecta rampas (ciclos de subida/bajada) y evalúa si cumplen el objetivo.
   - `_graficar`: Genera visualizaciones (PNG) con las señales de temperatura y marcadores de las alertas detectadas.

INTEGRACIÓN:
Se utiliza `SqlUtilities.get_database_col` para ejecutar las consultas generadas por `queries_tab`, asumiendo que los datos de sensores residen en la base de datos de planta (COL).
"""

class RecetasSetpoint:
    def __init__(self):
        # Configuración inicial
        self.hornos_dict = {
            'h1': '01-HCV001',
            'h2': '01-HCV002',
            'h10': '01-HCV10',
            'hs1': '01-HCS01',
            'hs2': '01-HCS02',
            'hs3': '01-HCS03'
        }
        self.ventana_horas = 1
        self.delta_objetivo = 5.0
        self.distancia_picos = 70
        self.prominencia_picos = 10
        # Ruta de salida en la raiz del proyecto 'plt_output'
        self.output_dir = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plt_output"))
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
        # self.timestamp_fmt = "%Y%m%d_%H%M" # Ya no se usa para nombres de archivo
        
        # Límites de temperatura
        self.limites_pc = {
            "PC1": {"objetivo": 265},
            "PC2": {"objetivo": 390},
            "PC3": {"objetivo": 525},
            "PC4": {"objetivo": 525},
            "PC5": {"objetivo": 525},
            "CURV": {"objetivo": 520},
        }
        self.limites_enf = {
            "E1":   {"ini": 480, "fin": 365},
            "E2":   {"ini": 340, "fin": 260},
            "E3":   {"ini": 240, "fin": 120},
            "E4":   {"ini": 120, "fin":  60},
            "CURV": {"ini": 520, "fin": 480},
        }

    def get_datos(self, horno: str, start_time: str, end_time: str) -> pd.DataFrame:
        """Obtiene datos usando SqlUtilities y la query generada."""
        query = queries_tab(start_time, end_time, horno)
        
        # Usar get_database_mtto para datos de planta/sensores.
        df = SqlUtilities.get_database_mtto(query) 
        
        if df is None or df.empty:
            print(f"⚠️ No se obtuvieron datos para {horno} en el periodo {start_time} - {end_time}")
            return pd.DataFrame()

        # Limpieza básica
        df = df.replace(0, np.nan)
        df = df.infer_objects(copy=False)
        numeric_cols = df.select_dtypes(include=['number']).columns
        # Interpolación solo si hay datos
        if not df.empty:
            df[numeric_cols] = df[numeric_cols].interpolate(method='linear', limit_direction='both')
        
        return df

    def detectar_picos(self, signal: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        min_peaks, _ = find_peaks(-signal, distance=self.distancia_picos, prominence=self.prominencia_picos)
        max_peaks, _ = find_peaks( signal, distance=self.distancia_picos, prominence=self.prominencia_picos)
        return min_peaks, max_peaks

    def extraer_rampas(self, signal: np.ndarray, tiempo: pd.Series, min_peaks: np.ndarray, max_peaks: np.ndarray) -> List[Dict]:
        rampas = []
        for min_idx in min_peaks:
            maximos_siguientes = max_peaks[max_peaks > min_idx]
            if len(maximos_siguientes) == 0:
                continue
            max_idx = maximos_siguientes[0]
            rampas.append({
                "idx_inicio": int(min_idx),
                "idx_fin": int(max_idx),
                "t_inicio": tiempo.iloc[min_idx],
                "t_fin": tiempo.iloc[max_idx],
                "temp_inicio": float(signal[min_idx]),
                "temp_pico": float(signal[max_idx]),
            })
        return rampas

    def evaluar_alertas_objetivo(self, rampas: List[Dict], objetivo: float) -> List[Dict]:
        alertas = []
        for r in rampas:
            if r["temp_pico"] < objetivo - self.delta_objetivo:
                r["tipo"] = "NO_ALCANZA_OBJETIVO"
                r["objetivo"] = objetivo
                r["deficit"] = round(objetivo - r["temp_pico"], 2)
                alertas.append(r)
        return alertas

    def identificar_zona(self, nombre_tabla: str, tipo: str) -> Optional[str]:
        nombre_up = nombre_tabla.upper()
        if tipo == "PC":
            limits = self.limites_pc
        else:
            limits = self.limites_enf
            
        for k in limits:
            if k in nombre_up:
                return k
        return None

    def _procesar_señales(self, df: pd.DataFrame, señales: List[str], tipo: str) -> Dict[str, List[Dict]]:
        alertas_por_señal = {}
        for señal in señales:
            zona = self.identificar_zona(señal, tipo)
            if zona is None:
                alertas_por_señal[señal] = []
                continue

            grupo = df[df['tabla'] == señal].copy()
            grupo['TIEMPO'] = pd.to_datetime(grupo['TIEMPO'])
            grupo = grupo.sort_values('TIEMPO').reset_index(drop=True)

            if grupo.empty:
                continue

            signal = pd.to_numeric(grupo['DATO'], errors='coerce').values.astype(np.float64)
            tiempo = grupo['TIEMPO']

            # Rellenar NaN
            signal_interp = pd.Series(signal).interpolate().values
            # Manejar caso de nans restantes si interpolate falla al inicio
            signal_interp = np.nan_to_num(signal_interp)

            min_peaks, max_peaks = self.detectar_picos(signal_interp)
            rampas = self.extraer_rampas(signal_interp, tiempo, min_peaks, max_peaks)

            if tipo == "PC":
                objetivo = self.limites_pc[zona]["objetivo"]
                alertas = self.evaluar_alertas_objetivo(rampas, objetivo)
            else:
                objetivo_ini = self.limites_enf[zona]["ini"]
                alertas = self.evaluar_alertas_objetivo(rampas, objetivo_ini)

            alertas_por_señal[señal] = alertas
        return alertas_por_señal

    def _ref_lines(self, tipo: str) -> List[Dict]:
        if tipo == "PC":
            return [
                {"y": 265, "label": "PC1 → 265°C",  "color": "steelblue",  "ls": "--"},
                {"y": 390, "label": "PC2 → 390°C",  "color": "darkorange", "ls": "--"},
                {"y": 525, "label": "PC3 → 525°C",  "color": "green",      "ls": "--"},
                {"y": 520, "label": "Curv → 520°C", "color": "purple",     "ls": ":"},
            ]
        else:
            return [
                {"y": 480, "label": "E1 ini 480°C", "color": "red",       "ls": "--"},
                {"y": 365, "label": "E1 fin 365°C", "color": "red",       "ls": ":"},
                {"y": 340, "label": "E2 ini 340°C", "color": "royalblue", "ls": "--"},
                {"y": 260, "label": "E2 fin 260°C", "color": "royalblue", "ls": ":"},
                {"y": 240, "label": "E3 ini 240°C", "color": "seagreen",  "ls": "--"},
                {"y": 120, "label": "E3 fin 120°C", "color": "seagreen",  "ls": ":"},
            ]

    def _graficar(self, df: pd.DataFrame, señales: List[str], alertas_por_señal: Dict[str, List[Dict]], 
                  tipo: str, horno: str, start_time: str, end_time: str) -> plt.Figure:
        
        tipo_label = "Precalentamientos" if tipo == "PC" else "Enfriamientos"
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(16, 10), sharex=True)
        fig.suptitle(f"Auditoría de Recetas – {horno} – {tipo_label}\n{start_time}  →  {end_time}", fontsize=14, fontweight="bold")

        cmap = plt.colormaps["tab10"]
        colores = {s: cmap(i % 10) for i, s in enumerate(señales)}

        # Subplot 1
        ax1.set_ylabel("Temperatura (°C)", fontsize=11)
        ax1.set_title("Señales de temperatura y alertas de objetivo", fontsize=11)
        ax1.grid(True, linestyle="--", alpha=0.5)

        ref_lines = self._ref_lines(tipo)
        for rl in ref_lines:
            ax1.axhline(y=rl["y"], color=rl["color"], linestyle=rl["ls"], alpha=0.55, linewidth=1.4, label=rl["label"])

        total_alertas = 0
        for señal in señales:
            grupo = df[df['tabla'] == señal].copy()
            grupo['TIEMPO'] = pd.to_datetime(grupo['TIEMPO'])
            grupo = grupo.sort_values('TIEMPO')

            signal = pd.to_numeric(grupo['DATO'], errors='coerce')
            color = colores[señal]
            linestyle = "--" if "setpoint" in señal.lower() else "-"
            
            ax1.plot(grupo['TIEMPO'], signal, label=señal[:35], color=color, linewidth=1.8, linestyle=linestyle, alpha=0.85)

            alertas = alertas_por_señal.get(señal, [])
            total_alertas += len(alertas)

            for a in alertas:
                ax1.annotate(f"↓{a['deficit']:.0f}°C", xy=(a["t_fin"], a["temp_pico"]), xytext=(0, 12), 
                             textcoords="offset points", fontsize=7, color="red", ha="center",
                             arrowprops=dict(arrowstyle="->", color="red", lw=1.2))
                ax1.scatter(a["t_fin"], a["temp_pico"], color="red", s=70, zorder=6, marker="v", edgecolors="darkred", linewidths=1.2)

        ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=4, fontsize=7, framealpha=0.8)
        ax1.set_ylim(bottom=0, top=700)

        # Subplot 2
        ax2.set_xlabel("Tiempo", fontsize=11)
        ax2.set_ylabel("Déficit respecto al objetivo (°C)", fontsize=11)
        ax2.set_title(f"Déficit de temperatura en rampas – Total alertas: {total_alertas}", fontsize=11)
        ax2.grid(True, linestyle="--", alpha=0.5)
        ax2.axhline(y=0, color="black", linewidth=0.8)

        for señal in señales:
            alertas = alertas_por_señal.get(señal, [])
            color = colores[señal]
            for a in alertas:
                ax2.bar(a["t_fin"], a["deficit"], width=timedelta(minutes=3), color=color, alpha=0.75, edgecolor="darkred", label=señal[:20])
                ax2.text(a["t_fin"], a["deficit"] + 0.5, f"{a['deficit']:.1f}°", ha="center", va="bottom", fontsize=7, color="darkred")

        handles, labels = ax2.get_legend_handles_labels()
        by_label = dict(zip(labels, handles))
        if by_label:
            ax2.legend(by_label.values(), by_label.keys(), loc="upper right", fontsize=7)

        ax2.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        ax2.xaxis.set_major_locator(mdates.HourLocator(interval=1))
        fig.autofmt_xdate(rotation=30)
        plt.tight_layout()
        return fig

    def analizar_periodo(self, horno_key: str, start_time: str, end_time: str):
        horno_id = self.hornos_dict.get(horno_key, horno_key) # Usa el ID mapeado o el key si no existe
        df = self.get_datos(horno_id, start_time, end_time)
        
        if df.empty:
            return None, None, {"status": "No data"}

        filtro_pc  = r'(?i)(PC1|PC2|PC3|PC4|PC5|Curv|zona1|techocentro)'
        filtro_enf = r'(?i)(E1|E2|E3|E4|ENF1|ENF2|ENF3|ENF4|Curv|zona1|techocentro)'

        señales_pc  = [s for s in df['tabla'].unique() if re.search(filtro_pc,  s)]
        señales_enf = [s for s in df['tabla'].unique() if re.search(filtro_enf, s)]

        alertas_pc  = self._procesar_señales(df, señales_pc,  tipo="PC")
        alertas_enf = self._procesar_señales(df, señales_enf, tipo="ENF")

        fig_pc  = self._graficar(df, señales_pc,  alertas_pc,  tipo="PC", horno=horno_id, start_time=start_time, end_time=end_time)
        fig_enf = self._graficar(df, señales_enf, alertas_enf, tipo="ENF", horno=horno_id, start_time=start_time, end_time=end_time)

        resumen = {
            "horno": horno_id,
            "periodo_inicio": start_time,
            "periodo_fin": end_time,
            "señales_PC": len(señales_pc),
            "señales_ENF": len(señales_enf),
            "total_alertas_PC": sum(len(v) for v in alertas_pc.values()),
            "total_alertas_ENF": sum(len(v) for v in alertas_enf.values()),
        }
        return fig_pc, fig_enf, resumen

    def copy_to_container(self, local_path: str, container: str = "ms_botwhatsapp-ms-bot-whatsapp-1", container_base: str = "/usr/src/app/imagenes") -> str:
        """Copia un archivo local al contenedor Docker y devuelve la ruta interna."""
        if not os.path.isfile(local_path):
            raise FileNotFoundError(f"No existe en host: {local_path}")

        subdir = os.path.basename(os.path.dirname(local_path))
        target_dir = os.path.join(container_base, subdir).replace("\\", "/")

        # Crear directorio con permisos de root para evitar errores
        try:
            subprocess.run(["docker", "exec", "-u", "root", container, "mkdir", "-p", target_dir], check=True)
        except subprocess.CalledProcessError:
             # Fallback: intentar sin usuario root si falla, o si el contenedor no lo soporta
            subprocess.run(["docker", "exec", container, "mkdir", "-p", target_dir], check=True)
            
        dest_spec = f"{container}:{target_dir.rstrip('/')}/{os.path.basename(local_path)}"
        subprocess.run(["docker", "cp", local_path, dest_spec], check=True)

        return f"{target_dir.rstrip('/')}/{os.path.basename(local_path)}"

    def ejecutar(self, horno_key: str = 'h2'):
        """Método principal para ejecutar la auditoría."""
        end_dt   = datetime.now()
        start_dt = end_dt - timedelta(hours=self.ventana_horas)

        start_str = start_dt.strftime("%Y-%m-%d %H:%M:%S")
        end_str   = end_dt.strftime("%Y-%m-%d %H:%M:%S")

        print(f"[{datetime.now():%H:%M:%S}] Iniciando auditoría – {horno_key}")
        print(f"  Período: {start_str}  →  {end_str}")

        print(f"[{datetime.now():%H:%M:%S}] Obteniendo y analizando datos...")
        fig_pc, fig_enf, resumen = self.analizar_periodo(horno_key, start_str, end_str)

        if fig_pc is None:
            print("No se generaron gráficos debido a falta de datos.")
            return

        # ts = end_dt.strftime(self.timestamp_fmt) # No timestamp
        # Nombres fijos para sobreescribir
        path_pc  = os.path.join(self.output_dir, f"auditoria_PC_{horno_key}.png")
        path_enf = os.path.join(self.output_dir, f"auditoria_ENF_{horno_key}.png")

        print(f"[{datetime.now():%H:%M:%S}] Guardando gráficos...")
        fig_pc.savefig(path_pc,  dpi=150, bbox_inches="tight")
        fig_enf.savefig(path_enf, dpi=150, bbox_inches="tight")

        plt.close(fig_pc)
        plt.close(fig_enf)

        print("\n── RESUMEN ─────────────────────────────")
        for k, v in resumen.items():
            print(f"  {k:30s}: {v}")
        print(f"\n  Gráfico PC  → {path_pc}")
        print(f"  Gráfico ENF → {path_enf}")
        print("────────────────────────────────────────")
        
        # Enviar por WhatsApp
        print(f"[{datetime.now():%H:%M:%S}] Intentando enviar por WhatsApp...")
        try:
            bot = BotWhatsapp(grupo="Gestión Hornos") # Ajustar grupo si es necesario
            
            # Copiar PC
            print(f"[{datetime.now():%H:%M:%S}] Copiando gráfico PC al contenedor...")
            remote_pc = self.copy_to_container(path_pc)
            msg_pc = f"Auditoría Recetas PC - {horno_key}\nPeriodo: {start_str} a {end_str}\nAlertas PC: {resumen['total_alertas_PC']}"
            print(f"[{datetime.now():%H:%M:%S}] Enviando mensaje PC...")
            bot.enviar_mensaje(msg_pc, ruta_archivo_local=remote_pc)
            
            # Copiar ENF
            print(f"[{datetime.now():%H:%M:%S}] Copiando gráfico ENF al contenedor...")
            remote_enf = self.copy_to_container(path_enf)
            msg_enf = f"Auditoría Recetas ENF - {horno_key}\nPeriodo: {start_str} a {end_str}\nAlertas ENF: {resumen['total_alertas_ENF']}"
            print(f"[{datetime.now():%H:%M:%S}] Enviando mensaje ENF...")
            bot.enviar_mensaje(msg_enf, ruta_archivo_local=remote_enf)
            
            print(f"[{datetime.now():%H:%M:%S}] ✅ Mensajes de WhatsApp enviados correctamente.")
        except Exception as e:
            print(f"[{datetime.now():%H:%M:%S}] ❌ Error al enviar WhatsApp: {e}")

if __name__ == "__main__":
    auditor = RecetasSetpoint()
    auditor.ejecutar('h2')