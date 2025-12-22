"""
Módulo de análisis de temperaturas para hornos industriales.

Provee dos analizadores:

- `HornoBatchAnalyzer`: pensado para una señal por ejecución (modo “batch”).
  Carga datos, detecta inactividad térmica por estabilidad local, agrega
  inactividad por día y (si aplica) cuenta ciclos térmicos.

- `HornoContinuoAnalyzer`: hereda del anterior y desactiva el conteo de ciclos.
  Útil para hornos continuos. Puede usarse junto con el modo multi-gráfica
  para evaluar todas las señales de un horno.

Entradas de datos esperadas
---------------------------
- `queries_tab(ini: str, fin: str, horno: str) -> str`:
    Devuelve una consulta SQL (string) que produce un DataFrame con al menos:
    ['tabla', 'TIEMPO', 'DATO'].

- `SqlUtilities.get_database_mtto(query: str) -> pandas.DataFrame`:
    Ejecuta la consulta y retorna el DataFrame.

Supuestos y notas
-----------------
- La zona horaria de `datetime.now()` debe ser controlada externamente si se
  requiere precisión TZ. Este módulo no aplica conversiones TZ.
- La detección de inactividad es local: un punto se considera “estable” si
  su temperatura y tiempo difieren poco respecto a sus vecinos inmediatos.
- Este módulo puede escalar automáticamente datos para hornos específicos
  (ver `SCALE_MAP`) y excluir señales por horno (ver `EXCLUDE_MAP`).
"""


from __future__ import annotations
from functions.mongo_connector import MongoConnector
from functions.alerta_whatsapp import BotWhatsapp
from functions.sql_utilities import SqlUtilities
from queries_VW_Sensores import queries_tab
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
import subprocess
import re
import os


class HornoBatchAnalyzer:
    """
    Analizador de inactividad y ciclos térmicos para un horno.

    Flujo típico:
    1) Carga datos desde SQL para un intervalo (turno actual o últimas 24 h).
    2) Aplica escalado opcional por horno y exclusión de señales.
    3) Detecta puntos inactivos por estabilidad local (temperatura y tiempo).
    4) Agrega duración total inactiva y por día.
    5) (Opcional) Cuenta ciclos térmicos si los parámetros están configurados.

    Parámetros
    ----------
    horno_id : str
        Identificador del horno tal como lo usa `queries_tab`.
    temp_threshold : float, opcional
        Umbral de variación de temperatura (°C) para considerar un punto
        “estable” respecto de sus vecinos. Típico: 2–5 °C.
    time_threshold_min : float, opcional
        Umbral de vecindad temporal (min) entre el punto y sus vecinos.
        Se convierte a nanosegundos internamente.
    neighbors : int, opcional
        Número de muestras a izquierda y derecha para evaluar estabilidad local.
    inactive_temp_threshold : float, opcional
        Umbral absoluto (°C). Un punto estable con T < umbral se considera inactivo.
    min_cycle_duration_hours : float, opcional
        Duración mínima para considerar un ciclo térmico válido.
    cycle_threshold_temp : float, opcional
        Umbral que separa temperaturas “altas” (>=) de “bajas” (<=) al contar ciclos.

    Atributos principales
    ---------------------
    df_datos : pandas.DataFrame | None
        Serie temporal de UNA señal (una sola `tabla`) con columnas auxiliares:
        'TIEMPO_ORIGINAL' (datetime) y 'TIEMPO_NUM' (int64 ns).
    inactive_points : list[int]
        Índices de puntos estables por vecindario.
    inactive_under_threshold : list[int]
        Subconjunto de `inactive_points` con temperatura < `inactive_temp_threshold`.
    total_inactive_time_minutes : float
        Minutos totales de inactividad sumando tramos contiguos.
    daily_inactive_df : pandas.DataFrame | None
        Inactividad agregada por día: ['Date','Inactive_Duration_Minutes'].
    cycle_count : int
        Número de ciclos térmicos completos detectados.
    average_cycle_time : float
        Tiempo promedio entre ciclos = total_inactive_time_minutes / cycle_count.
    start_date, end_date : str | None
        Intervalo analizado en formato '%Y-%m-%d %H:%M:%S'.

    Excepciones
    -----------
    ValueError
        - Si no se reciben datos.
        - Si faltan columnas esperadas.
    """

    def __init__(
        self,
        horno_id: str,
        temp_threshold: float = 2,
        time_threshold_min: float = 500,
        neighbors: int = 5,
        inactive_temp_threshold: float = 80,
        min_cycle_duration_hours: float = 10,
        cycle_threshold_temp: float = 60,
        inactive_temp_min_threshold: float = 150,
    ) -> None:
        # Configuración principal
        self.SCALE_MAP = {"01-HCV001": 0.1, "H1": 0.1}
        self.EXCLUDE_MAP = {
            "01-HCV001": [r"^PC1_"],  # H1: quitar PC1_*
            "H1": [r"^PC1_"],
            "01-HCV002": [r"^E4_"],  # H2: quitar E4_*
            "H2": [r"^E4_"],
        }
        self.horno_id: str = horno_id
        self.temp_threshold: float = float(temp_threshold)
        self.time_threshold: float = float(time_threshold_min) * 60.0 * 1e9  # min → ns
        self.neighbors: int = int(neighbors)
        self.inactive_temp_threshold: float = float(inactive_temp_threshold)  # upper bound
        self.inactive_temp_min_threshold: float = float(inactive_temp_min_threshold)  # lower bound
        self.min_cycle_duration: timedelta = timedelta(hours=min_cycle_duration_hours)
        self.cycle_threshold_temp: float = float(cycle_threshold_temp)

        # Resultados
        self.df_datos: Optional[pd.DataFrame] = None
        self.inactive_points: list[int] = []
        self.inactive_under_threshold: list[int] = []
        self.total_inactive_time_minutes: float = 0.0
        self.cycle_count: int = 0
        self.average_cycle_time: float = 0.0
        self.daily_inactive_df: Optional[pd.DataFrame] = None
        self.start_date: Optional[str] = None
        self.end_date: Optional[str] = None
        self.tiempo_total_perdido_minutos: float = 0.0
        self.tiempo_total_perdido: timedelta = timedelta(0)

        # Flujo de trabajo
        self.load_data()
        self.analyze()

    # --------------------------------------------------------------------- #
    # Utilidades internas
    # --------------------------------------------------------------------- #

    def _apply_scale(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Escala la columna 'DATO' según `SCALE_MAP` para el horno actual.

        Parámetros
        ----------
        df : pandas.DataFrame
            DataFrame de entrada con columna 'DATO'.

        Retorna
        -------
        pandas.DataFrame
            DataFrame con 'DATO' escalado si aplica.

        Notas
        -----
        - No modifica otras columnas.
        - Si el horno no está en `SCALE_MAP`, no hace cambios.
        """
        hid = (self.horno_id or "").upper().strip().rstrip(":")
        factor = self.SCALE_MAP.get(hid)
        if factor and "DATO" in df.columns:
            df["DATO"] = df["DATO"].astype(float) * factor
        return df

    @staticmethod
    def _norm_id(hid: str) -> str:
        """Normaliza el identificador del horno a MAYÚSCULAS sin ':' al final."""
        return (hid or "").upper().strip().rstrip(":")

    def _apply_excludes(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Excluye filas cuya `tabla` haga match con patrones definidos por horno.

        Parámetros
        ----------
        df : pandas.DataFrame
            DataFrame con columna 'tabla'.

        Retorna
        -------
        pandas.DataFrame
            DataFrame filtrado.

        Notas
        -----
        - Usa `EXCLUDE_MAP` por horno. Si no hay patrones, retorna el DataFrame original.
        """
        if df is None or df.empty or "tabla" not in df.columns:
            return df
        pats = []
        hid = self._norm_id(self.horno_id)
        for k, v in self.EXCLUDE_MAP.items():
            if self._norm_id(k) == hid:
                pats = v
                break
        if not pats:
            return df
        pat = "(?:" + "|".join(pats) + ")"
        return df[~df["tabla"].astype(str).str.contains(pat, regex=True)].copy()

    @staticmethod
    def _turno_actual_bounds(
        ahora: datetime,
    ) -> Tuple[Optional[str], Optional[str], datetime]:
        """
        Calcula el [inicio, fin] del turno en curso según reglas horarias.

        Retorna
        -------
        (ini_str, fin_str, ahora) : tuple[str | None, str | None, datetime]
            Fechas formateadas '%Y-%m-%d %H:%M:%S' y la marca `ahora`.

        Notas
        -----
        - Si no se determina un turno válido, ini_str/fin_str son None.
        """
        dia_semana = ahora.weekday()  # 0=Lunes ... 6=Domingo

        if dia_semana == 0 and ahora.hour >= 21:
            ini = ahora.replace(hour=21, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=8)
        elif dia_semana in [1, 2, 3, 4, 5] and ahora.hour >= 20:
            ini = ahora.replace(hour=20, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=9)
        elif (
            dia_semana == 0
            and ahora >= ahora.replace(hour=5)
            and ahora < ahora.replace(hour=13)
        ):
            ini = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=8)
        elif (
            dia_semana in [1, 2, 3, 4]
            and ahora >= ahora.replace(hour=5)
            and ahora < ahora.replace(hour=12, minute=30)
        ):
            ini = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=7, minutes=30)
        elif (
            dia_semana == 5
            and ahora >= ahora.replace(hour=5)
            and ahora < ahora.replace(hour=11)
        ):
            ini = ahora.replace(hour=5, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=6)
        elif (
            dia_semana == 0
            and ahora >= ahora.replace(hour=13)
            and ahora < ahora.replace(hour=21)
        ):
            ini = ahora.replace(hour=13, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=8)
        elif (
            dia_semana in [1, 2, 3, 4]
            and ahora >= ahora.replace(hour=12, minute=30)
            and ahora < ahora.replace(hour=20)
        ):
            ini = ahora.replace(hour=12, minute=30, second=0, microsecond=0)
            fin = ini + timedelta(hours=7, minutes=30)
        elif (
            dia_semana == 5
            and ahora >= ahora.replace(hour=11)
            and ahora < ahora.replace(hour=17)
        ):
            ini = ahora.replace(hour=11, minute=0, second=0, microsecond=0)
            fin = ini + timedelta(hours=6)
        elif ahora.hour < 5:
            ayer = ahora - timedelta(days=1)
            if ayer.weekday() in [1, 2, 3, 4, 5]:
                ini = ayer.replace(hour=20, minute=0, second=0, microsecond=0)
                fin = ini + timedelta(hours=9)
            elif ayer.weekday() == 0:
                ini = ayer.replace(hour=21, minute=0, second=0, microsecond=0)
                fin = ini + timedelta(hours=8)
            else:
                return None, None, ahora
        else:
            return None, None, ahora

        return (
            ini.strftime("%Y-%m-%d %H:%M:%S"),
            fin.strftime("%Y-%m-%d %H:%M:%S"),
            ahora,
        )

    def _normalize_date_inputs(self) -> Tuple[str, str]:
        """
        Determina el intervalo de consulta.

        Retorna
        -------
        (start, end) : tuple[str, str]
            Turno actual si aplica, de lo contrario últimas 24 horas.
        """
        ahora = datetime.now()
        ini, fin, _ = self._turno_actual_bounds(ahora)
        if ini is None or fin is None:
            fin_dt = ahora
            ini_dt = fin_dt - timedelta(days=1)
            ini = ini_dt.strftime("%Y-%m-%d %H:%M:%S")
            fin = fin_dt.strftime("%Y-%m-%d %H:%M:%S")

        self.start_date, self.end_date = ini, fin
        return ini, fin

    # --------------------------------------------------------------------- #
    # Capa de datos
    # --------------------------------------------------------------------- #

    def obtener_datos_sensores(self, ini: str, fin: str, horno: str) -> pd.DataFrame:
        """
        Ejecuta la consulta SQL y normaliza tipos básicos.

        Parámetros
        ----------
        ini, fin : str
            Rango temporal en formato '%Y-%m-%d %H:%M:%S'.
        horno : str
            Identificador del horno.

        Retorna
        -------
        pandas.DataFrame
            DataFrame con columnas como mínimo: ['tabla','TIEMPO','DATO'].

        Post-proceso
        ------------
        - Aplica escalado por horno si corresponde (`SCALE_MAP`).
        - Reemplaza ceros por NaN y realiza interpolación lineal en columnas numéricas.

        Notas
        -----
        - `queries_tab` debe devolver un string SQL. Si no hay datos, se retorna
          DataFrame vacío.
        """
        query = queries_tab(ini, fin, horno)
        df = SqlUtilities.get_database_mtto(query)
        if df is None:
            return pd.DataFrame()

        # ⇩ aplicar factor por horno antes de interpolar
        df = self._apply_scale(df)

        df = df.replace(0, np.nan).infer_objects(copy=False)
        num_cols = df.select_dtypes(include=["number"]).columns
        if len(num_cols) > 0:
            df[num_cols] = df[num_cols].interpolate(method="linear")
        return df

    def load_data(self) -> None:
        """
        Carga y configura `self.df_datos` con una sola señal (`tabla`).

        Pasos
        -----
        1) Resuelve ventana temporal.
        2) Obtiene datos vía SQL.
        3) Valida columnas requeridas.
        4) Ordena por tiempo y aplica exclusiones por horno.
        5) Toma la PRIMERA `tabla` disponible y crea columnas auxiliares de tiempo.

        Lanza
        -----
        ValueError si no hay datos o faltan columnas esperadas.
        """
        start_dt, end_dt = self._normalize_date_inputs()
        df = self.obtener_datos_sensores(start_dt, end_dt, self.horno_id)

        if df.empty:
            raise ValueError(
                "No se recibieron datos del SQL para el rango/horno dados."
            )
        esperadas = {"tabla", "TIEMPO", "DATO"}
        if not esperadas.issubset(df.columns):
            raise ValueError(
                "El dataset no contiene columnas esperadas: 'tabla', 'TIEMPO', 'DATO'."
            )

        df = df.sort_values("TIEMPO").reset_index(drop=True)
        df = self._apply_excludes(df)
        # Selección de una única señal (primera 'tabla' disponible).
        primera_tabla = df["tabla"].iloc[0]
        self.df_datos = df[df["tabla"] == primera_tabla].copy()

        # Columnas auxiliares de tiempo
        self.df_datos["TIEMPO_ORIGINAL"] = pd.to_datetime(self.df_datos["TIEMPO"])
        self.df_datos["TIEMPO"] = pd.to_datetime(self.df_datos["TIEMPO"])
        self.df_datos["TIEMPO_NUM"] = self.df_datos["TIEMPO"].view(
            "int64"
        )  # ns desde epoch

    # --------------------------------------------------------------------- #
    # Lógica de análisis
    # --------------------------------------------------------------------- #

    def detect_inactive_points(self) -> None:
        """
        Detect inactive points by local stability in temperature and time.

        Stability rule:
        Index i is “stable” if it has at least one neighbor on each side
        (count = self.neighbors) and ALL those neighbors satisfy:
            |ΔT| < self.temp_threshold  AND  |Δt| < self.time_threshold (ns)

        Inactivity rule:
        If a lower bound is provided (self.inactive_temp_min_threshold),
        mark as inactive when  low <= T[i] <= high.
        Otherwise, use the legacy rule T[i] < high (self.inactive_temp_threshold).

        Side effects:
        - Populates self.inactive_points (indices stable by neighborhood)
        - Populates self.inactive_under_threshold (subset within temperature band)
        - Updates aggregate times via self.calculate_inactive_time()
        """
        self.inactive_points = []
        self.inactive_under_threshold = []

        n = len(self.df_datos) if self.df_datos is not None else 0
        if n == 0:
            return

        datos_temp = self.df_datos["DATO"].astype(float).to_numpy()
        datos_time = self.df_datos["TIEMPO_NUM"].astype("int64").to_numpy()

        for i in range(n):
            left_start, left_end = max(0, i - self.neighbors), i
            right_start, right_end = i + 1, min(n, i + 1 + self.neighbors)

            # Need at least one neighbor on each side
            if left_end - left_start == 0 or right_end - right_start == 0:
                continue

            current_temp = float(datos_temp[i])
            current_time = int(datos_time[i])

            temp_diff_left = np.abs(datos_temp[left_start:left_end] - current_temp)
            temp_diff_right = np.abs(datos_temp[right_start:right_end] - current_temp)

            time_diff_left = np.abs(datos_time[left_start:left_end] - current_time)
            time_diff_right = np.abs(datos_time[right_start:right_end] - current_time)

            if (
                np.all(temp_diff_left < self.temp_threshold)
                and np.all(temp_diff_right < self.temp_threshold)
                and np.all(time_diff_left < self.time_threshold)
                and np.all(time_diff_right < self.time_threshold)
            ):
                self.inactive_points.append(i)

        # Temperature band selection
        lo = getattr(self, "inactive_temp_min_threshold", None)
        hi = float(self.inactive_temp_threshold)

        # If misconfigured (lo > hi), swap to keep a valid band
        if lo is not None:
            lo = float(lo)
            if lo > hi:
                lo, hi = hi, lo

        if lo is None:
            # Legacy behavior: inactive if T < high
            self.inactive_under_threshold = [
                i for i in self.inactive_points
                if float(self.df_datos["DATO"].iloc[i]) < hi
            ]
        else:
            # Band behavior: inactive if low <= T <= high
            self.inactive_under_threshold = [
                i for i in self.inactive_points
                if lo <= float(self.df_datos["DATO"].iloc[i]) <= hi
            ]

        self.calculate_inactive_time()


    def calculate_inactive_time(self) -> None:
        """
        Calcula minutos totales de inactividad y su agregación diaria.

        Regla de agrupación
        -------------------
        - Indices contiguos (i, i+1, ...) forman un tramo.
        - Duración tramo = (t_fin - t_ini) en minutos.
        """
        total_time = 0.0
        daily_times: list[tuple[pd.Timestamp.date, float]] = []

        if self.inactive_under_threshold:
            idxs = np.array(self.inactive_under_threshold, dtype=int)
            splits = np.where(np.diff(idxs) > 1)[0] + 1
            groups = np.split(idxs, splits)

            for group in groups:
                if group.size == 0:
                    continue
                start_idx, end_idx = int(group[0]), int(group[-1])
                start_time = int(self.df_datos["TIEMPO_NUM"].iloc[start_idx])
                end_time = int(self.df_datos["TIEMPO_NUM"].iloc[end_idx])
                duration_min = (end_time - start_time) / (60.0 * 1e9)  # minutos
                total_time += duration_min

                date = self.df_datos["TIEMPO_ORIGINAL"].iloc[start_idx].date()
                daily_times.append((date, duration_min))

        self.total_inactive_time_minutes = float(total_time)
        self.tiempo_total_perdido_minutos = float(total_time)
        self.tiempo_total_perdido = timedelta(minutes=float(total_time))

        self.daily_inactive_df = pd.DataFrame(
            daily_times, columns=["Date", "Inactive_Duration_Minutes"]
        )
        if not self.daily_inactive_df.empty:
            self.daily_inactive_df = self.daily_inactive_df.groupby(
                "Date", as_index=False
            )["Inactive_Duration_Minutes"].sum()
            self.daily_inactive_df["Inactive_Duration_Minutes"] = (
                self.daily_inactive_df["Inactive_Duration_Minutes"].round(2)
            )


    def count_cycles(self) -> None:
        """
        Cuenta ciclos térmicos completos.

        Definición de ciclo
        -------------------
        - Inicio: T >= `cycle_threshold_temp`.
        - Fin: T <= `cycle_threshold_temp`.
        - Válido si duración >= `min_cycle_duration`.
        """
        in_cycle = False
        start_time: Optional[pd.Timestamp] = None
        self.cycle_count = 0

        for _, row in self.df_datos.iterrows():
            temp = float(row["DATO"])
            time = pd.to_datetime(row["TIEMPO_ORIGINAL"])

            if not in_cycle and temp >= self.cycle_threshold_temp:
                in_cycle = True
                start_time = time
            elif in_cycle and temp <= self.cycle_threshold_temp:
                if (
                    start_time is not None
                    and (time - start_time) >= self.min_cycle_duration
                ):
                    self.cycle_count += 1
                in_cycle = False
                start_time = None

        self.average_cycle_time = (
            self.total_inactive_time_minutes / self.cycle_count
            if self.cycle_count > 0
            else 0.0
        )

    def analyze(self) -> None:
        """Ejecuta la detección de inactividad y el conteo de ciclos."""
        self.detect_inactive_points()
        self.count_cycles()

    # --------------------------------------------------------------------- #
    # Presentación de resultados
    # --------------------------------------------------------------------- #

    def print_results(self) -> None:
        """
        Imprime métricas principales del análisis en consola.

        Incluye
        -------
        - Horno e intervalo analizado.
        - Conteo de puntos inactivos.
        - Minutos totales inactivos.
        - Promedio por día si existe.
        - Conteo de ciclos y tiempo promedio entre ciclos.
        """
        print(f"\n{'='*50}")
        print(f"Análisis para horno: {self.horno_id}")
        print(f"Período: {self.start_date} a {self.end_date}")
        print(f"Total puntos inactivos: {len(self.inactive_under_threshold)}")
        print(f"Tiempo total inactivo: {self.total_inactive_time_minutes:.2f} minutos")

        if self.daily_inactive_df is not None and not self.daily_inactive_df.empty:
            print("\nTiempo inactivo por día:")
            print(self.daily_inactive_df)
        else:
            print("\nNo se detectaron períodos inactivos")
        print("=" * 50)

    def agrupar_alertas_desviacion(
        self,
        desviaciones_df: pd.DataFrame,
        max_gap_min: int = 5,
        zona_regex: str = r"(Zona\d+|Techo)",
        min_duracion_min: float = 0.0,
    ) -> pd.DataFrame:
        """
        Agrupa puntos de alerta consecutivos en episodios por señal y tipo, y calcula métricas agregadas.
        Ahora incluye la temperatura promedio del episodio en la columna 'temp_prom'.

        Parámetros
        ----------
        desviaciones_df : pandas.DataFrame
            Requiere: ['TIEMPO','señal_control','tipo_alerta','desviacion',
                    'DATO_setpoint','DATO_control'].
        max_gap_min : int
            Máxima separación en minutos entre puntos consecutivos para el mismo episodio.
        zona_regex : str
            Patrón para extraer la ZONA desde 'señal_control'.
        min_duracion_min : float
            Filtra episodios con duración menor a este umbral.

        Retorna
        -------
        pandas.DataFrame
            Columnas:
            ['señal_control','tipo_alerta','ZONA','t_inicio','t_fin','duracion_min',
            'n_puntos','desviacion_max','desviacion_prom','setpoint_prom',
            'control_max','control_min','temp_prom']
        """
        cols_out = [
            "señal_control", "tipo_alerta", "ZONA",
            "t_inicio", "t_fin", "duracion_min", "n_puntos",
            "desviacion_max", "desviacion_prom", "setpoint_prom",
            "control_max", "control_min",
            "temp_prom"  # NUEVO: temperatura promedio del episodio
        ]

        req_cols = {
            "TIEMPO", "señal_control", "tipo_alerta",
            "desviacion", "DATO_setpoint", "DATO_control"
        }
        if desviaciones_df is None or desviaciones_df.empty:
            return pd.DataFrame(columns=cols_out)
        if not req_cols.issubset(desviaciones_df.columns):
            return pd.DataFrame(columns=cols_out)

        df = desviaciones_df.copy()
        df["TIEMPO"] = pd.to_datetime(df["TIEMPO"])
        df = df.sort_values(["señal_control", "tipo_alerta", "TIEMPO"]).reset_index(drop=True)

        episodios = []
        for (senial, tipo), g in df.groupby(["señal_control", "tipo_alerta"], sort=False):
            g = g.sort_values("TIEMPO").reset_index(drop=True)

            # Corte de episodios por gap de tiempo
            gaps = g["TIEMPO"].diff().gt(pd.Timedelta(minutes=max_gap_min)).fillna(True)
            g["episodio_id"] = gaps.cumsum()

            for _, h in g.groupby("episodio_id", sort=False):
                if h.empty:
                    continue
                t0 = h["TIEMPO"].iloc[0]
                t1 = h["TIEMPO"].iloc[-1]

                # Cadencia mediana para cubrir el ancho del último punto
                diffs = h["TIEMPO"].diff().dropna()
                cad_min = (diffs.dt.total_seconds().median() / 60.0) if not diffs.empty else 0.0
                dur_min = max((t1 - t0).total_seconds() / 60.0 + cad_min, cad_min)

                m = re.search(zona_regex, str(senial))
                zona = m.group(1) if m else "ZonaDesconocida"

                episodio = {
                    "señal_control": senial,
                    "tipo_alerta": tipo,
                    "ZONA": zona,
                    "t_inicio": t0,
                    "t_fin": t1,
                    "duracion_min": round(float(dur_min), 1),
                    "n_puntos": int(len(h)),
                    "desviacion_max": float(h["desviacion"].abs().max()),
                    "desviacion_prom": float(h["desviacion"].mean()),
                    "setpoint_prom": float(h["DATO_setpoint"].mean()),
                    "control_max": float(h["DATO_control"].max()),
                    "control_min": float(h["DATO_control"].min()),
                    "temp_prom": float(h["DATO_control"].mean())
                }
                episodios.append(episodio)

        res = pd.DataFrame(episodios, columns=cols_out)
        if res.empty:
            return res

        if min_duracion_min and min_duracion_min > 0:
            res = res[res["duracion_min"] >= float(min_duracion_min)]

        print(f"\nAgrupación de alertas en {len(res)} episodios (gap máximo {max_gap_min} min, filtro >= {min_duracion_min} min)")
        return res.sort_values(["señal_control", "t_inicio"]).reset_index(drop=True)


    def plot_results(self, save_path: Optional[str] = None) -> None:
        """
        Grafica la serie de temperatura de `self.df_datos` y marca inactividad.

        Parámetros
        ----------
        save_path : str | None
            Ruta de archivo para guardar la figura. Si es None, solo muestra.

        Notas
        -----
        - Requiere que `self.df_datos` haya sido configurado previamente.
        - Si `save_path` apunta a un directorio inexistente, Matplotlib lanzará
          FileNotFoundError.
        """
        if self.df_datos is None or self.df_datos.empty:
            print("No hay datos para graficar")
            return

        plt.figure(figsize=(14, 7))
        plt.plot(
            self.df_datos["TIEMPO_ORIGINAL"],
            self.df_datos["DATO"],
            label="Datos de temperatura",
            linewidth=1.5,
        )

        if self.inactive_under_threshold:
            plt.scatter(
                self.df_datos["TIEMPO_ORIGINAL"].iloc[self.inactive_under_threshold],
                self.df_datos["DATO"].iloc[self.inactive_under_threshold],
                label=f"Puntos inactivos (<{self.inactive_temp_threshold}°C)",
            )

        plt.title(f"Datos de temperatura - {self.horno_id}")
        plt.xlabel("Tiempo")
        plt.ylabel("Temperatura (°C)")
        plt.legend()
        plt.grid(True)
        plt.xticks(rotation=45)

        if save_path:
            plt.savefig(save_path, bbox_inches="tight")
            print(f"Gráfico guardado en: {save_path}")
        #plt.show()

    def resolver_ventana_tiempo(
        self, modo: str = "delta", delta_minutos: int = 480
    ) -> Tuple[str, str]:
        """
        Resuelve la ventana temporal del análisis.

        Parámetros
        ----------
        modo : {'delta','turno'}
            'delta' → [ahora - delta_minutos, ahora].
            'turno' → [inicio de turno actual, ahora] o delta si no hay turno.
        delta_minutos : int
            Minutos hacia atrás cuando `modo='delta'` o cuando no hay turno válido.

        Retorna
        -------
        (start_time_str, end_time_str) en '%Y-%m-%d %H:%M:%S'.
        """
        fmt = "%Y-%m-%d %H:%M:%S"
        ahora = datetime.now()
        if modo.lower() == "turno":
            ini, fin, ahora_ref = self._turno_actual_bounds(ahora)
            if ini is None or fin is None:
                start_time = ahora - timedelta(minutes=delta_minutos)
                end_time = ahora
            else:
                start_time = datetime.strptime(ini, fmt)  # ya viene formateado
                end_time = ahora_ref
        else:
            start_time = ahora - timedelta(minutes=delta_minutos)
            end_time = ahora
        return start_time.strftime(fmt), end_time.strftime(fmt)

    # ===== Conversión TM → “desviaciones” (formato esperado por agrupar_alertas_desviacion) =====
    def _tm_to_desviaciones_like(self) -> pd.DataFrame:
        """
        Convert inactive points into a “desviaciones-like” DataFrame.

        Output columns:
        ['TIEMPO','señal_control','tipo_alerta','desviacion',
        'DATO_setpoint','DATO_control']

        Setpoint logic:
        - If a [low, high] band is configured, use the midpoint as DATO_setpoint.
        - Otherwise, use the upper threshold (legacy behavior).
        """
        cols = [
            "TIEMPO",
            "señal_control",
            "tipo_alerta",
            "desviacion",
            "DATO_setpoint",
            "DATO_control",
        ]

        if self.df_datos is None or not self.inactive_under_threshold:
            return pd.DataFrame(columns=cols)

        base = self.df_datos.iloc[self.inactive_under_threshold].copy()
        base["TIEMPO"] = pd.to_datetime(base["TIEMPO"])

        # Signal name for reporting
        if "tabla" in base.columns and not base["tabla"].empty:
            senial = str(base["tabla"].iloc[0])
        else:
            senial = f"{self.horno_id}_TemperaturaControl"

        base["señal_control"] = senial
        base["tipo_alerta"] = "TIEMPO_MUERTO"
        base["DATO_control"] = base["DATO"].astype(float)

        # Compute setpoint from band or upper threshold
        lo = getattr(self, "inactive_temp_min_threshold", None)
        hi = float(self.inactive_temp_threshold)

        if lo is not None:
            lo = float(lo)
            if lo > hi:
                lo, hi = hi, lo
            sp = (lo + hi) / 2.0
        else:
            sp = hi

        base["DATO_setpoint"] = float(sp)
        base["desviacion"] = base["DATO_control"] - base["DATO_setpoint"]

        return base[cols]


    @staticmethod
    def _obtener_id_mongo_alerta(filtro_sector: str = "Salida Hornos"):
        """
        Obtiene el último `_id` en MongoDB para el `Sector` dado.

        Parámetros
        ----------
        filtro_sector : str
            Valor del campo 'Sector' para buscar el último documento.

        Retorna
        -------
        Any | str
            `_id` del último documento o cadena vacía si no existe.
        """
        mc = MongoConnector()
        col = mc.db["AlertasSalidaHornos"]
        doc = mc.get_last_document({"Sector": filtro_sector}, col)
        return doc["_id"] if doc else ""

    def _upsert_tm_mongo_sql(self,
                            df_agrupada: pd.DataFrame,
                            sector: str,
                            merge_gap_min: int = 10) -> None:
        """
        UPSERT de episodios TM en SQL (dbo.SF_TiempoMuerto_Hornos) y Mongo.
        Ahora registra/actualiza la columna 'Temperatura' con el promedio del episodio.

        Regla SQL:
        - INSERT: Temperatura := temp_prom del episodio.
        - UPDATE (extensión/continuidad del último registro): calcula un promedio ponderado
        simple usando los minutos ya acumulados vs los minutos del episodio nuevo.
        Nota: si hay solape parcial, se asume la duración del episodio como contribución.
        """
        if df_agrupada is None or df_agrupada.empty:
            print("[INFO] No hay episodios de TM para upsert")
            return

        mongo = MongoConnector()
        col = mongo.db["AlertasSalidaHornos"]

        for _, r in df_agrupada.iterrows():
            t0 = pd.to_datetime(r["t_inicio"])
            t1 = pd.to_datetime(r["t_fin"])
            fecha_ini = t0.strftime("%Y-%m-%d %H:%M:%S")
            fecha_fin = t1.strftime("%Y-%m-%d %H:%M:%S")
            minutos_nuevo = int(round(float(r.get("duracion_min", 0.0))))
            temp_prom = float(r.get("temp_prom", np.nan))
            temp_str = f"{temp_prom:.1f}" if not np.isnan(temp_prom) else "NULL"

            # Cabinas
            if "tabla" in r:
                cabinas = str(r["tabla"])
            elif "señal_control" in r:
                cabinas = str(r["señal_control"])
            elif "ZONA" in r:
                cabinas = str(r["ZONA"])
            else:
                cabinas = "N/D"

            # Buscar último registro para este horno/cabinas
            q_select = f"""
                SELECT TOP 1 Id, FechaInicio, FechaFin, MinutosInactivo, Temperatura
                FROM SF_TiempoMuerto_Hornos WITH (NOLOCK)
                WHERE Horno='{sector}' AND Cabinas='{cabinas}'
                ORDER BY FechaInicio DESC;
            """
            df_exist = SqlUtilities.get_database_sf(q_select)

            debe_actualizar_sql = False
            id_exist = None
            fecha_ini_exist = None
            fecha_fin_exist = None
            min_inac_exist = None
            temp_exist = None

            if df_exist is not None and not df_exist.empty:
                id_exist = int(df_exist.iloc[0]["Id"])
                fecha_ini_exist = pd.to_datetime(df_exist.iloc[0]["FechaInicio"])
                fecha_fin_exist = pd.to_datetime(df_exist.iloc[0]["FechaFin"])
                min_inac_exist = int(df_exist.iloc[0]["MinutosInactivo"]) if not pd.isna(df_exist.iloc[0]["MinutosInactivo"]) else 0
                temp_exist = float(df_exist.iloc[0]["Temperatura"]) if "Temperatura" in df_exist.columns and not pd.isna(df_exist.iloc[0]["Temperatura"]) else None

                gap_ok = t0 <= (fecha_fin_exist + pd.Timedelta(minutes=merge_gap_min))
                solape_ok = t0 <= fecha_fin_exist and t1 >= fecha_ini_exist
                if gap_ok or solape_ok:
                    debe_actualizar_sql = True

            if debe_actualizar_sql:
                # Extiende fin y recalcula minutos
                nuevo_fin = max(fecha_fin_exist, t1)
                nuevo_fin_str = nuevo_fin.strftime("%Y-%m-%d %H:%M:%S")

                # Promedio ponderado simple para Temperatura
                # Nota: contribución nueva ~ 'minutos_nuevo' del episodio agrupado.
                if temp_prom and not np.isnan(temp_prom):
                    if temp_exist is None:
                        nueva_temp_expr = f"{temp_prom}"
                    else:
                        # (Temp_exist * min_exist + temp_prom * minutos_nuevo) / (min_exist + minutos_nuevo)
                        # Evita división por 0 con NULLIF
                        nueva_temp_expr = f"""ROUND(    (
                            (ISNULL(Temperatura,0)*ISNULL(MinutosInactivo,0) + ({temp_prom}*{max(minutos_nuevo,0)})) * 1.0
                            / NULLIF(ISNULL(MinutosInactivo,0)+{max(minutos_nuevo,0)}, 0)
                        ),1)"""
                else:
                    # Si no tenemos temp_prom, mantiene la existente
                    nueva_temp_expr = "Temperatura"

                q_update = f"""
                    UPDATE SF_TiempoMuerto_Hornos
                    SET FechaFin = '{nuevo_fin_str}',
                        MinutosInactivo = DATEDIFF(minute, FechaInicio, '{nuevo_fin_str}'),
                        Temperatura = {nueva_temp_expr}
                    WHERE Id = {id_exist};
                """
                SqlUtilities.insert_database_sf(q_update)
                print(f"[INFO] SQL TM upsert → UPDATE Id={id_exist} hasta {nuevo_fin_str} (Temperatura actualizada)")
            else:
                # INSERT nuevo episodio
                desc = (
                    f"Tiempo muerto desde {t0:%Y-%m-%d %H:%M:%S} hasta {t1:%Y-%m-%d %H:%M:%S} "
                    f"- {float(r.get('duracion_min', 0.0)):.1f} min"
                )
                # Usa temp_prom si existe; de lo contrario NULL

                q_insert = f"""
                    INSERT INTO SF_TiempoMuerto_Hornos
                        (Estado, Horno, Cabinas, MinutosInactivo, Temperatura,
                        FechaInicio, FechaFin, OperarioCierre, Razon, FechaCierre)
                    VALUES
                        ('Activa',
                        '{sector}',
                        '{cabinas}',
                        {minutos_nuevo},
                        {temp_str},
                        '{fecha_ini}',
                        '{fecha_fin}',
                        NULL, NULL, NULL);
                """
                SqlUtilities.insert_database_sf(q_insert)
                print(f"[INFO] SQL TM upsert → INSERT {sector}/{cabinas} {fecha_ini} → {fecha_fin} (Temperatura={temp_str})")

            # ===== Mongo: igual que antes =====
            try:
                doc_exist = col.find_one({
                    "Sector": sector,
                    "Anomalia": "Tiempo muerto",
                    "Cabinas": cabinas,
                    "Estado": "Activa"
                })
                if doc_exist:
                    fin_exist = pd.to_datetime(doc_exist.get("FechaFin")) if doc_exist.get("FechaFin") else None
                    if fin_exist is None or t1 > fin_exist:
                        col.update_one(
                            {"_id": doc_exist["_id"]},
                            {"$set": {
                                "Descripcion": f"Tiempo muerto desde {t0:%Y-%m-%d %H:%M:%S} hasta {t1:%Y-%m-%d %H:%M:%S}",
                                "FechaFin": t1
                            }}
                        )
                        print(f"[INFO] Mongo TM upsert → UPDATE {doc_exist.get('_id')}")
                else:
                    col.insert_one({
                        "Sector": sector,
                        "Variable": "Temperatura",
                        "Anomalia": "Tiempo muerto",
                        "Cabinas": cabinas,
                        "Descripcion": f"Tiempo muerto desde {t0:%Y-%m-%d %H:%M:%S} hasta {t1:%Y-%m-%d %H:%M:%S} - {float(r.get('duracion_min', 0.0)):.1f} min",
                        "Estado": "Activa",
                        "Atendida": False,
                        "FechaCreacion": datetime.now(),
                        "FechaFin": t1,
                        "FechaCierre": None,
                    })
                    print(f"[INFO] Mongo TM upsert → INSERT {sector}/{cabinas}")
            except Exception as e:
                print(f"[WARN] Mongo TM upsert falló: {e}")



    def enviar_whatsapp(
        self,
        df_epi: pd.DataFrame,
        horno_id: str,
        ini_str: str,
        fin_str: str,
        ruta_archivo: str = None,
        url_archivo: str = None,
    ) -> None:
        """
        Envía notificación por WhatsApp.
        - 'imagenes' puede ser ruta (str) o lista de rutas locales para adjuntar.
        - 'url_archivo' permite adjuntar por URL alternativa.
        """
        
        """
        Construye el texto de alerta usando df_epi.
        Espera columnas: ['tabla','señal_control','tipo_alerta','ZONA',
                        't_inicio','t_fin','duracion_min','n_puntos',
                        'desviacion_max','desviacion_prom','setpoint_prom',
                        'control_max','control_min'] (si faltan, se omiten).
        """
        if df_epi is None or df_epi.empty:
            return f"ALERTA TIEMPO MUERTO\nHorno: {horno_id}\nSin episodios entre {ini_str} y {fin_str}"

        # Totales
        total_min = float(pd.to_numeric(df_epi.get("duracion_min", 0), errors="coerce").fillna(0).sum())

        # Cabinas
        cols = set(df_epi.columns)
        if "tabla" in cols:
            cabinas = (df_epi["tabla"].astype(str).dropna().unique().tolist())
        elif "señal_control" in cols:
            cabinas = (df_epi["señal_control"].astype(str).dropna().unique().tolist())
        else:
            cabinas = ["N/D"]

        cabina_str = cabinas[0] if len(cabinas) == 1 else ", ".join(sorted(cabinas))

        body = "\n".join([
            "ALERTA TIEMPO MUERTO",
            f"Horno: {horno_id}",
            f"Cabina: {cabina_str}",
            f"Ventana: {ini_str} → {fin_str}",
            f"Minutos totales: {total_min:.1f}",
        ])
        # 2) Bot y normalización de adjuntos
        bot = BotWhatsapp(grupo="Alertas Tiempos Muertos Hornos")

        # 3) Envío con prioridad: adjuntos locales -> URL -> solo texto
        bot.enviar_mensaje(texto=body, ruta_archivo_local=ruta_archivo)





    # ===== Ejecutar: resuelve ventana, carga datos, analiza, agrupa y sube =====
    def ejecutar(
        self,
        modo_tiempo: str = "turno",
        delta_minutos: int = 480,
        max_gap_min: int = 5,
        sector: str = "Salida Hornos",
        save_sql: bool = True
    ):
        """
        Pipeline “una señal” (primera `tabla` del DataFrame).

        Pasos
        -----
        1) Resuelve ventana temporal.
        2) Carga datos y valida columnas.
        3) Selecciona la PRIMERA `tabla`.
        4) Analiza inactividad y ciclos.
        5) Genera episodios TM e inserta en Mongo/SQL.

        Notas
        -----
        - Si deseas analizar TODAS las señales, usa `ejecutar_multi_grafica`.
        """
        # Ventana explícita
        ini, fin = self.resolver_ventana_tiempo(
            modo=modo_tiempo, delta_minutos=delta_minutos
        )
        print(f"[INFO] Ventana TM → {modo_tiempo.upper()}: {ini} → {fin}")

        # Carga de datos en la ventana solicitada
        df = self.obtener_datos_sensores(ini, fin, self.horno_id)
        if df.empty:
            print("[INFO] Sin datos para la ventana seleccionada")
            return

        esperadas = {"tabla", "TIEMPO", "DATO"}
        if not esperadas.issubset(df.columns):
            print("[WARN] Faltan columnas requeridas ['tabla','TIEMPO','DATO']")
            return

        df = df.sort_values("TIEMPO").reset_index(drop=True)
        primera_tabla = df["tabla"].iloc[0]
        self.df_datos = df[df["tabla"] == primera_tabla].copy()
        self.df_datos["TIEMPO_ORIGINAL"] = pd.to_datetime(self.df_datos["TIEMPO"])
        self.df_datos["TIEMPO"] = pd.to_datetime(self.df_datos["TIEMPO"])
        self.df_datos["TIEMPO_NUM"] = self.df_datos["TIEMPO"].view("int64")
        self.start_date, self.end_date = ini, fin

        # Análisis
        self.analyze()

        # Convertir a “desviaciones” y agrupar episodios
        desv_like = self._tm_to_desviaciones_like()
        df_epi = self.agrupar_alertas_desviacion(desv_like,
                                                 max_gap_min=max_gap_min,
                                                 min_duracion_min=10)

        if df_epi is None or df_epi.empty:
            print("[INFO] No hay episodios TM para reportar")
            return

        if save_sql:
            print(f"[INFO] Upsert TM (Mongo + SQL) sobre {len(df_epi)} episodios...")
            # Usa el mismo gap que agrupaste o el que te convenga para continuidad
            self._upsert_tm_mongo_sql(df_epi, sector=sector, merge_gap_min=max_gap_min)
        print("[INFO] Enviando Mensaje por Whatsapp")
        #self.enviar_whatsapp()
        print("[INFO] Ejecución TM finalizada")


    def _plot_combos_from_df(self,
                            df: pd.DataFrame,
                            save_dir: str,
                            combos: dict[str, list[str]],
                            ini_ana: str | None = None,
                            fin_ana: str | None = None) -> list[tuple[str, str]]:
        """
        Genera gráficas combinadas y marca TM solo dentro de [ini_ana, fin_ana] si se provee.
        Si ini_ana/fin_ana son None, comportamiento antiguo.
        """
        req = {"tabla", "TIEMPO", "DATO"}
        if df is None or df.empty or not req.issubset(df.columns):
            print("[INFO] _plot_combos_from_df: sin datos o faltan columnas")
            return []

        os.makedirs(save_dir, exist_ok=True)

        work = df.copy()
        work["TIEMPO_ORIGINAL"] = pd.to_datetime(work["TIEMPO"])
        work["tabla_norm"] = (
            work["tabla"].astype(str).str.strip()
            .str.replace(r".*[\\/]", "", regex=True)
            .str.replace(r"\.(csv|png|jpg|jpeg|txt)$", "", regex=True, case=False)
        )
        work = work.sort_values(["tabla_norm", "TIEMPO_ORIGINAL"]).reset_index(drop=True)

        _df_backup = getattr(self, "df_datos", None)
        _start_backup, _end_backup = self.start_date, self.end_date

        saved: list[tuple[str, str]] = []

        for out_name, parts in combos.items():
            if not parts:
                continue

            pattern = rf"^(?:{'|'.join(parts)})_TemperaturaControl$"
            sub_idx = work["tabla_norm"].str.contains(pattern, regex=True, case=False, na=False)
            if not sub_idx.any():
                print(f"[INFO] Sin coincidencias para '{out_name}' con patrón {pattern}")
                continue

            sub = work.loc[sub_idx].copy()

            plt.figure(figsize=(14, 7))
            ax = plt.gca()

            for tname, g in sub.groupby("tabla_norm", sort=False):
                #Reducir texto para simplificar los labels
                base_label = tname.split('_', 1)[0] if isinstance(tname, str) else tname
                # Línea base: todo el rango disponible de PLOT
                ax.plot(g["TIEMPO_ORIGINAL"], g["DATO"], label=base_label, linewidth=1.5)

                # Ventana de análisis desacoplada sin crear columnas duplicadas
                if ini_ana and fin_ana:
                    # Construir un df mínimo con una única columna TIEMPO
                    df_one_ana = g.loc[:, ["TIEMPO_ORIGINAL", "DATO"]].copy()
                    df_one_ana = df_one_ana.rename(columns={"TIEMPO_ORIGINAL": "TIEMPO"})
                    df_one_ana = self._prep_df_window(df_one_ana, ini_ana, fin_ana)
                else:
                    # Comportamiento antiguo
                    df_one_ana = g.copy()
                    df_one_ana["TIEMPO"] = df_one_ana["TIEMPO_ORIGINAL"]
                    df_one_ana["TIEMPO_NUM"] = df_one_ana["TIEMPO_ORIGINAL"].view("int64")

                if not df_one_ana.empty:
                    # Detección TM sobre df_one_ana
                    self.df_datos = df_one_ana.copy()
                    self.inactive_points = []
                    self.inactive_under_threshold = []
                    self.detect_inactive_points()

                    # Scatter solo para puntos en ventana de análisis
                    if self.inactive_under_threshold:
                        idx = np.array(self.inactive_under_threshold, dtype=int)
                        ax.scatter(
                            df_one_ana["TIEMPO_ORIGINAL"].iloc[idx],
                            df_one_ana["DATO"].iloc[idx],
                            s=25,
                            marker="x",
                            c= 'black',
                            label=base_label,
                            zorder=5,
                        )

            plt.title(f"{self.horno_id} - {out_name}")
            plt.xlabel("Tiempo")
            plt.ylabel("Temperatura (°C)")
            plt.legend()
            plt.grid(True)
            plt.xticks(rotation=45)

            base = re.sub(r"[^\w\-\+\.]", "_", f"{self.horno_id}_{out_name}")
            out_path = os.path.join(save_dir, f"{base}.png")
            plt.savefig(out_path, bbox_inches="tight")
            print(f"[INFO] Gráfico combinado guardado: {out_path}")

            saved.append((out_name, out_path))

        # Restaurar estado interno
        self.df_datos = _df_backup
        self.start_date, self.end_date = _start_backup, _end_backup

        return saved


    def ejecutar_multi_grafica(self,
                            sector: str,
                            modo_tiempo: str = "turno",
                            delta_minutos: int = 480,
                            max_gap_min: int = 5,
                            solo_control: bool = True,
                            graficar: bool = False,
                            save_sql: bool = True,
                            save_dir: Optional[str] = None,
                            send_wha: bool = True,
                            min_duracion_min: float = 10.0,
                            delta_plot_min: int | None = None,
                            delta_analisis_min: int | None = None) -> None:
        """
        Si delta_plot_min y delta_analisis_min son None → comportamiento original.
        Si se definen → el plot usa delta_plot_min y la detección TM usa delta_analisis_min.
        """
        fmt = "%Y-%m-%d %H:%M:%S"

        # 1) Ventanas de tiempo
        if delta_plot_min is None or delta_analisis_min is None:
            ini, fin = self.resolver_ventana_tiempo(modo=modo_tiempo, delta_minutos=delta_minutos)
            ini_plot, fin_plot = ini, fin
            ini_ana,  fin_ana  = ini, fin
            print(f"[INFO] Ventana TM/Plot → {modo_tiempo.upper()}: {ini} → {fin}")
        else:
            ahora = datetime.now()
            ini_plot = (ahora - timedelta(minutes=int(delta_plot_min))).strftime(fmt)
            fin_plot = ahora.strftime(fmt)
            ini_ana  = (ahora - timedelta(minutes=int(delta_analisis_min))).strftime(fmt)
            fin_ana  = fin_plot
            print(f"[INFO] Ventana PLOT: {ini_plot} → {fin_plot}")
            print(f"[INFO] Ventana ANÁLISIS: {ini_ana} → {fin_ana}")

        # 2) Datos sobre ventana de PLOT
        df = self.obtener_datos_sensores(ini_plot, fin_plot, self.horno_id)
        df = self._apply_excludes(df)
        if df is None or df.empty:
            print("[INFO] Sin datos")
            return

        req = {"tabla", "TIEMPO", "DATO"}
        if not req.issubset(df.columns):
            print("[WARN] Faltan columnas requeridas ['tabla','TIEMPO','DATO']")
            return

        if solo_control:
            df = df[df["tabla"].astype(str).str.endswith("TemperaturaControl")]
            if df.empty:
                print("[INFO] Sin datos tras filtrado solo_control")
                return

        df = df.sort_values("TIEMPO").reset_index(drop=True)

        # 3) Carpeta de salida
        if save_dir:
            os.makedirs(save_dir, exist_ok=True)

        episodios_all: list[pd.DataFrame] = []
        last_non_empty_df_epi: Optional[pd.DataFrame] = None

        # 4) Análisis por tabla
        for tabla, g in df.groupby("tabla", sort=False):
            # g contiene PLOT window para esta tabla
            g_plot = g.copy()
            g_plot["TIEMPO_ORIGINAL"] = pd.to_datetime(g_plot["TIEMPO"])
            g_plot["TIEMPO"] = pd.to_datetime(g_plot["TIEMPO"])
            g_plot["TIEMPO_NUM"] = g_plot["TIEMPO"].view("int64")

            # Subconjunto de ANÁLISIS
            g_ana = self._prep_df_window(g_plot.copy(), ini_ana, fin_ana)

            # Detectar TM solo en g_ana
            self.df_datos = g_ana
            self.start_date, self.end_date = ini_ana, fin_ana
            self.analyze()

            # Gráfica individual opcional: línea=plot, TM=análisis
            img_path = None
            if graficar and save_dir:
                plt.figure(figsize=(14, 7))
                plt.plot(g_plot["TIEMPO_ORIGINAL"], g_plot["DATO"], label=tabla, linewidth=1.5)
                if self.inactive_under_threshold:
                    idx = np.array(self.inactive_under_threshold, dtype=int)
                    pts = g_ana.iloc[idx]
                    plt.scatter(pts["TIEMPO_ORIGINAL"], pts["DATO"],
                                label=f"Inactivos ventana análisis", marker="x")
                plt.title(f"{self.horno_id} - {tabla}")
                plt.xlabel("Tiempo"); plt.ylabel("Temperatura (°C)")
                plt.legend(); plt.grid(True); plt.xticks(rotation=45)
                base_name = re.sub(r"[^\w\-\+\.]", "_", f"{self.horno_id}_{tabla}")
                img_path = os.path.join(save_dir, f"{base_name}.png")
                plt.savefig(img_path, bbox_inches="tight")

            # Episodios y persistencia
            desv_like = self._tm_to_desviaciones_like()
            df_epi = self.agrupar_alertas_desviacion(desv_like, 
                                                     max_gap_min=max_gap_min, 
                                                     min_duracion_min=10)
            if df_epi is not None and not df_epi.empty:
                df_epi = df_epi.copy()
                df_epi.insert(0, "tabla", tabla)
                episodios_all.append(df_epi)
                last_non_empty_df_epi = df_epi

            if save_sql:
                n = 0 if df_epi is None else len(df_epi)
                print(f"[INFO] Upsert TM (Mongo + SQL) sobre {n} episodios...")
                self._upsert_tm_mongo_sql(df_epi, sector=sector, merge_gap_min=max_gap_min)

            print("[INFO] Ejecución TM finalizada para tabla actual")

        # 5) Combos por horno, usando PLOT amplio y ANÁLISIS acotado
        if not save_dir:
            return

        hid = str(self.horno_id).strip().upper()
        if hid.startswith("01-HCV001"):
            combos = {"Curvado+E": ["Curvado","E1","E2","E3","E4"],
                    "Curvado+PC": ["Curvado","PC2","PC3","PC4","PC5"]}
        elif hid.startswith("01-HCV002"):
            combos = {"Curvado+E": ["Curvado","E1","E2","E3"],
                    "Curvado+PC": ["Curvado","PC1","PC2","PC3"]}
        else:
            combos = {"Curvado+E": ["Curvado", r"E\d+"],
                    "Curvado+PC": ["Curvado", r"PC\d+"]}

        combo_imgs = self._plot_combos_from_df(df=df,                     # ventana PLOT
                                            save_dir=save_dir,
                                            combos=combos,
                                            ini_ana=ini_ana,           # ventana ANÁLISIS
                                            fin_ana=fin_ana)

        # 6) Mensaje WhatsApp igual que antes
        if episodios_all:
            df_epi_all = pd.concat(episodios_all, ignore_index=True)
        else:
            df_epi_all = last_non_empty_df_epi

        if send_wha and combo_imgs and datetime.today().weekday() != 6:
            for out_name, img_path in combo_imgs:
                try:
                    container_route = self.copy_to_container(img_path)
                    self.enviar_whatsapp(
                        df_epi=df_epi_all,
                        horno_id=self.horno_id,
                        ini_str=ini_ana,
                        fin_str=fin_ana,
                        ruta_archivo=container_route
                    )
                    print(f"[INFO] WhatsApp enviado con gráfica combinada: {out_name}")
                except Exception as e:
                    print(f"[WARN] No se pudo enviar WhatsApp para {out_name}: {e}")


    def _prep_df_window(self, df: pd.DataFrame, ini_str: str, fin_str: str) -> pd.DataFrame:
        """
        Filtra df al rango [ini_str, fin_str] y crea columnas:
        - TIEMPO_ORIGINAL (datetime)
        - TIEMPO (datetime)
        - TIEMPO_NUM (int64, ns desde epoch)
        Retorna ordenado por tiempo. Tolera columnas duplicadas y la ausencia de TIEMPO.
        """
        if df is None or df.empty:
            return pd.DataFrame()

        out = df.copy()

        # Resolver columna de tiempo única
        if "TIEMPO" not in out.columns and "TIEMPO_ORIGINAL" in out.columns:
            out = out.rename(columns={"TIEMPO_ORIGINAL": "TIEMPO"})
        elif "TIEMPO" in out.columns and "TIEMPO_ORIGINAL" in out.columns:
            # Si existen ambas, prioriza TIEMPO y elimina duplicado TIEMPO_ORIGINAL aquí
            out = out.drop(columns=["TIEMPO_ORIGINAL"])

        # Eliminar duplicados de nombre de columna si los hubiera
        if hasattr(out.columns, "duplicated") and out.columns.duplicated().any():
            out = out.loc[:, ~out.columns.duplicated()]

        # Conversión y recorte
        out["TIEMPO"] = pd.to_datetime(out["TIEMPO"])
        t0 = pd.to_datetime(ini_str)
        t1 = pd.to_datetime(fin_str)
        out = out[(out["TIEMPO"] >= t0) & (out["TIEMPO"] <= t1)].copy()
        if out.empty:
            return out

        # Auxiliares
        out = out.sort_values("TIEMPO").reset_index(drop=True)
        out["TIEMPO_ORIGINAL"] = out["TIEMPO"]
        out["TIEMPO_NUM"] = out["TIEMPO"].view("int64")
        return out




    def _plot_actual(self, titulo_extra=None, save_dir=None):
        """
        Grafica la señal actual y guarda la imagen si se especifica save_dir.
        Solo sanitiza el nombre del archivo, nunca el path completo.
        """
        if self.df_datos is None or self.df_datos.empty:
            return

        plt.figure(figsize=(14, 7))
        plt.plot(
            self.df_datos["TIEMPO_ORIGINAL"],
            self.df_datos["DATO"],
            label=titulo_extra or "Temperatura",
            linewidth=1.5,
        )
        if self.inactive_under_threshold:
            plt.scatter(
                self.df_datos["TIEMPO_ORIGINAL"].iloc[self.inactive_under_threshold],
                self.df_datos["DATO"].iloc[self.inactive_under_threshold],
                label=f"Inactivos <{self.inactive_temp_threshold}°C",
            )

        titulo = f"{self.horno_id} - {titulo_extra}" if titulo_extra else f"{self.horno_id}"
        plt.title(titulo)
        plt.xlabel("Tiempo")
        plt.ylabel("Temperatura (°C)")
        plt.legend()
        plt.grid(True)
        plt.xticks(rotation=45)

        if save_dir:
            # Asegura carpeta existente
            os.makedirs(save_dir, exist_ok=True)

            # Sanitiza únicamente el nombre del archivo
            base_name = f"{self.horno_id}_{(titulo_extra or 'signal')}"
            base_name = re.sub(r"[^\w\-\+\.]", "_", base_name)  # espacios y raros → _
            out_path = os.path.join(save_dir, f"{base_name}.png")

            plt.savefig(out_path, bbox_inches="tight")

        return os.path.abspath(out_path) if out_path else None

    def copy_to_container(self,
                        local_path: str,
                        container: str = "ms_botwhatsapp-ms-bot-whatsapp-1",
                        container_base: str = "/app/imagenes") -> str:
        """
        Copia un archivo del host al contenedor y retorna la ruta interna.
        - local_path: ruta en Windows donde guardaste el PNG.
        - container: nombre del contenedor que ya está corriendo.
        - container_base: base interna (/app/imagenes[/subcarpeta]).
        """
        if not os.path.isfile(local_path):
            raise FileNotFoundError(f"No existe en host: {local_path}")

        # Usa el último segmento del save_dir como subcarpeta (1H, 24H, etc.)
        subdir = os.path.basename(os.path.dirname(local_path))
        target_dir = os.path.join(container_base, subdir).replace("\\", "/")

        # Crea carpeta dentro del contenedor
        subprocess.run(["docker", "exec", container, "mkdir", "-p", target_dir], check=True)

        # Copia el archivo
        dest_spec = f"{container}:{target_dir.rstrip('/')}/{os.path.basename(local_path)}"
        subprocess.run(["docker", "cp", local_path, dest_spec], check=True)

        return f"{target_dir.rstrip('/')}/{os.path.basename(local_path)}"
    



class HornoContinuoAnalyzer(HornoBatchAnalyzer):
    """
    Analizador de “tiempos muertos” para hornos continuos.

    Reutiliza la capa de datos y la lógica de inactividad del batch.
    Desactiva el conteo de ciclos (no aplica en continuo) y expone el
    mismo método `ejecutar(...)` para integrarse al flujo actual.
    """

    def __init__(
        self,
        horno_id: str,
        temp_threshold: float = 500,
        time_threshold_min: float = 300,
        neighbors: int = 5,
        inactive_temp_threshold: float = 80,
        # En continuo no usamos ciclos, pero dejamos parámetros por compatibilidad
        min_cycle_duration_hours: float = 0,
        cycle_threshold_temp: float = 0,
        inactive_temp_min_threshold=200
        
    ) -> None:
        super().__init__(
            horno_id=horno_id,
            temp_threshold=temp_threshold,
            time_threshold_min=time_threshold_min,
            neighbors=neighbors,
            inactive_temp_threshold=inactive_temp_threshold,
            min_cycle_duration_hours=min_cycle_duration_hours,
            cycle_threshold_temp=cycle_threshold_temp,
            inactive_temp_min_threshold=inactive_temp_min_threshold
        )
