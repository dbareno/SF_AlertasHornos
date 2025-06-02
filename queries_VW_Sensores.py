# -*- coding: utf-8 -*-
"""
Created on Thu Sep  5 10:44:25 2024

@author: jcmartinez
"""

# start_time = '2024-09-4 12:00:00' #
# end_time = '2024-09-5 8:00:00'
def queries_tab(start_time, end_time, horno):

    if(horno == '01-HCV001'):

    
        query_H1 = f""" WITH A AS(
        
        SELECT 'Curvado_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_Curvado
        UNION ALL
        SELECT 'Curvado_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_Curvado
        UNION ALL
        SELECT 'E1_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_E1
        UNION ALL
        SELECT 'E1_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_E1
        UNION ALL
        SELECT 'E2_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_E2
        UNION ALL
        SELECT 'E2_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_E2
        UNION ALL
        SELECT 'E3_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_E3
        UNION ALL
        SELECT 'E3_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_E3
        UNION ALL
        SELECT 'E4_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_E4
        UNION ALL
        SELECT 'E4_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_E4
        UNION ALL
        SELECT 'PC1_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_PC1
        UNION ALL
        SELECT 'PC1_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_PC1
        UNION ALL
        SELECT 'PC2_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_PC2
        UNION ALL
        SELECT 'PC2_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_PC2
        UNION ALL
        SELECT 'PC3_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_PC3
        UNION ALL
        SELECT 'PC3_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_PC3
        UNION ALL
        SELECT 'PC4_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_PC4
        UNION ALL
        SELECT 'PC4_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_PC4
        UNION ALL
        SELECT 'PC5_TemperaturaControl' AS tabla, *
        FROM   H1_Temp_control_PC5
        UNION ALL
        SELECT 'PC5_TemperaturaSetpoint' AS tabla, *
        FROM   H1_Temp_setpoint_PC5
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_H1
    if(horno == '01-HCV10'):


    
        query_H10 = f""" WITH A AS(
        
        SELECT   'Zona1_TemperaturaControl' AS tabla, *
        FROM         Hornos_10_Zona1_TemperaturaControl
        UNION ALL
        SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_10_Zona1_TemperaturaSetpoint
        UNION ALL
        SELECT   'Zona2_TemperaturaControl' AS tabla, *
        FROM         Hornos_10_Zona2_TemperaturaControl
        UNION ALL
        SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_10_Zona2_TemperaturaSetpoint
        UNION ALL
        SELECT   'Zona3_TemperaturaControl' AS tabla, *
        FROM         Hornos_10_Zona3_TemperaturaControl
        UNION ALL
        SELECT   'Zona3_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_10_Zona3_TemperaturaSetpoint
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_H10
    if(horno == '01-HCV002'):
    
        query_H2 = f""" WITH A AS(
        SELECT   'Curvado_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_Curvado_TemperaturaControl
        UNION ALL
        SELECT   'Curvado_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_Curvado_TemperaturaSetpoint
        UNION ALL
        SELECT   'E1_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_E1_TemperaturaControl
        UNION ALL
        SELECT   'E1_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_E1_TemperaturaSetpoint
        UNION ALL
        SELECT   'E2_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_E2_TemperaturaControl
        UNION ALL
        SELECT   'E2_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_E2_TemperaturaSetpoint
        UNION ALL
        SELECT   'E3_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_E3_TemperaturaControl
        UNION ALL
        SELECT   'E3_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_E3_TemperaturaSetpoint
        UNION ALL
        SELECT   'E4_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_E4_TemperaturaControl
        UNION ALL
        SELECT   'PC1_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_PC1_TemperaturaControl
        UNION ALL
        SELECT   'PC1_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_PC1_TemperaturaSetpoint
        UNION ALL
        SELECT   'PC2_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_PC2_TemperaturaControl
        UNION ALL
        SELECT   'PC2_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_PC2_TemperaturaSetpoint
        UNION ALL
        SELECT   'PC3_TemperaturaControl' AS tabla, *
        FROM         Hornos_2_PC3_TemperaturaControl
        UNION ALL
        SELECT   'PC3_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_2_PC3_TemperaturaSetpoint
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_H2
    if(horno == '01-HCS01'):
    
                        
        query_HS1 = f""" WITH A AS(
        
        SELECT   'FondoDerecho_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_FondoDerecho_TemperaturaControl
        UNION ALL
        SELECT   'FondoIzquierdo_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_FondoIzquierdo_TemperaturaControl
        UNION ALL
        SELECT   'FrenteDerecho_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_FrenteDerecho_TemperaturaControl
        UNION ALL
        SELECT   'FrenteIzquierdo_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_FrenteIzquierdo_TemperaturaControl
        UNION ALL
        SELECT   'TechoCentro_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_TechoCentro_TemperaturaControl
        UNION ALL
        SELECT   'TechoCentro_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S1_TechoCentro_TemperaturaSetpoint
        UNION ALL
        SELECT   'TechoFondo_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_TechoFondo_TemperaturaControl
        UNION ALL
        SELECT   'TechoFondo_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S1_TechoFondo_TemperaturaSetpoint
        UNION ALL
        SELECT   'TechoFrente_TemperaturaControl' AS tabla, *
        FROM         Hornos_S1_TechoFrente_TemperaturaControl
        UNION ALL
        SELECT   'TechoFrente_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S1_TechoFrente_TemperaturaSetpoint
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_HS1
    if(horno == '01-HCS02'):
    
        

        query_HS2 = f""" WITH A AS(
        
        SELECT   'Zona1_TemperaturaControl' AS tabla, *
        FROM         Hornos_S2_Zona1_TemperaturaControl
        UNION ALL
        SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S2_Zona1_TemperaturaSetpoint
        UNION ALL
        SELECT   'Zona2_TemperaturaControl' AS tabla, *
        FROM         Hornos_S2_Zona2_TemperaturaControl
        UNION ALL
        SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S2_Zona2_TemperaturaSetpoint
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_HS2
    if(horno == '01-HCS03'):
    
        

        query_HS3 = f""" WITH A AS(
        
        SELECT   'Zona1_TemperaturaControl' AS tabla, *
        FROM         Hornos_S3_Zona1_TemperaturaControl
        UNION ALL
        SELECT   'Zona1_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S3_Zona1_TemperaturaSetpoint
        UNION ALL
        SELECT   'Zona2_TemperaturaControl' AS tabla, *
        FROM         Hornos_S3_Zona2_TemperaturaControl
        UNION ALL
        SELECT   'Zona2_TemperaturaSetpoint' AS tabla, *
        FROM         Hornos_S3_Zona2_TemperaturaSetpoint
        
        ) SELECT * FROM A WHERE (TIEMPO >= '{start_time}' AND TIEMPO <= '{end_time}')
        """
        return query_HS3


