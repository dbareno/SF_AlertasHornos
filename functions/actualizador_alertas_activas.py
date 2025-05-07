from functions.sql_utilities import SqlUtilities
from functions.log_manager import LogManager
from functions.mongo_connector import MongoConnector
from bson import ObjectId
import warnings


# Se suprime cualquier advertencia en la ejecución del código
warnings.filterwarnings("ignore")
log_manager = LogManager()  # Instancia de LogManager para registrar errores

"""
    Esta clase se encarga de hacer la actualización de la base de datos de alertas de proceso activas.
    1)
    2)
    3)
"""


class ActualizadorAlertas:

    def __init__(self):
        self.df_atendidas = None  # DataFrame que se llenará con las alertas activas atendidas
        self.id_atendidas = []    # Lista de IDs atendidos que se usarán para eliminar o actualizar   

    def alertas_activas(self):    
        query_activas = """
                        SELECT * FROM  SF_AlertasProceso_Activas
                        WHERE SECTOR IN ('H1','H2','H10','S1','S2','S3','Salida Hornos')
                        AND Atendida = 1
                        """
        self.df_atendidas = SqlUtilities.get_database_sf(query_activas)
        self.id_atendidas = self.df_atendidas["ID"].tolist()
        
    def eliminar_atentidas(self):    
        id_list_str = ','.join(str(id) for id in self.id_atendidas)    
        query_delete = f"""
                        DELETE FROM SF_AlertasProcesos_Activas
                        WHERE ID IN ({id_list_str})
                        """
        print(query_delete)
        #SqlUtilities.insert_database_sf(query_delete)        
    
    
    def actualizar_historico(self):

        for _, row in self.df_atendidas.iterrows():

            fecha_creacion = row["FechaCreacion"].strftime('%Y-%m-%d %H:%M:%S')
            fecha_cierre = row["FechaCierre"].strftime('%Y-%m-%d %H:%M:%S')

            query_insert_hist = f"""
                                INSERT INTO SF_AlertasProceso (
                                        Variable, 
                                        FechaCreacion, 
                                        FechaCierre, 
                                        Estado, 
                                        Sector, 
                                        Descripcion, 
                                        Anomalia, 
                                        Atendida, 
                                        MongoID, 
                                        Comentarios)
                                VALUES (
                                        '{row["Variable"]}',
                                        '{fecha_creacion}',
                                        '{fecha_cierre}',
                                        'Cerrada',
                                        '{row["Sector"]}',
                                        '{row["Descripcion"]}',
                                        '{row["Anomalia"]}',
                                        '{row["Atendida"]}',
                                        '{row["MongoID"]}',
                                        '{row["Comentarios"]}'
                                        )
                                """
            
            #SqlUtilities.insert_database_sf(query_insert_hist)
        print("Historico Actualizado")

    def actualizar_alertas_mongos(self):

        mongo = MongoConnector()
        coleccion_alerta = mongo.db["AlertasSalidaHornos"]

        for _, row in self.df_atendidas.iterrows():
            doc_filter = {"_id": ObjectId(row['MongoID'])}  #Asegura que _id esté como ObjectId
            
            update_values = {
                "Estado" : "Cerrada",
                "Atendida" : True,
                "FechaCierre" : f"{row['FechaCierre']}"
                }
            
            mongo.update_document(doc_filter=doc_filter, update=update_values, collection=coleccion_alerta)
            
        print("Mongo actualizado")
        
    def ejecutar(self):

        self.alertas_activas()
        self.actualizar_historico()
        self.actualizar_alertas_mongos()
        self.eliminar_atentidas()



    


