from data_loader.importer import *

def main(opcion):
    if opcion == "GASP":
        self_alertaGASP=AuditorEsfuerzos()
        self_alertaGASP.ejecutar()   
        
if __name__ == "__main__":
    opcion = sys.argv[1]
    main(opcion)