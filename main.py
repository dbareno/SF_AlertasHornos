from data_loader.importer import *

"""
IMPORTANTE 

Este sistema utiliza un servidor Node.js (basado en whatsapp-web.js) como puente para enviar mensajes 
a través de WhatsApp. El servidor debe estar ejecutándose de forma continua en segundo plano para 
mantener la sesión activa y poder recibir peticiones HTTP desde Python.

Para iniciar el servidor (Desde la temrinal de python):

0. Seguir las instrucciones de index.js

1. copiar la ruta relativa del archivo `index.js`

2. Ejecutar el servidor con:
   node (RUTA RELATIVA)

Una vez iniciado, el servidor escucha en http://localhost:3000 y expone un endpoint `/api/mensaje` 
que recibe solicitudes POST con el contenido y destino del mensaje (grupo o número).

El cliente de WhatsApp mantiene la sesión iniciada localmente usando `LocalAuth`, por lo que solo 
es necesario escanear el código QR la primera vez (PARA ESTE CASO ES EL NÚMERO OFICIAL DE SMART FACTORY).

Este backend debe estar en ejecución antes de llamar a la clase `BotWhatsapp` desde Python.
"""

"""
Ejecutar normalmente alerta por mediciones insuficientes	python main.py GASP
Ejecutar en modo test (sin guardar ni enviar nada)	        python main.py GASP --test
Ejecutar alerta solo si no hay ninguna medición	            python main.py GASP --tipo=sin_medicion
Ejecutar alerta por mediciones insuficientes en modo test	python main.py GASP --tipo=medicion_insuficiente --test
"""


def main(opcion, modo_test=False, tipo_alerta="medicion_insuficiente"):
    if opcion == "GASP":
        alertaGASP = AuditorEsfuerzos(modo_test=modo_test, tipo_alerta=tipo_alerta)
        alertaGASP.ejecutar()

    elif opcion == "AGUA":
        alertaAGUA = AuditorPruebasAgua()
        alertaAGUA.ejecutar()

    elif opcion == "TEMP":
        hornos = ["H1", "H2"]
        for horno in hornos:
            alertaTEMP = AuditorTemperaturaCurvado(horno)
            alertaTEMP.ejecutar()

    elif opcion == "NEGATIVOS":
        alerta_valores_negativos = AuditorValoresEsfuerzos()
        alerta_valores_negativos.ejecutar()

    elif opcion == "PERDIDAS":
        print("Iniciando auditoría PERDIDAS")
        hornos = ["H1", "H2", "H10", "S1", "S2", "S3"]
        for horno in hornos:
            print(f"Ejecutando para horno: {horno}")
            alerta_perdida_datos = AuditorPerdidaDatos(horno)
            alerta_perdida_datos.ejecutar()

    elif opcion == "ACTUALIZAR":
        actualizador = ActualizadorAlertas()
        actualizador.ejecutar()

    elif opcion == "AGUABB":
        auditor_blindado = AuditorPruebasAguaBlindado()
        auditor_blindado.ejecutar_blindado()

    elif opcion == "piezas_gasp":
        piezas_gasp = BuscadorPiezasGASP()
        piezas_gasp.ejecutar_buscador_piezas_gasp()

    elif opcion == "alerta_temperatura":
        alerta_temp = CicloTermicoAlertas()
        # alerta_temp.ejecutar(modo_tiempo="delta", delta_minutos=420)
        alerta_temp.ejecutar(modo_tiempo="turno")

    elif opcion == "TM_BATCH":
        sector_map = {
            "01-HCS01": "S1",
            "01-HCS02": "S2",
            "01-HCS03": "S3",
            "01-HCV10": "H10",
        }
        for horno in ["01-HCS01", "01-HCS02", "01-HCS03", "01-HCV10"]: 
            print(
                f"[INFO] Analizando tiempos muertos para {sector_map.get(horno, horno)}"
            )
            analyzer = HornoBatchAnalyzer(
                horno_id=horno,
                temp_threshold=4,
                time_threshold_min=500,
                inactive_temp_threshold=80,
                inactive_temp_min_threshold=20,
            )
            save_dir= r'C:\Users\smartapps\OneDrive - AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - General\Reporte actividades\HORNOS'
            analyzer.plot_results(save_path= f"{save_dir}/TM_{horno}.png")
            analyzer.ejecutar(
                modo_tiempo="turno", #turno / delta
                max_gap_min=5,
                sector=sector_map.get(horno, "Salida Hornos"),
                save_sql=False
            )

    elif opcion == "TM_CONT":
        sector_map = {
            "01-HCV001": "H1",
            "01-HCV002": "H2",
        }
        for horno in ["01-HCV001", "01-HCV002"]:
            print(f"[INFO] Analizando tiempos muertos para {sector_map.get(horno, horno)}")
            analyzer = HornoContinuoAnalyzer(
                horno_id=horno,
                temp_threshold=4,
                time_threshold_min=300,
                inactive_temp_threshold=590,
                inactive_temp_min_threshold=200,
                neighbors=4
            )
            save_dir = r"C:\Users\smartapps\OneDrive - AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - General\Reporte actividades\HORNOS"
            analyzer.ejecutar_multi_grafica(
                modo_tiempo="turno",
                max_gap_min=5,
                sector=sector_map.get(horno, horno),
                solo_control=True,
                graficar=True,
                save_sql= False,
                save_dir=save_dir,
                send_wha=False
            )


    elif opcion == "CURV":
        alerta_curvaturas = AlertaCurvaturas()
        alerta_curvaturas.ejecutar()

    
    elif opcion == "TM24":
        sector_map = {
            "01-HCV001": "H1",
            "01-HCV002": "H2",
        }
        for horno in ["01-HCV001", "01-HCV002"]:
            print(f"[INFO] Analizando tiempos muertos para {sector_map.get(horno, horno)}")
            analyzer = HornoContinuoAnalyzer(
                horno_id=horno,
                temp_threshold=5,
                time_threshold_min=100,
                inactive_temp_threshold=590,
                inactive_temp_min_threshold=200,
                neighbors=3.5
            )
            save_dir = r"C:\Users\smartapps\OneDrive - AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - General\Reporte actividades\HORNOS\24h"
            analyzer.ejecutar_multi_grafica(
                modo_tiempo="delta",
                delta_minutos=1440, #1440
                max_gap_min=5,
                sector=sector_map.get(horno, horno),
                solo_control=True,
                graficar=True,
                save_sql=False,
                save_dir=save_dir,
                send_wha=False
            )

    elif opcion == "TM_HORA":
            sector_map = {
                "01-HCV001": "H1",
                "01-HCV002": "H2",
            }
            for horno in ["01-HCV002"]:
                print(f"[INFO] Analizando tiempos muertos para {sector_map.get(horno, horno)}")
                analyzer = HornoContinuoAnalyzer(
                    horno_id=horno,
                    temp_threshold=5,
                    time_threshold_min=100,
                    inactive_temp_threshold=590,
                    inactive_temp_min_threshold=200,
                    neighbors=3.5
                )
                save_dir = r"C:\Users\smartapps\OneDrive - AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - General\Reporte actividades\HORNOS\8H"
                analyzer.ejecutar_multi_grafica(
                    modo_tiempo="delta",
                    delta_minutos=60,
                    max_gap_min=10,
                    sector=sector_map.get(horno, horno),
                    solo_control=True,
                    graficar=True,
                    save_sql=True,
                    save_dir=save_dir,
                    send_wha=False,
                    delta_analisis_min= 500,
                    delta_plot_min= 500,
                    min_duracion_min=10,
            )

    elif opcion == "TM_test":
        sector_map = {
            "01-HCV001": "H1",
            "01-HCV002": "H2",
        }
        for horno in ["01-HCV002"]:
            print(f"[INFO] Analizando tiempos muertos para {sector_map.get(horno, horno)}")
            analyzer = HornoContinuoAnalyzer(
                horno_id=horno,
                temp_threshold=5,
                time_threshold_min=100,
                inactive_temp_threshold=590,
                inactive_temp_min_threshold=200,
                neighbors=3.5
            )
            save_dir = r"C:\Users\smartapps\OneDrive - AGP GROUP\GRP - SGlass Smart Factory - COLOMBIA - General\Reporte actividades\HORNOS\8H"
            analyzer.ejecutar_multi_grafica(
                modo_tiempo="delta",
                delta_minutos=60,
                max_gap_min=10,
                sector=sector_map.get(horno, horno),
                solo_control=True,
                graficar=True,
                save_sql=False,
                save_dir=save_dir,
                send_wha=False,
                delta_analisis_min= 500,
                delta_plot_min= 500,
                min_duracion_min=10,
            )
    
    elif opcion == "SINBASE":
        alerta_sin_base = AlertaPBSSinBase()
        alerta_sin_base.ejecutar()

    elif opcion == "QUIETAS":
        alerta_piezas_quietas = StalledPiecesService()
        alerta_piezas_quietas.ejecutar()

    elif opcion == "AUDIT_RECETAS":
        auditor_recetas = RecetasSetpoint()
        auditor_recetas.ejecutar('h2') #posteriormente se deberia incluir en la clase o en este apartado un ciclo para ejecución de todos los hornos

    elif opcion == "AUDIT_ESTAND_ENFRI":
        auditor_enfriamiento = AuditorEnfriamiento()
        auditor_enfriamiento.ejecutar('h2')

    elif opcion == "AUDITOR_CARGUES_SAP":
        auditor_cargues = AuditorCarguesSAP()
        auditor_cargues.ejecutar()

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print(
            "Uso: python main.py <OPCION> [--test] [--tipo=sin_medicion|medicion_insuficiente]"
        )
        sys.exit(1)

    opcion = sys.argv[1]
    modo_test = "--test" in sys.argv
    tipo_alerta = "medicion_insuficiente"  # valor por defecto

    # Buscar argumento --tipo=...
    for arg in sys.argv:
        if arg.startswith("--tipo="):
            tipo_alerta = arg.split("=")[1]

    main(opcion, modo_test=modo_test, tipo_alerta=tipo_alerta)
