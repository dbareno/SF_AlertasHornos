import pandas as pd
import sqlalchemy
import pyodbc
from functions.alerta_whatsapp import BotWhatsapp
from functions.sql_utilities import SqlUtilities

"""
OBJETIVO GENERAL:
Este módulo tiene como finalidad monitorear y alertar sobre órdenes de producción que presentan 
inconsistencias en su configuración de materiales, específicamente aquellas que requieren un 
base según su fórmula pero no la tienen asignada en el sistema (columna 099 vacía). 
El sistema cruza la programación de producción (Calendario) con la lista de materiales (SAP) para 
identificar estos casos preventivamente.

COMPORTAMIENTO DE LA CLASE AlertaPBSSinBase:

1. __init__: 
   - Define las queries SQL necesarias.
   - Query SAP: Extrae la estructura completa del material (BOM), incluyendo niveles, fórmulas, 
     tipos de vidrio (100-900), geometrías y referencias de moldes/galgas.
   - Query Calendario: Obtiene la programación reciente de hornos para vehículos curvos.

2. ejecutar():
   - Orquesta el flujo principal.
   - Conecta a bases de datos y valida credenciales a través de SqlUtilities.
   - Realiza la limpieza de datos (tipos, espacios) y une (Merge) la información de Calendario 
     con la información técnica de SAP usando el código del material (ZFER).
   - Analiza dos escenarios críticos:
     * Escenario 1: Piezas con cristal tipo "10" sin base asignada.
     * Escenario 2: Piezas con cristal tipo "12" o combinaciones múltiples (2-10, 2-12) sin base asignada.
   - Genera archivos Excel de respaldo ("alertas_composicion_calendario.xlsx" y reportes por escenario).
   - Envía alertas automáticas vía WhatsApp al grupo de gestión.

3. aplicar_filtros():
   - Motor de segmentación de datos.
   - Permite filtrar el dataset maestro por patrones específicos en la composición del vidrio 
     (ej. contiene "10", contiene "12", cantidad de capas).
   - Maneja lógica booleana (AND/OR) para combinar criterios complejos de búsqueda.
   - Permite verificar la existencia o ausencia de Base (099) y Protector (199).

4. df_to_message():
   - Utilidad de formato que transforma las filas de los DataFrames resultantes en un bloque de 
     texto estructurado para ser enviado como mensaje de WhatsApp.
"""

class AlertaPBSSinBase:
    def __init__(self):
        self.query_sap = """
            WITH A AS (
                SELECT 
                    MATERIAL,
                    ATWRT AS FORMULA
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_FORMULA_CODE'
            ),

            B AS (
                SELECT 
                    MATERIAL,
                    [100], [200], [300], [400], [500], [600], [700], [800], [900]
                FROM (
                    SELECT 
                        MATERIAL,
                        POSICION,
                        CONCAT(LEFT(TIPO, 1), ESPESOR) AS TIPO_CONCAT
                    FROM ODATA_ZFER_BOM
                    WHERE (TIPO = 'SL' OR TIPO = 'BORO')
                      AND RIGHT(POSICION, 2) = '00'
                ) AS fuente
                PIVOT (
                    MAX(TIPO_CONCAT)
                    FOR POSICION IN ([100], [200], [300], [400], [500], [600], [700], [800], [900])
                ) AS pivote
            ),

            O AS (
                SELECT 
                    MATERIAL,
                    [099], [199], [299], [3600], [3700]
                FROM (
                    SELECT 
                        MATERIAL,
                        POSICION,
                        CONCAT(LEFT(TIPO, 1), ESPESOR) AS TIPO_CONCAT
                    FROM ODATA_ZFER_BOM
                    WHERE POSICION IN (099, 199, 299, 3600, 3700)
                ) AS fuente
                PIVOT (
                    MAX(TIPO_CONCAT)
                    FOR POSICION IN ([099], [199], [299], [3600], [3700])
                ) AS pivote
            ),

            C AS (
                SELECT 
                    MATERIAL,
                    TEXTO_BREVE_MATERIAL
                FROM ODATA_ZFER_HEAD
                WHERE STATUS IS NULL
            ),

            T AS (
                SELECT 
                    MATERIAL,
                    ATWRT AS Tipo
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_PIECE_TYPE'
            ),

            V AS (
                SELECT 
                    MATERIAL,
                    ATWRT AS Vehiculo
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_VEHICLE_CODE'
            ),

            L AS (
                SELECT 
                    MATERIAL,
                    ATWRT AS NIVEL
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_AGP_LEVEL'
            ),

            Vs AS (
                SELECT 
                    MATERIAL,
                    ATWRT AS Version
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_AGP_VERSION'
            ),

            G AS (
                SELECT 
                    MATERIAL,
                    CASE 
                        WHEN ATWRT = '01' THEN 'PLANA'
                        ELSE 'CURVA'
                    END AS Geometria
                FROM ODATA_ZFER_CLASS_001
                WHERE ATNAM = 'Z_GEOMETRY_TYPE'
            ),

            MG AS (
                SELECT 
                    MATERIAL,
                    [9000] AS MOLDE,
                    [9200] AS GALGA
                FROM (
                    SELECT 
                        MATERIAL,
                        POSICION,
                        CONCAT(DENOMINACION_COMPONENTE, ESPESOR) AS TIPO_CONCAT
                    FROM ODATA_ZFER_BOM
                    WHERE POSICION IN (9000, 9200)
                ) AS fuente
                PIVOT (
                    MAX(TIPO_CONCAT)
                    FOR POSICION IN ([9000], [9200])
                ) AS pivote
            ),

            VOL AS (
                SELECT 
                    MATERIAL,

                    -- 🔹 Masa soda (densidad fija 2500)
                    ROUND(
                        SUM(
                            ISNULL(CAST(DIMEN_BRUTA_1 AS FLOAT), 0) *
                            ISNULL(CAST(DIMEN_BRUTA_2 AS FLOAT), 0) *
                            ISNULL(CAST(ESPESOR AS FLOAT), 0)
                        ) / 1000000000 * 2500,
                    2) AS Masa_Soda,

                    -- 🔹 Masa real según tipo de vidrio
                    ROUND(
                        SUM(
                            ISNULL(CAST(DIMEN_BRUTA_1 AS FLOAT), 0) *
                            ISNULL(CAST(DIMEN_BRUTA_2 AS FLOAT), 0) *
                            ISNULL(CAST(ESPESOR AS FLOAT), 0) *
                            CASE 
                                WHEN TIPO = 'SL'   THEN 2500
                                WHEN TIPO = 'BORO' THEN 2300
                                ELSE 2500
                            END
                        ) / 1000000000,
                    2) AS Masa_Real

                FROM ODATA_ZFER_BOM
                WHERE CLASE IS NOT NULL
                GROUP BY MATERIAL
            )

            SELECT DISTINCT
                V.Vehiculo,
                Vs.Version,
                T.Tipo,
                A.MATERIAL,
                G.Geometria,
                L.NIVEL,
                A.FORMULA,
                C.TEXTO_BREVE_MATERIAL,

                CONCAT_WS('-',
                    NULLIF(B.[100], ''),
                    NULLIF(B.[200], ''),
                    NULLIF(B.[300], ''),
                    NULLIF(B.[400], ''),
                    NULLIF(B.[500], ''),
                    NULLIF(B.[600], ''),
                    NULLIF(B.[700], ''),
                    NULLIF(B.[800], ''),
                    NULLIF(B.[900], '')
                ) AS Composicion,

                O.[099],
                O.[199],
                O.[299],
                O.[3600],
                O.[3700],

                MG.MOLDE,
                MG.GALGA,

                ISNULL(VOL.Masa_Soda, 0) AS Masa_Soda,
                ISNULL(VOL.Masa_Real, 0) AS Masa_Real

            FROM C
            LEFT JOIN B   ON C.MATERIAL = B.MATERIAL
            LEFT JOIN A   ON C.MATERIAL = A.MATERIAL
            LEFT JOIN T   ON C.MATERIAL = T.MATERIAL
            LEFT JOIN G   ON C.MATERIAL = G.MATERIAL
            LEFT JOIN V   ON C.MATERIAL = V.MATERIAL
            LEFT JOIN L   ON C.MATERIAL = L.MATERIAL
            LEFT JOIN O   ON C.MATERIAL = O.MATERIAL
            LEFT JOIN Vs  ON C.MATERIAL = Vs.MATERIAL
            LEFT JOIN MG  ON C.MATERIAL = MG.MATERIAL
            LEFT JOIN VOL ON C.MATERIAL = VOL.MATERIAL

            WHERE A.MATERIAL IS NOT NULL
              AND V.Vehiculo IS NOT NULL
              AND G.Geometria = 'CURVA';
        """
        self.query_calendario = """
            SELECT Orden, Vehiculo, CodTipoPieza, ZFER, Puestodetrabajo, KeyModel, FechaRegistro
            FROM [dbo].[TCAL_CALENDARIO_COLOMBIA_DIRECT] WHERE
            Plancurve = 'CURVE'
            ORDER BY Puestodetrabajo ASC
        """

    def aplicar_filtros(self, df, 
                        formu_10=None, 
                        formu_12=None, 
                        formu_2_10=None, 
                        formu_2_12=None, 
                        formu_Base=None, 
                        formu_Prot=None,
                        tipo_pieza=None,
                        operador_cristal='AND'):
        """
        Aplica filtros condicionales al DataFrame df_alertas.
        
        Parámetros: None (no filtrar), True (cumple condición), False (no cumple condición)
        - formu_10: Contiene "10" en Composicion
        - formu_12: Contiene "12" en Composicion
        - formu_2_10: 2+ ocurrencias de "10" en Composicion
        - formu_2_12: 2+ ocurrencias de "12" en Composicion
        - formu_Base: Tiene valor en columna 099
        - formu_Prot: Tiene valor en columna 199
        - tipo_pieza: None (no filtrar) o valor específico de CodTipoPieza (ej: 0, 2, 9)
        - operador_cristal: 'AND' (por defecto) o 'OR' 
            - 'AND': Aplica todos los filtros de cristal juntos (comportamiento normal)
            - 'OR': Aplica los filtros de cristal (formu_10, formu_12, formu_2_10, formu_2_12) con OR
        """
        df_filtered = df.copy()
        
        # Separar filtros de cristal y otros filtros
        filtros_cristal = {
            'formu_10': (formu_10, df_filtered['Composicion'].astype(str).str.contains('10', na=False)),
            'formu_12': (formu_12, df_filtered['Composicion'].astype(str).str.contains('12', na=False)),
            'formu_2_10': (formu_2_10, df_filtered['Composicion'].astype(str).str.count('10') >= 2),
            'formu_2_12': (formu_2_12, df_filtered['Composicion'].astype(str).str.count('12') >= 2)
        }
        
        otros_filtros = {
            formu_Base: df_filtered['099'].notna() & (df_filtered['099'].astype(str).str.strip() != ''),
            formu_Prot: df_filtered['199'].notna() & (df_filtered['199'].astype(str).str.strip() != '')
        }
        
        # Aplicar filtros de cristal según el operador
        if operador_cristal == 'OR':
            # Crear máscara OR para filtros de cristal activos
            mascara_or = None
            for nombre, (condicion, mascara) in filtros_cristal.items():
                if condicion is True:
                    if mascara_or is None:
                        mascara_or = mascara
                    else:
                        mascara_or = mascara_or | mascara
                elif condicion is False:
                    if mascara_or is None:
                        mascara_or = ~mascara
                    else:
                        mascara_or = mascara_or | (~mascara)
            
            if mascara_or is not None:
                df_filtered = df_filtered[mascara_or]
        else:  # AND (comportamiento por defecto)
            for condicion, mascara in filtros_cristal.values():
                if condicion is True:
                    df_filtered = df_filtered[mascara]
                elif condicion is False:
                    df_filtered = df_filtered[~mascara]
        
        # Aplicar otros filtros siempre con AND
        for condicion, mascara in otros_filtros.items():
            if condicion is True:
                df_filtered = df_filtered[mascara]
            elif condicion is False:
                df_filtered = df_filtered[~mascara]
        
        # Filtro por tipo de pieza
        if tipo_pieza is not None:
            df_filtered = df_filtered[df_filtered['CodTipoPieza'] == tipo_pieza]
        
        return df_filtered

    def df_to_message(self, df, titulo):
        if df.empty:
            return f"{titulo}: No se encontraron registros."
        mensaje = [f"{titulo} ({len(df)} registros):"]
        for idx, row in df.iterrows():
            fila = ', '.join([f"{col}: {row[col]}" for col in df.columns])
            mensaje.append(fila)
        return '\n'.join(mensaje)

    def ejecutar(self):
        print("Iniciando Alerta PBS Sin Base...")
        df_sap = SqlUtilities.get_database_sap(self.query_sap)
        df_calendario = SqlUtilities.get_database_cal(self.query_calendario)

        # usar solo columnas composicion y 099
        df_sap = df_sap[['MATERIAL', 'Composicion', '099', '199']]

        print('Dataframe SAP:')
        print(df_sap.head())
        print('Dataframe Calendario:')
        print(df_calendario.head())

        # Limpiar y validar tipos de datos
        df_calendario['ZFER'] = df_calendario['ZFER'].astype(str).str.strip()
        df_sap['MATERIAL'] = df_sap['MATERIAL'].astype(str).str.strip()

        # Realizar LEFT JOIN desde df_calendario
        df_alertas = df_calendario.merge(
            df_sap,
            left_on='ZFER',
            right_on='MATERIAL',
            how='left'
        )

        # Eliminar la columna MATERIAL redundante (ya tenemos ZFER)
        df_alertas = df_alertas.drop(columns=['MATERIAL'])

        # Reordenar columnas según lo solicitado
        df_alertas = df_alertas[[
            'Orden',
            'Vehiculo',
            'CodTipoPieza',
            'ZFER',
            'Puestodetrabajo',
            'KeyModel',
            'FechaRegistro',
            'Composicion',
            '099',
            '199'
        ]]

        df_alertas.to_excel('alertas_composicion_calendario.xlsx', index=False)
        print('\nDataframe Alertas (después del merge):')
        print(df_alertas.head())
        print(f'\nTotal de registros: {len(df_alertas)}')
        print(f'Registros con coincidencia en SAP: {df_alertas["Composicion"].notna().sum()}')
        print(f'Registros sin coincidencia en SAP: {df_alertas["Composicion"].isna().sum()}')

        # colocar dia y hora actual en string
        string_fecha = pd.Timestamp.now().strftime('%Y-%m-%d_%H-%M-%S')

        # -----------------------------------------------------------------------------
        # -----------------------------------------------------------------------------
        # Escenario 1: PBS sin base y con cristal de 10 en formula
        df_e1 = self.aplicar_filtros(df_alertas,
                                       formu_Base=False,
                                       formu_10=True,
                                       tipo_pieza=0,
                                       operador_cristal='OR')
        if len(df_e1) == 0:
            print("No se encontraron registros para el Escenario 1.")
        else:
            df_e1.to_excel(f'PreventivoZFER/Seguimiento PBS 10 sin base calendario_[{string_fecha}].xlsx', index=False)

        # Escenario 2: PBS sin base y con cristal de 12 en formula
        df_e2 = self.aplicar_filtros(df_alertas,
                                       formu_Base=False,
                                       formu_12=True, 
                                       formu_2_10=True,
                                       formu_2_12=True,
                                       tipo_pieza=0,
                                       operador_cristal='OR')
        if len(df_e2) == 0:
            print("No se encontraron registros para el Escenario 2.")
        else:
            df_e2.to_excel(f'PreventivoZFER/ALERTA PBS 12 o 2-10 o 12-10 sin base calendario_[{string_fecha}].xlsx', index=False)
        
        # Exportacion adicional solicitada, misma logica que escenario 2
        df_e2.to_excel('Seguimiento PBS 10 sin 099 calendario.xlsx', index=False)
        
        # -----------------------------------------------------------------------------
        # -----------------------------------------------------------------------------

        # --- Enviar mensajes por WhatsApp para cada escenario ---
        bot = BotWhatsapp(grupo="Gestión Hornos")

        # Mensaje Escenario 1
        msg1 = self.df_to_message(df_e1, "Escenario 1 - PBS sin base y con cristal de 10 en fórmula")
        bot.enviar_mensaje(msg1)

        # Mensaje Escenario 2
        msg2 = self.df_to_message(df_e2, "Escenario 2 - PBS sin base y con cristal de 12, 2-10 o 2-12 en fórmula")
        bot.enviar_mensaje(msg2)

if __name__ == "__main__":
    alerta = AlertaPBSSinBase()
    alerta.ejecutar()
