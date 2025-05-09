import pandas as pd
import matplotlib.pyplot as plt
from functions.sql_utilities import SqlUtilities

query ="""SELECT TOP (1000) *
  FROM Hornos_2_Curvado_TemperaturaControl
  ORDER BY TIEMPO DESC"""
df_real = SqlUtilities.get_database_mtto(query)

query = """SELECT TOP (1000) *
  FROM Hornos_2_Curvado_TemperaturaSetpoint
  ORDER BY TIEMPO DESC"""
df_setpoint = SqlUtilities.get_database_mtto(query)
# Crear la gráfica
plt.figure(figsize=(10, 6))
plt.plot(df_real['TIEMPO'], df_real['DATO'], label='Real', marker='o')
plt.plot(df_setpoint['TIEMPO'], df_setpoint['DATO'], label='Setpoint', linestyle='--')

# Personalización
plt.xlabel('TIEMPO')
plt.ylabel('DATO')
plt.title('Comparación Real vs Setpoint')
plt.legend()
plt.grid(True)
plt.tight_layout()
plt.show()
