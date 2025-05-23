from data_loader.importer import *

def main(opcion):
    if opcion == "GASP":
        alertaGASP=AuditorEsfuerzos()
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

if __name__ == "__main__":
    opcion = sys.argv[1]
    main(opcion)