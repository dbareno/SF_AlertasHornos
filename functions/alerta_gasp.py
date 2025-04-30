from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
import warnings

#Se suprime cualquier advertencia en la ejecución del código
warnings.filterwarnings("ignore")
log_manager = LogManager()  # Instancia de LogManager para registrar errores


class AuditorEsfuerzos:

    def __init__(self):

        self.query_cal = """
                    SELECT
                        ZFER,
                        Orden,
                        Puestodetrabajo,
                        KeyModel,
                        Vehiculo
                    FROM TCAL_CALENDARIO_COLOMBIA_DIRECT
                    WHERE KeyModel = 'SALH'
                    AND AbrvPieza in ('PBS','WS')
                    AND Vehiculo <> 'BMW X5 4D UTILITY'
                """
        self.query_caja = """
                          SELECT DISTINCT ZFER 
                          FROM SF_TiemposMecanizado
                          WHERE C_Caja = 1
                        """
        
        self.query_gasp_medidos = """
                                SELECT Orden 
                                FROM SF_Esfuerzos_GASP
                                WHERE [Date] >= DATEADD(DAY, -2, CAST(GETDATE() AS DATE))
                                """
    
    def comparar_ZFER_sin_base(self):
        # 1. Consulta de calendario SALH
        df_salh = SqlUtilities.get_database_cal(self.query_cal)
        lista_zfer_salh = df_salh["ZFER"].dropna().tolist()
        lista_zfer_formateada = tuple(f"'{z}'" for z in lista_zfer_salh)

        # 2. Consulta ZFER con base (posición 99)
        query_zferbom = f"""
                            SELECT DISTINCT MATERIAL
                            FROM [dbo].[ODATA_ZFER_BOM]
                            WHERE POSICION = 99
                            AND MATERIAL IN ({', '.join(lista_zfer_formateada)})
                        """
        df_con_base = SqlUtilities.get_database_sap(query_zferbom)
        zfer_con_base = df_con_base["MATERIAL"].tolist()

        # 3. Filtrar SALH sin base
        df_sin_base = df_salh[~df_salh["ZFER"].isin(zfer_con_base)]

        # 4. Traer solo los que tienen caja
        df_caja = SqlUtilities.get_database_sf(self.query_caja)
        zfer_con_caja = df_caja["ZFER"].dropna().tolist()

        # 5. Filtrar df_sin_base por los que sí están en la lista con caja
        df_sin_base["ZFER"] = df_sin_base["ZFER"].astype(str)
        zfer_con_caja_str = list(map(str, zfer_con_caja))
        self.df_sin_base_con_caja = df_sin_base[df_sin_base["ZFER"].isin(zfer_con_caja_str)]

        return self.df_sin_base_con_caja
    
    def comparar_zfer_medidos(self):
        df_medidos_gasp = SqlUtilities.get_database_sf(self.query_gasp_medidos)
        df_medidos_gasp["Orden"] = df_medidos_gasp["Orden"].astype(str)
        self.df_sin_base_con_caja["Orden"] = self.df_sin_base_con_caja["Orden"].astype(str)

        # Lista de órdenes ya medidas
        ordenes_medidas = df_medidos_gasp["Orden"].dropna().tolist()

        # Filtra: conserva solo órdenes que NO estén medidas
        self.df_sin_base_con_caja = self.df_sin_base_con_caja[
            ~self.df_sin_base_con_caja["Orden"].isin(ordenes_medidas)
        ]
    
        return self.df_sin_base_con_caja
    
    def ejecutar(self):
        self.comparar_ZFER_sin_base()
        df = self.comparar_zfer_medidos()
        print(df)
