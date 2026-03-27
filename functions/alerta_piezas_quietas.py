# -*- coding: utf-8 -*-
"""
Service for Stalled Pieces Analysis - Console Detailed Output
=============================================================
"""

import pandas as pd
import numpy as np
from typing import Dict, Any

from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.alerta_whatsapp import BotWhatsapp

log_manager = LogManager()

class StalledPiecesService:
    @log_manager.log_errors(sector='Stalled Pieces Service')
    def __init__(self):
        self.logger = log_manager

    def _color_to_emoji(self, color: str) -> str:
        """Mapea ColorTOC a emoji"""
        mapping = {
            "Rojo": "🔴",
            "Negro": "⚫",
            "Amarillo": "🟡",
            "Verde": "🟢",
            "Azul": "🔵"
        }
        return f"{mapping.get(color, '⚪')} {color}"

    def _build_registro_texto(self, row: pd.Series, es_furnace=True) -> str:
        """Construye texto por registro"""
        texto = "🚨 Registro pieza\n"
        for col in row.index:
            valor = row[col]

            if col == "ColorTOC":
                valor = self._color_to_emoji(str(valor))
            
            # Formatear números para legibilidad
            if isinstance(valor, (float, np.float64)):
                valor = round(valor, 2)

            texto += f"   • {col}: {valor}\n"

        return texto

    def _clean_float_for_json(self, val):
        """Limpia valores float para ser compatibles con JSON"""
        if pd.isna(val) or np.isinf(val):
            return 0
        return round(float(val), 2)

    def _df_to_json_ready_dict(self, df):
        """Convierte DataFrame a lista de diccionarios orientada a registros"""
        if df.empty:
            return []
        # Convertir tipos de datos no serializables si es necesario
        df_copy = df.copy()
        for col in df_copy.columns:
            if pd.api.types.is_categorical_dtype(df_copy[col]):
                df_copy[col] = df_copy[col].astype(str)
        return df_copy.to_dict(orient='records')

    @log_manager.log_errors(sector='Stalled Pieces Service')
    def get_stalled_pieces(self) -> Dict[str, Any]:
        query_furnaces = """
        SELECT 
            Orden, 
            CodTipoPieza AS tipoPieza, 
            Vehiculo, 
            NivelAGP AS Nivel,
            KeyModel, 
            HorasQuietas AS Horas, 
            ColorTOC
        FROM [dbo].[TCAL_CALENDARIO_COLOMBIA_DIRECT] 
        WHERE
            Plancurve = 'CURVE'
            AND HorasQuietas >= 12
            AND KeyModel IN ('ENTH', 'CURV')
        ORDER BY HorasQuietas DESC
        """

        query_empalme = """
        SELECT 
            Orden, 
            CodTipoPieza AS tipoPieza, 
            Vehiculo, 
            NivelAGP AS Nivel,
            HorasQuietas AS Horas, 
            ColorTOC
        FROM [dbo].[TCAL_CALENDARIO_COLOMBIA_DIRECT] 
        WHERE
            Plancurve = 'CURVE'
            AND Puestodetrabajo = '05EMPAL' 
            AND (
                (ColorTOC IN ('Rojo', 'Negro') AND HorasQuietas >= 10)
                OR 
                (ColorTOC = 'Amarillo' AND HorasQuietas >= 60)
            )
        ORDER BY HorasQuietas DESC
        """

        try:
            # Usar SqlUtilities para ejecutar las consultas
            df_furnaces = SqlUtilities.get_database_cal(query_furnaces)
            df_empalme = SqlUtilities.get_database_cal(query_empalme)

            # ========================
            # SORT
            # ========================
            if not df_furnaces.empty:
                color_order = ['Negro', 'Rojo', 'Amarillo', 'Verde', 'Azul']
                df_furnaces['ColorTOC'] = pd.Categorical(
                    df_furnaces['ColorTOC'],
                    categories=color_order,
                    ordered=True
                )
                df_furnaces = df_furnaces.sort_values(
                    by=['ColorTOC', 'Horas'],
                    ascending=[True, False]
                )

            if not df_empalme.empty:
                color_order = ['Negro', 'Rojo', 'Amarillo']
                df_empalme['ColorTOC'] = pd.Categorical(
                    df_empalme['ColorTOC'],
                    categories=color_order,
                    ordered=True
                )
                df_empalme = df_empalme.sort_values(
                    by=['ColorTOC', 'Horas'],
                    ascending=[True, False]
                )

            # ========================
            # STATS
            # ========================
            stats = {
                'furnaces': {
                    'total': len(df_furnaces) if not df_furnaces.empty else 0,
                    'critical': len(df_furnaces[df_furnaces['ColorTOC'].isin(['Rojo', 'Negro'])]) if not df_furnaces.empty else 0,
                    'avg_hours': self._clean_float_for_json(df_furnaces['Horas'].mean()) if not df_furnaces.empty else 0
                },
                'empalme': {
                    'total': len(df_empalme) if not df_empalme.empty else 0,
                    'critical': len(df_empalme[df_empalme['ColorTOC'].isin(['Rojo', 'Negro'])]) if not df_empalme.empty else 0,
                    'avg_hours': self._clean_float_for_json(df_empalme['Horas'].mean()) if not df_empalme.empty else 0
                }
            }

            # ========================
            # BUILD MESSAGE
            # ========================
            mensaje = "🚨🚨 REPORTE PIEZAS QUIETAS 🚨🚨\n\n"

            # RESUMEN
            mensaje += "📊 RESUMEN GENERAL\n"
            mensaje += f"🔥 ENTH/CURV:\n"
            mensaje += f"   • Total: {stats['furnaces']['total']}\n"
            mensaje += f"   • Críticas (🔴⚫): {stats['furnaces']['critical']}\n"
            mensaje += f"   • Promedio horas: {stats['furnaces']['avg_hours']}\n\n"

            mensaje += f"🔧 EMPALME:\n"
            mensaje += f"   • Total: {stats['empalme']['total']}\n"
            mensaje += f"   • Críticas (🔴⚫): {stats['empalme']['critical']}\n"
            mensaje += f"   • Promedio horas: {stats['empalme']['avg_hours']}\n\n"

            mensaje += "========================================\n"

            # ========================
            # DETALLE FURNACES
            # ========================
            mensaje += "\n🔥 DETALLE ENTH / CURV\n\n"

            if not df_furnaces.empty:
                for _, row in df_furnaces.iterrows():
                    mensaje += self._build_registro_texto(row)
                    mensaje += "----------------------------------\n"
            else:
                mensaje += "✅ Sin piezas quietas\n"

            # ========================
            # DETALLE EMPALME
            # ========================
            mensaje += "\n🔧 DETALLE EMPALME\n\n"

            if not df_empalme.empty:
                for _, row in df_empalme.iterrows():
                    mensaje += self._build_registro_texto(row, es_furnace=False)
                    mensaje += "----------------------------------\n"
            else:
                mensaje += "✅ Sin piezas quietas\n"

            # ========================
            # PRINT ÚNICO Y ENVÍO WHA
            # ========================
            print(mensaje)

            if not df_furnaces.empty or not df_empalme.empty:
                try:
                    bot = BotWhatsapp(grupo="Gestión Hornos") #Alertas Hornos #Gestion Hornos #Pruebas Whats auto
                    bot.enviar_mensaje(mensaje)
                except Exception as wha_e:
                    print(f"⚠️ No se pudo enviar mensaje por WhatsApp: {wha_e}")

            # ========================
            # RETURN ORIGINAL STRUCTURE
            # ========================
            return {
                'success': True,
                'furnaces': self._df_to_json_ready_dict(df_furnaces) if not df_furnaces.empty else [],
                'empalme': self._df_to_json_ready_dict(df_empalme) if not df_empalme.empty else [],
                'stats': stats
            }

        except Exception as e:
            print(f"Error in stalled pieces analysis: {str(e)}")
            raise e

    def ejecutar(self):
        """Método para ejecutar el servicio desde main.py"""
        return self.get_stalled_pieces()


_stalled_pieces_service = None


def get_stalled_pieces_service() -> StalledPiecesService:
    global _stalled_pieces_service
    if _stalled_pieces_service is None:
        _stalled_pieces_service = StalledPiecesService()
    return _stalled_pieces_service
