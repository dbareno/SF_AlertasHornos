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
        alertaGASP=AuditorEsfuerzos(modo_test = modo_test, tipo_alerta = tipo_alerta)
        alertaGASP.ejecutar()
    
    elif opcion == 'AGUA':
        alertaAGUA=AuditorPruebasAgua()
        alertaAGUA.ejecutar()

    elif opcion == 'TEMP':
        hornos = ['H1','H2']
        for horno in hornos:
            alertaTEMP = AuditorTemperaturaCurvado(horno)
            alertaTEMP.ejecutar()
    
    elif opcion == 'NEGATIVOS':
        alerta_valores_negativos = AuditorValoresEsfuerzos()
        alerta_valores_negativos.ejecutar()
    
    elif opcion == 'PERDIDAS':
        print("Iniciando auditoría PERDIDAS")
        hornos = ['H1','H2', "H10", "S1", "S2", "S3"]
        for horno in hornos:
            print(f"Ejecutando para horno: {horno}")
            alerta_perdida_datos = AuditorPerdidaDatos(horno)
            alerta_perdida_datos.ejecutar()
    
    elif opcion == 'ACTUALIZAR':
        actualizador = ActualizadorAlertas()
        actualizador.ejecutar()
    
    elif opcion == 'AGUABB':
        auditor_blindado = AuditorPruebasAguaBlindado()
        auditor_blindado.ejecutar_blindado()
    
    elif opcion == 'piezas_gasp':
        piezas_gasp = BuscadorPiezasGASP()
        piezas_gasp.ejecutar_buscador_piezas_gasp()

    elif opcion == 'alerta_temperatura':
        alerta_temp = CicloTermicoAlertas()
        #alerta_temp.ejecutar(modo_tiempo="delta", delta_minutos=420)
        alerta_temp.ejecutar(modo_tiempo='turno')
    
    elif opcion == 'TM':

        analyzer = HornoBatchAnalyzer(
        horno_id='01-HCS01',
        temp_threshold=2,
        time_threshold_min=500,
        inactive_temp_threshold=80
        )
        analyzer.print_results()
        analyzer.plot_results()

    elif opcion == 'CURV':
        alerta_curvaturas = AlertaCurvaturas()
        alerta_curvaturas.ejecutar()


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Uso: python main.py <OPCION> [--test] [--tipo=sin_medicion|medicion_insuficiente]")
        sys.exit(1)

    opcion = sys.argv[1]
    modo_test = "--test" in sys.argv
    tipo_alerta = "medicion_insuficiente"  # valor por defecto

    # Buscar argumento --tipo=...
    for arg in sys.argv:
        if arg.startswith("--tipo="):
            tipo_alerta = arg.split("=")[1]

    main(opcion, modo_test=modo_test, tipo_alerta=tipo_alerta)
