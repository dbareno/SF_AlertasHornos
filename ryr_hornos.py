from dotenv import dotenv_values
from functions.alerta_whatsapp import BotWhatsapp
import pandas as pd
import matplotlib.pyplot as plt
import pandas as pd
import sqlalchemy
import pyodbc

def conexion_sql(cred, query):

    """
        cred: Credenciales de .env para autenticación en servidor y definición de DB.
        query: query que se usara para traer datos de base de datos.
    """
    server = cred['SERVER']
    db = cred['DB']
    driver = cred['DRIVER']
    user = cred['USER']
    password = cred['PWD']

    # Cadena de conexión para pyodbc
    conn_str = (
        f"Driver={driver};"
        f"Server={server};"
        f"Database={db};"
        f"UID={user};"
        f"PWD={password};"
        "TrustServerCertificate=yes;"
    )

    try:
        # Usar `with` para cerrar la conexión automáticamente
        with pyodbc.connect(conn_str) as conn:
            df = pd.read_sql(query, conn)

        return df  # Retorna el DataFrame

    except Exception as e:
        print(f"❌ Error en la conexión: {e}")
        return None  # Retorna None en caso de error


# Cargar credenciales desde .env
credenciales = dotenv_values(r'DataLoader/comercial.env')

query = """
WITH op AS (
    SELECT 
        CAST(ORDEN AS int) AS ORDEN, 
        DESC_CLIENTE, 
        VehCode, 
        VehModel 
    FROM [dbo].[VW_CAMBIOESTADO]
    WHERE [DATE_NOTIF] >= DATEADD(MONTH, -4, DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1))
      AND [DATE_NOTIF] < DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()) + 1, 1)
      AND PTO_TRABAJO = '01CORTE'
      AND CLV_MODEL   = '01VEXT'
      AND CONTADOR    = 1
)
SELECT 
    CAST(R.ORDEN AS int) AS ORDEN, 
    CAST(MATERIAL AS int) AS ZFER, 
    R.DESC_MATERIAL,
    CASE 
        WHEN PATINDEX('%[0-9][0-9][0-9]%', R.DESC_MATERIAL) > 0
            THEN SUBSTRING(R.DESC_MATERIAL, PATINDEX('%[0-9][0-9][0-9]%', R.DESC_MATERIAL), 3)
        ELSE NULL
    END AS PIEZA,
    PUESTO_TRABAJO, 
    CLAVE_MODELO, 
    CAST(FECHA_ALTA AS date) AS FECHA_RECHAZO, 
    DATEPART(WEEK, FECHA_ALTA) AS NumeroSemana,
    CAST(STUFF(STUFF(RIGHT('000000' + CAST(HORA_ALTA AS varchar(6)), 6), 3, 0, ':'), 6, 0, ':') AS time) AS HORA_RECHAZO,
    DESC_EMPLEADO,
    TIPO, 
    DESC_DEFECTO, 
    DESC_ORIGEN, 
    DESC_CAUSA, 
    SET_AREA, 
    NIVEL_AGP, 
    DESC_GEOMETRIA,
    CAST(
        ROUND(
            CASE 
                WHEN RIGHT(ENWRT, 2) = '00' THEN ENWRT/100 
                ELSE ENWRT 
            END, 2
        ) AS DECIMAL(18,2)
    ) AS CostoRechazo,
    CAST(
        ROUND(
            CASE 
                WHEN RIGHT(ENWRT, 2) = '00' THEN (ENWRT/100.0) / 4000
                ELSE ENWRT / 4000.0
            END, 2
        ) AS DECIMAL(18,2)
    ) AS CostoRechazoUSD,
    FORMU, 
    DESC_CLIENTE, 
    VehCode, 
    VehModel
FROM T_PBI_RECHAZO_COSTO_HIST R
INNER JOIN op ON R.ORDEN = op.ORDEN
WHERE FECHA_ALTA >= DATEADD(MINUTE, -30, GETDATE())
  AND TIPO <> 'RECHAZO PLAN'  
  AND ID_ORIGEN = 'CURVADO'
ORDER BY FECHA_ALTA DESC, PUESTO_TRABAJO DESC;
"""
df = conexion_sql(credenciales, query)
columnas = ["PUESTO_TRABAJO", "ORDEN", "DESC_MATERIAL", 
            "HORA_RECHAZO", "DESC_EMPLEADO", "DESC_DEFECTO", "CostoRechazoUSD"]
df_filtrado = df[columnas]

if df_filtrado is not None and not df_filtrado.empty:
    print(df_filtrado)

    # Construir mensaje fila por fila
    mensaje = "Estos son los rechazos generados de hoy:\n\n"
    for _, row in df_filtrado.iterrows():
        mensaje += (
            f"🚨🚨🚨🚨🚨🚨🚨🚨🚨🚨\n"
            f"Orden: {row['ORDEN']}\n"
            f"Puesto de trabajo: {row['PUESTO_TRABAJO']}\n"
            f"Material: {row['DESC_MATERIAL']}\n"
            f"Hora rechazo: {row['HORA_RECHAZO']}\n"
            f"Empleado: {row['DESC_EMPLEADO']}\n"
            f"Defecto: {row['DESC_DEFECTO']}\n"
            f"💵Costo Pesos: ${row['CostoRechazoUSD']*4100:.1f}\n"
            "-----------------------------\n"
        )

    bot = BotWhatsapp(grupo="Gestión Hornos")
    bot.enviar_mensaje(mensaje)
else:
    print("No se encontraron datos en la consulta SQL HORNOS.")
 