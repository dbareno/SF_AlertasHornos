import pandas as pd
from functions.sql_utilities import SqlUtilities

class BuscadorPiezasGASP:
    """
    Clase para buscar piezas GASP en la base de datos.
    """

    def __init__(self):
        pass

    def buscar_parabrisas(self):
        query_parabrisas = """
            SELECT
                ZFER,
                Orden,
                Puestodetrabajo,
                KeyModel,
                Vehiculo
            FROM
                TCAL_CALENDARIO_COLOMBIA_DIRECT
            WHERE
                KeyModel IN ('SALH', 'RECORTE', 'PULOFF', 'PULMAN', 'MODULAC', '09IOX_S', 'CORTEPC', 'PREENSA')
                AND AbrvPieza in ('PBS','WS')
                AND Vehiculo <> 'BMW X5 4D UTILITY'
                AND TIPO_NOTIFI <> 'RECHAZO'
        """
        parabrisas = SqlUtilities.get_database_cal(query_parabrisas)
        return pd.DataFrame(parabrisas)

    def parabrisas_con_caja(self):
        query_caja = """
            SELECT DISTINCT
                ZFER
            FROM
                SF_TiemposMecanizado
            WHERE
                C_Caja = 1
        """
        caja = SqlUtilities.get_database_sf(query_caja)
        return pd.DataFrame(caja)

    def comparar_parabrisas_y_caja(self):
        """
        Compara los parabrisas con la caja y devuelve los que coinciden según la columna ZFER.
        """
        parabrisas = self.buscar_parabrisas()
        caja = self.parabrisas_con_caja()

        # Aseguramos que 'ZFER' en ambos DataFrames sean del mismo tipo
        parabrisas['ZFER'] = parabrisas['ZFER'].astype(str)
        caja['ZFER'] = caja['ZFER'].astype(str)

        # Realiza el 'merge' entre los dos DataFrames basándote en la columna 'ZFER'
        coincidencias = pd.merge(parabrisas, caja, on='ZFER', how='inner')

        return coincidencias

    def ejecutar_buscador_piezas_gasp(self):
        """
        Función principal para ejecutar el buscador de piezas GASP.
        """
        coincidencias = self.comparar_parabrisas_y_caja()
        coincidencias.to_excel('coincidencias_parabrisas_caja.xlsx', index=False)
        print(coincidencias)
        print("Exportando archivo Excel con los datos de parabrisas y caja...")
